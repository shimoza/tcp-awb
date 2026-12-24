"""UX4: project requests to development and their answer notes.

A chain (UX review 2026-12-21, fix 8: two follow-ups of tcp-q4zj stayed open for two days after the fix was live).
An ask that names the handle of another ask of its project, in its text or with `--follows HANDLE`, is a follow-up of
it; the asks joined this way are one chain. The release that closes one ask of a chain closes the open ones of the
chain with it, each with a note that says so and how to take it back (`awb dev reopen`). A commit that names an ask
which is closed already still settles the open follow-ups of it. An open ask of the project outside the chain is
named in the note and the project closes one the release settled too with `awb dev settle HANDLE`.
"""
from __future__ import annotations

import fcntl
import hashlib
import json
import os
import re
import secrets
import shlex
import stat
import sys
from contextlib import contextmanager
from datetime import datetime, timedelta, timezone
from pathlib import Path

from awb import codes, config, events
from awb import jsonlimit

FOLDER = "notices/dev"
MAX_BYTES = 128 * 1024
FILE_RE = re.compile(r"\d{4}-\d{2}-\d{2}-" + codes.PROJECT + r"-[1-9][0-9]*\.md")
HANDLE_RE = re.compile(r"(?<![0-9A-Za-z])(\d{4}-\d{2}-\d{2}-" + codes.PROJECT + r"-[1-9][0-9]{0,3})(?![0-9A-Za-z])")
"""The handle of an ask: its file name without `.md` (2026-11-19-tcp-q7m4-5). A commit that names it closes the ask
when the deploy that makes the commit live ends well (Q-0007)."""
STILL_SHOWN = 6
"""Open asks outside the chain that the note of a release names."""
NEW_HOURS = 24
LATE_DAYS = 3
"""An open ask older than this is named in the owner status by its handle: "development is late: HANDLE"."""
"""The prompt hook shows an ask to an owner session only while it is new, the first hours after it was written; an
older open ask stays in `awb owner status`, the hand-over and the console (Q-0007)."""


class AskError(Exception):
    """A safe refusal with no argument values."""


class AskClosed(AskError):
    """The ask is closed already or belongs to another project."""


def screen(p: config.Paths, text: str) -> None:
    """The line format only (DMZ 4): valid UTF-8 and no control character. No name, data or secret check inside."""
    try:
        text.encode("utf-8")
    except UnicodeError:
        raise AskError("the text is not valid UTF-8") from None
    if any((ord(c) < 32 and c not in "\n\r\t") or ord(c) == 127 for c in text):
        raise AskError("the text carries a control character")


def folder(p: config.Paths) -> Path:
    for path in (p.shared, p.shared / "notices", p.shared / FOLDER):
        if path.is_symlink():
            raise AskError("the development notices folder is a link")
    return p.shared / FOLDER


@contextmanager
def _directory(path: Path):
    """Anchor every component before using it, including ancestors of the shared root."""
    path = Path(os.path.abspath(path))
    fd = os.open(path.anchor, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
    try:
        for part in path.parts[1:]:
            child = os.open(part, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW, dir_fd=fd)
            os.close(fd)
            fd = child
        yield fd
    finally:
        os.close(fd)


@contextmanager
def _child_directory(parent: int, name: str, *, create: bool = False, private: bool = False):
    created = False
    if create:
        try:
            os.mkdir(name, 0o700 if private else 0o750, dir_fd=parent)
            created = True
        except FileExistsError:
            pass
    fd = os.open(name, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW, dir_fd=parent)
    try:
        if created or private:
            inherited = os.fstat(parent).st_mode
            mode = 0o700 if private else (stat.S_ISGID | (inherited & 0o770)
                                         if inherited & stat.S_ISGID else 0o750)
            os.fchmod(fd, mode)
        yield fd
    finally:
        os.close(fd)


@contextmanager
def _notices_directory(p: config.Paths, *, create: bool = False, sub: str = "dev"):
    """`sub` is the folder of the asks under <shared>/notices: dev here, desk for awb.deskask (UXR9)."""
    with _directory(p.shared) as shared:
        with _child_directory(shared, "notices", create=create) as notices_fd:
            with _child_directory(notices_fd, sub, create=create) as fd:
                yield fd


@contextmanager
def _staged(directory: int, body: str):
    """Only complete files become visible requests; failures leave no partial ask."""
    name = ".ask-" + secrets.token_hex(16)
    fd = os.open(name, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o640, dir_fd=directory)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as stream:
            os.fchmod(stream.fileno(), 0o640)
            stream.write(body)
        yield name
    finally:
        try:
            os.unlink(name, dir_fd=directory)
        except FileNotFoundError:
            pass


def _bytes(path: Path, *, dir_fd: int | None = None) -> str:
    fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK, dir_fd=dir_fd)
    with os.fdopen(fd, "rb") as stream:
        info = os.fstat(stream.fileno())
        if not stat.S_ISREG(info.st_mode) or info.st_size > MAX_BYTES:
            raise AskError("the ask is not a bounded regular file")
        body = stream.read(MAX_BYTES + 1)
        if len(body) > MAX_BYTES:
            raise AskError("the ask is not a bounded regular file")
        return body.decode("utf-8")


