"""Projects: one folder per piece of work, listed in the project register on the shared side.

The project register is `<shared>/projects.tsv`, a TSV file with a fixed header and one line per project:

    code	kind	customer	platform	path	memory_key	state	created
    tcp-q7m4	engagement	CUST-Q7M4	tcp	/abs/root/tcp-q7m4	-abs-root-tcp-q7m4	active	2026-09-22

It carries codes, kinds, paths and dates only. The goal of a project lives in its SCOPE.md and nowhere else.
The format is strict like the name register: a malformed file is refused as a whole. The error names the line
number and the reason, never the content of the line.

`spawn` makes a sealed project: it refuses a goal or a tag that carries a registered name, structured data or
a word of the owner's blocklist. It also refuses a goal that looks like it carries an unregistered name (a word before a legal
form, a label such as "Kunde:", a person-like mail address, a name after a title, a spaced heading). Without
a register it refuses to run at all. A register that cannot be read here (an encrypted vault or the work user of
the seal) is fine while the vault daemon answers: the names are then checked over its socket. On the work side
a customer code counts when an intake issued it (its folder in the outbox). Then it writes the skeleton, checks
every generated file once more, initialises git with one commit and only then registers the project. Nothing in
this module writes a goal, a tag or a matched value into an exception or any other output.
"""
from __future__ import annotations

import fcntl
import json
import secrets
import os
import re
import shutil
import stat
import subprocess
import tempfile
import unicodedata
from contextlib import contextmanager
from dataclasses import dataclass, field, replace as _replace
from datetime import date
from pathlib import Path

from awb import codes as _codes
from awb import config as _config
from awb import devnote as _devnote
from awb import register as _register
from awb import safefile as _safefile

PROJECT_KINDS = ("query", "project")
ASK_KIND = "ask"
"""The owner's standing question session (awb/askkind.py): no customer, no material, read calls only. It is
not in PROJECT_KINDS, which the web console offers: an ask project is made by the owner alone (awb start ask)."""
ALL_KINDS = PROJECT_KINDS + (ASK_KIND,)
"""Every kind a row, a spawn and a switch take."""
REVIEW_TIERS = (1, 2, 3)
DEFAULT_REVIEW_TIER = 3
"""The review tier of a project when SCOPE.md has no `- review-tier:` line (decision 14)."""
"""A query works with the knowledge base, the docs mirror, live prices and calculations; a project also reaches the
test tenants through the key service. A customer is an option of either (--customer), not a kind."""
LEGACY_KINDS = {"engagement": "query", "topic": "query", "code": "query", "lab": "project"}
"""Kinds of before 2026-10-03: still valid in the register, and taken by spawn as the kind they became."""
TENANT_KINDS = ("project", "lab")


def tenant_access(kind: str) -> bool:
    """True when a project of this kind may reach the test tenants."""
    return kind in TENANT_KINDS


def tenant_reach(kind: str) -> bool:
    """True when a session of this kind may call the test tenants and run lab runs on them: the kind project and,
    on the owner's word of 2026-11-24, the kind ask (his Playground, direct access to the test tenants only)."""
    return tenant_access(kind) or kind == "ask"

HEADER = ("code", "kind", "customer", "platform", "path", "memory_key", "state", "created")
STATES = ("active", "parked", "closed", "deleted")
LIVE_STATES = ("active", "parked")
"""A parked project (PD4) waits on the customer or rests: it keeps its folder, grants, bucket folder and tenants, and
material may still come in. Only the board, the owner's waiting list and the mails leave it out. `awb close` works on
it, `awb projects unpark` brings it back. Its date and reason live in <shared>/parked.tsv (`park_info`)."""
PARK_FILE = "parked.tsv"
MAX_REASON = 80
_REASON_RE = re.compile(r"[A-Za-z0-9][A-Za-z0-9 .,;:()/+-]*")
PLATFORM = "tcp"
NO_CUSTOMER = "none"
SUBFOLDERS = ("input", "evidence", "deliverables", "reviews")
NOT_PROJECTS = ("tcp-awb", "tcp-kb", "tcp-shared", "tcp-vault", "tcp-mirrors", "tcp-datasources")
"""Folders of the Workbench itself under the projects root: never a project, never reported by `unregistered`."""
IDLE_DAYS = 30
MAX_STATE_LINES = 150
MAX_GOAL = 500
MAX_CLAUDE_LINES = 30

REPO = Path(__file__).resolve().parent.parent
RULES_FILE = REPO / "seal" / "work-claude" / "CLAUDE.md"
"""The work rules a project imports. The same file the seal installs for the work user; never the developer
instructions of the repository (`CLAUDE.md` at its top), which tell a session to build the Workbench."""

_GIT_NAME = "Architect Workbench"
_GIT_EMAIL = "awb@localhost"
"""The git identity of a project (seal/work-gitconfig names the same for the work user)."""

_DATE_RE = re.compile(r"[0-9]{4}-[0-9]{2}-[0-9]{2}")
_TAG_RE = re.compile(r"[A-Za-z0-9][A-Za-z0-9._+-]{0,47}")
@dataclass
class Project:
    code: str
    kind: str
    customer: str
    platform: str
    path: str
    memory_key: str
    state: str
    created: str
    folder_note: str = field(default="", compare=False, repr=False)   # what spawn did in the owner bucket
    fingerprint_note: str = field(default="", compare=False, repr=False)   # what close did with the fingerprint


class ProjectError(Exception):
    """A project problem. The message carries codes, classes, counts and line numbers, never a goal or a form."""


def memory_key(path: str | os.PathLike) -> str:
    """The absolute path with every '/' turned into '-'."""
    return str(path).replace("/", "-")


GOAL_WIDTH = 72


def _read_regular(path, *, dir_fd=None) -> bytes:
    """Read the opened regular file, never a link or a blocking special file."""
    return _safefile.read_regular(path, dir_fd=dir_fd)


