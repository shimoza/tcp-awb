"""Failed imports stay visible (tcp-6edq asks 2026-12-02-5 and -6).

A file whose extraction failed (state failed or unreadable, or no copy written) still moves into the vault: the
original is safe there and `awb import CODE --redo STAMP` runs it again under its file id once the cause is fixed
(no second upload, no retry loop of the timer on a file in in/). What changed is that nobody loses sight of it:

- every import appends one row per file to `intake-log.md` in the outbox of the customer (of the project for a
  project without one), next to `intake-report.md`: stamp of the import (the one `--redo STAMP` takes), project, file
  id, kind, state, copy (yes, no, withheld) and where the original is (vault, inbox). Nothing is overwritten, so the
  project sees every file of the day; each import also leaves its public report as `intake-report-STAMP.md`;
- a file of in/ that failed is remembered with its object (awb/bucket.py, bucket-failed.tsv): when the same file is
  put into in/ again, `awb import` and the timer run its file id again from the vault instead of skipping it as
  known; a new file put under the same name that imports well closes the old failure (a row "replaced");
- a file is an open failure while its newest row says no copy (or failed, unreadable) and its original lies in the
  vault, for FRESH_DAYS days; a redo that writes its copy closes it;
- the open failures are an item of `awb owner status` (the mail and the console decisions), the field
  `import_failed` of GET /api/owner/state with a tile of owner.html, the line "imports:" of `awb board show`, a
  line in the prompt of the project's sessions (the input notice of awb/rulesync.py) and the lines of
  `awb inbox take --outbox`; each names the one command: `awb import CODE --redo STAMP`.

Codes, file ids, kinds, states and stamps only: never a name or a file name.
"""
from __future__ import annotations

import datetime as dt
import os
import re
from pathlib import Path

from awb import codes
from awb import config

LOG_NAME = "intake-log.md"
REPORT_STAMPED = "intake-report-%s.md"
FRESH_DAYS = 14
READ_MAX = 4 * 1024 * 1024
FAIL_STATES = ("failed", "unreadable")
NO_READER_STATES = ("unsupported", "unreadable")
"""States a redo cannot change while the release stays the same: no reader for the format or an image without a
text layer (2026-12-06, tcp-7c7b: 21 files failed the same way after a redo). The board names them for development,
never as a redo step of the owner; `REVIEW_STATES` of them leave that line too."""
NOTHING_STATES = ("no text",)
"""States of a file that holds no text by its nature (a font, an empty file; awb/extract NO_TEXT): final and no
failure at all, so neither a redo step of the owner nor a line for development (2026-12-08, tcp-7c7b). The intake log
and the public report still show the state."""
REVIEW_STATES = ("unreadable",)
"""States that no reader brings because the original has no text layer (an image, a drawn pdf): the owner reviews the
original in the vault (the public report says so); not held for development (2026-12-08, tcp-7c7b)."""
HEADER = ("# Intake log %s\n\n"
          "One row per file of every import, the newest last. A file with no copy has its original in the vault: "
          "`awb import CODE --redo STAMP` runs it again once the cause is fixed. A row with the state duplicate is "
          "a file put again with the content of that file id: it was not imported twice.\n\n"
          "| stamp | project | file id | kind | state | copy | original |\n"
          "| --- | --- | --- | --- | --- | --- | --- |\n")
STAMP_RE = re.compile(r"\d{4}-\d{2}-\d{2}-\d{6}")
_ROW_RE = re.compile((r"^\| (\d{4}-\d{2}-\d{2}-\d{6}) \| (%s|-) \| (F-[A-Z2-7]{4}) \| "
                      r"([A-Za-z0-9][A-Za-z0-9 ._+/-]{0,39}) \| ([a-z][a-z -]{0,23}) \| (yes|no|withheld|replaced) \| "
                      r"(vault|inbox) \|$") % codes.TCP_PROJECT_WIDE)
_SAFE_KIND = re.compile(r"[^A-Za-z0-9 ._+/-]")


def copy_word(fr, check_failed) -> str:
    if fr.file_id in check_failed:
        return "withheld"
    return "yes" if fr.output is not None else "no"


def rows_of(files, check_failed) -> list[tuple[str, str, str, str, str]]:
    """(file id, kind, state, copy, original) of each FileRecord of a run."""
    out = []
    for fr in files:
        kind = _SAFE_KIND.sub("", str(fr.kind or "unknown"))[:40].strip() or "unknown"
        state = fr.state if re.fullmatch(r"[a-z][a-z -]{0,23}", str(fr.state or "")) else "unknown"
        out.append((fr.file_id, kind, state, copy_word(fr, check_failed),
                    "vault" if fr.original is not None else "inbox"))
    return out


