"""The registry of the owner's Windows lab machines and their windows (task WL part 1, B-035).

    awb winlab add NAME --port PORT --fingerprint SHA256:... --no-customer-data    owner side: register a machine
        [--account awblab]
    awb winlab open NAME --minutes N|--until HH:MM --project tcp-xxxx              owner side: a window for a project,
                                                                                   or a longer one when it has one
    awb winlab extend NAME --minutes N                                             owner side: the open window
                                                                                   ends N minutes from now
    awb winlab close NAME                                                          owner side: end the window now
    awb winlab remove NAME [--script-only]                                         owner side: forget a machine,
                                                                                   print remove.ps1 for the laptop
    awb winlab list                                                                machines, their window, its end
    awb winlab bootstrap NAME --host-key PUB [--tunnel USER@HOST] [--port PORT]    owner side: print setup.ps1
        [--account awblab] [--server-key PUB] [--ssh-port 22]                      for the laptop (part 2, B-036)
    awb winlab run|start NAME [--vm VM] -- POWERSHELL, status|log|stop JOB,      a project session on a machine
        put FILE WINPATH, get WINPATH FILE                                         (part 3, awb/winlabsession.py)
    awb winlab serve [--socket PATH] [--key PATH]                                  the lab broker, run by root under
                                                                                   its unit (part 4, awb/tcp/winbroker.py)

A lab machine is a Windows laptop of the owner's (Hyper-V, an evaluation VM, no customer data) that a later part
reaches over a loopback port. It is registered by a name (lab-1), the loopback port (1024 to 65535), the pinned
fingerprint of its host key (`SHA256:` and 43 base64 characters, as ssh-keygen -l prints it), the day of the
registration and the owner's statement that it holds no customer data (`--no-customer-data`, required).

A window lets one project use one machine from its start to its end (1 to 1440 minutes). It ends by itself at its
end: nothing has to run for that, every check compares the end with the clock. A machine has at most one open
window; `close` ends it before its end. `allowed(name, project)` is the one check the later parts call: it returns
the machine or raises WinlabError with one line (unregistered machine, no window, expired window, another project).
`awb owner status` (awb/ownerwait.py) lists every open window with its end.

`awb winlab open` for the project that holds the open window of the machine extends it (Q-0009, finding 6 of the UX
review of 2026-11-18): the new end is now plus --minutes, or --until HH:MM (German time, Europe/Berlin, today, or tomorrow when
that time has passed), and never earlier than the end it had; the start stays. The window of another project is still refused until `close`. Every open and extension leaves
a notice in <shared>/notices/ (winlab-NAME.CODE.json: the machine, the project and the end); the prompt hook of a
session of that project warns once, in the last WARN_MINUTES minutes, after the window source confirmed that end
(`window_warnings`), and `awb owner status` lists the window that ends within WARN_MINUTES minutes with the open
command that extends it (`ending`).

The registry is winlab.json beside keys.conf, the file of the read-only tenant settings (`AWB_KEYS_CONF`, default
~/.config/awb/keys.conf), mode 600, written to a fresh name and renamed. add, open, close and remove are the owner's:
refused for the work user. add and remove are refused in an assistant session too, as `awb tenant mode` is; open and
close run in an assistant session of the owner user (UX10, his yes 2026-11-12). No network here: nothing is reached,
nothing is run on a machine. Standard library only; core code, so the owner status needs no module of the platform
package.

Part 2 (B-036): `bootstrap` prints awb/winlab/setup.ps1 and `remove` prints awb/winlab/remove.ps1, two templates
filled here and run by the owner on the laptop as administrator. setup.ps1 sets up the OpenSSH server on 127.0.0.1
only, a local account (default awblab, Administrators and Hyper-V Administrators, key logon only) that the host's
key (--host-key) logs on to, the laptop's own tunnel key and the visible scheduled task awb-winlab-tunnel: at boot
it holds `ssh -N -R 127.0.0.1:PORT:127.0.0.1:22 USER@HOST` (--tunnel; the host's server key, --server-key, pinned)
and starts it again when it ends. It prints the fingerprint of the laptop's host key for `add` and the tunnel public
key. remove.ps1 takes away what setup.ps1 made; setup.ps1 leaves %ProgramData%\\awb-winlab\\state.txt for it. Both
are checked as text (tests/test_wl_scripts.py); nothing here runs PowerShell. bootstrap writes nothing: a machine
not registered yet needs --port, because the fingerprint `add` needs comes from setup.ps1.

Part 3 (B-037): the commands of a project session live in awb/winlabsession.py, loaded by name when one runs.

Part 4 (B-038): the lab broker (awb/tcp/winbroker.py, `awb winlab serve`, run by root) holds the host's private key
for the lab machines and is the one way to them: a session asks it over a Unix socket and it checks the window here
again before every call. `add --account` records the laptop's account when setup.ps1 made another one than awblab.
`online(port)` says whether a machine's tunnel answers on its loopback port (an SSH banner, no key, no login);
`awb owner status` lists every registered machine that is online.
"""
from __future__ import annotations

import base64
import datetime
import fcntl
import functools
import json
import os
import re
import secrets
import socket
import sys
import time
from contextlib import contextmanager
from pathlib import Path

from awb import codes, config, events, safefile
from awb import when as _when
from awb import jsonlimit

FILE_NAME = "winlab.json"
PORT_MIN, PORT_MAX = 1024, 65535
MINUTES_MAX = 1440
NAME_RE = re.compile(r"^[a-z][a-z0-9-]{1,30}$")
FINGERPRINT_RE = re.compile(r"^SHA256:[A-Za-z0-9+/]{43}$")
CODE_RE = re.compile("^%s$" % codes.TCP_PROJECT_WIDE)
STAMP = "%Y-%m-%dT%H:%M:%SZ"
OWNER_LINE = ("the lab machines are the owner's: he runs awb winlab add and remove in his own terminal, open and "
              "close as the owner user (his terminal or his own assistant session)")
SCRIPTS = Path(__file__).resolve().parent / "winlab"     # setup.ps1 and remove.ps1, data of the package
PLACEHOLDER_RE = re.compile(r"@@[A-Z_]+@@")
ACCOUNT = "awblab"
ACCOUNT_RE = re.compile(r"^[a-z][a-z0-9-]{1,19}$")
USER_RE = re.compile(r"^[a-z_][a-z0-9_.-]{0,31}$")
HOST_RE = re.compile(r"^(?=.{1,253}$)[A-Za-z0-9](?:[A-Za-z0-9-]{0,61}[A-Za-z0-9])?"
                     r"(?:\.[A-Za-z0-9](?:[A-Za-z0-9-]{0,61}[A-Za-z0-9])?)*$")
KEY_TYPES = ("ssh-ed25519", "ecdsa-sha2-nistp256", "ecdsa-sha2-nistp384", "ecdsa-sha2-nistp521", "ssh-rsa")
SERVER_KEY = "/etc/ssh/ssh_host_ed25519_key.pub"
TUNNEL_USER = "awb-winlab"
"""The account on the Workbench host the laptops' tunnel logs on to (seal/setup.sh WINLAB_USER)."""
TUNNEL_HOST_KEY = "winlab_host"
"""The line of the host file with the DNS name of the Workbench host the laptops dial (2026-12-09: a laptop whose
setup.ps1 named an address dialled the retired elastic IP after the host moved). Never an address."""