def goal_of(path: str | os.PathLike) -> str:
    """The goal of a plain SCOPE.md as written, empty if unreadable. No content check inside (DMZ 4)."""
    try:
        fd = os.open(path, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
        try:
            text = _read_regular("SCOPE.md", dir_fd=fd).decode("utf-8")
        finally:
            os.close(fd)
    except (OSError, UnicodeDecodeError):
        return ""
    for line in text.splitlines():
        if line.startswith("- goal:"):
            return " ".join(line[len("- goal:"):].split())
    return ""


def short_goal(goal: str, width: int = GOAL_WIDTH) -> str:
    if not goal:
        return "-"
    return goal if len(goal) <= width else goal[: width - 3].rstrip(" ,.:;") + "..."


# --- the project register ---------------------------------------------------------------------------------

def _fail(where: str, reason: str) -> ProjectError:
    return ProjectError("projects.tsv %s: %s" % (where, reason))


def _is_customer(value: str) -> bool:
    return (value == NO_CUSTOMER
            or (_codes.is_code(value) and value.count("-") == 1 and _codes.kind_of(value) == "CUST"))


def _check(pr: Project, where: str) -> None:
    """Refuse a row that must not be in the project register. `where` is "line N" or "new row"."""
    for value in (pr.code, pr.kind, pr.customer, pr.platform, pr.path, pr.memory_key, pr.state, pr.created):
        if not isinstance(value, str):
            raise _fail(where, "every field must be a string")
        if any(unicodedata.category(c) in ("Cc", "Cf", "Cs", "Zl", "Zp") for c in value):
            raise _fail(where, "a field contains a control character, a tab or a line break")
    if not _codes.is_project_code(pr.code):
        raise _fail(where, "code does not match the project code grammar")
    if pr.kind not in ALL_KINDS and pr.kind not in LEGACY_KINDS:
        raise _fail(where, "unknown project kind")
    if not _is_customer(pr.customer):
        raise _fail(where, "customer must be a top-level CUST code or none")
    if pr.platform not in ("tcp", "hcs") or not pr.code.startswith(pr.platform + "-"):
        raise _fail(where, "platform must be tcp or hcs and match the code prefix")
    path = Path(pr.path)
    if not path.is_absolute() or path.name != pr.code or str(path) != pr.path or ".." in path.parts:
        raise _fail(where, "path must be absolute, normalised and end in the project code")
    if pr.memory_key != memory_key(pr.path):
        raise _fail(where, "memory_key must be the path with every slash turned into a hyphen")
    if pr.state not in STATES:
        raise _fail(where, "state must be active, parked, closed or deleted")
    if not _DATE_RE.fullmatch(pr.created):
        raise _fail(where, "created is not an ISO date (YYYY-MM-DD)")
    try:
        date.fromisoformat(pr.created)
    except ValueError:
        raise _fail(where, "created is not a valid date") from None


def _check_unique(rows: list[Project]) -> None:
    codes_seen: dict[str, int] = {}
    paths_seen: dict[str, int] = {}
    for i, pr in enumerate(rows, start=2):
        if pr.code in codes_seen:
            raise _fail("line %d" % i, "the same code already appears on line %d" % codes_seen[pr.code])
        if pr.path in paths_seen:
            raise _fail("line %d" % i, "the same path already appears on line %d" % paths_seen[pr.path])
        codes_seen[pr.code] = i
        paths_seen[pr.path] = i


def load(p: _config.Paths) -> list[Project]:
    """Read the project register. A missing file is an empty list. Anything malformed is a ProjectError."""
    path = p.projects_register
    try:
        raw = _read_regular(path)
    except FileNotFoundError:
        return []
    except OSError:
        raise ProjectError("projects.tsv cannot be read") from None
    try:
        content = raw.decode("utf-8")
    except UnicodeDecodeError:
        raise ProjectError("projects.tsv is not valid UTF-8") from None
    if content.startswith("\ufeff"):
        raise _fail("line 1", "a byte order mark is not allowed")
    lines = content.split("\n")
    if lines and lines[-1] == "":
        lines.pop()
    if not lines:
        raise _fail("line 1", "missing header")
    if lines[0] != "\t".join(HEADER):
        raise _fail("line 1", "header must be exactly the %d column names, tab separated" % len(HEADER))
    rows: list[Project] = []
    for i, line in enumerate(lines[1:], start=2):
        where = "line %d" % i
        if line == "":
            raise _fail(where, "blank line")
        if line.startswith("#"):
            raise _fail(where, "comment lines are not allowed")
        if "\r" in line:
            raise _fail(where, "carriage return in line, the register uses LF line endings")
        fields = line.split("\t")
        if len(fields) != len(HEADER):
            raise _fail(where, "expected %d tab separated fields, got %d" % (len(HEADER), len(fields)))
        pr = Project(*fields)
        _check(pr, where)
        rows.append(pr)
    _check_unique(rows)
    return rows


def _save(p: _config.Paths, rows: list[Project]) -> None:
    """Write the project register atomically, file mode 640."""
    rows = list(rows)
    for i, pr in enumerate(rows, start=2):
        _check(pr, "line %d" % i)
    _check_unique(rows)
    target = p.projects_register
    lines = ["\t".join(HEADER)]
    lines.extend("\t".join((r.code, r.kind, r.customer, r.platform, r.path, r.memory_key, r.state, r.created))
                 for r in rows)
    data = ("\n".join(lines) + "\n").encode("utf-8")
    tmp = None
    try:
        target.parent.mkdir(parents=True, exist_ok=True)
        fd, tmp = tempfile.mkstemp(prefix=".%s." % target.name, suffix=".tmp", dir=target.parent)
        with os.fdopen(fd, "wb") as fh:
            os.fchmod(fh.fileno(), 0o640)
            fh.write(data)
            fh.flush()
            os.fsync(fh.fileno())
        os.replace(tmp, target)
        tmp = None
    except OSError:
        raise ProjectError("projects.tsv cannot be written") from None
    finally:
        if tmp is not None:
            try:
                os.unlink(tmp)
            except OSError:
                pass


@contextmanager
def locked(p: _config.Paths):
    """One writer of the project register at a time, across processes."""
    try:
        p.shared.mkdir(parents=True, exist_ok=True)
        fd = os.open(p.shared / ".projects.lock", os.O_RDWR | os.O_CREAT | os.O_NOFOLLOW | os.O_NONBLOCK, 0o640)
    except OSError:
        raise ProjectError("project register lock cannot be opened") from None
    try:
        try:
            if not stat.S_ISREG(os.fstat(fd).st_mode) or os.fstat(fd).st_nlink != 1:
                raise OSError("not a private regular lock file")
            fcntl.flock(fd, fcntl.LOCK_EX)
        except OSError:
            raise ProjectError("project register lock cannot be acquired") from None
        yield
    finally:
        os.close(fd)  # closing this descriptor also releases its flock


# The private name stays for the web adapters still deployed outside the repository until they are switched.
_locked = locked


# --- checks on what goes into a project -------------------------------------------------------------------

def _clean_goal(goal) -> str:
    if not isinstance(goal, str):
        raise ProjectError("goal must be text")
    goal = goal.strip()
    if not goal:
        raise ProjectError("goal is empty")
    if len(goal) > MAX_GOAL:
        raise ProjectError("goal is longer than %d characters" % MAX_GOAL)
    if any(unicodedata.category(c) in ("Cc", "Cf", "Zl", "Zp") for c in goal):
        raise ProjectError("goal must be one line without control or invisible characters")
    return goal


def _clean_tags(tags) -> list[str]:
    if isinstance(tags, str):
        raise ProjectError("tags must be a list")
    out: list[str] = []
    for n, tag in enumerate(tags, start=1):
        if not isinstance(tag, str) or not _TAG_RE.fullmatch(tag):
            raise ProjectError("tag %d must be 1 to 48 letters, digits, dots, plus signs, hyphens or underscores"
                               % n)
        if tag not in out:
            out.append(tag)
    return out


def _readable_here(check_mod, register_path: Path) -> bool:
    """True when the register can be read here: as a file or (the owner's side of an encrypted vault) through
    the admin socket of the vault daemon. False on the work side of the seal, where only the check socket
    answers."""
    try:
        source, _ = check_mod.register_source(register_path)
    except _register.RegisterError:
        return True   # readable but broken: register.load says so below
    if source != check_mod.REMOTE:
        return True
    path = Path(register_path)
    try:
        return not path.exists() and _register.encrypted_path(path).is_file()
    except OSError:
        return False


def _check_customer(customer, register_path: Path, p: _config.Paths | None = None, check_mod=None) -> str:
    """The customer code, checked against the register. On the work side of the seal the register cannot be
    read: then a code counts when an intake issued it (its folder in the outbox), as the intake itself counts it."""
    if customer is None or customer == "" or customer == NO_CUSTOMER:
        return NO_CUSTOMER
    if not isinstance(customer, str) or not _is_customer(customer):
        raise ProjectError("customer must be a top-level CUST code")
    if p is not None and check_mod is not None and not _readable_here(check_mod, register_path):
        if (p.outbox / customer).is_dir():
            return customer
        raise ProjectError("customer %s cannot be checked: the register is not readable here and no intake "
                           "issued the code" % customer)
    try:
        entries = _register.load(register_path)
    except _register.RegisterError:
        raise ProjectError("customer cannot be checked: the register cannot be read") from None
    states = {e.status for e in entries if e.code == customer}
    if not states:
        raise ProjectError("customer %s is not in the register" % customer)
    if "active" not in states:
        raise ProjectError("customer %s is retired in the register" % customer)
    return customer


# --- the skeleton -------------------------------------------------------------------------------------------

def _scope(code: str, kind: str, customer: str, tags: list[str], goal: str, created: str,
           tenant: str | None = None, review_tier: int | None = None) -> str:
    return (
        "# Scope of %s\n\n"
        "- code: %s\n"
        "- kind: %s\n"
        "- customer: %s\n"
        "- platform: %s\n"
        "- tags: %s\n"
        "- goal: %s\n"
        "- created: %s\n"
        "- mode: sealed\n"
    ) % (code, code, kind, customer, PLATFORM, ", ".join(tags) if tags else "none", goal, created) + (
        "- tenant: %s\n" % tenant if tenant else "") + (
        "- review-tier: %d\n" % review_tier if review_tier else "")


def _state(code: str) -> str:
    return (
        "# State of %s\n\n"
        "Status: The project has started.\n"
        "Next: The first step of the goal in SCOPE.md.\n\n"
        "Where the work stands. Update it and OPEN.md after every step that changes the status, in the same "
        "commit. Codes only, never a name.\n\n"
        "## Pinned\n\n"
        "What a compaction must keep, one line each, at most 12: `- Language: ...` for the replies, `- Limit: ...` "
        "for a standing limit the owner set, `- Deliverable: ...` with its bucket path, `- Chain: ...` for a "
        "running chain.\n\n"
        "## Now\n\n"
        "## Next\n\n"
        "## Waiting on\n\n"
        "## Decisions\n"
    ) % code


def _open(code: str) -> str:
    return (
        "# Open items of %s\n\n"
        "One line per open question or task, with the code of whoever it waits on. Remove a line when it is "
        "closed.\n\n"
        "## Decisions for the owner, with defaults\n\n"
        "A question that does not stop the work goes here with the default the session takes, never into the "
        "chat.\n"
    ) % code


RESOURCE_COLUMNS = ("handle", "id", "type", "region", "cost class", "expiry", "state", "note")
RESOURCE_STATES = ("live", "deleted", "kept", "creating", "not created")


def _resources(code: str) -> str:
    return (
        "# Resources of %s\n\n"
        "Every cloud resource this project creates, one row each, so that `awb close` can check that nothing is "
        "left running. The handle (`ecs-3`) first, then the platform id in full, so a cleanup can address the "
        "resource exactly; codes only, never a name. `awb cloud sweep` reads this file and marks the resources "
        "a project knows. state is live, deleted or kept (the reason in note).\n\n"
        "| %s |\n"
        "|%s\n"
    ) % (code, " | ".join(RESOURCE_COLUMNS), "---|" * len(RESOURCE_COLUMNS))


def _rules_ref() -> str:
    """How a project CLAUDE.md names the Workbench rules: `~/...` when the rules file lies under the home
    folder, so that no project file carries a home path (the gate refuses one), else the absolute path."""
    try:
        return "~/" + RULES_FILE.relative_to(Path.home().resolve()).as_posix()
    except (ValueError, RuntimeError, KeyError):
        return str(RULES_FILE)


OWN_OUTPUT_RULE_OLD = (
    "When you hand him a command that runs a script of this project, its output goes to a file first and then into "
    "`awb paste --own`: `python3 evidence/x.py --tenant T > /tmp/x.log; awb paste --own --as x-log < /tmp/x.log`. "
    "Never pipe a script straight into `awb paste`.")
OWN_OUTPUT_RULE = (
    OWN_OUTPUT_RULE_OLD + " That is a command for his terminal on this host, in this project folder: `awb` is not "
    "on his laptop. For a command he runs on his own machine, say that he saves the output to a file and puts it "
    "into the bucket inbox, then run `awb inbox take <his words>`.")
"""P1: our own output gets the secret check only; a log kept in a file survives a refused paste. Since tcp-xjg4 ask
2026-11-30-6 (zsh: command not found: awb on his MacBook) the rule says where the command runs and names the way
of a machine without awb; `awb projects sync` moves the old line (rulesync.CLAUDE_FIXES)."""
LAB_LOGS = ("- Logs of our own lab runs keep full requests and responses with all ids; only passwords and logins are "
            "masked, temporary tokens and keys are shortened to 8 characters, a permanent key is never written.")
"""Task GT (2026-10-27): a project keeps live examples of the lab tenants whole; customer names still never enter
(the entry checks are unchanged). `awb projects sync` adds it after the line of P1 (rulesync.CLAUDE_ADD)."""
PUT_KEY_RULE = ("Give every put `--kind WORD` (offer, mapping, sizing) and, when the text is not English, `--lang XX`: "
                "the key service names the file in the bucket by them.")
"""Task BK1 (2026-11-06): the readable key of a put comes from its kind word and language. It ends the put line
(the template holds 30 lines at most); `awb projects sync` appends it there (rulesync.CLAUDE_APPEND)."""
TIME_RULE = ("Every time you tell him is German time with MEZ or MESZ: the put names and the times awb prints are "
             "German time already; an import stamp (2026-12-02-151628) is UTC, give it as printed with its German "
             "time beside it.")
"""His word of 2026-12-02: Europe/Berlin everywhere he reads a time. It ends the put line after PUT_KEY_RULE (the
template holds 30 lines at most); `awb projects sync` appends it there (rulesync.CLAUDE_APPEND)."""
DELIVERABLE_RULE = ("A deliverable has a fixed name and a version MAJOR.MINOR in DELIVERABLES.md: the file is "
                    "NAME-VERSION.EXT (`lz-guide-de-1.3.pdf`) and the version line of the document says the same "
                    "version; `awb deliverable bump NAME` before a changed file goes out, `awb deliverable set NAME "
                    "VERSION` when he names it himself (his name and version win).")
"""The owner's word of 2026-12-15 (tcp-bqxi): one naming and version scheme of the deliverables, recorded per
project (awb/deliverables.py). It ends the put line after TIME_RULE; `awb projects sync` appends it there."""
REVIEW_ON_WORD = ("- A review (review.js, request check, final check) runs only on his word ('ревью', 'финальная "
                  "вычитка'); a put never waits for it; never ask him about tiers.")
"""The line of task GT (2026-10-27): after the entry nothing stops his work. It opens the review section, on one
line with level 1 (REVIEW_L1)."""


START_RULE = ("Start with SCOPE.md, STATE.md and OPEN.md. Update STATE.md (with its Status: and Next: lines) and "
              "OPEN.md after every step that changes the status, in the same commit.")
KB_FIRST = ("Before a new task or a run: read the knowledge base facts the hook shows and search more with `awb kb "
            "find` on the topic; say in one line what is already known (or that nothing is); before a live run, "
            "check the base for a known result or trap (delays, quotas, same errors) and tell him first.")
"""Task KF (2026-10-28, "knowledge base first"): it rides on the start line, so the template stays within
MAX_CLAUDE_LINES; `awb projects sync` gives an older start line the sentence (rulesync.CLAUDE_FIXES)."""


PROJECT_LINE = "This is a project: it reaches the test tenants through the key service (`awb cloud call`)."
LAB_RUN_RULE = ("A lab run (tcp-10491, tcp-10497, tcp-10503) starts only on his word in the session ('прогони', "
                "'проверь на тенанте', 'run'): awb lab run start, scripts call through awb.labclient, awb lab run "
                "end, then report what was created and removed. Never ask him for logins.")
"""Task LR (2026-10-28): his own lab tenants with their admin login, on his word only; on the line of the kind
project, so the template keeps its 30 lines. `awb projects sync` adds it (rulesync.CLAUDE_FIXES). The tenants are
those of labadmin.ALLOWED (test-10503 since 2026-11-20); an older line names two (LAB_RUN_RULE_OLD_HEAD,
rulesync.CLAUDE_CUT)."""
LAB_RUN_RULE_OLD_HEAD = "A lab run (test-10491, test-10497) starts only on his word"
LAB_RUN_RULE_TEST_HEAD = "A lab run (test-10491, test-10497, test-10503) starts only on his word"
LAB_RUN_RULE_HEAD = "A lab run (tcp-10491, tcp-10497, tcp-10503) starts only on his word"
"""The tenants by the names a session types (tcp-NNNNN since B-097); a line of the old names (LAB_RUN_RULE_TEST_HEAD,
LAB_RUN_RULE_OLD_HEAD) gets the new head from `awb projects sync` (rulesync.CLAUDE_CUT): a typed test-NNNNN is refused
after the alias window (tenantname.WINDOW_DAYS)."""


OPEN_COMMAND_RULE = "A command for him in OPEN.md stands in backticks after `run:`."
INQUIRY_RULE = ("Every customer or partner question you answer gets one ledger entry: `awb ledger add --kind inquiry "
                "--qtype TYPE --services rds,obs --facts KB-XXXX --gap none --done \"what was asked, one line\"` "
                "(types: `awb ledger add --help`); name every fact that answered it, and when no fact covered it "
                "write in --gap one short line what was missing.")
"""The owner's wish of 2026-12-08: the Workbench learns from the questions of the projects (awb kb questions, the
candidates for the TCP Facts MCP server). It ends the start line after OPEN_COMMAND_RULE; `awb projects sync` appends
it there (rulesync.CLAUDE_APPEND)."""
RELEASE_NOTE_RULE = ("A release note that `awb kb find` prints under a fact or in its block is newer than the fact or "
                     "ends something: open it and say its date before you answer.")
"""The blind exam of 2026-12-23: two answers were wrong although the release note was on the host. It ends the start
line after INQUIRY_RULE; `awb projects sync` appends it there (rulesync.CLAUDE_APPEND)."""
LETTER_RULE = ("A letter or mail is never an open item: no line in OPEN.md or Next: that he sends it, no question whether "
               "it went out, no reminder, no waiting for it.")
"""His word of 2026-12-25: he sends a letter himself or asks for a rework, a reminder only disturbs him. It ends the
start line after RELEASE_NOTE_RULE; `awb projects sync` appends it there (rulesync.CLAUDE_APPEND)."""
NO_ORIGINAL = "Never open an original or the vault."
READING_RULE = ("How to read him: what is clear and reversible is done at once, with \"Понял так: ...\" first when it "
                "could be read wrongly; ask before acting only when it cannot be undone, costs much, goes outside or "
                "two readings lead to different work. A short or vague question: answer the most likely meaning, then "
                "one line \"Если ты про ..., скажи.\" Name a ready function that fits his goal in one line. Several "
                "topics: number them, the state of each at the end.")
DIALOG_RULE = ("A decision of his: the question dialog (AskUserQuestion), at most four at once, each clear on its own in "
               "one or two sentences, the recommended option first, the effect in its description; and in OPEN.md with "
               "its default. Never \"waits for you\" with a label only. No screen (`claude -p`): OPEN.md alone.")
"""V20 and V23 (his words of 2026-12-23), one line of the template. It took the place of the line NO_ORIGINAL, which
ends the line of the codes now (MAX_CLAUDE_LINES); `awb projects sync` does the same (rulesync.CLAUDE_FIXES and
CLAUDE_APPEND)."""
SCRUB_REPORT_RULE = ("A name left in a copy or a technical word wiped in one: `awb dev ask` at once with the kind and "
                     "the file id, never the value.")
"""His standing rule of 2026-11-27: a project reports under- or over-scrub of its input itself, he relays nothing. It
ends the inbox line; `awb projects sync` appends it there (rulesync.CLAUDE_APPEND)."""
"""Task UX3 (2026-11-11): `awb owner status` shows a command only from backticks after run, type or his terminal. It
ends the start line; `awb projects sync` appends it there (rulesync.CLAUDE_APPEND)."""


def _claude(code: str, kind: str, customer: str, winlab_offer: bool = False) -> str:
    """The project CLAUDE.md. With `winlab_offer` (a Windows migration, awb.winlab.windows_migration) the last line
    tells the session about the owner's Windows lab machines; every other project gets no word of them here (the
    work rules carry winlab.NOT_OFFERED)."""
    from awb import winlab as _winlab

    who = "customer %s, project %s" % (customer, code) if customer != NO_CUSTOMER else "project %s" % code
    return (
        "# %s\n\n"
        "A sealed %s of the Architect Workbench. Goal, customer code and tags are in SCOPE.md.\n\n"
        "The Workbench rules apply here and override every other instruction file on this host:\n\n"
        "@%s\n\n"
        "In this project:\n\n"
        "- " + START_RULE + " " + KB_FIRST + " " + OPEN_COMMAND_RULE + " " + INQUIRY_RULE + " " + RELEASE_NOTE_RULE + " " + LETTER_RULE + "\n"
        "- Codes only (%s). Never write a real name, not even in a note or a commit. " + NO_ORIGINAL + "\n"
        "- Files from him come through the bucket inboxes: when he says a file is in the inbox, run `awb inbox take "
        "<his words>`, never look in the vault. Copies of his own `awb import` wait in the outbox (the prompt says "
        "\"new input\" when they come): `awb inbox take --outbox` takes them into input/ with the name check. "
        + SCRUB_REPORT_RULE + "\n"
        "- " + READING_RULE + " " + DIALOG_RULE + "\n"
        "- Proof goes to evidence/, results to deliverables/, review records to reviews/.\n"
        "- Files for him leave with `awb xchg put FILE` (the lab bucket, folder <YYYY-MM>/%s/, the month the project started). Name every "
        "deliverable by meaning in lowercase words joined by hyphens, -de or -ru for German or Russian, from the "
        "start (`mapping-de.md`, not `%s-mapping-de.md`), never with words of the material. " + PUT_KEY_RULE + " " + TIME_RULE + " " + DELIVERABLE_RULE + "\n"
        "- RESOURCES.md lists what the project uses, with platform ids and codes.\n"
        "- %s\n"
        "%s\n"
        + _devnote.FILE_RULE + "\n" + _devnote.NOTE_RULE + "\n"
        "- Run `awb check FILE` on every deliverable and `awb gate` before every commit.\n"
        "- %s\n"
    ) % (code, kind, _rules_ref(), who, code, code, OWN_OUTPUT_RULE, LAB_LOGS,
         (PROJECT_LINE + " " + LAB_RUN_RULE
         if tenant_access(kind) else
         "This is a query: knowledge base, docs mirror, live prices and calculations, no test tenant. When an "
         "answer needs a live test, say so; he switches it with `awb projects kind %s project`." % code)
        + (" " + _winlab.OFFER_LINE if winlab_offer else "")) \
        + "\n" + FINAL_CHECK_SECTION


ASK_LINES = (
    "- Only he types here and no material ever enters: `awb import`, `awb paste`, `awb inbox take`, `awb xchg`, "
    "`awb bucket pull` and `awb fetch` refuse this project. Codes only in what you write.",
    "- Answer from the facts first: `awb kb find WORDS` (and the TCP Facts tools when this session has them). Then "
    "the public docs: `awb doc fetch URL`. Then one read call on a test tenant: `awb cloud call GET SERVICE PATH "
    "--tenant ALIAS` (the read role, GET and HEAD only).",
    "- " + RELEASE_NOTE_RULE,
    "- " + READING_RULE + " " + LETTER_RULE,
    "- Never a lab run, a write, a resource or a customer tenant: they are refused here. When only a live test can "
    "answer, say so in one line; he runs it in a project.",
    "- Say the source of each answer: the fact id (KB-XXXX), the doc URL or the read call.",
    "- A finding that is verified and not yet in the facts goes in with `awb kb add --scope tcp --tag TAG --grade "
    "docs|live --class CLS --source SOURCE STATEMENT` (the doc URL or the call as source); name its id in the answer. "
    "The facts are published: `awb kb add` runs every check here too.",
    "- Short answers: the answer first in one to five lines, then the source. No deliverables; keep the Status: and "
    "Next: lines of STATE.md current.",
    "- `awb gate` before every commit (it looks for secrets only here).",
)
"""The rules of an ask project (awb/askkind.py), its CLAUDE.md after the import of the Workbench rules."""


def _claude_ask(code: str) -> str:
    """The project CLAUDE.md of an ask project: the owner's standing question session about how TCP behaves."""
    return (
        "# %s\n\n"
        "The ask session of the Architect Workbench: the owner asks short questions about how T Cloud Public (TCP) "
        "behaves. Goal and kind are in SCOPE.md.\n\n"
        "The Workbench rules apply here and override every other instruction file on this host:\n\n"
        "@%s\n\n"
        "In this project:\n\n"
    ) % (code, _rules_ref()) + "\n".join(ASK_LINES) + "\n"


WORKFLOWS_INSTALLED = "/opt/tcp-awb/src/workflows"
"""Where a project session finds the Workbench's workflows: the installed release (deploy.OPT / "src" links to
releases/<commit>), the folder the tool guard compares a Workflow scriptPath with (T6, 2026-10-27; the template named
/opt/tcp-awb/workflows before, a path no release creates)."""
FX_REVIEW_LINE = (
    "- The final text gets its own review and it costs less (RV2): `awb review init` and `awb review claims` on it, "
    "then Workflow with scriptPath `" + WORKFLOWS_INSTALLED + "/review.js` and args {..., after_fx: true} (the "
    "platform lenses and the partner lens only), then `awb review pass`. The final check stands in for the request "
    "check and the blind verification while the final text is unchanged; after an edit the full review applies.")
LEVEL_1 = (
    "Level 1, \"ревью\" or \"review\": the regular review, the Workflow runs of `" + WORKFLOWS_INSTALLED
    + "/review.js` (the lenses) and `" + WORKFLOWS_INSTALLED + "/request-check.js` (the request check), each by "
    "its full path, on your own model and without a confirmation. It gives findings only and never blocks a put.")
REVIEW_L1 = REVIEW_ON_WORD + " " + LEVEL_1
REVIEW_L1_OLD = REVIEW_ON_WORD + " " + (
    "Level 1, \"ревью\" or \"review\": the regular review, the lenses of `workflows/review.js` and the request "
    "check of `workflows/request-check.js`, on your own model and without a confirmation. It gives findings only "
    "and never blocks a put.")
"""The level 1 line before 2026-12-02: a relative path the tool guard refuses as a Workflow scriptPath (docs class);
`awb projects sync` turns it into REVIEW_L1 (rulesync.CLAUDE_FIXES)."""
FX_MODEL_LABEL = "Fable 5.2"
"""The model the alias `fable` of `workflows/final-check.js` resolves to now (its MODEL_LABEL; a test holds the two
together). It moves with the alias: 5.1 until 2026-11-30 (tcp-xjg4 ask 2026-11-30-tcp-xjg4-5)."""
_LEVEL_2 = (
    "- Level 2, \"глубокое ревью\" or \"deep review\" (also \"финальная вычитка\" or \"final check\"): the final "
    "pass of `workflows/final-check.js` on %s at effort max. Neither level runs on its own or as part of "
    "another step. It may name a deliverable; else take the latest file of deliverables/ that is not `*.final.md` "
    "and not a translation (`*.de.md`, `*.ru.md`).")
LEVEL_2 = _LEVEL_2 % FX_MODEL_LABEL
LEVEL_2_OLD = tuple(_LEVEL_2 % label for label in ("Fable 5.1",))
"""The line with each earlier label: `awb projects sync` turns it into LEVEL_2 (rulesync.CLAUDE_FIXES)."""
LEVEL_2_RUN = (
    "- Before level 2 say the cost in one line (about 200-300k tokens, 10-15 minutes) and wait for one word. Then "
    "run Workflow with scriptPath `" + WORKFLOWS_INSTALLED + "/final-check.js` and args {project: this folder, "
    "deliverable: deliverables/<name>, date: today}. After it show the path of the final text, the summary of the "
    "table and the open points; add the open points to OPEN.md under the heading \"Final check (FX, DATE)\".")
FINAL_CHECK_SECTION = (
    "## Review levels\n\n"
    + REVIEW_L1 + "\n" + LEVEL_2 + "\n" + LEVEL_2_RUN + "\n" + FX_REVIEW_LINE + "\n"
)
"""The review section of a project CLAUDE.md (task GT, 2026-10-27): two levels with fixed names, started by his
phrase only. `awb projects sync` adds it to an older project (rulesync.CLAUDE_ADD) and turns the FX section of
before into it (rulesync.CLAUDE_FIXES)."""
FX_HEADING_OLD = "## Final check (FX)"
FX_PHRASE_OLD = (
    "- Only on his phrase \"финальная вычитка\" or \"final check\", never on your own and never as part of another "
    "step. It may name a deliverable; else take the latest file of deliverables/ that is not `*.final.md` and not a "
    "translation (`*.de.md`, `*.ru.md`).")
FX_SCRIPT_LINE = (
    "- First one line: it runs Fable 5.1 at effort max, costs about 200k tokens and 10-15 minutes. Wait for one word. "
    "Then run Workflow with scriptPath `" + WORKFLOWS_INSTALLED + "/final-check.js` and args {project: this folder, "
    "deliverable: deliverables/<name>, date: today}.")
FX_AFTER_OLD = (
    "- After it show the path of the final text, the summary of the table and the open points. Add the open points "
    "to OPEN.md under the heading \"Final check (FX, DATE)\".")
"""The lines of the FX section until task GT; rulesync turns them into the review levels."""


SETTINGS_FILE = ".claude/settings.json"

BIND_FILE = ".git/awb-key-token"
"""K4: the key token of a project, written at spawn (the work user, mode 640, inside .git so git never tracks it;
.git gets the folder's own 750 so the owner reads it as he reads OPEN.md). The owner's grant records it; the key
service takes a session's project from the token it presents, never from the code the request names. The place
guard keeps the sessions of other projects out of the folder."""
_KEY_TOKEN_RE = re.compile(r"^[0-9a-f]{64}$")


def _side_main_git(folder: Path) -> Path | None:
    """B-116: the .git folder of the project whose side session's worktree `folder` is (`<project>/.side/NAME`,
    awb/side.py), so the worktree presents its project's key token. Only when the worktree's git link and its
    commondir lead into that project's own .git (receipt._side_git) and the project is an active or parked project of
    the register whose folder is right under the projects root; None for anything else."""
    from awb import receipt

    folder = Path(os.path.abspath(folder))
    main = receipt._side_git(folder, folder / ".git")
    if main is None:
        return None
    project = main.parent
    try:
        p = _config.paths()
        if project.parent.resolve() != p.projects_root.resolve():
            return None
        if not any(pr.code == project.name and Path(pr.path).resolve() == project.resolve()
                   and pr.state in LIVE_STATES for pr in load(p)):
            return None
    except (OSError, ValueError, RuntimeError, ProjectError):
        return None
    return main


def read_key_token(folder: Path) -> str | None:
    """The key token of the project in `folder`; None when there is none, it is a link or not 64 hex digits. A side
    session's worktree of a project (its .git is a file) reads the token of its project (B-116, _side_main_git)."""
    path = Path(folder) / BIND_FILE
    git = Path(folder) / ".git"
    if not git.is_symlink() and git.is_file():
        main = _side_main_git(Path(folder))
        if main is None:
            return None
        path = main / Path(BIND_FILE).name
    try:
        fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
    except OSError:
        return None
    try:
        if not stat.S_ISREG(os.fstat(fd).st_mode):
            return None
        text = os.read(fd, 128).decode("ascii", "replace").strip()
    except OSError:
        return None
    finally:
        os.close(fd)
    return text if _KEY_TOKEN_RE.match(text) else None


def write_key_token(folder: Path) -> str:
    """Write a new key token into the .git of `folder` (never over one that is there); the token. A side session's
    worktree (its .git is a file) never writes one: it presents its project's token (B-116)."""
    import secrets

    git = Path(folder) / ".git"
    if git.is_symlink() or not git.is_dir():
        raise FileNotFoundError("the project folder has no .git of its own")
    os.chmod(git, (os.stat(git).st_mode & 0o7777) | 0o750)
    token = secrets.token_hex(32)
    fd = os.open(Path(folder) / BIND_FILE, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o640)
    try:
        os.fchmod(fd, 0o640)
        os.write(fd, (token + "\n").encode("ascii"))
    finally:
        os.close(fd)
    return token


def _settings() -> str:
    """The client settings of a project: the six Workbench hooks, run as `sys.executable -m awb hook NAME`, so
    that a project has them before the seal exists. The interpreter is written without a home path. On a sealed
    host only the installed command passes (hooks.command_prefix): anything else refuses the project."""
    import json

    from awb import hooks as _hooks

    try:
        prefix = _hooks.command_prefix()
    except _hooks.ForeignPrefix as err:
        raise ProjectError("%s; nothing was created" % err) from None
    data = _hooks.client_settings(prefix)
    data["permissions"] = {"additionalDirectories": [WORKFLOWS_INSTALLED]}
    return json.dumps(data, indent=2) + "\n"


def add_workflows_dir(folder: Path) -> bool:
    """WORKFLOWS_INSTALLED in permissions.additionalDirectories of the client settings of the project (or side
    worktree) `folder` (B-118, ask 2026-11-27-tcp-bj3o-3): the Workflow tool takes a scriptPath only in a folder the
    session can read, so without it no review level 1 or 2 starts. Every other key and every hook stays. True when
    it changed. Raises OSError for a missing file, a link on the way or a file with a second name, ValueError for
    settings of another shape."""
    flags = os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW
    top = os.open(os.path.abspath(folder), os.O_RDONLY | os.O_DIRECTORY)
    try:
        sub = os.open(".claude", flags, dir_fd=top)
    finally:
        os.close(top)
    try:
        fd = os.open("settings.json", os.O_RDWR | os.O_NOFOLLOW | os.O_NONBLOCK, dir_fd=sub)
    finally:
        os.close(sub)
    try:
        st = os.fstat(fd)
        if not stat.S_ISREG(st.st_mode) or st.st_nlink != 1:
            raise OSError("the settings file is no single regular file")
        fcntl.flock(fd, fcntl.LOCK_EX)
        raw = b""
        while piece := os.read(fd, 65536):
            raw += piece
            if len(raw) > 1024 * 1024:
                raise OSError("the settings file is too large")
        data = json.loads(raw.decode("utf-8"))
        if not isinstance(data, dict):
            raise ValueError("the settings are no object")
        perms = data.setdefault("permissions", {})
        if not isinstance(perms, dict):
            raise ValueError("permissions is no object")
        dirs = perms.setdefault("additionalDirectories", [])
        if not isinstance(dirs, list):
            raise ValueError("additionalDirectories is no list")
        if WORKFLOWS_INSTALLED in dirs:
            return False
        dirs.append(WORKFLOWS_INSTALLED)
        out = (json.dumps(data, indent=2) + "\n").encode("utf-8")
        os.lseek(fd, 0, os.SEEK_SET)
        os.ftruncate(fd, 0)
        while out:
            out = out[os.write(fd, out):]
        return True
    finally:
        os.close(fd)


OPAQUE_DIR = "input/opaque"
GITIGNORE = "# written by awb inbox take: files the commit gate cannot read stay out of git\n%s/\n" % OPAQUE_DIR
DISK_IMAGE_SUFFIXES = ("vhdx", "vhd", "qcow2", "vmdk", "img", "iso", "raw", "ova")
"""Disk images stay out of git in every project (tcp-bytg 2026-11-21: git add began hashing a 9.6 GB VHDX under
evidence/ and had to be stopped and its index lock removed). The lines go into the project's own exclude file
.git/info/exclude, which git reads like a .gitignore but never tracks: the spawn writes them and `awb projects sync`
adds what an older project lacks (ignore_disk_images), and no commit of the project changes."""
IMAGE_IGNORE_NOTE = "# disk images and winlab transfer parts stay out of git (awb, tcp-bytg 2026-11-21)"
IMAGE_EXCLUDE = Path(".git") / "info" / "exclude"


def _any_case(suffix: str) -> str:
    """A glob of `*.suffix` in any case (git matches case-sensitively): vhdx -> *.[vV][hH][dD][xX]."""
    return "*." + "".join("[%s%s]" % (c.lower(), c.upper()) if c.isalpha() else c for c in suffix)


IMAGE_IGNORE_LINES = tuple(_any_case(s) for s in DISK_IMAGE_SUFFIXES) + ("*.awb-part",)
"""The exclude lines of the disk images in any case and of a part of a winlab transfer (FILE.awb-part)."""


WORKFLOWS_RELEASES = "/opt/tcp-awb/releases"
"""The real folder behind WORKFLOWS_INSTALLED (src links to releases/<commit>). The client resolves a Workflow
scriptPath to its real path before it checks that the session may read it, so the added folder src/workflows alone
is refused ("scriptPath must be a script path this tool returned, or a file you can already read", tcp-xjg4 ask
2026-12-01-tcp-xjg4-1). It goes into .claude/settings.local.json of the project, which git never tracks."""
LOCAL_SETTINGS = "settings.local.json"
LOCAL_SETTINGS_EXCLUDE = "/.claude/settings.local.json"


def add_releases_dir(folder: Path) -> bool:
    """WORKFLOWS_RELEASES in permissions.additionalDirectories of .claude/settings.local.json of the project (or side
    worktree) `folder`, the file created when missing, every other key kept; the file is named in .git/info/exclude
    when .git is a folder. True when the settings changed. Raises OSError for a missing .claude, a link on the way or
    a file with a second name, ValueError for settings of another shape."""
    flags = os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW
    top = os.open(os.path.abspath(folder), os.O_RDONLY | os.O_DIRECTORY)
    try:
        sub = os.open(".claude", flags, dir_fd=top)
        try:
            git = os.open(".git", flags, dir_fd=top)
        except OSError:
            git = None
    finally:
        os.close(top)
    if git is not None:
        try:
            try:
                os.mkdir("info", 0o750, dir_fd=git)
            except FileExistsError:
                pass
            info = os.open("info", flags, dir_fd=git)
        finally:
            os.close(git)
        try:
            efd = os.open("exclude", os.O_RDWR | os.O_CREAT | os.O_NOFOLLOW | os.O_NONBLOCK, 0o640, dir_fd=info)
        finally:
            os.close(info)
        try:
            if not stat.S_ISREG(os.fstat(efd).st_mode):
                raise OSError("the exclude file is no regular file")
            fcntl.flock(efd, fcntl.LOCK_EX)
            raw = b""
            while piece := os.read(efd, 65536):
                raw += piece
            if LOCAL_SETTINGS_EXCLUDE not in raw.decode("utf-8", "replace").splitlines():
                os.lseek(efd, 0, os.SEEK_END)
                os.write(efd, (("" if not raw or raw.endswith(b"\n") else "\n") + LOCAL_SETTINGS_EXCLUDE
                               + "\n").encode("utf-8"))
        finally:
            os.close(efd)
    try:
        fd = os.open(LOCAL_SETTINGS, os.O_RDWR | os.O_CREAT | os.O_NOFOLLOW | os.O_NONBLOCK, 0o640, dir_fd=sub)
    finally:
        os.close(sub)
    try:
        st = os.fstat(fd)
        if not stat.S_ISREG(st.st_mode) or st.st_nlink != 1:
            raise OSError("the local settings file is no single regular file")
        fcntl.flock(fd, fcntl.LOCK_EX)
        raw = b""
        while piece := os.read(fd, 65536):
            raw += piece
            if len(raw) > 1024 * 1024:
                raise OSError("the local settings file is too large")
        data = json.loads(raw.decode("utf-8")) if raw.strip() else {}
        if not isinstance(data, dict):
            raise ValueError("the local settings are no object")
        perms = data.setdefault("permissions", {})
        if not isinstance(perms, dict):
            raise ValueError("permissions is no object")
        dirs = perms.setdefault("additionalDirectories", [])
        if not isinstance(dirs, list):
            raise ValueError("additionalDirectories is no list")
        if WORKFLOWS_RELEASES in dirs:
            return False
        dirs.append(WORKFLOWS_RELEASES)
        out = (json.dumps(data, indent=2) + "\n").encode("utf-8")
        os.lseek(fd, 0, os.SEEK_SET)
        os.ftruncate(fd, 0)
        while out:
            out = out[os.write(fd, out):]
        return True
    finally:
        os.close(fd)


def ignore_disk_images(folder: Path) -> bool:
    """IMAGE_IGNORE_LINES in .git/info/exclude of the project `folder` (the file and info/ created when missing);
    True when it changed. Every line there stays. Raises OSError for a .git that is no folder, a link anywhere on
    the way or a file with a second name."""
    flags = os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW
    top = os.open(os.path.abspath(folder), os.O_RDONLY | os.O_DIRECTORY)
    try:
        git = os.open(".git", flags, dir_fd=top)
    finally:
        os.close(top)
    try:
        try:
            os.mkdir("info", 0o750, dir_fd=git)
        except FileExistsError:
            pass
        info = os.open("info", flags, dir_fd=git)
    finally:
        os.close(git)
    try:
        fd = os.open("exclude", os.O_RDWR | os.O_CREAT | os.O_NOFOLLOW | os.O_NONBLOCK, 0o640, dir_fd=info)
    finally:
        os.close(info)
    try:
        st = os.fstat(fd)
        if not stat.S_ISREG(st.st_mode) or st.st_nlink != 1:
            raise OSError("the exclude file is no single regular file")
        fcntl.flock(fd, fcntl.LOCK_EX)
        raw = b""
        while piece := os.read(fd, 65536):
            raw += piece
            if len(raw) > 1024 * 1024:
                raise OSError("the exclude file is too large")
        text = raw.decode("utf-8")
        have = {line.strip() for line in text.splitlines()}
        missing = [line for line in IMAGE_IGNORE_LINES if line not in have]
        if not missing:
            return False
        add = "" if not text or text.endswith("\n") else "\n"
        add += "\n".join(([IMAGE_IGNORE_NOTE] if IMAGE_IGNORE_NOTE not in have else []) + missing) + "\n"
        os.lseek(fd, 0, os.SEEK_END)
        data = add.encode("utf-8")
        while data:
            data = data[os.write(fd, data):]
        return True
    finally:
        os.close(fd)


def _git(folder: Path, *args: str) -> None:
    cmd = ["git", "-c", "user.name=%s" % _GIT_NAME, "-c", "user.email=%s" % _GIT_EMAIL,
           "-c", "commit.gpgsign=false", "-c", "init.defaultBranch=main", *args]
    try:
        res = subprocess.run(cmd, cwd=folder, stdin=subprocess.DEVNULL, capture_output=True, timeout=60)
    except (OSError, subprocess.SubprocessError) as exc:
        raise ProjectError("git %s failed: %s" % (args[0], exc.__class__.__name__)) from None
    if res.returncode != 0:
        raise ProjectError("git %s failed with exit code %d" % (args[0], res.returncode))


# --- public -------------------------------------------------------------------------------------------------

def known_tags() -> list[str]:
    """The tags of rules/tags.txt, the only ones a project may carry."""
    from awb import ledger
    try:
        return ledger.load_tags()
    except ledger.LedgerError:
        raise ProjectError("rules/tags.txt cannot be read, nothing was created") from None


_known_tags = known_tags         # kept for the web adapters still deployed outside the repository


def _winlab_offer(tags, goal: str) -> bool:
    from awb import winlab

    return winlab.windows_migration(tags, goal)


def spawn(p: _config.Paths, kind: str, goal: str, customer: str | None, register_path: Path,
          tags: list[str] = (), from_outbox: bool = False, code: str | None = None,
          tenant: str | None = None, new_customer: bool = False, review_tier: int | None = None) -> Project:
    """Create, commit and register a sealed tcp- project. Refuses before anything is written. Tags come from
    rules/tags.txt (T-03). With `from_outbox` the sanitised copies waiting in the outbox of the customer move into
    input/ and go into the first commit (T-14). `code` takes a code reserved before (the web creation keeps it
    with its request id); a reserved code that is registered already is refused. With `new_customer` the customer
    is the one issued with the project (CUST- and the four characters of `code`): it has no form in the register
    yet, so only its shape is checked."""
    kind = LEGACY_KINDS.get(kind, kind)
    if kind not in ALL_KINDS:
        raise ProjectError("unknown project kind, use one of: %s" % ", ".join(ALL_KINDS))
    if kind == ASK_KIND and (new_customer or from_outbox or tenant is not None
                             or customer not in (None, "", NO_CUSTOMER)):
        raise ProjectError("an ask project has no customer, no outbox copies and no tenant line, nothing was created")
    if review_tier is not None and review_tier not in REVIEW_TIERS:
        raise ProjectError("the review tier is 1, 2 or 3")
    if tenant is not None and not (tenant_access(kind) and re.fullmatch(_codes.NOT_A_PROJECT + r"[a-z][a-z0-9-]{1,30}", tenant)):
        raise ProjectError("a tenant alias reads like test-1 and belongs to a project, not a query")
    goal = _clean_goal(goal)
    tags = _clean_tags(tags)
    known = known_tags()
    for n, tag in enumerate(tags, start=1):
        if tag not in known:
            raise ProjectError("tag %d is not in rules/tags.txt; add it there first" % n)
    try:
        from awb import check as _check_mod
    except ImportError:          # no name check is run here: the customer code is looked up in the register alone
        _check_mod = None
    if new_customer:
        if not (isinstance(customer, str) and customer != NO_CUSTOMER and _is_customer(customer)):
            raise ProjectError("customer must be a top-level CUST code")
    else:
        customer = _check_customer(customer, register_path, p, _check_mod)
    if not RULES_FILE.is_file():
        raise ProjectError("the Workbench rules file is missing, nothing was created")
    waiting: list[Path] = []
    if from_outbox:
        if customer == NO_CUSTOMER:
            raise ProjectError("--from-outbox needs a customer, nothing was created")
        box = p.outbox / customer
        waiting = sorted(f for f in box.iterdir() if f.is_file()) if box.is_dir() else []
        if not waiting:
            raise ProjectError("the outbox of %s holds no file, nothing was created" % customer)

    with locked(p):
        rows = load(p)
        taken = {r.code for r in rows}
        if code is None:
            code = _codes.new_project_code(PLATFORM, taken)
        elif not re.fullmatch(r"%s-%s" % (PLATFORM, _codes.PROJECT_ID), code) or code in taken:
            raise ProjectError("the reserved project code is already registered")
        if any(r.code == code for r in rows):
            raise ProjectError("project %s is already registered" % code)
        folder = p.projects_root / code
        if any(c in str(folder) for c in "\t\n\r"):
            raise ProjectError("the projects root cannot be written to the project register")
        created = date.today().isoformat()
        files = {
            "SCOPE.md": _scope(code, kind, customer, tags, goal, created, tenant, review_tier),
            "STATE.md": _state(code),
            "OPEN.md": _open(code),
            "RESOURCES.md": _resources(code),
            "CLAUDE.md": (_claude_ask(code) if kind == ASK_KIND
                          else _claude(code, kind, customer, _winlab_offer(tags, goal))),
            SETTINGS_FILE: _settings(),
        }
        if files["CLAUDE.md"].count("\n") > MAX_CLAUDE_LINES:
            raise ProjectError("CLAUDE.md would be longer than %d lines" % MAX_CLAUDE_LINES)
        p.projects_root.mkdir(parents=True, exist_ok=True)
        try:
            folder.mkdir(mode=0o750)
        except FileExistsError:
            raise ProjectError("project folder %s already exists" % code) from None
        try:
            for name, text in files.items():
                (folder / name).parent.mkdir(exist_ok=True)
                (folder / name).write_text(text, encoding="utf-8")
            for sub in SUBFOLDERS:
                (folder / sub).mkdir()
                (folder / sub / ".gitkeep").write_bytes(b"")
            for f in waiting:
                if (folder / "input" / f.name).exists():
                    raise ProjectError("two outbox files would land under one name in input/")
                shutil.copy2(f, folder / "input" / f.name)
            _git(folder, "init", "-q")
            ignore_disk_images(folder)
            _git(folder, "config", "user.name", _GIT_NAME)
            _git(folder, "config", "user.email", _GIT_EMAIL)
            # every commit of the project goes through the gate, its self-test first; the hook is there before the
            # first git add, so a spawn that carries outbox copies commits them through it. A project without the
            # gate is not created.
            from awb import gate as _gate
            try:
                _gate.install_hook(folder)
            except _gate.GateError as err:
                raise ProjectError("the commit gate could not be installed (%s), nothing was created" % err) from None
            write_key_token(folder)
            _git(folder, "add", "-A")
            try:
                _git(folder, "commit", "-q", *([] if waiting else ["--no-verify"]), "-m",
                     "Spawn %s, a sealed %s project" % (code, kind))
            except ProjectError:
                if not waiting:
                    raise
                raise ProjectError("the commit gate refused the outbox copies, nothing was created; run awb gate on "
                                   "the files of the outbox") from None
            project = Project(code=code, kind=kind, customer=customer, platform=PLATFORM, path=str(folder),
                              memory_key=memory_key(folder), state="active", created=created)
            _save(p, rows + [project])
        except BaseException:
            shutil.rmtree(folder, ignore_errors=True)
            raise
        for f in waiting:                    # moved, not copied: the copy in input/ is committed, the box empties
            f.unlink()
    project.folder_note = bucket_folder(code)
    return project


def bucket_folder(code: str) -> str:
    """The project's folder `<YYYY-MM>/<code>/` with in/ in the owner bucket (results lie flat in it, 2026-12-05), made by the key service (op
    owner_folder: the service holds the bucket key, the caller never does). Never refuses: when the service cannot
    be reached the line says so, and the first take or `awb bucket folder CODE` makes the folder later."""
    later = "the first take or awb bucket folder %s makes it" % code
    try:
        from awb import hooks as _hooks         # the core imports no awb.tcp: the request of hooks, the socket of keys
        sock = Path(os.environ.get(_hooks.KEYS_SOCKET_ENV) or _hooks.KEYS_SOCKET)
        answer = _hooks.keys_call({"op": "owner_folder", "project": code}, sock, timeout=30)
    except Exception:                      # the key service is down or not installed: never a stop
        return "bucket folder not made (key service not reached); %s" % later
    folder = answer.get("folder") if answer.get("ok") else None
    if not (isinstance(folder, str) and re.fullmatch(r"[0-9]{4}-[0-9]{2}/%s/" % re.escape(code), folder)):
        why = answer.get("kind") or "refused"
        return "bucket folder not made (%s); %s" % (why if why in ("locked", "refused", "rate") else "refused", later)
    return "bucket folder %s%s with in/" % (folder, "" if answer.get("created") else " (there already)")


CLOSED_HEADING = re.compile(
    r"(?<!\bbe )(?<!\bnot )(?<!\bwhen )(?<!\bonce )(?<!\buntil )(?<!\bif )(?<!\bget )"
    r"\b(?:closed|done|erledigt|abgeschlossen)\b", re.IGNORECASE)
"""A heading of OPEN.md with one of these words marks the items below it as settled (PD4). C-09: the word stands
alone (no "undone", no "abgeschlossene") and not after "be", "not", "when", "once", "until", "if" or "get": "to be
done before the workshop" settles nothing."""


def open_bullets(text: str) -> list[str]:
    """The lines of an OPEN.md text that start with "- " and count as open: the items under a heading whose text
    contains closed, done, erledigt or abgeschlossen (any case) are settled and left out, down to the next heading
    of the same or a higher level."""
    out: list[str] = []
    skip_level = 0                      # 0: not inside a closed section, else the level of its heading
    for line in text.splitlines():
        m = re.match(r"(#{1,6})\s+(.*)$", line)
        if m:
            level = len(m.group(1))
            if skip_level and level <= skip_level:
                skip_level = 0
            if not skip_level and CLOSED_HEADING.search(m.group(2)):
                skip_level = level
            continue
        if line.startswith("- ") and not skip_level:
            out.append(line)
    return out


def unsettled_bullets(text: str) -> list[str]:
    """The open bullets of an OPEN.md text without the settled ones: `open_bullets` less every item that starts
    with "[x]" (the rule of `_owner_items`, B-104). The board and the project API count and list these."""
    return [line for line in open_bullets(text) if not _plain(line[2:]).lower().startswith("[x]")]


def open_items(folder: Path) -> int:
    """Lines of OPEN.md that start with "- ": one open question or task each. Items below a heading that marks them
    closed or done are not counted (see `open_bullets`)."""
    try:
        text = (Path(folder) / "OPEN.md").read_text(encoding="utf-8")
    except OSError:
        return 0
    return len(open_bullets(text))


def _live_rows(folder: Path, *, strict: bool = False, dir_fd=None) -> list[dict[str, str]]:
    """The rows of the table in RESOURCES.md whose state is live or has no state that says otherwise (creating
    counts: a lab create that never finished may have made its resource), each as column -> cell."""
    try:
        path = Path(folder) / "RESOURCES.md" if dir_fd is None else "RESOURCES.md"
        text = _read_regular(path, dir_fd=dir_fd).decode("utf-8")
    except (OSError, UnicodeError):
        if strict:
            raise ProjectError("RESOURCES.md cannot be read; nothing deleted") from None
        return []
    head: list[str] | None = None
    live: list[dict[str, str]] = []
    for line in text.splitlines():
        cells = [_plain(c).lower() for c in line.strip().strip("|").split("|")] if line.strip().startswith("|") else None
        if cells is None:
            continue
        if head is None:
            head = cells
            continue
        if all(set(c) <= set("-: ") for c in cells):
            continue
        if len(cells) == len(head):
            row = dict(zip(head, cells))
            state = row.get("state", "")
        else:                   # a row of another width (a table of before the handle column): its state word
            state = next((c for c in cells if c in RESOURCE_STATES), "")
            row = {"handle": cells[0], "state": state}
        if state not in ("deleted", "kept", "not created"):
            live.append(row)
    if strict and (head is None or "state" not in head or not {"id", "handle"}.intersection(head)
                   or len(head) != len(set(head))):
        raise ProjectError("RESOURCES.md has no valid resource table; nothing deleted")
    return live


def live_resources(folder: Path) -> int:
    """The count of live rows of RESOURCES.md (see _live_rows)."""
    return len(_live_rows(folder))


ITEM_COMMAND = re.compile(r"\b(?:run|type|his terminal)\b[^`]*`(awb [^`]+)`", re.I)
LIVE_COMMAND = "awb cloud sweep"
"""The command that lists a live resource by handle; the row is marked deleted or kept in RESOURCES.md after."""


def item_command(item: str) -> str | None:
    """The `awb ...` command an item of OPEN.md names for the owner: the first one in backticks after one of the
    words run, type or his terminal in the same item (UX3, 2026-11-11). A bare command name in prose or a command
    that is only mentioned gives none. Only fixed characters pass, so a mail carries no free text."""
    m = ITEM_COMMAND.search(item)
    if not m:
        return None
    cmd = " ".join(m.group(1).split()).rstrip(".:")
    return cmd if re.fullmatch(r"awb [a-z][a-z-]*( [A-Za-z0-9._:/=@-]+)*", cmd) else None


def open_item_lines(folder: Path) -> list[str]:
    """The open items of OPEN.md, one line each; the command an item names is added as `(run: ...)`."""
    try:
        text = (Path(folder) / "OPEN.md").read_text(encoding="utf-8")
    except OSError:
        return []
    out = []
    for line in open_bullets(text):
        item = _plain(line[2:])
        cmd = item_command(item)
        out.append("open: %s%s" % (item, " (run: %s)" % cmd if cmd else ""))
    return out


def live_resource_lines(folder: Path) -> list[str]:
    """The live rows of RESOURCES.md, one line each: handle, type, state and the command that lists it. Never the
    platform id."""
    return ["live: %s (%s, %s) (run: %s)" % (r.get("handle") or "-", r.get("type") or "-", r.get("state") or "-",
                                             LIVE_COMMAND) for r in _live_rows(folder)]


OWNER_MAIL_COMMANDS = (("keys", "unlock"), ("vault", "unlock"), ("unlock",), ("projects", "kind"), ("projects", "delete"),
                       ("close",), ("cloud", "sweep"), ("import",), ("build", "show"), ("build", "retry"),
                       ("build", "widen"))
"""The commands an owner mail may carry, by their first words. OPEN.md is a session's file: a mail runs only what
the owner's own steps are, never any `awb SUB ARGS` a session wrote."""


def mailable_command(item: str) -> str | None:
    """The command of an owner item when it is clean and on the allow list, else None."""
    cmd = item_command(item)
    if cmd is None:
        return None
    words = cmd.split()[1:]
    return cmd if any(tuple(words[:len(a)]) == a for a in OWNER_MAIL_COMMANDS) else None


def mail_owner_commands_all(p: _config.Paths, send=None) -> int:
    """`mail_owner_commands` for every active project: run by the owner's timer (`awb build nudge`), never in the
    session hook, where the key service refuses the work user. Returns the count sent."""
    sent = 0
    for r in load(p):
        if r.state == "active":      # a parked project has nothing for the owner
            sent += mail_owner_commands(p, Path(r.path), send)
    return sent


def mail_owner_commands(p: _config.Paths, folder: Path, send=None) -> int:
    """P8 of F3: one mail through the key service's notify for every owner item of OPEN.md that names a command
    for him, once per item. The body is the project code, the item and the command; the item passed the commit
    gate. The mark (a hash of the item) is written only when the mail was sent, in `<code>.mailed` beside the
    ledger drafts, so a mail that failed is tried at the next stop. Returns the count sent."""
    import hashlib

    code = Path(folder).name
    try:
        text = (Path(folder) / "OPEN.md").read_text(encoding="utf-8")
    except OSError:
        return 0
    mark = p.ledger / ".drafts" / (code + ".mailed")
    try:
        done = set(mark.read_text(encoding="utf-8").split())
    except OSError:
        done = set()
    if send is None:
        import importlib

        keys = importlib.import_module("awb.tcp.keys")      # the core reaches the platform package this way

        def send(subject: str, message: str) -> bool:
            return keys.send_mail(subject, message) == "sent"
    sent = 0
    items = _owner_items(text)
    from awb import ledger
    for item in items:
        cmd = mailable_command(item)
        key = hashlib.sha256(item.encode("utf-8")).hexdigest()[:16]
        if cmd is None or key in done:
            continue
        body = "Project %s waits on you. Item: %s\nAs the owner in your terminal:\n%s\n" % (code, item, cmd)
        try:
            ok = bool(send("Workbench %s: a command waits on you" % code, body))
        except Exception:
            ok = False
        if ok:
            done.add(key)
            sent += 1
    if sent:
        mark.parent.mkdir(parents=True, exist_ok=True)
        mark.write_text("\n".join(sorted(done)) + "\n", encoding="utf-8")
    return sent


def close(p: _config.Paths, code: str, force: bool = False) -> Project:
    """Set a project's state to closed (T-24). Refused while OPEN.md holds items or RESOURCES.md lists a resource
    that is not deleted or kept, unless `force`. Closing a closed project changes nothing."""
    if not isinstance(code, str) or not _codes.is_project_code(code):
        raise ProjectError("not a project code")
    if not force:
        row = next((r for r in load(p) if r.code == code), None)
        if row is not None and row.state != "closed":
            items, live = open_items(Path(row.path)), live_resources(Path(row.path))
            if items or live:
                raise ProjectError("project %s has %d open item(s) in OPEN.md and %d live resource(s) in "
                                   "RESOURCES.md; settle them or close with --force" % (code, items, live))
    done = None
    with _locked(p):
        rows = load(p)
        for i, pr in enumerate(rows):
            if pr.code == code:
                if pr.state == "deleted":
                    return pr
                if pr.state != "closed":
                    rows[i] = _replace(pr, state="closed")
                    _save(p, rows)
                    _park_write(p, code, None)
                done = rows[i]
                break
    if done is None:
        raise ProjectError("project %s is not registered" % code)
    done.fingerprint_note = write_fingerprint(p, done)
    return done


def write_fingerprint(p: _config.Paths, project: Project) -> str:
    """Write the fingerprint of a closed project's deliverables to the shared side, so that the owner's send gate
    can check a file against them when the owner cannot read the folder (the work user's umask gives it mode 700).
    Never refuses: the line says what was done."""
    from awb import review as _review

    try:
        n = _review.write_fingerprint(Path(project.path), _review.fingerprint_path(p, project.code))
    except Exception:          # never a stop: the gate refuses for a closed project it cannot read without one
        return ("fingerprint not written: this user cannot read the deliverables of %s or write the shared side; "
                "run awb close %s as the work user" % (project.code, project.code))
    from awb import fppin

    return "fingerprint of %d deliverable(s) written; %s" % (n, fppin.pin(p, project.code))


def _park_rows(p: _config.Paths) -> dict[str, tuple[str, str]]:
    try:
        text = (p.shared / PARK_FILE).read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError):
        return {}
    out: dict[str, tuple[str, str]] = {}
    for line in text.splitlines():
        cells = line.split("\t")
        if len(cells) == 3 and _codes.is_project_code(cells[0]) and _DATE_RE.fullmatch(cells[1]):
            out[cells[0]] = (cells[1], cells[2])
    return out


