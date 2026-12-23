"""`awb host watch`: the regular check of the installed host against the live release, and of the awb units.

Two faults went unseen for weeks in 2026: a file only the full seal writes kept its old form after the code changed
(the sudoers line of the pdf extraction, six weeks of failed imports), and a timer's job failed on every run while
its only voice was the journal (the owner status, three days of a frozen console). This check looks for both and
writes what it finds where the owner reads it.

    sudo awb host watch            print the findings, write nothing
    sudo awb host watch --write    write them to /var/lib/awb-host-watch/state.json (awb-host-watch.timer, root,
                                   every 15 minutes)
    awb host clients [--json]      the Claude Code clients of this host and the end of their logins (awb/clients.py)

Drift. The plan of the full seal (`seal/setup.sh --dry-run` of the live release) names every file the seal writes
with its content, mode and owner (`+ write`), every file it copies (`+ install SRC DST`), every line it appends
(`+ append to FILE: LINE`) and every account it would still make (`+ useradd`, `+ groupadd`, `+ usermod`,
`+ gpasswd`: on a sealed host the plan skips an account that is there). Each is compared with the host. A finding
is a row {"path", "what", "repair", "since", "seen"}: what is missing, content, mode or account; repair is deploy
when the plan of `--update` carries the same target (the next `sudo awb deploy` writes it) and seal when only the
full seal does. A drift row counts for the readers from its second check on (SEEN): the check that a deploy starts
runs before the deploy's later steps.

Units. Every awb-*.service but the build task units (the build line of the board has those) whose last run failed
is a row {"unit", "result", "since"}; a unit that is starting again stays on the list until a run of it succeeds.
Every awb-*.timer that is not enabled or not active is a row with the word of its state. A transient timer
(systemd-run --on-calendar) has no unit file to enable: while it is active it is no finding.

Access. The owner writes into the tree of the work user: the shared side, the outbox, the input and the deliverables
of a project. A file or folder he wrote there that the work user cannot read (another group, or no group read bit:
the weekly refresh wrote wipe.tsv and its price snapshots mode 600 from 2026-11-21 on, a release of pictures made a
folder of his own group) is counted per area: {"area": "refresh/2026-11-28", "count": 3}. So is a deliverable of
the work user that its group cannot read, since the owner's put reads it. Hidden entries (locks, the seen marks of
a session) and handles.json are private on purpose and left out.

The state file is root's, mode 644: unit names, fixed paths of the host, words and times, never a name, a value
or a line of a file. The readers (the owner console through owner-actions, `awb board show`, the owner's list)
check each field again (`read`) and say so when the file is older than STALE_MINUTES: a check that stopped running
is a finding of its own.
"""
from __future__ import annotations

import datetime as dt
import json
import os
import pwd
import re
import shlex
import stat
import subprocess
import sys
import tempfile
from pathlib import Path

from awb import codes
from awb import config
from awb import jsonlimit

STATE = Path("/var/lib/awb-host-watch/state.json")
STATE_ENV = "AWB_HOST_WATCH"            # another file for the tests
TIMER = Path("/etc/systemd/system/awb-host-watch.timer")
OPT = Path("/opt/tcp-awb")
STALE_MINUTES = 45
SEEN = 2
ROWS_MAX = 50
STATE_MAX = 64 * 1024
PLAN_TIMEOUT = 120
WHATS = ("missing", "content", "mode", "account")
REPAIRS = ("deploy", "seal")
RESULTS = ("exit-code", "timeout", "signal", "core-dump", "watchdog", "start-limit-hit", "resources",
           "oom-kill", "protocol", "failed")
TIMER_WORDS = ("disabled", "inactive", "failed", "missing")
UNIT_RE = re.compile(r"^awb-[a-z0-9@-]{1,60}\.(?:service|timer)$")
PATH_RE = re.compile(r"^/[A-Za-z0-9._@/+-]{1,200}$")
AREA_RE = re.compile(r"^[A-Za-z0-9._-]{1,80}(?:/[A-Za-z0-9._-]{1,80})?$")
ACCESS_PRIVATE = ("handles.json",)
ACCESS_PROJECT_DIRS = ("input", "deliverables")
ACCESS_ENTRIES = 400000
PROJECT_RE = re.compile("^%s$" % codes.TCP_PROJECT_WIDE)
ACCOUNT_RE = re.compile(r"^(?:useradd|groupadd|usermod|gpasswd) [a-z][a-z0-9-]{0,31}$")
TIME_RE = re.compile(r"^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}Z$")
SKIP_UNITS = re.compile(r"^awb-task-")
SKIP_TARGETS = re.compile(r"/\.home-template\.swap(?:/|$)|\.partial$")
_WRITE = re.compile(r"^\+ write (\S+) \(mode ([0-7]{3,4}), ([^:\s]+):([^:\s)]+)\)$")
_APPEND = re.compile(r"^\+ append to (\S+): (.*)$")
_ACCOUNT = re.compile(r"^\+ (useradd|groupadd|usermod|gpasswd)\b(.*)$")