def _unique_keys(pairs: list) -> dict:
    data = {}
    for key, value in pairs:
        if key in data:
            raise ValueError
        data[key] = value
    return data


def read(path: Path, *, text: str | None = None) -> dict:
    """Read the metadata of a request without trusting its content or path for display."""
    if not FILE_RE.fullmatch(path.name):
        raise AskError("give a development ask file")
    try:
        content = _bytes(path) if text is None else text
        if len(content.encode("utf-8")) > MAX_BYTES:
            raise ValueError
        line = content.splitlines()[0]
        if not line.startswith("<!-- ") or not line.endswith(" -->"):
            raise ValueError
        data = jsonlimit.loads(line[5:-4], object_pairs_hook=_unique_keys)
        # Escaped lone surrogates otherwise survive parsing and break later output.
        json.dumps(data, ensure_ascii=False).encode("utf-8")
        if not isinstance(data, dict) or not codes.is_project_code(data.get("project", "")):
            raise ValueError
        if not path.name[11:].startswith(data["project"] + "-"):
            raise ValueError
        if data.get("state") not in ("open", "closed") or not isinstance(data.get("blocks"), bool):
            raise ValueError
        if not isinstance(data.get("title"), str) or not data["title"] or len(data["title"]) > 120:
            raise ValueError
        if any(ord(c) < 32 or ord(c) == 127 for c in data["title"]):
            raise ValueError
        created = datetime.fromisoformat(data["created"])
        if created.utcoffset() is None:
            raise ValueError
    except (OSError, UnicodeError, ValueError, KeyError, TypeError, IndexError, RecursionError):
        raise AskError("the development ask cannot be read") from None
    return data


def _main_folder(root: Path) -> Path | None:
    """The project folder an ask is written for: `root` itself or for a side session's worktree
    (`<project>/.side/NAME`, awb/side.py) the main folder of its project only when the worktree's git link
    leads into that project's own .git (receipt._side_git); None for a .side folder that is no such worktree."""
    from awb import receipt, side

    if root.parent.name != side.SIDE_DIR or not codes.is_project_code(root.parent.parent.name):
        return root
    git = root / ".git"
    if git.is_symlink() or not git.is_file() or receipt._side_git(root, git) is None:
        return None
    return root.parent.parent


def _where(p: config.Paths, verb: str, command: str = "dev"):
    """(the registered project of the working folder, the side name or None): a side session's worktree
    (`<project>/.side/NAME`, _main_folder) counts as its project and names its side; AskError otherwise. `awb dev`
    and `awb desk ask` (awb/deskask.py) share this one check."""
    from awb import hooks, projects

    root = hooks.project_root(Path.cwd())
    main = _main_folder(root) if root is not None else None
    if main is None or not codes.is_project_code(main.name):
        raise AskError("run awb %s %s in a registered project" % (command, verb))
    pr = next((pr for pr in projects.load(p) if pr.code == main.name and
               Path(pr.path).resolve() == main.resolve() and pr.state in projects.LIVE_STATES), None)
    if pr is None:
        raise AskError("run awb %s %s in an active or parked registered project" % (command, verb))
    return pr, (root.name if main != root else None)


def _here(p: config.Paths, verb: str):
    """The registered project of the working folder (a side worktree counts as its project); AskError otherwise."""
    return _where(p, verb)[0]


MAX_VALUE = 300
"""The most characters of an answer message that the ask carries."""