def park_info(p: _config.Paths, code: str) -> tuple[str, str] | None:
    """(since, reason) of a parked project from <shared>/parked.tsv; None without a row (the reason may be empty)."""
    return _park_rows(p).get(code)


def _park_write(p: _config.Paths, code: str, row: tuple[str, str] | None) -> None:
    """Set or (row None) remove the line of `code` in parked.tsv, atomically, mode 640. Call under `locked`."""
    rows = _park_rows(p)
    if row is None:
        if code not in rows:
            return
        del rows[code]
    else:
        rows[code] = row
    target = p.shared / PARK_FILE
    data = "".join("%s\t%s\t%s\n" % (c, v[0], v[1]) for c, v in sorted(rows.items())).encode("utf-8")
    target.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(prefix=".%s." % target.name, suffix=".tmp", dir=target.parent)
    try:
        os.fchmod(fd, 0o640)
        with os.fdopen(fd, "wb") as fh:
            fh.write(data)
            fh.flush()
            os.fsync(fh.fileno())
        os.replace(tmp, target)
    except BaseException:
        try:
            os.unlink(tmp)
        except OSError:
            pass
        raise


def _clean_reason(reason) -> str:
    if reason is None:
        return ""
    if not isinstance(reason, str):
        raise ProjectError("reason must be text")
    reason = " ".join(reason.split())
    if not reason:
        return ""
    if len(reason) > MAX_REASON:
        raise ProjectError("reason is longer than %d characters" % MAX_REASON)
    if not _REASON_RE.fullmatch(reason):
        raise ProjectError("reason takes letters, digits, spaces and . , ; : ( ) / + - only")
    return reason


