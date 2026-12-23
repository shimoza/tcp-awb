"""Notes from development (task DN, 2026-10-27): the development session tells a project session something
without him passing it on.

    awb projects note CODE --title "..." FILE|-

writes notes/from-dev/<YYYY-MM-DD>-<n>.md in the project folder (mode 640, owned by whoever writes it, with the group
of the folder, so the sessions of the project read it) and leaves a notice in <shared>/notices/
like the "new input" notice of `awb import` (awb/rulesync.py). The prompt hook of a session of that project shows
it once per session: "note from development: TITLE (notes/from-dev/FILE): read it first". The work rules of the
project (projects._claude) say a note is followed like his word on the Workbench and never overrides his own word
on the project. The note text and the title are written as they are: no name, data or secret check inside (DMZ 4).
"""
from __future__ import annotations

import json
import os
import re
import secrets
from datetime import date, datetime, timezone
from pathlib import Path

from awb import config

FOLDER = "notes/from-dev"
LINE = "note from development: %s (%s/%s): read it first"
MAX_TITLE = 120
MAX_TEXT = 64 * 1024
_NOTE_RE = re.compile(r"note-[0-9TZ]+-[0-9a-f]{8}\.json")
_FILE_RE = re.compile(r"\d{4}-\d{2}-\d{2}-\d{1,3}\.md")


FILE_RULE = ("- Never link a file on the host, in the work user's home or in the bucket: he cannot open it. Say in one "
             "line where it is and how to get it: a file you put, the `get it:` line of `awb xchg put` (the lab "
             "bucket, Total Commander); a file in the bucket awb (folder <YYYY-MM>/tcp-xxxx/): Total Commander, or "
             "awb clean fetch on the laptop. A deliverable you put goes out as HTML and md. Text he asks to read in "
             "the chat: plain paragraphs, no tables or bullets.")
FILE_RULE_OUT = ("- Never link a file on the host, in the work user's home or in the bucket: he cannot open it. Say in "
                 "one line where it is and how to get it: a file you put, the `get it:` line of `awb xchg put` (the "
                 "lab bucket, Total Commander); a file of out/ in the bucket awb (folder <YYYY-MM>/tcp-xxxx/out/): "
                 "Total Commander, or awb clean fetch on the laptop. A deliverable you put goes out as HTML and md. "
                 "Text he asks to read in the chat: plain paragraphs, no tables or bullets.")
"""The line of 2026-12-02 to 2026-12-05: it named out/ of the owner bucket, gone with the one layout of 2026-12-05
(docs/bucket-layout.md); `awb projects sync` turns it into FILE_RULE (rulesync.CLAUDE_FIXES)."""
FILE_RULE_OLD = ("- Never link a file on the host, in the work user's home or in the bucket: he cannot open it. Say in "
                 "one line where it is and how to get it (bucket awb, folder <YYYY-MM>/tcp-xxxx/out/: Total Commander, "
                 "or awb clean fetch on the laptop). A deliverable you put goes out as HTML and md. Text he asks to "
                 "read in the chat: plain paragraphs, no tables or bullets.")
"""The line before 2026-12-02: it sent every file to out/ of the owner bucket, where `awb xchg put` never writes
(docs class); `awb projects sync` turns it into FILE_RULE (rulesync.CLAUDE_FIXES)."""
NOTE_RULE = ("- A note from development (notes/from-dev/) is read first and followed like his word on the Workbench; "
             "it never overrides his own word on the project.")
"""The two lines of the project CLAUDE.md (his rules of 2026-10-27), after the line of `awb paste --own`
(projects.OWN_OUTPUT_RULE); `awb projects sync` adds them once to an older project (rulesync.CLAUDE_ADD)."""


class NoteError(Exception):
    """A note cannot be written. The message names the reason, never the text."""


def clean_title(title) -> str:
    title = " ".join(str(title or "").split())
    if not title:
        raise NoteError("give the note a --title")
    if len(title) > MAX_TITLE:
        raise NoteError("the title is longer than %d characters" % MAX_TITLE)
    if any(ord(ch) < 32 or ord(ch) == 127 for ch in title):
        raise NoteError("the title carries a control character")
    return title


def _project(p: config.Paths, code: str):
    from awb import projects

    for pr in projects.load(p):
        if pr.code == code:
            if pr.state not in projects.LIVE_STATES:
                raise NoteError("%s is %s: a note goes to an active or parked project" % (code, pr.state))
            return pr
    raise NoteError("%s is not a registered project" % code)


def _project_group(fd: int, folder: Path) -> None:
    """The group of the notes folder on a new note: written as the owner it carried the owner's own group and the
    sessions of the project (the work user) could not read it (2026-12-14, three notes of tcp-bqxi)."""
    want = os.stat(folder).st_gid
    if os.fstat(fd).st_gid == want:
        return
    try:
        os.fchown(fd, -1, want)
    except PermissionError:
        raise NoteError("the note would not be readable for the project: run it as the work user (sudo -n -u awb -H "
                        "awb projects note ...)") from None