def call_section(p: config.Paths, pr, run: str, number: int | None = None) -> str:
    """The "## Call" section of an ask: call `number` of the run log of the project (the last call with a status of
    400 or more without a number), read by lablog.read_call. It holds the method, the service, the path with every id
    as {id}, the keys of the request body (no value) and the status, error code and message of the answer. Every
    value passes `screen` as the text does; a value that fails is dropped with its key named."""
    from awb import lablog

    try:
        facts = lablog.read_call(Path(pr.path), run, pr.code, number)
    except lablog.CallError as exc:
        raise AskError(str(exc)) from None
    except OSError:
        raise AskError("the run log cannot be read") from None
    dropped: list[str] = []

    def keep(key: str, value) -> str | None:
        value = str(value)
        try:
            screen(p, value)
        except AskError:
            dropped.append(key)
            return None
        return " ".join(value.split())[:MAX_VALUE]

    answer = facts["answer"]
    lines = ["Run: %s, call %d of %d" % (facts["run"], facts["number"], facts["calls"])]
    request = [keep(k, facts[k]) for k in ("method", "service", "path")]
    if None not in request:
        lines.append("Request: %s" % " ".join(request))
    if facts["body_keys"] is not None:
        names = [k for k in (keep("body key", name) for name in facts["body_keys"]) if k is not None]
        lines.append("Body keys: %s" % (", ".join(names) if names else "none"))
    else:
        lines.append("Body keys: none (no JSON request body)")
    if facts["status"] is not None:
        status = keep("status", facts["status"])
        error = keep("error_code", answer["error_code"]) if "error_code" in answer else \
            keep("code", answer["code"]) if "code" in answer else None
        if status is not None:
            lines.append("Answer: %s" % " ".join(x for x in (status, error) if x))
    elif facts["refused"] is not None:
        shown = keep("refused", facts["refused"])
        if shown is not None:
            lines.append("Answer: refused by the key service: %s" % shown)
    for key in lablog.ERROR_KEYS:
        if key in answer and key not in dropped:
            shown = keep(key, answer[key])
            if shown is not None:
                lines.append("%s: %s" % (key, shown))
    if dropped:
        lines.append("Dropped, it failed the screen: %s" % ", ".join(dropped))
    section = "\n".join(lines)
    screen(p, section)
    return section


def _project_of(handle: str) -> str:
    """The project code inside a handle (2026-11-19-tcp-q7m4-5 gives tcp-q7m4)."""
    return handle[11:].rsplit("-", 1)[0]


def _refs(handle: str, data: dict, content: str) -> set[str]:
    """The asks of its own project an ask names: `follows` of its header and every handle in its title and text."""
    code = _project_of(handle)
    named = data.get("follows")
    named = [h for h in named if isinstance(h, str)] if isinstance(named, list) else []
    body = content.partition("\n")[2].partition("\n\n## Command\n\n")[0]
    return {h for h in set(named) | handles_in(body) if HANDLE_RE.fullmatch(h) and _project_of(h) == code
            and h != handle}


def _chains(p: config.Paths, code: str | None = None) -> tuple[dict[str, str], dict[str, set[str]]]:
    """(the state of every ask by its handle, the asks each ask is joined to) of project CODE or of all projects.
    A link counts both ways and only to an ask that is there. An unreadable ask is left out."""
    state: dict[str, str] = {}
    refs: dict[str, set[str]] = {}
    try:
        with _notices_directory(p) as directory:
            for name in sorted(os.listdir(directory)):
                if not FILE_RE.fullmatch(name) or (code is not None and _project_of(name[:-3]) != code):
                    continue
                try:
                    content = _bytes(Path(name), dir_fd=directory)
                    data = read(p.shared / FOLDER / name, text=content)
                except (AskError, OSError, UnicodeError):
                    continue
                state[name[:-3]] = data["state"]
                refs[name[:-3]] = _refs(name[:-3], data, content)
    except (OSError, AskError):
        return {}, {}
    links: dict[str, set[str]] = {h: set() for h in state}
    for h, named in refs.items():
        for other in named:
            if other in state:
                links[h].add(other)
                links[other].add(h)
    return state, links


def chain(p: config.Paths, handle: str) -> list[str]:
    """The open asks in one chain with HANDLE, itself left out, oldest first."""
    if not HANDLE_RE.fullmatch(handle):
        return []
    state, links = _chains(p, _project_of(handle))
    seen, todo = {handle}, [handle]
    while todo:
        for other in links.get(todo.pop(), ()):
            if other not in seen:
                seen.add(other)
                todo.append(other)
    return sorted(h for h in seen if h != handle and state.get(h) == "open")