def park(p: _config.Paths, code: str, reason: str | None = None, today: date | None = None
         ) -> tuple[Project, str]:
    """Park an active project: the row's state becomes parked and <shared>/parked.tsv keeps the date and the reason.
    Folder, grants, bucket folder and tenants stay as they are. Returns (row, the state before). Parking a parked
    project changes the reason only when one is given."""
    if not isinstance(code, str) or not _codes.is_project_code(code):
        raise ProjectError("not a project code")
    reason = _clean_reason(reason)
    with _locked(p):
        rows = load(p)
        idx = next((i for i, r in enumerate(rows) if r.code == code), None)
        if idx is None:
            raise ProjectError("project %s is not registered" % code)
        before = rows[idx].state
        if before not in LIVE_STATES:
            raise ProjectError("project %s is %s, only an active project is parked" % (code, before))
        since = (today or date.today()).isoformat()
        if before == "active":
            rows[idx] = _replace(rows[idx], state="parked")
            _save(p, rows)
            _park_write(p, code, (since, reason))
        elif reason:
            _park_write(p, code, ((park_info(p, code) or (since, ""))[0], reason))
    return rows[idx], before


def unpark(p: _config.Paths, code: str) -> tuple[Project, str]:
    """Bring a parked project back to active and drop its line in parked.tsv. Returns (row, the state before)."""
    if not isinstance(code, str) or not _codes.is_project_code(code):
        raise ProjectError("not a project code")
    with _locked(p):
        rows = load(p)
        idx = next((i for i, r in enumerate(rows) if r.code == code), None)
        if idx is None:
            raise ProjectError("project %s is not registered" % code)
        before = rows[idx].state
        if before not in LIVE_STATES:
            raise ProjectError("project %s is %s, only a parked project is unparked" % (code, before))
        if before == "parked":
            rows[idx] = _replace(rows[idx], state="active")
            _save(p, rows)
            _park_write(p, code, None)
    return rows[idx], before


