"""Unreadable is never green (C1 to C17 of the security review of 2026-12-22): which fields of the owner status could
not be read, or not in full.

The readers behind the status answer an empty list for a missing file and for one they cannot read, and the console
showed both as "none" in green. `unread(p, status)` looks at the sources again: a missing file or folder is empty and
read; any other error, a file of another shape or a list that was cut is not read. The names go into the status field
`unread` (awb/status_shape.py UNREAD_FIELDS); a tile of the page with its name there is never green and says "not read".
Names of fields only, never a path or a value.
"""
from __future__ import annotations

import json
import os
import re
import stat
from pathlib import Path

READ_MAX = 64 * 1024 * 1024
LIST_MAX = 200


def _text(path: Path) -> str | None:
    """The text of a regular file, None when there is none; OSError or ValueError when it cannot be read."""
    try:
        fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK | os.O_CLOEXEC)
    except FileNotFoundError:
        return None
    with os.fdopen(fd, "rb") as fh:
        if not stat.S_ISREG(os.fstat(fd).st_mode):
            raise ValueError("no regular file")
        raw = fh.read(READ_MAX + 1)
    if len(raw) > READ_MAX:
        raise ValueError("too large")
    return raw.decode("utf-8")


def _names(folder: Path) -> list[str]:
    try:
        return os.listdir(folder)
    except FileNotFoundError:
        return []


def _json(path: Path, kind: type) -> object:
    text = _text(path)
    data = kind() if text is None else json.loads(text)
    if not isinstance(data, kind):
        raise ValueError("shape")
    return data


def _lab_runs(p, status) -> None:
    from awb import labruns
    from awb.tcp import ownerextra

    opened = 0
    for name in _names(labruns.runs_dir(p)):
        if name.endswith(".json") and labruns.RUN_RE.match(name[:-5]):
            run = _json(labruns.runs_dir(p) / name, dict)
            if run.get("id") != name[:-5]:
                raise ValueError("shape")
            if run.get("state") == "open":
                opened += 1
                if not ownerextra.run_ok(run):
                    raise ValueError("a run is left out")
    if opened > LIST_MAX:
        raise ValueError("the list is cut")


def _kept(p, status) -> None:
    from awb import labruns
    from awb.tcp import ownerextra

    held = 0
    for name in _names(labruns.kept_dir(p)):
        if name.endswith(".json"):
            rows = _json(labruns.kept_dir(p) / name, list)
            held += len(rows)
            if any(ownerextra.kept_row(dict(r, project=name[:-5])) is None for r in rows):
                raise ValueError("a bucket is left out")
    if held > LIST_MAX:
        raise ValueError("the list is cut")


def _imports(p, status) -> None:
    from awb import codes, importfail

    for name in _names(p.outbox):
        if re.fullmatch(codes.CUST + "|" + codes.TCP_PROJECT_WIDE, name):
            _text(importfail.log_path(p, name))


def _redone(p, status) -> None:
    from awb import redolog

    _json(redolog.state_path(p), dict)


def _events(p, status) -> None:
    from awb import events

    path = events.folder(p) / events.FILE
    fd = -1
    try:
        fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK | os.O_CLOEXEC)
        if not stat.S_ISREG(os.fstat(fd).st_mode):
            raise ValueError("no regular file")
        os.read(fd, 1)
    except FileNotFoundError:
        return
    finally:
        if fd >= 0:
            os.close(fd)


def _asks(kind: str):
    def check(p, status) -> None:
        from awb import deskask, devask

        folder = Path(p.shared) / (deskask.FOLDER if kind == "desk" else devask.FOLDER)
        opened = 0
        for name in _names(folder):
            if devask.FILE_RE.fullmatch(name):
                opened += devask.read(folder / name)["state"] == "open"
        if opened > LIST_MAX:
            raise ValueError("the list is cut")
    return check


def _intake(p, status) -> None:
    from awb import intake_counts

    _json(intake_counts.counts_path(p), dict)


def _wipe_learn(p, status) -> None:
    from awb import wipelearn

    _text(wipelearn.learned_file(p))
    _text(wipelearn.review_file(p))


def _channels(p, status) -> None:
    rows = (status.get("channels") or {}).get("rows") or []
    if not any(r.get("state") in ("ok", "silent", "failing") for r in rows):
        raise ValueError("no channel is known")


def _winlab_rules(p, status) -> None:
    from awb import winlab

    winlab.load()


CHECKS = {"lab_runs": _lab_runs, "kept": _kept, "import_failed": _imports, "import_held": _imports,
          "import_redone": _redone, "running": _events, "ended": _events, "dev_asks": _asks("dev"),
          "desk_asks": _asks("desk"), "intake": _intake, "wipe_learn": _wipe_learn, "channels": _channels,
          "winlab_rules": _winlab_rules}


def events_readable(p) -> bool:
    """Whether the events file can be read; a missing one is no events and read."""
    try:
        _events(p, {})
        return True
    except Exception:
        return False


def unread(p, status: dict) -> list[str]:
    """The fields of STATUS that were not read or not in full, sorted; a check that fails in any way counts."""
    out = []
    for name, check in CHECKS.items():
        try:
            check(p, status)
        except Exception:
            out.append(name)
    return sorted(out)