def write(p: config.Paths, text: str, blocks: bool = False, command: str = "not supplied",
          error: str = "not supplied", run: str | None = None, call: int | None = None,
          follows: list[str] | None = None) -> Path:
    pr = _here(p, "ask")
    if not text.strip():
        raise AskError("give the ask some text")
    if call is not None and run is None:
        raise AskError("--call needs --run")
    screen(p, "\n".join((pr.code, text, command, error)))
    section = call_section(p, pr, run, call) if run is not None else None
    title = " ".join(text.splitlines()[0].split())[:120] or "development request"
    now = datetime.now(timezone.utc)
    data = dict(project=pr.code, title=title, created=now.isoformat(), blocks=blocks, state="open")
    if follows:
        known = {h for h, _ in project_asks(p, pr.code, closed=True)}
        if any(not isinstance(h, str) or not HANDLE_RE.fullmatch(h) or h not in known for h in follows):
            raise AskError("--follows takes the handle of an ask of this project (awb dev status --all lists them)")
        data["follows"] = sorted(set(follows))
    body = ("<!-- %s -->\n# %s\n\nProject: %s\nBlocks: %s\n\n## Text\n\n%s\n\n## Command\n\n%s\n\n"
            "## Error\n\n%s\n") % (json.dumps(data), title, pr.code, "yes" if blocks else "no", text, command, error)
    if section is not None:
        body += "\n## Call\n\n%s\n" % section
    if len(body.encode("utf-8")) > MAX_BYTES:
        raise AskError("the ask is too large")
    target = folder(p)
    with _notices_directory(p, create=True) as directory:
        with _staged(directory, body) as temp:
            for n in range(1, 10000):
                path = target / ("%s-%s-%d.md" % (now.date(), pr.code, n))
                try:
                    os.link(temp, path.name, src_dir_fd=directory, dst_dir_fd=directory,
                            follow_symlinks=False)
                except FileExistsError:
                    continue
                events.start("ask", path.name[:-3], project=pr.code, board=p.shared / "build", now=now)
                return path
    raise AskError("too many requests today")


def wait_line(path: Path) -> str:
    """The background wait of the asker, of a dev and of a desk ask: it ends when the ask is closed. The state stands
    in the first line; a quote in the title is escaped there, so a title cannot end the wait."""
    return ("wait for the answer in the background: until head -n 1 %s | grep -q '\"state\": \"closed\"'; "
            "do sleep 60; done" % shlex.quote(str(path)))


def open_asks(p: config.Paths) -> list[tuple[Path, dict]]:
    out = []
    try:
        with _notices_directory(p) as directory:
            for name in sorted(os.listdir(directory)):
                if not FILE_RE.fullmatch(name):
                    continue
                path = p.shared / FOLDER / name
                try:
                    body = _bytes(Path(name), dir_fd=directory)
                    data = read(path, text=body)
                    if data["state"] != "open":
                        continue
                    screen(p, body + "\n" + json.dumps(data, ensure_ascii=False))
                except (AskError, OSError, UnicodeError):
                    continue
                out.append((path, data))
    except (OSError, AskError):
        return out
    return out


def project_asks(p: config.Paths, code: str, closed: bool = False) -> list[tuple[str, dict]]:
    """(handle, header) of the asks of one project, oldest first; open ones only unless `closed` (tcp-bytg ask 9 of
    2026-11-21: a session saw an answer only as a new note and could not list its open asks). Only the header is
    read; an unreadable ask is left out."""
    out = []
    try:
        with _notices_directory(p) as directory:
            for name in sorted(os.listdir(directory)):
                if not FILE_RE.fullmatch(name) or not name[11:].startswith(code + "-"):
                    continue
                try:
                    data = read(p.shared / FOLDER / name, text=_bytes(Path(name), dir_fd=directory))
                except (AskError, OSError, UnicodeError):
                    continue
                if data["project"] == code and (closed or data["state"] == "open"):
                    out.append((name[:-3], data))
    except (OSError, AskError):
        return out
    return sorted(out, key=lambda hd: (hd[1]["created"], hd[0]))


def status_lines(asks: list[tuple[str, dict]]) -> list[str]:
    lines = []
    for handle, d in asks:
        state = d["state"] + (" blocks" if d.get("blocks") and d["state"] == "open" else "")
        line = "%-28s %-12s %s" % (handle, state, d["title"])
        if isinstance(d.get("reopened"), int) and d["reopened"] > 0:
            line += "  reopened %d" % d["reopened"]
        if d["state"] == "closed" and d.get("settled") and not d.get("answer"):
            line += "  (settled by the project)"
        elif d["state"] == "closed":
            line += "  (answer %s%s)" % (d.get("answer", "-"),
                                         ", release %s" % str(d["release"])[:7] if d.get("release") else "")
        lines.append(line)
    return lines


def answer(p: config.Paths, code: str, file: str, title: str, text: str) -> Path:
    """Deliver the checked note first; only a successfully delivered note closes the ask."""
    if not codes.is_project_code(code):
        raise AskError("give a project code")
    target = folder(p)
    path = Path(file)
    if path.parent == Path("."):
        path = target / path.name
    elif path.parent == Path(FOLDER):
        path = p.shared / path
    if Path(os.path.abspath(path.parent)) != Path(os.path.abspath(target)) or not FILE_RE.fullmatch(path.name):
        raise AskError("the answer must name a development ask file")
    return _close(p, path, title, text, code=code)[0]


