"""`awb host clients`: the Claude Code command lines of this host, their version and the end of their login.

A login of a claude.ai account ends after some weeks whether the client is used or not, and only the owner renews it, in
his browser. On 2026-12-12 the login of the work user was hours from its end and nothing had said so. The regular
check of the host (`sudo awb host watch --write`, root) asks, every EVERY_HOURS, each client for its version and for
`claude auth status --text` as its own user and writes the answer here; the console, the board and the owner's list
read it and warn WARN_DAYS before the end.

    awb host clients [--json]      the table of the last check

A row is {"user": "owner" | "work" | "build", "version", "updated", "from", "until", "state"}. The client names two
dates (between A and B): `from` is the first day the login may end, `until` the last. `updated` is the day its program
file was written. state: ok; soon (from is less than WARN_DAYS away); over (until is past, or the client says it is
not signed in while the work user or the build user needs the login); off (the owner's client without a login: he
works in the desktop app, which has its own); unknown (signed in, no date: a client before 2.1.318 names none);
silent (no answer). The build client is pinned by version and digest in seal/setup.sh (BUILD_CLIENT_VERSION), so it
never changes under a running build; BUILD_DAYS after it was installed `old_build` asks development to raise the pin
(it stood on one version from October to 2026-12-12, until the owner asked why).

Only the sign-in line and the version are taken from the answers. The account, the organisation, a token or a
credential file is never read, kept or printed.
"""
from __future__ import annotations

import datetime as dt
import json
import os
import pwd
import re
import subprocess
import tempfile
from pathlib import Path

from awb import config
from awb import jsonlimit

NAME = "clients.json"                   # beside the state of the host watch
WARN_DAYS = 7
BUILD_DAYS = 30
EVERY_HOURS = 12                        # a login ends once in weeks; while one needs him each run of the host check asks
TIMEOUT = 30
STATE_MAX = 16 * 1024
USERS = ("owner", "work", "build")
STATES = ("ok", "soon", "over", "off", "unknown", "silent")
KEYS = {"user", "version", "updated", "from", "until", "state"}
BUILD_CLIENT = "/opt/claude-build/bin/claude"
VERSION_RE = re.compile(r"^\d{1,4}\.\d{1,4}\.\d{1,6}$")
DAY_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")
TIME_RE = re.compile(r"^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}Z$")
_SIGN_IN = re.compile(r"^\s*Sign-in (?:ends|may have ended)\b(.*)$", re.M | re.I)
_DAY = re.compile(r"\b(\d{4}-\d{2}-\d{2})\b")


def state_path() -> Path:
    from awb import hostwatch

    return hostwatch.state_path().with_name(NAME)


def accounts(conf: dict | None = None) -> list[tuple[str, str, str]]:
    """(role, account, program) of the clients of this host, from the host file; an account that is not there is
    left out."""
    conf = config.host_conf() if conf is None else conf
    out = []
    for role, key in (("owner", "owner"), ("work", "work_user"), ("build", "build_user")):
        name = conf.get(key, "")
        try:
            home = pwd.getpwnam(name).pw_dir if name else ""
        except KeyError:
            home = ""
        if home:
            out.append((role, name, BUILD_CLIENT if role == "build" else home + "/.local/bin/claude"))
    return out


def dates(text: str, today: dt.date) -> tuple[str | None, str | None]:
    """The first and the last day the login may end, from the sign-in line of `claude auth status --text`."""
    m = _SIGN_IN.search(text)
    if not m:
        return None, None
    days = []
    for d in _DAY.findall(m.group(1)):
        try:
            days.append(dt.date.fromisoformat(d))
        except ValueError:
            continue
    if not days:
        return today.isoformat(), None
    first = today if re.search(r"any day now|may have ended", m.group(0), re.I) else min(days)
    return min(first, max(days)).isoformat(), max(days).isoformat()


def judge(role: str, text: str | None, today: dt.date) -> tuple[str, str | None, str | None]:
    """(state, from, until) of one answer of `claude auth status --text`; None is no answer."""
    if text is None:
        return "silent", None, None
    if re.search(r"\bnot logged in\b", text, re.I):
        return ("off" if role == "owner" else "over"), None, None
    first, last = dates(text, today)
    if first is None:
        return ("unknown" if re.search(r"^\s*Login method:", text, re.M | re.I) else "silent"), None, None
    if last is not None and last < today.isoformat():
        return "over", first, last
    soon = (dt.date.fromisoformat(first) - today).days < WARN_DAYS
    return ("soon" if soon else "ok"), first, last


def _ask(account: str, program: str, args: list[str], run) -> str | None:
    """The answer of the client run as its own account with an empty environment; None without one."""
    try:
        home = pwd.getpwnam(account).pw_dir
        res = run(["runuser", "-u", account, "--", "env", "-i", "HOME=" + home, "PATH=/usr/bin:/bin",
                   "DISABLE_AUTOUPDATER=1", program, *args],
                  capture_output=True, text=True, timeout=TIMEOUT, stdin=subprocess.DEVNULL, cwd="/")
    except (KeyError, OSError, ValueError, subprocess.SubprocessError):
        return None
    return (res.stdout or "") + "\n" + (res.stderr or "")


def _updated(program: str, version: str | None) -> str | None:
    """The day the program file was written; of the build client the pinned file behind its wrapper."""
    path = Path(program)
    if program == BUILD_CLIENT and version:
        path = Path(program).parents[1] / "versions" / version
    try:
        return dt.datetime.fromtimestamp(os.stat(path).st_mtime, dt.timezone.utc).strftime("%Y-%m-%d")
    except OSError:
        return None


