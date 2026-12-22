"""The pre-tool hook: a working session stays in its project, a build session in its own clone.

A part of the client hooks (awb/hooks.py, F1 step 6); the docstring there says what `pre-tool` refuses for each of
the two users. `guard` and `build_guard` read every path of a tool call (for a shell command each path after the
shell's quote removal, against the folder each cd leaves it in) and answer with the class of a refused place, never
the path. The exit codes of the hooks, `project_root` and `_sealed` live here because the guard needs them and
imports nothing of the hooks. `selftest` plants refused cases for both guards (`awb hook selftest`, `awb seal check`).
"""
from __future__ import annotations

import datetime
import errno
try:
    import fcntl
except ImportError:          # Windows laptop: not on the clean path there (B-138)
    fcntl = None
import stat
import time
from collections import deque
from contextlib import contextmanager
import os
import re
import sys
from datetime import date
from pathlib import Path

from awb import browserguard, config, safefile


# --------------------------------------------------------------------------- the exit codes, the host and the project

OK = 0
ERROR = 1
BLOCK = 2
_SCOPE_MAX_DEPTH = 40
HOST_FILE = Path(config.HOST_CONF)
"""The host file of a sealed host; its `work_user` says whose sessions the hooks check."""


_METADATA_LIMIT = 1024 * 1024 // 4
_LOG_LIMIT = 32 * 1024 * 1024
_SHELL_LIMIT = 128 * 1024
_PATH_BUDGET = 4096


def _valid_text(value: str) -> bool:
    return "\x00" not in value and not any(0xD800 <= ord(c) <= 0xDFFF for c in value)


_NAME_MAX = 255
"""The longest name of one file or folder in bytes (Linux NAME_MAX). A longer part of a path (a quoted sentence
read as a path, see _shell_checks) names nothing, and the kernel answers ENAMETOOLONG, not ENOENT."""


def _too_long(part: str) -> bool:
    try:
        return len(os.fsencode(part)) > _NAME_MAX
    except UnicodeError:
        return False


def _realpath(path: str | os.PathLike) -> Path:
    """Resolve links before .., permitting missing targets but never hiding other lookup errors."""
    raw = os.fspath(path)
    if not _valid_text(raw):
        raise ValueError("invalid path")
    pending = deque(Path(raw if os.path.isabs(raw) else os.path.join(os.getcwd(), raw)).parts[1:])
    here, links = Path("/"), 0
    while pending:
        part = pending.popleft()
        if part == "..":
            here = here.parent
            continue
        candidate = here / part
        if any(_too_long(x) for x in candidate.parts):
            here = candidate        # no file has a name that long, nor anything under it: missing, read as written
            continue
        try:
            info = os.lstat(candidate)
        except FileNotFoundError:
            here = candidate
            continue
        if stat.S_ISLNK(info.st_mode):
            links += 1
            if links > 40:
                raise OSError(errno.ELOOP, "too many links")
            target = Path(os.readlink(candidate))
            if target.is_absolute():
                here = Path("/")
                parts = target.parts[1:]
            else:
                parts = target.parts
            pending.extendleft(reversed(parts))
        else:
            here = candidate
    return here