def command_of(content: str) -> str | None:
    """The command recorded with `--command` in the body of an ask, on one line; None when none was supplied."""
    _, found, rest = content.partition("\n\n## Command\n\n")
    if not found:
        return None
    command = " ".join(rest.partition("\n\n## Error\n\n")[0].split())[:MAX_VALUE]
    return None if command in ("", "not supplied") else command


def _close(p: config.Paths, path: Path, title, text, *, code: str | None = None,
           extra: dict | None = None, sub: str = "dev") -> tuple[Path, dict]:
    """Write the note into the asking project, then mark the ask closed with the note (and `extra`). `title` and
    `text` may be functions of the ask's header with the recorded `command` added (None without one). Returns the note and the header. `sub` dev or desk (UXR9): only a
    dev ask has a line in the events file."""
    from awb import devnote

    try:
        with _notices_directory(p, sub=sub) as directory:
            # Lock the directory, not the request inode which closing replaces.
            fcntl.flock(directory, fcntl.LOCK_EX)
            content = _bytes(Path(path.name), dir_fd=directory)
            data = read(path, text=content)
            if (code is not None and data["project"] != code) or data["state"] != "open":
                raise AskClosed("the ask is closed or belongs to another project")
            view = dict(data, command=command_of(content))
            title = title(view) if callable(title) else title
            text = text(view) if callable(text) else text
            screen(p, content + "\n" + json.dumps(data, ensure_ascii=False))
            screen(p, title + "\n" + text)
            body = content.partition("\n")[2]
            note = devnote.write(p, data["project"], title, text)
            data.update(state="closed", answer=devnote.FOLDER + "/" + note.name,
                        answered=datetime.now(timezone.utc).isoformat(), **(extra or {}))
            with _staged(directory, "<!-- %s -->\n%s" % (json.dumps(data), body)) as temp:
                os.replace(temp, path.name, src_dir_fd=directory, dst_dir_fd=directory)
    except FileNotFoundError:
        # a handle that names no ask read as a fault of the storage
        raise AskError("no %s ask %s: awb %s lists the asks" % (
            "desk" if sub == "desk" else "development", path.stem,
            "desk list" if sub == "desk" else "dev status --all")) from None
    except (OSError, UnicodeError, ValueError):
        raise AskError("the %s answer cannot be stored" % ("desk" if sub == "desk" else "development")) from None
    if sub == "dev":
        events.end("ask", path.name[:-3], "ok", project=data["project"], board=p.shared / "build")
    return note, data


def reopen(p: config.Paths, handle: str, error: str) -> Path:
    """Take a closed ask of the project of the working folder back to open (B-101): `reopened` counts the takes back,
    `reopened_at` and `reopened_release` (the release it failed on) say when and where, "## Reopened N" with the
    error is appended to the text and the ask starts again in the events file. An open ask and another project's ask
    are refused."""
    pr = _here(p, "reopen")
    if not HANDLE_RE.fullmatch(handle):
        raise AskError("give a development ask handle")
    if not error.strip():
        raise AskError("give the error text")
    path = folder(p) / (handle + ".md")
    try:
        with _notices_directory(p) as directory:
            fcntl.flock(directory, fcntl.LOCK_EX)
            content = _bytes(Path(path.name), dir_fd=directory)
            data = read(path, text=content)
            if data["project"] != pr.code:
                raise AskError("the ask belongs to another project")
            if data["state"] != "closed":
                raise AskError("the ask is open: nothing to reopen")
            count = (data["reopened"] if isinstance(data.get("reopened"), int) else 0) + 1
            release = data.get("release")
            now = datetime.now(timezone.utc)
            section = "\n## Reopened %d\n\n%s%s\n" % (
                count, "Failed in release %s.\n\n" % str(release)[:7] if release else "", error)
            screen(p, content + "\n" + section + "\n" + json.dumps(data, ensure_ascii=False))
            body = content.partition("\n")[2].rstrip("\n") + "\n" + section
            if len(body.encode("utf-8")) > MAX_BYTES:
                raise AskError("the ask is too large")
            for key in ("answer", "answered", "release"):
                data.pop(key, None)
            data.update(state="open", reopened=count, reopened_at=now.isoformat(), reopened_release=release)
            with _staged(directory, "<!-- %s -->\n%s" % (json.dumps(data), body)) as temp:
                os.replace(temp, path.name, src_dir_fd=directory, dst_dir_fd=directory)
    except (OSError, UnicodeError, ValueError):
        raise AskError("the development ask cannot be reopened") from None
    events.start("ask", handle, project=pr.code, board=p.shared / "build", now=now)
    return path