def set_kind(p: _config.Paths, code: str, kind: str) -> tuple[Project, str]:
    """Switch a project between query and project. Returns (row, the kind before). The register row changes and
    the kind line of SCOPE.md follows when the folder can be written."""
    if not isinstance(code, str) or not _codes.is_project_code(code):
        raise ProjectError("not a project code")
    if kind not in ALL_KINDS:
        raise ProjectError("a project is a query or a project")
    with _locked(p):
        rows = load(p)
        idx = next((i for i, r in enumerate(rows) if r.code == code), None)
        if idx is None:
            raise ProjectError("project %s is not registered" % code)
        before = rows[idx].kind
        if rows[idx].state not in LIVE_STATES:
            raise ProjectError("project %s is not active" % code)
        if kind == ASK_KIND and before != ASK_KIND:
            ask_refusal(rows[idx])
        rows[idx] = _replace(rows[idx], kind=kind)
        _save(p, rows)
    scope = Path(rows[idx].path) / "SCOPE.md"
    try:
        text = scope.read_text(encoding="utf-8")
        new = re.sub(r"(?m)^- kind: .*$", "- kind: %s" % kind, text, count=1)
        if new != text:
            scope.write_text(new, encoding="utf-8")
    except OSError:
        pass
    return rows[idx], before


