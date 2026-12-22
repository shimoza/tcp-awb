"""The look back when the register grows (F4 of the leak analysis of 2026-12-22, root cause 2): a name is searched for
where it may already stand at the moment it is registered, not at the next weekly build.

`awb register add` calls `report` after the new forms are stored. It takes the new forms from the command itself and never
reads the register. The places, in this order:

    public     the released facts and their changelog (RELEASED.jsonl, RELEASED-CHANGES.jsonl) and every built folder of a
               release date
    knowledge  the entries of the knowledge base
    shared     the rest of the shared layer
    projects   the folder of every active or parked project

A line names the kind of the hit (in the text, in a file name), the place, the line and the fact id, never the value: a
part of a path that holds the name is shown as `[name]`. What was not read is said: a folder or a file that cannot be
opened, a text over MAX_FILE, a binary file (counted), what was left when TIME_LIMIT ended or the owner pressed Ctrl-C.
Nothing here can undo or fail the registration.

Not searched: a `.git` folder, a virtual environment, `node_modules` and `__pycache__` (SKIP_DIRS), a link."""
from __future__ import annotations

import json
import os
import re
import stat
import sys
import time
from collections import Counter
from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable, Iterable, Iterator

from awb import codes, config, register
from awb.matcher import _MARKUP_RE, Matcher

PUBLIC, KNOWLEDGE, SHARED, PROJECTS = "public", "knowledge", "shared", "projects"
TITLES = {PUBLIC: "PUBLIC, the released dataset", KNOWLEDGE: "the knowledge base", SHARED: "the shared layer",
          PROJECTS: "the open project folders"}
RELEASED = ("RELEASED.jsonl", "RELEASED-CHANGES.jsonl")
SKIP_DIRS = frozenset((".git", ".venv", "venv", "node_modules", "__pycache__"))
MAX_FILE = 32 * 1024 * 1024
"""Bytes of one text file that is searched; a larger one is named as not read."""
TIME_LIMIT = 180.0
"""Seconds the whole look back may take. The public files and the knowledge base come first."""
FILES_SHOWN = 20
"""Files named per place; the rest are counted. The public place names every file."""
LINES_SHOWN = 5
FOLDERS_SHOWN = 6

_FACT_RE = re.compile(r"\b(%s)\b" % codes.KB)
_ESCAPE_RE = re.compile(r"\\u([0-9a-fA-F]{4})")
_NOT_ALNUM = {i: None for i in range(128) if not chr(i).isalnum()}


@dataclass
class Hit:
    place: str
    where: str                       # the path below its place, the name in it as [name]
    lines: list[tuple[int, str]] = field(default_factory=list)      # (line, fact id or "")
    in_name: bool = False


@dataclass
class Result:
    hits: list[Hit] = field(default_factory=list)
    unread: list[tuple[str, str]] = field(default_factory=list)      # (place, what and why)
    closed: dict[str, list[str]] = field(default_factory=dict)       # place: paths the owner may not open
    read: Counter = field(default_factory=Counter)
    binary: Counter = field(default_factory=Counter)


class _Stop(Exception):
    pass


class Forms:
    """The new forms, searched for with the matcher of every other name check."""

    def __init__(self, entries: Iterable[register.Entry]):
        self._matcher = Matcher(register.forms_for_matching(entries))
        # a plain text can only hold a form of plain letters and digits
        self._skeletons = {n.skeleton for n in self._matcher._needles if n.skeleton.isascii()}

    def _possible(self, text: str) -> bool:
        """False when no form can be in `text`: a plain text without the letters of a form in a row, with every separator
        and every html tag left out. It saves the slow search for nearly every file."""
        if not text.isascii():
            return True
        for view in (text, _MARKUP_RE.sub("", text) if "<" in text else ""):
            bare = view.translate(_NOT_ALNUM).lower()
            if any(s in bare for s in self._skeletons):
                return True
        return False

    def starts(self, text: str) -> list[int]:
        return [s.start for s in self._matcher.find(text)] if self._possible(text) else []

    def masked(self, text: str) -> str:
        spans = self._matcher.find(text)
        return self._matcher.replace(text, spans, lambda s: "[name]") if spans else text


def _unescaped(text: str) -> str:
    """JSON escapes of one character as the character (a name with an umlaut in a file written as plain ASCII)."""
    return _ESCAPE_RE.sub(lambda m: chr(int(m[1], 16)) if int(m[1], 16) >= 0x80 else m[0], text)


def _shown(path: str, forms: Forms) -> str:
    return "".join(c if c.isprintable() else "?" for c in "/".join(forms.masked(x) for x in path.split("/")))


def _read(path: str) -> bytes:
    """The bytes of a plain file. ValueError for one over MAX_FILE."""
    fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK | os.O_CLOEXEC)
    with os.fdopen(fd, "rb") as stream:
        if not stat.S_ISREG(os.fstat(fd).st_mode):
            raise OSError("no plain file")
        head = stream.read(8192)
        if _binary(head):
            return head
        data = head + stream.read(MAX_FILE + 1 - len(head))
    if len(data) > MAX_FILE:
        raise ValueError
    return data


