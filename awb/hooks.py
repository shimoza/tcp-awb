"""Client hooks of working sessions: `awb hook prompt|pre-write|post-write|stop|session-start`.

Each hook reads the hook JSON of the client from standard input and answers the way the client expects:

    prompt          UserPromptSubmit   once per change: the notice that the rules the session loaded changed
                                       (awb/rulesync.py), as additional context of a clean prompt; once per
                                       task the closest facts of the knowledge base (awb/kbfirst.py, KF);
                                       in lean mode (awb/contextlean.py) a fact line the session saw before
                                       goes out as its id only, and a session whose context passed 100
                                       thousand tokens is told so once per 50 thousand more;
                                       once after a compaction the question for lesson cards (awb/lessons.py, L3);
                                       a pasted block that names a registered bucket gets its token as
                                       context (awb/handles.py, BUCKET_LINE; typed text is never read for it);
                                       "Запиши в отчет" or "write it to the report" gets REPORT_LINE, the order
                                       to record the side task just finished with `awb ledger request`.
                                       DMZ 2: no name check and no structured-data check on typed text, a paste,
                                       the result of a background agent or a CI event. Exit 2 for one thing only:
                                       a private key block (BEGIN ... PRIVATE KEY) or an access key pair (a key
                                       id next to its secret), typed or pasted, because it would leave the host
                                       for the model (an event is refused with its agent id). A check that cannot
                                       run never refuses
    pre-write       PreToolUse         exit 2 when Write, Edit, MultiEdit or NotebookEdit targets a file inside
                                       the knowledge base, also through a link or a hard link to one of its
                                       files: facts go in through `awb kb add`, `amend` and `retire` only. A path
                                       the hook cannot read blocks too. What gets around it (a shell command) is
                                       caught by the commit hook of the knowledge base, `awb kb verify --staged`
    pre-tool        PreToolUse         exit 2 when Read, Edit, MultiEdit, NotebookEdit, Write, Glob, Grep, Bash
                                       or Monitor reaches another project folder, the client's folder
                                       (~/.claude), a key folder (~/.ssh, ~/.config), the session records
                                       (<shared>/sessions) or a folder that holds one of them: the file argument,
                                       the path and the pattern of a search, and for a shell command every path
                                       of the command line after the shell's quote removal, a relative one taken
                                       against the folder each cd leaves it in, each as written and through its
                                       links. A shell path the guard cannot read (a variable or a substitution
                                       in it, a quote or an escape inside it, a cd it cannot follow) is refused
                                       too. The own project, the rest of <shared>, the knowledge base, /tmp and
                                       the installed code pass. One line names the class of the place, never the
                                       path, and one line goes into <shared>/sessions/guard.log. Fails closed: no
                                       project folder, an input it cannot read or an internal error refuse the
                                       call. A place read out of text (a sed or awk program, a quoted sentence, a
                                       here-document body) is refused only when it lies inside a refused place
                                       (PD2). On a sealed host a Workflow call passes only for the Workbench's own
                                       workflows/review.js, request-check.js and final-check.js by their
                                       scriptPath (PD3, FX). The work user's settings deny the tools of
                                       DENIED_TOOLS. On a sealed host every connector tool (mcp__) comes here
                                       too: Claude in Chrome passes under awb/browserguard.py, every other
                                       connector is refused
    post-write      PostToolUse        a file written inside a project (SCOPE.md in its folder or above) is
                                       checked for a bidi override, the size and (under a deliverables folder at
                                       any depth) the blocking tells of the writing check, class and line only;
                                       no name check, no secret check and no mask inside a project (DMZ 2). A
                                       file outside a project folder keeps the name check, the secret refusal and
                                       the bidi override: exit 2 on a hit, or when the name check cannot run
                                       (with the time of the lock and the unlock), or when the file is over
                                       MAX_WRITE_BYTES (MAX_DELIVERABLE_BYTES under deliverables): the file is
                                       written (the tool ran) and the session is told that it is unchecked
    selftest        (none)             plants refused cases and a pass in a throw-away home; exit 1 when a
                                       planted refusal passes
    stop            Stop               exit 2 while STATE.md lags behind the project's commits or
                                       lacks its Status: and Next: lines (awb/status.py); never for a review,
                                       a tier or a request check (task GT). Exit 2 as well with
                                       one line per draft when the reply names a draft (a file under
                                       deliverables/ or a mail draft, outside input/, evidence/ and reviews/)
                                       that this turn changed without a clean `awb write check` (or
                                       `awb write out`) of it after the change, or whose own
                                       check now blocks; a mail written into the reply is checked by the hook itself (`_reply_mail_tells`): clean it passes,
                                       else the tells are named with their lines, and one that cannot be cut
                                       out must go into a file first; a draft in Russian is exempt. This gate
                                       fails closed: a transcript it cannot read, a missing writing check or
                                       an error of the gate hold the reply (`draft_gate`); exit 0 when
                                       `stop_hook_active` is set (no loop). Before
                                       that, silently: a ledger entry drafted from the new commits of the project
                                       (T-41, at most every DRAFT_HOURS) and the "English note:" of the last reply
                                       kept in the list of notes (T-48), the questions count and the refused
                                       tool calls of the project and the day (awb/questions.py). Once per batch
                                       of work with a step that failed and then worked, a reverted step or a new
                                       decision in STATE.md it asks for lesson cards (awb/lessons.py, L2).
                                       After a finished answer a note that can wait (awb/stopnotes.py: a
                                       refused ledger draft, the harvest, pattern cards, lesson cards, the lag
                                       of STATE.md, the open sweep) does not hold the stop and goes along with
                                       no other hold: the next prompt of the session carries it once (V22)
                                       In a development session (a checkout of this repository, no project)
                                       it holds once a reply whose last paragraph names the session's own
                                       next step (`NEXT_STEP_PHRASES`) and names none for him (B-099), a
                                       reply that waits for its own running build task, check or deploy
                                       and one that ends on a yes or no question about housekeeping
    session-start   SessionStart       JSON with `additionalContext`: SCOPE.md, the first 60 lines of STATE.md,
                                       OPEN.md, the count of expired knowledge entries and the days since the last
                                       career update when that is over 90. The files, the folder name and the
                                       reason a project is parked are shown as written (DMZ 2); only a bidi
                                       override withholds a section. It also claims the project for the
                                       session (T-62) and says when another live session holds it, when the
                                       project is idle (close it) and
                                       when STATE.md is over its size (move older layers to history/).
                                       No answer is longer than INLINE_LIMIT bytes, what the client shows
                                       inline: a longer start keeps the lines before the files, a short
                                       SCOPE.md, the order to read the three files, Status: and Next: and
                                       the checks (`_start_brief`), and its last line names the file
                                       .claude/hook-notes/session-start.md with the whole start. A prompt
                                       note is cut the same way (prompt.md), after folding a long list of
                                       notes from development to the newest FOLD_KEEP.
                                       On a sealed host it first takes the receipt: the hooks of the managed
                                       settings run the installed command, the project's repository carries
                                       the commit gate, the vault daemon answers a check, the key service a
                                       ping, the rules are the installed ones and the host mode is known. The
                                       context opens with "guards: N of N active (<release>)"; a missing guard
                                       makes the whole context one line naming it (never a path), and every
                                       prompt is refused with that line until the guards pass. An owner session
                                       gets the receipt line alone, without the project repository, and is not
                                       refused. Each start is a line in <shared>/sessions/receipts.tsv. A
                                       start with source `compact` puts the pinned section (below) before
                                       the files.
                                       A call of `awb write translate` (ONE_ANSWER_ENV in the environment
                                       of the client it starts for one answer) is no session of the
                                       project: its start is the receipt line alone with no claim, its
                                       prompt gets no note and its stop is never held; the receipt and
                                       the key check of the prompt stay
    compact         PreCompact         plain text on stdout, which the client adds to the instructions of the
                                       summary: the Status: and Next: lines and the `## Pinned` block of
                                       STATE.md (reply language, standing limits, deliverables with their
                                       bucket paths, running chains; awb/status.py), as written (Q-0006,
                                       DMZ 2). It leaves the mark that makes the next prompt ask for lesson
                                       cards (L3).
                                       Never blocks a compaction; silent for the owner and outside a project.
                                       `pre-compact` is the owner's hand-over (awb/handover.py)

In an ask project (awb/askkind.py: the owner granted the kind ask for the key token of the folder) the stop hook holds
no draft and gives no state reminder, and the tool guard lets a shell path it cannot read pass. The kind is read from
the owner's grant or the key service, never from SCOPE.md or projects.tsv; any doubt runs every check.

The platform of a project (tcp or hcs, which decides whether vendor names block in a deliverable) comes from
the prefix of its project code, the name of its folder. A line in SCOPE.md cannot change it.

The build user of the self-build (config.is_build_user, presentations/self-build) is the second guarded uid. Its
hooks are pre-tool, pre-write and post-write; the other four exit 0 for it (the runner checks the prompt and the
commits, a task has no project files). Its pre-tool keeps every call inside its own clone, the folder under
<build_root>/wt that the session started in: the clone, the suite's venv (read only) and /tmp pass, every other
place is refused with its class, and no clone folder refuses every call. Its post-write checks the secret classes
and the bidi override; the name check is the runner's, with the register, on main.git.

The name check is `check.check_text` (it goes to the vault daemon when the register cannot be read here). The
writing check, the review status, the knowledge base and the career log live in their own modules. Each is
imported only when a hook needs it; a module that is missing or fails makes its part of the hook step back with
a warning and never crashes a hook. Since DMZ 2 (the owner's decision of 2026-11-25) the checks stay at the entry
of customer material and at the exit of the public repositories; the session hooks read no content inside, except
for a key block or key pair in a prompt and, outside a project folder, a written file (the name check there is the
one that goes to the vault daemon).

Hook notes (Q-0005, U6 of 2026-12-21): the session start carries FOOTER_RULE, that the notes of the hooks are for
the session only: it acts on them, keeps what is worth keeping (a lesson, a commit, a guard note) in STATE.md or
notes/ of the project, and its reply to the owner carries no hook notes and no "Notes: " line (NOTES_PREFIX);
the first note of a held stop starts with STOP_FOOTER (a draft gate line keeps its own text). A prompt that is an
interim notification (is_notification: it starts with "<task-notification" or "[SYSTEM NOTIFICATION" or carries
"<side-sessions-event") gets no note, and a stop after such a turn adds none;
the notes wait for the next prompt or stop. Every check, block and refusal runs as before.

Exit codes follow the client: 0 go on, 2 block. A usage error exits 1, which the client shows without blocking;
so does an unexpected error of the stop, start and compaction hooks. An unexpected error of a blocking hook
(BLOCKING_HOOKS) exits 2, and so does input of a write or tool hook that is no JSON object. A hook that runs
longer than HOOK_BUDGET seconds, the reading of its input included, stops itself and fails closed (exit 2 for the
blocking hooks), before the client's own limit would cancel it and let the input through unchecked.
Nothing here prints a matched value, a form or a code of the register: messages carry counts, classes, line
numbers and file names that passed the name check.

F1 step 6 split the module: the pre-tool guards of both users are awb/toolguard.py and the receipt of a sealed
start is awb/receipt.py. Every name of theirs is still reached through this module (awb/parts.py).
"""
from __future__ import annotations

import bisect
import contextlib
import datetime
import stat
import subprocess

import importlib
import json
import os
import re

try:
    import pwd
except ImportError:          # Windows laptop: no host users there (B-138)
    pwd = None
import shlex
import signal
import sys
import threading
import time
from datetime import date
from pathlib import Path

from awb import config, parts
from awb.receipt import INSTALLED_AWB, LOCKED_START, SINCE_RE, _receipt_mark, _start_receipt, receipt
from awb.toolguard import (BLOCK, BUILD_HOOKS, ERROR, GUARD_MATCHER, HOST_FILE, OK, _sealed, hook_build_tool,
                           hook_pre_tool, project_root, refusals, selftest)


HOOKS = ("prompt", "pre-write", "pre-tool", "post-write", "stop", "session-start", "compact", "pre-compact",
         "selftest")
EVENTS = {
    "prompt": "UserPromptSubmit",
    "pre-write": "PreToolUse",
    "pre-tool": "PreToolUse",
    "post-write": "PostToolUse",
    "stop": "Stop",
    "session-start": "SessionStart",
    "compact": "PreCompact",
    "pre-compact": "PreCompact",
}
WRITE_MATCHER = "Write|Edit|MultiEdit|NotebookEdit"
"""The tools whose target file the pre-write hook guards and whose written file the post-write hook checks."""

STATE_LINES = 60
SECTION_CHARS = 5000
"""At most this many characters of one file go into the context of a starting session."""
START_CHARS = 12000
"""At most this many characters of files go into the context of a starting session; the checks always follow."""
INLINE_LIMIT = 2000
"""Bytes of one printed hook answer the client shows a session inline. A longer one is saved by the client in its
own folder and the session sees only its first 2 KB (tcp-bytg 2026-11-30-11 and -16: a session start of 12.6 KB
and a prompt note of 14.2 KB). So no answer of `_emit` is longer: the essential lines come first and the last line
names the file of the project with the whole note."""
NOTES_DIR = Path(".claude") / "hook-notes"
NOTES_EXCLUDE = "/.claude/hook-notes/"
NOTE_CUT = ("(cut here: this hook note has %d bytes and the client shows about 2 KB inline. The whole note is in "
            "%s of this project: read it now.)")
NOTE_LOST = "(cut here: this hook note has %d bytes and the client shows about 2 KB inline; the rest was left out.)"
START_READ = ("Read SCOPE.md, STATE.md and OPEN.md of this project before the first step: they are left out of this "
              "note, which the client shows only up to about 2 KB.")
BRIEF_SCOPE = 600
"""SCOPE.md stays in the short start when its section has at most this many bytes."""
FOLD_KEEP = 5
"""A prompt note lists at most this many notes from development, the newest; the others become one line."""
FOLD_LINE = ("%d earlier notes from development are not listed here: they are in %s/ of this project, the newest "
             "last (ls -tr %s)")
PREFLIGHT_FOLD = "%d access checks of this project are not ok: awb projects preflight %s lists them"
CAREER_DUE_DAYS = 90
DRAFT_HOURS = 2
_SNIFF = 8192
HOOK_RATE_WAIT = 20.0
HOOK_BUDGET = 50.0
"""Seconds a hook may run before it stops itself and fails closed; under the client's default limit of 60."""
MAX_WRITE_BYTES = 4 * 1024 * 1024
MAX_DELIVERABLE_BYTES = 1024 * 1024
"""The largest written file the write-time check reads: the name check takes seconds per megabyte and the
writing check more, and a check the client cancels is no check."""
SECRET_CLASSES = ("secret", "private-key", "token")
"""The classes of the gate that a prompt or a written file must not carry either."""
"""Seconds a hook waits and retries while the vault daemon answers with its rate limit."""
UNLOCK_HINT = "as the owner run awb vault unlock (and awb keys unlock)"
NOTES_PREFIX = "Notes: "
"""The start of the tail line the replies of project sessions carried until U6 (2026-12-21); a reply carries none."""
FOOTER_RULE = ("Hook notes: the notes the Workbench hooks add (a notice, a release line, a receipt, a request, the "
               "reason a reply was held) are for this session only. Act on them and keep what is worth keeping (a "
               "lesson, a commit, a guard note) in STATE.md or notes/ of the project. Your reply to the owner carries "
               "no hook notes and no \"%s\" line, also not a reply to an interim agent or background task "
               "notification. When a reply was held, your last message is the whole corrected answer."
               % NOTES_PREFIX.strip())