def settle(p: config.Paths, handle: str) -> Path:
    """`awb dev settle HANDLE`: the project closes an open ask of its own that a release or an answer to another ask
    settled too or that it needs no more. The header gets `settled` with the time; no note is written, the project
    did it itself. A closed ask and another project's ask are refused."""
    pr = _here(p, "settle")
    if not HANDLE_RE.fullmatch(handle):
        raise AskError("give a development ask handle")
    path = folder(p) / (handle + ".md")
    try:
        with _notices_directory(p) as directory:
            fcntl.flock(directory, fcntl.LOCK_EX)
            content = _bytes(Path(path.name), dir_fd=directory)
            data = read(path, text=content)
            if data["project"] != pr.code:
                raise AskError("the ask belongs to another project")
            if data["state"] != "open":
                raise AskError("the ask is closed already")
            data.update(state="closed", settled=datetime.now(timezone.utc).isoformat())
            with _staged(directory, "<!-- %s -->\n%s" % (json.dumps(data), content.partition("\n")[2])) as temp:
                os.replace(temp, path.name, src_dir_fd=directory, dst_dir_fd=directory)
    except FileNotFoundError:
        raise AskError("no development ask %s: awb dev status --all lists the asks of this project" % handle) from None
    except (OSError, UnicodeError, ValueError):
        raise AskError("the development ask cannot be settled (its file could not be read or written)") from None
    events.end("ask", handle, "ok", project=pr.code, board=p.shared / "build")
    return path


_FOLLOW_WORDS = re.compile(r"(?i)\b(?:follow[- ]?up|still\s+(?:refus|fail|open|wrong|broken|block|miss|the\s+same)\w*"
                           r"|reply\s+to|after\s+the\s+(?:\w+\s+){0,2}(?:fix|release|answer|note))\b")
FOLLOW_DAYS = 3
FOLLOW_SHOWN = 5


def follow_lines(p: config.Paths, path: Path, text: str) -> list[str]:
    """What `awb dev ask` says about the chain of the new ask: the asks it follows, or, when its text reads as a
    follow-up and names none, the asks of the project of the last FOLLOW_DAYS days by their handles alone, so the
    next one names its chain."""
    handle = path.name[:-3]
    try:
        state, links = _chains(p, _project_of(handle))
    except Exception:
        return []
    joined = sorted(links.get(handle, ()))
    if joined:
        return ["follows %s: the release that settles one closes the open asks of the chain" % ", ".join(joined)]
    if not _FOLLOW_WORDS.search(text):
        return []
    day = datetime.now(timezone.utc).date() - timedelta(days=FOLLOW_DAYS)
    recent = sorted(h for h in state if h != handle and h[:10] >= day.isoformat())[-FOLLOW_SHOWN:]
    if not recent:
        return []
    return ["this reads as a follow-up and names no earlier ask (%s): name its handle in the text or with --follows "
            "next time, then one release closes the chain; `awb dev settle HANDLE` closes an ask a release settled "
            "too" % ", ".join(recent)]


def handles_in(text: str) -> set[str]:
    """The ask handles a commit message names."""
    return set(HANDLE_RE.findall(text or ""))


def open_handles(p: config.Paths) -> set[str]:
    """The handles a release can settle (the deploy plan): the open asks and each closed ask an open ask is joined
    to, since a commit that names it settles its open follow-ups. Handles alone: nothing of a text leaves."""
    state, links = _chains(p)
    return {h for h, s in state.items() if s == "open" or any(state.get(o) == "open" for o in links.get(h, ()))}