def _binary(head: bytes) -> bool:
    return b"\0" in head and not head.startswith((b"\xff\xfe", b"\xfe\xff"))


def _text(data: bytes) -> str:
    return data.decode("utf-16" if data.startswith((b"\xff\xfe", b"\xfe\xff")) else "utf-8", "replace")


class _Scan:
    def __init__(self, forms: Forms, limit: float, clock: Callable[[], float]):
        self.forms, self.clock, self.end = forms, clock, clock() + limit
        self.result = Result()

    def tick(self) -> None:
        if self.clock() > self.end:
            raise _Stop

    def file(self, place: str, path: str, where: str) -> None:
        self.tick()
        r = self.result
        name = where.rsplit("/", 1)[-1]
        if self.forms.starts(name):
            r.hits.append(Hit(place, _shown(where, self.forms), in_name=True))
        try:
            data = _read(path)
        except FileNotFoundError:
            return                                  # gone since the folder was listed
        except ValueError:
            r.unread.append((place, "%s (over %d MB)" % (_shown(where, self.forms), MAX_FILE // 1024 ** 2)))
            return
        except OSError:
            self.closed(place, path, where)
            return
        if _binary(data[:8192]):
            r.binary[place] += 1
            return
        r.read[place] += 1
        text = _unescaped(_text(data))
        starts = self.forms.starts(text)
        if starts:
            rows = text.split("\n")
            entry = Path(name).stem if _FACT_RE.fullmatch(Path(name).stem) else ""
            found = []
            for n in sorted({text.count("\n", 0, s) + 1 for s in starts}):
                m = _FACT_RE.search(rows[n - 1])
                found.append((n, entry or (m[1] if m else "")))
            r.hits.append(Hit(place, _shown(where, self.forms), found))

    def closed(self, place: str, path: str, where: str) -> None:
        try:
            st = os.lstat(path)
            if stat.S_ISREG(st.st_mode) and not st.st_size:
                return                              # an empty mark or lock file holds nothing
        except OSError:
            pass
        self.result.closed.setdefault(place, []).append(_shown(where, self.forms))

    def tree(self, place: str, top: Path, label: str = "", skip: frozenset[str] = frozenset()) -> None:
        def failed(err: OSError) -> None:
            path = err.filename or str(top)
            rel = os.path.relpath(path, top)
            self.closed(place, path, os.path.join(label, "" if rel == "." else rel).rstrip("/") or "the folder")

        for folder, dirs, files in os.walk(top, onerror=failed):
            rel = os.path.relpath(folder, top)
            rel = "" if rel == "." else rel
            dirs[:] = sorted(d for d in dirs if d not in SKIP_DIRS and os.path.join(rel, d) not in skip
                             and not os.path.islink(os.path.join(folder, d)))
            for d in dirs:
                if self.forms.starts(d):
                    self.result.hits.append(Hit(place, _shown(os.path.join(label, rel, d), self.forms), in_name=True))
            for f in sorted(files):
                if os.path.join(rel, f) not in skip and not os.path.islink(os.path.join(folder, f)):
                    self.file(place, os.path.join(folder, f), os.path.join(label, rel, f))


def _release_days(base: Path) -> set[str]:
    """The dates of the releases, from the two released files. A line that does not read is passed over: the text is
    searched in any case."""
    days: set[str] = set()
    try:
        lines = _text(_read(str(base / RELEASED[1]))).splitlines()
    except (OSError, ValueError):
        return days
    for line in lines:
        try:
            row = json.loads(line)
        except (ValueError, RecursionError):
            continue
        if isinstance(row, dict):
            days.update(x for x in [row.get("release"), row.get("date"), row.get("since"),
                                    *(row["releases"] if isinstance(row.get("releases"), list) else [])]
                        if isinstance(x, str))
    return days


def _public(scan: _Scan, base: Path) -> frozenset[str]:
    """Search what is public and return what of the shared layer it covered."""
    done = {"datasets/" + n for n in RELEASED}
    for name in RELEASED:
        if os.path.lexists(base / name):
            scan.file(PUBLIC, str(base / name), name)
        else:
            scan.result.unread.append((PUBLIC, "%s (not on this machine)" % name))
    for day in sorted(_release_days(base), reverse=True):
        folder = base / ("tcp-facts-" + day)
        if re.fullmatch(r"\d{4}-\d{2}-\d{2}", day) and folder.is_dir() and not folder.is_symlink():
            done.add("datasets/" + folder.name)
            scan.tree(PUBLIC, folder, folder.name)
    return frozenset(done)


def _open_projects(p: config.Paths) -> Iterator[tuple[str, Path]]:
    from awb import projects

    for pr in projects.load(p):
        if pr.state in projects.LIVE_STATES:
            yield pr.code, Path(pr.path)


def scan(entries: Iterable[register.Entry], p: config.Paths, *, limit: float | None = None,
         clock: Callable[[], float] = time.monotonic) -> Result:
    """Where the forms of `entries` already stand. Never raises for a place that cannot be read: it is in `unread`."""
    s = _Scan(Forms(entries), TIME_LIMIT if limit is None else limit, clock)
    left = [PUBLIC, KNOWLEDGE, SHARED, PROJECTS]
    covered: frozenset[str] = frozenset()
    why = "the time limit of %d s ended" % (TIME_LIMIT if limit is None else limit)
    try:
        for place in list(left):
            try:
                if place == PUBLIC:
                    covered = _public(s, p.shared / "datasets")
                elif place == KNOWLEDGE:
                    if p.kb.is_dir():
                        s.tree(place, p.kb)
                    else:
                        s.result.unread.append((place, "the folder (not on this machine)"))
                elif place == SHARED:
                    s.tree(place, p.shared, skip=covered)
                else:
                    _projects(s, p)
            except (OSError, ValueError, RecursionError, MemoryError) as err:
                s.result.unread.append((place, "a part of it (%s)" % type(err).__name__))
            left.remove(place)
    except _Stop:
        pass
    except KeyboardInterrupt:
        why = "stopped by you"
    for n, place in enumerate(left):
        s.result.unread.append((place, ("the rest" if n == 0 else "all of it") + " (%s)" % why))
    return s.result


def _projects(s: _Scan, p: config.Paths) -> None:
    from awb import projects

    try:
        rows = list(_open_projects(p))
    except projects.ProjectError:
        s.result.unread.append((PROJECTS, "all of it (projects.tsv cannot be read)"))
        return
    for code, folder in rows:
        if not folder.is_dir():
            s.result.unread.append((PROJECTS, "%s (no folder that can be read)" % code))
            continue
        s.tree(PROJECTS, folder, code)


def _hit_line(h: Hit) -> str:
    if h.in_name:
        return "  %s: in the file name" % h.where
    ids = list(dict.fromkeys(i for _, i in h.lines if i))
    more = len(h.lines) - LINES_SHOWN
    text = "  %s: in the text, line %s%s" % (h.where, ", ".join(str(n) for n, _ in h.lines[:LINES_SHOWN]),
                                           " and %d more" % more if more > 0 else "")
    return text + (" (%s)" % ", ".join(ids) if ids else "")


def _closed_line(paths: list[str]) -> str:
    """The paths that cannot be opened, counted per folder (the first two parts of the path)."""
    if len(paths) <= 3:
        return "%s (cannot be read)" % ", ".join(paths)
    per = Counter("/".join(x.split("/")[:-1][:2]) or x for x in paths)
    more = len(per) - FOLDERS_SHOWN
    return "%d files or folders (cannot be read by you), in %s%s" % (
        len(paths), ", ".join("%s %d" % kv for kv in per.most_common(FOLDERS_SHOWN)),
        " and %d more folders" % more if more > 0 else "")


def lines_of(r: Result) -> list[str]:
    """What the owner reads: one line when nothing was found, the public hits first, then what was not read."""
    out = []
    total = sum(r.read.values())
    if not r.hits:
        out.append("look back: the new forms stand in none of %d files" % total)
    else:
        out.append("look back: the new forms already stand in %d place%s of %d files"
                   % (len(r.hits), "" if len(r.hits) == 1 else "s", total))
        for place, title in TITLES.items():
            hits = [h for h in r.hits if h.place == place]
            if not hits:
                continue
            out.append("%s:" % title)
            shown = hits if place == PUBLIC else hits[:FILES_SHOWN]
            out += [_hit_line(h) for h in shown]
            if len(hits) > len(shown):
                out.append("  and %d more" % (len(hits) - len(shown)))
            if place == PUBLIC:
                out.append("  a public hit is a leak: amend the fact, then take the release off GitHub")
    for place, title in TITLES.items():
        gaps = [what for where, what in r.unread if where == place]
        if r.closed.get(place):
            gaps.insert(0, _closed_line(r.closed[place]))
        if gaps:
            out.append("not read, %s: %s%s" % (title, "; ".join(gaps[:FILES_SHOWN]),
                                            "; and %d more" % (len(gaps) - FILES_SHOWN) if len(gaps) > FILES_SHOWN else ""))
    if r.binary:
        out.append("not searched: %d binary files (pdf, docx, zip and the like)" % sum(r.binary.values()))
    return out


def report(entries: Iterable[register.Entry], p: config.Paths) -> None:
    """Print the look back for forms that are stored already, on standard error: standard output keeps the answer of the
    command. Never raises and never changes the exit code."""
    def say(text: str) -> None:
        print(text, file=sys.stderr, flush=True)

    say("the forms are stored; looking back for them (at most %d s, Ctrl-C stops only the search)" % TIME_LIMIT)
    try:
        say("\n".join(lines_of(scan(entries, p))))
    except KeyboardInterrupt:
        say("look back: stopped by you, nothing is known about the rest")
    except Exception as err:  # the class only: a message could hold the form
        say("look back: it failed (%s), so nothing is known; the forms are stored" % type(err).__name__)