def tunnel_default() -> str | None:
    """awb-winlab@<winlab_host of the host file>, None without the line."""
    from awb import config

    host = config.host_conf().get(TUNNEL_HOST_KEY, "").strip()
    return "%s@%s" % (TUNNEL_USER, host) if host else None
LOOPBACK = "127.0.0.1"
ONLINE_TIMEOUT = 1.5
"""Seconds `online` waits for the SSH banner of a machine's tunnel."""
WARN_MINUTES = 60
"""Minutes before the end of a window when the project session and the owner status warn."""
UNTIL_RE = re.compile(r"([01]?[0-9]|2[0-3]):([0-5][0-9])")
LOCAL_TZ = None
"""The zone of --until; None is German time, Europe/Berlin (`when.zone`; the tests put a fixed zone here)."""
NOTICE_RE = re.compile(r"winlab-[a-z][a-z0-9-]{1,30}\.%s\.json" % codes.TCP_PROJECT_WIDE)
WARNING = ("lab window of %s for %s ends at %s (%d min left): ask him to extend it in his terminal, awb winlab open "
           "%s --minutes N --project %s (or --until HH:MM)")


NOT_OFFERED = "winlab: only for a Windows migration test; do not offer it otherwise."
"""The owner's rule of 2026-11-20: the lab machines are for tests with a Windows machine, that is for a Windows
migration. Every other project may use them on his word but is never offered them."""
OFFER_LINE = ("This is a Windows migration: the owner's Windows lab machines are there for its tests (`awb winlab "
              "list`, then run, put and get in a window he opens).")
"""The line a Windows migration project gets in its CLAUDE.md (awb/projects.py, _claude)."""
WINDOWS_RE = re.compile(r"\bwindows\b", re.IGNORECASE)
MIGRATION_RE = re.compile(r"\b(migrat\w*|move|moves|moving|rehost\w*|p2v|v2v)\b", re.IGNORECASE)


def windows_migration(tags, goal: str) -> bool:
    """True when a project is about a Windows migration: Windows (the tag `windows` of rules/tags.txt or the word in
    the goal) and a migration (the tag `migration` or a migration word in the goal)."""
    tags = {str(t).strip().lower() for t in tags or ()}
    goal = goal or ""
    return (("windows" in tags or bool(WINDOWS_RE.search(goal)))
            and ("migration" in tags or bool(MIGRATION_RE.search(goal))))


class WinlabError(Exception):
    """A refusal; its text is one line."""


class LockBusy(WinlabError):
    """The lock of the registry or of a project's lab work stayed held for LOCK_WAIT seconds."""


def _now() -> datetime.datetime:
    return datetime.datetime.now(datetime.timezone.utc)


def _stamp(t: datetime.datetime) -> str:
    return t.astimezone(datetime.timezone.utc).strftime(STAMP)


def _parse(stamp: str) -> datetime.datetime:
    return datetime.datetime.strptime(stamp, STAMP).replace(tzinfo=datetime.timezone.utc)


def _shown(stamp: str) -> str:
    return _parse(stamp).strftime("%Y-%m-%d %H:%M UTC")


def registry_path() -> Path:
    """winlab.json beside keys.conf of the owner."""
    from awb import tenantmode

    return tenantmode.settings_file().parent / FILE_NAME


def _owner_only() -> None:
    from awb import vault

    if config.is_work_user() or vault.in_assistant_session():
        raise WinlabError(OWNER_LINE)


def _owner_user() -> None:
    """open and close: the owner user, in his terminal or inside an assistant session (UX10, his yes 2026-11-12);
    never the work user."""
    if config.is_work_user():
        raise WinlabError(OWNER_LINE)


# Bound metadata reads, reject duplicate keys, and never follow storage links.
METADATA_MAX = 1024 * 1024


@contextmanager
def _parent(path: Path, create: bool = False):
    """Pin each directory while walking it. No component may be a symbolic link."""
    path = Path(os.path.abspath(path))
    fd = os.open(path.anchor, os.O_RDONLY | os.O_DIRECTORY)
    try:
        for component in path.parts[1:-1]:
            if create:
                try:
                    os.mkdir(component, 0o700, dir_fd=fd)
                except FileExistsError:
                    pass
            child = os.open(component, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW, dir_fd=fd)
            os.close(fd)
            fd = child
        yield fd
    finally:
        os.close(fd)


def _regular(folder: int, name: str, flags: int = os.O_RDONLY, mode: int = 0o600) -> int:
    return safefile.open_regular(name, dir_fd=folder, flags=flags, mode=mode, single_link=True,
                                 refuse=lambda: WinlabError("lab storage requires a regular file with no links"))


def _read_bytes(path: Path, limit: int = METADATA_MAX) -> bytes:
    with _parent(path) as folder:
        with os.fdopen(_regular(folder, path.name), "rb") as fh:
            if os.fstat(fh.fileno()).st_size > limit:
                raise WinlabError("the lab file is too large")
            data = fh.read(limit + 1)
    if len(data) > limit:
        raise WinlabError("the lab file is too large")
    return data


def _json(data):
    def pairs(items):
        result = {}
        for key, value in items:
            if key in result:
                raise ValueError("duplicate key")
            result[key] = value
        return result
    return jsonlimit.loads(data, object_pairs_hook=pairs)


def _atomic_json(path: Path, data: dict) -> None:
    with _parent(path, create=True) as folder:
        try:
            fd = _regular(folder, path.name)
        except FileNotFoundError:
            pass
        else:
            os.close(fd)
        safefile.write_atomic(path.name, json.dumps(data, indent=1, sort_keys=True) + "\n", dir_fd=folder,
                              mode=0o600, temp=lambda _name: ".winlab-" + secrets.token_hex(16))


LOCK_WAIT = 60.0
"""The longest wait for the lock of the registry or of a project's lab work; then the command is refused."""


def _lock(folder: int, wait: float | None = None) -> None:
    """flock the folder, waiting at most LOCK_WAIT seconds: a process that holds the lock for ever (or a child
    that inherited it) refuses the next command instead of blocking it without end."""
    end = time.monotonic() + (LOCK_WAIT if wait is None else wait)
    while True:
        try:
            fcntl.flock(folder, fcntl.LOCK_EX | fcntl.LOCK_NB)
            return
        except BlockingIOError:
            if time.monotonic() >= end:
                raise LockBusy("another awb winlab command holds the lock: try again when it ended") from None
            time.sleep(0.02)


def _transaction(fn):
    @functools.wraps(fn)
    def locked(*args, **kwargs):
        _owner_user()           # each command checks its own side again: add and remove are the owner's terminal
        path = kwargs.get("path") or registry_path()
        with _parent(path, create=True) as folder:
            _lock(folder)
            try:
                return fn(*args, **kwargs)
            finally:
                fcntl.flock(folder, fcntl.LOCK_UN)
    return locked


def _matches(pattern, value) -> bool:
    return isinstance(value, str) and pattern.fullmatch(value) is not None


def _valid_window(w) -> bool:
    if not isinstance(w, dict) or not _matches(CODE_RE, w.get("project")):
        return False
    try:
        return _parse(w["start"]) < _parse(w["end"])
    except (KeyError, ValueError, TypeError):
        return False