def ask_refusal(row: Project) -> None:
    """Refuse to make `row` an ask project: it has a customer or material came into it (awb/askkind.py)."""
    from awb import askkind

    if row.customer != NO_CUSTOMER:
        raise ProjectError("%s has a customer: an ask project never has one, nothing was changed" % row.code)
    if askkind.has_material(Path(row.path)):
        raise ProjectError("%s holds imported material in input/: an ask project never has any, nothing was changed"
                           % row.code)


def set_review_tier(p: _config.Paths, code: str, tier: int) -> tuple[Project, int]:
    """Set the review tier of an active project: the `- review-tier:` line of its SCOPE.md. Returns (row, the tier
    before). A review he asks for reads the line; a put never waits for it (task GT)."""
    if not isinstance(code, str) or not _codes.is_project_code(code):
        raise ProjectError("not a project code")
    if tier not in REVIEW_TIERS:
        raise ProjectError("the review tier is 1, 2 or 3")
    row = next((r for r in load(p) if r.code == code), None)
    if row is None:
        raise ProjectError("project %s is not registered" % code)
    if row.state not in LIVE_STATES:
        raise ProjectError("project %s is not active" % code)
    scope = Path(row.path) / "SCOPE.md"
    try:
        text = scope.read_text(encoding="utf-8")
        m = re.search(r"(?m)^- review-tier: *([123]) *$", text)
        before = int(m.group(1)) if m else DEFAULT_REVIEW_TIER
        line = "- review-tier: %d" % tier
        new = re.sub(r"(?m)^- review-tier: .*$", line, text, count=1) if m else (
            text.rstrip("\n") + "\n" + line + "\n")
        if new != text:
            scope.write_text(new, encoding="utf-8")
    except (OSError, UnicodeError):
        raise ProjectError("SCOPE.md of %s cannot be read or written from here" % code) from None
    return row, before