@contextmanager
def _regular(path: Path, *, append: bool = False):
    """Pin every parent, reject links and special files, and open without FIFO waits."""
    path = Path(os.path.abspath(path))
    parent = os.open(path.anchor, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
    fd = None
    try:
        for name in path.parts[1:-1]:
            if append:
                try:
                    os.mkdir(name, 0o750, dir_fd=parent)
                except FileExistsError:
                    pass
            child = os.open(name, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW, dir_fd=parent)
            os.close(parent)
            parent = child
        flags = (os.O_WRONLY | os.O_APPEND | os.O_CREAT) if append else os.O_RDONLY
        fd = safefile.open_regular(path.name, dir_fd=parent, flags=flags, mode=0o640, single_link=True,
                                   refuse=lambda: OSError("not a private regular file"))
        yield fd
    finally:
        if fd is not None:
            os.close(fd)
        os.close(parent)


@contextmanager
def _locked(fd: int, *, shared: bool = False):
    deadline = time.monotonic() + 2
    while True:
        try:
            fcntl.flock(fd, (fcntl.LOCK_SH if shared else fcntl.LOCK_EX) | fcntl.LOCK_NB)
            break
        except BlockingIOError:
            if time.monotonic() >= deadline:
                raise OSError("audit log busy") from None
            time.sleep(0.005)
    try:
        yield
    finally:
        fcntl.flock(fd, fcntl.LOCK_UN)


def _read_regular(path: Path, limit: int = _METADATA_LIMIT, *, locked: bool = False) -> str:
    def read(fd):
        return safefile.read_fd(fd, limit, too_large="file too large").decode("utf-8")
    with _regular(path) as fd:
        if locked:
            with _locked(fd, shared=True):
                return read(fd)
        return read(fd)


def _sealed() -> bool:
    """A missing host file is unsealed; an unreadable or unsafe one must not disable the guard."""
    try:
        text = _read_regular(Path(HOST_FILE))
    except FileNotFoundError:
        return False
    except (OSError, UnicodeError, ValueError):
        return True
    return re.search(r"(?m)^[ \t]*work_user[ \t]*=[ \t]*\S+[ \t]*$", text) is not None


def project_root(start: str | os.PathLike | None) -> Path | None:
    """The nearest folder at or above `start` with a SCOPE.md. None when there is none."""
    if not start:
        return None
    here = _realpath(start)
    while any(_too_long(part) for part in here.parts):
        here = here.parent                      # a name too long is no folder, nor anything under it
    if not here.is_dir():
        here = here.parent
    root = config.scope_root(here, depth=_SCOPE_MAX_DEPTH)
    if root is not None:
        with _regular(root / "SCOPE.md"):
            return root
    return None


# --------------------------------------------------------------------------- pre-tool: a session stays in its project

GUARD_TOOLS = ("Read", "Edit", "MultiEdit", "NotebookEdit", "Write", "Glob", "Grep", "Bash", "Monitor", "Workflow")
"""The tools whose target paths the pre-tool hook guards: every file tool, every tool of the client that runs a
shell command (Bash, Monitor) and the Workflow tool (PD3)."""
CONNECTOR_MATCH = "mcp__.*"
"""Every connector tool: on a sealed host the pre-tool hook passes Claude in Chrome under its checks and refuses
every other connector (awb/browserguard.py, 2026-12-02)."""
GUARD_MATCHER = "|".join(GUARD_TOOLS + (CONNECTOR_MATCH,))
SHELL_TOOLS = ("Bash", "Monitor")
"""The guarded tools whose `command` runs in a shell."""
WORKFLOW_TOOL = "Workflow"
WORKFLOW_DIR = Path(os.path.abspath(__file__)).parent.parent / "workflows"
WORKFLOW_FILES = ("review.js", "request-check.js", "final-check.js")
"""The workflows a session on a sealed host may run (PD3): the Workbench's own saved scripts in the installed code,
by their scriptPath. Their agents run in the session's client, so their tool calls meet the same managed settings,
deny rules and hooks as the session's own. An inline script or a workflow by name is refused: its script could
start another workflow from any file (`workflow({scriptPath})` reads a file inside the client, where no hook
sees it)."""
DENIED_TOOLS = ("mcp__claude-in-chrome__javascript_tool", "mcp__claude-in-chrome__file_upload",
                "mcp__claude-in-chrome__upload_image", "PowerShell", "LSP", "NotebookRead", "Artifact", "ArtifactComments", "ArtifactData",
                "DesignSync", "SendUserFile", "EnterWorktree", "ExitWorktree", "RemoteTrigger",
                "ListMcpResourcesTool", "ReadMcpResourceTool", "ReadMcpResourceDirTool")
"""The deny rules of the work user's settings: the Chrome tools that run code on a page or move a file, and every tool of the client that reads or sends a
file, runs a command or starts work elsewhere and is not guarded. The rest of the client's tools (agents, tasks,
questions, skills, the web tools, plan mode, schedules of a prompt) reach no path; their prompts and their agents'
tool calls meet the hooks. Workflow left the list with PD3: the guard passes the Workbench's own workflows only.
`mcp__*` left it on 2026-12-02: a deny rule wins over everything, so Claude in Chrome could not pass under it; the
pre-tool hook now refuses every connector but Chrome (awb/browserguard.py) and fails closed."""
ANOTHER_PROJECT = "another project"
CLIENT_FOLDER = "the client's folder"
KEY_FOLDER = "a key folder"
SESSION_RECORDS = "the session records"
UNREADABLE = "a path the guard cannot read"
UNKNOWN_PROJECT = "an unknown project"
FOREIGN_WORKFLOW = "a workflow other than the Workbench's own"
"""The classes of a refused place; a refusal names the class, never the path."""
_PLACE_CLASSES = (ANOTHER_PROJECT, CLIENT_FOLDER, KEY_FOLDER, SESSION_RECORDS, UNREADABLE,
                  UNKNOWN_PROJECT, FOREIGN_WORKFLOW) + browserguard.CLASSES
_LOG_TOOLS = GUARD_TOOLS + ("browser", "connector", "other")
"""The tool column of guard.log: a guarded tool, a Chrome tool, another connector or other."""


def _log_tool(tool) -> str:
    if browserguard.is_browser(tool):
        return "browser"
    if browserguard.is_connector(tool):
        return "connector"
    return tool if tool in GUARD_TOOLS else "other"
KEY_FOLDERS = (".ssh", ".config")
_PROJECT_DIR_RE = re.compile(r"^(?:tcp|hcs)-")
_GLOB_CHARS = "*?["
_SPLIT_RE = re.compile(r"[\s'\"`;|&<>(),=:]+")
_SID_RE = re.compile(r"[A-Za-z0-9_-]{1,64}")
_NAME_RE = re.compile(r"[A-Za-z_][A-Za-z0-9_]*")
_VAR_RE = re.compile(r"\$[A-Za-z_{(]")
_START_VAR_RE = re.compile(r"\$(?:\{(HOME|PWD)\}|(HOME|PWD)(?![A-Za-z0-9_]))")
_DIRSTACK_RE = re.compile(r"~[+-]?\d+")
_CD_WORDS = ("cd", "pushd")
_ARITH_RE = re.compile(r"[A-Za-z0-9_ \t+\-*/%<>=!&|^~?:,.$#()]*")
"""The text of a plain arithmetic expansion: no quote, no backquote, no $( and no brace."""


class _Refused(Exception):
    """A tool call the guard refuses; the message is the class of the place."""


class _Text:
    """A place read out of text rather than out of a path argument (PD2): a token of a word with a blank in it (a
    quoted sentence, a sed or awk program, a python -c line), a token of a here-document or here-string body, a
    sed or awk expression and a bare / glued to an option (-F/, -d/). Such a place is refused only when it lies
    inside a refused place (another project, a key folder, the client's folder, the session records), never
    because it holds one: the / of `s/a/ /` or of `print(a / b)` is no search of the root. A token of text the
    guard cannot read is left out."""

    __slots__ = ("path",)

    def __init__(self, path: Path):
        self.path = path

    def __eq__(self, other) -> bool:
        return isinstance(other, _Text) and other.path == self.path

    def __hash__(self) -> int:
        return hash(("text", self.path))


_BRACE_MAX = 64
_BRACE_SEQ_RE = re.compile(r"(-?\d+)\.\.(-?\d+)(?:\.\.(-?\d+))?|([A-Za-z])\.\.([A-Za-z])(?:\.\.(-?\d+))?")


def _brace_at(text: str, start: int) -> tuple[int, int, list[str]] | None:
    """The first brace expansion of `text` at or after `start`: (index of its {, index of its }, the alternatives).
    A `{` after a `$` belongs to a variable, a pair without a comma and without a..b stays as it is."""
    i = text.find("{", start)
    while i >= 0:
        if i == 0 or text[i - 1] != "$":
            depth, parts, cut = 0, [], i + 1
            for j in range(i + 1, len(text)):
                c = text[j]
                if c == "{":
                    depth += 1
                elif c == "}" and depth:
                    depth -= 1
                elif c == "," and not depth:
                    parts.append(text[cut:j])
                    cut = j + 1
                elif c == "}":
                    parts.append(text[cut:j])
                    if len(parts) > 1:
                        return i, j, parts
                    m = _BRACE_SEQ_RE.fullmatch(parts[0])
                    if m is not None:
                        if m.group(1) is not None:
                            a, b, step = int(m.group(1)), int(m.group(2)), abs(int(m.group(3) or 1)) or 1
                            seq = [str(n) for n in (range(a, b + 1, step) if a <= b else range(a, b - 1, -step))]
                        else:
                            a, b, step = ord(m.group(4)), ord(m.group(5)), abs(int(m.group(6) or 1)) or 1
                            seq = [chr(n) for n in (range(a, b + 1, step) if a <= b else range(a, b - 1, -step))]
                        if abs(b - a) // step >= _BRACE_MAX:
                            raise _Refused(UNREADABLE)
                        return i, j, seq
                    break
        i = text.find("{", i + 1)
    return None


def _brace_words(text: str) -> list[str]:
    """The words the shell makes of one word by brace expansion (`a/{b,c}/d`, `f{1..3}`), the word itself when it
    has none. Each one is checked as a path of its own; more than _BRACE_MAX of them are refused as unreadable."""
    if "{" not in text:
        return [text]
    todo, done = [text], []
    while todo:
        word = todo.pop()
        found = _brace_at(word, 0)
        if found is None:
            done.append(word)
        else:
            i, j, parts = found
            todo += [word[:i] + part + word[j + 1:] for part in reversed(parts)]
        if len(todo) + len(done) > _BRACE_MAX:
            raise _Refused(UNREADABLE)
    return done


def _inside(path: Path, folder: Path) -> bool:
    return path == folder or folder in path.parents


def _glob_base(raw: str) -> str:
    """The part of a path before its first glob character, cut back to a whole folder: `/a/tcp-*/x` is `/a`."""
    cut = min((raw.find(c) for c in _GLOB_CHARS if c in raw), default=-1)
    if cut < 0:
        return raw
    head = raw[:cut]
    return head if head.endswith("/") else os.path.dirname(head) or "/"


def _expand(raw: str, home: Path) -> str:
    """~, ~/x, $HOME/x and ${HOME}/x as paths under `home`; ~user/x through the password database."""
    for var in ("${HOME}", "$HOME"):
        if raw == var or raw.startswith(var + "/"):
            return str(home) + raw[len(var):]
    if raw == "~" or raw.startswith("~/"):
        return str(home) + raw[1:]
    return os.path.expanduser(raw) if raw.startswith("~") else raw


def _based(text: str) -> Path:
    """The folder a path reaches before its first glob character. A `..` after a glob character climbs from a
    folder the guard cannot know, so it is refused."""
    if not _valid_text(text):
        raise _Refused(UNKNOWN_PROJECT)
    cut = min((text.find(c) for c in _GLOB_CHARS if c in text), default=-1)
    if cut >= 0 and ".." in text[cut:].split("/"):
        raise _Refused(UNREADABLE)
    return Path(_glob_base(text))


def _absolute(raw: str, cwd: Path, home: Path) -> Path:
    text = _expand(raw, home)
    return _based(text if text.startswith("/") else os.path.join(str(cwd), text))


def _one_path(raw: str, cwds: list[Path], home: Path, dirstack: bool) -> list[Path]:
    """The places one token of a command line reaches: absolute, under the home, or relative to every folder the
    command may stand in. $HOME, $PWD and ~+ are read; any other expansion inside a path is refused."""
    if _VAR_RE.search(raw):
        m = _START_VAR_RE.match(raw)
        if m is None or _VAR_RE.search(raw[m.end():]):
            if "/" in raw or ".." in raw:
                raise _Refused(UNREADABLE)
            return []
        raw = (str(home) if (m.group(1) or m.group(2)) == "HOME" else ".") + raw[m.end():]
    if raw.startswith("~"):
        head, sep, tail = raw.partition("/")
        if head == "~":
            raw = str(home) + sep + tail
        elif head == "~+":
            raw = "." + sep + tail
        elif head == "~-" or (dirstack and _DIRSTACK_RE.fullmatch(head)):
            raise _Refused(UNREADABLE)
        else:
            raw = os.path.expanduser(raw)
    if raw.startswith("/"):
        return [_based(raw)]
    return [_based(os.path.join(str(c), raw)) for c in cwds]


def _token_paths(tok: str, cwds: list[Path], home: Path, dirstack: bool, text: bool = False) -> list:
    """The places of one token. A token that starts with - or @ (an option, a curl data file) is read from every
    point where a path may begin: after the option letter, after @, at the first /, ~, $ or `..`. With `text` the
    token comes out of text (see _Text): its places are _Text and a token the guard cannot read is left out. A
    bare / glued to an option (-F/, -d/, -t/) is a separator, so it is text as well."""
    tok = tok.strip("{}[]!")
    if not tok:
        return []
    cands = [tok]
    if tok[0] in "-@":
        cands = []
        if tok[0] == "-" and tok[1:2] != "-":
            cands.append(tok[2:])
        if "@" in tok:
            cands.append(tok[tok.index("@") + 1:])
        for start in ("/", "~", "$", ".."):
            if start in tok:
                cands.append(tok[tok.index(start):])
    out: list = []
    for cand in dict.fromkeys(cands):
        if cand and cand[0] not in "-@":
            lenient = text or (cand == "/" and tok[0] == "-")
            try:
                found = _one_path(cand, cwds, home, dirstack)
            except _Refused:
                if lenient:
                    continue
                raise
            out += [_Text(f) for f in found] if lenient else found
    return out


class _Word:
    """One word of a command line after the shell's quote removal: its text, its units (a run of plain characters,
    one quoted string, one escaped character) and whether the shell computes part of it at run time."""

    def __init__(self) -> None:
        self.text: list[str] = []
        self.units: list[str] = []
        self.dynamic = False
        self.substituted = False            # R-6: a $( ) or a backquote inside the word
        self.redirected = False             # R-6: the word is the target of a redirect (> >> <)

    def add(self, s: str, unit: str) -> None:
        self.text.append(s)
        if unit != "plain" or not self.units or self.units[-1] != "plain":
            self.units.append(unit)

    @property
    def value(self) -> str:
        return "".join(self.text)

    @property
    def mixed(self) -> bool:
        """A quote or an escape inside the word, next to other text: `tc''p-x`, `tcp\\-x`, `--out="a/b"`."""
        return len(self.units) > 1 and any(u != "plain" for u in self.units)


class _ShellReader:
    """Reads a command line the way the shell splits it, far enough for the guard: words after quote removal,
    the commands inside $(...), backquotes and process substitution, here-documents as data, comments dropped.
    What it cannot read raises _Refused(UNREADABLE)."""

    EXACT = (";", "&&", "\n")
    """The separators after which the next command runs in the same shell, so a cd before them holds after them."""

    def __init__(self, s: str, home: Path):
        self.s, self.i, self.home = s, 0, home
        self.items: list = []
        self.nested: list[list] = []
        self.data: list[str] = []
        self.pending: list[tuple[str, bool]] = []
        self.redirect = False               # R-6: the next word is a redirect target

    def fail(self):
        raise _Refused(UNREADABLE)

    def read(self, stop: str | None = None) -> None:
        """Words and separators up to the end, or up to the `stop` character that closes a substitution."""
        s, cur, depth = self.s, None, 0

        def end():
            nonlocal cur
            if cur is not None:
                self.items.append(cur)
                cur = None

        while self.i < len(s):
            c = s[self.i]
            if (stop == "`" and c == "`") or (stop == ")" and c == ")" and depth == 0):
                end()
                self.i += 1
                return
            if c in " \t":
                end()
                self.i += 1
            elif c == "\n":
                end()
                self.items.append("\n")
                self.i += 1
                self.bodies()
            elif c == "#" and cur is None:
                nl = s.find("\n", self.i)
                self.i = len(s) if nl < 0 else nl
            elif s.startswith("&>", self.i):
                end()
                self.i += 1
            elif c in ";&|()":
                end()
                sep = s[self.i:self.i + 2] if s.startswith(("&&", "||"), self.i) else c
                self.items.append(sep)
                depth += 1 if c == "(" else -1 if c == ")" else 0
                self.i += len(sep)
            elif c in "<>":
                end()
                if s.startswith("<<<", self.i):
                    self.i += 3
                elif s.startswith("<<", self.i):
                    self.i += 2
                    strip = s.startswith("-", self.i)
                    self.i += 1 if strip else 0
                    while self.i < len(s) and s[self.i] in " \t":
                        self.i += 1
                    delim = self.word_at()
                    if delim is None:
                        self.fail()
                    quoted = any(u != "plain" for u in delim.units)
                    self.pending.append((delim.value, strip, quoted, self.feeds_a_shell()))
                elif s.startswith(("<(", ">("), self.i):
                    self.i += 2
                    self.sub(")")
                else:
                    self.i += 2 if s[self.i + 1:self.i + 2] in ("&", "|", ">") else 1
                    self.redirect = True
            else:
                if cur is None:
                    cur = _Word()
                    cur.redirected, self.redirect = self.redirect, False
                self.unit(cur)
        if stop is not None:
            self.fail()
        end()

    def sub(self, stop: str) -> None:
        """The command inside a substitution, read into a list of its own: it runs in a subshell."""
        saved, self.items = self.items, []
        self.read(stop)
        self.nested.append(self.items)
        self.items = saved

    def word_at(self) -> _Word | None:
        """One word from the current position (a here-document delimiter)."""
        w = None
        while self.i < len(self.s) and self.s[self.i] not in " \t\n;&|()<>":
            w = w or _Word()
            self.unit(w)
        return w

    def feeds_a_shell(self) -> bool:
        """True when the command a here-document is opened on runs a shell (bash, sh, source, .): its body is a
        command line then, not data."""
        words = []
        for item in reversed(self.items):
            if not isinstance(item, _Word):
                break
            words.append(item)
        words.reverse()
        if words and not words[0].dynamic and words[0].value in ("source", "."):
            return True
        return any(not w.dynamic and os.path.basename(w.value) in _SHELLS for w in words)

    def bodies(self) -> None:
        """The here-documents opened on the line that just ended, their lines up to the delimiter. The body of a
        shell (`bash <<EOF`) is read as a command line. Any other body is data (text, see _Text); when its
        delimiter is unquoted the shell runs its $(...) and backquotes, which are read as commands."""
        for delim, strip, quoted, shell in self.pending:
            lines = []
            while self.i < len(self.s):
                nl = self.s.find("\n", self.i)
                line = self.s[self.i:] if nl < 0 else self.s[self.i:nl]
                self.i = len(self.s) if nl < 0 else nl + 1
                if (line.lstrip("\t") if strip else line) == delim:
                    break
                lines.append(line)
            body = "\n".join(lines)
            if shell:
                sub = _ShellReader(body, self.home)
                sub.read()
                self.nested += [sub.items] + sub.nested
                self.data += sub.data
                continue
            self.data.append(body)
            if not quoted:
                self.substitutions(body)
        self.pending = []

    def substitutions(self, body: str) -> None:
        """The $(...) and backquotes of an unquoted here-document body, read as commands."""
        sub = _ShellReader(body, self.home)
        while sub.i < len(body):
            c = body[sub.i]
            if c == "\\":
                sub.i += 2
            elif c == "`" or body.startswith("$(", sub.i):
                sub.expansion(_Word())
            else:
                sub.i += 1
        self.nested += sub.nested
        self.data += sub.data

    def unit(self, w: _Word) -> None:
        """One unit of a word at the current position."""
        s, c = self.s, self.s[self.i]
        if c == "\\":
            if s.startswith("\\\n", self.i):
                self.i += 2
                return
            if self.i + 1 < len(s):
                w.add(s[self.i + 1], "escaped")
            self.i += 2
        elif c == "'":
            close = s.find("'", self.i + 1)
            if close < 0:
                self.fail()
            w.add(s[self.i + 1:close], "quoted")
            self.i = close + 1
        elif c == '"' or s.startswith('$"', self.i):
            self.i += 1 if c == '"' else 2
            w.add(self.double(w), "quoted")
        elif s.startswith("$'", self.i):
            close, j = None, self.i + 2
            while j < len(s):
                if s[j] == "\\":
                    w.dynamic = True                   # $'\x2f' builds any character at run time
                    j += 2
                    continue
                if s[j] == "'":
                    close = j
                    break
                j += 1
            if close is None:
                self.fail()
            w.add(s[self.i + 2:close], "quoted")
            self.i = close + 1
        elif c == "$" or c == "`":
            w.add(self.expansion(w), "plain")
        else:
            w.add(c, "plain")
            self.i += 1

    def double(self, w: _Word) -> str:
        """The text of a double-quoted string, the opening quote read; expansions as in expansion()."""
        s, out = self.s, []
        while self.i < len(s):
            c = s[self.i]
            if c == '"':
                self.i += 1
                return "".join(out)
            if c == "\\" and self.i + 1 < len(s) and s[self.i + 1] in '$`"\\\n':
                out.append(s[self.i + 1] if s[self.i + 1] != "\n" else "")
                self.i += 2
            elif c in "$`":
                start = not w.text and not out
                out.append(self.expansion(w, start))
            else:
                out.append(c)
                self.i += 1
        self.fail()

    def arithmetic_end(self, j: int) -> int | None:
        """The index of the `))` that closes the arithmetic $(( opened before `j`, when what lies between is plain
        arithmetic (numbers, names, operators, $NAME): its / divides and names no path (PD2). None for anything
        else, which is then read as a command substitution."""
        s, depth = self.s, 0
        while j < len(s):
            c = s[j]
            if c == "(":
                depth += 1
            elif c == ")":
                if depth == 0:
                    inner = s[self.i + 3:j]
                    if s.startswith("))", j) and _ARITH_RE.fullmatch(inner) and "$(" not in inner:
                        return j
                    return None
                depth -= 1
            j += 1
        return None

    def expansion(self, w: _Word, start: bool | None = None) -> str:
        """A $ or a backquote at the current position. $HOME and $PWD at the start of a word are read (the home,
        the folder the command stands in); every other variable and every substitution makes the word one the
        shell computes; the commands inside a substitution are read as commands."""
        s = self.s
        start = not w.text if start is None else start
        if s[self.i] == "`":
            self.i += 1
            w.dynamic = w.substituted = True
            self.sub("`")
            return ""
        nxt = s[self.i + 1:self.i + 2]
        if s.startswith("$((", self.i):
            close = self.arithmetic_end(self.i + 3)
            if close is not None:
                self.i = close + 2
                w.dynamic = True
                return ""
        if nxt == "(":
            self.i += 2
            w.dynamic = w.substituted = True
            self.sub(")")
            return ""
        if nxt == "{":
            close = s.find("}", self.i + 2)
            if close < 0:
                self.fail()
            name = s[self.i + 2:close]
            # Complex parameter operators may execute hidden substitutions or construct paths.
            if not _NAME_RE.fullmatch(name):
                self.fail()
            self.i = close + 1
        else:
            m = _NAME_RE.match(s, self.i + 1)
            if m is None:
                if nxt and nxt in "0123456789@*#?$!-":
                    self.i += 2
                    w.dynamic = True
                    return ""
                self.i += 1
                return "$"
            name = m.group(0)
            self.i = m.end()
        if start and name in ("HOME", "PWD"):
            return str(self.home) if name == "HOME" else "."
        w.dynamic = True
        return ""


_CMD_PREFIXES = ("builtin", "command", "then", "do", "else", "elif", "if", "while", "until", "{", "!", "time")
_ASSIGN_RE = re.compile(r"[A-Za-z_][A-Za-z0-9_]*\+?=")


def _commands(items: list) -> list:
    """The words of a list of items with their place: (word, the separator before its command, is it the command
    word)."""
    out, sep, at_cmd = [], "\n", True
    for item in items:
        if not isinstance(item, _Word):
            sep, at_cmd = item, True
            continue
        if at_cmd and not item.dynamic and (item.value in _CMD_PREFIXES or _ASSIGN_RE.match(item.value)):
            out.append((item, sep, False))
            continue
        out.append((item, sep, at_cmd))
        at_cmd = False
    return out


_SHELLS = ("sh", "bash", "dash", "zsh", "ksh")
_INNER_MAX = 20


def _inner_commands(words: list) -> list[str]:
    """The command strings a command line hands to another shell: `bash -c STRING` (also -lc, -ec) and `eval`."""
    out = []
    for n, (w, _, cmd) in enumerate(words):
        if not cmd or w.dynamic:
            continue
        args = []
        for t, _, c in words[n + 1:]:
            if c:
                break
            args.append(t)
        if w.value == "eval":
            out.append(" ".join(a.value for a in args))
        elif os.path.basename(w.value) in _SHELLS:
            for i, a in enumerate(args[:-1]):
                if a.value.startswith("-") and not a.value.startswith("--") and "c" in a.value:
                    out.append(args[i + 1].value)
                    break
    return out


def _cd_target(words: list, n: int) -> int | None:
    """The index of the target word of the cd or pushd at index n of `words`, None for a bare one."""
    for m in range(n + 1, len(words)):
        t, _, cmd = words[m]
        if cmd:
            break
        if t.value in ("-L", "-P", "-e", "-@") and not t.dynamic:
            continue
        return m
    return None


_SED = ("sed", "gsed")
_AWK = ("awk", "gawk", "mawk", "nawk")


def _programs(words: list) -> set[int]:
    """The indexes of the words that are a sed or awk program, not a path (PD2): the value of sed -e and
    --expression, of awk -F and -v, and the first operand when no -e, -f or --file names the program. A program
    file (-f FILE) and every input file stay paths."""
    out: set[int] = set()
    for n, (w, _, cmd) in enumerate(words):
        if not cmd or w.dynamic:
            continue
        name = os.path.basename(w.value)
        if name not in _SED + _AWK:
            continue
        sed, given, expect, m = name in _SED, False, None, n + 1
        while m < len(words) and not words[m][2]:
            t = words[m][0]
            v = "" if t.dynamic else t.value
            if expect is not None:
                if expect == "text":
                    out.add(m)
                expect = None
            elif v == "--":
                if not given and m + 1 < len(words) and not words[m + 1][2]:
                    out.add(m + 1)
                break
            elif v.startswith("--"):
                key = v[2:].split("=", 1)[0]
                if key in ("expression", "source", "field-separator", "assign"):
                    given = given or key in ("expression", "source")
                    if "=" in v:
                        out.add(m)
                    else:
                        expect = "text"
                elif key == "file":
                    given = True
                    expect = None if "=" in v else "file"
            elif v.startswith("-") and len(v) > 1:
                letters = v[1:]
                if sed and not letters.startswith("i"):
                    for k, ch in enumerate(letters):
                        if ch in "ef":
                            given = True
                            if k + 1 < len(letters):
                                if ch == "e":
                                    out.add(m)
                            else:
                                expect = "text" if ch == "e" else "file"
                            break
                elif not sed and letters[0] in "Fvf":
                    given = given or letters[0] == "f"
                    if len(letters) > 1:
                        if letters[0] != "f":
                            out.add(m)
                    else:
                        expect = "file" if letters[0] == "f" else "text"
            elif not given:
                out.add(m)
                given = True
            m += 1
    return out


_GREP = ("grep", "egrep", "fgrep", "rg")
_SEARCH_SHORT_TEXT = {"rg": "gtTjMEmABCrd"}
_SEARCH_SHORT_TEXT_GREP = "mABCdD"
"""The short options of grep and rg whose value is no path: a count, a context, a glob, a type, a replacement."""
_SEARCH_LONG_TEXT = frozenset((
    "regexp", "max-count", "after-context", "before-context", "context", "include", "exclude", "exclude-dir",
    "directories", "devices", "label", "binary-files", "glob", "iglob", "type", "type-not", "type-add", "replace",
    "threads", "max-columns", "max-depth", "maxdepth", "engine", "sort", "sortr", "colors", "encoding"))
_SEARCH_LONG_FILE = frozenset(("file", "exclude-from", "ignore-file", "pre"))
"""The long options of grep and rg that take a value: a text, or a file that stays a path."""


def _search_patterns(words: list) -> set[int]:
    """The indexes of the words that are a search pattern or a glob of grep, egrep, fgrep and rg, not a path (DMZ 1,
    ask 2026-11-25-tcp-x7k2-1): the value of -e and --regexp, the first operand when no -e, -f or --file gives the
    patterns, and the value of the options that take a count, a glob or a type. A URL or a regular expression with
    slashes there is no search of the root. The files of the search (and -f FILE) stay paths, so a real path outside
    the project is refused as before."""
    out: set[int] = set()
    for n, (w, _, cmd) in enumerate(words):
        if not cmd or w.dynamic or os.path.basename(w.value) not in _GREP:
            continue
        name = os.path.basename(w.value)
        text_short = _SEARCH_SHORT_TEXT.get(name, _SEARCH_SHORT_TEXT_GREP)
        given, expect, m = False, None, n + 1
        while m < len(words) and not words[m][2]:
            t = words[m][0]
            v = "" if t.dynamic else t.value
            if expect is not None:
                if expect == "text":
                    out.add(m)
                expect = None
            elif v == "--":
                if not given and m + 1 < len(words) and not words[m + 1][2]:
                    out.add(m + 1)
                break
            elif v.startswith("--"):
                key = v[2:].split("=", 1)[0]
                if key in _SEARCH_LONG_TEXT or key in _SEARCH_LONG_FILE:
                    given = given or key == "regexp" or key == "file"
                    if "=" in v:
                        if key in _SEARCH_LONG_TEXT:
                            out.add(m)
                    else:
                        expect = "text" if key in _SEARCH_LONG_TEXT else "file"
            elif v.startswith("-") and len(v) > 1:
                for k, ch in enumerate(v[1:]):
                    rest = v[k + 2:]
                    if ch in "ef" or ch in text_short:
                        given = given or ch in "ef"
                        if rest:
                            if ch in "eg":
                                out.add(m)
                        else:
                            expect = "file" if ch == "f" else "text"
                        break
            elif not given:
                out.add(m)
                given = True
            m += 1
    return out


_CLOUD_CALL_VALUED = frozenset(("--tenant", "--role", "--region", "--query", "--body", "--project", "--scope", "--header"))
"""The options of `awb cloud call` that take a value (COMMANDS.md)."""


def _api_paths(words: list) -> set[int]:
    """The indexes of the words that are an API path, not a file (task T7): the PATH of `awb cloud call METHOD
    SERVICE PATH` (`/` is the list of OBS buckets, `/v3/projects` a path of IAM) and the value of a `--param K=V`
    of `awb lab run` and `awb lab dry-run`. The file of --body stays a path."""
    out: set[int] = set()
    for n, (w, _, cmd) in enumerate(words):
        if not cmd or w.dynamic or os.path.basename(w.value) != "awb":
            continue
        rest = []
        for m in range(n + 1, len(words)):
            if words[m][2]:
                break
            rest.append(m)
        vals = [words[m][0].value if not words[m][0].dynamic else None for m in rest]
        if vals[:2] == ["cloud", "call"]:
            operands, skip = [], False
            for m, v in zip(rest[2:], vals[2:]):
                if skip:
                    skip = False
                    continue
                if v is None:
                    break
                if v.startswith("--"):
                    skip = v in _CLOUD_CALL_VALUED
                    continue
                operands.append(m)
            if len(operands) >= 3:
                out.add(operands[2])
        elif vals[:1] == ["lab"] and len(vals) > 1 and vals[1] in ("run", "dry-run"):
            for i, (m, v) in enumerate(zip(rest, vals)):
                if v == "--param" and i + 1 < len(rest) and vals[i + 1] is not None and "=" in vals[i + 1]:
                    out.add(rest[i + 1])
                elif v is not None and v.startswith("--param="):
                    out.add(m)
    return out


_NO_PATH_PROGRAMS = frozenset(("echo", "printf", "sleep", "seq", "expr", "test", "[", "true", "false", ":", "let"))
"""C-25: programs whose operands are no paths: a computed loop item handed to them reads no file."""


_LOOP_TMP = ("/tmp/", "/var/tmp/")
"""C-25: the absolute places a loop list may name; every other absolute item, a home path and a `..` stay refused
(the path checks of a single command let more pass, the loop rule of tcp-bytg-17 is stricter on purpose)."""


def _loop_body(words: list, start: int) -> list:
    """The words of the body of the loop whose `do` is at `start`, up to its own `done` (nested loops counted)."""
    depth, out = 0, []
    for w, sep, cmd in words[start + 1:]:
        if not w.dynamic and w.value == "do":
            depth += 1
        elif cmd and not w.dynamic and w.value == "done":
            if depth == 0:
                break
            depth -= 1
        out.append((w, sep, cmd))
    return out


def _uses_computed_path(body: list) -> bool:
    """C-25: True when a computed word of the body stands where a path may stand: as the program, or as an operand
    of a program that is not in _NO_PATH_PROGRAMS. R-6: also a computed word with a substitution in it, a computed
    redirect target and any pipe in the body (what follows a pipe may read the item). The guard cannot tell which variable a computed word reads, so
    any computed operand counts as the loop variable."""
    program = None
    for w, sep, cmd in body:
        if sep == "|" or (w.dynamic and (w.substituted or w.redirected)):
            return True                     # R-6: a pipe, a substitution or a redirect may read the item as a path
        if cmd:
            if w.dynamic:
                return True
            program = os.path.basename(w.value)
            continue
        if w.dynamic and program not in _NO_PATH_PROGRAMS:
            return True
    return False


def _loop_lists(words: list) -> list:
    """The checks of the lists of `for VAR in ITEM...; do ...; done` loops (ask 2026-11-21-tcp-bytg-17). An item the
    shell computes (a variable, a substitution) is refused as unreadable when the body hands a computed word to a
    program that may read it as a path (C-25: `for i in $(seq 1 3); do sleep 1; done` and `for id in $IDS; do echo
    $id; done` pass). A literal item is checked as one path by the path checks; an absolute item passes only under
    /tmp or /var/tmp (`for f in /tmp/a.log; do wc -l "$f"; done`), a home path and a `..` are refused. A glob is left to the path checks (the tests of the honest session loop over
    deliverables/*.md)."""
    out: list = []
    for n, (w, _, cmd) in enumerate(words):
        if not cmd or w.dynamic or w.value != "for" or n + 2 >= len(words) or words[n + 2][0].value != "in":
            continue
        computed, do_at = False, None
        for k, (item, _, at_cmd) in enumerate(words[n + 3:], start=n + 3):
            if not item.dynamic and item.value == "do":
                do_at = k
                break
            if at_cmd:
                break
            if item.dynamic or item.mixed:
                computed = True
                continue
            parts = item.value.split("/")
            if ".." in parts or item.value.startswith("~") or (
                    item.value.startswith("/") and not item.value.startswith(_LOOP_TMP)):
                out.append(UNREADABLE)
        if computed and (do_at is None or _uses_computed_path(_loop_body(words, do_at))):
            out.append(UNREADABLE)
    return out


_REPEATS = ("for", "while", "until", "select")
_HOME_STARTS = ("/", "~", "$HOME", "${HOME}")


def _repeated_cd(items: list) -> bool:
    """True when one list of a command line holds a cd or pushd to a relative folder that may run more than once:
    in the head or the body of a loop, or anywhere in a list that defines a function. Each run moves on from the
    folder of the run before, so the folders it reaches cannot be listed. A cd inside ( ) is left alone: the
    subshell ends with its folder. An absolute target is the same folder at every run. An eval or a source in such
    a place is taken like a relative cd when the list names cd or pushd at all."""
    words = _commands(items)
    function = any(a == "(" and b == ")" for a, b in zip(items, items[1:])) or any(
        cmd and not w.dynamic and w.value == "function" for w, _, cmd in words)
    names_cd = any(not w.dynamic and any(c in w.value for c in _CD_WORDS) for w, _, _ in words)
    depth, stack, n = 0, [], -1
    for item in items:
        if not isinstance(item, _Word):
            if item == "(":
                stack.append(depth)
                depth = 0
            elif item == ")":
                depth = stack.pop() if stack else 0
            continue
        n += 1
        w, _, cmd = words[n]
        if w.dynamic:
            continue
        if w.value in _REPEATS and (cmd or n == 0 or words[n - 1][1] != words[n][1] or words[n - 1][0].value in
                                    _CMD_PREFIXES):
            depth += 1
        elif cmd and w.value == "done":
            depth = max(0, depth - 1)
        again = depth or (function and not stack)
        if not again or not (cmd or (function and w.value in _CD_WORDS)):
            continue                        # in a list with a function the body may follow its { as an operand
        if w.value in ("eval", "source", ".") and names_cd:
            return True
        if w.value in _CD_WORDS:
            at = _cd_target(words, n)
            if at is not None and not words[at][0].dynamic and not words[at][0].value.startswith(_HOME_STARTS):
                return True
    return False


def _shell_checks(command: str, cwd: Path, home: Path) -> list:
    """The checks of a shell command in their order: a Path to classify, or a class to refuse at once. A relative
    path is taken against the folder the command stands in at that point: the folder of the call, changed by each
    cd or pushd. When a folder change may not hold for what follows (a subshell, a pipe, a background job, ||, a
    substitution), every relative path is taken against every folder the command may stand in. Every one of those
    folders is checked last. The string of `bash -c` and of `eval` is read as a command line as well. Refused as
    unreadable: a quote or an escape inside a word that carries a path, a variable or a substitution inside a path
    other than $HOME and $PWD at its start, ~- and the directory stack, a cd or pushd the guard cannot follow,
    CDPATH, a quote that never closes."""
    if len(command) > _SHELL_LIMIT or not _valid_text(command):
        raise _Refused(UNREADABLE)
    if _SETS_HOME.search(command):
        # $HOME and $PWD are read as the session's home and folder: a command that sets them itself is not
        # (UX review 2026-12-18)
        raise _Refused(UNREADABLE)
    reader = _ShellReader(command, home)
    reader.read()
    lists, data = [reader.items] + reader.nested, list(reader.data)
    inner, n = 0, 0
    while n < len(lists):
        for text in _inner_commands(_commands(lists[n])):
            inner += 1
            if inner > _INNER_MAX:
                raise _Refused(UNREADABLE)
            sub = _ShellReader(text, home)
            sub.read()
            lists += [sub.items] + sub.nested
            data += sub.data
        n += 1
    words = [w for items in lists for w in _commands(items)]
    if any("CDPATH" in w.value for w, _, _ in words):
        raise _Refused(UNREADABLE)
    if any(_repeated_cd(items) for items in lists):
        raise _Refused(UNREADABLE)
    dirstack = any(w.value == "pushd" for w, _, _ in words)
    cds = [n for n, (w, _, cmd) in enumerate(words) if cmd and not w.dynamic and w.value in _CD_WORDS]
    exact = len(lists) == 1 and all(i in _ShellReader.EXACT for i in reader.items if isinstance(i, str))
    targets = {n: _cd_target(words, n) for n in cds}
    programs = _programs(words) | _api_paths(words) | _search_patterns(words)
    visited, here = [cwd], [cwd]
    work = 0
    # the separator after the command of each word, for the one list of an exact command line: a cd holds for the
    # commands joined to it by &&; after a `;` or a new line the shell may stand in the old folder as well (the cd
    # failed), so both are taken from there on
    starts: set[int] = set()                # the index of the first word of each command
    if exact:
        count, fresh = 0, True
        for item in reader.items:
            if isinstance(item, _Word):
                if fresh:
                    starts.add(count)
                count, fresh = count + 1, False
            else:
                fresh = True
    before_cd: list[Path] | None = None     # the folders before the first cd of the and-list that is read now

    def move(n: int, base: list[Path]) -> list[Path]:
        nonlocal work
        work += len(base)
        if work > _PATH_BUDGET:
            raise _Refused(UNREADABLE)
        target = None if targets[n] is None else words[targets[n]][0]
        if target is None:
            if words[n][0].value == "pushd":
                raise _Refused(UNREADABLE)
            return [home]
        if target.dynamic or target.mixed or target.value in ("", "-") or target.value.startswith("-") or \
                _brace_at(target.value, 0) is not None:
            raise _Refused(UNREADABLE)
        found = _one_path(target.value, base, home, dirstack)
        if not found:
            raise _Refused(UNREADABLE)
        return found

    if not exact:
        for n in cds:
            visited += [p for p in move(n, visited) if p not in visited]
        here = visited
    checks: list = _loop_lists(words)
    for n, (w, _, _) in enumerate(words):
        if before_cd is not None and n in starts and words[n][1] != "&&":
            here = before_cd + [p for p in here if p not in before_cd]      # the and-list of the cd ended
            before_cd = None
        if exact and n in cds:
            if before_cd is None:
                before_cd = list(here)
            here = move(n, here)
            visited += [p for p in here if p not in visited]
        if n in targets.values():
            continue                            # a folder the command moves to is checked with the others, last
        if w.dynamic:
            if "/" in w.value or ".." in w.value:
                checks.append(UNREADABLE)
            continue
        work += len(here)
        if work > _PATH_BUDGET:
            raise _Refused(UNREADABLE)
        text = n in programs or any(c in w.value for c in " \t\n")
        if text and n not in programs and ("/" in w.value or " " in w.value or w.value.startswith("~")):
            try:                                # a path with a blank in it is still a path, as a whole
                checks += _one_path(w.value, here, home, dirstack)
            except _Refused:
                pass
        for value in _brace_words(w.value):
            for tok in _SPLIT_RE.split(value):
                checks += _token_paths(tok, here, home, dirstack, text)
        if w.mixed and "/" in w.value:
            checks.append(UNREADABLE)
    for body in data:
        for tok in _SPLIT_RE.split(body):
            checks += _token_paths(tok, visited, home, dirstack, text=True)
    return checks + visited


_CONNECTOR_FILES = re.compile(r"\.mcp\.json|\.claude\.json|\bclaude\b[^;&|\n]*\bmcp\b", re.I)
"""Where the client reads its connectors from: a project's .mcp.json, the user's ~/.claude.json and the `claude mcp`
command that writes them. A connector the session added there could take the name of Claude in Chrome
(`mcp__claude-in-chrome__...`) and pass the browser guard, and its command would run outside every hook (attacker
review of the Chrome guard, 2026-12-02)."""


def _connector_config(tool: str, tool_input: dict) -> bool:
    """True for a call that writes the connector settings of the client or runs `claude mcp`. Reading them stays
    free; a shell command is read as text, so a mention is enough."""
    if tool in SHELL_TOOLS:
        command = tool_input.get("command")
        return isinstance(command, str) and bool(_CONNECTOR_FILES.search(command))
    if tool in ("Write", "Edit", "MultiEdit", "NotebookEdit"):
        raw = tool_input.get("file_path") or tool_input.get("notebook_path")
        return isinstance(raw, str) and os.path.basename(raw.rstrip("/")).lower() in (".mcp.json", ".claude.json")
    return False


_ASSIGN_RE = re.compile(r"(?:(?<=^)|(?<=[;\n])|(?<=&&))[ \t]*([A-Za-z_][A-Za-z0-9_]{0,31})=([A-Za-z0-9_./~+@%:,-]{1,400})"
                        r"[ \t]*(?=;|&&|\n)")
_BEFORE_UNSAFE = re.compile(r"\|\||[|(){}`<>]|\$\(|&(?!&)|\b(?:if|then|else|elif|fi|while|until|do|done|case|esac|for|"
                            r"function|select|coproc|read|eval|source|exec|trap|declare|typeset|local|export|unset|"
                            r"readonly|let|mapfile|readarray|getopts|printf)\b|(?<![A-Za-z0-9_])\.(?=[ \t])")
_SETS_VARS = re.compile(r"(?<![A-Za-z0-9_-])(?:source|eval|read|mapfile|readarray|declare|typeset|local|export|"
                        r"readonly|let|getopts|printf|unset|set|shopt|alias|enable|builtin|command|exec|trap)"
                        r"(?![A-Za-z0-9_-])|(?:^|[;&|(\s])\.[ \t]")
"""A builtin that may set or read a variable in the shell itself, anywhere in the command: no substitution then."""
_SETS_HOME = re.compile(r"(?<![A-Za-z0-9_$])(?:HOME|PWD)\+?=")
_SHELL_SPECIAL = frozenset({"HOME", "PWD", "OLDPWD", "PATH", "CDPATH", "IFS", "BASH_ENV", "ENV", "SHELLOPTS",
                            "BASHOPTS", "PS4", "GLOBIGNORE", "HISTFILE", "PROMPT_COMMAND", "LD_PRELOAD",
                            "LD_LIBRARY_PATH", "PYTHONPATH", "TMPDIR", "SHELL", "OPTIND", "REPLY", "RANDOM"})


def _literal_vars(command: str) -> str:
    """A command whose variables are set once to a literal path at its top level, with the uses after the
    assignment written out, so the guard reads the paths they reach (UX review 2026-12-18, finding 2: 120 of 138
    refusals outside one project held such a variable). Taken only when it is sure: the assignment stands alone at
    the top level (at the start or after ; && or a new line, followed by ; && or a new line), nothing before it
    can skip it or run it elsewhere (no ||, pipe, subshell, group, substitution, background job, redirection,
    compound word or builtin that sets a variable), the name is not special, it is written nowhere else and every
    other mention is $NAME or ${NAME} after the assignment. Anything else leaves the command as it is, and the
    guard refuses it as before."""
    out = command
    if _SETS_VARS.search(command):
        return command
    for m in reversed(list(_ASSIGN_RE.finditer(command))):
        name, value = m.group(1), m.group(2)
        if name in _SHELL_SPECIAL or name.startswith("BASH") or "$" in value or "`" in value:
            continue
        if _BEFORE_UNSAFE.search(command[:m.start()]):
            continue
        mentions = [x for x in re.finditer(r"(?<![A-Za-z0-9_])%s(?![A-Za-z0-9_])" % re.escape(name), command)]
        ok = True
        for x in mentions:
            if x.start() == m.start(1):
                continue
            pre = command[max(0, x.start() - 2):x.start()]
            braced = pre.endswith("${") and command[x.end():x.end() + 1] == "}"
            plain = pre.endswith("$") and not pre.endswith("${")
            if not (braced or plain) or x.start() < m.end():
                ok = False
                break
        if not ok:
            continue
        head, tail = out[:m.end()], out[m.end():]
        tail = re.sub(r"\$\{%s\}|\$%s(?![A-Za-z0-9_])" % (re.escape(name), re.escape(name)),
                      lambda _m: value, tail)
        out = head + tail
    return out


def _tool_paths(tool: str, tool_input: dict, cwd: Path, home: Path) -> list:
    """The checks of one tool call (see _shell_checks); a Glob or Grep without a path searches the session folder,
    and its pattern is taken under that path."""
    if tool in SHELL_TOOLS:
        command = tool_input.get("command")
        if not isinstance(command, str):
            raise _Refused(UNKNOWN_PROJECT)
        return _shell_checks(_literal_vars(command), cwd, home)
    names = {"Glob": ("path", "pattern"), "Grep": ("path", "glob")}.get(tool, ("file_path", "notebook_path", "path"))
    out = []
    base = cwd
    for key in names:
        raw = tool_input.get(key)
        if raw is None or raw == "":
            continue
        if not isinstance(raw, str):
            raise _Refused(UNKNOWN_PROJECT)
        if key in ("pattern", "glob"):
            out.append(_absolute(raw, base, home))
            continue
        out.append(_absolute(raw, cwd, home))
        if key == "path":
            base = cwd / _expand(raw, home)
    if tool in ("Glob", "Grep") and not tool_input.get("path"):
        out.append(cwd)
    if not out and tool not in ("Glob", "Grep"):
        raise _Refused(UNKNOWN_PROJECT)
    return out


def place_class(path: Path, own: Path, p: config.Paths, home: Path, text: bool = False) -> str | None:
    """The class of a refused place for `path`, or None when a session may reach it. The path is taken as written
    and through its links, each link resolved before a `..` after it climbs, as the kernel does; both must pass.
    The session records (<shared>/sessions: the receipt marks and guard.log) are refused to every call. The own
    project, the rest of the shared folder (outbox, datasets) and the knowledge base pass; another project, the
    client's folder and the key folders of `home` do not, and neither does a folder that holds one of them (a
    search from it would reach them). With `text` (a place read out of text, see _Text) only a place inside a
    refused one is refused, not a folder that holds one."""
    literal = Path(os.path.normpath(str(path)))
    try:
        real = _realpath(path)
    except (OSError, ValueError):
        if not text:
            return UNKNOWN_PROJECT
        real = literal
    own_real = _realpath(own)
    records = _realpath(p.shared / "sessions")
    allowed = [own_real, _realpath(p.shared), _realpath(p.kb)]
    roots = {_realpath(p.projects_root), _realpath(home)}
    client = _realpath(home / ".claude")
    keys = [_realpath(home / k) for k in KEY_FOLDERS]
    for t in dict.fromkeys((literal, real)):
        if _inside(t, records) or (not text and _inside(records, t) and not _inside(own_real, t)):
            return SESSION_RECORDS
        if any(_inside(t, a) for a in allowed):
            continue
        if any(_inside(t, k) for k in keys):
            return KEY_FOLDER
        if _inside(t, client):
            return CLIENT_FOLDER
        for r in roots:
            if t != r and _inside(t, r):
                first = t.relative_to(r).parts[0]
                if _PROJECT_DIR_RE.match(first):
                    return ANOTHER_PROJECT
        try:
            found = project_root(t)
        except (OSError, ValueError):
            if not text:
                return UNKNOWN_PROJECT
            found = None
        if found is not None and _realpath(found) != own_real:
            return ANOTHER_PROJECT
        if text:
            continue
        if any(_inside(r, t) for r in roots) or _inside(own_real, t):
            return ANOTHER_PROJECT
        if any(_inside(k, t) for k in keys):
            return KEY_FOLDER
        if _inside(client, t):
            return CLIENT_FOLDER
    return None


_ENCODE_RE = re.compile(r"[^A-Za-z0-9]")
"""The client names the transcript folder of a session after its first folder, every other character a -."""


def _first_folder(data: dict, p: config.Paths | None) -> Path | None:
    """The project the session started in, read from the name of its transcript folder
    (<home>/.claude/projects/<first folder with - for / and .>/...): the one project folder under the projects root
    whose name it is, or whose name it starts with (a start in a subfolder). None when none or more than one fit."""
    raw = data.get("transcript_path")
    if not isinstance(raw, str) or not raw or p is None:
        return None
    parts = Path(raw).parts
    names = [parts[i + 1] for i in range(1, len(parts) - 1) if parts[i] == "projects" and parts[i - 1] == ".claude"]
    if not names:
        return None
    name = names[0]
    try:
        cands = [d for d in Path(p.projects_root).iterdir() if _PROJECT_DIR_RE.match(d.name)]
    except OSError:
        return None
    fits = []
    for d in cands:
        enc = _ENCODE_RE.sub("-", str(d))
        if name == enc or name.startswith(enc + "-"):
            try:
                if not d.is_symlink() and project_root(d) == d:
                    fits.append(d)
            except OSError:
                continue
    return fits[0] if len(fits) == 1 else None


def _own_project(data: dict, p: config.Paths | None = None) -> Path | None:
    """The project of the session: the folder the client started in (CLAUDE_PROJECT_DIR), else the first folder
    of the session from its transcript, else the session folder of the call. The first two hold when a cd moved
    the session folder out of the project (PD2)."""
    started = os.environ.get("CLAUDE_PROJECT_DIR")
    root = project_root(started) if started else None
    if root is None:
        root = _first_folder(data, p)
    return root if root is not None else project_root(data.get("cwd") if isinstance(data.get("cwd"), str) else None)


def guard_log(p: config.Paths) -> Path:
    return p.shared / "sessions" / "guard.log"


def _log_refusal(p: config.Paths, data: dict, tool: str, cls: str, own: Path | None) -> None:
    """One line in <shared>/sessions/guard.log: time, session id, tool, class, project code. Never a path."""
    try:
        sid = data.get("session_id") if isinstance(data, dict) else None
        if not isinstance(sid, str) or not _SID_RE.fullmatch(sid):
            sid = "unknown"
        elif not re.fullmatch(r"(?:s-[0-9]{1,12}|[0-9a-fA-F]{8}-(?:[0-9a-fA-F]{4}-){3}[0-9a-fA-F]{12})", sid):
            sid = "unknown"
        tool = _log_tool(tool)
        cls = cls if cls in _PLACE_CLASSES else UNKNOWN_PROJECT
        from awb import questions
        code = questions.project_of(own)
        when = datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
        row = ("%s\t%s\t%s\t%s\t%s\n" % (when, sid, tool, cls, code)).encode("utf-8")
        with _regular(guard_log(p), append=True) as fd, _locked(fd):
            start = os.fstat(fd).st_size
            try:
                pending = memoryview(row)
                while pending:
                    written = os.write(fd, pending)
                    if written <= 0:
                        raise OSError("incomplete append")
                    pending = pending[written:]
            except OSError:
                os.ftruncate(fd, start)
                raise
    except (OSError, UnicodeError, ValueError, TypeError):
        pass


def _workflow_class(tool_input: dict, home: Path, folder: Path | None = None) -> str | None:
    """None when a Workflow call runs one of WORKFLOW_FILES of `folder` (WORKFLOW_DIR) by its scriptPath, also to
    resume a run of it; FOREIGN_WORKFLOW for an inline script, a workflow by name or any other file."""
    folder = WORKFLOW_DIR if folder is None else folder
    if tool_input.get("script") or tool_input.get("name"):
        return FOREIGN_WORKFLOW
    raw = tool_input.get("scriptPath")
    if not isinstance(raw, str) or not raw or "\x00" in raw:
        return FOREIGN_WORKFLOW
    try:
        candidate = Path(_expand(raw, home))
        if not candidate.is_absolute() or candidate.name not in WORKFLOW_FILES:
            return FOREIGN_WORKFLOW
        # the folder may be reached through the deploy link (src -> releases/<commit>), the file itself never
        real_folder = Path(os.path.realpath(candidate.parent))
        if real_folder != Path(os.path.realpath(folder)):
            return FOREIGN_WORKFLOW
        with _regular(real_folder / candidate.name):
            return None
    except (OSError, UnicodeError, ValueError):
        return FOREIGN_WORKFLOW


def _is_ask(own: Path, p: config.Paths, ask: bool | None) -> bool:
    """Whether the owner granted the project `own` the kind ask (awb/askkind.py); asked only when a path could not
    be read, so a plain call never waits for the key service."""
    if ask is not None:
        return ask
    try:
        from awb import askkind

        return askkind.is_ask(own, p)
    except Exception:
        return False


def _ask_text_class(tool: str, tool_input: dict, own: Path, p: config.Paths, home: Path, cwd: Path) -> str | None:
    """In an ask project a shell command the guard cannot read is not refused for that alone: every word of it that
    reads as a path is taken as a place out of text, and only a place inside a refused one refuses. A file tool
    whose path cannot be read stays refused."""
    command = tool_input.get("command") if tool in SHELL_TOOLS else None
    if not isinstance(command, str) or len(command) > _SHELL_LIMIT:
        return UNREADABLE
    for tok in _SPLIT_RE.split(command):
        if not tok or not ("/" in tok or tok.startswith("~") or tok.startswith(".")):
            continue
        try:
            path = _absolute(tok, cwd, home)
        except (_Refused, ValueError):
            continue
        cls = place_class(path, own, p, home, True)
        if cls:
            return cls
    return None


def _own_tool_result(data: dict, tool_input: dict, home: Path) -> bool:
    """tcp-bytg 2026-11-30-11 and -16: the client keeps a hook note or a command output over its inline limit in the
    tool-results folder of the session (<home>/.claude/projects/<folder>/<session>/tool-results/), next to the
    transcript. A Read of a file there passes: it is what the session was already given. Only that folder of this
    session's own transcript, by its real path, and only for Read."""
    raw, target = data.get("transcript_path"), tool_input.get("file_path")
    if not (isinstance(raw, str) and raw.endswith(".jsonl") and isinstance(target, str) and target):
        return False
    try:
        projects = _realpath(home / ".claude" / "projects")
        transcript = Path(os.path.normpath(raw))
        if transcript.parent.parent != Path(os.path.normpath(str(home / ".claude" / "projects"))):
            return False
        folder = _realpath(transcript.with_suffix("") / "tool-results")
        if not _inside(folder, projects):
            return False
        literal = Path(os.path.normpath(target))
        real = _realpath(literal)
        return all(t != folder and _inside(t, folder) for t in (literal, real)) and \
            _inside(literal, Path(os.path.normpath(str(transcript.with_suffix("") / "tool-results"))))
    except (OSError, ValueError):
        return False


def guard(data: dict, p: config.Paths | None = None, home: Path | None = None,
          sealed: bool | None = None, ask: bool | None = None) -> str | None:
    """The class of the place a tool call reaches outside its project, or None when it may run. Fails closed:
    a call whose project or input cannot be read is refused as UNKNOWN_PROJECT, a shell path the guard cannot read
    as UNREADABLE. Only a host without a seal (the
    plugin on an architect's own machine, `sealed` false) lets a session outside any project pass."""
    if not isinstance(data, dict) or not isinstance(data.get("tool_name"), str) or not data["tool_name"]:
        return UNKNOWN_PROJECT
    tool = data.get("tool_name")
    connector = browserguard.is_connector(tool)
    if tool not in GUARD_TOOLS and not connector:
        return None
    try:
        if connector and not (_sealed() if sealed is None else sealed):
            return None                 # the plugin on an architect's own machine: his connectors are his
        p = p or config.paths()
        home = home or Path.home()
        own = _own_project(data, p)
        if own is None:
            return UNKNOWN_PROJECT if (_sealed() if sealed is None else sealed) else None
        if connector:
            return browserguard.check(data, p)
        cwd_raw = data.get("cwd")
        cwd = Path(cwd_raw) if isinstance(cwd_raw, str) and cwd_raw else own
        tool_input = data.get("tool_input")
        if not isinstance(tool_input, dict):
            return UNKNOWN_PROJECT
        if tool == WORKFLOW_TOOL:
            if not (_sealed() if sealed is None else sealed):
                return None             # the plugin on an architect's own machine: Workflow was never denied there
            return _workflow_class(tool_input, home)
        if tool == "Read" and _own_tool_result(data, tool_input, home):
            return None
        if _connector_config(tool, tool_input):
            return CLIENT_FOLDER
        unreadable = False
        try:
            checks = list(dict.fromkeys(_tool_paths(tool, tool_input, cwd, home)))
        except _Refused as exc:
            if str(exc) == UNREADABLE and _is_ask(own, p, ask):
                return _ask_text_class(tool, tool_input, own, p, home, cwd)
            raise
        for check in checks:
            if isinstance(check, str):
                cls = check
            elif isinstance(check, _Text):
                cls = place_class(check.path, own, p, home, True)
            else:
                cls = place_class(check, own, p, home)
            if cls == UNREADABLE and (ask := _is_ask(own, p, ask)):
                # an ask project (awb/askkind.py): the heuristic alone refuses nothing, the text is read below
                unreadable = True
                continue
            if cls:
                return cls
        if unreadable:
            return _ask_text_class(tool, tool_input, own, p, home, cwd)
    except _Refused as exc:
        return str(exc)
    except Exception:
        return UNKNOWN_PROJECT
    return None


def refusal(cls: str) -> str:
    cls = cls if cls in _PLACE_CLASSES else UNKNOWN_PROJECT
    if cls in browserguard.CLASSES:
        return browserguard.refusal(cls)
    if cls == UNKNOWN_PROJECT:
        return ("refused: the project folder of this session cannot be determined, so no tool call runs. Start the "
                "session in its project folder.")
    if cls == UNREADABLE:
        return ("refused: the guard cannot tell where this call goes (a variable, a substitution, a quote or an escape "
                "inside a path, or a change of folder it cannot follow). Write the path plainly, inside the project, or set "
                "it once at the start as NAME=path; followed by ; or && and use $NAME after it.")
    if cls == FOREIGN_WORKFLOW:
        return ("refused: a project session runs only the Workbench's own workflows by their installed "
                "scriptPath, never an inline script or a workflow by name.")
    return "refused: this call reaches %s. A session stays inside its own project folder." % cls


def hook_pre_tool(data: dict) -> int:
    """Read, Edit, MultiEdit, NotebookEdit, Write, Glob, Grep, Bash and Monitor stay inside the session's project: a
    target in another project, in the client's folder, in a key folder or in the session records, and a shell path
    the guard cannot read, are refused with one line naming the class."""
    cls = guard(data)
    if cls is None:
        return OK
    try:
        p = config.paths()
        tool = data.get("tool_name") if isinstance(data, dict) else "other"
        _log_refusal(p, data, tool, cls, _own_project(data, p))
    except Exception:
        pass  # Best-effort accounting must never prevent the fixed refusal.
    print(refusal(cls), file=sys.stderr)
    return BLOCK


# --------------------------------------------------------------------------- pre-tool for the build user

NO_CLONE = "no build clone"
ANOTHER_CLONE = "another build clone"
BUILD_VENV = "the build venv, which is read only"
OUTSIDE_BUILD = "a place outside the build clone"
"""The classes of a place the build user's guard refuses (THREAT-MODEL.md of the self-build, N5)."""
BUILD_WRITE_TOOLS = ("Write", "Edit", "MultiEdit", "NotebookEdit")
BUILD_DEVICES = ("/dev/null", "/dev/zero", "/dev/random", "/dev/urandom", "/dev/stdin", "/dev/stdout", "/dev/stderr",
                 "/dev/fd")
"""Device paths a shell command of a task names (2>/dev/null and the like): they reach no file of anyone."""
BUILD_TMP = "/tmp"
"""The temporary folder a build task may use (its unit makes it private)."""
BUILD_HOOKS = ("pre-tool", "pre-write", "post-write")
"""The hooks that check the build user; the others exit 0 for it."""


def _build_clone(data: dict, wt: Path) -> Path | None:
    """The clone of a build session: the folder directly under `wt` that the client started in (CLAUDE_PROJECT_DIR,
    else the session folder of the call). None when that lies outside `wt`, is `wt` itself or is reached through a
    link."""
    started = os.environ.get("CLAUDE_PROJECT_DIR") or (data.get("cwd") if isinstance(data.get("cwd"), str) else None)
    if not started:
        return None
    real = _realpath(started)
    if real != Path(os.path.normpath(os.path.abspath(started))):
        return None     # a link on the way: a clone is entered by its own path only
    if real == wt or wt not in real.parents:
        return None
    own = wt / real.relative_to(wt).parts[0]
    if os.path.islink(own) or not own.is_dir():
        return None
    return own


_VENV_PYTHON_RE = re.compile(r"python(?:3(?:\.[0-9]{1,2})?)?")
"""The interpreter names of a venv's bin folder (python, python3, python3.12)."""


def _venv_base(venv: Path) -> set[Path]:
    """The real paths of the venv's base interpreter, from its root-owned pyvenv.cfg (`executable`, else `home` with
    a python3 name). Empty when the file cannot be read: no link out of the venv passes then."""
    try:
        text = _read_regular(venv / "pyvenv.cfg")
    except (OSError, UnicodeError, ValueError):
        return set()
    conf = {}
    for line in text.splitlines():
        key, sep, value = line.partition("=")
        if sep:
            conf[key.strip()] = value.strip()
    out = set()
    if os.path.isabs(conf.get("executable", "")):
        out.add(Path(os.path.realpath(conf["executable"])))
    if os.path.isabs(conf.get("home", "")) and conf.get("version"):
        major_minor = ".".join(conf["version"].split(".")[:2])
        for name in ("python3", "python" + major_minor):
            out.add(Path(os.path.realpath(os.path.join(conf["home"], name))))
    return out


def _venv_interpreter(literal: Path, real: Path, venv: Path) -> bool:
    """A Read or a run of the venv's own interpreter: the path as written is python, python3 or python3.N in the
    venv's bin folder and its links end at the base interpreter pyvenv.cfg names. Any other link out of the venv
    stays refused (B-001: the venv's python is a link to /usr/bin/python3.12)."""
    return (literal.parent == venv / "bin" and bool(_VENV_PYTHON_RE.fullmatch(literal.name))
            and real in _venv_base(venv))


def build_place_class(path: Path, own: Path, root: Path, write: bool = False, tmp: Path | None = None) -> str | None:
    """The class of a refused place for the build user, or None when it may reach `path`: its own clone, /tmp, the
    device paths and (unless `write`) the suite's venv under `root`. The path as written and through its links must
    both pass; the one link that may leave the venv is its interpreter's to the base interpreter (`_venv_interpreter`),
    for a Read or a run, never a Write. A place under <root>/wt that is not the own clone, or a folder above the own
    clone, is another clone's; everything else is outside. `tmp` is BUILD_TMP unless given (the selftest plants its
    own)."""
    literal = Path(os.path.normpath(str(path)))
    if any(_inside(literal, Path(d)) for d in BUILD_DEVICES):
        return None     # /dev/stdin and /dev/fd/N resolve to the session's own pipes and terminal
    try:
        real = _realpath(path)
    except (OSError, ValueError):
        return NO_CLONE
    wt, venv = root / "wt", root / "venv"
    tmp = Path(os.path.realpath(tmp if tmp is not None else BUILD_TMP))
    if _inside(literal, venv) and not write and _venv_interpreter(literal, real, venv):
        return None
    for t in dict.fromkeys((literal, real)):
        if _inside(t, own) or _inside(t, tmp):
            continue
        if _inside(t, venv):
            if write:
                return BUILD_VENV
            continue
        if _inside(t, wt) or _inside(own, t):
            return ANOTHER_CLONE
        return OUTSIDE_BUILD
    return None


def build_guard(data: dict, root: Path | None = None, home: Path | None = None, tmp: Path | None = None) -> str | None:
    """The class of the place a tool call of the build user reaches outside its clone, or None when it may run.
    Fails closed: no clone folder, an input it cannot read or an internal error refuse the call."""
    if not isinstance(data, dict) or not isinstance(data.get("tool_name"), str) or not data["tool_name"]:
        return NO_CLONE
    tool = data.get("tool_name")
    if browserguard.is_connector(tool):
        return OUTSIDE_BUILD            # the build settings deny every connector; the guard does as well
    if tool not in GUARD_TOOLS:
        return None
    try:
        root = Path(os.path.realpath(root if root is not None else config.build_root()))
        own = _build_clone(data, root / "wt")
        if own is None:
            return NO_CLONE
        home = home or Path.home()
        cwd_raw = data.get("cwd")
        cwd = Path(cwd_raw) if isinstance(cwd_raw, str) and cwd_raw else own
        tool_input = data.get("tool_input")
        if not isinstance(tool_input, dict):
            return NO_CLONE
        if tool == WORKFLOW_TOOL:
            return OUTSIDE_BUILD        # the build settings deny Workflow; the guard refuses it as well
        for check in dict.fromkeys(_tool_paths(tool, tool_input, cwd, home)):
            if isinstance(check, _Text):
                check = check.path      # the build user's guard passes only its own places: text is no exception
            cls = check if isinstance(check, str) else build_place_class(check, own, root,
                                                                         tool in BUILD_WRITE_TOOLS, tmp)
            if cls:
                return NO_CLONE if cls == UNKNOWN_PROJECT else cls
    except _Refused as exc:
        return NO_CLONE if str(exc) == UNKNOWN_PROJECT else str(exc)
    except Exception:
        return NO_CLONE
    return None


def build_refusal(cls: str) -> str:
    if cls not in (NO_CLONE, ANOTHER_CLONE, BUILD_VENV, OUTSIDE_BUILD, UNREADABLE):
        cls = NO_CLONE
    if cls == NO_CLONE:
        return "refused: this build session runs in no clone under the build root, so no tool call runs."
    if cls == UNREADABLE:
        return refusal(UNREADABLE)
    return "refused: this call reaches %s. A build task stays inside its own clone." % cls


def hook_build_tool(data: dict) -> int:
    """pre-tool for the build user: one line naming the class, never the path; no log (the build user writes no
    shared file)."""
    cls = build_guard(data)
    if cls is None:
        return OK
    print(build_refusal(cls), file=sys.stderr)
    return BLOCK


def refusals(p: config.Paths, code: str, day: date | None = None) -> int:
    """The refused tool calls of a project on a day, from guard.log."""
    want = (day or date.today()).isoformat()
    try:
        text = _read_regular(guard_log(p), _LOG_LIMIT, locked=True)
    except (OSError, UnicodeError, ValueError):
        return 0
    count = 0
    for line in text.splitlines(keepends=True):
        if not line.endswith("\n"):
            continue
        cells = line[:-1].split("\t")
        if len(cells) != 5:
            continue
        stamp, sid, tool, cls, project = cells
        if (not re.fullmatch(r"[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:[0-9]{2}Z", stamp)
                or not _SID_RE.fullmatch(sid) or tool not in _LOG_TOOLS
                or cls not in _PLACE_CLASSES or project != code):
            continue
        try:
            datetime.datetime.strptime(stamp, "%Y-%m-%dT%H:%M:%SZ")
        except ValueError:
            continue
        count += stamp[:10] == want
    return count


def selftest() -> list[str]:
    """Plant two projects, a key folder and the client's folder in a throw-away home and prove that the guard
    refuses what it must and passes the own project. The problems found; empty when the guard works."""
    import tempfile

    problems: list[str] = []
    with tempfile.TemporaryDirectory(prefix="awb-guard-") as tmp:
        home = Path(tmp)
        own, other = home / "tcp-aaaa", home / "tcp-bbbb"
        for root in (own, other):
            root.mkdir()
            (root / "SCOPE.md").write_text("# Scope\n", encoding="utf-8")
        (home / ".ssh").mkdir()
        p = config.Paths(shared=home / "tcp-shared", vault=home / "no-vault", projects_root=home, kb=home / "tcp-kb")
        saved = os.environ.pop("CLAUDE_PROJECT_DIR", None)
        try:
            cases = [
                ({"tool_name": "Read", "tool_input": {"file_path": str(other / "STATE.md")}}, ANOTHER_PROJECT),
                ({"tool_name": "Bash", "tool_input": {"command": "cat %s/STATE.md" % other}}, ANOTHER_PROJECT),
                ({"tool_name": "Read", "tool_input": {"file_path": str(home / ".ssh" / "id_ed25519")}}, KEY_FOLDER),
                ({"tool_name": "Read", "tool_input": {"file_path": str(own / "STATE.md")}}, None),
                ({"tool_name": "Bash", "tool_input": {"command": "sed -i 's/a/ /' STATE.md"}}, None),
                ({"tool_name": "Workflow", "tool_input": {"script": "export const meta = {name: 'x'}"}},
                 FOREIGN_WORKFLOW),
            ]
            for payload, want in cases:
                payload["cwd"] = str(own)
                got = guard(payload, p, home, sealed=True)
                if got != want:
                    problems.append("%s case %s: %s where %s was due"
                                    % (payload["tool_name"], len(problems) + 1, got or "passed", want or "a pass"))
            if guard({"tool_name": "Read", "cwd": tmp, "tool_input": {"file_path": str(own / "x")}}, p, home,
                     sealed=True) != UNKNOWN_PROJECT:
                problems.append("a call without a project folder passed")
            # the browser guard through the same hook path: a connector, a Chrome tool that runs code, a private
            # address and a planted project code in a text for a page (hollow-class 2026-12-02: none was planted)
            browser = [
                ({"tool_name": "mcp__planted-server__read", "tool_input": {}}, browserguard.OTHER_CONNECTOR),
                ({"tool_name": browserguard.SERVER + "javascript_tool", "tool_input": {"text": "1"}},
                 browserguard.BROWSER_TOOL),
            ]
            for payload, want in browser:
                payload.update(cwd=str(own), session_id="s-1")
                got = guard(payload, p, home, sealed=True)
                if got != want:
                    problems.append("browser connector case %s: %s where %s was due"
                                    % (payload["tool_name"], got or "passed", want))
            if browserguard.page_class("http://169.254.169.254/latest", []) != browserguard.DENIED_PAGE:
                problems.append("the browser guard let a private address pass")
            if browserguard.text_class(["the offer of tcp-bbbb"], p) != browserguard.PROJECT_TEXT:
                problems.append("the browser guard let a project code in a text for a page pass")
        finally:
            if saved is not None:
                os.environ["CLAUDE_PROJECT_DIR"] = saved
    return problems + build_selftest()


def build_selftest() -> list[str]:
    """The build user's guard on a throw-away build root (THREAT-MODEL.md of the self-build, N5): a Read of a project
    path, of the owner's home and of another clone is refused, a Write into the venv is refused, a link out of the venv
    that is not its interpreter's is refused, a Read in the own clone and the venv's interpreter (a link to the base
    interpreter, as on the host) pass, a call from no clone is refused. The problems found; empty when the guard
    works."""
    import tempfile

    problems: list[str] = []
    with tempfile.TemporaryDirectory(prefix="awb-build-guard-") as tmp:
        base = Path(os.path.realpath(tmp))
        root, owner_home, project = base / "build", base / "owner", base / "work" / "tcp-aaaa"
        own, other = root / "wt" / "B-001-1", root / "wt" / "B-002-1"
        venv, usr = root / "venv", base / "usr" / "bin"
        for d in (own, other, venv / "bin", owner_home, project, usr):
            d.mkdir(parents=True)
        (usr / "python3.12").write_bytes(b"")
        (usr / "python3").symlink_to("python3.12")
        (venv / "pyvenv.cfg").write_text("home = %s\nversion = 3.12.3\nexecutable = %s\n"
                                         % (usr, usr / "python3.12"), encoding="utf-8")
        (venv / "bin" / "python3").symlink_to(usr / "python3")
        (venv / "bin" / "python").symlink_to("python3")
        (venv / "bin" / "notes").symlink_to(owner_home / "notes.md")
        saved = os.environ.pop("CLAUDE_PROJECT_DIR", None)
        try:
            cases = [
                ("Read", {"file_path": str(project / "STATE.md")}, OUTSIDE_BUILD),
                ("Read", {"file_path": str(owner_home / "notes.md")}, OUTSIDE_BUILD),
                ("Read", {"file_path": str(other / "CLAUDE.md")}, ANOTHER_CLONE),
                ("Write", {"file_path": str(venv / "bin" / "python"), "content": ""}, BUILD_VENV),
                ("Read", {"file_path": str(venv / "bin" / "notes")}, OUTSIDE_BUILD),
                ("Read", {"file_path": str(own / "CLAUDE.md")}, None),
                ("Bash", {"command": "%s/bin/python -m pytest -q tests 2>/dev/null" % venv}, None),
            ]
            for n, (tool, tool_input, want) in enumerate(cases, 1):
                got = build_guard({"tool_name": tool, "cwd": str(own), "tool_input": tool_input}, root, base,
                                  base / "tmp")
                if got != want:
                    problems.append("build case %d (%s): %s where %s was due" % (n, tool, got or "passed",
                                                                                want or "a pass"))
            if build_guard({"tool_name": "Read", "cwd": str(base), "tool_input": {"file_path": str(own / "x")}},
                           root, base, base / "tmp") != NO_CLONE:
                problems.append("a build call without a clone folder passed")
        finally:
            if saved is not None:
                os.environ["CLAUDE_PROJECT_DIR"] = saved
    return problems