def _valid_machine(m) -> bool:
    if not isinstance(m, dict):
        return False
    try:
        registered = m["registered"]
        if not isinstance(registered, str) or datetime.date.fromisoformat(registered).isoformat() != registered:
            return False
    except (KeyError, TypeError, ValueError):
        return False
    return (type(m.get("port")) is int and PORT_MIN <= m["port"] <= PORT_MAX
            and _matches(FINGERPRINT_RE, m.get("fingerprint"))
            and m.get("no_customer_data") is True
            and ("account" not in m or _matches(ACCOUNT_RE, m["account"]))
            and (m.get("window") is None or _valid_window(m["window"]))
            and ("egress" not in m or _valid_egress(m["egress"]))
            and ("past" not in m or (isinstance(m["past"], list) and len(m["past"]) <= PAST_WINDOWS
                                     and all(_valid_window(w) for w in m["past"]))))


def _valid_egress(e) -> bool:
    return (isinstance(e, dict) and set(e) == {"state", "at", "seen_on", "last"} and e["state"] in EGRESS_STATES
            and _matches(SENT_TIME_RE, e["at"]) and type(e["seen_on"]) is bool
            and (e["last"] is None or _matches(SENT_TIME_RE, e["last"])))


def load(path: Path | None = None) -> dict[str, dict]:
    """Read a bounded, regular registry. Only an absent file means an empty registry."""
    path = path or registry_path()
    try:
        data = _json(_read_bytes(path))
    except FileNotFoundError:
        return {}
    except (OSError, UnicodeError, ValueError, RecursionError, WinlabError):
        raise WinlabError("the lab registry cannot be read") from None
    machines = data.get("machines") if isinstance(data, dict) else None
    if not isinstance(machines, dict) or not all(_matches(NAME_RE, n) and _valid_machine(m)
                                                for n, m in machines.items()):
        raise WinlabError("the lab registry is not a list of valid machines")
    return machines


def save(machines: dict[str, dict], path: Path | None = None) -> None:
    """Publish a private registry atomically; mutation callers hold the directory lock."""
    _atomic_json(path or registry_path(), {"machines": machines})


def _check_name(name: str) -> None:
    if not _matches(NAME_RE, name):
        raise WinlabError("a machine name is 2 to 31 small letters, digits and -, a letter first (lab-1)")


def _get(machines: dict[str, dict], name: str) -> dict:
    _check_name(name)
    if name not in machines:
        raise WinlabError("%s is not a registered lab machine (awb winlab list)" % name)
    return machines[name]


def open_window(machine: dict, now: datetime.datetime) -> dict | None:
    """The window of a machine while it is open at `now`; None without one or after its end."""
    w = machine.get("window")
    return w if w and _parse(w["start"]) <= now < _parse(w["end"]) else None


# --------------------------------------------------------------------------- the owner's commands


@_transaction
def add(name: str, port: int, fingerprint: str, no_customer_data: bool, *, path: Path | None = None,
        today: str | None = None, account: str = ACCOUNT) -> str:
    _owner_only()
    _check_name(name)
    if not no_customer_data:
        raise WinlabError("add needs --no-customer-data: your statement that %s holds no customer data (a lab "
                          "machine with customer data needs its lab work inside a guest VM without a network; "
                          "that is not built)" % name)
    if not isinstance(port, int) or not PORT_MIN <= port <= PORT_MAX:
        raise WinlabError("the port of a machine is a loopback port from %d to %d" % (PORT_MIN, PORT_MAX))
    if not FINGERPRINT_RE.fullmatch(fingerprint or ""):
        raise WinlabError("a fingerprint reads SHA256: and 43 base64 characters, as ssh-keygen -l prints it")
    if not ACCOUNT_RE.fullmatch(account or ""):
        raise WinlabError("the local account is 2 to 20 small letters, digits and -, a letter first (%s)" % ACCOUNT)
    machines = load(path)
    if name in machines:
        raise WinlabError("%s is registered already: awb winlab remove %s first" % (name, name))
    for other, m in machines.items():
        if m["port"] == port:
            raise WinlabError("port %d is the port of %s already" % (port, other))
    machines[name] = {"port": port, "fingerprint": fingerprint, "no_customer_data": True,
                      "registered": today or datetime.date.today().isoformat()}
    if account != ACCOUNT:
        machines[name]["account"] = account
    save(machines, path)
    return "lab machine %s registered: port %d, %s%s, holds no customer data" % (
        name, port, fingerprint, "" if account == ACCOUNT else ", account %s" % account)


def until_end(text: str, now: datetime.datetime, tz=None) -> datetime.datetime:
    """The end of --until HH:MM: that German time today, or tomorrow when it has passed at `now` (UTC). `tz` is the
    zone of HH:MM; None takes LOCAL_TZ, and that None Europe/Berlin (the host clock is UTC, his clock is not)."""
    found = UNTIL_RE.fullmatch(text) if isinstance(text, str) else None
    if not found:
        raise WinlabError("--until takes a local time HH:MM (17:30)")
    tz = tz if tz is not None else LOCAL_TZ
    tz = tz if tz is not None else _when.zone()
    day = now.astimezone(tz).date()
    at = datetime.time(int(found.group(1)), int(found.group(2)))
    for _ in range(3):
        naive = datetime.datetime.combine(day, at)
        end = naive.replace(tzinfo=tz)
        if end > now:
            return end.astimezone(datetime.timezone.utc)
        day += datetime.timedelta(days=1)
    raise WinlabError("--until takes a local time HH:MM (17:30)")