def state_path() -> Path:
    return Path(os.environ.get(STATE_ENV) or STATE)


def _z(t: dt.datetime) -> str:
    return t.astimezone(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _now(now: dt.datetime | None = None) -> dt.datetime:
    return now or dt.datetime.now(dt.timezone.utc)


# --------------------------------------------------------------------------- the plan of the seal

def parse_plan(text: str) -> list[dict]:
    """The targets of a plan of seal/setup.sh --dry-run: {"kind": "write", "path", "mode", "owner", "group",
    "content"}, {"kind": "copy", "path", "source", "mode", "owner", "group"}, {"kind": "line", "path", "line"} and
    {"kind": "account", "path": "useradd NAME"}. A copy whose plan line carries a condition other than "if present"
    (a pinned download, a key that changed) and a target of a swap folder are left out."""
    out: list[dict] = []
    current = None
    for line in text.splitlines():
        if current is not None and (line.startswith("    | ") or line == "    |"):
            current["content"] += line[6:] + "\n"
            continue
        current = None
        m = _WRITE.match(line)
        if m:
            current = {"kind": "write", "path": m.group(1), "mode": m.group(2), "owner": m.group(3),
                       "group": m.group(4), "content": ""}
            out.append(current)
            continue
        m = _APPEND.match(line)
        if m:
            out.append({"kind": "line", "path": m.group(1), "line": m.group(2)})
            continue
        m = _ACCOUNT.match(line)
        if m:
            words = [w for w in m.group(2).split("  # ")[0].split() if not w.startswith("-")]
            if words:
                out.append({"kind": "account", "path": "%s %s" % (m.group(1), words[-1])})
            continue
        if line.startswith("+ install "):
            body, _, note = line[2:].partition("  # ")
            if note and note.strip() != "if present":
                continue
            try:
                words = shlex.split(body)
            except ValueError:
                continue
            if "-d" in words or len(words) < 3:
                continue
            opts = dict(zip(words[1:-2:2], words[2:-2:2]))
            out.append({"kind": "copy", "path": words[-1], "source": words[-2], "mode": opts.get("-m", ""),
                        "owner": opts.get("-o", ""), "group": opts.get("-g", "")})
    return [t for t in out if not SKIP_TARGETS.search(t["path"])]


def _owner_ok(st: os.stat_result, owner: str, group: str) -> bool:
    def same(want: str, have: int, lookup) -> bool:
        if not want:
            return True
        if want.isdigit():
            return int(want) == have
        try:
            return lookup(want) == have
        except KeyError:
            return False

    import grp

    return (same(owner, st.st_uid, lambda n: pwd.getpwnam(n).pw_uid)
            and same(group, st.st_gid, lambda n: grp.getgrnam(n).gr_gid))


def compare(target: dict) -> str | None:
    """What differs between one target of the plan and the host: missing, content, mode, account or None."""
    if target["kind"] == "account":
        return "account"
    path = Path(target["path"])
    if target["kind"] == "copy":
        source = Path(target["source"])
        try:
            if not stat.S_ISREG(source.lstat().st_mode):
                return None
            want = source.read_bytes()
        except OSError:
            return None          # "if present": the seal copies nothing either
    elif target["kind"] == "write":
        want = target["content"].encode()
    else:
        want = None
    try:
        st = path.lstat()
        if not stat.S_ISREG(st.st_mode):
            return "content"
        have = path.read_bytes()
    except FileNotFoundError:
        return "missing"
    except OSError:
        return "content"
    if want is None:
        lines = have.decode("utf-8", "replace").splitlines()
        return None if target["line"] in lines else "content"
    if have != want:
        return "content"
    mode = target.get("mode") or ""
    if (mode and stat.S_IMODE(st.st_mode) != int(mode, 8)) or not _owner_ok(st, target.get("owner", ""),
                                                                            target.get("group", "")):
        return "mode"
    return None


def drift(full: str, update: str, compare=compare) -> list[dict]:
    """The targets of the full plan that differ from the host, each with who repairs it."""
    repaired = {t["path"] for t in parse_plan(update)}
    rows, seen = [], set()
    for target in parse_plan(full):
        path = target["path"]
        if path in seen or not (PATH_RE.match(path) or ACCOUNT_RE.match(path)):
            continue
        what = compare(target)
        if what:
            seen.add(path)
            rows.append({"path": path, "what": what, "repair": "deploy" if path in repaired else "seal"})
    return rows[:ROWS_MAX]


def plans(src: Path | None = None, owner: str | None = None, run=subprocess.run) -> tuple[str, str] | None:
    """The plan of the full seal and of the update of the live release, as the seal prints them for the owner of
    the host file; None when a plan cannot be made."""
    script = (src or OPT / "src") / "seal" / "setup.sh"
    owner = owner or config.host_conf().get("owner", "")
    if not owner or not script.is_file():
        return None
    env = {"PATH": "/usr/sbin:/usr/bin:/sbin:/bin", "SUDO_USER": owner, "LC_ALL": "C"}
    out = []
    for extra in ((), ("--update",)):
        try:
            res = run(["bash", str(script), "--dry-run", *extra], capture_output=True, text=True, env=env,
                      timeout=PLAN_TIMEOUT, stdin=subprocess.DEVNULL)
        except (OSError, subprocess.SubprocessError):
            return None
        if res.returncode != 0:
            return None
        out.append(res.stdout)
    return out[0], out[1]


# --------------------------------------------------------------------------- the units

def _systemctl(args: list[str], run=subprocess.run) -> str | None:
    try:
        res = run(["systemctl", "--no-pager", "--no-legend", "--plain", *args], capture_output=True, text=True,
                  timeout=30, stdin=subprocess.DEVNULL)
    except (OSError, subprocess.SubprocessError):
        return None
    if getattr(res, "returncode", 1) != 0:
        return None             # systemctl did not reach the manager: no answer, never an empty one
    return res.stdout


def shown(text: str) -> list[dict]:
    """The blocks of `systemctl show -p Id -p ActiveState -p Result UNIT...` as dicts."""
    out, cur = [], {}
    for line in text.splitlines() + [""]:
        if not line.strip():
            if cur:
                out.append(cur)
            cur = {}
            continue
        k, _, v = line.partition("=")
        cur[k] = v
    return out


def units(run=subprocess.run, earlier: list[dict] = (), installed: bool | None = None) -> list[dict] | None:
    """The awb services whose last run failed and the awb timers that would not fire; None when systemd gave no
    answer. `earlier` are the rows of the last check: a failed service that is starting again stays. On a host that
    has the watch timer (`installed`, as in `read`) a list without one awb unit file is no answer either."""
    listed = _systemctl(["list-unit-files", "awb-*.service", "awb-*.timer"], run)
    if listed is None:
        return None
    files = {}
    for line in listed.splitlines():
        cells = line.split()
        if len(cells) >= 2 and UNIT_RE.match(cells[0]) and "@" not in cells[0] and not SKIP_UNITS.match(cells[0]):
            files[cells[0]] = cells[1]
    if not files:
        there = (TIMER.exists() and not os.environ.get(STATE_ENV)) if installed is None else installed
        return None if there else []
    text = _systemctl(["show", "-p", "Id", "-p", "ActiveState", "-p", "Result", *sorted(files)], run)
    if text is None:
        return None
    before = {r["unit"] for r in earlier}
    rows = []
    for unit in shown(text):
        name, active, result = unit.get("Id", ""), unit.get("ActiveState", ""), unit.get("Result", "")
        if name not in files:
            continue
        if name.endswith(".timer"):
            word = ("failed" if active == "failed" else "disabled" if files[name] not in ("enabled", "static", "transient")
                    else "inactive" if active != "active" else "")
            if word:
                rows.append({"unit": name, "result": word})
        elif active == "failed" or (result not in ("", "success") and active != "active"):
            rows.append({"unit": name, "result": result if result in RESULTS else "failed"})
        elif active in ("activating", "deactivating") and name in before:
            rows.append({"unit": name, "result": next(r["result"] for r in earlier if r["unit"] == name)})
    return rows[:ROWS_MAX]


# --------------------------------------------------------------------------- access of the work user

def _unreadable(st: os.stat_result, uid: int, gid: int) -> bool:
    """An entry of another user that the work user (uid, gid) cannot read."""
    if st.st_uid == uid:
        return False
    if st.st_gid == gid:
        return not st.st_mode & stat.S_IRGRP
    return not st.st_mode & stat.S_IROTH


def access(conf: dict | None = None) -> list[dict] | None:
    """The entries under the shared side and under input/ and deliverables/ of each project that another user wrote
    and the work user of the host file cannot read, counted per area; None when the host file names no work user or
    its folders. A folder that cannot be read counts once and is not walked."""
    conf = config.host_conf() if conf is None else conf
    try:
        work = pwd.getpwnam(conf.get("work_user", ""))
        shared, projects = Path(conf["shared"]), Path(conf["projects"])
    except KeyError:
        return None
    roots = [(shared, None)]
    try:
        for entry in sorted(os.scandir(projects), key=lambda e: e.name):
            if PROJECT_RE.match(entry.name) and entry.is_dir(follow_symlinks=False):
                roots += [(Path(entry.path) / d, "%s/%s" % (entry.name, d)) for d in ACCESS_PROJECT_DIRS]
    except OSError:
        return None
    counts: dict[str, int] = {}
    left = ACCESS_ENTRIES
    for root, fixed in roots:
        stack = [(root, fixed)]
        while stack and left > 0:
            folder, area = stack.pop()
            try:
                entries = list(os.scandir(folder))
            except OSError:
                continue
            for entry in entries:
                left -= 1
                if entry.name.startswith(".") or entry.name in ACCESS_PRIVATE:
                    continue
                try:
                    st = entry.stat(follow_symlinks=False)
                except OSError:
                    continue
                if stat.S_ISLNK(st.st_mode):
                    continue
                # the area: the first two names under the shared side, the project and its folder elsewhere
                here = area if area and (fixed or "/" in area) else ("%s/%s" % (area, entry.name) if area
                                                                      else entry.name)
                bad = _unreadable(st, work.pw_uid, work.pw_gid) or (
                    # the other way round: a deliverable of the work user that its group, the owner who puts it,
                    # cannot read (tcp-ui5o-6: awb pdf and docx wrote files the put could not read)
                    bool(fixed) and fixed.endswith("/deliverables") and st.st_uid == work.pw_uid
                    and not st.st_mode & stat.S_IRGRP)
                if bad:
                    key = here if AREA_RE.match(here) else "other"
                    counts[key] = counts.get(key, 0) + 1
                if stat.S_ISDIR(st.st_mode) and not bad:
                    stack.append((Path(entry.path), here))
    return [{"area": k, "count": v} for k, v in sorted(counts.items())][:ROWS_MAX]


# --------------------------------------------------------------------------- the state file

def _carry(rows: list[dict], earlier: list[dict], key: str, stamp: str, count: bool = False) -> list[dict]:
    old = {r[key]: r for r in earlier}
    out = []
    for row in rows:
        prev = old.get(row[key])
        row = dict(row, since=prev["since"] if prev else stamp)
        if count:
            row["seen"] = min((prev.get("seen", 1) if prev else 0) + 1, 9999)
        out.append(row)
    return out


def collect(earlier: dict | None = None, now: dt.datetime | None = None, run=subprocess.run,
            plans=plans, compare=compare, access=access) -> dict:
    """One check: the state to write. `earlier` is the state of the last check (the times and the counts carry)."""
    earlier = earlier or {}
    stamp = _z(_now(now))
    made = plans()
    found = drift(made[0], made[1], compare) if made else []
    failed = units(run, earlier.get("units", []))
    try:
        closed = access()
    except Exception:
        closed = None
    return {"version": 1, "written": stamp, "drift_checked": made is not None, "units_checked": failed is not None,
            "access_checked": closed is not None, "access": closed or [],
            "drift": _carry(found, earlier.get("drift", []), "path", stamp, count=True),
            "units": _carry(failed or [], earlier.get("units", []), "unit", stamp)}


def validate(state) -> dict:
    """The state in its fixed shape or ValueError; nothing but unit names, host paths, words and times passes."""
    if (not isinstance(state, dict) or set(state) != {"version", "written", "drift_checked", "units_checked",
                                                       "drift", "units", "access_checked", "access"}
            or not isinstance(state["access_checked"], bool) or not isinstance(state["access"], list)
            or len(state["access"]) > ROWS_MAX
            or state["version"] != 1 or not isinstance(state["written"], str) or not TIME_RE.match(state["written"])
            or not isinstance(state["drift_checked"], bool) or not isinstance(state["units_checked"], bool)
            or not isinstance(state["drift"], list) or not isinstance(state["units"], list)
            or len(state["drift"]) > ROWS_MAX or len(state["units"]) > ROWS_MAX):
        raise ValueError("the host watch state has an unexpected shape")
    for row in state["drift"]:
        if (not isinstance(row, dict) or set(row) != {"path", "what", "repair", "since", "seen"}
                or not isinstance(row["path"], str)
                or not (PATH_RE.match(row["path"]) or ACCOUNT_RE.match(row["path"]))
                or row["what"] not in WHATS or row["repair"] not in REPAIRS
                or not isinstance(row["since"], str) or not TIME_RE.match(row["since"])
                or type(row["seen"]) is not int or not 1 <= row["seen"] <= 9999):
            raise ValueError("the host watch state has an unexpected shape")
    for row in state["access"]:
        if (not isinstance(row, dict) or set(row) != {"area", "count"} or not isinstance(row["area"], str)
                or not AREA_RE.match(row["area"]) or type(row["count"]) is not int
                or not 1 <= row["count"] <= ACCESS_ENTRIES):
            raise ValueError("the host watch state has an unexpected shape")
    for row in state["units"]:
        if (not isinstance(row, dict) or set(row) != {"unit", "result", "since"}
                or not isinstance(row["unit"], str) or not UNIT_RE.match(row["unit"])
                or row["result"] not in RESULTS + TIMER_WORDS
                or not isinstance(row["since"], str) or not TIME_RE.match(row["since"])):
            raise ValueError("the host watch state has an unexpected shape")
    return state


def load(path: Path | None = None) -> dict | None:
    """The state file checked field by field; None when it is missing, a link, too large or of another shape."""
    try:
        fd = os.open(str(path or state_path()), os.O_RDONLY | os.O_NOFOLLOW | os.O_CLOEXEC)
    except OSError:
        return None
    try:
        with os.fdopen(fd, "rb") as fh:
            raw = fh.read(STATE_MAX + 1)
        return validate(jsonlimit.loads(raw)) if len(raw) <= STATE_MAX else None
    except (OSError, ValueError, TypeError, RecursionError):
        return None


def write(state: dict, path: Path | None = None) -> Path:
    path = path or state_path()
    text = json.dumps(validate(state), sort_keys=True, indent=1) + "\n"
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(prefix=".state.", dir=path.parent)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as fh:
            fh.write(text)
        os.chmod(tmp, 0o644)
        os.replace(tmp, path)
    except BaseException:
        if os.path.exists(tmp):
            os.unlink(tmp)
        raise
    return path


# --------------------------------------------------------------------------- what the readers show

def read(path: Path | None = None, now: dt.datetime | None = None, installed: bool | None = None) -> dict:
    """What the console and the board show: {"state": "off" | "missing" | "stale" | "ok" | "bad", "written",
    "units": [...], "drift": [...], "unchecked": [words]}. off: this host has no watch timer and no state (a host
    that is not sealed); missing: the timer is there and the check never wrote; stale: the last check is older than
    STALE_MINUTES; bad: a unit failed, a file drifted (seen SEEN times) or a part could not be checked."""
    state = load(path)
    if state is None:
        # another state file (the tests) is never the host's: its timer says nothing about it
        there = (TIMER.exists() and not os.environ.get(STATE_ENV)) if installed is None else installed
        return {"state": "missing" if there else "off", "written": None, "units": [], "drift": [], "access": [],
                "unchecked": []}
    written = dt.datetime.strptime(state["written"], "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=dt.timezone.utc)
    rows = [{k: r[k] for k in ("path", "what", "repair", "since")} for r in state["drift"] if r["seen"] >= SEEN]
    unchecked = _unchecked(state)
    out = {"written": state["written"], "units": state["units"], "drift": rows, "access": state["access"],
           "unchecked": unchecked}
    if _now(now) - written > dt.timedelta(minutes=STALE_MINUTES):
        return dict(out, state="stale")
    return dict(out, state="bad" if rows or state["units"] or state["access"] or unchecked else "ok")


def _unchecked(state: dict) -> list[str]:
    return [w for w in ("drift", "units", "access") if not state["%s_checked" % w]]


def _short(unit: str) -> str:
    return unit[:-len(".service")] if unit.endswith(".service") else unit


def line(view: dict) -> str:
    """The line of the board and of the owner's list, "" when there is nothing to say (ok, or a host without the
    watch). Unit names, paths and times only."""
    if view["state"] in ("off", "ok"):
        return ""
    if view["state"] == "missing":
        return "host: not checked yet (awb-host-watch.timer wrote no state)"
    parts = []
    if view["state"] == "stale":
        parts.append("the check has not run since %s" % view["written"])
    if view["units"]:
        parts.append("%d unit(s) failed: %s" % (len(view["units"]), ", ".join(
            "%s (%s since %s)" % (_short(u["unit"]), u["result"], u["since"]) for u in view["units"][:5])
            + (", %d more" % (len(view["units"]) - 5) if len(view["units"]) > 5 else "")))
    for repair, words in (("deploy", "the next deploy repairs"), ("seal", "only the full seal repairs")):
        rows = [d for d in view["drift"] if d["repair"] == repair]
        if rows:
            parts.append("%d file(s) differ from the release, %s: %s" % (len(rows), words, ", ".join(
                "%s (%s)" % (d["path"], d["what"]) for d in rows[:5])
                + (", %d more" % (len(rows) - 5) if len(rows) > 5 else "")))
    if view.get("access"):
        rows = view["access"]
        parts.append("%d file(s) one side wrote and the other cannot read: %s" % (
            sum(a["count"] for a in rows), ", ".join("%s (%d)" % (a["area"], a["count"]) for a in rows[:5])
            + (", %d more place(s)" % (len(rows) - 5) if len(rows) > 5 else "")))
    if view["unchecked"]:
        parts.append("not checked: %s" % ", ".join(view["unchecked"]))
    return "host: " + "; ".join(parts)


def _write_clients() -> None:
    """The Claude Code clients of the host and the end of their logins (awb/clients.py), beside the state; a fault
    there never stops the check of the host."""
    from awb import clients

    try:
        if clients.due(clients.read()):
            clients.write(clients.collect())
    except Exception as err:
        print("awb host watch: the Claude clients were not checked (%s)" % type(err).__name__, file=sys.stderr)


def main(argv: list[str] | None = None) -> int:
    """`awb host watch [--write]`: 0 when the check ran (findings are its result, not its failure), 1 when the
    state could not be written, 2 on a usage error."""
    from awb.cli import SafeParser

    ap = SafeParser(prog="awb host", description="The installed host against the live release.")
    sub = ap.add_subparsers(dest="command", parser_class=SafeParser)
    w = sub.add_parser("watch", help="as root: the files of the seal against the live release, the awb units whose "
                                     "last run failed and what one side wrote and the other cannot read")
    w.add_argument("--write", action="store_true", help="write the state the console and the board read")
    c = sub.add_parser("clients", help="the Claude Code clients of this host: version, last update and the end of "
                                       "each login, from the last check")
    c.add_argument("--json", action="store_true")
    try:
        args = ap.parse_args(argv)
    except SystemExit as exc:
        return exc.code if isinstance(exc.code, int) else 2
    if args.command == "clients":
        from awb import clients

        seen = clients.read()
        print(json.dumps(seen, sort_keys=True) if args.json else clients.show(seen))
        return 0
    if args.command != "watch":
        ap.print_usage(sys.stderr)
        return 2
    write_state = args.write
    path = state_path()
    state = collect(load(path))
    if write_state:
        try:
            write(state, path)
        except OSError as err:
            print("awb host watch: the state could not be written (%s)" % type(err).__name__, file=sys.stderr)
            return 1
        _write_clients()
    else:
        # every row counts in a run by hand: the reader is looking at this check
        state["drift"] = [dict(r, seen=max(r["seen"], SEEN)) for r in state["drift"]]
    unchecked = _unchecked(state)
    rows = [r for r in state["drift"] if r["seen"] >= SEEN]
    view = dict(state, state="bad" if rows or state["units"] or state["access"] or unchecked else "ok",
                unchecked=unchecked, drift=rows)
    print(line(view) or "host: every awb unit ran, every file of the seal is the release's, the work user reads "
          "what the owner wrote")
    return 0
