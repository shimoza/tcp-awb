"""The record of the redo after an intake fix (awb/redoauto.py, decision U1): the state file in the vault and its
readers for `awb owner status`, the 08:00 mail and the console. Standard library and codes only, so the units that
show it (the owner status, the console) never reach the import itself.
"""
from __future__ import annotations

import json
import os
import re
from datetime import datetime, timedelta, timezone
from pathlib import Path

from awb import codes, config

STATE_NAME = "redo-auto.json"
NOTE_HOURS = 24
KEEP_ROWS = 200
KEEP_DAYS = 14
FILE_ID_RE = re.compile(r"(?<![0-9A-Za-z])(F-[A-Z2-7]{4})(?![0-9A-Za-z])")
"""A file id in the text of an ask; a part id (F-XXXX.1) names the file of its part."""
_RELEASE_RE = re.compile(r"[0-9a-f]{40}")
_WORD_RE = re.compile(r"[a-z][a-z0-9 ,._()-]{0,99}")
REDONE = "redone"
LEFT = "left"

def _now(now: datetime | None) -> datetime:
    return (now or datetime.now(timezone.utc)).astimezone(timezone.utc)


def _iso(now: datetime) -> str:
    return now.strftime("%Y-%m-%dT%H:%M:%SZ")


def _parse_iso(text) -> datetime | None:
    try:
        return datetime.strptime(str(text), "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=timezone.utc)
    except ValueError:
        return None


# --------------------------------------------------------------------------- the state in the vault


def state_path(p: config.Paths) -> Path:
    return Path(p.vault) / STATE_NAME


def read_state(p: config.Paths) -> dict:
    """{"done": [key, ...], "rows": [row, ...]}; an empty state when the file is missing or out of its shape."""
    try:
        fd = os.open(state_path(p), os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
        with os.fdopen(fd, "rb") as fh:
            data = json.loads(fh.read(1024 * 1024).decode("utf-8"))
    except (OSError, ValueError, UnicodeError, RecursionError):
        return {"done": [], "rows": []}
    if not isinstance(data, dict):
        return {"done": [], "rows": []}
    done = [k for k in data.get("done") or [] if isinstance(k, str)]
    rows = [r for r in data.get("rows") or [] if _row_ok(r)]
    return {"done": done, "rows": rows}


def _row_ok(row) -> bool:
    return (isinstance(row, dict) and set(row) == {"project", "stamp", "file", "at", "result", "why", "ask",
                                                     "release"}
            and codes.is_project_code(str(row["project"])) and bool(FILE_ID_RE.fullmatch(str(row["file"])))
            and bool(re.fullmatch(r"\d{4}-\d{2}-\d{2}-\d{6}|-", str(row["stamp"])))
            and _parse_iso(row["at"]) is not None and row["result"] in (REDONE, LEFT)
            and bool(_WORD_RE.fullmatch(str(row["why"]))) and bool(_RELEASE_RE.fullmatch(str(row["release"])))
            and isinstance(row["ask"], str) and len(row["ask"]) <= 40)


def _write_state(p: config.Paths, state: dict, now: datetime) -> None:
    keep = now - timedelta(days=KEEP_DAYS)
    rows = [r for r in state["rows"] if (_parse_iso(r["at"]) or now) >= keep][-KEEP_ROWS:]
    data = {"done": state["done"][-KEEP_ROWS:], "rows": rows}
    path = state_path(p)
    tmp = path.with_name(path.name + ".tmp")
    fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC | os.O_NOFOLLOW, 0o600)
    with os.fdopen(fd, "w", encoding="utf-8") as fh:
        json.dump(data, fh, indent=1)
    os.replace(tmp, path)


def line(r: dict) -> str:
    """The owner's line of one row: the log of the timer, `awb owner status` and the 08:00 mail."""
    short = r["release"][:7]
    if r["result"] == REDONE:
        return ("%s %s: copy rebuilt by itself after ask %s on release %s (import %s; dry run ok, counts held)"
                % (r["project"], r["file"], r["ask"], short, r["stamp"]))
    return ("%s %s: copy left after ask %s on release %s: %s; awb import %s --dry-failed --file %s shows it"
            % (r["project"], r["file"], r["ask"], short, r["why"], r["project"], r["file"]))


# --------------------------------------------------------------------------- the readers of the owner side


def recent_rows(p: config.Paths, hours: int = NOTE_HOURS, now: datetime | None = None) -> list[dict]:
    now = _now(now)
    return [r for r in read_state(p)["rows"]
            if timedelta(0) <= now - (_parse_iso(r["at"]) or now - timedelta(days=999)) <= timedelta(hours=hours)]


def note_lines(p: config.Paths, now: datetime | None = None) -> list[str]:
    """The lines of the last NOTE_HOURS hours for `awb owner status` and the 08:00 mail."""
    return [line(r) for r in recent_rows(p, NOTE_HOURS, now)]


def console_rows(p: config.Paths, now: datetime | None = None) -> list[dict]:
    """The console field import_redone: the rows of the last KEEP_DAYS days, newest first, at most 200."""
    rows = recent_rows(p, KEEP_DAYS * 24, now)
    return [{k: r[k] for k in ("project", "stamp", "file", "at", "result", "why", "ask")}
            | {"release": r["release"][:7]} for r in reversed(rows)][:200]