"""The standing rule a project session gets at its start (and again after a compaction). The notes of the prompt
hook keep their exact text, so the rule on where they go comes once from here (Q-0005, U6)."""
STOP_FOOTER = ("For this session only: act on these and keep what is worth keeping in STATE.md or notes/, never in "
               "your reply to the owner (no \"%s\" line). Your last message is then the whole answer, corrected where "
               "needed, without a remark on these: " % NOTES_PREFIX.strip())
"""The start of the first note the stop hook hands back; a draft gate line alone keeps its own text."""
NOTIFICATION_STARTS = ("<task-notification", "[SYSTEM NOTIFICATION")
NOTIFICATION_MARK = "<side-sessions-event"


class Unavailable(Exception):
    """A check could not run. The message is a short reason chosen here, never text of the checked input.
    `rate` is true when the reason is the rate limit of the vault daemon (it passes within a minute). `since` is
    the time the vault daemon became locked when it said so in the fixed shape, else None."""

    def __init__(self, reason: str, rate: bool = False, since: str | None = None):
        super().__init__(reason)
        self.rate = rate
        self.since = since if isinstance(since, str) and SINCE_RE.fullmatch(since) else None

    def locked(self) -> str:
        """"the Workbench is locked since <time> (<reason>)", "since unknown" without a time."""
        return "the Workbench is locked since %s (%s)" % (self.since or "unknown", self)


# --------------------------------------------------------------------------- client settings

WORK_ENV = {"CLAUDE_CODE_AUTO_COMPACT_WINDOW": "235k"}
"""The environment of the project sessions (seal/work-claude/settings.json). The client compacts 33 thousand tokens
before the window, so at about 200 thousand instead of near 400: every call reads its whole context again, and that
was two thirds of the cost of four weeks (measured 2026-12-24). Lean mode writes a smaller window into the managed
settings, which win."""


def client_settings(prefix: str) -> dict:
    """The `hooks` block of a client settings file: the seven hooks, each command `<prefix> <name>`; PreToolUse
    carries two entries, the knowledge base guard of the write tools and the place guard of every file tool.
    PreCompact runs `compact`, the pinned block of a project (Q-0006), never `pre-compact`, the owner's hand-over:
    the managed settings run for the owner too and would count his compactions twice."""
    def entry(name: str, matcher: str | None = None) -> list[dict]:
        item: dict = {}
        if matcher:
            item["matcher"] = matcher
        item["hooks"] = [{"type": "command", "command": "%s %s" % (prefix, name)}]
        return [item]

    return {
        "hooks": {
            EVENTS["prompt"]: entry("prompt"),
            EVENTS["pre-write"]: entry("pre-write", WRITE_MATCHER) + entry("pre-tool", GUARD_MATCHER),
            EVENTS["post-write"]: entry("post-write", WRITE_MATCHER),
            EVENTS["stop"]: entry("stop"),
            EVENTS["session-start"]: entry("session-start"),
            EVENTS["compact"]: entry("compact"),
        }
    }


def owner_client_settings(prefix: str) -> dict:
    """Host settings for development to merge on the owner's word; never installed by this command."""
    return {"hooks": {EVENTS[name]: [{"hooks": [{"type": "command", "command": prefix + " " + name}]}]
                      for name in ("pre-compact", "session-start", "prompt")}}


class ForeignPrefix(Exception):
    """On a sealed host the hook command of a project would not be the installed command."""


_EXEC_RE = re.compile(r"^[ \t]*exec[ \t]+(/\S+)[ \t]+-I[ \t]+-m[ \t]+awb[ \t]+\"\$@\"[ \t]*$")
"""The exec line of the wrapper seal/setup.sh writes: `exec <python> -I -m awb "$@"`."""


def _runs_this_python(installed: Path) -> bool:
    """True when INSTALLED_AWB runs the interpreter of this process: the wrapper whose exec line names an
    interpreter in the folder of `sys.executable`, or (a host sealed before T3) a symlink to the `awb` script of
    that folder."""
    here = Path(sys.executable).parent.resolve()
    try:
        if installed.is_symlink():
            target = installed.resolve(strict=True)
            return target.parent == here and target.name == "awb"
        if not installed.is_file() or installed.stat().st_size > 4096:
            return False
        lines = installed.read_text(encoding="utf-8").splitlines()
    except (OSError, RuntimeError, UnicodeDecodeError):
        return False
    if not lines or lines[0].strip() != "#!/bin/sh":
        return False
    for line in lines[1:]:
        m = _EXEC_RE.match(line)
        if m:
            exe = Path(m.group(1))
            try:
                return exe.parent.resolve() == here and exe.name.startswith("python")
            except (OSError, RuntimeError):
                return False
    return False


def command_prefix(executable: str | os.PathLike | None = None) -> str:
    """`<python> -m awb hook` for the settings of a project, `sys.executable` by default.

    An interpreter under the home folder is written as "$HOME/..." (the client runs hook commands through a
    shell), so that no project file carries a home path; the commit gate refuses one. Else the absolute path.
    When this process runs isolated (`python3 -I`) the prefix carries `-I` too, so that the hooks load no
    package of the invoking user's site folder or PYTHONPATH either.

    When no `executable` is given and INSTALLED_AWB runs the interpreter of this process (the wrapper of the
    seal, or the symlink of a host sealed before T3) the prefix is `/usr/local/bin/awb hook`, the very command of
    the work user's settings: the client runs identical hook commands once, so the hooks of a project do not run
    twice and do not spend the rate budget of the vault daemon twice.

    On a sealed host (the host file names a work user) any other prefix raises ForeignPrefix: a project there
    runs its hooks through the installed command or not at all (the owner's `awb spawn` from the repository
    environment is refused, T3).
    """
    if executable is None and _runs_this_python(INSTALLED_AWB):
        return "%s hook" % shlex.quote(str(INSTALLED_AWB))
    if _sealed():
        raise ForeignPrefix("this host is sealed: a project gets the hooks of the installed command only. Run "
                            "awb from %s, as the work user" % INSTALLED_AWB)
    exe = Path(executable or sys.executable)
    try:
        rel = exe.relative_to(Path.home())
    except (ValueError, RuntimeError, KeyError):
        rel = None
    if rel is not None and rel.parts and not re.search(r'["$`\\\s]', rel.as_posix()):
        shown = '"$HOME/%s"' % rel.as_posix()
    else:
        shown = shlex.quote(str(exe))
    isolated = " -I" if executable is None and sys.flags.isolated else ""
    return "%s%s -m awb hook" % (shown, isolated)


ONE_ANSWER_ENV = "AWB_TRANSLATE_CALL"
"""`awb write translate` sets it to 1 for the client it starts for one answer with no tool (awb/translate.py
ClientModel, tcp-bytg ask 2026-11-21-13). Such a call is no session of the project: its start carries the receipt
line alone and takes no claim, its prompt gets no note and its stop is never held (a held stop would make the
model answer a second time and the note would become the translation). Every check stays: the receipt, the key
check of the prompt and the tool hooks."""
# --------------------------------------------------------------------------- small helpers

def _one_answer() -> bool:
    return os.environ.get(ONE_ANSWER_ENV) == "1"


def _module(name: str):
    """awb.<name> or None when it is not there (or broken)."""
    try:
        return importlib.import_module("awb.%s" % name)
    except Exception:  # an unfinished module must not take a hook down
        return None


def _dump(event: str, context: str, notice: str | None) -> str:
    out: dict = {"hookSpecificOutput": {"hookEventName": event, "additionalContext": context}}
    if notice:
        out["systemMessage"] = notice
    return json.dumps(out, ensure_ascii=False)


def _size(text: str) -> int:
    return len(text.encode("utf-8", errors="replace"))


def _since_shown(value) -> str:
    """The claim time of another session (an ISO time, awb/sessions.py) as he reads it: `awb.when.full`."""
    import datetime as _dt

    from awb import when

    try:
        return when.full(_dt.datetime.fromisoformat(str(value)))
    except (TypeError, ValueError):
        return str(value or "")[:16]


def _emit(event: str, context: str, notice: str | None = None, root: Path | None = None,
          brief: str | None = None) -> None:
    """Print the answer of a hook. An answer over INLINE_LIMIT bytes is split (tcp-bytg 2026-11-30-11 and -16): its
    first lines stay (those of `brief` when the caller wrote the essential part apart), the last line names the
    file of the project that holds the whole note (`root` given), and the printed line is never over the limit."""
    line = _dump(event, context, notice)
    if _size(line) > INLINE_LIMIT:
        line = _dump(event, _fit(event, context, notice, root, brief), notice)
    print(line)


def _note_name(event: str) -> str:
    return next((k for k, v in EVENTS.items() if v == event), "hook") + ".md"


def _store_note(root: Path | None, event: str, text: str) -> str | None:
    """The whole note of a hook as NOTES_DIR/<hook>.md of the project, where the session may read it; the folder is
    named in .git/info/exclude so it never enters a commit. The path relative to the project, None when it could
    not be written (no project, a link on the way)."""
    if root is None:
        return None
    flags = os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW
    name, fds = _note_name(event), []
    try:
        fds.append(os.open(os.path.abspath(root), os.O_RDONLY | os.O_DIRECTORY))
        for part in NOTES_DIR.parts:
            try:
                os.mkdir(part, 0o750, dir_fd=fds[-1])
            except FileExistsError:
                pass
            fds.append(os.open(part, flags, dir_fd=fds[-1]))
        temp = ".%s.%d" % (name, os.getpid())
        fd = os.open(temp, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o640, dir_fd=fds[-1])
        try:
            with os.fdopen(fd, "w", encoding="utf-8", errors="replace") as fh:
                fh.write(text)
            os.replace(temp, name, src_dir_fd=fds[-1], dst_dir_fd=fds[-1])
        except BaseException:
            with contextlib.suppress(OSError):
                os.unlink(temp, dir_fd=fds[-1])
            raise
    except (OSError, ValueError):
        return None
    finally:
        for fd in fds:
            os.close(fd)
    _quietly(_exclude_notes, root)
    return str(NOTES_DIR / name)


def _exclude_notes(root: Path) -> None:
    """NOTES_EXCLUDE in the exclude file of the repository, which holds for its worktrees too: the main folder's
    .git/info/exclude, found from a side worktree through the gitdir line of its .git file."""
    git = root / ".git"
    if git.is_symlink():
        return
    if git.is_file():                       # a worktree: "gitdir: <main>/.git/worktrees/NAME"
        line = git.read_text(encoding="utf-8").strip()
        there = Path(line[len("gitdir:"):].strip()) if line.startswith("gitdir:") else None
        if there is None or there.parent.name != "worktrees" or there.parent.parent.name != ".git":
            return
        git = there.parent.parent
        if git.is_symlink() or os.path.realpath(git.parent) not in (
                os.path.realpath(root.parent.parent), os.path.realpath(root)):
            return                          # only the project a side worktree .side/NAME lies in
    info = git / "info"
    if not git.is_dir() or info.is_symlink():
        return
    info.mkdir(mode=0o750, exist_ok=True)
    f = info / "exclude"
    if f.is_symlink():
        return
    text = f.read_text(encoding="utf-8") if f.is_file() else ""
    if NOTES_EXCLUDE not in text.splitlines():
        with f.open("a", encoding="utf-8") as fh:
            fh.write(("" if not text or text.endswith("\n") else "\n") + NOTES_EXCLUDE + "\n")