def write(p: config.Paths, code: str, title: str, text: str, today: date | None = None) -> Path:
    """Write the note into the project and leave its notice. Returns the path of the note."""
    title = clean_title(title)
    if not text.strip():
        raise NoteError("the note is empty")
    if len(text.encode("utf-8")) > MAX_TEXT:
        raise NoteError("the note is larger than %d bytes" % MAX_TEXT)
    pr = _project(p, code)
    root = Path(pr.path)
    folder = root / FOLDER
    if root.is_symlink() or any(x.is_symlink() for x in (root / "notes", folder) if x.exists()):
        raise NoteError("the notes folder of %s is a link" % code)
    try:
        folder.mkdir(parents=True, exist_ok=True)
    except PermissionError:
        raise NoteError("cannot write into %s: run it as the work user (sudo -n -u awb -H awb projects note ...)"
                        % code) from None
    day = (today or date.today()).isoformat()
    body = "# %s\n\n%s\n" % (title, text.strip("\n"))
    for n in range(1, 1000):
        path = folder / ("%s-%d.md" % (day, n))
        try:
            fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o640)
        except FileExistsError:
            continue
        except PermissionError:
            raise NoteError("cannot write into %s: run it as the work user (sudo -n -u awb -H awb projects note "
                            "...)" % code) from None
        with os.fdopen(fd, "w", encoding="utf-8") as fh:
            _project_group(fd, folder)
            os.fchmod(fd, 0o640)
            fh.write(body)
        break
    else:
        raise NoteError("%s has a thousand notes of today already" % code)
    post(p, code, path.name, title)
    return path


def post(p: config.Paths, code: str, name: str, title: str) -> Path:
    """The notice of one note for the sessions of the project: its code, the file name and the title."""
    from awb import codes, rulesync

    if not codes.is_project_code(code) or not _FILE_RE.fullmatch(name):
        raise NoteError("a note notice carries a project code and a note file name")
    folder = config.make_dir(rulesync.notices_dir(p), 0o750, shared=True)
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    path = folder / ("note-%s-%s.json" % (stamp, secrets.token_hex(4)))
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o640)
    with os.fdopen(fd, "w", encoding="utf-8") as fh:
        os.fchmod(fd, 0o640)
        fh.write(json.dumps({"project": code, "file": name, "title": clean_title(title)}) + "\n")
    return path


_REDO_RE = re.compile(r"redo-[0-9TZ]+-[0-9a-f]{8}\.json")
_REDO_SHAPE = {"file": r"F-[A-Z2-7]{4}", "release": r"[0-9a-f]{7,40}", "ask": r"[0-9a-z-]{1,40}",
               "stamp": r"\d{4}-\d{2}-\d{2}-\d{6}"}
REDO_LINE = ("note from development: the copy %s was rebuilt after release %s (your development ask %s, import %s). "
             "It is in the outbox, awb inbox take --outbox takes it into input/: check it before you use it again")


def post_redo(p: config.Paths, code: str, file: str, release: str, ask: str, stamp: str) -> Path:
    """The notice of a copy the owner's import unit rebuilt after an intake fix, for the sessions of the project:
    codes alone, no text. The unit of the sealed host can write neither into a project folder (read-only for it)
    nor as the work user (no new privileges), so its note never arrived; the shared side it can write. Each session
    of the project reads REDO_LINE once."""
    from awb import codes, rulesync

    data = {"project": code, "file": file, "release": release, "ask": ask, "stamp": stamp}
    if not codes.is_project_code(code) or not all(isinstance(data[k], str) and re.fullmatch(v, data[k])
                                                   for k, v in _REDO_SHAPE.items()):
        raise NoteError("a redo notice carries a project code, a file id, a release, an ask and an import stamp")
    folder = config.make_dir(rulesync.notices_dir(p), 0o750, shared=True)
    now = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    path = folder / ("redo-%s-%s.json" % (now, secrets.token_hex(4)))
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o640)
    with os.fdopen(fd, "w", encoding="utf-8") as fh:
        os.fchmod(fd, 0o640)
        fh.write(json.dumps(data) + "\n")
    return path


def _redo_line(data: dict, code: str) -> str | None:
    if data.get("project") != code or not all(isinstance(data.get(k), str) and re.fullmatch(v, data[k])
                                              for k, v in _REDO_SHAPE.items()):
        return None
    return REDO_LINE % (data["file"], data["release"][:7], data["ask"], data["stamp"])


def notices(p: config.Paths, session_id: str | None, root: Path | None) -> list[str]:
    """The lines of the notes of this session's project it has not been told yet, each once per session, while
    the note is still in the project."""
    from awb import rulesync

    if not session_id or root is None:
        return []
    code = Path(root).name
    try:
        names = sorted(f.name for f in rulesync.notices_dir(p).iterdir()
                       if _NOTE_RE.fullmatch(f.name) or _REDO_RE.fullmatch(f.name))
    except OSError:
        return []
    mark_path = rulesync._mark(p, session_id)
    mark = rulesync._read_mark(mark_path)
    seen = [x for x in (mark.get("notes") or []) if isinstance(x, str)]
    out: list[str] = []
    for name in names:
        if name in seen:
            continue
        f = rulesync.notices_dir(p) / name
        if f.is_symlink():
            continue
        data = rulesync._read_mark(f)
        if _REDO_RE.fullmatch(name):
            told = _redo_line(data, code)
            if told:
                out.append(told)
                seen.append(name)
            continue
        file, title = data.get("file"), data.get("title")
        if data.get("project") != code or not isinstance(file, str) or not _FILE_RE.fullmatch(file):
            continue
        if not isinstance(title, str) or not (Path(root) / FOLDER / file).is_file():
            continue
        out.append(LINE % (" ".join(title.split())[:MAX_TITLE], FOLDER, file))
        seen.append(name)
    if out:
        mark["notes"] = seen[-200:]
        mark.setdefault("digest", rulesync.digest(root))
        rulesync._write_mark(mark_path, mark)
    return out
