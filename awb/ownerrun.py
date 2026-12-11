"""The owner-run log: one line per owner command a session hands him (item 8 of the UX review of 2026-11-28).

A session that asks him to run `awb import`, `awb start`, `awb images release`, `awb register keep` or
`awb tenant bucket-grant` in his terminal used to ask for the last lines back, a pasted block each time. The command
now leaves its own summary: `cli.main` appends one line to `<shared>/ux/owner-runs.tsv` when one of LOGGED ends on
the owner side,

    time (UTC)  command name  project code or -  exit code  counts (files=3 copies=3 withheld=0) or -

The name is the fixed name of LOGGED, the code the project code of the arguments or the one the command noted, the
counts the numbers the command noted (`note`). No argument text and no name ever enters the line. The desk reads it
with `awb owner last [CODE]`. The folder is the one of the counted frictions (awb/ux.py: both sides write, 2775, the
file 664, one append under a lock). Nothing here raises into the command.
"""
from __future__ import annotations

import datetime as dt
try:
    import fcntl
except ImportError:          # Windows: the laptop edition keeps no owner-run log (B-138)
    fcntl = None
import os
import re
import stat
import sys

from awb import codes, config

FILE = "owner-runs.tsv"
LOGGED = {("import",): "import", ("start",): "start", ("images", "release"): "images release",
          ("register", "keep"): "register keep", ("tenant", "bucket-grant"): "tenant bucket-grant",
          ("tenant", "kit"): "tenant kit"}
"""The first words of an owner command a session hands him -> its name in the log."""
COUNT_RE = re.compile(r"[a-z][a-z-]{0,23}")
COUNTS_MAX = 12
READ_MAX = 1024 * 1024
LAST = 10
_NOTED: dict = {"code": None, "counts": {}}


def now() -> dt.datetime:
    return dt.datetime.now(dt.timezone.utc)


def note(code: str | None = None, **counts) -> None:
    """What the running command adds to its line: the project code it made or worked on and whole numbers by a
    fixed word (`files=3`). Anything else is dropped."""
    if isinstance(code, str) and codes.is_project_code(code):
        _NOTED["code"] = code
    for key, value in counts.items():
        key = key.replace("_", "-")
        if COUNT_RE.fullmatch(key) and type(value) is int and 0 <= value < 10 ** 9 and (
                key in _NOTED["counts"] or len(_NOTED["counts"]) < COUNTS_MAX):
            _NOTED["counts"][key] = value


def name_of(argv: list[str]) -> str | None:
    """The log name of a command line, None for a command that is not logged (a --help or a listing included)."""
    words = [a for a in argv if not a.startswith("-")]
    if any(a in ("-h", "--help", "--redo-list", "--auto") for a in argv):
        return None
    for first, name in LOGGED.items():
        if tuple(words[:len(first)]) == first:
            return name
    return None


def path(p: config.Paths | None = None):
    from awb import ux

    return (p or config.paths()).shared / ux.FOLDER / FILE


def line(name: str, code: str | None, exit_code: int, counts: dict, at: dt.datetime | None = None) -> str:
    at = (at or now()).astimezone(dt.timezone.utc)
    shown = " ".join("%s=%d" % kv for kv in sorted(counts.items())) or "-"
    return "\t".join((at.strftime("%Y-%m-%dT%H:%M:%SZ"), name, code or "-", str(int(exit_code)), shown)) + "\n"


def record(argv: list[str], exit_code: int, p: config.Paths | None = None) -> bool:
    """Append the line of a command that just ended. True when a line was written; never raises."""
    noted = {"code": _NOTED["code"], "counts": dict(_NOTED["counts"])}
    _NOTED["code"], _NOTED["counts"] = None, {}
    try:
        name = name_of(list(argv))
        if name is None or fcntl is None or config.is_work_user() or config.is_build_user():
            return False
        code = noted["code"] or next((a for a in argv if codes.is_project_code(a)), None)
        from awb import ux

        target = path(p)
        ux._folder(target.parent)
        fd = os.open(target, os.O_WRONLY | os.O_CREAT | os.O_APPEND | os.O_NOFOLLOW | os.O_CLOEXEC, ux.FILE_MODE)
        try:
            st = os.fstat(fd)
            if not stat.S_ISREG(st.st_mode):
                return False
            mode = stat.S_IMODE(st.st_mode)
            if mode & ux.FILE_MODE != ux.FILE_MODE and st.st_uid == os.geteuid():
                os.fchmod(fd, mode | ux.FILE_MODE)
            fcntl.flock(fd, fcntl.LOCK_EX)
            try:
                data = line(name, code, exit_code, noted["counts"]).encode("utf-8")
                while data:
                    data = data[os.write(fd, data):]
            finally:
                fcntl.flock(fd, fcntl.LOCK_UN)
        finally:
            os.close(fd)
        return True
    except Exception:
        return False


def read(p: config.Paths | None = None) -> list[dict]:
    """The lines of the log, oldest first, as dicts (at, name, code, exit, counts); another shape is skipped."""
    try:
        fd = os.open(path(p), os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK | os.O_CLOEXEC)
    except OSError:
        return []
    try:
        if not stat.S_ISREG(os.fstat(fd).st_mode):
            return []
        size = os.fstat(fd).st_size
        raw = os.pread(fd, READ_MAX, max(0, size - READ_MAX))
    finally:
        os.close(fd)
    out = []
    names = set(LOGGED.values())
    for ln in raw.decode("utf-8", "replace").splitlines():
        parts = ln.split("\t")
        if len(parts) != 5 or parts[1] not in names or not re.fullmatch(r"-?[0-9]{1,3}", parts[3]):
            continue
        try:
            at = dt.datetime.strptime(parts[0], "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=dt.timezone.utc)
        except ValueError:
            continue
        if parts[2] != "-" and not codes.is_project_code(parts[2]):
            continue
        if parts[4] != "-" and not re.fullmatch(r"[a-z-]+=[0-9]+( [a-z-]+=[0-9]+)*", parts[4]):
            continue
        out.append({"at": at, "name": parts[1], "code": parts[2], "exit": int(parts[3]), "counts": parts[4]})
    return out


def last_lines(rows: list[dict], code: str | None = None, count: int = LAST) -> list[str]:
    """The newest COUNT runs (of project CODE), newest first, each with German time."""
    from awb import when

    rows = [r for r in rows if code is None or r["code"] == code][-count:]
    return ["%s  %s  %s  exit %d  %s" % (when.full(r["at"]), r["name"], r["code"], r["exit"], r["counts"])
            for r in reversed(rows)]


def main_last(code: str | None, count: int = LAST) -> int:
    """`awb owner last [CODE]`."""
    if code is not None and not codes.is_project_code(code):
        print("awb owner last: a project code reads tcp-xxxx", file=sys.stderr)
        return 2
    lines = last_lines(read(), code, count)
    print("\n".join(lines) if lines else "no owner command recorded%s" % (" for %s" % code if code else ""))
    return 0