@_transaction
def open_(name: str, minutes: int | None, project: str, *, path: Path | None = None,
          now: datetime.datetime | None = None, until: str | None = None,
          extend: bool = False) -> str:
    """Open a window. `until` (HH:MM, German time; the answer then ends with that end and its zone, "ends 18:00
    MEZ") is the end instead of `minutes`; the window still lasts 1 to MINUTES_MAX
    minutes from now. With `extend` (what `awb winlab open` passes) an open window of the same project gets the new
    end, never an earlier one than it had; without it, as for another project, an open window is refused.

    An assistant session of the owner user may open a window (UX10)."""
    _owner_user()
    if not CODE_RE.fullmatch(project or ""):
        raise WinlabError("a project code reads like tcp-q7m4")
    if until is not None:
        if minutes is not None:
            raise WinlabError("give --minutes or --until, not both")
        now = now or _now()
        end = until_end(until, now)
        span = end - now
        if not datetime.timedelta(minutes=1) <= span <= datetime.timedelta(minutes=MINUTES_MAX):
            raise WinlabError("a window lasts 1 to %d minutes: --until %s is %d min from now"
                              % (MINUTES_MAX, until, int(span.total_seconds() // 60)))
        minutes = int(round(span.total_seconds() / 60))
    else:
        if type(minutes) is not int or not 1 <= minutes <= MINUTES_MAX:
            raise WinlabError("a window lasts 1 to %d minutes" % MINUTES_MAX)
        now = now or _now()
        end = now + datetime.timedelta(minutes=minutes)
    machines = load(path)
    m = _get(machines, name)
    w = open_window(m, now)
    echo = (lambda stamp: ": ends %s" % _when.hm(_parse(stamp), _when.today(now))) if until is not None else (
        lambda stamp: "")
    if w and (not extend or w["project"] != project):
        raise WinlabError("%s has an open window for %s until %s: awb winlab close %s first"
                          % (name, w["project"], _shown(w["end"]), name))
    if w:
        before = w["end"]
        if end > _parse(before):
            w["end"] = _stamp(end)
        save(machines, path)
        post_notice(name, project, w["end"])
        events.start("lab", name, project=project, eta=_parse(w["end"]), auto_end=True, now=now)
        if w["end"] == before:
            return "lab machine %s: window of %s kept until %s, it ended later already%s" % (
                name, project, _shown(before), echo(before))
        return "lab machine %s: window of %s extended until %s (was %s)%s" % (
            name, project, _shown(w["end"]), _shown(before), echo(w["end"]))
    _keep_past(m)
    m["window"] = {"project": project, "start": _stamp(now), "end": _stamp(end)}
    save(machines, path)
    post_notice(name, project, m["window"]["end"])
    events.start("lab", name, project=project, eta=end, auto_end=True, now=now)
    return "lab machine %s: window open for %s until %s (%d min)%s" % (
        name, project, _shown(m["window"]["end"]), minutes, echo(m["window"]["end"]))


def extend(name: str, minutes: int, *, path: Path | None = None, now: datetime.datetime | None = None) -> str:
    """Give the open window of `name` the end `minutes` from now (1 to MINUTES_MAX, as open), never an earlier one
    than it has; its project stays. Refused when no window is open: that is open."""
    _owner_user()
    now = now or _now()
    w = open_window(_get(load(path), name), now)
    if not w:
        raise WinlabError("%s has no open window to extend: awb winlab open %s --minutes N --project CODE"
                          % (name, name))
    return open_(name, minutes, w["project"], path=path, now=now, extend=True)


@_transaction
def close(name: str, *, path: Path | None = None, now: datetime.datetime | None = None) -> str:
    _owner_user()
    now = now or _now()
    machines = load(path)
    m = _get(machines, name)
    w = open_window(m, now)
    if not w:
        return "lab machine %s: no open window" % name
    # C-10: the window stays in the registry with its end set to now, so status, log, stop and wait of a job that
    # started inside it keep working (allowed_job)
    if _parse(_stamp(now)) > _parse(w["start"]):
        w["end"], w["closed"] = _stamp(now), True
    else:
        m.pop("window")             # closed within its first second: no job can have started in it
    save(machines, path)
    events.end("lab", name, "ok", project=w["project"], now=now)
    return "lab machine %s: window of %s closed" % (name, w["project"])


@_transaction
def remove(name: str, *, path: Path | None = None, now: datetime.datetime | None = None) -> str:
    _owner_only()
    now = now or _now()
    machines = load(path)
    w = open_window(_get(machines, name), now)
    del machines[name]
    save(machines, path)
    if w:
        events.end("lab", name, "ok", project=w["project"], now=now)
    return "lab machine %s removed%s" % (name, ", its window of %s closed" % w["project"] if w else "")


# --------------------------------------------------------------------------- what the later parts call


def allowed(name: str, project: str, *, path: Path | None = None, now: datetime.datetime | None = None) -> dict:
    """The machine `name` when `project` holds its open window now, as {"name", "port", "fingerprint", ...}; else
    WinlabError with one line: unregistered machine, no window, expired window or another project."""
    if not _matches(CODE_RE, project):
        raise WinlabError("a project code reads like tcp-q7m4")
    now = now or _now()
    m = _get(load(path), name)
    w = m.get("window")
    if not w or w.get("closed") is True:
        raise WinlabError("%s has no open window: the owner opens one with awb winlab open %s --minutes N "
                          "--project %s" % (name, name, project))
    if now < _parse(w["start"]):
        raise WinlabError("the lab window has not started")
    if now >= _parse(w["end"]):
        raise WinlabError("the window of %s for %s ended at %s" % (name, w["project"], _shown(w["end"])))
    if w["project"] != project:
        raise WinlabError("the window of %s is open for another project, not for %s" % (name, project))
    return dict(m, name=name)


PAST_WINDOWS = 8
"""How many ended windows of a machine the registry keeps beside the current one, for the jobs started in them."""


def _keep_past(m: dict) -> None:
    """The window a new one replaces goes to the front of `past` (at most PAST_WINDOWS): a job that started in it
    can still be read and stopped (C-10)."""
    old = m.get("window")
    if isinstance(old, dict):
        m["past"] = ([old] + [w for w in m.get("past") or [] if isinstance(w, dict)])[:PAST_WINDOWS]


def allowed_job(name: str, project: str, started: str, *, path: Path | None = None,
                now: datetime.datetime | None = None) -> dict:
    """`allowed`; after the end of the window also the same machine for a job that started inside that window
    (`started`, a stamp): the project's own window stays in the registry when it is closed (its end is then the
    time of the close) and the last PAST_WINDOWS windows a new one replaced stay under `past`."""
    try:
        return allowed(name, project, path=path, now=now)
    except WinlabError:
        m = _get(load(path), name)
        inside = False
        for w in [m.get("window")] + list(m.get("past") or []):
            try:
                inside = (isinstance(w, dict) and w["project"] == project
                          and _parse(w["start"]) <= _parse(started) < _parse(w["end"]))
            except (ValueError, KeyError, TypeError):
                inside = False
            if inside:
                break
        if not inside:
            raise
        return dict(m, name=name)


def windows(path: Path | None = None, now: datetime.datetime | None = None) -> list[tuple[str, dict]]:
    """(name, window) of every open window now, by name; nothing when the registry cannot be read."""
    now = now or _now()
    try:
        machines = load(path)
    except WinlabError:
        return []
    return [(n, w) for n, w in ((n, open_window(m, now)) for n, m in sorted(machines.items())) if w]


def ending(path: Path | None = None, now: datetime.datetime | None = None,
           within: int = WARN_MINUTES) -> list[tuple[str, dict, int]]:
    """(name, window, minutes left) of every open window that ends within `within` minutes, by name (the owner
    status); nothing when the registry cannot be read."""
    now = now or _now()
    out = []
    for name, w in windows(path, now):
        left = _parse(w["end"]) - now
        if left <= datetime.timedelta(minutes=within):
            out.append((name, w, max(1, int(-(-left.total_seconds() // 60)))))
    return out


def notice_path(name: str, project: str) -> Path:
    """The notice of the window of `project` on machine `name`: winlab-NAME.CODE.json in <shared>/notices/."""
    from awb import rulesync

    return rulesync.notices_dir(config.paths()) / ("winlab-%s.%s.json" % (name, project))


def post_notice(name: str, project: str, end: str) -> bool:
    """Leave or replace the notice of the window of `project` on machine `name` for the sessions of that project
    (owner side, beside the input notices of awb import): the machine, the project code and the end, nothing else.
    False when it could not be stored; the window stands all the same."""
    from awb import rulesync

    if not (_matches(NAME_RE, name) and _matches(CODE_RE, project)):
        return False
    try:
        target = notice_path(name, project)
        with rulesync._directory(target.parent, create=True) as parent:
            rulesync._publish(parent, target.name, {"machine": name, "project": project, "end": end}, 0o640)
    except (OSError, ValueError):
        return False
    return True


def _window_end(name: str, code: str, root: Path) -> str | None:
    """The end of the window `code` holds on `name` now, from this user's registry or the lab broker; None when it
    holds none. A broker that cannot be reached raises."""
    session = _session_module()
    try:
        machine = session._allowed(name, code, root)
    except WinlabError:
        return None
    end = machine.get("end") or (machine.get("window") or {}).get("end")
    return end if isinstance(end, str) else None


def _window_warnings(p, session_id: str, root: Path) -> list[str]:
    from awb import rulesync

    code = Path(root).name
    if not _matches(CODE_RE, code):
        return []
    now = _now()
    folder = rulesync.notices_dir(p)
    try:
        names = sorted(n for n in os.listdir(folder) if NOTICE_RE.fullmatch(n))
    except OSError:
        return []
    mark_path = rulesync._mark(p, session_id)
    mark = rulesync._read_mark(mark_path)
    told = [x for x in (mark.get("winlab") or []) if isinstance(x, str)]
    out: list[str] = []
    changed = False
    for file in names:
        data = rulesync._read_mark(folder / file)
        name, project, end = data.get("machine"), data.get("project"), data.get("end")
        if project != code or not _matches(NAME_RE, name) or not isinstance(end, str):
            continue
        try:
            end_at = _parse(end)
        except ValueError:
            continue
        key = "%s@%s" % (name, end)
        if key in told or not end_at - datetime.timedelta(minutes=WARN_MINUTES) <= now < end_at:
            continue
        try:
            confirmed = _window_end(name, code, Path(root))
        except Exception:
            continue                    # the broker does not answer: ask again at the next prompt
        told.append(key)
        changed = True
        if confirmed != end:
            continue                    # closed or extended since: an extension leaves its own notice
        left = max(1, int(-(-(end_at - now).total_seconds() // 60)))
        out.append(WARNING % (name, code, _shown(end), left, name, code))
    if changed:
        mark["winlab"] = told[-50:]
        mark.setdefault("digest", rulesync.digest(root))
        rulesync._write_mark(mark_path, mark)
    return out


def window_warnings(p, session_id: str | None, root: Path | None) -> list[str]:
    """The prompt hook of a project session: one line for each window of its project that ends within WARN_MINUTES
    minutes, once per window end and session, after the window source confirmed that end. Nothing on any error."""
    if not session_id or root is None:
        return []
    from awb import rulesync

    try:
        return rulesync._session_locked(_window_warnings)(p, session_id, root) or []
    except Exception:
        return []


def online(port: int, timeout: float = ONLINE_TIMEOUT) -> bool:
    """True when something answers on 127.0.0.1:`port` with an SSH banner: the tunnel of a lab machine is up. No key
    and no login, nothing is sent."""
    try:
        with socket.create_connection((LOOPBACK, port), timeout=timeout) as s:
            s.settimeout(timeout)
            return s.recv(64).startswith(b"SSH-2.0-")
    except OSError:
        return False


def online_machines(path: Path | None = None, probe=None) -> list[tuple[str, dict]]:
    """(name, machine) of every registered machine whose tunnel answers now, by name; nothing when the registry
    cannot be read."""
    probe = probe or online
    try:
        machines = load(path)
    except WinlabError:
        return []
    return [(n, m) for n, m in sorted(machines.items()) if probe(m["port"])]


BROKER_SOCKET_ENV = "AWB_WINLAB_SOCKET"
BROKER_SOCKET = "/run/awb-winlab/broker.sock"
SENT_TIMEOUT = 10.0
SENT_MAX_ANSWER = 1024 * 1024
SENT_ROW_KEYS = ("machine", "project", "commands", "puts", "bytes", "unread", "refused", "last")
SENT_REFUSED_KEYS = ("time", "machine", "project", "op", "classes", "what")


def sent(path: Path | None = None, sock: str | None = None) -> dict | None:
    """What went out to the lab machines in the last days, as the lab broker recorded it (the exit check of WinLab,
    F5): {"rows": [...], "refused": [...]} with the keys SENT_ROW_KEYS and SENT_REFUSED_KEYS, or None when the
    broker does not answer, refuses (it serves the owner of the registry `path` only) or answers another shape.
    Numbers, machine names, project codes, class words and times only."""
    try:
        registry = str(path or registry_path())
    except Exception:
        return None
    s = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
    s.settimeout(SENT_TIMEOUT)
    try:
        s.connect(sock or os.environ.get(BROKER_SOCKET_ENV) or BROKER_SOCKET)
        s.sendall(json.dumps({"op": "sent", "registry": registry}).encode("utf-8") + b"\n")
        buf = bytearray()
        while b"\n" not in buf and len(buf) <= SENT_MAX_ANSWER:
            chunk = s.recv(1 << 16)
            if not chunk:
                break
            buf += chunk
        answer = jsonlimit.loads(bytes(buf).split(b"\n", 1)[0])
    except (OSError, ValueError, RecursionError):
        return None
    finally:
        s.close()
    try:
        return sent_shape(answer) if answer.get("ok") is True else None
    except (AttributeError, TypeError, ValueError, KeyError):
        return None


def sent_shape(answer: dict) -> dict:
    """{"rows", "refused"} of an answer of the op `sent`, every field in its fixed shape; ValueError otherwise."""
    rows, refused = answer["rows"], answer["refused"]
    if not isinstance(rows, list) or not isinstance(refused, list) or len(rows) > 200 or len(refused) > 200:
        raise ValueError("lists")
    for row in rows:
        if (set(row) != set(SENT_ROW_KEYS) or not NAME_RE.match(row["machine"]) or not CODE_RE.match(row["project"])
                or any(type(row[k]) is not int or not 0 <= row[k] < 1 << 60
                       for k in ("commands", "puts", "bytes", "unread", "refused"))
                or not SENT_TIME_RE.match(row["last"])):
            raise ValueError("row")
    for row in refused:
        if (set(row) != set(SENT_REFUSED_KEYS) or not SENT_TIME_RE.match(row["time"])
                or not NAME_RE.match(row["machine"]) or not CODE_RE.match(row["project"])
                or row["op"] not in ("run", "put_chunk", "get_chunk", "stat")
                or not re.fullmatch(r"[a-z, -]{1,80}", row["classes"])
                or row["what"] not in ("command", "file", "path")):
            raise ValueError("refused")
    return {"rows": rows, "refused": refused}


SENT_TIME_RE = re.compile(r"^\d{4}-\d\d-\d\dT\d\d:\d\d:\d\dZ$")


# --------------------------------------------------------------------------- the egress rule (F5 variant C1)

EGRESS_STATES = ("on", "missing", "changed", "unknown")
"""What the host knows of the block rule that takes the internet from the lab account of a machine (setup.ps1, the
owner's word of 2026-11-28, "C - C1"): on (there and untouched since setup), missing (setup with the rule never
ran on that laptop), changed (off, wrong or touched after setup ran: a session did it, or he did) or unknown (never
read). The rule is a latch: the lab account is an administrator. `changed` refuses the next open until setup.ps1 ran
on the laptop again."""
EGRESS_TIMEOUT = 150.0
NO_INTERNET = ("The lab account has no internet on the machine (its egress rule): a command or a job cannot download "
               "there. A file from the internet comes through the host: awb lab obs fetch URL FILE, then awb winlab "
               "put. A file behind a login is the owner's download; ask him.")
"""What the help of run and start says (D of the owner's word of 2026-11-28: no allow exception in the rule)."""
EGRESS_KEYS = ("rule", "off", "events", "last", "set", "now")


def _owner_broker(request: dict, timeout: float, sock: str | None = None) -> dict | None:
    """The answer of the lab broker to an op of the owner (no key token; the broker knows him by his uid and the
    registry path of the call), or None when it does not answer."""
    s = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
    s.settimeout(timeout)
    try:
        s.connect(sock or os.environ.get(BROKER_SOCKET_ENV) or BROKER_SOCKET)
        s.sendall(json.dumps(request).encode("utf-8") + b"\n")
        buf = bytearray()
        while b"\n" not in buf and len(buf) <= SENT_MAX_ANSWER:
            chunk = s.recv(1 << 16)
            if not chunk:
                break
            buf += chunk
        answer = jsonlimit.loads(bytes(buf).split(b"\n", 1)[0])
        return answer if isinstance(answer, dict) else None
    except (OSError, ValueError, RecursionError):
        return None
    finally:
        s.close()


def egress_read(name: str, path: Path | None = None, sock: str | None = None) -> dict | None:
    """What the lab broker read on the machine `name` (its op `egress`): {"rule": on, wrong or missing, "off": the
    firewall profiles switched off, "events": the changes of the rule in the last 30 days or -1, "last": the time
    of the newest, "set": the mark of the last setup.ps1 run, "now"}; None when the broker or the machine does not
    answer or answers another shape."""
    try:
        registry = str(path or registry_path())
    except Exception:
        return None
    answer = _owner_broker({"op": "egress", "machine": name, "registry": registry}, EGRESS_TIMEOUT, sock)
    found = answer.get("egress") if answer and answer.get("ok") is True else None
    try:
        if (set(found) != set(EGRESS_KEYS) or found["rule"] not in ("on", "wrong", "missing")
                or type(found["off"]) is not int or type(found["events"]) is not int
                or not _matches(SENT_TIME_RE, found["now"])
                or any(found[k] is not None and not _matches(SENT_TIME_RE, found[k]) for k in ("last", "set"))):
            return None
    except TypeError:
        return None
    return found


def egress_judge(before: dict | None, read: dict | None, at: str) -> dict:
    """The entry `egress` of a machine after a read: its state, the host time of the read, whether the rule was ever
    seen on and the laptop time of the newest change. Without a read the entry stays as it was."""
    if read is None:
        return before or {"state": "unknown", "at": at, "seen_on": False, "last": None}
    ok = read["rule"] == "on" and read["off"] == 0
    touched = read["last"] is not None and (read["set"] is None or read["last"] > read["set"])
    seen_on = bool(before and before["seen_on"]) or ok
    if ok and not touched:
        state = "on"
    elif touched or read["set"] is not None or (before and before["seen_on"]):
        state = "changed"
    else:
        state = "missing"
    return {"state": state, "at": at, "seen_on": seen_on, "last": read["last"] if touched else None}


def egress_line(name: str, entry: dict | None, read: bool = True) -> str:
    """One line on the egress rule of a machine, for the open and close commands, the status and the console."""
    state = (entry or {}).get("state", "unknown")
    if state == "on":
        line = "%s egress rule: on, the lab account has no internet" % name
    elif state == "missing":
        line = ("%s egress rule: MISSING, the lab account can reach the internet: run setup.ps1 on the laptop "
                "(awb winlab bootstrap %s)" % (name, name))
    elif state == "changed":
        when = ", last change %s laptop time" % _shown(entry["last"]) if entry.get("last") else ""
        line = ("%s egress rule: CHANGED since setup (off, wrong or touched%s): run setup.ps1 on the laptop again "
                "(awb winlab bootstrap %s)" % (name, when, name))
    else:
        line = "%s egress rule: not read yet" % name
    if not read and state != "unknown":
        line += " [not read now: the machine or the lab broker does not answer; seen %s]" % _shown(entry["at"])
    return line


@_transaction
def _egress_save(name: str, entry: dict, *, path: Path | None = None) -> None:
    machines = load(path)
    if name in machines:
        machines[name]["egress"] = entry
        save(machines, path)


def egress_check(name: str, *, path: Path | None = None, now: datetime.datetime | None = None,
                 reader=None) -> tuple[str, str]:
    """Read the egress rule of `name` through the lab broker, keep what was seen in the registry and give (state,
    line). Called by `awb winlab open` before the window opens and by `close` after it closed. `reader(name)`
    stands in for `egress_read` in the tests."""
    _owner_user()
    before = _get(load(path), name).get("egress")
    read = (reader or (lambda n: egress_read(n, path)))(name)
    entry = egress_judge(before, read, _stamp(now or _now()))
    if read is not None:
        _egress_save(name, entry, path=path)
    return entry["state"], egress_line(name, entry, read is not None)


def egress_rows(path: Path | None = None) -> list[dict]:
    """{"machine", "state", "at"} of every registered machine, by name: what the last open or close saw of its
    egress rule. Nothing when the registry cannot be read."""
    try:
        machines = load(path)
    except WinlabError:
        return []
    return [{"machine": n, "state": (m.get("egress") or {}).get("state", "unknown"),
             "at": (m.get("egress") or {}).get("at")} for n, m in sorted(machines.items())]


def list_lines(path: Path | None = None, now: datetime.datetime | None = None) -> list[str]:
    now = now or _now()
    machines = load(path)
    if not machines:
        return ["no lab machine registered (the owner: awb winlab add NAME --port PORT --fingerprint SHA256:... "
                "--no-customer-data)"]
    rows = [["machine", "port", "fingerprint", "registered", "window", "end"]]
    for name, m in sorted(machines.items()):
        w = m.get("window")
        if not w:
            window, end = "none", "-"
        elif now < _parse(w["end"]):
            left = int((_parse(w["end"]) - now).total_seconds() // 60)
            window, end = "open for %s" % w["project"], "%s (%d min left)" % (_shown(w["end"]), left)
        else:
            window, end = "ended for %s" % w["project"], _shown(w["end"])
        rows.append([name, str(m["port"]), m["fingerprint"], m["registered"], window, end])
    widths = [max(len(r[i]) for r in rows) for i in range(len(rows[0]))]
    return ["  ".join(c.ljust(widths[i]) for i, c in enumerate(r)).rstrip() for r in rows]


# --------------------------------------------------------------------------- the scripts for the laptop (part 2)


def _public_key(path: str, option: str) -> tuple[str, str]:
    """(type, base64) of the one OpenSSH public key in the file at `path`; the comment is dropped. A refusal names
    the option, never a line of the file."""
    try:
        text = Path(path).read_text(encoding="ascii")
    except FileNotFoundError:
        raise WinlabError("%s: there is no file at the path given" % option) from None
    except (OSError, UnicodeDecodeError):
        raise WinlabError("%s: the file cannot be read as a public key" % option) from None
    if "PRIVATE KEY" in text:
        raise WinlabError("%s: the file is a private key, give its .pub file" % option)
    lines = [ln for ln in text.splitlines() if ln.strip() and not ln.lstrip().startswith("#")]
    parts = lines[0].split() if len(lines) == 1 else []
    if len(parts) < 2 or parts[0] not in KEY_TYPES:
        raise WinlabError("%s: the file is not one OpenSSH public key (ssh-ed25519 AAAA...)" % option)
    try:
        blob = base64.b64decode(parts[1], validate=True)
    except ValueError:
        blob = b""
    # the blob is length-prefixed fields to its last byte, the first one the type
    fields, at = [], 0
    while at + 4 <= len(blob):
        size = int.from_bytes(blob[at:at + 4], "big")
        fields.append(blob[at + 4:at + 4 + size])
        at += 4 + size
    if at != len(blob) or len(fields) < 2 or fields[0] != parts[0].encode("ascii"):
        raise WinlabError("%s: the key in the file is damaged" % option)
    return parts[0], parts[1]


def _script(file_name: str, values: dict[str, str]) -> str:
    """A template of awb/winlab/ with its @@PLACEHOLDERS@@ filled; one left unfilled refuses the script."""
    try:
        text = (SCRIPTS / file_name).read_text(encoding="ascii")
    except (OSError, UnicodeDecodeError):
        raise WinlabError("the template awb/winlab/%s cannot be read" % file_name) from None
    for key, value in values.items():
        text = text.replace("@@%s@@" % key, value)
    if PLACEHOLDER_RE.search(text):
        raise WinlabError("the template awb/winlab/%s has a placeholder no value fills" % file_name)
    return text


def bootstrap(name: str, host_key: str, tunnel: str | None, *, port: int | None = None, account: str = ACCOUNT,
              server_key: str = SERVER_KEY, ssh_port: int = 22, path: Path | None = None) -> str:
    """setup.ps1 for the lab laptop `name`: the host's public key (`host_key`, a .pub file) logs on to the local
    account, the laptop's tunnel goes to `tunnel` (USER@HOST with HOST a DNS name, never an address; without it
    awb-winlab@ the winlab_host line of the host file; port `ssh_port`) and pins the host's server key
    (`server_key`, a .pub file). The loopback port is the registered one; a machine that is not registered yet (the
    fingerprint comes from this script) needs `port`. Nothing is written."""
    _owner_only()
    if not NAME_RE.fullmatch(name or ""):
        raise WinlabError("a machine name is 2 to 31 small letters, digits and -, a letter first (lab-1)")
    machines = load(path)
    if name in machines:
        if port is not None and port != machines[name]["port"]:
            raise WinlabError("%s is registered with port %d, not %d" % (name, machines[name]["port"], port))
        port = machines[name]["port"]
    if port is None:
        raise WinlabError("%s is not registered yet: give its loopback port with --port" % name)
    if not isinstance(port, int) or not PORT_MIN <= port <= PORT_MAX:
        raise WinlabError("the port of a machine is a loopback port from %d to %d" % (PORT_MIN, PORT_MAX))
    for other, m in machines.items():
        if other != name and m["port"] == port:
            raise WinlabError("port %d is the port of %s already" % (port, other))
    if not ACCOUNT_RE.fullmatch(account or ""):
        raise WinlabError("the local account is 2 to 20 small letters, digits and -, a letter first (%s)" % ACCOUNT)
    if tunnel is None:
        tunnel = tunnel_default()
    if tunnel is None:
        raise WinlabError("give --tunnel %s@HOST or the line %s = HOST in /etc/awb/paths.conf: HOST is the DNS name "
                          "of the Workbench host" % (TUNNEL_USER, TUNNEL_HOST_KEY))
    user, _, host = tunnel.partition("@")
    if not USER_RE.fullmatch(user) or not HOST_RE.fullmatch(host):
        raise WinlabError("--tunnel reads USER@HOST: the account and the DNS name of the Workbench host")
    if re.fullmatch(r"[0-9.]+", host) or ":" in host:
        raise WinlabError("--tunnel names an address: give the DNS name of the Workbench host (%s of the host file); "
                          "an address stays in the laptop's task after the host moves" % TUNNEL_HOST_KEY)
    if not isinstance(ssh_port, int) or not 1 <= ssh_port <= 65535:
        raise WinlabError("the SSH port of the host is 1 to 65535")
    key_type, key = _public_key(host_key, "--host-key")
    server_type, server = _public_key(server_key, "--server-key")
    known = host if ssh_port == 22 else "[%s]:%d" % (host, ssh_port)
    return _script("setup.ps1", {
        "MACHINE": name, "PORT": str(port), "ACCOUNT": account, "TUNNEL": tunnel, "TUNNEL_USER": user,
        "SSH_PORT": str(ssh_port), "HOST_KEY": "%s %s awb-winlab-host" % (key_type, key),
        "KNOWN_HOST": "%s %s %s" % (known, server_type, server)})


def removal_script(name: str) -> str:
    """remove.ps1 for the lab laptop `name`; it reads what to remove from the state.txt setup.ps1 left there."""
    _owner_only()
    if not NAME_RE.fullmatch(name or ""):
        raise WinlabError("a machine name is 2 to 31 small letters, digits and -, a letter first (lab-1)")
    return _script("remove.ps1", {"MACHINE": name})


# --------------------------------------------------------------------------- command line

SESSION_COMMANDS = ("run", "start", "status", "log", "stop", "wait", "put", "get")
"""The commands of a project session on a machine (part 3, awb/winlabsession.py)."""


def _session_module():
    """awb/winlabsession.py, loaded by name: it reads the paste rules and the checks, which no unit imports, so the
    owner status that imports this module keeps out of it (deploy.DYNAMIC)."""
    import importlib

    return importlib.import_module("awb.winlabsession")


def _broker_module():
    """awb/tcp/winbroker.py, the lab broker of part 4, loaded by name for `awb winlab serve` only."""
    import importlib

    return importlib.import_module("awb.tcp.winbroker")


def main(argv: list[str] | None = None) -> int:
    from awb.cli import SafeParser

    ap = SafeParser(prog="awb winlab", description="The owner's Windows lab machines, the windows in which a "
                                                   "project may use one and the commands, jobs and files of a project "
                                                   "session there.")
    sub = ap.add_subparsers(dest="command")
    a = sub.add_parser("add", help="register a lab machine (owner side, his own terminal)")
    a.add_argument("name")
    a.add_argument("--port", type=int, required=True, help="its loopback port, %d to %d" % (PORT_MIN, PORT_MAX))
    a.add_argument("--fingerprint", required=True, help="its pinned host key, SHA256:... as ssh-keygen -l prints it")
    a.add_argument("--no-customer-data", action="store_true",
                   help="your statement that the machine holds no customer data (required)")
    a.add_argument("--account", default=ACCOUNT,
                   help="the local account on the laptop, as bootstrap --account made it (default %s)" % ACCOUNT)
    o = sub.add_parser("open", help="a window in which one project may use the machine; it ends by itself; for the "
                                    "project that holds the open window it extends that window (owner side: his "
                                    "terminal or the desk on his word, never the work user)")
    o.add_argument("name")
    span = o.add_mutually_exclusive_group(required=True)
    span.add_argument("--minutes", type=int, help="1 to %d from now" % MINUTES_MAX)
    span.add_argument("--until", metavar="HH:MM",
                      help="the end in German time (Europe/Berlin), today or tomorrow when it has passed (at most "
                           "%d minutes from now); the answer names the end with its zone" % MINUTES_MAX)
    o.add_argument("--project", required=True, help="the project code, tcp-xxxx")
    e = sub.add_parser("extend", help="give the open window of a machine the end N minutes from now, never an "
                                      "earlier one (owner side: his terminal or the desk on his word)")
    e.add_argument("name")
    e.add_argument("--minutes", type=int, required=True, help="1 to %d from now, as open" % MINUTES_MAX)
    c = sub.add_parser("close", help="end the window of a machine now (owner side: his terminal or the desk on his "
                                      "word)")
    c.add_argument("name")
    r = sub.add_parser("remove", help="forget a lab machine and its window and print remove.ps1 for the laptop "
                                      "(owner side, his own terminal)")
    r.add_argument("name")
    r.add_argument("--script-only", action="store_true",
                   help="print remove.ps1 and keep the machine registered (also for a machine never registered)")
    sub.add_parser("list", help="the machines, their window and its end")
    b = sub.add_parser("bootstrap", help="print setup.ps1, which the owner runs once on the laptop as administrator "
                                         "(owner side, his own terminal)")
    b.add_argument("name")
    b.add_argument("--host-key", required=True, help="the .pub file of the key the host logs on to the laptop with")
    b.add_argument("--tunnel", help="USER@HOST: the account on the Workbench host the laptop's tunnel logs on to "
                                    "and the host's DNS name, never an address (default %s@ the line %s of "
                                    "/etc/awb/paths.conf)" % (TUNNEL_USER, TUNNEL_HOST_KEY))
    b.add_argument("--port", type=int, help="the loopback port, for a machine that is not registered yet")
    b.add_argument("--account", default=ACCOUNT, help="the local account on the laptop (default %s)" % ACCOUNT)
    b.add_argument("--server-key", default=SERVER_KEY,
                   help="the .pub file of the host's own SSH server key the laptop pins (default %s)" % SERVER_KEY)
    b.add_argument("--ssh-port", type=int, default=22, help="the SSH port of the host (default 22)")
    for name, what in (("run", "run a PowerShell command on the machine and print its output (project session, part "
                               "3)"),
                       ("start", "start a long PowerShell job on the machine as a scheduled task; prints its job id "
                                 "(project session)")):
        s = sub.add_parser(name, help=what, epilog=NO_INTERNET)
        s.add_argument("name")
        s.add_argument("powershell", nargs="*", metavar="POWERSHELL",
                       help="the PowerShell command, after -- (awb winlab %s lab-1 -- Get-VM)" % name)
        s.add_argument("--vm", help="run it in this VM with PowerShell Direct; the machine reads the guest credential "
                                    "itself")
        if name == "run":
            s.add_argument("--timeout", type=int, default=300, help="seconds the command may take (default 300)")
    for name, what in (("status", "running, ended with its exit code, stopped, lost or machine offline"),
                       ("log", "the new part of the job's log, also appended to notes/winlab/jobs/JOB.log"),
                       ("stop", "end the job")):
        s = sub.add_parser(name, help="%s (project session)" % what)
        s.add_argument("job", help="the job id awb winlab start printed")
    s = sub.add_parser("wait", help="block until the job is no longer running and print its end state, asking "
                                    "again after 2 s, 4 s and so on up to 60 s (project session)")
    s.add_argument("job", help="the job id awb winlab start printed")
    s.add_argument("--timeout", type=int, default=3600, help="seconds to wait at most (default 3600)")
    s = sub.add_parser("put", help="a file of the project's winlab-out/ to the machine, in chunks that resume, the "
                                   "SHA-256 compared (project session)")
    s.add_argument("file")
    s.add_argument("winpath", help="the whole path on the machine, C:\\lab\\file.txt")
    s.add_argument("--machine", help="the machine, when the project holds windows on two")
    s.add_argument("--overwrite", action="store_true", help="replace WINPATH on the machine when it exists")
    s = sub.add_parser("get", help="a file of the machine into the project, in chunks that resume, the SHA-256 "
                                   "compared (project session)")
    s.add_argument("winpath", help="the whole path on the machine, C:\\lab\\file.txt")
    s.add_argument("file")
    s.add_argument("--machine", help="the machine, when the project holds windows on two")
    s.add_argument("--overwrite", action="store_true", help="replace FILE when it exists")
    s.add_argument("--recheck", action="store_true",
                   help="compare the SHA-256 of the part a get kept (a kill or a signal cut it off) and publish it, "
                        "without a transfer")
    s = sub.add_parser("serve", help="run the lab broker, the one way to the lab machines (root, under its unit)")
    s.add_argument("--socket", help="its Unix socket (default /run/awb-winlab/broker.sock)")
    s.add_argument("--key", help="the host's private key for the lab machines (default /etc/awb/winlab/id_ed25519)")
    s.add_argument("--sent", help="its file of what went out to the machines (default /var/lib/awb-winlab/sent.log)")
    argv = list(sys.argv[1:] if argv is None else argv)
    tail = None
    if argv[:1] and argv[0] in SESSION_COMMANDS and "--" in argv:
        # what follows -- is the PowerShell text, whatever it looks like
        cut = argv.index("--")
        argv, tail = argv[:cut], argv[cut + 1:]
    try:
        args = ap.parse_args(argv)
    except SystemExit as exc:
        return 0 if exc.code in (0, None) else 2
    if args.command is None:
        ap.print_usage(sys.stderr)
        return 2
    if args.command in SESSION_COMMANDS:
        return _session_module().main(args, tail)
    if args.command == "serve":
        return _broker_module().main(args)
    try:
        if args.command == "add":
            print(add(args.name, args.port, args.fingerprint, args.no_customer_data, account=args.account))
        elif args.command == "open":
            # F5 variant C1: the block rule of the lab account is read before the window opens; a rule that was
            # changed since setup refuses it, a missing one is a warning
            state, line = egress_check(args.name)
            if state == "changed":
                raise WinlabError(line + ": the window was not opened")
            print(open_(args.name, args.minutes, args.project, until=args.until,
                        extend=True))
            if state != "unknown":      # a rule that was never read (no broker, a machine not set up yet): no line
                print(line)
        elif args.command == "extend":
            print(extend(args.name, args.minutes))
        elif args.command == "close":
            print(close(args.name))
            state, line = egress_check(args.name)
            if state != "unknown":
                print(line)
        elif args.command == "remove":
            # the script alone on standard output, so `> remove.ps1` takes it; the registry line goes to stderr
            script = removal_script(args.name)
            line = None if args.script_only else remove(args.name)
            sys.stdout.write(script)
            print(line or "remove.ps1 for %s printed; the machine stays registered" % args.name, file=sys.stderr)
        elif args.command == "list":
            session = _session_module()
            if session._local_registry():
                print("\n".join(list_lines()))
            else:               # a session of the work user: the broker answers for its own project
                print("\n".join(session.session_list()))
        elif args.command == "bootstrap":
            sys.stdout.write(bootstrap(args.name, args.host_key, args.tunnel, port=args.port, account=args.account,
                                       server_key=args.server_key, ssh_port=args.ssh_port))
            print("setup.ps1 for %s printed: run it once on the laptop as administrator, powershell -NoProfile "
                  "-ExecutionPolicy Bypass -File .\\setup.ps1" % args.name, file=sys.stderr)
    except WinlabError as err:
        print("awb winlab: %s" % err, file=sys.stderr)
        return 1
    except OSError as err:
        print("awb winlab: %s (operating system error)" % type(err).__name__, file=sys.stderr)
        return 1
    return 0