def released(p: config.Paths, handles, release: str) -> tuple[list[str], bool]:
    """Close each open ask a released commit names: the note "live in release X" into the asking project, then the
    state `closed` with the release (Q-0007). An ask that is closed already is passed over. Returns the lines and
    whether every open ask named was closed."""
    from awb import devnote

    if not isinstance(release, str) or not re.fullmatch(r"[0-9a-f]{40}", release):
        raise AskError("give the full commit id of the release")
    short = release[:7]
    lines, ok = [], True
    named = sorted(set(handles))
    for handle in named:
        if not HANDLE_RE.fullmatch(handle):
            lines.append("not a development ask handle: skipped")
            ok = False
            continue
        path = folder(p) / (handle + ".md")
        joined = [h for h in chain(p, handle) if h not in named]
        others = [h for h, _ in project_asks(p, _project_of(handle)) if h != handle and h not in joined
                  and h not in named]
        still = (" Still open of this project: %s. If this release settles one of them too, close it with "
                 "`awb dev settle HANDLE`." % ", ".join(others[:STILL_SHOWN])) if others else ""
        try:
            note, data = _close(
                p, path, "live in release %s" % short,
                lambda d: "Your development ask %s/%s (%s) is live in release %s. Check it in this project and "
                          "close the item.%s%s" % (FOLDER, path.name, d["title"], short,
                                                   " Run the command you recorded again: %s" % d["command"]
                                                   if d["command"] else "", still),
                extra=dict(release=release))
        except AskClosed:
            pass                            # closed before: its open follow-ups still close with this release
        except (AskError, devnote.NoteError) as err:
            lines.append("%s: not closed (%s)" % (handle, err))
            ok = False
            continue
        else:
            lines.append("%s: development ask %s live in release %s, note %s/%s" % (
                data["project"], handle, short, devnote.FOLDER, note.name))
        for member in joined:
            mpath = folder(p) / (member + ".md")
            try:
                note, data = _close(
                    p, mpath, "live in release %s" % short,
                    lambda d: "Your development ask %s/%s (%s) is in one chain with %s, which release %s settles, "
                              "so it is closed with it. Check it in this project. If it still fails: "
                              "`awb dev reopen %s --error TEXT`.%s" % (
                                  FOLDER, mpath.name, d["title"], handle, short, member,
                                  " Run the command you recorded again: %s" % d["command"] if d["command"] else ""),
                    extra=dict(release=release, chain=handle))
            except AskClosed:
                continue
            except (AskError, devnote.NoteError) as err:
                lines.append("%s: not closed (%s)" % (member, err))
                ok = False
                continue
            lines.append("%s: development ask %s closed with its chain (%s) in release %s, note %s/%s" % (
                data["project"], member, handle, short, devnote.FOLDER, note.name))
    return lines, ok


def _asked_at(data: dict) -> datetime:
    """C-22: when the ask was last put to development: its `reopened_at` after `awb dev reopen`, else `created`."""
    try:
        at = datetime.fromisoformat(data["reopened_at"])
        if at.utcoffset() is not None:
            return at
    except (KeyError, TypeError, ValueError):
        pass
    return datetime.fromisoformat(data["created"])


def _seen_name(path: Path, data: dict) -> str:
    """C-22: the seen mark of an ask: its file name, with the reopened count after a reopen, so a session that saw it
    before sees it again."""
    n = data.get("reopened")
    return path.name if not isinstance(n, int) or isinstance(n, bool) or n < 1 else "%s.%d" % (path.name, n)


def notices(p: config.Paths, cwd: str, session_id: str | None) -> list[str]:
    """An owner session in a repository checkout sees each open ask once, while it is new (NEW_HOURS)."""
    if config.is_work_user() or config.is_build_user() or not isinstance(session_id, str) or not session_id:
        return []
    root = Path(cwd).resolve()
    if not any((r / ".git").exists() and (r / "awb/cli.py").is_file() and
               (r / "seal/work-claude/CLAUDE.md").is_file() for r in (root, *root.parents)):
        return []
    try:
        sid = hashlib.sha256(session_id.encode()).hexdigest()
    except UnicodeError:
        return []
    out = []
    cutoff = datetime.now(timezone.utc) - timedelta(hours=NEW_HOURS)
    asks = [(path, data) for path, data in open_asks(p) if _asked_at(data) >= cutoff]
    if not asks:
        return out
    # The owner's group may write notices, but not the work user's sessions directory.
    try:
        with _notices_directory(p) as directory:
            with _child_directory(directory, ".seen-" + sid, create=True, private=True) as marks:
                for path, data in asks:
                    try:
                        fd = os.open(_seen_name(path, data), os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW,
                                     0o600, dir_fd=marks)
                    except FileExistsError:
                        continue
                    os.close(fd)
                    out.append("request from %s: %s (%s/%s)" %
                               (data["project"], data["title"], FOLDER, path.name))
    except OSError:
        return out
    return out


def status_items(p: config.Paths, view: str) -> list:
    from awb.ownerwait import Item, WHERE_STEERING

    asks = open_asks(p)
    if view in ("dev", "all"):
        return [Item(data["project"], "%s%s (%s/%s)" %
                     (data["title"], " [blocks]" if data["blocks"] else "", FOLDER, path.name),
                     WHERE_STEERING, kind="dev") for path, data in asks]
    now = datetime.now(timezone.utc)
    cutoff = now - timedelta(hours=24)
    overdue = sorted({data["project"] for _, data in asks if _asked_at(data) < cutoff})
    late = sorted(path.name[:-3] for path, data in asks if _asked_at(data) < now - timedelta(days=LATE_DAYS))
    return ([Item(code, "development owes %s an answer" % code, "", kind="dev-overdue") for code in overdue]
            + [Item(handle, "development is late: %s" % handle, "", kind="dev-overdue") for handle in late])


