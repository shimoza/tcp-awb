"""The return path of a review round (B-133, dev asks 2026-12-11-tcp-bqxi-8 and -9, the owner's word of 2026-12-11).

A project puts its own document (`awb xchg put`, a Russian guide in src/ for example), the owner edits it and sends
it back through in/. Before B-133 the import read the whole file again: a word of the project's own text could be
wiped (an IAM action name in a table row became [secret]) and the copy gained the `# F-XXXX` head before the
document's first heading. Every review round could cut a long document without a word.

The put record. The key service records every text put of a session on the owner's side, in the vault:
`<vault>/putbase/<code>/puts.jsonl` (one row per put: date, key, the name the session gave, sha256, size) and the
bytes as `<sha256>.txt`, owner only. The key service writes it from the bytes that went up, never the session: a
session cannot plant a base. A binary file, a file over MAX_BYTES or one that is not UTF-8 gets no record.

The match. `find` takes an incoming file of a project's import: the same bytes as a put (sha256), else the put
whose name matches (the stem of the key or of the session's name, without a copy tail such as " (1)", "-edited" or
the German stamp of a second issue) and whose lines are at least NAME_RATIO alike, else any put of the project
whose lines are at least CLOSE_RATIO alike. Of several the most alike wins, a name match first. A file that matches
no put takes the normal path of the intake.

The diff. `owner_blocks` gives the blocks of lines the owner changed or added against the base (difflib on whole
lines). The intake (awb/intake.py `_write_returned`) shows only those lines to the name and secret checks and keeps
every other line as the project wrote it: a line the project put carries nothing the project did not have.

    record(p, project, key, name, body)   the put record of one put; never raises, False when nothing was recorded
    records(p, project)                   the rows of the project, newest first
    find(p, project, name, data)          the Base of an incoming file or None
    owner_blocks(base, text)              [(j1, j2, i1, i2)]: lines j1:j2 of text replace lines i1:i2 of base

Standard library only. Nothing here prints or logs a value.
"""
from __future__ import annotations

import datetime
import difflib
import hashlib
import json
import os
import re
from dataclasses import dataclass
from pathlib import Path

from awb import codes, portable

FOLDER = "putbase"
RECORDS = "puts.jsonl"
MAX_BYTES = 2 * 1024 * 1024
"""A larger put gets no record: a review round is about a document, not a data dump."""
MAX_RECORDS = 200
"""The newest rows of a project a match reads; older bases stay on disk until the project's folder goes."""
NAME_RATIO = 0.5
"""How alike the lines of a file and a put of the same name must be (difflib ratio)."""
CLOSE_RATIO = 0.8
"""How alike the lines of a file and a put of another name must be."""
_COPY_TAIL_RE = re.compile(
    r"(?:\s*\(\d+\)|[-_ ](?:edited|edit|reviewed|review|owner|kopie|copy|korr|v\d+)"
    r"|-\d{4}-\d{2}-\d{2}-\d{4}(?:-\d+)?)$")


@dataclass
class Base:
    """One put the incoming file comes back from: its row and its text as the extraction of a text reads it."""

    key: str
    name: str
    date: str
    sha256: str
    text: str
    same: bool          # the very bytes of the put


def folder(p, project: str) -> Path:
    return Path(p.vault) / FOLDER / project


def _text(data: bytes) -> str | None:
    """The text of `data` as the intake reads a text file: UTF-8 without a BOM, line ends LF. None for a binary."""
    if b"\x00" in data[:8192]:
        return None
    try:
        text = data.decode("utf-8")
    except UnicodeDecodeError:
        return None
    return text.lstrip("﻿").replace("\r\n", "\n").replace("\r", "\n")


def _private_dir(path: Path) -> None:
    path.mkdir(parents=True, exist_ok=True, mode=0o700)
    portable.chmod(path, 0o700)


def record(p, project, key, name, body) -> bool:
    """The put record of one put of `project` (its key, the session's name and the bytes in the file `body`). A put
    never fails for it: every error gives False."""
    try:
        if not (isinstance(project, str) and codes.is_project_code(project) and isinstance(key, str)):
            return False
        body = Path(body)
        if body.stat().st_size > MAX_BYTES:
            return False
        data = body.read_bytes()
        if _text(data) is None:
            return False
        digest = hashlib.sha256(data).hexdigest()
        top = folder(p, project)
        _private_dir(top)
        target = top / ("%s.txt" % digest)
        if not target.exists():
            tmp = top / (".%s.tmp" % digest)
            fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC | portable.BINARY, 0o600)
            with os.fdopen(fd, "wb") as fh:
                fh.write(data)
            os.replace(tmp, target)
        row = {"date": datetime.datetime.now(datetime.timezone.utc).isoformat(timespec="seconds"), "key": key,
               "name": name if isinstance(name, str) else "", "sha256": digest, "size": len(data)}
        fd = os.open(top / RECORDS, os.O_WRONLY | os.O_CREAT | os.O_APPEND | portable.BINARY, 0o600)
        with os.fdopen(fd, "a", encoding="utf-8", newline="\n") as fh:
            fh.write(json.dumps(row, ensure_ascii=False) + "\n")
        return True
    except (OSError, ValueError, TypeError):
        return False