def collect(now: dt.datetime | None = None, run=subprocess.run, who=None) -> dict:
    now = now or dt.datetime.now(dt.timezone.utc)
    rows = []
    for role, account, program in (accounts() if who is None else who):
        word = ((_ask(account, program, ["--version"], run) or "").split() or [""])[0]
        version = word if VERSION_RE.match(word) else None
        text = _ask(account, program, ["auth", "status", "--text"], run) if version else None
        state, first, last = judge(role, text, now.date())
        rows.append({"user": role, "version": version, "updated": _updated(program, version), "from": first,
                     "until": last, "state": state})
    return {"written": now.astimezone(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"), "rows": rows}


def view_ok(v) -> bool:
    """The fixed shape of the state file and of the status field `clients`: words, versions, days and a time."""
    if (not isinstance(v, dict) or set(v) != {"written", "rows"} or not isinstance(v["rows"], list)
            or len(v["rows"]) > len(USERS)
            or not (v["written"] is None or (isinstance(v["written"], str) and TIME_RE.match(v["written"])))):
        return False
    for r in v["rows"]:
        if (not isinstance(r, dict) or set(r) != KEYS or r["user"] not in USERS or r["state"] not in STATES
                or not (r["version"] is None or (isinstance(r["version"], str) and VERSION_RE.match(r["version"])))
                or not all(r[k] is None or (isinstance(r[k], str) and DAY_RE.match(r[k]))
                           for k in ("updated", "from", "until"))):
            return False
    return True


def write(view: dict, path: Path | None = None) -> None:
    path = path or state_path()
    if not view_ok(view):
        raise ValueError("the clients state has an unexpected shape")
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(prefix=".clients.", dir=path.parent)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as fh:
            fh.write(json.dumps(view, sort_keys=True, indent=1) + "\n")
        os.chmod(tmp, 0o644)
        os.replace(tmp, path)
    except BaseException:
        if os.path.exists(tmp):
            os.unlink(tmp)
        raise


def read(path: Path | None = None) -> dict:
    """The last check, checked field by field; no rows when there is none."""
    try:
        fd = os.open(str(path or state_path()), os.O_RDONLY | os.O_NOFOLLOW | os.O_CLOEXEC)
        with os.fdopen(fd, "rb") as fh:
            raw = fh.read(STATE_MAX + 1)
        view = jsonlimit.loads(raw) if len(raw) <= STATE_MAX else None
        if view_ok(view):
            return view
    except (OSError, ValueError, TypeError, RecursionError):
        pass
    return {"written": None, "rows": []}


def due(view: dict, now: dt.datetime | None = None) -> bool:
    """Is it time to ask the clients again: no check yet, the last one EVERY_HOURS old, or a warning stands (so it
    goes away minutes after he signed in)."""
    if not view["written"] or not view["rows"] or warnings(view):
        return True
    last = dt.datetime.strptime(view["written"], "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=dt.timezone.utc)
    return not dt.timedelta(0) <= (now or dt.datetime.now(dt.timezone.utc)) - last < dt.timedelta(hours=EVERY_HOURS)


def login_command(role: str, conf: dict | None = None) -> str:
    """The one line he runs on this host as the owner to renew a login; the client prints a link for his browser."""
    for r, account, program in accounts(conf):
        if r == role:
            if role == "owner":
                return "%s auth login" % program
            return "cd /tmp && sudo -u %s -H %s %s" % (account, program, "login" if role == "build" else "auth login")
    return ""


def warnings(view: dict, conf: dict | None = None) -> list[tuple[str, str]]:
    """(role, words) per client whose login needs him. While the builds run on the key (build_model = key in the host
    file) the login of the build user is not used and its end is in the table only."""
    conf = config.host_conf() if conf is None else conf
    out = []
    for r in view["rows"]:
        if r["user"] == "build" and conf.get("build_model") == "key" and r["state"] in ("soon", "over"):
            continue
        if r["state"] == "soon":
            by = r["until"] or r["from"]
            out.append((r["user"], "the Claude login of the %s user ends by %s, possibly from %s: sign in again"
                        % (r["user"], by, r["from"])))
        elif r["state"] == "over":
            out.append((r["user"], "the Claude login of the %s user has ended: sign in again" % r["user"]))
        elif r["state"] == "silent":
            out.append((r["user"], "the Claude client of the %s user gives no answer about its login" % r["user"]))
    return out


def old_build(view: dict, today: dt.date | None = None) -> str:
    """The words for development when the pinned build client is older than BUILD_DAYS, else ""."""
    today = today or dt.datetime.now(dt.timezone.utc).date()
    for r in view["rows"]:
        if r["user"] == "build" and r["version"] and r["updated"]:
            days = (today - dt.date.fromisoformat(r["updated"])).days
            if days > BUILD_DAYS:
                return "the build client %s is %d days old: raise BUILD_CLIENT_VERSION in seal/setup.sh" % (
                    r["version"], days)
    return ""


def show(view: dict) -> str:
    if not view["rows"]:
        return "no check yet: sudo awb host watch --write"
    lines = ["%-6s %-10s %-11s %-25s %s" % ("user", "version", "updated", "login ends", "state")]
    for r in view["rows"]:
        ends = "-" if not r["from"] else r["from"] if r["until"] in (None, r["from"]) \
            else "%s .. %s" % (r["from"], r["until"])
        lines.append("%-6s %-10s %-11s %-25s %s" % (r["user"], r["version"] or "-", r["updated"] or "-", ends,
                                                    r["state"]))
    return "\n".join(lines + ["checked %s" % view["written"]])