def main(argv: list[str] | None = None) -> int:
    from awb import projects
    from awb.cli import SafeParser

    class AskParser(SafeParser):
        def error(self, message):
            # argparse's repr quoting can defeat value masking when an argument contains quotes.
            super().error("invalid arguments")

    ap = AskParser(prog="awb dev", description="Requests from a project to development.")
    sub = ap.add_subparsers(dest="cmd", required=True)
    ask = sub.add_parser("ask", help="write a request from the current project for what must be fixed or changed in the Workbench (a tooling bug, "
                                     "a missing shared tool or package, a tool permission); no content check")
    ask.add_argument("text", metavar="TEXT")
    ask.add_argument("--blocks", action="store_true", help="mark the request as blocking the project task")
    ask.add_argument("--command", default="not supplied", help="the command that failed, recorded without running it")
    ask.add_argument("--error", default="not supplied", help="the error text of that command")
    ask.add_argument("--run", metavar="RUN", help="attach a call of this lab run of the project (its log in "
                                                  "notes/lab-runs): method, service, path with {id}, body keys, answer")
    ask.add_argument("--call", type=int, metavar="N", help="with --run: call N of the log (default: the last call "
                                                            "with a status of 400 or more)")
    ask.add_argument("--follows", action="append", metavar="HANDLE",
                     help="this ask follows an earlier ask of the project: the release that settles one closes "
                          "both (a handle named in TEXT counts the same way)")
    st = sub.add_parser("status", help="the open asks of the current project (--all: the answered ones too)")
    st.add_argument("--all", action="store_true", help="also the closed asks with their answer note")
    close = sub.add_parser("close", help="close the open asks a released commit names (the deploy runs it as the "
                                         "work user)")
    close.add_argument("--release", required=True, metavar="COMMIT", help="the full commit id of the live release")
    close.add_argument("handles", nargs="+", metavar="HANDLE", help="an ask file name without .md")
    again = sub.add_parser("reopen", help="take a closed ask of the current project back to open")
    again.add_argument("handle", metavar="HANDLE", help="an ask file name without .md")
    again.add_argument("--error", required=True, metavar="TEXT", help="what failed after the release")
    done = sub.add_parser("settle", help="close an open ask of the current project yourself: a release or an answer "
                                         "to another ask settled it too or it is needed no more")
    done.add_argument("handles", nargs="+", metavar="HANDLE", help="an ask file name without .md")
    args = ap.parse_args(argv)
    if args.cmd == "settle":
        code = 0
        for handle in args.handles:
            try:
                path = settle(config.paths(), handle)
            except (AskError, projects.ProjectError, OSError) as exc:
                print("awb dev settle: %s" % (exc if isinstance(exc, AskError) else type(exc).__name__),
                      file=sys.stderr)
                code = 2
                continue
            print("%s/%s settled by the project" % (FOLDER, path.name))
        return code
    if args.cmd == "reopen":
        try:
            path = reopen(config.paths(), args.handle, args.error)
        except (AskError, projects.ProjectError, OSError) as exc:
            print("awb dev reopen: %s" % (exc if isinstance(exc, AskError) else type(exc).__name__), file=sys.stderr)
            return 2
        print("%s/%s reopened; development will see it again" % (FOLDER, path.name))
        return 0
    if args.cmd == "status":
        p = config.paths()
        try:
            pr = _here(p, "status")
        except (AskError, projects.ProjectError, OSError) as exc:
            print("awb dev status: %s" % (exc if isinstance(exc, AskError) else type(exc).__name__), file=sys.stderr)
            return 2
        asks = project_asks(p, pr.code, closed=args.all)
        for line in status_lines(asks):
            print(line)
        n_open = sum(1 for _, d in asks if d["state"] == "open")
        print("%s: %d open ask(s)%s" % (pr.code, n_open, "" if args.all else "; --all lists the answered ones too"))
        return 0
    if args.cmd == "close":
        try:
            lines, ok = released(config.paths(), args.handles, args.release)
        except (AskError, OSError) as exc:
            print("awb dev close: %s" % (exc if isinstance(exc, AskError) else type(exc).__name__), file=sys.stderr)
            return 2
        for line in lines:
            print(line)
        return 0 if ok else 2
    try:
        path = write(config.paths(), args.text, args.blocks, args.command, args.error, args.run, args.call,
                     args.follows)
    except (AskError, projects.ProjectError, OSError) as exc:
        reason = str(exc) if isinstance(exc, AskError) else type(exc).__name__
        print("awb dev ask: %s" % reason, file=sys.stderr)
        return 2
    print("%s/%s written; development will see it at its next prompt" % (FOLDER, path.name))
    print(wait_line(path))
    for line in follow_lines(config.paths(), path, args.text):
        print(line)
    return 0