def is_failure(state: str, copy: str, original: str) -> bool:
    """A file that the project did not get and that a redo can bring: no copy (or a failed or unreadable one),
    original in the vault. A withheld file (the final check) stays in the inbox and is not one, nor is a file that holds
    no text by its nature (`NOTHING_STATES`)."""
    if state in NOTHING_STATES:
        return False
    return original == "vault" and copy != "withheld" and (copy == "no" or state in FAIL_STATES)


def log_path(p: config.Paths, cust: str) -> Path:
    return p.outbox / cust / LOG_NAME


def append(p: config.Paths, cust: str, stamp: str, project: str | None, rows) -> Path:
    """Append the rows of one import to the intake log (the header first for a new log). Mode 640 like the public
    report; raises OSError."""
    path = log_path(p, cust)
    config.make_dir(path.parent, 0o750, shared=True)
    code = project if re.fullmatch(codes.TCP_PROJECT_WIDE, project or "") else "-"
    lines = "".join("| %s | %s | %s | %s | %s | %s | %s |\n" % (stamp, code, *row) for row in rows)
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_APPEND | os.O_NOFOLLOW, 0o640)
    with os.fdopen(fd, "a", encoding="utf-8") as fh:
        if os.fstat(fd).st_size == 0:
            os.fchmod(fd, 0o640)
            fh.write(HEADER % cust)
        fh.write(lines)
    return path


def keep_report(p: config.Paths, cust: str, stamp: str, text: str) -> Path | None:
    """The public report of one import kept under its stamp next to intake-report.md, which the next import
    replaces. None when it could not be written."""
    from awb import report as _report

    if not STAMP_RE.fullmatch(stamp):
        return None
    try:
        return _report.write_replace(p.outbox / cust / (REPORT_STAMPED % stamp), text, 0o640, 0o750)
    except OSError:
        return None


def read(p: config.Paths, cust: str) -> list[dict]:
    """The rows of the customer's intake log in order; a row out of its form is skipped. [] when there is none."""
    path = log_path(p, cust)
    try:
        fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
    except OSError:
        return []
    with os.fdopen(fd, "rb") as fh:
        if not _regular(fh):
            return []
        text = fh.read(READ_MAX).decode("utf-8", "replace")
    out = []
    for line in text.splitlines():
        m = _ROW_RE.match(line)
        if m:
            out.append(dict(zip(("stamp", "project", "file", "kind", "state", "copy", "original"), m.groups()),
                            customer=cust))
    return out


def _regular(fh) -> bool:
    import stat

    return stat.S_ISREG(os.fstat(fh.fileno()).st_mode)


def _when(stamp: str) -> dt.datetime | None:
    try:
        return dt.datetime.strptime(stamp[:17], "%Y-%m-%d-%H%M%S")
    except ValueError:
        return None


def open_failures(p: config.Paths, cust: str, project: str | None = None, now: dt.datetime | None = None) -> list[dict]:
    """The files of the log whose newest row is a failure (`is_failure`) of the last FRESH_DAYS days, oldest first;
    of `project` alone when given (a row without a project counts for every project of the customer)."""
    history: dict[str, list[dict]] = {}
    for row in read(p, cust):
        history.setdefault(row["file"], []).append(row)
    limit = (now or dt.datetime.now()) - dt.timedelta(days=FRESH_DAYS)
    out = []
    for rows in history.values():
        row = dict(rows[-1], redo=redo_helps(rows))
        if not is_failure(row["state"], row["copy"], row["original"]):
            continue
        if project and row["project"] not in (project, "-"):
            continue
        when = _when(row["stamp"])
        if when is None or when < limit:
            continue
        out.append(row)
    return sorted(out, key=lambda r: (r["stamp"], r["file"]))


def redo_helps(rows: list[dict]) -> bool:
    """True when a redo of the newest row of a file can bring its copy: not a state without a reader
    (NO_READER_STATES), and not a failure a redo already repeated (the row before it failed with the same state)."""
    last = rows[-1]
    if last["state"] in NO_READER_STATES:
        return False
    if len(rows) > 1:
        prev = rows[-2]
        if is_failure(prev["state"], prev["copy"], prev["original"]) and prev["state"] == last["state"]:
            return False
    return True


def redo_rows(rows: list[dict]) -> list[dict]:
    """The open failures a redo of the owner can bring (`redo_helps`)."""
    return [r for r in rows if r.get("redo", True)]


def held_rows(rows: list[dict]) -> list[dict]:
    """The open failures a redo cannot bring until development changes the reader or the check; a file without a
    text layer (`REVIEW_STATES`) is the owner's review, not development's (`review_rows`)."""
    return [r for r in rows if not r.get("redo", True) and r["state"] not in REVIEW_STATES]