def _fit(event: str, context: str, notice: str | None, root: Path | None, brief: str | None = None) -> str:
    """The start of `context` that fits INLINE_LIMIT as a printed answer, whole lines first, and a last line that
    says where the whole note is."""
    whole = context if context.endswith("\n") else context + "\n"
    rel = _store_note(root, event, whole)
    tail = (NOTE_CUT % (_size(whole), rel)) if rel else NOTE_LOST % _size(context)
    room = INLINE_LIMIT - _size(_dump(event, "\n" + tail, notice))
    kept: list[str] = []
    for line in (context if brief is None else brief).splitlines():
        cost = _size(json.dumps(line + "\n", ensure_ascii=False)) - 2
        if cost > room:
            if not kept:                    # one long line: its start
                while line and _size(json.dumps(line + "...\n", ensure_ascii=False)) - 2 > room:
                    line = line[:max(0, len(line) - max(1, (len(line) // 8)))]
                kept.append(line + "...")
            break
        kept.append(line)
        room -= cost
    while kept and not kept[-1].strip():
        kept.pop()
    return "\n".join(kept + [tail])


def _readable(path: Path) -> bool:
    try:
        return os.access(path, os.R_OK) and Path(path).is_file()
    except OSError:
        return False


def _is_rate(mod, exc: BaseException) -> bool:
    mod = mod if mod is not None else _module("check")
    cls = getattr(mod, "CheckRateLimited", None) if mod is not None else None
    if isinstance(cls, type) and isinstance(exc, cls):
        return True
    return "rate limit" in str(exc).lower()


def _reason(exc: BaseException, mod=None) -> str:
    """A short reason for an unavailable check, from a fixed list, never the text of the exception."""
    text = str(exc).lower()
    if _is_rate(mod, exc):
        return "rate limit of the vault daemon"
    if "locked" in text:
        return "vault locked"
    if "daemon" in text or "socket" in text or "unavailable" in text:
        return "no vault daemon"
    return "%s in the name check" % type(exc).__name__


def _with_rate_wait(mod, call):
    """`call()` of the check module, retried while the vault daemon answers with its rate limit, up to
    HOOK_RATE_WAIT seconds. Raises Unavailable (rate=True when the limit is still reached)."""
    deadline = time.monotonic() + HOOK_RATE_WAIT
    while True:
        try:
            return call()
        except Exception as exc:
            if _is_rate(mod, exc):
                if time.monotonic() + 1.0 <= deadline:
                    time.sleep(1.0)
                    continue
                raise Unavailable(_reason(exc, mod), rate=True) from None
            raise Unavailable(_reason(exc, mod), since=getattr(exc, "since", None)) from None


def _counts(hits: list[dict]) -> str:
    counts: dict[str, int] = {}
    for h in hits:
        cls = str(h.get("cls", "unknown")) if isinstance(h, dict) else "unknown"
        counts[cls] = counts.get(cls, 0) + 1
    return ", ".join("%s %d" % kv for kv in sorted(counts.items()))


def _field(obj, *names, default=None):
    for n in names:
        if isinstance(obj, dict) and n in obj:
            return obj[n]
        if not isinstance(obj, dict) and hasattr(obj, n):
            return getattr(obj, n)
    return default


# --------------------------------------------------------------------------- the name check

def _require_register(mod, reg: Path) -> None:
    """Raise Unavailable when the vault folder can be read and holds no register at all: `check` would then
    check against an empty register and call every name clean."""
    source = getattr(mod, "register_source", None)
    missing = getattr(mod, "MISSING", None)
    if source is None or missing is None:
        return
    try:
        kind, _ = source(reg)
    except Exception as exc:
        raise Unavailable(_reason(exc)) from None
    if kind == missing:
        raise Unavailable("no register found")


def name_hits(text: str, p: config.Paths | None = None, entry: bool = False) -> list[dict]:
    """`check.check_text` over `text` with the Workbench register. Raises Unavailable when it cannot run. `entry` is
    the check of a door that takes customer material in (`awb paste`, `awb material add`): an address, a host name and
    a web address are no hit there (DMZ 1); the prompt and the other hooks read every class.

    A check module without the remote path would call a text clean when the register cannot be read here; that
    case counts as unavailable too, and so does a readable vault folder without any register.
    """
    mod = _module("check")
    if mod is None or not hasattr(mod, "check_text"):
        raise Unavailable("the name check is not installed")
    p = p or config.paths()
    reg = p.register
    if not _readable(reg) and not hasattr(mod, "CheckUnavailable"):
        raise Unavailable("no readable register and no vault daemon")
    _require_register(mod, reg)
    hits = _with_rate_wait(mod, (lambda: mod.check_text(text, reg, entry=True)) if entry
                           else (lambda: mod.check_text(text, reg)))
    return [h for h in hits if isinstance(h, dict)]


def _secret_hits(text: str) -> list[dict]:
    """Hits of the gate's secret classes in `text` as {start, length, cls}; nothing when the gate is absent."""
    mod = _module("gate")
    detectors = getattr(mod, "DETECTORS", None) if mod is not None else None
    if not isinstance(detectors, dict):
        return []
    out: list[dict] = []
    for cls in SECRET_CLASSES:
        detect = detectors.get(cls)
        if detect is None:
            continue
        try:
            out.extend({"start": off, "length": 0, "cls": cls} for off in detect(text))
        except Exception:
            continue
    return out


def _has_override(text: str) -> bool:
    """A bidi override (LRO, RLO): a viewer renders what follows reversed."""
    return "\u202e" in text or "\u202d" in text


def _plain_text(path: Path) -> str | None:
    try:
        data = path.read_bytes()
    except OSError:
        return None
    if b"\x00" in data[:_SNIFF]:
        return None
    try:
        return data.decode("utf-8-sig")
    except UnicodeDecodeError:
        return None


def _loose_text(path: Path) -> str | None:
    """The text of a file with every byte that is no UTF-8 replaced; None when it cannot be read."""
    try:
        return path.read_bytes().decode("utf-8", "replace")
    except OSError:
        return None


def file_hits(path: Path, p: config.Paths | None = None) -> list[dict]:
    """`check.check_file` over a file with the Workbench register (it goes to the vault daemon when the register
    cannot be read here). Raises Unavailable, also for a check module without the remote path and no readable
    register."""
    mod = _module("check")
    if mod is None or not hasattr(mod, "check_file"):
        raise Unavailable("the name check is not installed")
    p = p or config.paths()
    if not _readable(p.register) and not hasattr(mod, "CheckUnavailable"):
        raise Unavailable("no readable register and no vault daemon")
    _require_register(mod, p.register)
    hits = _with_rate_wait(mod, lambda: mod.check_file(path, p.register))
    return [h for h in hits if isinstance(h, dict)]


def _lines(path: Path, hits: list[dict]) -> list[tuple[str, int]]:
    """(class, line) per hit. Positions are in the normalised text; they are mapped back to the original text
    of a plain text file. Line 0 stands for the file as a whole or a position outside its own text (a decoded
    block, an extracted part)."""
    text = _plain_text(path)
    mapper = None
    if text is not None:
        try:
            from awb import normalize

            norm = normalize.normalize(text)

            def mapper(start: int, length: int) -> int:
                if length <= 0 or not 0 <= start < len(norm.text):
                    return 0
                a, _ = normalize.original_span(norm, start, min(start + length, len(norm.text)))
                return text.count("\n", 0, a) + 1
        except Exception:
            mapper = None
    out: list[tuple[str, int]] = []
    for h in hits:
        start, length = h.get("start", 0), h.get("length", 0)
        line = 0
        if mapper is not None and isinstance(start, int) and isinstance(length, int):
            try:
                line = mapper(start, length)
            except Exception:
                line = 0
        out.append((str(h.get("cls", "unknown")), line))
    return out


def _describe(found: list[tuple[str, int]]) -> str:
    """"name on line 3, 7; url on line 9; path (whole file)": classes and line numbers only."""
    by_cls: dict[str, set[int]] = {}
    for cls, line in found:
        by_cls.setdefault(cls, set()).add(line)
    parts = []
    for cls in sorted(by_cls):
        lines = sorted(n for n in by_cls[cls] if n > 0)
        text = "%s on line %s" % (cls, ", ".join(str(n) for n in lines)) if lines else "%s (whole file)" % cls
        if lines and 0 in by_cls[cls]:
            text += " and in the file as a whole"
        parts.append(text)
    return "; ".join(parts)


# --------------------------------------------------------------------------- the project

def _session_folder(data: dict) -> str | None:
    cwd = data.get("cwd")
    if isinstance(cwd, str) and cwd:
        return cwd
    return os.environ.get("CLAUDE_PROJECT_DIR") or os.getcwd()


def _ask_project(root: Path | None) -> bool:
    """True when the owner granted the project of `root` the kind ask (awb/askkind.py): its hooks check secrets
    only. Read from the owner's grant or the key service, never from a file of the project; any doubt is False."""
    if root is None:
        return False
    try:
        from awb import askkind

        return askkind.is_ask(root)
    except Exception:
        return False


def _platform(root: Path | None) -> str:
    """hcs only for a project whose folder is an hcs- project code; every other folder is tcp. SCOPE.md is
    written by the session and cannot switch the vendor-name rule off."""
    from awb import codes

    return "tcp" if root is None else codes.project_platform(root)


def _is_deliverable(path: Path, root: Path | None) -> bool:
    """Under a folder named deliverables at any depth, whatever its case, also through a link: a SCOPE.md
    written inside deliverables/ does not take the folder out of the rule (the red team of 2026-09-27)."""
    parts = list(path.parent.parts)
    try:
        parts += Path(os.path.realpath(path)).parent.parts
    except (OSError, ValueError):
        pass
    return any(part.lower() == "deliverables" for part in parts)


# --------------------------------------------------------------------------- the hooks

def _beat(data: dict) -> None:
    """Move the heartbeat of this session's claim on its project; never fails a hook. The prompt, every write and
    the end of every turn move it: a turn that works alone for longer than sessions.LIVE_MINUTES (a build, a lab run
    of up to two hours) is still the project's holder, so a second session is told at its start (guard limit audit
    L-SES-1 of docs/limits.md; until 2026-12-06 only the prompt moved it)."""
    try:
        root = project_root(_session_folder(data))
        sid = data.get("session_id")
        if root is not None and isinstance(sid, str) and sid:
            from awb import sessions
            sessions.beat(config.paths(), root.name, sid)
    except Exception:
        pass


def _rules_text(data: dict) -> str | None:
    """The notice that the rules a running session loaded at its start changed (awb/rulesync.py), once."""
    try:
        from awb import projects, rulesync

        p, sid, root = config.paths(), data.get("session_id"), project_root(_session_folder(data))
        lines = [rulesync.notice(p, sid, root) or ""]
        lines += projects.held_note_notices(p, sid, root)
        from awb import winlab
        lines += winlab.window_warnings(p, sid, root)        # a lab window ends within the hour (Q-0009)
        return "\n".join(line for line in lines if line) or None
    except Exception:
        return None


def _kb_text(data: dict) -> str | None:
    """The facts of the knowledge base closest to a prompt that starts a new task (awb/kbfirst.py, task KF), once
    per task; never for the client's own events and never when the base cannot be read."""
    try:
        text = data.get("prompt")
        if not isinstance(text, str) or _prompt_kind(text) in ("agent", "ci"):
            return None
        root = project_root(_session_folder(data))
        from awb import kbfirst

        return kbfirst.block(config.paths(), data.get("session_id"), root, text, _platform(root))
    except Exception:
        return None


def is_notification(text) -> bool:
    """True for a prompt that is an interim agent or background task notification of the client: it starts with
    "<task-notification" or "[SYSTEM NOTIFICATION" or it carries "<side-sessions-event" (Q-0005)."""
    if not isinstance(text, str):
        return False
    return text.lstrip().startswith(NOTIFICATION_STARTS) or NOTIFICATION_MARK in text


def _rules_notice(data: dict, extra: str | None = None) -> None:
    """Tell a running session once that its rules changed; `extra` is a context line of its own (T8). The block of
    the knowledge base comes last, when the prompt starts a new task (KF). A notification gets `extra` alone and
    no note: the notes wait for the next prompt (Q-0005)."""
    _ux_event("prompt", data)
    if is_notification(data.get("prompt")):
        if extra:
            _emit(EVENTS["prompt"], extra)
        return
    texts = [t for t in (extra, _rules_text(data), _lean_kb(data, _kb_text(data)), _dev_requests(data),
                         _desk_requests(data), _handover_notice(data), _lessons_notice(data), _later_notice(data),
                         _unclear_notice(data), _docs_rework(data), _budget_notice(data),
                         _lean_context(data)) if t]
    said = "\n".join(texts)
    if said:
        # over the inline limit the knowledge block (a lead) goes last and a long list of notes is folded
        first = [_fold_notes(t) for t in texts if not _is_kb(t)]
        brief = "\n".join(first + [t for t in texts if _is_kb(t)])
        _emit(EVENTS["prompt"], said, root=project_root(_session_folder(data)), brief=brief)


def _lean_kb(data: dict, block: str | None) -> str | None:
    """The block of the knowledge base in lean mode (awb/contextlean.py): a fact line this session saw before is
    named by its id only. Without lean mode, and on any error, the block as it is."""
    if not block:
        return block
    try:
        from awb import contextlean

        return contextlean.fold_repeats(config.paths(), data.get("session_id"), block)
    except Exception:
        return block


def _lean_context(data: dict) -> str:
    """In lean mode the line that tells a session how large its context has grown, once per step; else ""."""
    try:
        from awb import contextlean

        return contextlean.context_line(config.paths(), data)
    except Exception:
        return ""


def _is_kb(text: str) -> bool:
    return text.startswith("Known from the knowledge base") or text.startswith("Learned in other projects")


def _fold_notes(text: str) -> str:
    """`text` with at most FOLD_KEEP lines of notes from development, the newest; one line counts the others."""
    from awb import devnote

    lines = text.splitlines()
    at = [i for i, line in enumerate(lines) if "note from development" in line]
    if len(at) <= FOLD_KEEP:
        return text
    drop, first = set(at[:-FOLD_KEEP]), at[-FOLD_KEEP]
    out = []
    for i, line in enumerate(lines):
        if i == first:
            out.append(FOLD_LINE % (len(drop), devnote.FOLDER, devnote.FOLDER))
        if i not in drop:
            out.append(line)
    return "\n".join(out)


def _dev_requests(data: dict) -> str:
    from awb import devask

    try:
        return "\n".join(devask.notices(config.paths(), _session_folder(data), data.get("session_id")))
    except (OSError, ValueError, devask.AskError):
        return ""


def _budget_notice(data: dict) -> str:
    """The daily browser reading of the model budget is due (awb/budget.py reading_notice): once per session and
    day from 09:00 Europe/Berlin, owner sessions in a repository checkout only."""
    from awb import budget

    return budget.reading_notice(_session_folder(data), data.get("session_id"))


def _docs_rework(data: dict) -> str:
    """The drafts of awb docs report the owner sent back from his console, told once to a session in the
    repository (awb/tcp/docsreview.py notices). The module lives in the platform package, which the core never
    imports: it is loaded by name (deploy.DYNAMIC) and a host without it tells nothing."""
    docsreview = _module("tcp.docsreview")
    if docsreview is None:
        return ""
    try:
        return "\n".join(docsreview.notices(_session_folder(data), data.get("session_id")))
    except Exception:
        return ""


def _desk_requests(data: dict) -> str:
    from awb import deskask, devask

    try:
        return "\n".join(deskask.notices(config.paths(), _session_folder(data), data.get("session_id")))
    except (OSError, ValueError, devask.AskError):
        return ""


def _handover_notice(data: dict, *, start: bool = False) -> str:
    from awb import handover

    try:
        folder = _session_folder(data)
        return handover.start_line(folder) if start else handover.compaction(
            folder, data.get("session_id"), prompt=True)
    except (OSError, ValueError, handover.HandoverError):
        return ""


def hook_pre_compact(data: dict) -> int:
    from awb import handover
    _ux_event("pre-compact", data)

    root = handover.repository_root(_session_folder(data))
    if root is None:
        return OK
    handover.compaction(root, data.get("session_id"))
    try:
        handover.write(root)
    except Exception:
        print("awb handover: sources or output unavailable or unsafe; previous hand-over kept", file=sys.stderr)
        return ERROR
    return OK


SOFT_CLASSES = ("url", "phone", "ip", "mac")
"""Structured data that a pasted block, a background agent's result or a CI event may carry (D-T8): terminal
output is full of addresses, resource names and times. A registered name, a mail, bank data, a register number,
a tax number and a secret still block; text he typed keeps the strict rule."""
_PASTE_RE = re.compile(r'<pasted_content(?P<attr>(?: id="[^"<>\n]{1,80}")?)>(?P<body>.*?)</pasted_content(?P=attr)>',
                       re.S)
"""A block the client marks as pasted: `<pasted_content id="X">...</pasted_content id="X">` or without the id.
Kept as the definition of a block; the hooks find the blocks with _paste_spans, which gives the same blocks in
linear time (the lazy body with a back reference took minutes on a prompt of many opening tags; a regular
expression is not stopped by the hook's alarm)."""
_PASTE_OPEN_RE = re.compile(r'<pasted_content(?P<attr>(?: id="[^"<>\n]{1,80}")?)>')
_PASTE_CLOSE_RE = re.compile(r'</pasted_content(?P<attr>(?: id="[^"<>\n]{1,80}")?)>')


def _paste_spans(text: str) -> list[tuple[int, int]]:
    """(start, end) of each block _PASTE_RE finds, left to right and without overlap, in linear time: every
    opening tag takes the first closing tag of the same id after it."""
    closes: dict[str, list[int]] = {}
    ends: dict[str, list[int]] = {}
    for m in _PASTE_CLOSE_RE.finditer(text):
        closes.setdefault(m.group("attr"), []).append(m.start())
        ends.setdefault(m.group("attr"), []).append(m.end())
    out: list[tuple[int, int]] = []
    pos = 0
    for m in _PASTE_OPEN_RE.finditer(text):
        if m.start() < pos:
            continue
        starts = closes.get(m.group("attr"))
        if not starts:
            continue
        i = bisect.bisect_left(starts, m.end())
        if i == len(starts):
            continue
        end = ends[m.group("attr")][i]
        out.append((m.start(), end))
        pos = end
    return out


def _without_pastes(text: str) -> str:
    """The text with every pasted block replaced by a line end (what _PASTE_RE.sub("\\n", text) gives)."""
    out, pos = [], 0
    for a, b in _paste_spans(text):
        out.append(text[pos:a])
        out.append("\n")
        pos = b
    out.append(text[pos:])
    return "".join(out)
_EVENT_RE = re.compile(r"\A\s*(?:<system-reminder>[^<]{0,400})?<(?P<tag>task-notification|ci-monitor-event)>"
                       r".*</(?P=tag)>\s*(?:</system-reminder>\s*)?\Z", re.S)
"""A whole prompt that is the client's own event: a finished background agent or a CI event. A prompt that
merely carries the tag in the middle is his prompt."""
_TASK_ID_RE = re.compile(r"<task-id>\s*([A-Za-z0-9_-]*\d[A-Za-z0-9_-]*)\s*</task-id>")
"""The agent id of a task notification; named in a message only in this shape (letters, digits, at least one
digit, up to 64 characters), so no word of the result is repeated."""


def _prompt_kind(text: str) -> str:
    """"agent" or "ci" for the client's events, "paste" for a prompt with a pasted block, else "typed"."""
    m = _EVENT_RE.match(text)
    if m:
        return "agent" if m.group("tag") == "task-notification" else "ci"
    return "paste" if _paste_spans(text) else "typed"


def _event_source(text: str, kind: str) -> str:
    """"the result of background agent ID", "the CI event": the agent id only when it has the shape of one."""
    if kind == "ci":
        return "the CI event"
    m = _TASK_ID_RE.search(text)
    if m and len(m.group(1)) <= 64:
        return "the result of background agent %s" % m.group(1)
    return "the result of a background agent"


def _entry_key_hits(text: str) -> list[str]:
    """The one content check of the prompt (DMZ 2): a private key block or a TCP access key pair (a key id next to its
    secret) typed or pasted would leave the host for the model. The classes found, "private-key" and "access-key".
    A check that cannot run finds nothing: it never refuses."""
    try:
        from awb import gate

        found = []
        if gate._PRIVATE_KEY_RE.search(text):
            found.append("private-key")
        # a pair written as ak=... sk=... or "access key: ..." reads the same once the separators are blanks
        if gate._detect_keypair(text) or gate._detect_keypair(re.sub(r"[=:]", " ", text)):
            found.append("access-key")
        return found
    except Exception:
        return []


BUCKET_LINE = ("awb: the prompt names %s by its real name. Write it as that token in every file, command and "
               "answer, never the name: the key service fills the real name in a call of this customer's project "
               "and writes the token in its answers and run logs.")
"""The context of a prompt that names a registered bucket (awb/handles.py): the client cannot change a prompt, so the
hook gives the session the token to write instead."""


def _bucket_line(text: str) -> str | None:
    """BUCKET_LINE with the tokens of the registered buckets the pasted blocks of the prompt name, None without one.
    DMZ 2 stays for typed text and the client's events: only a pasted block is read, so a typed prompt never asks the
    vault daemon. Never fails."""
    try:
        from awb import handles

        spans = _paste_spans(text) if _prompt_kind(text) == "paste" else []
        if not spans:
            return None
        _, tokens = handles.replace_text("\n".join(text[a:b] for a, b in spans))
    except Exception:
        return None
    if not tokens:
        return None
    return BUCKET_LINE % ", ".join(sorted(set(tokens)))


REPORT_PHRASE_RE = re.compile(r"(?:запиши|занеси|записать)\s+(?:это\s+|в\s+это\s+)?в\s+отч[её]т"
                              r"|\b(?:write|put|add|record)\s+(?:it|this)\s+(?:in|into|to)\s+the\s+report\b",
                              re.IGNORECASE)
"""His words for a side task to be counted as its own request item (awb ledger request)."""
REPORT_LINE = ("awb: he asks to record the side task just finished as its own request item. Run `awb ledger request "
               "--done \"task about X, Y, Z\" --tag TECH --start-words \"A FEW WORDS OF THE PROMPT THAT STARTED THE "
               "TASK\"` (or --started HH:MM): one item per task, never merged with this project's work or another "
               "request; this session is recorded as where it was done, start and end in German time; its time "
               "never counts for this project. A plain description: no code is needed and none is asked for; "
               "never a person or company name (write partner, colleague or customer). Tell him start, end and "
               "minutes in one line; he may correct them (`awb ledger fix-request --started HH:MM --ended HH:MM`).")
"""The context of a prompt that carries REPORT_PHRASE_RE."""


def report_line(text) -> str | None:
    """REPORT_LINE when the prompt he typed asks to write the side task to the report, else None."""
    if not isinstance(text, str) or _prompt_kind(text) in ("agent", "ci"):
        return None
    return REPORT_LINE if REPORT_PHRASE_RE.search(text) else None


def hook_prompt(data: dict) -> int:
    one = _one_answer()
    if not one:
        _beat(data)
    text = data.get("prompt")
    if not isinstance(text, str) or not text.strip():
        return OK
    if _sealed():
        refused = _prompt_receipt(data)
        if refused:
            print(refused, file=sys.stderr)
            return BLOCK
    found = _entry_key_hits(text)
    if not found and one:
        return OK                           # one answer of awb write translate: checked, no note
    if not found:
        extra = [t for t in (_bucket_line(text), report_line(text)) if t]
        _rules_notice(data, "\n".join(extra) or None)
        return OK
    kind = _prompt_kind(text)
    what = ", ".join(found)
    if kind in ("agent", "ci"):
        rerun = " Run the agent again without the key." if kind == "agent" else ""
        print("%s was not delivered: it carries a key (%s).%s" % (_event_source(text, kind), what, rerun),
              file=sys.stderr)
        return BLOCK
    print("the prompt carries a key (%s) that would leave this host for the model. Keep it in the vault or the "
          "password store and refer to it by name." % what, file=sys.stderr)
    return BLOCK


def _record_block(text: str, hits: list[dict], secrets: list[dict]) -> None:
    """Record the block for the learning of the name check (awb/fplearn.py): the strings go to the owner's side only
    (here when the register is read here, else through the vault daemon); never fails the hook."""
    try:
        from awb import check, fplearn

        extra: dict[str, int] = {}
        for h in secrets:
            extra[h["cls"]] = extra.get(h["cls"], 0) + 1
        fplearn.record("prompt", check.with_hidden_views(text), hits, extra)
    except Exception:
        pass


def _written_file(data: dict) -> Path | None:
    """The file a write tool targets. None when the input names no file. Raises ValueError for an input the
    hook cannot read (a tool input that is not an object, a path with a NUL byte): such a write is blocked."""
    tool_input = data.get("tool_input")
    if tool_input is None:
        return None
    if not isinstance(tool_input, dict):
        raise ValueError("tool input of an unexpected shape")
    raw = tool_input.get("file_path") or tool_input.get("notebook_path") or tool_input.get("path")
    if raw is None:
        return None
    if not isinstance(raw, str) or not raw or "\x00" in raw:
        raise ValueError("a path the hook cannot read")
    path = Path(os.path.expandvars(os.path.expanduser(raw)))
    if not path.is_absolute():
        base = data.get("cwd") if isinstance(data.get("cwd"), str) else os.getcwd()
        path = Path(base) / path
    return path


_PATH_KEYS = ("file_path", "notebook_path", "path")


def _written_targets(data: dict) -> list[Path]:
    """Every place a write tool may reach with its input, real paths, without repeats: each path field the input
    carries (a tool reads one of them, the hook cannot know which), each taken as written, with ~ expanded and with
    ~ and variables expanded (the tool expands no variable); each with its links resolved before and after a
    `..` is taken away in the text (a tool that normalises the path first goes where the second leads). Raises
    ValueError like _written_file."""
    tool_input = data.get("tool_input")
    if tool_input is None:
        return []
    if not isinstance(tool_input, dict):
        raise ValueError("tool input of an unexpected shape")
    base = data.get("cwd") if isinstance(data.get("cwd"), str) else os.getcwd()
    out: list[Path] = []
    for key in _PATH_KEYS:
        raw = tool_input.get(key)
        if raw is None or raw == "":
            continue
        if not isinstance(raw, str) or "\x00" in raw:
            raise ValueError("a path the hook cannot read")
        for text in (raw, os.path.expanduser(raw), os.path.expandvars(os.path.expanduser(raw))):
            path = Path(text)
            if not path.is_absolute():
                path = Path(base) / path
            for real in (os.path.realpath(path), os.path.realpath(os.path.normpath(path))):
                if Path(real) not in out:
                    out.append(Path(real))
    return out


def _shares_inode(target: Path, kb_root: Path) -> bool:
    """True when `target` is a hard link to a file of the knowledge base: realpath resolves symbolic links only,
    a hard link shares the inode (the security review of 2026-09-27, sec-session-1)."""
    try:
        st = os.stat(target)
    except OSError:
        return False
    if st.st_nlink < 2:
        return False
    for folder, _, files in os.walk(kb_root):
        for name in files:
            try:
                other = os.stat(os.path.join(folder, name))
            except OSError:
                continue
            if (other.st_dev, other.st_ino) == (st.st_dev, st.st_ino):
                return True
    return False


def hook_pre_write(data: dict) -> int:
    """A Write, Edit, MultiEdit or NotebookEdit into the knowledge base is refused before it happens. Relative
    paths are taken from the session folder, ~ and variables are expanded, links and hard links are followed,
    so none leads around the check; an input the hook cannot read is refused as well."""
    try:
        path = _written_file(data)
        if path is None:
            return OK
        kb_root = Path(os.path.realpath(config.paths().kb))
        targets = [Path(os.path.realpath(path))] + _written_targets(data)
    except ValueError:
        print("the hook could not read the path of this write; nothing passes unchecked", file=sys.stderr)
        return BLOCK
    if any(target == kb_root or kb_root in target.parents or _shares_inode(target, kb_root) for target in targets):
        print("the knowledge base takes facts only through `awb kb add`, `awb kb amend` and `awb kb retire`, "
              "which run every check. Write the fact with one of them instead of editing the file.", file=sys.stderr)
        return BLOCK
    return OK


def _writing_tells(path: Path, scope: str, mode: str = "doc") -> list[tuple[str, int, str]]:
    """Blocking tells of `writing.check_file` as (class, line, hint). Raises Unavailable."""
    mod = _module("writing")
    fn = getattr(mod, "check_file", None) if mod is not None else None
    if fn is None:
        raise Unavailable("the writing check is not installed")
    try:
        result = fn(path, mode=mode, scope=scope)
    except Exception as exc:
        raise Unavailable("%s in the writing check" % type(exc).__name__) from None
    tells = result[0] if isinstance(result, tuple) else result
    out = []
    for t in tells or []:
        if not _field(t, "blocking", default=False):
            continue
        line = _field(t, "line", default=0)
        hint = str(_field(t, "hint", default="") or "")
        if line == 0 and hint.startswith("file name:"):
            continue                    # task GT: the name of a file blocks nothing
        out.append((str(_field(t, "cls", default="unknown")), line if isinstance(line, int) else 0, hint))
    return out


def hook_post_write(data: dict, names: bool = True) -> int:
    """The written file: secrets, a bidi override, the size and, with `names` (every uid but the build user), the
    name check of the file and of its folders and the writing check of a deliverable."""
    if not _one_answer():
        _beat(data)
    try:
        path = _written_file(data)
    except ValueError:
        print("the hook could not read the path of this write; the written file is not checked and goes nowhere",
              file=sys.stderr)
        return BLOCK
    if path is None:
        return OK
    try:
        files = {t for t in _written_targets(data) if t.is_file()}
    except (ValueError, OSError):
        files = set()
    if path.is_file():
        files.add(Path(os.path.realpath(path)))
    if not files:
        return OK
    if len(files) > 1:
        # the path reads as more than one file (a variable, a ~ or a .. after a link): the hook cannot tell which
        # one the tool wrote, so none of them counts as checked
        print("the path of this write leads to %d different files; the written file is not checked and goes "
              "nowhere. Write it again with a plain absolute path." % len(files), file=sys.stderr)
        return BLOCK
    if not path.is_file() or Path(os.path.realpath(path)) not in files:
        path = next(iter(files))
    root = project_root(path.parent)
    if names and _ask_project(root):
        names = False                   # an ask project: secrets and overrides only (awb/askkind.py)
    deliverable = _is_deliverable(path, root)
    try:
        size = path.stat().st_size
    except OSError:
        size = 0
    limit = MAX_DELIVERABLE_BYTES if deliverable else MAX_WRITE_BYTES
    if size > limit:
        print("the written file is %d MB, over the %d MB the write-time check reads: it is not checked and goes "
              "nowhere. Split it, or run `awb check` on it yourself before it leaves the project."
              % (size // (1024 * 1024), limit // (1024 * 1024)), file=sys.stderr)
        return BLOCK
    problems: list[str] = []
    warnings: list[str] = []
    inside = root is not None           # DMZ 2: a file written inside a project runs no secret and no name check
    text = _plain_text(path)
    if text is None and not _binary_file(path):
        # a text file with one byte that is no UTF-8 is still text: its overrides (and, outside a project, its
        # secrets) are looked for in what decodes (it is never rewritten), so a stray byte does not take the file
        # past the check
        text = _loose_text(path)
    if text is not None:
        secrets = [] if inside else _secret_hits(text)
        if secrets:
            problems.append("the written file carries a secret (%s). A session never holds a live secret: keep it "
                            "in the vault or the password store and refer to it by name." % _counts(secrets))
        if _has_override(text):
            problems.append("the written file carries a bidi override (U+202D or U+202E), which a viewer renders "
                            "reversed. Take it out.")
    if not names:
        if problems:
            print("\n".join(problems), file=sys.stderr)
            return BLOCK
        return OK
    if not inside:
        try:
            hits = file_hits(path)
        except Unavailable as exc:
            # the file is written (the tool ran), but it must not count as checked: exit 2 puts this in front of the
            # session as an error it has to act on, not as a note
            if exc.rate:
                problems.append("the written file is not checked: the name check did not run (%s). Keep every name "
                                "out of it and run `awb check` on it when the check is back; until then it goes "
                                "nowhere." % exc)
            else:
                problems.append("the written file is not checked: %s: %s, then run `awb check` on it. Keep every "
                                "name out of it; until then it goes nowhere." % (exc.locked(), UNLOCK_HINT))
            hits = []
        if hits:
            problems.append("the written file carries %d hits of the name check: %s. Replace them with codes "
                            "(awb check FILE shows the positions)." % (len(hits), _describe(_lines(path, hits))))
    if inside and text is not None and path == Path(os.path.realpath(root / "STATE.md")):
        from awb import status as _status

        # the Status: and Next: lines go into the console, the owner mail and the codes file (F1, 2026-12-22)
        rec = _status.lines(text)
        named = _status.resource_names(rec.summary, rec.next)
        if named:
            problems.append("STATE.md: %s." % named)
    if deliverable:
        try:
            tells = _writing_tells(path, _platform(root))
        except Unavailable as exc:
            warnings.append("the writing check did not run (%s)" % exc)
            tells = []
        if tells:
            listed = "; ".join("%s line %d%s" % (cls, line, " (%s)" % hint if hint else "")
                               for cls, line, hint in tells)
            problems.append("the deliverable breaks %d writing rules: %s." % (len(tells), listed))
    if problems:
        print("\n".join(problems), file=sys.stderr)
        return BLOCK
    if warnings:
        text = "Warning from the Workbench: %s. Check the file again when the check is back." % "; ".join(warnings)
        _emit(EVENTS["post-write"], text, "awb: %s" % "; ".join(warnings))
    return OK


def _binary_file(path: Path) -> bool:
    """A file the shortening never rewrites (task T7): a PDF, an image, an archive or an office file stays byte for
    byte even when its bytes decode as UTF-8 (a PDF of ASCII85 or hex streams)."""
    from awb import putcopy

    try:
        with open(path, "rb") as fh:
            head = fh.read(_SNIFF)
    except OSError:
        return True
    return putcopy.is_binary(path.name, head)


def _git_lines(root: Path, *args: str) -> list[str] | None:
    try:
        r = subprocess.run(["git", "-C", str(root), *args], capture_output=True, text=True, timeout=20,
                           stdin=subprocess.DEVNULL)
    except (OSError, subprocess.SubprocessError):
        return None
    return r.stdout.splitlines() if r.returncode == 0 else None


DRAFT_OUTCOME = "drafted at session end from the commits; correct it with awb ledger add when needed"
_TOOL_ENTRY = r"^(?:(?:Started|Closed|Parked|Unparked|Switched|Deleted) (?:tcp|hcs)-|material added: " \
              r"|closed owner items |%s: \d+ commit\(s\): )"
"""Ledger entries the tooling writes itself (spawn, close, park, material, the open sweep, this draft): never
an entry by hand that covers commits. %s is the project code pattern of awb.codes."""


def _hand_entries(p: config.Paths, code: str, since: str) -> int:
    """The number of entries of the project from `since` on that a session or he wrote by hand (awb ledger add),
    not the tooling. -1 when the ledger cannot be read: then no commit counts as covered."""
    from awb import codes, ledger
    tool = re.compile(_TOOL_ENTRY % codes.PROJECT)
    try:
        rows = ledger.load(p, start=since)
    except (ledger.LedgerError, ValueError):
        return -1
    return sum(1 for e in rows if e.project == code and e.outcome != DRAFT_OUTCOME
               and not tool.match(e.done))


def _read_refused(path: Path) -> dict:
    """The note of a refused draft: {"head", "hand", "since"}; an old note holds the head alone."""
    try:
        text = path.read_text(encoding="utf-8").strip()
    except OSError:
        return {}
    try:
        obj = json.loads(text)
    except ValueError:
        return {"head": text} if text else {}
    return obj if isinstance(obj, dict) else {}


def draft_ledger(p: config.Paths, root: Path, now: datetime.datetime | None = None) -> bool:
    """T-41: a ledger entry drafted from the commits of the project since the last draft, at most every
    DRAFT_HOURS. Commit subjects go in as written (DMZ 2: no masking and no text screen).
    True when written. The marker moves only after the entry is in:
    a draft the ledger refuses raises ledger.Refused, is noted in <code>.refused beside the marker and is tried
    again with the next commit. Entries by hand (awb ledger add) of the project written after the last draft or
    after the refusal cover the commits up to then: those commits are not drafted again."""
    from awb import ledger, projects
    now = now or datetime.datetime.now(datetime.timezone.utc)
    code = root.name
    head = _git_lines(root, "rev-parse", "HEAD")
    if not head:
        return False
    marker = p.ledger / ".drafts" / (code + ".json")
    try:
        state = json.loads(marker.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        state = {}
    if not isinstance(state, dict):
        state = {}
    if state.get("head") == head[0]:
        return False
    try:
        if now - datetime.datetime.fromisoformat(state["at"]) < datetime.timedelta(hours=DRAFT_HOURS):
            return False
    except (KeyError, TypeError, ValueError):
        pass
    refused = marker.with_suffix(".refused")
    note = _read_refused(refused)
    if note.get("head") == head[0] and not _covered(p, code, note):
        return False                        # this draft was refused and said once; the next commit tries again
    base = state.get("head")
    if note.get("head") and _covered(p, code, note):
        base = note["head"]                 # the refused commits got entries by hand
    elif base and _covered(p, code, state):
        base = head[0]                      # entries by hand since the last draft cover every commit up to now
    # a bare date means "since this time of day" to git: the first draft starts at midnight UTC of the day
    span = (["%s..HEAD" % base] if base else ["--since=%s 00:00:00 +0000" % now.date().isoformat()])
    subjects = [] if base == head[0] else \
        [s for s in (_git_lines(root, "log", "--format=%s", *span) or []) if not s.startswith("Spawn tcp-")]
    if not base and subjects and _covered(p, code, {"hand": 0, "since": now.date().isoformat()}):
        subjects = []                       # the first draft of the day: entries by hand of today cover it
    today = now.date().isoformat()
    written = False
    if subjects:
        row = next((r for r in projects.load(p) if r.code == code), None)
        done = "%s: %d commit(s): %s" % (code, len(subjects), "; ".join(reversed(subjects)))
        try:
            # the ledger keeps no text screen (DMZ 4); the writer is called as ledger.add calls it
            entry = ledger.make_entry(
                kind="other", done=done[:ledger.MAX_TEXT], project=code,
                customer=None if row is None or row.customer == projects.NO_CUSTOMER else row.customer,
                outcome=DRAFT_OUTCOME, known_tags=ledger.load_tags())
            ledger.append_line(ledger.week_file(p, entry.date), entry.as_dict())
        except ledger.Refused:
            marker.parent.mkdir(parents=True, exist_ok=True)
            refused.write_text(json.dumps({"head": head[0], "since": today,
                                           "hand": max(_hand_entries(p, code, today), 0)}) + "\n",
                               encoding="utf-8")
            raise
        written = True
    marker.parent.mkdir(parents=True, exist_ok=True)
    marker.write_text(json.dumps({"head": head[0], "at": now.isoformat(), "since": today,
                                  "hand": max(_hand_entries(p, code, today), 0)}) + "\n", encoding="utf-8")
    try:
        refused.unlink()
    except OSError:
        pass
    return written


def _covered(p: config.Paths, code: str, note: dict) -> bool:
    """Whether entries by hand of the project were added since `note` was written (its "hand" count of entries
    from its "since" day on). A note without the count covers nothing."""
    since, before = note.get("since"), note.get("hand")
    if not isinstance(since, str) or not isinstance(before, int) or isinstance(before, bool):
        return False
    return _hand_entries(p, code, since) > before


def _quietly(fn, *args) -> None:
    try:
        fn(*args)
    except Exception:
        pass


def _ux_event(hook: str, data, cls: str | None = None, text=None) -> None:
    """Q-0024: one counted line in <shared>/ux/events.tsv (awb/ux.py), never a word of the prompt, no vault call;
    never fails the hook."""
    try:
        from awb import ux
        ux.hook_event(hook, data, cls, text)
    except Exception:
        pass


# --------------------------------------------------------------------------- the draft gate of the stop hook

TRANSCRIPT_TAIL = 4_000_000
"""Bytes of the end of the transcript the draft gate reads: the current turn lies at the end."""
WRITE_TOOLS = ("Write", "Edit", "MultiEdit", "NotebookEdit")
DRAFT_SKIP_DIRS = frozenset(("input", "evidence", "reviews", "history", ".git", "in", "out"))
"""Folders of a project that never hold his drafts: intake material (a customer's mail is no draft), proof and
review records."""
DRAFT_SUFFIXES = (".md", ".txt", ".eml", ".html", ".htm", ".docx", ".odt", ".rtf")
DRAFT_SCAN_LIMIT = 2000
_DRAFT_PATH_RE = re.compile(r"[\w./~@+-]*[\w-]+\.(?:md|txt|eml|html?|docx|odt|rtf)(?![\w])", re.IGNORECASE)
_DRAFT_TOKEN_RE = re.compile(r"[\w./~@+-]+")
_DRAFT_END_RE = re.compile(r"(?<=[\w-])\.(?:md|txt|eml|html?|docx|odt|rtf)(?![\w])", re.IGNORECASE)
_MAIL_NAME_RE = re.compile(r"(?i)(?:^|[^a-z])e?-?mails?(?:[^a-z]|$)|\.eml$")
_INLINE_MAIL_RE = re.compile(
    r"(?im)^[ \t>*_]*(?:subject|betreff)[ \t*_]*:|^[ \t>*_]*(?:best|kind|warm|many thanks and)[ \t]+regards\b"
    r"|^[ \t>*_]*(?:viele|beste|freundliche|herzliche)[ \t]+gr(?:\u00fc|ue)(?:\u00df|ss)e\b"
    r"|^[ \t>*_]*mit[ \t]+freundlichen[ \t]+gr(?:\u00fc|ue)(?:\u00df|ss)en\b")
_BASH_CHANGES_RE = re.compile(r"(?:>|\bsed\b[^|;&]*\s-i|\btee\b|\bmv\b|\bcp\b|\bperl\b|\bpython|\btruncate\b"
                              r"|write\s+translate|\bpatch\b|\bpandoc\b)")
_CLEAN_RE = re.compile(r"(?m)^result: 0 blocking\b")
_WRITE_OUT_RE = re.compile(r"\bwrite\s+out\b")
_QUIET_RE = re.compile(r"\d?>&\d|(?:&|\d)?>\s*/dev/null(?![\w./-])")
"""Redirections that change no file, left out of an `awb write out` command before it is read for a change."""


class _Turn:
    """What the current turn of a session did: the reply text, the files written by a tool or changed by a shell
    command (with their position) and the `awb write check` runs with their result."""

    def __init__(self):
        self.reply: list[str] = []
        self.writes: list[tuple[int, str]] = []        # (position, path as written)
        self.shell: list[tuple[int, str, str]] = []     # (position, command, tool_use_id)
        self.results: dict[str, tuple[bool, str]] = {}  # tool_use_id -> (is_error, text)
        self.asked: list[tuple[str, str]] = []         # (tool_use_id, question) of the question dialog
        self.answered = False                          # the last block of the session is text, not a tool call


def _blocks(entry: dict) -> list:
    """The content blocks of a transcript entry; nothing for an entry of another shape (a message that is no
    object), which the client may write and which must not take the draft gate down."""
    message = entry.get("message")
    content = message.get("content") if isinstance(message, dict) else None
    if isinstance(content, str):
        return [{"type": "text", "text": content}]
    return content if isinstance(content, list) else []


def _is_prompt(entry: dict) -> bool:
    """A message he typed: a user entry of the main thread with text and without a tool result."""
    if entry.get("type") != "user" or entry.get("isSidechain") or entry.get("isMeta"):
        return False
    blocks = _blocks(entry)
    return bool(blocks) and not any(isinstance(b, dict) and b.get("type") == "tool_result" for b in blocks)


def _result_text(block: dict) -> str:
    c = block.get("content")
    if isinstance(c, str):
        return c
    if isinstance(c, list):
        return "\n".join(x["text"] for x in c if isinstance(x, dict) and isinstance(x.get("text"), str))
    return ""


def read_turn(transcript) -> _Turn:
    """The current turn of a transcript (JSON lines): everything after his last message. Raises OSError when the
    transcript cannot be read."""
    with open(transcript, "rb") as f:
        f.seek(0, 2)
        size = f.tell()
        f.seek(max(0, size - TRANSCRIPT_TAIL))
        tail = f.read().decode("utf-8", "replace")
    entries = []
    for line in tail.splitlines():
        try:
            obj = json.loads(line)
        except ValueError:
            continue
        if isinstance(obj, dict) and not obj.get("isSidechain"):
            entries.append(obj)
    start = max((i for i, e in enumerate(entries) if _is_prompt(e)), default=-1)
    from awb import chatquestions
    turn = _Turn()
    for pos, e in enumerate(entries[start + 1:]):
        for b in _blocks(e):
            if not isinstance(b, dict):
                continue
            if e.get("type") == "assistant" and b.get("type") == "text":
                turn.reply.append(str(b.get("text", "")))
                turn.answered = turn.answered or bool(turn.reply[-1].strip())
            elif e.get("type") == "assistant" and b.get("type") == "tool_use":
                turn.answered = False
                turn.asked += chatquestions.asked([b])
                args = b.get("input") if isinstance(b.get("input"), dict) else {}
                if b.get("name") in WRITE_TOOLS:
                    target = args.get("file_path") or args.get("notebook_path")
                    if isinstance(target, str):
                        turn.writes.append((pos, target))
                elif b.get("name") == "Bash" and isinstance(args.get("command"), str):
                    turn.shell.append((pos, args["command"], str(b.get("id", ""))))
            elif b.get("type") == "tool_result":
                turn.results[str(b.get("tool_use_id", ""))] = (bool(b.get("is_error")), _result_text(b))
    return turn


def turn_prompt(transcript) -> str | None:
    """The text of the user entry that started the current turn: the last user entry of the main thread with
    text and without a tool result (a notification of the client included, which may be a meta entry). None when
    the transcript is missing or cannot be read."""
    if not isinstance(transcript, str) or not transcript:
        return None
    try:
        with open(transcript, "rb") as f:
            f.seek(0, 2)
            size = f.tell()
            f.seek(max(0, size - TRANSCRIPT_TAIL))
            tail = f.read().decode("utf-8", "replace")
    except OSError:
        return None
    found = None
    for line in tail.splitlines():
        try:
            obj = json.loads(line)
        except ValueError:
            continue
        if not isinstance(obj, dict) or obj.get("type") != "user" or obj.get("isSidechain"):
            continue
        blocks = _blocks(obj)
        if any(isinstance(b, dict) and b.get("type") == "tool_result" for b in blocks):
            continue
        text = "\n".join(str(b.get("text", "")) for b in blocks if isinstance(b, dict) and b.get("type") == "text")
        if text.strip():
            found = text
    return found


def _is_mail_draft(rel: Path) -> bool:
    return any(_MAIL_NAME_RE.search(part) for part in rel.parts)


def _draft_files(root: Path) -> dict[str, Path]:
    """The drafts of a project by their path relative to it: every file under deliverables/ and every mail draft
    (a name with mail in it or a .eml file) outside the folders of DRAFT_SKIP_DIRS."""
    out: dict[str, Path] = {}
    n = 0
    for dirpath, dirnames, filenames in os.walk(root):
        here = Path(dirpath)
        rel_dir = here.relative_to(root)
        dirnames[:] = [d for d in dirnames if not (rel_dir == Path(".") and d in DRAFT_SKIP_DIRS)
                       and not d.startswith(".")]
        under = any(part.lower() == "deliverables" for part in rel_dir.parts)
        for name in filenames:
            n += 1
            if n > DRAFT_SCAN_LIMIT:
                return out
            rel = rel_dir / name
            if not name.lower().endswith(DRAFT_SUFFIXES):
                continue
            if under or _is_mail_draft(rel):
                out[rel.as_posix()] = here / name
    return out


def _draft_paths(text: str) -> list[str]:
    """The strings _DRAFT_PATH_RE finds in `text`, in linear time. A match lies inside one run of path characters
    and runs from its start to the last file suffix in it, so each run gives at most one; the regular expression
    itself took seconds on a run of a few thousand letters (a key, a hash, base64), past the hook's budget."""
    out = []
    for tok in _DRAFT_TOKEN_RE.finditer(text):
        last = None
        for last in _DRAFT_END_RE.finditer(tok.group(0)):
            pass
        if last is not None:
            out.append(tok.group(0)[:last.end()])
    return out


def _named_in(text: str, rel: str, root: Path) -> bool:
    name = rel.rsplit("/", 1)[-1]
    for raw in _draft_paths(text):
        found = raw.strip("./") if not raw.startswith("/") else raw
        if found == rel or found.endswith("/" + rel) or found == name:
            return True
        if found.startswith("/"):
            try:
                if Path(found).resolve() == (root / rel).resolve():
                    return True
            except (OSError, ValueError):
                pass
    return False


def _touched(turn: _Turn, rel: str, path: Path) -> int:
    """The position of the last change of a draft in this turn, -1 when the turn did not change it."""
    last = -1
    name = rel.rsplit("/", 1)[-1]
    for pos, target in turn.writes:
        try:
            same = Path(target).resolve() == path.resolve() or target.endswith("/" + rel) or target == rel
        except (OSError, ValueError):
            same = False
        if same:
            last = max(last, pos)
    for pos, cmd, _ in turn.shell:
        said = _QUIET_RE.sub("", cmd) if _WRITE_OUT_RE.search(cmd) else cmd
        if name in cmd and _BASH_CHANGES_RE.search(said) and "write check" not in cmd:
            last = max(last, pos)
    return last


def _checked_clean(turn: _Turn, rel: str, after: int, mode: str) -> bool:
    """An `awb write check` of the draft in this turn after its last change, in its mode, with a clean result. An
    `awb write out` runs the same check and counts when its answer names this very file as its master or source."""
    name = rel.rsplit("/", 1)[-1]
    for pos, cmd, tid in turn.shell:
        checked = "write check" in cmd
        if pos <= after or not (checked or _WRITE_OUT_RE.search(cmd)) or name not in cmd:
            continue
        if mode == "mail" and not re.search(r"--mode[ =]mail\b", cmd):
            continue
        is_error, text = turn.results.get(tid, (True, ""))
        if not is_error and _CLEAN_RE.search(text) and (
                checked or re.search(r"(?m)^(?:master|source): %s$" % re.escape(rel), text)):
            return True
    return False


def draft_gate(data: dict, root: Path) -> list[str]:
    """The lines that hold a reply which shows him a draft before `awb write check` of that file ran clean in the
    same turn. A draft is a file under deliverables/ or a mail draft that the reply names; a mail written into the
    reply itself is checked here (`_reply_mail_tells`) and goes into a file first only when it cannot be cut out. A
    draft in Russian is exempt (his reading copy). Fails closed: a transcript it cannot read, a writing check that is
    missing or fails hold the reply too."""
    transcript = data.get("transcript_path")
    if not isinstance(transcript, str) or not transcript:
        return []
    try:
        turn = read_turn(transcript)
    except OSError:
        return ["the stop hook could not read this session's transcript, so a draft in this reply may be unchecked: "
                "run awb write check on every draft you show"]
    reply = "\n".join(turn.reply)
    if not reply.strip():
        return []
    mod = _module("writing")
    lang = getattr(mod, "language_of", None) if mod is not None else None
    lines: list[str] = []
    shown_mail = False
    drafts = _draft_files(root)
    for rel, path in sorted(drafts.items()):
        if not _named_in(reply, rel, root):
            continue
        mode = "mail" if _is_mail_draft(Path(rel)) else "doc"
        shown = rel
        if mod is None or lang is None:
            lines.append("%s is shown unchecked: the writing check is not installed" % shown)
            continue
        try:
            text = mod.read_text(path)
        except getattr(mod, "WritingError", Exception):
            continue                                  # an image or a file without text is no draft to read
        except OSError:
            lines.append("%s is shown unchecked: it cannot be read" % shown)
            continue
        if lang(text) == "ru":
            continue
        shown_mail = shown_mail or mode == "mail"
        try:
            tells = _writing_tells(path, _platform(root), mode)
        except Unavailable:
            lines.append("%s is shown unchecked: the writing check failed on it" % shown)
            continue
        changed = _touched(turn, rel, path)
        if tells or (changed >= 0 and not _checked_clean(turn, rel, changed, mode)):
            lines.append("show %s only after `awb write check %s%s` ran clean in this turn"
                         % (shown, shown, " --mode mail" if mode == "mail" else ""))
    if not shown_mail and _INLINE_MAIL_RE.search(reply):
        held = _reply_mail_tells(mod, turn.reply, _platform(root))
        if held:
            lines.append("the mail draft in the reply has %d blocking tell%s: repair exactly these and give the whole "
                         "corrected answer once, no file is needed\n%s"
                         % (len(held), "" if len(held) == 1 else "s", "\n".join(held)))
        elif held is None and (lang is None or lang(_INLINE_MAIL_RE.sub("", reply)) != "ru"):
            lines.append("a mail draft in the reply: write it into a file in the project and show it after "
                         "`awb write check FILE --mode mail` ran clean")
    return lines


def _reply_mail_tells(mod, reply: list[str], scope: str) -> list[str] | None:
    """The blocking tells of the mail drafts in the texts of a reply, by the check of `awb write check --mode mail` on
    each draft (awb/replymail.py), [] when all are clean. A tell names the line of the draft and its first words. None
    when a draft cannot be cut out or the check cannot run: then the draft goes through a file. A draft in Russian is
    exempt."""
    try:
        from awb import replymail
        found: list[str] = []
        seen: set[str] = set()                          # the drafts read, a Russian one too
        for text in reply:
            drafts = replymail.drafts(text)
            if drafts is None:
                return None
            for _, draft in drafts:
                known = draft in seen
                seen.add(draft)
                if known or mod.language_of(draft) == "ru":
                    continue
                rows = draft.split("\n")
                for t in mod.check_text(draft, mode="mail", scope=scope)[0]:
                    if t.blocking:
                        said = " ".join(rows[t.line - 1].split()[:8]) if 0 < t.line <= len(rows) else ""
                        found.append("%s  line %d (%s)  %s" % (t.cls, t.line, said, t.hint))
        return found if seen else None
    except Exception:
        return None


NEXT_STEP_PHRASES = ("следующее по плану", "следующим возьму", "теперь чиню", "теперь беру", "начинаю с",
                     "жду её проверку", "жду проверку", "next i", "next:", "i will now", "waiting for the check",
                     "следующие задачи", "дальше беру", "займусь ими", "потом запущу", "начну разбор")
"""B-099: what a development reply says when it ends on the session's own next step (whole words, case ignored).
The last five are from the replies before the nudges of 2026-11-27 (item 2 of the UX review of 2026-11-28)."""
WAIT_RE = re.compile(r"как\s+только\b[^.!?\n]*\bзаконч|когда\b[^.!?\n]*\bзаконч|как\s+законч|пока\s+ид[её]т"
                     r"|\bonce\b[^.!?\n]*\b(?:ends|finishes|is done)\b|\bwhen\b[^.!?\n]*\bfinish|\bwhile\b[^.!?\n]*\bruns\b",
                     re.IGNORECASE)
"""A reply that waits for running work: "как только ... закончится", "когда ... закончат", "как закончится",
"пока идёт" (the replies before the nudges of 2026-11-27) and their English forms."""
WAIT_KINDS = ("task", "check", "deploy")
"""The kinds of `events.running_now` that are a development session's own work."""
WAIT_LINE = ("you wait on your own running work (%s): wait for it in the background (awb build wait ID) so the app "
             "wakes you, then go on; do not end the turn on it")
HOUSEKEEPING_RE = re.compile(r"архив|прибрать|почистить|\barchive|\bclean\s?up\b|\btidy\b", re.IGNORECASE)
HOUSEKEEPING_LINE = ("a yes or no question about housekeeping does not end the turn: leave things as they are, go on "
                     "with the work and ask it in your final report")
NEXT_STEP_LINE = ("you named your next step: do it now; to wait on a build task or check run awb build wait ID in "
                  "the background so the app wakes you; end the turn only on a step that is his")
_NEXT_STEP_RE = re.compile(
    r"(?<!\w)(?:%s)(?!\w)" % "|".join(r"\s+".join(re.escape(w) for w in p.split()) for p in NEXT_STEP_PHRASES),
    re.IGNORECASE)
_HIS_STEPS_RE = re.compile(r"(?:твои шаги|your steps)\s*:\**(.*)$", re.IGNORECASE)
_HIS_STEPS_LINE_RE = re.compile(r"^[ \t>*_#-]*(?:твои шаги|your steps)\s*:", re.IGNORECASE)


def _names_his_step(text: str) -> bool:
    """True when a line "Твои шаги:" or "Your steps:" of the text carries anything but "нет" or "none", after the colon
    (the line may start earlier) or in the lines under it up to a blank line."""
    lines = text.splitlines()
    for i, line in enumerate(lines):
        m = _HIS_STEPS_RE.search(line)
        if not m:
            continue
        rest = [m.group(1)]
        for nxt in lines[i + 1:]:
            if not nxt.strip():
                break
            rest.append(nxt)
        said = " ".join(rest).strip(" \t*_.!`")
        if said and said.lower() not in ("нет", "none"):
            return True
    return False


def _ends_on_own_step(transcript) -> bool:
    """B-099: the last reply of the turn ends on a step of the session's own and names none for him. False when the
    transcript cannot be read."""
    if not isinstance(transcript, str) or not transcript:
        return False
    try:
        turn = read_turn(transcript)
    except OSError:
        return False
    reply = next((r for r in reversed(turn.reply) if r.strip()), "")
    if _names_his_step(reply):
        return False
    paragraphs = _paragraphs(reply)
    return bool(paragraphs) and bool(_NEXT_STEP_RE.search(paragraphs[-1]))


def _paragraphs(reply: str) -> list[str]:
    """The paragraphs of a reply without its line "Твои шаги:" or "Your steps:"."""
    body = "\n".join(l for l in reply.splitlines() if not _HIS_STEPS_LINE_RE.match(l))
    return [q for q in re.split(r"\n\s*\n", body) if q.strip()]


def _dev_running() -> list[str]:
    """The running items that are a development session's own work (WAIT_KINDS of the events file): "check C-301"."""
    from awb import events

    return ["%s %s" % (events.KIND_SHOWN[i["kind"]], i["id"]) for i in events.running_now(events.read())
            if i["kind"] in WAIT_KINDS]


def _dev_hold_line(transcript) -> str | None:
    """The line that holds the stop of a development session, None for a reply that may end the turn. B-099: the
    last paragraph names the session's own next step and the reply names no step of his. Item 2 of the UX review of
    2026-11-28: the reply says it waits for running work (WAIT_RE) while an item of its own runs (`_dev_running`),
    also when it names a step of his for later; the last paragraph ends on a yes or no question about housekeeping
    (an archive, a clean-up)."""
    if _ends_on_own_step(transcript):
        return NEXT_STEP_LINE
    if not isinstance(transcript, str) or not transcript:
        return None
    try:
        turn = read_turn(transcript)
    except OSError:
        return None
    reply = next((r for r in reversed(turn.reply) if r.strip()), "")
    paragraphs = _paragraphs(reply)
    if not paragraphs:
        return None
    if WAIT_RE.search(reply):
        try:
            running = _dev_running()
        except Exception:
            running = []
        if running:
            return WAIT_LINE % ", ".join(running[:3])
    last = paragraphs[-1].strip()
    question = re.split(r"(?<=[.!?])\s+", last)[-1]
    if question.endswith("?") and HOUSEKEEPING_RE.search(question):
        return HOUSEKEEPING_LINE
    return None


def _dev_next_step(data: dict) -> int:
    """B-099: a development session (a checkout of this repository) does not end a turn on its own next step, on a
    wait for its own running work or on a housekeeping question (`_dev_hold_line`)."""
    try:
        from awb import ux
        if ux.session_kind(_session_folder(data))[0] != "development":
            return OK
        line = _dev_hold_line(data.get("transcript_path"))
        if not line:
            return OK
    except Exception:
        return OK
    _ux_event("stop", data, "held-note", ["next-step"])
    print(line, file=sys.stderr)
    return BLOCK


def _answer_given(data: dict) -> bool:
    """The turn ends with a finished answer: text after the last tool call. False when that cannot be read."""
    said = data.get("last_assistant_message")
    if isinstance(said, str) and said.strip():
        return True
    transcript = data.get("transcript_path")
    if not isinstance(transcript, str) or not transcript:
        return False
    try:
        return read_turn(transcript).answered
    except OSError:
        return False


def hook_stop(data: dict) -> int:
    if _one_answer():
        return OK
    _beat(data)
    if data.get("stop_hook_active"):
        return OK
    root = project_root(_session_folder(data))
    from awb import english, questions
    _quietly(english.capture, config.paths(), data.get("transcript_path"))
    _quietly(questions.capture, config.paths(), data.get("transcript_path"), root)
    _quietly(questions.record_refusals, config.paths(), root, refusals)
    if root is None:
        return _dev_next_step(data)
    # Q-0005: a turn that answers a notification gets no note; the notes and their once-marks wait for the next stop
    notified = is_notification(turn_prompt(data.get("transcript_path")))
    draft_msg = None
    try:
        if not notified:
            draft_ledger(config.paths(), root)
    except Exception as exc:
        from awb import ledger
        if isinstance(exc, ledger.Refused):
            # the refusal names the field and the counts, never a value
            draft_msg = ("the ledger refused the draft of this session's commits (%s): add one entry for them "
                         "yourself with awb ledger add --project %s, in plain words without links, host names or "
                         "file names; the stop hook then counts these commits as covered and does not draft them "
                         "again" % (exc, root.name))
    try:
        from awb import projects
        projects.mail_owner_commands(config.paths(), root)
    except Exception:
        pass                                # a mail that fails is tried at the next stop
    harvest_msg = None
    try:
        from awb import harvest
        harvest_msg = None if notified else harvest.due(config.paths(), data.get("transcript_path"), data.get("session_id"))
    except Exception:
        harvest_msg = None
    contrib_msg = None
    try:
        from awb import packages
        contrib_msg = None if notified else packages.due(config.paths(), root, data.get("transcript_path"), data.get("session_id"))
    except Exception:
        contrib_msg = None
    # a side session (.side/NAME, branch side/NAME) leaves STATE.md and OPEN.md to the main session (tcp-6edq)
    try:
        from awb import side
        sidetree = side.is_side_worktree(root)
    except Exception:
        sidetree = False
    late_msg = None
    try:
        from awb import status as _status
        late_msg = None if notified or sidetree else _status.reminder(root)
    except Exception:
        late_msg = None
    ask = _ask_project(root)
    if ask:
        # an ask project (awb/askkind.py): short answers in the chat, no drafts and no state upkeep to hold for
        late_msg = None
    try:
        draft_lines = [] if ask else draft_gate(data, root)
    except Exception as exc:
        # fail closed: a gate that breaks holds the reply once (stop_hook_active lets the next stop through)
        draft_lines = ["the draft check of the stop hook failed (%s): run awb write check on every draft you show"
                       % type(exc).__name__]
    drafts_msg = "\n".join(draft_lines) if draft_lines else None
    lessons_msg = None
    try:
        from awb import lessons
        # L2: a step that failed and then worked, a reverted step or a new decision asks for lesson cards, once
        lessons_msg = None if notified or sidetree or ask else lessons.due(
            config.paths(), data.get("transcript_path"), data.get("session_id"), root)
    except Exception:
        lessons_msg = None
    open_msg = None
    try:
        from awb import opensweep
        open_msg = None if notified or sidetree or ask else opensweep.reminder(root)
    except (OSError, UnicodeError, opensweep.OpenError):
        pass
    question_msg = None
    try:
        from awb import chatquestions
        # his word of 2026-12-23: a question that stands in the chat alone scrolls away; once per question
        question_msg = None if notified or sidetree or ask else chatquestions.due(
            config.paths(), root, data.get("transcript_path"))
    except Exception:
        question_msg = None
    # task GT: the stop hook never asks for a review, a tier or a request check
    said: list[str] = []
    sources: list[str] = []
    shaped = False
    found = [r for r in (("ledger", draft_msg, True), ("harvest", harvest_msg, True),
                         ("contrib", contrib_msg, True), ("lessons", lessons_msg, True),
                         ("late", late_msg, True), ("drafts", drafts_msg, False), ("open", open_msg, True),
                         ("question", question_msg, True)) if r[1]]
    from awb import stopnotes
    # V22: the finished answer stays last, the next prompt carries what can wait, also when another reason holds
    waits = {token: msg for token, msg, _ in found if token in stopnotes.WAITS
             and not (token == "late" and _status.leaves_project(root))}
    if waits and not sidetree and _answer_given(data) \
            and stopnotes.keep(config.paths(), data.get("session_id"), waits):
        found = [r for r in found if r[0] not in waits]
    for token, msg, note in found:
        sources.append(token)
        if note and not shaped:
            # Q-0005, U6: the first note says the notes stay in the session; a draft gate line keeps its own text
            msg, shaped = STOP_FOOTER + msg, True
        said.append(msg)
    if said:
        _ux_event("stop", data, "held-draft" if drafts_msg else "held-note", sources)
        print("\n".join(said), file=sys.stderr)
        return BLOCK
    return OK


def _kb_expired(p: config.Paths) -> int | None:
    """Count of expired knowledge entries, from awb.kb when it offers it, else from the entry headers."""
    mod = _module("kb")
    fn = getattr(mod, "expired", None) if mod is not None else None
    if callable(fn):
        for arg in (p, p.kb):
            try:
                found = fn(arg)
            except Exception:
                continue
            if isinstance(found, (list, tuple, set)):
                return len(found)
            if isinstance(found, int) and not isinstance(found, bool):
                return found
    folder = p.kb / "entries"
    if not folder.is_dir():
        return None
    today = date.today()
    count = 0
    for f in sorted(folder.glob("KB-*.md")):
        try:
            head = f.read_text(encoding="utf-8").split("\n---", 1)[0]
        except (OSError, UnicodeDecodeError):
            continue
        m = re.search(r"(?m)^expires:\s*([0-9]{4}-[0-9]{2}-[0-9]{2})\s*$", head)
        if not m or re.search(r"(?m)^retired:\s*\S", head):   # a withdrawn entry is never due again
            continue
        try:
            if date.fromisoformat(m.group(1)) < today:
                count += 1
        except ValueError:
            continue
    return count


def _career_days(p: config.Paths) -> int | None:
    """Days since the last career update, from awb.career when it offers it (`due`: before the first update the
    days since the oldest entry, as `awb career due` counts them), else from <shared>/career-updated."""
    mod = _module("career")
    fn = getattr(mod, "due", None) if mod is not None else None
    if callable(fn):
        try:
            answer = fn(p)
        except Exception:
            answer = None
        if isinstance(answer, tuple) and answer:
            days = answer[0]
            if days is None or (isinstance(days, int) and not isinstance(days, bool)):
                return days
    for name in ("days_since_update", "days_since"):
        fn = getattr(mod, name, None) if mod is not None else None
        if callable(fn):
            try:
                days = fn(p)
            except Exception:
                continue
            if isinstance(days, int) and not isinstance(days, bool):
                return days
    try:
        text = (p.shared / "career-updated").read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError):
        return None
    m = re.search(r"[0-9]{4}-[0-9]{2}-[0-9]{2}", text)
    if not m:
        return None
    try:
        return (date.today() - date.fromisoformat(m.group(0))).days
    except ValueError:
        return None


def _project_text(root: Path, name: str) -> str | None:
    """The text of a file of the project for the start context; None when it is missing, unreadable, no regular
    file (a named pipe would hold the start until its budget is spent) or a link that leads out of the project
    folder (the start would load another project's file past the tool guard)."""
    path = root / name
    try:
        if Path(os.path.realpath(root)) not in Path(os.path.realpath(path)).parents:
            return None
        fd = os.open(path, os.O_RDONLY | os.O_NONBLOCK | getattr(os, "O_CLOEXEC", 0))
    except (OSError, ValueError):
        return None
    try:
        if not stat.S_ISREG(os.fstat(fd).st_mode):
            return None
        fh = os.fdopen(fd, "r", encoding="utf-8")
        fd = -1                             # the file object closes it now
        with fh:
            return fh.read()
    except (OSError, UnicodeDecodeError, ValueError):
        return None
    finally:
        if fd >= 0:
            os.close(fd)


def _section(root: Path, name: str, max_lines: int | None, notes: list[str]) -> str:
    """One file as a section of the session context, shown as written (DMZ 2: no name, secret or structured-data
    check inside a project). Withheld only for a bidi override."""
    title = name if max_lines is None else "%s (first %d lines)" % (name, max_lines)
    text = _project_text(root, name)
    if text is None:
        return "## %s\n\n(missing or unreadable)\n" % title
    if max_lines is not None:
        text = "\n".join(text.splitlines()[:max_lines])
    if _has_override(text):
        return ("## %s\n\n(withheld: it carries a bidi override (U+202D or U+202E), which a viewer renders "
                "reversed. Take it out of the file.)\n" % title)
    if len(text) > SECTION_CHARS:
        # the cut falls at a line end when one is near
        end = text.find("\n", SECTION_CHARS, SECTION_CHARS + 500)
        end = SECTION_CHARS if end < 0 else end
        text = text[:end]
        notes.append("%s is longer than %d characters: only its start was loaded, read the rest in the file"
                     % (name, SECTION_CHARS))
    return "## %s\n\n%s\n" % (title, text.strip())


PIN_TITLE = "## Pinned state of this project (STATE.md, kept across the compaction)"
COMPACT_LEAD = ("Keep the following standing facts of this Workbench project in the summary word for word: the "
                "Status: and Next: lines of STATE.md and its pinned block (reply language, standing limits, "
                "deliverables with their bucket paths, running chains). After the compaction work by them and do "
                "not ask the owner for them again.")


def _pinned_section(root: Path) -> str | None:
    """The two status lines and the pinned block of STATE.md (awb/status.py pin_text) as a section, shown as written
    (DMZ 2); withheld with one line only for a bidi override. None when STATE.md is missing or has neither the lines
    nor the block."""
    from awb import status

    text = _project_text(root, status.STATE)
    block = status.pin_text(text) if text is not None else None
    if not block:
        return None
    if _has_override(block):
        return "%s\n\n(withheld: it carries a bidi override. Take it out of STATE.md.)\n" % PIN_TITLE
    return "%s\n\n%s\n" % (PIN_TITLE, block)


def _pin_notes(root: Path) -> list[str]:
    """A check line when STATE.md has no pinned block (Q-0006): the projects made before it get one from their
    session. Never fails the start."""
    from awb import status

    try:
        text = _project_text(root, status.STATE)
        if text is None or status.pinned(text) is not None:
            return []
    except Exception:
        return []
    return ["STATE.md has no %s block: add one after Status: and Next: (within its first %d lines) with one "
            "line each (- Language:, - Limit:, - Deliverable: with its bucket path, - Chain:), so a compaction "
            "keeps the reply language, his standing limits, the deliverables and the running chains"
            % (status.PIN_HEADING, status.HEAD_LINES)]


def hook_compact(data: dict) -> int:
    """PreCompact of a project session (Q-0006): the two status lines and the pinned block of STATE.md go to the
    compaction as its instructions. The client takes the plain text a PreCompact hook prints as added summary
    instructions (JSON is no answer there), so this hook prints text, never JSON. It never blocks a compaction."""
    root = project_root(_session_folder(data))
    if root is None:
        return OK
    _quietly(_lessons_mark, data, root)
    section = _pinned_section(root)
    if section:
        print("%s\n\n%s" % (COMPACT_LEAD, section.rstrip()))
    return OK


def _lessons_mark(data: dict, root: Path) -> None:
    """L3: a compaction of a project session leaves the mark that makes its next prompt ask for lesson cards."""
    from awb import lessons, side

    if not side.is_side_worktree(root) and not _ask_project(root):
        lessons.mark_compaction(config.paths(), data.get("session_id"))


def _lessons_notice(data: dict) -> str:
    """L3: the question for lesson cards, once, at the first prompt after a compaction of a project session."""
    try:
        root = project_root(_session_folder(data))
        if root is None:
            return ""
        from awb import lessons

        return lessons.after_compaction(config.paths(), data.get("session_id")) or ""
    except Exception:
        return ""


def _later_notice(data: dict) -> str:
    """V22: the notes the last stop of this session left for this prompt, once (awb/stopnotes.py)."""
    try:
        root = project_root(_session_folder(data))
        if root is None:
            return ""
        from awb import stopnotes

        return stopnotes.take(config.paths(), data.get("session_id"), root)
    except Exception:
        return ""


def _unclear_notice(data: dict) -> str:
    """C-36: a project session is told once of each owner item of its OPEN.md that his list marks unclear."""
    try:
        root = project_root(_session_folder(data))
        if root is None:
            return ""
        from awb import ownerwait

        return "\n".join(ownerwait.unclear_notices(config.paths(), root))
    except Exception:
        return ""


def _aged_notes(p: config.Paths, root: Path) -> list[str]:
    """The owner items of this project that he did not answer in ownerage.DAYS days: the defaults in force and the
    parked ones (awb/ownerage.py), so that the session goes on and does not ask him again."""
    try:
        from awb import ownerage

        return ownerage.session_lines(p, root.name, _project_text(root, "OPEN.md") or "")
    except Exception:
        return []


def _project_notes(p: config.Paths, root: Path, sid, shown: str | None = None) -> list[str]:
    """The claim of the project for this session (T-62), an idle project (T-24) and a STATE.md over its size
    (T-22). Never fails the hook. `shown` is the name of the project as the context may show it."""
    from awb import projects, sessions
    shown = shown or root.name
    out: list[str] = []
    try:
        if isinstance(sid, str) and sid:
            other = sessions.claim(p, root.name, sid)
            if other:
                out.append("another session (%s, since %s) holds this project: two sessions in one project "
                           "overwrite each other's STATE.md, finish the other one first"
                           % (sessions.short(other["session"]), _since_shown(other.get("since"))))
    except Exception:
        pass
    try:
        state = root / "STATE.md"
        age = (datetime.date.today() - datetime.date.fromtimestamp(state.stat().st_mtime)).days
        if age > projects.IDLE_DAYS:
            out.append("STATE.md was last changed %d days ago: when the work is over, `awb close %s`"
                       % (age, shown))
        body = _project_text(root, "STATE.md")
        lines = body.count("\n") if body is not None else 0
        if lines > projects.MAX_STATE_LINES:
            out.append("STATE.md has %d lines, over %d: move the older layers to history/"
                       % (lines, projects.MAX_STATE_LINES))
        from awb import status
        late = status.behind(root)
        if late:
            out.append("STATE.md is %d commit(s) behind the work: read git log before you trust it, then update it" % late)
    except (OSError, UnicodeDecodeError):
        pass
    return out


def _prompt_receipt(data: dict) -> str | None:
    """The prompt hook of a sealed host: None when this session's receipt passed (at its start or at an earlier
    prompt), else the guards are checked again and the refusal line comes back while any is missing."""
    p = config.paths()
    mark = _receipt_mark(p, data.get("session_id"))
    if mark is not None and mark.is_file() and not mark.is_symlink():
        return None
    root = project_root(_session_folder(data))
    _, missing, line = receipt(p, root)
    if missing:
        return line
    if mark is not None:
        try:
            mark.parent.mkdir(parents=True, exist_ok=True)
            mark.write_text(line + "\n", encoding="utf-8")
        except OSError:
            pass
    return None


def owner_session_start(data: dict) -> int:
    """The session start of the owner on a sealed host: the receipt line alone, without the project repository.
    The owner's sessions are not Workbench sessions, so a missing guard is told and nothing is refused."""
    p = config.paths()
    root = project_root(_session_folder(data))
    ok, line = _start_receipt(p, data, root, owner=True)
    line = "\n".join(t for t in (line, _handover_notice(data, start=True)) if t)
    _emit(EVENTS["session-start"], line, None if ok else "awb: " + line)
    return OK


def _parked_line(p: config.Paths, root: Path) -> str | None:
    """"This project is parked since DATE (reason): ..." for a parked project (PD4), else None. The project still
    takes material and work; the line only says the board counts it apart. The reason shows as written. Never fails
    the hook."""
    try:
        from awb import projects

        row = next((r for r in projects.load(p) if r.code == root.name), None)
        if row is None or row.state != "parked":
            return None
        since, reason = projects.park_info(p, row.code) or ("", "")
        return ("This project is parked%s%s: the board counts it apart and leaves its open items out. Material "
                "may still come in and the work goes on; the owner brings it back with awb projects unpark %s."
                % (" since %s" % since if since else "", " (%s)" % reason if reason else "", row.code))
    except Exception:
        return None


def hook_session_start(data: dict) -> int:
    p = config.paths()
    root = project_root(_session_folder(data))
    if _one_answer():
        # one answer of awb write translate: the receipt of a sealed host and nothing of the project
        if _sealed():
            ok, line = _start_receipt(p, data, root, owner=False)
            _emit(EVENTS["session-start"], line, None if ok else "awb: " + line)
        return OK
    try:
        from awb import rulesync

        rulesync.remember(p, data.get("session_id"), root)
    except Exception:
        pass
    notes: list[str] = []
    parts: list[str] = []
    files_at = None                         # where the files of the project begin in `parts`
    access: list[str] = []
    handover_line = _handover_notice(data, start=True)
    if handover_line:
        parts.append(handover_line + "\n")
    if _sealed():
        ok, line = _start_receipt(p, data, root, owner=False)
        if not ok:
            if root is not None:
                try:
                    _project_notes(p, root, data.get("session_id"), "this project")
                except Exception:
                    pass
            _emit(EVENTS["session-start"], line, "awb: " + line)
            return OK
        parts.append(line + "\n")
    if root is None:
        parts.append("No Workbench project here (no SCOPE.md in this folder or above it).\n")
    else:
        ask = _ask_project(root)
        shown = root.name               # DMZ 2: the folder name shows as written
        if data.get("source") == "compact":
            # Q-0006: after a compaction the standing facts come first, before every file
            pin = _pinned_section(root)
            if pin:
                parts.append(pin)
        parts.append(("Workbench ask project %s: the owner's own questions.\n" if ask else
                      "Workbench project %s. Codes only, never a name.\n") % shown)
        parts.append(FOOTER_RULE + "\n")
        parked = _parked_line(p, root)
        if parked:
            parts.append(parked + "\n")
        files_at = len(parts)
        parts.append(_section(root, "SCOPE.md", None, notes))
        parts.append(_section(root, "STATE.md", STATE_LINES, notes))
        parts.append(_section(root, "OPEN.md", None, notes))
        notes += _project_notes(p, root, data.get("session_id"), shown)
        notes += _aged_notes(p, root)
        notes += _pin_notes(root)
        access = _preflight_notes(p, root, data.get("session_id"))
        notes += access
    expired = _kb_expired(p)
    if expired is not None:
        notes.append("knowledge base: %d expired entries (awb kb expired)" % expired)
    days = _career_days(p)
    if days is not None and days > CAREER_DUE_DAYS:
        notes.append("career log: last update %d days ago (awb career update)" % days)
    body = "\n".join(parts)
    if len(body) > START_CHARS:
        body = body[:START_CHARS].rstrip() + "\n"
        notes.append("the files of this project were cut at %d characters for the start: read SCOPE.md, STATE.md "
                     "and OPEN.md in full when the work needs them" % START_CHARS)
    if notes:
        body += "\n## Checks\n\n%s\n" % "\n".join("- %s" % n for n in notes)
    brief = None
    if root is not None and files_at is not None:
        brief = _start_brief(root, parts[:files_at + 1], notes, access, parts[files_at:])
    _emit(EVENTS["session-start"], body, root=root, brief=brief)
    return OK


def _start_brief(root: Path, head: list[str], notes: list[str], access: list[str], files: list[str]) -> str:
    """The essential part of a session start that is over INLINE_LIMIT: the lines before the files, SCOPE.md when
    it is short (the last of `head`), the order to read the three files, the Status: and Next: lines of STATE.md
    and the checks, the access checks as one line. A file the start withheld (a bidi override) or could not read
    is a check line of its own, the first ones. `_emit` uses it only when the whole start does not fit."""
    from awb import status

    out = list(head[:-1]) + ([head[-1]] if _size(head[-1]) <= BRIEF_SCOPE else []) + [START_READ + "\n"]
    text = _project_text(root, status.STATE)
    if text is not None and not _has_override(text):
        rec = status.lines(text)
        said = [k + status.cut(v) for k, v in (("Status: ", rec.summary), ("Next: ", rec.next)) if v is not None]
        if said:
            out.append("\n".join(said) + "\n")
    cut_notes = ("only its start was loaded", "were cut at")       # true of the whole note, not of this part
    kept = []
    for section in files:
        m = re.match(r"## (\S+)[^\n]*\n\n\((withheld: [^\n]*|missing or unreadable)\)\n\Z", section)
        if m:
            kept.append("%s is %s" % (m.group(1), m.group(2)))
    kept += [n for n in notes if n not in access and not any(c in n for c in cut_notes)]
    if access:
        kept.append(PREFLIGHT_FOLD % (len(access), root.name))
    if kept:
        out.append("## Checks\n\n%s\n" % "\n".join("- %s" % n for n in kept))
    return "\n".join(out)


def _preflight_notes(p: config.Paths, root: Path, sid) -> list[str]:
    """Only non-ok checks, claimed once per session and project across hook processes."""
    from awb import cli, codes, preflight

    if not codes.is_project_code(root.name):
        return []
    if isinstance(sid, str) and sid:
        mark = p.shared / "sessions" / (preflight.handle("preflight", sid + ":" + root.name) + ".seen")
        try:
            mark.parent.mkdir(parents=True, exist_ok=True)
            with mark.open("x", encoding="utf-8"):
                pass
        except FileExistsError:
            return []
        except OSError:
            pass
    try:
        bad = [c for c in cli.preflight_checks(p, root.name) if c.status != "ok"]
        return [c.line(root.name) for c in bad] + preflight.fix_lines(root.name, bad)
    except Exception:
        return [preflight.Check("preflight", "unknown", "unreadable").line(root.name)]


def for_this_user() -> bool:
    """False when the host file names a work user (`work_user`, written by seal/setup.sh) and this is another
    user. The seal installs the hooks as managed settings of the client, which run for every user of the host;
    the owner's own sessions are not Workbench sessions and are left alone. Only the root-owned host file counts
    (HOST_FILE), never AWB_CONF: a client started with its own AWB_CONF must not switch the hooks off. The build user
    of the self-build is checked too (config.is_build_user), by BUILD_HOOKS alone."""
    if config.is_build_user():
        return True
    try:
        text = Path(HOST_FILE).read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError):
        return True
    m = re.search(r"(?m)^[ \t]*work_user[ \t]*=[ \t]*(\S+)[ \t]*$", text)
    if not m:
        return True
    want = m.group(1)
    try:
        return pwd.getpwuid(os.geteuid()).pw_name == want
    except KeyError:
        return True


HANDLERS = {
    "prompt": hook_prompt,
    "pre-write": hook_pre_write,
    "pre-tool": hook_pre_tool,
    "post-write": hook_post_write,
    "stop": hook_stop,
    "session-start": hook_session_start,
    "compact": hook_compact,
    "pre-compact": hook_pre_compact,
}


BUILD_HANDLERS = {
    "pre-tool": hook_build_tool,
    "pre-write": hook_pre_write,
    "post-write": lambda data: hook_post_write(data, names=False),
}


class _OverBudget(BaseException):
    """The hook ran longer than HOOK_BUDGET seconds. Not an Exception: the many `except Exception` of the hooks
    (a module that fails steps back) must not swallow it: else the rest of the hook runs on without a budget."""


def _on_alarm(signum, frame) -> None:
    raise _OverBudget()


def _budget_possible() -> bool:
    return hasattr(signal, "SIGALRM") and threading.current_thread() is threading.main_thread()


def _over_budget(name: str) -> int:
    """What a hook answers when its budget is spent: the blocking hooks fail closed, the others say so."""
    if name in ("prompt", "pre-write", "pre-tool", "post-write"):
        print("awb hook %s: the check ran longer than %d seconds and was stopped; nothing passes unchecked. "
              "Make the input smaller, or run `awb check` on the file yourself." % (name, HOOK_BUDGET),
              file=sys.stderr)
        return BLOCK
    if name == "session-start":
        _emit(EVENTS["session-start"],
              "Warning from the Workbench: the start hook ran longer than %d seconds and was stopped. Run "
              "`awb check` on SCOPE.md, STATE.md and OPEN.md before you read them." % HOOK_BUDGET,
              "awb: the start hook was stopped after %d seconds" % HOOK_BUDGET)
        return OK
    print("awb hook %s: the hook ran longer than %d seconds and was stopped" % (name, HOOK_BUDGET), file=sys.stderr)
    return OK


def main(argv: list[str] | None = None) -> int:
    """`awb hook NAME` with the hook JSON on standard input. Exit 0 go on, 2 block, 1 usage or internal error."""
    from awb.cli import SafeParser

    ap = SafeParser(prog="awb hook", description="Entry points for the client hooks of working sessions.")
    ap.add_argument("name", choices=HOOKS)
    try:
        args = ap.parse_args(argv)
    except SystemExit as exc:
        # a usage error must not block the session: the client blocks on exit 2 only
        return OK if exc.code in (0, None) else ERROR
    if args.name == "selftest":
        problems = selftest()
        for line in problems:
            print("FAIL  the tool guard: %s" % line)
        print("PASS  the tool guard refuses its planted cases" if not problems else "# the tool guard failed")
        return ERROR if problems else OK
    # the budget runs from here: a standard input that never closes, a host file or a project file that blocks
    # stops the hook too, before the client's own limit cancels it and lets the input through unchecked
    budget = _budget_possible()
    before = None
    guarded = True
    try:
        if budget:
            before = (signal.getsignal(signal.SIGALRM), signal.getitimer(signal.ITIMER_REAL), time.monotonic())
            signal.signal(signal.SIGALRM, _on_alarm)
            signal.setitimer(signal.ITIMER_REAL, HOOK_BUDGET)
        try:
            guarded = for_this_user()
        except Exception:
            guarded = True                  # a host file the hook cannot read guards this user (fails closed)
        if not guarded:
            return _owner_hook(args.name)
        return _guarded_hook(args.name)
    except _OverBudget:
        if not guarded:
            print("awb hook %s: the hook ran longer than %d seconds and was stopped" % (args.name, HOOK_BUDGET),
                  file=sys.stderr)
            return OK
        return _over_budget(args.name)
    finally:
        if budget:
            signal.setitimer(signal.ITIMER_REAL, 0)
            if before is not None:
                # the alarm of whoever called (a test's timeout) comes back with the time it had left
                handler, (left, interval), since = before
                signal.signal(signal.SIGALRM, handler if handler is not None else signal.SIG_DFL)
                if left > 0:
                    signal.setitimer(signal.ITIMER_REAL, max(left - (time.monotonic() - since), 0.001), interval)


BLOCKING_HOOKS = ("prompt", "pre-write", "pre-tool", "post-write")
"""The hooks that guard an input: an internal error of theirs blocks (fails closed), as their spent budget does."""
UNREADABLE_BLOCKS = ("pre-write", "pre-tool", "post-write")
"""The hooks whose input that is not a JSON object blocks; the prompt hook's stays a non-blocking error (the
client always sends JSON there; a test pins it)."""


def _owner_hook(name: str) -> int:
    """The hooks of a user the seal does not guard (the owner on a sealed host)."""
    if _one_answer() and name in ("prompt", "stop"):
        return OK                           # one answer of awb write translate: no note and no hold
    if name == "prompt":
        try:
            raw = sys.stdin.read() if sys.stdin is not None else ""
            data = json.loads(raw) if raw.strip() else {}
            _ux_event("prompt", data)
            said = "\n".join(t for t in (_dev_requests(data), _desk_requests(data), _handover_notice(data),
                                         _lean_context(data)) if t) \
                if isinstance(data, dict) else ""
            if said:
                _emit(EVENTS["prompt"], said)
            return OK
        except (OSError, ValueError):
            return OK
    if name == "pre-compact":
        try:
            raw = sys.stdin.read() if sys.stdin is not None else ""
            data = json.loads(raw) if raw.strip() else {}
            return hook_pre_compact(data) if isinstance(data, dict) else ERROR
        except Exception:
            print("awb handover: compaction input or state unavailable", file=sys.stderr)
            return ERROR
    if name == "stop":
        # C-08: B-099 holds a development session of the owner on a sealed host too (the guarded stop hook is not his)
        try:
            raw = sys.stdin.read() if sys.stdin is not None else ""
            data = json.loads(raw) if raw.strip() else {}
        except (OSError, ValueError):
            return OK
        if not isinstance(data, dict) or data.get("stop_hook_active"):
            return OK
        return _dev_next_step(data)
    if name != "session-start":
        return OK
    try:
        raw = sys.stdin.read() if sys.stdin is not None else ""
        data = json.loads(raw) if raw.strip() else {}
        data = data if isinstance(data, dict) else {}
        if _sealed():
            return owner_session_start(data)
        line = _handover_notice(data, start=True)
        if line:
            _emit(EVENTS["session-start"], line)
        return OK
    except Exception as exc:
        print("awb hook session-start: the receipt failed (%s)" % type(exc).__name__, file=sys.stderr)
        return ERROR


def _guarded_hook(name: str) -> int:
    """The hooks of a guarded user: the work user, the build user or any user of a host that is not sealed."""
    build = config.is_build_user()
    if build and name not in BUILD_HOOKS:
        return OK
    try:
        raw = sys.stdin.read() if sys.stdin is not None else ""
        data = json.loads(raw) if raw.strip() else {}
    except (ValueError, OSError):
        print("awb hook %s: the hook input is not JSON" % name, file=sys.stderr)
        return BLOCK if name in UNREADABLE_BLOCKS else ERROR
    if not isinstance(data, dict):
        print("awb hook %s: the hook input is not a JSON object" % name, file=sys.stderr)
        return BLOCK if name in UNREADABLE_BLOCKS else ERROR
    try:
        if build:
            return BUILD_HANDLERS[name](data)
        return HANDLERS[name](data)
    except Exception as exc:
        print("awb hook %s: internal error (%s)" % (name, type(exc).__name__), file=sys.stderr)
        return BLOCK if name in BLOCKING_HOOKS else ERROR


# --------------------------------------------------------------------------- the parts (F1 step 6)

parts.join(__name__, "awb.toolguard", "awb.receipt")


if __name__ == "__main__":
    sys.exit(main())