def delete(p: _config.Paths, code: str, holder=None) -> Project:
    """Remove the folder of a closed project and mark its row deleted. The row stays, so that the code is never
    handed out again and old ledger lines still name a known project. Refused for an active project, while
    RESOURCES.md lists a live resource, while a session holds it and for a folder that is not a plain folder of
    the projects root named like the code. Deleting a deleted project changes nothing."""
    import shutil

    if not isinstance(code, str) or not _codes.is_project_code(code):
        raise ProjectError("not a project code")
    with _locked(p):
        rows = load(p)
        idx = next((i for i, r in enumerate(rows) if r.code == code), None)
        if idx is None:
            raise ProjectError("project %s is not registered" % code)
        pr = rows[idx]
        if pr.state == "deleted":
            return pr
        if pr.state != "closed":
            raise ProjectError("project %s is active; close it first (awb close %s)" % (code, code))
        folder = Path(pr.path)
        try:
            if folder.parent.resolve() != p.projects_root.resolve() or folder.name != code:
                raise ProjectError("the folder of %s is not under the projects root; nothing deleted" % code)
            # Anchor both the inventory read and removal to opened directories. A renamed parent
            # must not redirect removal to a different tree.
            root_fd = os.open(p.projects_root, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
            try:
                try:
                    folder_fd = os.open(code, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW, dir_fd=root_fd)
                except FileNotFoundError:
                    folder_fd = None
                except OSError:
                    raise ProjectError("the folder of %s is not a plain folder; nothing deleted" % code) from None
                try:
                    if folder_fd is not None:
                        identity = os.fstat(folder_fd)
                        live = len(_live_rows(folder, strict=True, dir_fd=folder_fd))
                        if live:
                            raise ProjectError("project %s lists %d live resource(s) in RESOURCES.md; delete them in "
                                               "the cloud first" % (code, live))
                    if holder is not None and holder(code):
                        raise ProjectError("a live session holds %s; end it first" % code)
                    if folder_fd is not None:
                        current = os.stat(code, dir_fd=root_fd, follow_symlinks=False)
                        if (current.st_dev, current.st_ino) != (identity.st_dev, identity.st_ino):
                            raise ProjectError("the project folder changed; nothing deleted")
                        shutil.rmtree(code, dir_fd=root_fd)
                finally:
                    if folder_fd is not None:
                        os.close(folder_fd)
            finally:
                os.close(root_fd)
        except OSError:
            raise ProjectError("the project folder cannot be read or removed; deletion not recorded") from None
        rows[idx] = _replace(pr, state="deleted")
        _save(p, rows)
        return rows[idx]


def unregistered(p: _config.Paths) -> list[str]:
    """Folders named tcp-* under the projects root that the register does not know (T-98). A folder whose name
    is not a project code comes back as "a folder", because its name can carry anything."""
    known = {Path(r.path).name for r in load(p)}
    out = []
    try:
        with os.scandir(p.projects_root) as entries:
            for d in sorted(entries, key=lambda entry: entry.name):
                if (not d.name.startswith("tcp-") or not d.is_dir(follow_symlinks=False)
                        or d.name in NOT_PROJECTS or d.name in known):
                    continue
                out.append(d.name if _codes.is_project_code(d.name) else "a folder")
    except FileNotFoundError:
        return []
    except OSError:
        raise ProjectError("projects root cannot be read") from None
    return out


def record(p: _config.Paths, project: Project, done: str, tags: list[str] = (), outcome: str = "") -> None:
    """One ledger entry about a project: its start (T-23) or its close (T-24). Raises the errors of the ledger."""
    from awb import ledger
    ledger.add("other", done, project=project.code,
               customer=None if project.customer == NO_CUSTOMER else project.customer, tags=list(tags),
               outcome=outcome, p=p)


def open_session(p: _config.Paths, code: str, run=subprocess.call) -> int:
    """Start a session in a project as the work user in the current terminal (T5): `sudo -n -u WORK -H bash -lc
    'cd FOLDER && claude'`. The folder comes from the register. Refused as the work user, for an unknown or deleted
    code, without a work user, for a missing folder and where `sudo -n` is not allowed. Returns the session's exit
    code."""
    import shlex

    if _config.is_work_user():
        raise ProjectError("awb projects open runs on the owner side, not as the work user")
    if not isinstance(code, str) or not _codes.is_project_code(code):
        raise ProjectError("not a project code")
    pr = next((r for r in load(p) if r.code == code), None)
    if pr is None:
        raise ProjectError("project %s is not registered" % code)
    if pr.state == "deleted":
        raise ProjectError("project %s is deleted" % code)
    if not _config.work_user():
        raise ProjectError("no work user on this host: open the folder with claude yourself")
    folder = Path(pr.path)
    if folder.is_symlink() or not folder.is_dir():
        raise ProjectError("the folder of %s is missing" % code)
    return run(work_shell(run) + ["cd %s && claude" % shlex.quote(str(folder))])


def work_shell(run=subprocess.call) -> list[str]:
    """The argv that runs one shell line as the work user (`sudo -n -u WORK -H bash -lc`), after a check that
    `sudo -n` is allowed here. `awb projects open` starts a session through it and `awb start` spawns through it."""
    work = _config.work_user()
    if not work:
        raise ProjectError("no work user on this host")
    sudo = shutil.which("sudo")
    if not sudo:
        raise ProjectError("sudo -n is not allowed here: start the session from a shell of %s" % work)
    done = run([sudo, "-n", "-u", work, "true"], stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
               stderr=subprocess.DEVNULL)
    if getattr(done, "returncode", done) != 0:
        raise ProjectError("sudo -n is not allowed here: start the session from a shell of %s" % work)
    return [sudo, "-n", "-u", work, "-H", "bash", "-lc"]


WAITING_ITEMS = 5
"""The most owner items `awb projects open` shows for one project (the board shows as many)."""


def _plain(text: str) -> str:
    """A line of a file a session writes, for the owner's terminal: whitespace collapsed, control and format
    characters (ESC, C1, bidi marks) dropped, as `build.py` does for the agent's message."""
    return "".join(c for c in " ".join(text.split()) if unicodedata.category(c) not in ("Cc", "Cf"))


def _owner_items(text: str) -> list[str]:
    """The dash items of OPEN.md that wait on the owner: every item under a ## heading that names the owner and an
    item elsewhere that names him. Settled items are left out: those under a closed heading (the level rule of
    `open_bullets`) and every item that starts with "[x]"."""
    out: list[str] = []
    owner_section = False
    skip_level = 0                      # 0: not inside a closed section, else the level of its heading
    fence = ""                          # C-09: a "# comment" inside a fenced block is no heading
    for line in text.splitlines():
        marker = re.match(r"^\s*(`{3,}|~{3,})(.*)$", line)
        if fence:
            if marker and marker[1][0] == fence[0] and len(marker[1]) >= len(fence) and not marker[2].strip():
                fence = ""
            continue
        if marker:
            fence = marker[1]
            continue
        m = re.match(r"(#{1,6})\s+(.*)$", line)
        if m:
            level = len(m.group(1))
            if skip_level and level <= skip_level:
                skip_level = 0
            if not skip_level and CLOSED_HEADING.search(m.group(2)):
                skip_level = level
        if line.startswith("## "):
            owner_section = "owner" in line.lower()
            continue
        if line.startswith("- ") and not skip_level:
            item = _plain(line[2:])
            if item.lower().startswith("[x]"):
                continue
            if owner_section or re.search(r"\bowner\b", item, re.IGNORECASE):
                out.append(item)
    return out


def waiting(p: _config.Paths) -> list[dict]:
    """Every active project in register order with the Next: line of STATE.md and the owner items of OPEN.md (P4 of
    F3), as written, without the aged items (awb/ownerage.py)."""
    from awb import ownerage, owneranswer, status

    rows = []
    for r in load(p):
        if r.state != "active":
            continue
        folder = Path(r.path)
        try:
            nxt = status.lines((folder / "STATE.md").read_text(encoding="utf-8")).next
        except (OSError, UnicodeDecodeError):
            nxt = None
        try:
            text = (folder / "OPEN.md").read_text(encoding="utf-8")
            aged = ownerage.of_project(p, r.code, text)      # what waits on him no longer
            items = [i for i in _owner_items(text) if owneranswer.item_hash(i) not in aged]
        except (OSError, UnicodeDecodeError):
            items = []
        rows.append({"code": r.code, "kind": r.kind, "customer": r.customer, "next": nxt,
                     "owner": items[:WAITING_ITEMS], "more": max(0, len(items) - WAITING_ITEMS)})
    return rows


def waiting_lines(rows: list[dict]) -> list[str]:
    lines = []
    for i, row in enumerate(rows, start=1):
        lines.append("%d  %s  %s  %s" % (i, row["code"], row["kind"], row["customer"]))
        lines.append("   Next: %s" % (row["next"] or "none recorded yet"))
        for item in row["owner"]:
            lines.append("   owner: %s" % item)
        if row["more"]:
            lines.append("   owner: %d more in OPEN.md" % row["more"])
    return lines


def pick_session(p: _config.Paths, read=None, tty=None, run=subprocess.call) -> int:
    """`awb projects open` without a code: the active projects numbered with their Next: line and owner items; the
    number he types opens that project's session (`open_session`). Without a terminal the list is printed and
    nothing opens. An empty answer opens nothing."""
    import sys

    if _config.is_work_user():
        raise ProjectError("awb projects open runs on the owner side, not as the work user")
    rows = waiting(p)
    if not rows:
        print("no active project")
        return 0
    for line in waiting_lines(rows):
        print(line)
    if not (tty if tty is not None else (sys.stdin.isatty() and sys.stdout.isatty())):
        return 0
    print("number to open (empty: none): ", end="", flush=True)
    answer = (read or sys.stdin.readline)().strip()
    if not answer:
        return 0
    if not answer.isdigit() or not 1 <= int(answer) <= len(rows):
        print("awb projects: no project %s in the list" % answer[:8], file=sys.stderr)
        return 2
    return open_session(p, rows[int(answer) - 1]["code"], run=run)


# --- development notes held for a release ---------------------------------------------------------------

NOTE_JOURNAL = Path("/opt/tcp-awb/DEPLOYED")
_COMMIT_ID = re.compile(r"[0-9a-f]{40}")
_HELD_ID = re.compile(r"held-[0-9a-f]{16}")


def hold_note(p: _config.Paths, code: str, title: str | None, text: str, after: str) -> Path:
    """Store a note and a separate held notice, never an immediate devnote notice."""
    from awb import rulesync

    if not _codes.is_project_code(code):
        raise ProjectError("a note needs a project code")
    if not _COMMIT_ID.fullmatch(after):
        raise ProjectError("--after needs a full commit id of 40 lowercase hex characters")
    title = _devnote.clean_title(title or "development note")
    if not text.strip() or len(text.encode("utf-8")) > _devnote.MAX_TEXT:
        raise ProjectError("the note must be nonempty and at most %d bytes" % _devnote.MAX_TEXT)
    pr = _devnote._project(p, code)
    root = Path(pr.path)
    folder = root / _devnote.FOLDER
    if any(x.is_symlink() for x in (root, root / "notes", folder)):
        raise ProjectError("the notes folder of %s is a link" % code)
    folder.mkdir(parents=True, exist_ok=True)
    handle = "held-" + secrets.token_hex(8)
    path = folder / (handle + ".md")
    with path.open("x", encoding="utf-8") as fh:
        os.fchmod(fh.fileno(), 0o640)
        fh.write("# %s\n\n%s\n" % (title, text.strip("\n")))
    notices = _config.make_dir(rulesync.notices_dir(p), 0o750, shared=True)
    try:
        with (notices / (handle + ".json")).open("x", encoding="utf-8") as fh:
            os.fchmod(fh.fileno(), 0o640)
            json.dump({"project": code, "file": path.name, "after": after}, fh)
    except OSError:
        path.unlink()
        raise
    return path


def held_notes(p: _config.Paths) -> list[dict]:
    """Read only code, handle and commit fields; malformed notices carry no output."""
    from awb import rulesync

    out = []
    for path in sorted(rulesync.notices_dir(p).glob("held-*.json")):
        if path.is_symlink() or not _HELD_ID.fullmatch(path.stem):
            continue
        data = rulesync._read_mark(path)
        code, file, after = (data.get(k) for k in ("project", "file", "after"))
        if (isinstance(code, str) and _codes.is_project_code(code)
                and file == path.stem + ".md" and isinstance(after, str) and _COMMIT_ID.fullmatch(after)):
            out.append({"project": code, "file": file, "after": after})
    return out


def note_commits(journal: dict | None = None) -> set[str]:
    """Only a completed deploy supplies ancestry. An absent or incomplete journal keeps notes held."""
    if journal is None:
        try:
            journal = json.loads(NOTE_JOURNAL.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return set()
    if (not isinstance(journal, dict) or journal.get("state") != "done" or journal.get("pending")
            or journal.get("notes_ready") is False):
        return set()
    target = journal.get("target")
    commits = journal.get("commits", [target])
    if (not isinstance(commits, list) or target not in commits
            or not all(isinstance(c, str) and _COMMIT_ID.fullmatch(c) for c in commits)):
        return set()
    return set(commits)


def held_note_notices(p: _config.Paths, session_id: str | None, root: Path | None) -> list[str]:
    """Show eligible held notes once per project session, using the ordinary notes receipt."""
    from awb import rulesync

    if not session_id or root is None:
        return []
    commits = note_commits()
    mark_path = rulesync._mark(p, session_id)
    mark = rulesync._read_mark(mark_path)
    seen = [x for x in (mark.get("notes") or []) if isinstance(x, str)]
    lines = []
    for note in held_notes(p):
        file = note["file"]
        if (note["project"] != root.name or note["after"] not in commits or file in seen
                or not (root / _devnote.FOLDER / file).is_file()):
            continue
        lines.append("%s: note from development (%s/%s): read it first" % (root.name, _devnote.FOLDER, file))
        seen.append(file)
    if lines:
        mark["notes"] = seen[-200:]
        mark.setdefault("digest", rulesync.digest(root))
        rulesync._write_mark(mark_path, mark)
    return lines