def review_rows(rows: list[dict]) -> list[dict]:
    """The open failures whose original has no text layer: the owner reviews the original in the vault."""
    return [r for r in rows if not r.get("redo", True) and r["state"] in REVIEW_STATES]


def all_open(p: config.Paths, now: dt.datetime | None = None) -> list[dict]:
    """The open failures of every outbox folder (customers and projects without one), oldest first."""
    try:
        names = sorted(os.listdir(p.outbox))
    except OSError:
        return []
    out = []
    for name in names:
        if re.fullmatch(codes.CUST + "|" + codes.TCP_PROJECT_WIDE, name):
            out += open_failures(p, name, now=now)
    return sorted(out, key=lambda r: (r["stamp"], r["file"]))


def project_of(row: dict) -> str:
    """The project code of a row; the customer's projects when the row has none (the code of a lone project)."""
    if row["project"] != "-":
        return row["project"]
    return row["customer"] if row["customer"].startswith("tcp-") else "tcp-xxxx"


def redo_command(code: str, stamp: str) -> str:
    return "awb import %s --redo %s" % (code, stamp)


def by_import(rows: list[dict]) -> list[tuple[str, str, list[str]]]:
    """(project, stamp, file ids) per import, oldest first."""
    groups: dict[tuple[str, str], list[str]] = {}
    for row in rows:
        groups.setdefault((project_of(row), row["stamp"]), []).append(row["file"])
    return [(code, stamp, ids) for (code, stamp), ids in groups.items()]


def lines(rows: list[dict]) -> list[str]:
    """One line per import with failed files: what failed and the one command that redoes it."""
    from awb import when

    out = ["%s: import %s: %d file(s) failed, no copy (%s); the originals are in the vault, once the cause is fixed "
           "the owner runs %s" % (code, when.stamp_shown(stamp), len(ids), ", ".join(ids), redo_command(code, stamp))
           for code, stamp, ids in by_import(redo_rows(rows))]
    out += ["%s: import %s: %d file(s) have no copy (%s) and a redo does not bring it (no reader or the same "
            "failure again); development fixes the reader or the check first" % (
                code, when.stamp_shown(stamp), len(ids), ", ".join(ids))
            for code, stamp, ids in by_import(held_rows(rows))]
    out += ["%s: import %s: %d file(s) have no text layer (%s); review the original in the vault, no redo and no "
            "reader brings a copy" % (code, when.stamp_shown(stamp), len(ids), ", ".join(ids))
            for code, stamp, ids in by_import(review_rows(rows))]
    return out


def board_line(rows: list[dict]) -> str:
    """The line "imports:" of the board: "imports: 2 file(s) failed, originals in the vault: tcp-6edq
    2026-12-02-130400 F-ABCD, F-EFGH"; empty when no file is failed. The step under it (awb/statusstep.py) names
    the redo command of each import."""
    rows = redo_rows(rows)
    if not rows:
        return ""
    return "imports: %d file(s) failed, originals in the vault: %s" % (len(rows), "; ".join(
        "%s %s %s" % (code, stamp, ", ".join(ids)) for code, stamp, ids in by_import(rows)))


def held_line(rows: list[dict]) -> str:
    """The line "imports held:" of the board: the open failures a redo cannot bring (`held_rows`), counted by state,
    for development: "imports held: 21 file(s) a redo does not bring (unsupported 16, failed 5), originals in
    the vault: tcp-q7m4 F-ABCD, F-EFGH"; empty when there is none. No owner step: development fixes the reader or the
    check first, then names the redo."""
    rows = held_rows(rows)
    if not rows:
        return ""
    states: dict[str, int] = {}
    for r in rows:
        states[r["state"]] = states.get(r["state"], 0) + 1
    files: dict[str, list[str]] = {}
    for r in rows:
        files.setdefault(project_of(r), []).append(r["file"])
    return "imports held: %d file(s) a redo does not bring (%s), originals in the vault: %s" % (
        len(rows), ", ".join("%s %d" % kv for kv in sorted(states.items(), key=lambda kv: (-kv[1], kv[0]))),
        "; ".join("%s %s" % (code, ", ".join(ids)) for code, ids in files.items()))


def _console(rows: list[dict]) -> list[dict]:
    return [{"project": project_of(r), "stamp": r["stamp"], "file": r["file"], "state": r["state"]}
            for r in rows[:200]]


def console_rows(p: config.Paths, now: dt.datetime | None = None) -> list[dict]:
    """The field import_failed of the owner status: {project, stamp, file, state} per open failure a redo can bring,
    at most 200."""
    return _console(redo_rows(all_open(p, now)))


def console_held(p: config.Paths, now: dt.datetime | None = None) -> list[dict]:
    """The field import_held of the owner status: the open failures a redo cannot bring (`held_rows`), same shape."""
    return _console(held_rows(all_open(p, now)))