def records(p, project: str) -> list[dict]:
    """The put rows of `project`, newest first, one per sha256 (its newest row)."""
    try:
        text = (folder(p, project) / RECORDS).read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError):
        return []
    rows, seen = [], set()
    for line in reversed(text.splitlines()):
        try:
            row = json.loads(line)
        except ValueError:
            continue
        sha = row.get("sha256") if isinstance(row, dict) else None
        if not (isinstance(sha, str) and re.fullmatch(r"[0-9a-f]{64}", sha)) or sha in seen:
            continue
        seen.add(sha)
        rows.append(row)
        if len(rows) >= MAX_RECORDS:
            break
    return rows


def stem(name) -> str:
    """The stem a match compares: the last part of a key or a file name, its suffix and every copy tail gone,
    folded, runs of other characters one hyphen."""
    if not isinstance(name, str):
        return ""
    base = name.rsplit("/", 1)[-1]
    base = os.path.splitext(base)[0].strip().casefold()
    while True:
        cut = _COPY_TAIL_RE.sub("", base)
        if cut == base:
            break
        base = cut
    return re.sub(r"[\W_]+", "-", base).strip("-")


def _ratio(base: list[str], lines: list[str]) -> float:
    m = difflib.SequenceMatcher(None, base, lines, autojunk=False)
    if m.real_quick_ratio() < NAME_RATIO or m.quick_ratio() < NAME_RATIO:
        return 0.0
    return m.ratio()


def find(p, project, name, data: bytes) -> Base | None:
    """The put of `project` the incoming file (`name`, its bytes `data`) comes back from, None when it matches none."""
    if not (isinstance(project, str) and codes.is_project_code(project)) or len(data) > MAX_BYTES:
        return None
    text = _text(data)
    if text is None:
        return None
    rows = records(p, project)
    if not rows:
        return None
    digest = hashlib.sha256(data).hexdigest()
    top = folder(p, project)

    def base_of(row: dict, same: bool) -> Base | None:
        try:
            base = _text((top / ("%s.txt" % row["sha256"])).read_bytes())
        except OSError:
            return None
        if base is None:
            return None
        return Base(key=str(row.get("key") or ""), name=str(row.get("name") or ""), date=str(row.get("date") or ""),
                    sha256=row["sha256"], text=base, same=same)

    for row in rows:
        if row["sha256"] == digest:
            return base_of(row, True)
    own = stem(name)
    lines = text.splitlines()
    best: tuple[int, float, dict] | None = None
    for row in rows:
        named = bool(own) and own in {stem(row.get("key")), stem(row.get("name"))}
        try:
            base = _text((top / ("%s.txt" % row["sha256"])).read_bytes())
        except OSError:
            continue
        if base is None:
            continue
        ratio = _ratio(base.splitlines(), lines)
        if ratio < (NAME_RATIO if named else CLOSE_RATIO):
            continue
        if best is None or (named, ratio) > best[:2]:
            best = (named, ratio, row)
    return base_of(best[2], False) if best else None


def owner_blocks(base: str, text: str) -> list[tuple[int, int, int, int]]:
    """The blocks of `text` the owner changed or added against `base`, by lines split at LF alone (the intake splits
    the copy the same way): (j1, j2, i1, i2) says lines
    j1:j2 of text (from 0) stand where lines i1:i2 of base stood (i1 == i2 for lines added). A line removed is no
    block: nothing of it is left to check."""
    a, b = base.split("\n"), text.split("\n")
    m = difflib.SequenceMatcher(None, a, b, autojunk=False)
    return [(j1, j2, i1, i2) for tag, i1, i2, j1, j2 in m.get_opcodes() if tag in ("replace", "insert")]


def against_base(j: int, block: tuple[int, int, int, int]) -> str:
    """Where line `j` (from 0) of an owner block stands against the base, in words: `base line 13` for a changed
    line, `added after base line 18` (or `added at the start`) for a new one."""
    j1, _, i1, i2 = block
    k = i1 + (j - j1)
    if k < i2:
        return "base line %d" % (k + 1)
    return "added after base line %d" % i2 if i2 else "added at the start"
