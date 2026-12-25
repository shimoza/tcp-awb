"""`awb owner status`: one list of everything that waits on the owner (UX review 2026-10-24, change 4).

The sources, read on the owner's side only:

- the owner items of OPEN.md of every active project (a parked project is a count, nothing more);
- the rows of presentations/work-profile/queue.tsv of the owner's repository whose who is owner
  (the file may be missing: then the rows are skipped);
- export-* folders in the owner's home with a file younger than 30 days and no file in the import history;
- the build runs that wait on him (asked, red, held, green), with the commands of `awb build nudge`;
- the last weekly publish of the dataset TCP Facts (task KS, awb-dataset-weekly.timer, Monday 06:00 UTC): a failed
  one is the item "dataset: weekly publish failed: <reason>" until a publish succeeds; a successful one is a note
  "dataset tcp-facts-<date>: N added, M amended, K retired" for 24 hours, so the 08:00 mail after it carries it.
- the last weekly refresh (awb-refresh-weekly.timer, Saturday 17:00 UTC, before the read tier of 19:00): a failed
  one is the item "refresh: weekly run failed: <reason>" until a run succeeds.
- the lab runs of the projects (task LR, awb/labruns.py) open for more than two hours or ended with failed
  deletes, with what is left (kinds only, never an id).
- the customer tenants in write mode (task TW, awb/tenantmode.py: the tenant_write line of keys.conf) with the day
  and the note of the switch, for as long as they stay there, and the command that switches each back.
- the last put of the codes file of his report workbook (`awb report --codes --put`, awb-report-codes.timer, every
  hour): a failed one is the item "reports: ..." with its reason until a put succeeds; it says
  "projects.csv older than 24 h" when the last good put is that old or there was none.
- the copies the timer awb-import-auto rebuilt by itself after an intake fix, or left with the reason (awb/redoauto.py,
  decision U1): a note for 24 hours, so the 08:00 mail after it carries it.
- the imports with failed files (awb/importfail.py, the intake logs of the outbox): "tcp-xxxx: import STAMP: N
  file(s) failed, no copy (F-...)" with `awb import CODE --redo STAMP`, until a redo writes the copies or 14 days.
- the open windows of his Windows lab machines (task WL, awb/winlab.py: winlab.json beside keys.conf) with the
  project and the end, until the window ends by itself or he closes it, and the command that closes each; a window
  that ends within an hour once more as "lab window of NAME for CODE ends in N min" with the open command that
  extends it (Q-0009); and every registered lab machine that is online (its tunnel answers on its loopback port with
  an SSH banner), one line each.

Each item is one line: the project code or the label, a few words, where it is done (project session, his terminal,
steering session) and a ready command block where one exists. Every text is shown as written: no name, data or secret
check inside (DMZ 4).

`awb owner status` and `awb owner status --record` pass record=True to `collect`: the items go into the wait history
(awb/ownerwaits.py) and each line ends with "waits N h".

A failed awb unit (awb/unitfail.py, OnFailure= of every unit of the seal, UX review 2026-12-21 fix 2) is the first
line of the list, "FAILED", until systemd says its next run succeeded; a copy goes to the dev view for development.

The open decisions of the build diary (build/OPEN.md of the owner's repository, UX review 2026-12-21 fix 8: D1 to D4
sat there for three days and one came back to him twice) are items of his list, each with its Default under it and a
handle to name it by: `decision open-417  the question  [steering session]  waits 96 h`. An entry is an open
decision when it names a Default and asks him (a question mark, the word decision, "until his yes", "on his word",
"until he says"); DONE, CLOSED or SETTLED in capitals settle it. He says the handle and "default" or his word to the
steering session, which writes the answer into the entry (`owner's word: "...", TIME`); an answered entry leaves his
list and stays on the dev view until the steering session has applied and settled it. Its hours count from the date
the entry starts with.

Ageing (his word of 2026-12-23, awb/ownerage.py): an owner item or a decision with a date that he has not answered
for ownerage.DAYS days leaves the list and every count. It is listed by `awb owner status --aged` alone, as "default in
force since DATE" (the session goes on with it, nothing is carried out because of it) or as "parked: needs his word
when it matters" (no default, or an act that cannot be taken back). It comes back when its text changes or with
`awb owner status --unpark CODE|HANDLE`. An owner item without a date waits ownerwaits.PARK_DAYS (21 days, his yes U5
of 2026-12-21) and is then listed under "parked". Failures, system items, asks and lab runs never age.

Important items never age and come first (`important_items`, the costliest and the oldest). A fact of today makes an item
important, no word in it: one money line per project whose resources live and bill (`money_items`, awb/liveres.py: the
open questions that name them merge into it), a day at most 14 days away, an answer to a customer that lies in the
project (one line per project, 30 days), a tenant in write mode and a lapsed login. A list of more than LIST_MAX lines
folds (`fold`): the ordinary questions of a project, the decisions and the failed deletes become one line each.
The 08:00 mail shows
three important items and one line with the counts; on a Monday one line on the week (`week_line`) and one question per
project with parked items (`parked_questions`).
"""
from __future__ import annotations

import datetime
import hashlib
import json
import os
import re
import shlex
import stat
import tempfile
from contextlib import contextmanager
from dataclasses import dataclass
from decimal import Decimal
from pathlib import Path

from awb import rulesdir
from awb import config
from awb import jsonlimit

WHERE_SESSION = "project session"
WHERE_TERMINAL = "his terminal"
WHERE_STEERING = "steering session"
TEXT_MAX = 110
PER_PROJECT = 5               # owner items shown per project; the others are counted
FIRST = 3                     # items `awb` with no argument prints
_DEV_START = ("owner (tooling)", "(tooling)", "steering:", "allow documentation host", "allow the documentation host")
_DEV_LEAD = re.compile(r"^(?:\[ \]\s*)?(?:[0-9]{4}-[0-9]{2}-[0-9]{2}\s+)?(?:owner:\s*)?", re.IGNORECASE)
_CHANNEL_WORDS = re.compile(r"\b(?:console|mail|terminal|call|meeting)s?\b", re.IGNORECASE)
_BACKTICKED = re.compile(r"`[^`\n]+`")
UNCLEAR_MARK = "(unclear, the project rewrites it)"
_SCRUB_REPORT = re.compile(r"\b(?:over|under)-?scrubbed\b", re.IGNORECASE)
IN_USE_HOURS = 1              # a lab window with a transfer or a job in this time is in use: no item of his
RUN_USED_HOURS = 24           # an open lab run with a call in this time is in use: no item of his
KEPT_SHOWN_HOURS = 24         # creates kept on purpose are an item of his list for this long, once
_DONE_STATES = ("stopped: by_owner", "stopped: success")
_WAITING_STATE = re.compile(r"^\s*(waiting|asked)\b|\bwaits? on (him|you|the owner)\b", re.IGNORECASE)
_SEPARATOR = re.compile(r"^\|?[\s:|-]+\|?$")
_TASK_ID = re.compile(r"B-[0-9]{3,4}")
_BUILD_WAITING = ("asked", "red", "held", "green", "hung", "stopped", "interrupted", "stale")
DATASET_DIR = Path("/var/lib/awb-dataset-weekly")   # StateDirectory= of awb-dataset-weekly.service, the owner's (700)
DATASET_ENV = "AWB_DATASET_WEEKLY"                   # another folder for the tests
DATASET_FILE = "last.json"
NOTE_HOURS = 24
REFRESH_DIR = Path("/var/lib/awb-refresh-weekly")   # StateDirectory= of awb-refresh-weekly.service, the owner's (700)
REFRESH_ENV = "AWB_REFRESH_WEEKLY"                   # another folder for the tests
REPORT_DIR = Path("/var/lib/awb-report-codes")   # StateDirectory= of awb-report-codes.service, the owner's (700)
REPORT_ENV = "AWB_REPORT_CODES"                  # another folder for the tests
REPORT_STATE = "last.json"
BUILD_OPEN_REL = Path("build/OPEN.md")
BUILD_OPEN_ENV = "AWB_BUILD_OPEN"                # another file for the tests
DECISION_LABEL = "decision"
DECISION_TAIL = "open"                           # the handle of a decision: open-417
DEFAULT_MAX = 220                                # characters of the Default line under a decision
_DECISION_DEFAULT = re.compile(r"\(?\bdefault(?:\s+until\s+then)?:\s*", re.IGNORECASE)
_DECISION_ASK = re.compile(r"\?|\bdecisions?\b|\b(?:until|on|after|needs?|waits?\s+on)\s+(?:his|the\s+owner's)\s+"
                           r"(?:yes|word|go|ok)\b|\buntil\s+he\s+says\b", re.IGNORECASE)
_DECISION_SETTLED = re.compile(r"\b(?:DONE|CLOSED|SETTLED)\b")
_DECISION_ANSWERED = re.compile(r"owner's word:\s*\"")
_DECISION_DATE = re.compile(r"(?<![0-9-])([0-9]{4})-([0-9]{2})-([0-9]{2})(?![0-9-])")
DECISION_DATE_WITHIN = 60                        # the date of an entry stands in its first characters
LAST_RECORD = ""              # the word of the last record of the wait history in this process (awb owner status --record)
LAST_PARKED: list = []        # the items `collect` parked in this process (ownerwaits.PARK_DAYS), oldest first
LAST_AGED: list = []          # the items `collect` found aged in this process (ownerage.DAYS), oldest first
LAST_MERGED: list = []        # the owner items that went into a money line or an answer line of their project
LAST_UNCLEAR = 0              # the unclear owner items a folded list left to their projects
LAST_WAITING: list = []       # the items that wait on him, before `decide` cuts the list of a project
FIRST_IMPORTANT = 3           # the important items the list and the mail open with
WEEK_DAYS = 7
LIST_MAX = 20                 # a list of more lines folds (`fold`)
MAIL_WHOLE = 8                # a list of at most this many items goes into the mail as it is
PARKED_SHOWN = 5              # a longer list of the parked items is a count
WEEK_PROJECTS = 5             # the projects a Monday asks about their parked items
RESOURCES_ANSWER = ("answer in the project session: keep until a day (it goes into the expiry column of RESOURCES.md) "
                    "or stop")


@dataclass
class Item:
    label: str
    text: str
    where: str            # empty: the item renders as one line "label: text"
    block: str | None = None
    kind: str = ""        # owner, kept, done, dev or more: what `decide` does with the item; empty: shown as it is
    extra: str = ""       # the tenant of a kept create
    item: int | None = None  # original projects._owner_items index, before filtering
    has_default: bool = False
    unclear: bool = False  # an owner item with no Default, no backticked command and no channel word: the project rewrites it
    app: str = ""
    source: str = ""      # the full text of the item: the key of its wait history (awb/ownerwaits.py), never serialized
    quiet: bool = False   # no step of his now (a window or a lab run in use, creates kept before): only --all lists it
    handle: str = ""      # the handle of an owner item for `awb owner answer` (awb/owneranswer.py): q7m4-417
    shown: str = ""       # what the list prints for a cut owner item: its Default first; empty: the text
    waited: float | None = None  # hours since the wait history first saw the item (awb/ownerwaits.py), when recorded
    aged: str = ""        # default or parked (awb/ownerage.py): the item is old and waits on him no longer
    since: datetime.date | None = None  # the day it stopped waiting, for an aged item
    important: str = ""   # the fact that makes it important: resource, customer, deadline, security
    per_day: Decimal | None = None  # EUR per day of the living resources the item is about, when known
    live_since: datetime.date | None = None  # the oldest of these resources


@contextmanager
def _directory(path: Path):
    """Pin a directory while refusing links in every path component."""
    path = Path(path).absolute()
    if ".." in path.parts:
        raise OSError("parent traversal refused")
    directory = os.open(path.anchor, os.O_RDONLY | os.O_DIRECTORY)
    try:
        for part in path.parts[1:]:
            child = os.open(part, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW, dir_fd=directory)
            os.close(directory)
            directory = child
        yield directory
    finally:
        os.close(directory)


@contextmanager
def _regular_file(path: Path):
    """Open a regular input through pinned directories, without blocking on a FIFO."""
    path = Path(path)
    with _directory(path.parent) as directory:
        fd = os.open(path.name, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK, dir_fd=directory)
        with os.fdopen(fd, "rb") as stream:
            if not stat.S_ISREG(os.fstat(stream.fileno()).st_mode):
                raise OSError("not a regular file")
            yield stream


def _read_text(path: Path, limit: int = 1024 * 1024) -> str:
    with _regular_file(path) as stream:
        raw = stream.read(limit + 1)
    if len(raw) > limit:
        raise ValueError("input too large")
    return raw.decode("utf-8")


def queue_file() -> Path:
    """The owner's TSV queue, with the same override as awb queue."""
    from awb import workqueue

    return workqueue.queue_file()


def _short(text: str) -> str:
    from awb import projects

    text = projects._plain(text).replace("`", "").replace("**", "")
    return text if len(text) <= TEXT_MAX else text[:TEXT_MAX - 3].rstrip() + "..."


def _short_default(item: str) -> str:
    """`_short`, with the Default first when the item must be cut: "Default: X; the start of the item..."."""
    from awb import owneranswer, projects

    plain = projects._plain(item).replace("`", "").replace("**", "")
    chosen = owneranswer.default_of(item)
    if len(plain) <= TEXT_MAX or chosen is None:
        return _short(item)
    head = "Default: %s; " % (chosen if len(chosen) <= TEXT_MAX - 40 else chosen[:TEXT_MAX - 43].rstrip() + "...")
    rest = re.split(r"\bDefault:\s*", plain, maxsplit=1, flags=re.I)[0].strip()
    room = TEXT_MAX - len(head)
    return head + (rest if len(rest) <= room else rest[:room - 3].rstrip() + "...")


def is_unclear(item: str, has_default: bool) -> bool:
    """An owner item he cannot act on: no Default:, no backticked command and none of the words console, mail,
    terminal, call or meeting."""
    return not (has_default or _BACKTICKED.search(item) or _CHANNEL_WORDS.search(item))


def is_scrub_report(item: str) -> bool:
    """An owner item that reports the scrub of an import (over-scrubbed, under-scrubbed): the standing rule of
    2026-11-27 sends it to development (`awb dev ask`), so it is no step of his and his list marks it unclear."""
    return bool(_SCRUB_REPORT.search(item))


SCRUB_LINE = ("OPEN.md: the owner item \"%s\" reports the scrub of an import, which goes to development and not to "
              "him: send it with awb dev ask and take it out of the owner items (his list marks it %s)")
"""What the project session is told, once per scrub report among its owner items."""


UNCLEAR_LINE = ("OPEN.md: the owner item \"%s\" names no Default:, no command in backticks and none of console, "
                "mail, terminal, call or meeting, so his list marks it %s and it waits on no one: rewrite it so he "
                "can act on it")
"""C-36: what the project session is told, once per unclear owner item."""


def unclear_notices(p: config.Paths, root: Path) -> list[str]:
    """C-36: the lines for the owner items of the project's OPEN.md that his list marks unclear (UNCLEAR_MARK) and
    the project was not told of yet; each is told once (a mark per item in <shared>/sessions/unclear-CODE.json, the
    hashes of the items told, items that left OPEN.md drop out of it). Never raises."""
    from awb import codes, projects

    try:
        if not codes.is_project_code(root.name):
            return []
        text = _read_text(root / "OPEN.md")
        items = projects._owner_items(text)
    except (OSError, ValueError):
        return []
    found = {}
    for item in items:
        parts = re.split(r"\bDefault:\s*", item.replace("**", "").replace("`", ""), maxsplit=1, flags=re.I)
        has_default = len(parts) == 2 and bool(parts[1].strip())
        if is_unclear(item, has_default) or is_scrub_report(item):
            found[hashlib.sha256(" ".join(item.split()).encode("utf-8")).hexdigest()[:16]] = item
    mark = p.shared / "sessions" / ("unclear-%s.json" % root.name)
    try:
        told = set(jsonlimit.loads(mark.read_text(encoding="utf-8")).get("told", [])) if not mark.is_symlink() else set()
    except (OSError, ValueError, AttributeError, TypeError):
        told = set()
    new = [h for h in found if h not in told]
    if new or told - set(found):
        try:
            mark.parent.mkdir(parents=True, exist_ok=True)
            if not mark.is_symlink():
                tmp = mark.with_name("." + mark.name + ".tmp")
                tmp.write_text(json.dumps({"told": sorted(set(found) & (told | set(new)))}) + "\n",
                               encoding="utf-8")
                os.replace(tmp, mark)
        except OSError:
            return []                       # a mark that cannot be kept tells nothing: never every prompt again
    return [(SCRUB_LINE if is_scrub_report(found[h]) else UNCLEAR_LINE) % (_short(found[h]), UNCLEAR_MARK)
            for h in new]


def open_items(p: config.Paths) -> tuple[list[Item], int]:
    """(owner items of every active project's OPEN.md, count of parked projects). Each carries its handle
    (`owneranswer.handle`); an item he answered with `awb owner answer` is quiet until the project settles it."""
    from awb import codes, owneranswer, projects

    out: list[Item] = []
    parked = 0
    for r in projects.load(p):
        if r.state == "parked":
            parked += 1
            continue
        if r.state != "active":
            continue
        root = Path(r.path)
        if not codes.is_project_code(r.code) or root != p.projects_root / r.code:
            continue
        try:
            text = _read_text(root / "OPEN.md")
        except (OSError, ValueError):
            continue
        app = project_app(p, r.code, Path(r.path))
        done = owneranswer.answered(p, r.code)
        found = projects._owner_items(text)
        names = owneranswer.handles(r.code, found)
        for index, item in enumerate(found):
            cmd = projects.item_command(item)
            parts = re.split(r"\bDefault:\s*", item.replace("**", "").replace("`", ""), maxsplit=1, flags=re.I)
            has_default = len(parts) == 2 and bool(parts[1].strip())
            out.append(Item(r.code, _short(item), WHERE_TERMINAL if cmd else WHERE_SESSION, cmd, "owner",
                            item=index, has_default=has_default,
                            unclear=is_unclear(item, has_default) or is_scrub_report(item), app=app,
                            source=item, quiet=owneranswer.item_hash(item) in done,
                            handle=names[index], shown=_short_default(item)))
    return out, parked


def project_app(p: config.Paths, code: str, root: Path) -> str:
    """UX18's configured work host (`work_ssh_host`, else `work_host`, as `awb start` prints it) and project
    root."""
    from awb import codes

    conf = config.host_conf()
    host, parent = config.app_ssh_host(conf), Path(conf.get("projects", ""))
    if (not codes.is_project_code(code) or root.name != code or
            not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._-]{0,252}", host) or
            not parent.is_absolute() or parent != p.projects_root or root.parent != parent):
        return "app: destination unavailable."
    return "app: SSH host %s, folder %s" % (host, root)


def page_items(p: config.Paths) -> list[dict]:
    """Only the checked project decisions of the normal owner status view, with their source indexes.
    The handle and the digest of the whole text name the item for the button of the page: the index moves."""
    from awb import codes, owneranswer

    items, _ = collect(p, folded=False)
    rows = [(it, None) for it in items] + [(it, int(it.waited or 0)) for it in LAST_MERGED + LAST_AGED + LAST_PARKED]
    out = [{"code": it.label, "item": it.item, "text": it.text,
            "has_default": it.has_default, "app": it.app,
            **({"handle": it.handle, "digest": owneranswer.item_hash(it.source)} if it.handle else {}),
            **({"parked": hours} if hours is not None else {}),
            **({"aged": it.aged, "since": it.since.isoformat()} if it.aged and it.since else {}),
            **({"important": it.important or "resource"} if it.important or it in LAST_MERGED else {}),
            **({"per_day": float(it.per_day)} if it.important and it.per_day is not None else {})}
           for it, hours in rows if (it.kind == "owner" and it.item is not None or it.kind in ("resources", "answers"))
           and codes.is_project_code(it.label)]
    lead = [id(it) for it in important_items(items)]
    order = {(it.label, it.item, it.important): lead.index(id(it)) for it in items if id(it) in lead}
    return sorted(out, key=lambda r: order.get((r["code"], r["item"], r.get("important")), len(lead)))


def validate_status(status: dict) -> None:
    from awb import status_shape

    try:
        _validate_status(status)
    except (AttributeError, TypeError, KeyError, ValueError, RecursionError):
        raise status_shape.StatusError("the status has an unexpected shape") from None


def _validate_status(status: dict) -> None:
    """Validate the optional Decisions extension, the optional dev asks and queue (Q-0025), the optional running
    items (Q-0014) and the original status shape; accept old timer files."""
    from awb import status_shape

    status_shape.validate({k: v for k, v in status.items()
                           if k not in ("decisions", "decisions_built") + status_shape.LIST_FIELDS
                           + status_shape.RUNNING_FIELDS + status_shape.EXTRA_FIELDS
                           + status_shape.WINLAB_FIELDS + status_shape.MIGRATION_FIELDS})
    status_shape.validate_extras(status)
    _validate_decisions(status)
    status_shape.validate_lists(status)
    status_shape.validate_running(status)
    status_shape.validate_winlab_sent(status)
    status_shape.validate_migration(status)


def _validate_decisions(status: dict) -> None:
    from awb import codes, status_shape

    built = status.get("decisions_built", 0)
    if type(built) is not int or built < 0:
        raise status_shape.StatusError("the status field decisions_built has an unexpected shape")
    rows = status.get("decisions", [])
    keys = {"code", "item", "text", "has_default", "app"}
    seen = set()
    handle_re = re.compile(r"[a-z0-9]{4}-(?:[1-9][0-9]{2}|[1-9][0-9]{4})")     # owneranswer.HANDLE_RE
    if not isinstance(rows, list):
        raise status_shape.StatusError("the status field decisions has an unexpected shape")
    for row in rows:
        if isinstance(row, dict) and "handle" in row and not (isinstance(row["handle"], str)
                                                              and handle_re.fullmatch(row["handle"])):
            raise status_shape.StatusError("the status field decisions has an unexpected shape")
        if isinstance(row, dict) and "digest" in row and not (isinstance(row["digest"], str)
                                                              and re.fullmatch(r"[0-9a-f]{16}", row["digest"])):
            raise status_shape.StatusError("the status field decisions has an unexpected shape")
        if isinstance(row, dict) and "parked" in row and not (type(row["parked"]) is int and
                                                              0 <= row["parked"] <= 10 ** 6):
            raise status_shape.StatusError("the status field decisions has an unexpected shape")
        if isinstance(row, dict) and not _valid_age(row):
            raise status_shape.StatusError("the status field decisions has an unexpected shape")
        if (not isinstance(row, dict) or set(row) - {"handle", "digest", "parked", "aged", "since", "important",
                                                     "per_day"} != keys or
                not isinstance(row["code"], str) or not codes.is_project_code(row["code"]) or
                # the money line and the answer line of a project stand in no OPEN.md: they have no place there
                (row["item"] is None and (row.get("important") not in ("resource", "customer") or "handle" in row)) or
                (row["item"] is not None and (type(row["item"]) is not int or row["item"] < 0)) or
                not isinstance(row["has_default"], bool) or
                not isinstance(row["text"], str) or not 0 < len(row["text"]) <= TEXT_MAX or
                not row["text"].isprintable() or not isinstance(row["app"], str) or
                not 0 < len(row["app"]) <= 4096 or not row["app"].isprintable() or
                (row["code"], row["item"], row["item"] is None and row["important"]) in seen):
            raise status_shape.StatusError("the status field decisions has an unexpected shape")
        seen.add((row["code"], row["item"], row["item"] is None and row["important"]))


def _valid_age(row: dict) -> bool:
    """The optional fields of awb/ownerage.py on a row of the decisions."""
    from awb import ownerage

    aged, since = row.get("aged"), row.get("since")
    if ("aged" in row) != ("since" in row) or "aged" in row and (
            aged not in ownerage.STATES or "parked" not in row or not isinstance(since, str)
            or not re.fullmatch(r"[0-9]{4}-[0-9]{2}-[0-9]{2}", since)):
        return False
    if "important" in row and row["important"] not in ("resource", "customer", "deadline", "security"):
        return False
    cost = row.get("per_day", 0)
    return type(cost) in (int, float) and 0 <= cost < 10 ** 6


def queue_items(path: Path | None = None) -> list[Item]:
    """Owner rows with their next steps. Explicit Markdown paths retain the legacy reader."""
    from awb import projects, workqueue

    path = path or queue_file()
    if path.suffix != ".md":
        try:
            rows = workqueue.load(path)
        except (workqueue.QueueError, OSError, UnicodeError):
            return [Item("queue", "queue unavailable; run awb queue list", WHERE_TERMINAL)]
        out = []
        for row in rows:
            if row["who"] != "owner":
                continue
            cmd = projects.item_command(row["next"])
            out.append(Item(row["id"], "%s; next: %s" % (_short(row["what"]), row["next"]),
                            WHERE_TERMINAL if cmd else WHERE_STEERING, cmd, source=row["what"] + "\n" + row["next"]))
        return out

    try:
        text = _read_text(path)
    except (OSError, ValueError):
        return []
    out: list[Item] = []
    cols: dict[str, int] = {}
    for line in text.splitlines():
        if not line.startswith("|"):
            cols = {} if not line.strip() else cols
            continue
        cells = [c.strip() for c in line.strip().strip("|").split("|")]
        if _SEPARATOR.match(line.strip()):
            continue
        names = [c.lower() for c in cells]
        if "state" in names and ("step" in names or "id" in names):
            cols = {n: i for i, n in enumerate(names)}
            continue
        if not cols or "state" not in cols or cols["state"] >= len(cells) or not cells[0]:
            continue
        if not _WAITING_STATE.search(cells[cols["state"]]):
            continue
        what = cells[cols["what"]] if cols.get("what", 99) < len(cells) else ""
        nxt = cells[cols["next"]] if cols.get("next", 99) < len(cells) else ""
        cmd = projects.item_command(nxt) if nxt else None
        words = _short(what or nxt or cells[cols["state"]])
        out.append(Item(_short(cells[0])[:20], words, WHERE_TERMINAL if cmd else WHERE_STEERING, cmd, source=line))
    return out


def build_open_file(queue: Path | None = None) -> Path:
    """build/OPEN.md of the owner's repository: beside the queue (presentations/work-profile/queue.tsv), so a queue
    of a test's own never reads the host's diary."""
    named = os.environ.get(BUILD_OPEN_ENV)
    if named:
        return Path(named)
    queue = Path(queue or queue_file())
    return (queue.parents[2] if len(queue.parents) > 2 else queue.parent) / BUILD_OPEN_REL


def diary_entries(text: str) -> list[str]:
    """The dash entries of the build diary, each on one line: a "- " at the start of a line opens one, the lines
    after it belong to it up to a blank line, a heading or the next entry. Fenced blocks are left out."""
    out: list[str] = []
    cur: list[str] | None = None
    fence = ""
    for line in text.splitlines():
        marker = re.match(r"^\s*(`{3,}|~{3,})(.*)$", line)
        if fence:
            if marker and marker[1][0] == fence[0] and len(marker[1]) >= len(fence) and not marker[2].strip():
                fence = ""
            continue
        if marker:
            fence = marker[1]
            continue
        if line.startswith("- "):
            if cur:
                out.append(" ".join(cur))
            cur = [line[2:].strip()]
        elif not line.strip() or line.startswith("#"):
            if cur:
                out.append(" ".join(cur))
            cur = None
        elif cur is not None:
            cur.append(line.strip())
    if cur:
        out.append(" ".join(cur))
    return [e for e in out if e]


def decision_parts(entry: str) -> tuple[str, str] | None:
    """(the question, its Default) of a diary entry that is an open decision of his, None for any other entry: it
    names a Default, it asks him (`_DECISION_ASK`) and nothing settles it."""
    from awb import projects

    plain = projects._plain(entry).replace("`", "").replace("**", "")
    m = _DECISION_DEFAULT.search(plain)
    if not m or not plain[m.end():].strip(" .)") or _DECISION_SETTLED.search(plain):
        return None
    if not _DECISION_ASK.search(plain):
        return None
    question = plain[:m.start()].strip(" (;,")
    default = plain[m.end():].strip()
    if m.group(0).startswith("(") and default.endswith(")."):
        default = default[:-2]
    elif m.group(0).startswith("(") and default.endswith(")"):
        default = default[:-1]
    return (question or plain), default


def console_answers() -> dict[str, dict]:
    """His answers given on the owner console (awb/decisionanswers.py), {digest: row}. A file that is missing or
    cannot be read or trusted answers nothing, so every decision stays on his list."""
    from awb import decisionanswers

    try:
        return decisionanswers.load()
    except Exception:
        return {}


def decision_items(path: Path | None = None, now: datetime.datetime | None = None,
                   answers: dict[str, dict] | None = None) -> list[Item]:
    """The open decisions of the build diary as items of his list, oldest first as the file has them and the
    answered ones as items of the dev view: with his word in the entry, or in ANSWERS (`console_answers`) under the
    digest of the entry as it stands now. The console gives no ANSWERS, it shows them itself. No file, no items."""
    from awb import owneranswer

    try:
        text = _read_text(path or build_open_file())
    except (OSError, ValueError):
        return []
    now = now or datetime.datetime.now(datetime.timezone.utc)
    found = [(e, decision_parts(e)) for e in diary_entries(text)]
    found = [(e, parts) for e, parts in found if parts is not None]
    names = owneranswer.handles(DECISION_TAIL, [e for e, _ in found])
    out: list[Item] = []
    for (entry, (question, default)), name in zip(found, names):
        if _DECISION_ANSWERED.search(entry):
            out.append(Item(DECISION_LABEL, "answered, apply it and settle the entry of build/OPEN.md: %s"
                            % _short(question), WHERE_STEERING, kind="dev", source=entry, handle=name))
            continue
        answer = (answers or {}).get(owneranswer.item_hash(entry))
        if answer is not None:
            out.append(Item(DECISION_LABEL, "answered on the console, apply it and settle the entry of build/OPEN.md: "
                            "%s %s" % (_short(question), answer["word"]), WHERE_STEERING, kind="dev", source=entry,
                            handle=name))
            continue
        it = Item(DECISION_LABEL, _short(question), WHERE_STEERING,
                  "Default: %s" % (default if len(default) <= DEFAULT_MAX else default[:DEFAULT_MAX - 3].rstrip() + "..."),
                  "decision", has_default=True, source=entry, handle=name)
        m = _DECISION_DATE.search(question[:DECISION_DATE_WITHIN])
        if m:
            try:
                day = datetime.datetime(int(m[1]), int(m[2]), int(m[3]), tzinfo=datetime.timezone.utc)
                it.waited = max(0.0, (now - day).total_seconds() / 3600)
            except ValueError:
                pass
        out.append(it)
    return out


def _export_hash(path: Path) -> str:
    """Hash bytes without decoding content, following file links or opening special files."""
    with _regular_file(path) as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def _reports(root: Path):
    """Enumerate history explicitly: an unreadable or linked directory is unknown history."""
    with _directory(root) as directory:
        with os.scandir(directory) as entries:
            children = [(e.name, e.is_dir(follow_symlinks=False), e.is_symlink()) for e in entries]
    for name, is_dir, is_link in children:
        if is_link:
            raise OSError("linked history")
        if not is_dir:
            continue
        with _directory(root / name) as directory:
            with os.scandir(directory) as entries:
                reports = [e.name for e in entries if Path(e.name).suffix in (".md", ".gpg")]
        for report in reports:
            yield root / name / report


def _import_hashes(p: config.Paths) -> set[str] | None:
    """Hash originals recorded by intake reports. Unknown history never means 'not imported'.

    The existing import log is the private report's Files table, not a digest index. Only its recorded originals
    count, including sealed originals opened through the owner's vault daemon. No report text leaves this reader.
    """
    import base64

    from awb import candidates, vault_client

    found: set[str] = set()
    seen: set[Path] = set()
    try:
        for report in _reports(p.private_reports):
            if report.suffix == ".gpg":
                with _regular_file(report):
                    text = candidates.read_report(report)
            else:
                text = _read_text(report)
            if "- mode: stopped for the review" in text:
                continue
            inside = False
            for line in text.splitlines():
                if line.startswith("## "):
                    inside = line == "## Files"
                if not inside or not line.startswith("| F-"):
                    continue
                cells = candidates._cells(line)
                if len(cells) != 6 or cells[5] in ("", "not moved"):
                    continue
                original = Path(cells[5])
                # Encrypting an existing vault seals the file without rewriting older reports.
                if original.suffix != ".gpg" and not original.exists():
                    original = original.with_name(original.name + ".gpg")
                if not original.resolve().is_relative_to(p.originals.resolve()):
                    return None
                if original in seen:
                    continue
                seen.add(original)
                if original.suffix == ".gpg":
                    with _regular_file(original):
                        answer = vault_client.admin_call("open_file", p.admin_sock, path=str(original))
                    digest = hashlib.sha256(base64.b64decode(answer["data"], validate=True)).hexdigest()
                else:
                    digest = _export_hash(original)
                found.add(digest)
    except (OSError, UnicodeError, ValueError, KeyError, TypeError, AttributeError, RuntimeError,
            candidates.ReviewError, vault_client.VaultError):
        return None
    return found


def _export_code(folder: Path, rows: list[dict[str, str]]) -> str | None:
    from awb import codes

    # Match the whole folder token, never export-1 inside export-10. Conflicting rows need an owner decision.
    mention = re.compile(r"(?<![\w.-])%s(?![\w.-])" % re.escape(folder.name))
    queued = {r["project"] for r in rows if r["project"] and
              any(mention.search(t) for t in (r["what"], r["next"]))}
    choices = queued or set(codes.PROJECT_RE.findall(folder.name))
    return next(iter(choices)) if len(choices) == 1 else None


def export_items(p: config.Paths, queue: Path | None = None) -> list[Item]:
    """Recent, wholly unimported exports. File names and content never enter an item, only folder and count."""
    from awb import workqueue

    queue = queue or queue_file()
    try:
        rows = workqueue.load(queue) if queue.suffix != ".md" else []
    except (workqueue.QueueError, OSError, UnicodeError):
        rows = []
    cutoff = datetime.datetime.now(datetime.timezone.utc).timestamp() - 30 * 86400
    imported = None
    out = []
    # the owner's home; AWB_EXPORTS_ROOT names another folder (the tests keep the host's own exports out)
    root = Path(os.environ.get("AWB_EXPORTS_ROOT") or Path.home())
    for folder in sorted(root.glob("export-*")):
        if folder.is_symlink() or not folder.is_dir():
            continue
        try:
            files = []

            def failed(error):
                raise error

            for root, dirs, names in os.walk(folder, onerror=failed, followlinks=False):
                dirs[:] = [d for d in dirs if not (Path(root) / d).is_symlink()]
                for name in names:
                    path = Path(root) / name
                    info = path.lstat()
                    if stat.S_ISREG(info.st_mode):
                        files.append((path, info.st_mtime))
            if not files or max(mtime for _, mtime in files) <= cutoff:
                continue
            if imported is None:
                imported = _import_hashes(p)
                if imported is None:
                    return []
            if any(_export_hash(path) in imported for path, _ in files):
                continue
        except OSError:
            continue
        if any(ord(c) < 32 or ord(c) == 127 for c in str(folder)):
            out.append(Item("?", "[withheld]", WHERE_TERMINAL, kind="export"))
            continue
        code = _export_code(folder, rows)
        directory = shlex.quote(str(folder))
        command = ("awb import %s --trusted %s" % (code, directory) if code else
                   'awb start project --from %s --trusted --goal "..."' % directory)
        out.append(Item("export " + folder.name, "%d files, not imported" % len(files), WHERE_TERMINAL,
                        command, "export"))
    return out


def build_commands(tid: str, word: str) -> list[str]:
    """His next commands for a build task that waits on him: fixed words and the id, nothing of the agent's side
    (the same words as `awb build nudge`)."""
    if word == "asked":
        return ["awb build show %s" % tid, 'awb build answer %s "..."' % tid]
    if word == "red":
        return ["awb build retry %s" % tid, "awb build widen %s PATH..." % tid]
    if word == "green":
        return ["sudo awb deploy --task %s" % tid]
    return ["awb build retry %s" % tid]


def build_items(runs: Path | None = None) -> list[Item]:
    """The build tasks whose newest run waits on the owner, with the commands `awb build nudge` mails. The run
    folders are read directly (runs/B-NNN/N/state, `<state>\\t<time>`): this module stays out of awb/build.py, so a
    change there does not restart the owner timer."""
    import os

    runs = Path(runs) if runs else Path(os.environ.get("AWB_BUILD_RUNS") or config.build_root() / "runs")
    try:
        ids = sorted(n for n in os.listdir(runs) if _TASK_ID.fullmatch(n))
    except OSError:
        return []
    out: list[Item] = []
    for tid in ids:
        try:
            nums = sorted(int(n) for n in os.listdir(runs / tid) if re.fullmatch(r"[1-9][0-9]*", n))
            raw = _read_text(runs / tid / str(nums[-1]) / "state", 512)
        except (OSError, ValueError, IndexError):
            continue
        state = raw.split("\t", 1)[0].strip()
        word = state.split(":", 1)[0]
        if word in _BUILD_WAITING and re.fullmatch(r"[a-z0-9: ._-]{1,80}", state):
            out.append(Item(tid, "build task is %s" % _short(state), WHERE_TERMINAL,
                            "\n".join(build_commands(tid, word)), "done" if state in _DONE_STATES else ""))
    return out


def dataset_state_path() -> Path:
    """The file the weekly publish writes after each run: <state folder>/last.json."""
    return Path(os.environ.get(DATASET_ENV) or DATASET_DIR) / DATASET_FILE


def write_dataset_state(state: dict, path: Path | None = None) -> Path | None:
    """The result of one weekly publish into the state file, atomically; None when its folder is missing or not
    writable (a run by hand outside the unit): the publish itself is not changed by that."""
    path = path or dataset_state_path()
    state = dict(state, at=datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"))
    tmp = None
    try:
        text = json.dumps(state, sort_keys=True) + "\n"
        fd, tmp = tempfile.mkstemp(prefix=".%s." % path.name, dir=path.parent)
        with os.fdopen(fd, "w", encoding="utf-8") as stream:
            stream.write(text)
        os.replace(tmp, path)
    except OSError:
        return None
    finally:
        if tmp is not None:
            try:
                os.unlink(tmp)
            except FileNotFoundError:
                pass
    return path


def _dataset_state(path: Path | None) -> dict:
    try:
        state = jsonlimit.loads(_read_text(path or dataset_state_path(), 4096))
    except (OSError, ValueError, RecursionError):
        return {}
    return state if isinstance(state, dict) else {}


def dataset_line(state: dict) -> str:
    """The success line of a weekly publish."""
    return "dataset %s: %d added, %d amended, %d retired" % (
        state.get("dataset", "?"), int(state.get("added", 0)), int(state.get("amended", 0)),
        int(state.get("retired", 0)))


def dataset_items(path: Path | None = None) -> list[Item]:
    """The failed weekly publish as one item; nothing when the last run succeeded or none ran."""
    state = _dataset_state(path)
    if state.get("state") != "failed":
        return []
    return [Item("dataset", "weekly publish failed: %s" % _short(str(state.get("reason") or "unknown")), "",
                 source=str(state.get("reason") or "unknown"))]


def refresh_state_path() -> Path:
    """The file the weekly refresh writes after each run: <state folder>/last.json."""
    return Path(os.environ.get(REFRESH_ENV) or REFRESH_DIR) / DATASET_FILE


def refresh_items(path: Path | None = None) -> list[Item]:
    """The failed weekly refresh as one item; nothing when the last run went through or none ran."""
    state = _dataset_state(path or refresh_state_path())
    if state.get("state") != "failed":
        return []
    return [Item("refresh", "weekly run failed: %s" % _short(str(state.get("reason") or "unknown")), "",
                 source=str(state.get("reason") or "unknown"))]


def report_dir() -> Path:
    """The state folder of `awb report --codes`: the codes file, its sidecar and last.json."""
    return Path(os.environ.get(REPORT_ENV) or REPORT_DIR)


def report_state_path() -> Path:
    return report_dir() / REPORT_STATE


def report_items(path: Path | None = None, now: datetime.datetime | None = None) -> list[Item]:
    """The failed put of the codes file as one item; nothing when the last put succeeded or none ran. The state is
    read here, not through awb/reportcodes.py, so the owner's timer never imports the bucket client."""
    state = _dataset_state(path or report_state_path())
    if state.get("state") != "failed":
        return []
    source = str(state.get("reason") or "unknown")
    reason = _short(source)
    now = now or datetime.datetime.now(datetime.timezone.utc)
    try:
        last = datetime.datetime.strptime(str(state.get("last_put", "")), "%Y-%m-%dT%H:%M:%SZ").replace(
            tzinfo=datetime.timezone.utc)
        old = now - last > datetime.timedelta(hours=NOTE_HOURS)
    except ValueError:
        old = True
    if old:
        return [Item("reports", "projects.csv older than 24 h, the last put failed: %s" % reason, "", source=source)]
    return [Item("reports", "the last put of projects.csv failed: %s" % reason, "", source=source)]


def doc_host_lines() -> list[str]:
    """One line when documentation hosts were added on the host (`awb doc hosts add`) and are not in the repository
    list yet, so they are committed in one batch."""
    def lines(f: Path | None) -> list[str]:
        try:
            text = f.read_text(encoding="utf-8") if f else ""
        except (OSError, UnicodeDecodeError):
            return []
        # a host marked host-only in its comment stays out of the public repository on purpose: it names the
        # programs of one customer
        return [x for x in (ln.split("#", 1)[0].strip().lower() for ln in text.splitlines()
                            if "host-only" not in ln.partition("#")[2]) if x]

    # Read here, not through awb.tcp.doc: the core never imports the platform package. The same two files as
    # doc.extra_hosts and doc.allowed_hosts: the file the paths.conf line doc_hosts names, rules/allow-domains.txt.
    value = config.host_conf().get("doc_hosts", "").strip()
    extra = lines(Path(value) if value.startswith("/") else None)
    repo = set(lines(rulesdir.RULES_DIR / "allow-domains.txt"))
    n = len({h for h in extra if h not in repo})
    return ["%d host%s added on the host, not in the repository" % (n, "" if n == 1 else "s")] if n else []


def notes(path: Path | None = None, now: datetime.datetime | None = None, p: config.Paths | None = None,
          view: str | None = None) -> list[str]:
    """The lines that tell him something without waiting on him: the progress of the open lab runs, the weekly
    publish of the last 24 hours, the copies
    rebuilt by themselves after an intake fix in the last 24 hours (awb/redoauto.py) and the documentation hosts added on
    the host and on a Monday the five lines of the counted frictions of the week before (Q-0024, awb/ux.py). The
    hosts line is development's step (awb/statusstep.py): the view "decisions" leaves it out, "dev", "all" and no
    view carry it."""
    hosts = [] if view == "decisions" else doc_host_lines()
    return _lab_progress_lines(now, p) + _publish_notes(path, now, p) + _redo_lines(now, p) + hosts \
        + _ux_lines(now, p)


def _lab_progress_lines(now: datetime.datetime | None, p: config.Paths | None) -> list[str]:
    """Where each open lab run stands, as its session reported it (`awb lab run progress`, awb/labruns.py): `tcp-ab2c
    lab run on tcp-10503: step 3 of 7, next check 14:20 MEZ` (UX review 2026-12-21, fix 4)."""
    try:
        from awb import labruns
        return labruns.progress_lines(p or config.paths(), now.timestamp() if now is not None else None)
    except Exception:
        return []


def _redo_lines(now: datetime.datetime | None, p: config.Paths | None) -> list[str]:
    """The copies the owner's import unit rebuilt by itself after an intake fix, or left with the reason, in the last
    24 hours (awb/redoauto.py, decision U1)."""
    try:
        from awb import redolog
        return redolog.note_lines(p or config.paths(), now)
    except Exception:
        return []


def notes_for(view: str) -> list[str]:
    """`notes()` for one view of `awb owner status`: the view "decisions" leaves the hosts line out, which is
    development's step."""
    lines = notes()
    if view != "decisions":
        return lines
    hosts = set(doc_host_lines())
    return [ln for ln in lines if ln not in hosts]


def _ux_lines(now: datetime.datetime | None, p: config.Paths | None) -> list[str]:
    try:
        from awb import ux
        return ux.owner_lines(now, p)
    except Exception:
        return []


def _publish_notes(path: Path | None, now: datetime.datetime | None, p: config.Paths | None) -> list[str]:
    state = _dataset_state(path)
    if state.get("state") != "published":
        return []
    try:
        at = datetime.datetime.strptime(str(state.get("at", "")), "%Y-%m-%dT%H:%M:%SZ").replace(
            tzinfo=datetime.timezone.utc)
        line = dataset_line(state)
    except (ValueError, TypeError, OverflowError):
        return []
    now = now or datetime.datetime.now(datetime.timezone.utc)
    if not datetime.timedelta(0) <= now - at <= datetime.timedelta(hours=NOTE_HOURS):
        return []
    return [line]


NOT_RECORDED = "not recorded, not proven gone"


def lab_run_items(p: config.Paths, now: float | None = None) -> list[Item]:
    """The lab runs that need him: open for more than two hours or ended with failed deletes (labruns.attention),
    each with its leftovers by kind and the command the project session runs; then every create kept on purpose
    within labruns.KEPT_DAYS days (task LK) with its tenant, kind, the first 8 characters of its id and the reason.
    Quiet (only `--all` lists it): an open run with a call in the last RUN_USED_HOURS hours, which a project works
    in, and a create kept more than KEPT_SHOWN_HOURS hours ago, which he saw when it was kept."""
    import time

    from awb import labruns

    clock = time.time() if now is None else now
    try:
        found = labruns.attention(p, now)
    except Exception:
        return []
    out: list[Item] = []
    for run in found:
        left = run.get("left") or []
        kinds = ", ".join(sorted({str(c.get("label") or "resource") for c in left})) or "nothing"
        if run["why"] == "open":
            text = "lab run on %s open %d h, %d left: %s" % (run["tenant"], run.get("hours", 2), len(left), kinds)
            if run.get("held"):
                # the owner's rule of 2026-12-02: it waits for his check of the answer, not for the session
                text = "lab run on %s kept for an answer %d h, %d left: check the answer, then tell the session " \
                       "to end it" % (run["tenant"], run.get("hours", 2), len(left))
        else:
            failed = sum(1 for c in left if c.get("state") in ("failed", "unrecorded", "unproven"))
            text = "lab run on %s ended with %d failed delete%s: %s" % (run["tenant"], failed,
                                                                       "" if failed == 1 else "s", kinds)
            if failed == sum(1 for c in left if c.get("state") == "unrecorded"):
                # no delete failed: the answer of the create named no id and no read proved the thing gone yet
                text = "lab run on %s ended with %d create%s %s: %s" % (run["tenant"], failed,
                                                                       "" if failed == 1 else "s", NOT_RECORDED, kinds)
        used = (run["why"] == "open" and not run.get("held") and run.get("last_ts") is not None
                and clock - float(run["last_ts"]) < RUN_USED_HOURS * 3600)
        out.append(Item(str(run.get("project") or "?"), _short(text), WHERE_SESSION,
                        "awb lab run end --tenant %s" % run["tenant"], source=text, quiet=used,
                        extra="open" if run["why"] == "open" and not run.get("held") else "failed" if
                        run["why"] != "open" else ""))
    try:
        kept = labruns.kept(p, now)
    except Exception:
        kept = []
    for k in kept:
        text = "lab run on %s kept %s %s: %s" % (k["tenant"], k["label"], str(k["id"])[:8], k["reason"])
        out.append(Item(str(k.get("project") or "?"), _short(text), WHERE_SESSION, None, "kept", str(k["tenant"]),
                        source=text, quiet=bool(k.get("kept_ts")) and clock - float(k["kept_ts"]) > KEPT_SHOWN_HOURS * 3600))
    try:
        buckets = labruns.load_kept(p)
    except Exception:
        buckets = []
    for k in buckets:
        text = "lab run %s kept %s %s on %s" % (k.get("run"), k.get("kind"), k.get("name"), k.get("tenant"))
        out.append(Item(str(k.get("project") or "?"), _short(text), WHERE_SESSION,
                        "awb lab kept drop %s" % k.get("name"), source=text, extra="open"))
    return out


def tenant_mode_items(path: Path | None = None) -> list[Item]:
    """Every customer tenant in write mode (task TW, the tenant_write line of keys.conf), with its day and note, for as
    long as it stays there: there is no expiry, the owner switches it back."""
    from awb import tenantmode

    out: list[Item] = []
    for alias, e in sorted(tenantmode.read(path).items()):
        text = "customer tenant in write mode since %s: %s" % (e["since"], e.get("note") or "no note")
        out.append(Item(alias, _short(text), WHERE_TERMINAL, "awb tenant mode %s readonly" % alias, source=text,
                        important="security"))
    return out


def import_failed_items(p: config.Paths, now: datetime.datetime | None = None) -> list[Item]:
    """The imports with failed files no redo brought yet (awb/importfail.py): one item per project and import with
    its file ids and the command that runs them again once the cause is fixed."""
    from awb import importfail, when

    try:
        rows = importfail.all_open(p, now)
    except Exception:  # noqa: BLE001  an intake log that cannot be read never stops the owner's list
        return []
    out: list[Item] = []
    for code, stamp, ids in importfail.by_import(importfail.redo_rows(rows)):
        text = "import %s: %d file(s) failed, no copy (%s); originals in the vault, redo once the cause is fixed" % (
            when.stamp_shown(stamp), len(ids), ", ".join(ids))
        out.append(Item(code, _short(text), WHERE_TERMINAL, importfail.redo_command(code, stamp), source=text))
    return out


def winlab_items(path: Path | None = None, now: datetime.datetime | None = None) -> list[Item]:
    """Every open window of a lab machine (task WL) with its project and end in German time (`when.full`); an ended
    window is not listed. A window in use (`window_in_use`) is quiet: closing it is no step of his now, "Running
    now" still shows it and only `--all` lists it."""
    from awb import when, winlab

    return [Item(name, _short("lab machine window open for %s until %s" % (w["project"],
                                                                         when.full(winlab._parse(w["end"])))),
                 WHERE_TERMINAL, "awb winlab close %s" % name, quiet=window_in_use(name, w["project"], now))
            for name, w in winlab.windows(path, now)]


def window_in_use(name: str, project: str, now: datetime.datetime | None = None, board: Path | None = None,
                  root: Path | None = None) -> bool:
    """True when lab machine NAME worked for PROJECT in the last IN_USE_HOURS hours: a winlab transfer of the events
    file (id NAME@PID) runs or ended in that time; a job record of the project (notes/winlab/jobs/JOB.json with
    this machine) has no end yet or changed in that time. Any error reads as not in use."""
    from awb import events

    now = now or datetime.datetime.now(datetime.timezone.utc)
    since = now - datetime.timedelta(hours=IN_USE_HOURS)
    try:
        rows = events.read(board)
        mine = lambda i: i["kind"] == "transfer" and i["id"].startswith(name + "@")   # noqa: E731
        if any(mine(i) for i in events.running_now(rows, now)) or any(mine(i) for i in events.ended_since(rows, since, now)):
            return True
    except Exception:
        pass
    try:
        folder = (Path(root) if root else config.paths().projects_root / project) / "notes" / "winlab" / "jobs"
        for entry in os.scandir(folder):
            if not entry.name.endswith(".json") or not entry.is_file(follow_symlinks=False):
                continue
            record = jsonlimit.loads(_read_text(Path(entry.path), 65536))
            if not isinstance(record, dict) or record.get("machine") != name:
                continue
            changed = datetime.datetime.fromtimestamp(entry.stat(follow_symlinks=False).st_mtime, datetime.timezone.utc)
            if changed >= since or ("ended" not in record and changed >= now - datetime.timedelta(hours=RUN_USED_HOURS)):
                return True
    except Exception:
        pass
    return False


def winlab_ending_items(path: Path | None = None, now: datetime.datetime | None = None) -> list[Item]:
    """Every open window of a lab machine that ends within winlab.WARN_MINUTES minutes (Q-0009), with the open
    command that extends it by an hour. The end is German time (`when.full`)."""
    from awb import when, winlab

    return [Item(name, _short("lab window of %s for %s ends in %d min (%s)" % (name, w["project"], left,
                                                                             when.full(winlab._parse(w["end"])))),
                 WHERE_TERMINAL, "awb winlab open %s --minutes 60 --project %s" % (name, w["project"]))
            for name, w, left in winlab.ending(path, now)]


def winlab_online_items(path: Path | None = None, probe=None) -> list[Item]:
    """Every registered lab machine that is online now: its tunnel answers on its loopback port (task WL part 4)."""
    from awb import winlab

    return [Item(name, _short("lab machine online, its tunnel answers on port %d" % m["port"]), "")
            for name, m in winlab.online_machines(path, probe)]


def _mb(n: int) -> str:
    return "%d B" % n if n < 1024 else "%.1f KB" % (n / 1024) if n < 1 << 20 else "%.1f MB" % (n / (1 << 20))


def winlab_sent_items(path: Path | None = None, sent=None) -> list[Item]:
    """What went out to the lab machines in the last days (the exit check of WinLab, F5; the owner's word of
    2026-11-28, "журнал и проверка"): one line per machine and project with the commands, the puts, their bytes,
    the bytes that went unread and the calls the exit check refused, as the lab broker recorded them. Nothing
    when the broker does not answer. `sent` is the answer of `winlab.sent`, for the tests."""
    from awb import winlab

    answer = winlab.sent(path) if sent is None else sent
    out = []
    for r in (answer or {}).get("rows", []):
        text = "sent for %s in 7 days: %d command%s, %d put%s, %s" % (
            r["project"], r["commands"], "" if r["commands"] == 1 else "s", r["puts"],
            "" if r["puts"] == 1 else "s", _mb(r["bytes"]))
        if r["unread"]:
            text += " (%s not read)" % _mb(r["unread"])
        if r["refused"]:
            text += ", %d refused by the exit check" % r["refused"]
        out.append(Item(r["machine"], _short(text), ""))
    return out


def winlab_egress_items(path: Path | None = None) -> list[Item]:
    """The egress rule of every lab machine as the last open or close saw it (F5 variant C1, the owner's word of
    2026-11-28): a machine whose rule is missing or was changed is his step (setup.ps1 on the laptop), one whose
    rule is on is a line of what is. A machine that was never read gives nothing."""
    from awb import winlab

    try:
        machines = winlab.load(path)
    except winlab.WinlabError:
        return []
    out = []
    for name, m in sorted(machines.items()):
        entry = m.get("egress")
        if not entry or entry["state"] == "unknown":
            continue
        text = winlab.egress_line(name, entry).split(" ", 1)[1].split(": run setup.ps1")[0]
        if entry["state"] == "on":
            out.append(Item(name, _short(text), ""))
        else:
            out.append(Item(name, _short(text + ": run setup.ps1 on the laptop"), WHERE_TERMINAL,
                            "awb winlab bootstrap %s" % name))
    return out


def decide(items: list[Item], view: str = "decisions", code: str | None = None) -> list[Item]:
    """The items of one view. "all": every item (of project CODE when given). "dev": the tooling and steering items
    only. "decisions": no task that the owner stopped himself or that ended with success, no tooling or steering
    item, no quiet item (a lab window or a lab run in use, creates kept more than a day ago), the creates kept by
    lab runs as one line per project, and at most PER_PROJECT owner items per project (the oldest first, the order of
    OPEN.md; an important one is always shown, a decision of the diary follows the cut) with one line that counts the others; the open decisions of the build diary count as one project."""
    if view == "all":
        return [it for it in items if code is None or it.label == code]
    if view == "dev":
        return [it for it in items if it.kind == "dev"]
    out: list[Item] = []
    kept: dict[str, Item] = {}
    shown: dict[str, int] = {}
    hidden: dict[str, int] = {}
    for it in items:
        if it.kind in ("done", "dev") or it.quiet:
            continue
        if it.kind == "kept":
            line = kept.get(it.label)
            if line is None:
                line = kept[it.label] = Item(it.label, "", WHERE_SESSION, None, "kept")
                out.append(line)
            line.extra = (line.extra + "," if line.extra else "") + it.extra
            if it.waited is not None:
                line.waited = max(line.waited or 0.0, it.waited)
            line.block = str(int(line.block or 0) + 1)
            continue
        if it.kind == "decision" or it.kind == "owner" and not it.important:
            shown[it.label] = shown.get(it.label, 0) + 1
            if shown[it.label] > PER_PROJECT:
                hidden[it.label] = hidden.get(it.label, 0) + 1
                continue
        out.append(it)
    for line in kept.values():
        n = int(line.block or 0)
        tenants = ", ".join(sorted(set(line.extra.split(","))))
        line.text, line.block = "%d create%s kept on %s, listed in RESOURCES.md" % (n, "" if n == 1 else "s", tenants), None
    for label, n in hidden.items():
        last = max(i for i, it in enumerate(out) if it.kind in ("owner", "decision") and it.label == label)
        out.insert(last + 1, Item("", "and %d more: awb owner status --all %s" % (n, label), "", None, "more"))
    return out


BILLED_PULL_HOURS = 3     # a pull that fails for less (one timeout of the dashboard) is no item; a refused token is at once


def billed_items(p: config.Paths, now: datetime.datetime | None = None) -> list[Item]:
    """A tenant whose billed pull fails (awb/tcp/billed.py note_pull, the owner's hourly cron job): a refused
    dashboard token at once, any other failure after BILLED_PULL_HOURS. The token is his to renew."""
    # read here, not through awb.tcp.tenants: the core never imports the platform package (the folder and the
    # alias shape of awb/tcp/tenants.py, TENANTS_DIR and _ALIAS_RE)
    from awb import codes

    now = now or datetime.datetime.now(datetime.timezone.utc)
    out = []
    alias = re.compile("^" + codes.NOT_A_PROJECT + r"[a-z][a-z0-9-]{1,30}\Z")
    try:
        folders = sorted(f for f in (p.shared / "tenants").iterdir() if alias.fullmatch(f.name))
    except (OSError, AttributeError, TypeError):
        return []
    written = {}
    for f in folders:
        try:
            written[f.name] = datetime.datetime.strptime(
                jsonlimit.loads(_read_text(f / "pull-state.json", 4096))["written"], "%Y-%m-%dT%H:%M:%SZ").replace(
                tzinfo=datetime.timezone.utc)
        except (OSError, ValueError, KeyError, TypeError):
            continue
    latest = max(written.values(), default=None)
    for f in folders:
        try:
            state = jsonlimit.loads(_read_text(f / "pull-state.json", 4096))
            if not isinstance(state, dict) or state.get("state") != "failed":
                continue
            since = datetime.datetime.strptime(state["since"], "%Y-%m-%dT%H:%M:%SZ").replace(
                tzinfo=datetime.timezone.utc)
        except (OSError, ValueError, KeyError, TypeError):
            continue
        day = since.strftime("%Y-%m-%d")
        if latest and written.get(f.name) and latest - written[f.name] > datetime.timedelta(days=2):
            continue        # the pull runs for other tenants and no longer asks for this one: its token was taken away
        if state.get("word") == "token":
            out.append(Item("billed", "the dashboard token of %s is refused since %s, no billed cost is pulled: "
                            "make a new token" % (f.name, day), WHERE_TERMINAL, source="billed token %s" % f.name))
        elif now - since > datetime.timedelta(hours=BILLED_PULL_HOURS):
            out.append(Item("billed", "the dashboard pull of %s fails since %s" % (f.name, day), "",
                            kind="dev", source="billed pull %s" % f.name))
    return out


def host_items(path: Path | None = None, now: datetime.datetime | None = None) -> list[Item]:
    """What the regular host check found (awb/hostwatch.py) as one item: awb units whose last run failed and files
    of the seal that differ from the live release; nothing when the check is clean or this host has none. The key of
    its wait history names the units and the files, not the times."""
    from awb import hostwatch

    try:
        view = hostwatch.read(path, now)
        text = hostwatch.line(view)
    except Exception:
        return []
    if not text:
        return []
    key = "host %s %s %s %s" % (view["state"], " ".join(u["unit"] for u in view["units"]),
                                " ".join(d["path"] for d in view["drift"]),
                                " ".join(a["area"] for a in view["access"]))
    return [Item("host", text[len("host: "):], "", source=key)]


def unit_items(path: Path | None = None, run=None) -> list[Item]:
    """The awb units whose OnFailure= mail went out (awb/unitfail.py) and that have not run with success since: one
    item each for him, first and marked FAILED and one for the dev view of development. Unit names, words and German
    times only."""
    import subprocess

    from awb import unitfail, when

    try:
        rows = unitfail.current(path, run or subprocess.run)
    except Exception:
        return []
    out: list[Item] = []
    for r in rows:
        try:
            since = when.full(datetime.datetime.strptime(r["since"], "%Y-%m-%dT%H:%M:%SZ").replace(
                tzinfo=datetime.timezone.utc))
        except ValueError:
            since = r["since"]
        text = "%s FAILED (%s) at %s, mailed; journalctl -u %s -n 50" % (r["unit"], r["result"], since, r["unit"])
        out.append(Item("unit", text, "", kind="failed", source="unit failed %s" % r["unit"]))
        out.append(Item("unit", "%s failed (%s) at %s: development reads the journal" % (r["unit"], r["result"], since),
                        "", kind="dev", source="unit failed dev %s" % r["unit"]))
    return out


def client_items(path: Path | None = None) -> list[Item]:
    """A Claude login of this host that ends soon or has ended (awb/clients.py), with the command that renews it: the
    login is his alone, in his browser."""
    from awb import clients

    try:
        view = clients.read(path)
        out = [Item("login", text, WHERE_TERMINAL, clients.login_command(role), source="claude login %s" % role,
                    important="security")
               for role, text in clients.warnings(view)]
        old = clients.old_build(view)
        return out + ([Item("build client", old, "", kind="dev", source="build client old")] if old else [])
    except Exception:
        return []


def collect(p: config.Paths | None = None, queue: Path | None = None, runs: Path | None = None,
            view: str = "decisions", code: str | None = None, record: bool = False,
            now: datetime.datetime | None = None, folded: bool = True) -> tuple[list[Item], int]:
    """The items of VIEW (see `decide`; a long list of decisions is folded, see `fold`, unless FOLDED is off) and the count of parked projects. With RECORD the
    items of every view go into the wait history (awb/ownerwaits.py) first and each item carries its hours; a history
    that cannot be written leaves the items without hours."""
    from awb import devask, liveres, projects

    p = p or config.paths()
    items = unit_items()                                      # a failed unit first (UX fix 2)
    owner, parked = open_items(p)
    items += owner
    items += queue_items(queue)
    decisions = decision_items(build_open_file(queue), now, console_answers())
    since = {id(it): it.waited for it in decisions}
    items += decisions
    items += export_items(p, queue)
    commits = projects.note_commits()
    items += [Item(n["project"], "held note %s after %s" % (n["file"], n["after"]), "", kind="dev")
              for n in projects.held_notes(p) if n["after"] not in commits]
    items += build_items(runs)
    items += host_items()
    items += client_items()
    items += billed_items(p)
    items += dataset_items()
    items += refresh_items()
    items += report_items()
    items += lab_run_items(p)
    items += tenant_mode_items()
    items += import_failed_items(p)
    items += winlab_items()
    items += winlab_ending_items()
    egress = winlab_egress_items()
    items += [it for it in egress if it.where]                # a missing or changed rule waits on him
    online = winlab_online_items() + winlab_sent_items() + [it for it in egress if not it.where]
    items += online                                           # lines of what is, no wait of his
    items += devask.status_items(p, view)
    from awb import statusstep

    for it in items:
        if it.kind != "done" and _DEV_LEAD.sub("", it.text.lower()).startswith(_DEV_START):
            it.kind = "dev"
            it.unclear = False
        if not it.where and not it.kind:
            steps = statusstep.of("%s: %s" % (it.label, it.text))
            if steps and not statusstep.his(steps):
                it.kind = "dev"           # a status line whose step is not his: off his list, on the dev view
    world = liveres.World(p, now)
    merged = money_items(p, items, world, now)
    global LAST_PARKED, LAST_AGED, LAST_WAITING, LAST_MERGED
    if record:
        global LAST_RECORD
        LAST_RECORD = record_waits(p, items, online, now, world)
    else:
        classify(items, _annotate_only(items, online, now), world, now)
    for it in decisions:                   # a decision waits since the date of its entry, not since the first list
        if since[id(it)] is not None:
            it.waited = max(it.waited or 0.0, since[id(it)])
    LAST_AGED = sorted((it for it in items if it.aged), key=lambda it: (it.since, it.label, it.handle))
    items, LAST_PARKED = park([it for it in items if not it.aged], now)
    LAST_MERGED = answer_items(items)
    lines = [it for it in LAST_MERGED if it.kind == "answers"]
    LAST_MERGED = [it for it in LAST_MERGED if it.kind != "answers"] + merged
    if view != "all":
        items += lines
        gone = {id(it) for it in LAST_MERGED}
        items = [it for it in items if id(it) not in gone]
    LAST_WAITING = [it for it in items if it.kind in QUESTIONS and not it.quiet and not it.unclear]
    global LAST_UNCLEAR
    LAST_UNCLEAR = 0
    out = decide(items, view, code)
    return fold(out, items) if folded and view == "decisions" else out, parked


QUESTIONS = ("owner", "decision", "resources", "answers")
"""The kinds that ask him something: an item of an OPEN.md, a decision of build/OPEN.md and the lines on
the resources of a project."""


def money_items(p: config.Paths, items: list[Item], world, now: datetime.datetime | None = None) -> list[Item]:
    """Add the money line of each project whose resources live and bill (liveres.line) to ITEMS and return the open
    questions that name one of them: they merge into that line, whatever their age (a near day keeps its own line).
    A parked or closed project counts too: a machine does not stop with its project."""
    from awb import codes, liveres, ownerage, projects

    today = world.now.date()
    asked: dict[str, list[Item]] = {}
    for it in items:
        if it.kind == "owner" and not it.unclear and not it.quiet and not ownerage.near_day(it.source, today):
            asked.setdefault(it.label, []).append(it)
    merged: list[Item] = []
    try:
        rows = projects.load(p)
    except Exception:
        return []
    for r in rows:
        if r.state == "deleted" or not codes.is_project_code(r.code) or Path(r.path) != p.projects_root / r.code:
            continue
        live = world.of(r.code)
        hits = [(it, found) for it in asked.get(r.code, []) if (found := liveres.named(it.source, live))]
        q = liveres.line(live, [x for _, found in hits for x in found], world.now)
        if q is None:
            continue
        for it, _ in hits:
            it.extra = "money"
            merged.append(it)
        n = len(hits)
        brief = q.text if len(q.text) <= TEXT_MAX else q.text.removesuffix(": keep or stop?")
        items.append(Item(r.code, _short(brief), WHERE_SESSION, RESOURCES_ANSWER + (
            "\n%d open question%s it: awb owner status --all %s" % (n, " names" if n == 1 else "s name", r.code)
            if n else ""), "resources", app=project_app(p, r.code, Path(r.path)),
            source="live resources of %s" % r.code, shown=q.text, important="resource", per_day=q.per_day, live_since=q.since))
    return merged


def answer_items(items: list[Item]) -> list[Item]:
    """The answers to a customer as one line per project: a single one stays as it is, of several the items and the
    one line (kind answers) that stands for them come back."""
    per: dict[str, list[Item]] = {}
    for it in items:
        if it.kind == "owner" and it.important == "customer":
            per.setdefault(it.label, []).append(it)
    out: list[Item] = []
    for code, mine in per.items():
        if len(mine) < 2:
            continue
        first = min(it.live_since for it in mine)
        out += mine + [Item(code, "%d answers to the customer wait since %s" % (len(mine), first), WHERE_SESSION,
                            "awb owner status --all %s" % code, "answers", app=mine[0].app, source="answers of %s" % code,
                            important="customer", live_since=first,
                            waited=max((it.waited or 0.0 for it in mine), default=None))]
    return out


def fold(shown: list[Item], items: list[Item]) -> list[Item]:
    """SHOWN, a list of the view "decisions", with at most about LIST_MAX lines: a longer one keeps every important
    item, every failure and every system item and folds the rest from ITEMS, the list before the cut per project. One
    line per project for its ordinary questions, one for the decisions of the Workbench, one per project for lab
    runs with failed deletes and one for the late answers of development; an open lab run or a kept bucket is in the
    money line of its project. An unclear question waits on its project and is counted by `render` alone."""
    if len(shown) <= LIST_MAX:
        return shown
    global LAST_UNCLEAR
    LAST_UNCLEAR = sum(1 for it in items if it.unclear and not it.quiet and it.kind == "owner")
    money = {it.label for it in shown if it.kind == "resources"}
    groups: dict[tuple, list[Item]] = {}
    out: list[Item] = []
    for it in shown:
        if it.kind in ("more", "owner", "decision") and not it.important:
            continue
        if it.extra == "open" and it.label in money:
            continue
        if it.extra == "failed" or it.kind == "dev-overdue":
            key = (it.extra or it.kind, it.label if it.extra else "")
            if key not in groups:
                out.append(Item(it.label if it.extra else "development", "", it.where, it.block, it.kind,
                                source=it.source))
                groups[key] = [out[-1]]
            groups[key].append(it)
            continue
        out.append(it)
    for (what, _), (line, *mine) in groups.items():
        n = len(mine)
        if n == 1:
            out[out.index(line)] = mine[0]
        elif what == "failed":
            what_left = "creates " + NOT_RECORDED if all(NOT_RECORDED in i.source for i in mine) else "failed deletes"
            line.text, line.waited = "%d lab runs ended with %s" % (n, what_left), max(i.waited or 0.0 for i in mine)
            line.block = "\n".join(dict.fromkeys(i.block for i in mine if i.block))
        else:
            line.kind, line.where, line.text = "", "", "%d answers of development are late: awb dev status" % n
            line.block = None
    for kind, text in (("owner", "%d open question%s"), ("decision", "%d open decision%s of build/OPEN.md")):
        per: dict[str, list[Item]] = {}
        for it in items:
            if it.kind == kind and not it.unclear and not it.quiet and not it.important:
                per.setdefault(it.label, []).append(it)
        for label, mine in per.items():
            if len(mine) == 1:
                out.append(mine[0])
                continue
            out.append(Item(label, text % (len(mine), "s"), WHERE_SESSION if kind == "owner" else WHERE_STEERING,
                            "awb owner status --all %s" % label, "folded", item=len(mine),
                            waited=max((i.waited or 0.0 for i in mine), default=None)))
    return out


def classify(items: list[Item], entries: list[dict], world, now: datetime.datetime | None = None) -> None:
    """Say of each open question whether it is important, and of each other one that is old what became of it
    (awb/ownerage.py). ENTRIES is the wait history: an owner item waits from its date or from the first sight or the
    last touch of its text when that is later, so an item that changed starts again; a decision from its date, or
    from the change when another entry of the diary ended as it came. A text the history has not seen
    yet is new to him, whatever its date. An item the history never holds (unclear) counts by its date alone. Important is a day that is
    near and an answer to the customer that lies in the project; the money line of a project is `money_items`."""
    from awb import ownerage, owneranswer, ownerwaits, projects

    now = now or datetime.datetime.now(datetime.timezone.utc)
    current = {e["key"]: e for e in entries if e["end"] is None}
    ended = {(e["code"], e["end"]) for e in entries if e["end"]}
    customers = {}
    try:
        customers = {r.code: Path(r.path) for r in projects.load(world.p) if r.customer != projects.NO_CUSTOMER} \
            if world is not None else {}
    except Exception:
        pass
    for it in items:
        if it.kind not in ("owner", "decision") or it.quiet or it.kind == "owner" and is_scrub_report(it.source):
            continue                        # a report on the scrub of an import is an ask to development
        if ownerage.near_day(it.source, now.date()) and not it.unclear:
            it.important = "deadline"
            continue
        if it.extra == "money":
            continue                        # merged into the money line of its project
        day = (ownerage.stated_day(it.source) if it.kind == "owner"
               else _decision_day(it.source) if ownerage.DECISIONS_AGE else None)
        entry = current.get(ownerwaits.item_key(it))
        root = customers.get(it.label) if it.kind == "owner" and not it.unclear else None
        if root is not None and ownerage.names_answer(it.source, root):
            begun = ownerage.midnight(day) if day else ownerwaits.parse(entry["first"]) if entry else now
            if now - begun < datetime.timedelta(days=ownerage.ANSWER_DAYS):
                it.important, it.live_since = "customer", begun.date()
                continue
        if day is None:
            continue
        start = ownerage.midnight(day)
        if entry is not None:
            seen = entry.get("touched") or (entry["first"] if it.kind == "owner"
                                            or (entry["code"], entry["first"]) in ended else None)
            start = max(start, ownerwaits.parse(seen)) if seen else start
        elif not it.unclear:
            continue
        gone = ownerage.since(start, now)
        if gone is not None:
            has_default = it.kind == "decision" or owneranswer.default_of(it.source) is not None
            it.aged, it.since = ownerage.state_of(it.source, has_default), gone


def _decision_day(entry: str) -> datetime.date | None:
    parts = decision_parts(entry)
    m = _DECISION_DATE.search(parts[0][:DECISION_DATE_WITHIN]) if parts else None
    try:
        return datetime.date(int(m[1]), int(m[2]), int(m[3])) if m else None
    except ValueError:
        return None


def important_items(items: list[Item]) -> list[Item]:
    """The important items of ITEMS, the costliest first, then the oldest: by the resources they are about, else by
    the hours they wait. An unknown cost comes after every known one."""
    def age(it: Item) -> float:
        lived = (datetime.date.today() - it.live_since).days * 24.0 if it.live_since else 0.0
        return max(lived, it.waited or 0.0)
    return sorted((it for it in items if it.important and it.kind not in ("dev", "done", "more") and not it.quiet),
                  key=lambda it: (-(it.per_day or 0), -age(it)))


def unpark(name: str, p: config.Paths | None = None, now: datetime.datetime | None = None) -> int:
    """`awb owner status --unpark CODE|HANDLE`: bring the aged and parked items of a project back, or the one item (or
    decision) of a handle. Their days start again now. Returns how many waits were touched; the lists of the
    shared side follow at once. Raises ValueError for a name that is neither."""
    from awb import codes, ownerwaits

    p = p or config.paths()
    name = name.strip().lower()
    if codes.is_project_code(name):
        n = ownerwaits.touch(name, now)
    else:
        collect(p, view="all", record=True, now=now)
        found = [it for it in LAST_AGED + LAST_PARKED + LAST_WAITING if it.handle and it.handle == name]
        if not found:
            raise ValueError("--unpark takes a project code, tcp-xxxx, or a handle of awb owner status --aged")
        n = ownerwaits.touch(found[0].label, now, only=ownerwaits.item_key(found[0]))
    if n:
        collect(p, view="all", record=True, now=now)
    return n


def _annotate_only(items: list[Item], skip: list[Item] = (), now: datetime.datetime | None = None) -> list[dict]:
    """The hours of the wait history on ITEMS without recording them (the mail, the console): a history that cannot
    be read leaves them without hours. Returns the history."""
    from awb import ownerwaits

    try:
        entries = ownerwaits.load()
        ownerwaits.annotate(waiting(items, skip), entries, now)
        return entries
    except Exception:
        return []


def park(items: list[Item], now: datetime.datetime | None = None) -> tuple[list[Item], list[Item]]:
    """(the items that stay, the parked ones): an owner item of a project without a date that waits ownerwaits.PARK_DAYS or longer
    since it was last touched is parked (his yes U5 of 2026-12-21). An important item, a failure, a lab run, a system
    item or an item without hours never is."""
    from awb import codes, ownerage, ownerwaits

    stay, parked = [], []
    for it in items:
        if (it.waited is not None and it.kind == "owner" and not it.important and it.extra != "money"
                and ownerage.stated_day(it.source) is None and codes.is_project_code(it.label)
                and it.waited >= ownerwaits.PARK_DAYS * 24):
            parked.append(it)
        else:
            stay.append(it)
    parked.sort(key=lambda it: -(it.waited or 0.0))
    return stay, parked


def waiting(items: list[Item], skip: list[Item] = ()) -> list[Item]:
    """The items the wait history measures: no tooling or steering item, no task that ended, no unclear owner item
    (the project rewrites it, the wait is not his), no quiet item (no step of his now) and no line of a lab machine that is online (a probe the hourly
    timer cannot make, so it would open and close every hour)."""
    leave = {id(it) for it in skip}
    return [it for it in items if it.kind not in ("done", "dev", "more") and not it.unclear and not it.quiet
            and id(it) not in leave and it.label]


def record_waits(p: config.Paths, items: list[Item], skip: list[Item] = (),
                 now: datetime.datetime | None = None, world=None) -> str:
    """Record ITEMS in the wait history, give each its hours and its age (`classify`) and write the summary and the
    list of the aged items of the shared side. Returns a word for `awb owner status --record`."""
    from awb import codes, liveres, ownerage, owneranswer, ownerwaits

    measured = waiting(items, skip)
    world = world or liveres.World(p, now)
    by_key = {}
    for it in measured:
        by_key.setdefault(ownerwaits.item_key(it), it)

    def marks(entries: list[dict]) -> None:
        classify(items, entries, world, now)
        for e in entries:
            e.pop("aged", None), e.pop("held", None)
            it = by_key.get(e["key"]) if e["end"] is None else None
            if it is not None and it.aged:
                e["aged"] = it.aged
            elif it is not None and (it.kind != "owner" or it.important or it.extra == "money"
                                      or ownerage.stated_day(it.source) is not None):
                e["held"] = True

    try:
        entries = ownerwaits.record(measured, now, marks=marks)
    except OSError as err:
        classify(items, [], world, now)
        return "not recorded: %s" % type(err).__name__
    ownerwaits.annotate(measured, entries, now)
    shared = ownerwaits.write_summary(p, entries, now)
    ownerwaits.write_aged(p, [(it.label, owneranswer.item_hash(it.source), it.aged, it.since) for it in items
                              if it.aged and it.kind == "owner" and codes.is_project_code(it.label)], now)
    open_n = sum(1 for e in entries if e["end"] is None)
    return "%d open, %d closed in %d days; board summary %s" % (
        open_n, len(entries) - open_n, ownerwaits.KEEP_DAYS, "written" if shared else "not written")


def count(items: list[Item]) -> int:
    """The items without the lines that only count others."""
    return sum(1 for it in items if it.kind != "more")


def cost_text(it: Item) -> str:
    """`, 12.30 EUR per day` of an important item about resources; an unknown cost is said and never guessed. The
    money line names its cost itself."""
    if it.kind == "resources" or it.important != "resource":
        return ""
    return ", cost not known" if it.per_day is None else ", about %s EUR per day" % it.per_day


def aged_lines(aged: list[Item] | None = None, parked_items: list[Item] | None = None,
               code: str | None = None) -> list[str]:
    """`awb owner status --aged`: the defaults in force, the parked items, the undated ones older than
    ownerwaits.PARK_DAYS, each with its handle, and how one comes back; of project CODE alone
    when it is given."""
    from awb import ownerage, ownerwaits

    aged = [it for it in (LAST_AGED if aged is None else aged) if code in (None, it.label)]
    parked_items = [it for it in (LAST_PARKED if parked_items is None else parked_items) if code in (None, it.label)]
    if not aged and not parked_items:
        return ["no owner item is aged"]

    def name(it: Item) -> str:
        return "%s %s" % (it.label, it.handle) if it.handle else it.label

    force = [it for it in aged if it.aged == ownerage.DEFAULT]
    held = [it for it in aged if it.aged == ownerage.PARKED]
    out = []
    if force:
        out.append("default in force: %d (no answer in %d days; the session goes on with it, nothing is carried out)"
                   % (len(force), ownerage.DAYS))
        out += ["    %s  default in force since %s: %s; the question: %s" % (
            name(it), it.since, _short(_default(it)), _question(it)) for it in force]
    if held:
        out.append("parked: %d, needs his word when it matters (no default is taken)" % len(held))
        out += ["    %s  parked since %s, needs his word when it matters: %s" % (name(it), it.since, _question(it))
                for it in held]
    if parked_items:
        out.append("parked: %d without a date, older than %d days" % (len(parked_items), ownerwaits.PARK_DAYS))
        out += ["    %s  waits %s: %s" % (name(it), ownerwaits.hours_text(it.waited or 0), _question(it))
                for it in parked_items]
    out.append("bring one back: awb owner status --unpark HANDLE (or a project code); answer one: "
               "awb owner answer HANDLE --default | --word TEXT, a decision in the steering session")
    return out


def counts_line(items: list[Item]) -> str:
    """`and 14 more: 4 important, 3 with questions of the projects, 1 with decisions, 6 others: awb owner status`."""
    n = count(items)
    important = sum(1 for it in items if it.important)
    asked = sum(1 for it in items if not it.important and (it.kind == "owner" or it.kind == "folded"
                                                           and it.label != DECISION_LABEL))
    decided = sum(1 for it in items if not it.important and it.label == DECISION_LABEL and it.kind != "more")
    said = [text % k for k, text in ((important, "%d important"), (asked, "%d with questions of the projects"),
                                     (decided, "%d with decisions"), (n - important - asked - decided, "%d others")) if k]
    return "and %d more: %s: awb owner status" % (n, ", ".join(said) or "none")


def parked_questions(p: config.Paths) -> list[str]:
    """The one question of the week per project with parked items, at most WEEK_PROJECTS of them, the projects with the
    latest work (their STATE.md) first."""
    from awb import codes

    per: dict[str, int] = {}
    for it in LAST_AGED + LAST_PARKED:
        if it.aged != "default" and codes.is_project_code(it.label):
            per[it.label] = per.get(it.label, 0) + 1

    def worked(code: str) -> float:
        try:
            return (p.projects_root / code / "STATE.md").stat().st_mtime
        except OSError:
            return 0.0
    return ["%s: %d old question%s parked, still relevant? awb owner status --aged %s" % (
        code, per[code], "" if per[code] == 1 else "s", code)
        for code in sorted(per, key=lambda c: (-worked(c), c))[:WEEK_PROJECTS]]


def _default(it: Item) -> str:
    from awb import owneranswer

    return owneranswer.default_of(it.source) or (it.block or "").removeprefix("Default: ")


def _question(it: Item) -> str:
    """The text of a parked item without its default: nobody reads it as taken."""
    plain = " ".join((it.source or it.text).replace("**", "").replace("`", "").split())
    return _short(re.split(r"\(?\bDefault:\s*", plain, maxsplit=1, flags=re.I)[0].strip() or it.text)


def week_line(now: datetime.datetime | None = None) -> str:
    """The one line of the Monday mail on the week behind it, from the last `collect`: how many items went into their
    default, how many were parked, how many wait for more than seven days and how many of these are important."""
    from awb import ownerwaits, when

    today = when.today(now or datetime.datetime.now(datetime.timezone.utc))
    week = [it for it in LAST_AGED if 0 <= (today - it.since).days < WEEK_DAYS]
    force = sum(1 for it in week if it.aged == "default")
    parked = len(week) - force + sum(1 for it in LAST_PARKED if it.waited is not None
                                     and it.waited < (ownerwaits.PARK_DAYS + WEEK_DAYS) * 24)
    old = [it for it in LAST_WAITING if (it.waited or 0) > WEEK_DAYS * 24]
    if not (force or parked or old):
        return ""
    return ("the week: %d closed by default, %d parked, %d unanswered for more than %d days, %d of them important: "
            "awb owner status --aged" % (force, parked, len(old), WEEK_DAYS, sum(1 for it in old if it.important)))


def render(items: list[Item], parked: int, note_lines: list[str] | tuple = (),
           parked_items: list[Item] | None = None, aged: list[Item] | None = None, mail: bool = False) -> list[str]:
    """The list: the failed units, the first three important items, then one line per item, the block
    indented under it, the parked items (their count alone when they are many), then the notes. A status line that names no step gets its step lines under it (`statusstep.lines`: whose step it is and the
    command). PARKED_ITEMS and AGED None take the ones of the last `collect`; of the aged ones it says the counts. The
    MAIL says nothing of what is parked or aged; one of more than MAIL_WHOLE items shows the failed units, the first
    three important items and one line with the counts of the rest."""
    from awb import ownerwaits, statusstep

    parked_items = LAST_PARKED if parked_items is None else parked_items

    if not items:
        head = ["nothing waits on you"]
    else:
        head = ["%d item%s wait on you" % (count(items), "" if count(items) == 1 else "s")]
    lines = list(head)
    aged = LAST_AGED if aged is None else aged
    ranked = important_items(items)
    first = ranked[:FIRST_IMPORTANT]
    lead = {id(it) for it in first}
    failed = [it for it in items if it.kind == "failed"]
    rest = [it for it in items if it.kind != "failed" and id(it) not in lead]
    more = len(ranked) - len(first)
    short = mail and count(items) > MAIL_WHOLE
    if short:
        rest = []
    for it in failed + ([None] if first else []) + first + ([True] if more else []) + rest:
        if it is None:
            lines.append("important, the costliest and the oldest first:")
            continue
        if it is True:
            if not short:
                lines.append("%d more important item%s in the list below" % (more, "" if more == 1 else "s"))
            continue
        if it.kind in ("more", "dev-overdue"):
            lines.append(it.text)
            continue
        text = "%s  %s" % (it.shown or it.text, UNCLEAR_MARK) if it.unclear else it.shown or it.text
        if it.important and it.important != "security":   # a security line says itself what it is
            text += "  (%s%s)" % (it.important, cost_text(it))
        if it.kind == "export":
            line = "%s: %s  [%s]" % (it.label, text, it.where)
        else:
            label = "%s %s" % (it.label, it.handle) if it.handle else it.label
            line = "%s  %s  [%s]" % (label, text, it.where) if it.where else "%s: %s" % (it.label, text)
        if it.waited is not None:
            from awb import ownerwaits

            line += "  waits %s" % ownerwaits.hours_text(it.waited)
        lines.append(line)
        for ln in (it.block or "").splitlines():
            lines.append("    %s" % ln)
        if not it.where:
            lines += statusstep.lines(line)
    if short:
        lines.append(counts_line([it for it in items if it.kind != "failed" and id(it) not in lead]))
    if any(it.kind == "folded" or it.kind == "owner" for it in items) and LAST_UNCLEAR and not mail:
        lines.append("%d unclear item%s of OPEN.md wait on their projects, not on you: awb owner status --all" % (
            LAST_UNCLEAR, "" if LAST_UNCLEAR == 1 else "s"))
    if parked:
        lines.append("%d parked project%s not listed" % (parked, "" if parked == 1 else "s"))
    if len(parked_items) > PARKED_SHOWN:
        lines.append("parked: %d items without a date, older than %d days: awb owner status --aged" % (
            len(parked_items), ownerwaits.PARK_DAYS))
    elif parked_items:
        lines.append("parked: %d item%s older than %d days, back when touched (awb owner status --unpark CODE)" % (
            len(parked_items), "" if len(parked_items) == 1 else "s", ownerwaits.PARK_DAYS))
        for it in parked_items:
            lines.append("    %s: %s  waits %s" % (it.label, it.shown or it.text, ownerwaits.hours_text(it.waited or 0)))
    if aged and not mail:
        force = sum(1 for it in aged if it.aged == "default")
        lines.append("aged: %d default%s in force, %d parked until his word matters: awb owner status --aged" % (
            force, "" if force == 1 else "s", len(aged) - force))
    for ln in note_lines:
        lines += [ln] + statusstep.lines(ln)
    return lines


MAIL_MAX = 4000
"""Characters of one owner mail: the key service's notify refuses a longer message (NOTIFY_MAX of awb/tcp/keys.py)."""


def fit(lines: list[str], limit: int = MAIL_MAX) -> str:
    """The mail body within LIMIT: whole items from the top, then one line that counts the items left out."""
    body = "\n".join(lines) + "\n"
    if len(body) <= limit:
        return body
    starts = [i for i, ln in enumerate(lines) if i and not ln.startswith("    ")]
    for cut in reversed(starts):
        left = sum(1 for i in starts if i >= cut)
        tail = "... %d more line%s left out, the console lists them all\n" % (left, "" if left == 1 else "s")
        body = "\n".join(lines[:cut]) + "\n" + tail
        if len(body) <= limit:
            return body
    return body[:limit]


def mail(p: config.Paths | None = None, send=None, queue: Path | None = None, runs: Path | None = None,
         now: datetime.datetime | None = None) -> str:
    """The daily mail (the owner's timer, 08:00 Europe/Berlin): the list through the key service's notify, the way
    `mail_owner_commands` sends. The mail goes to the owner, so it is inside (B-089): the body is sent as written, with
    no content check; nothing is sent for an empty list. It names three important items and counts the rest; what aged or was parked
    has one line on a Monday and none on another day. Returns a word: "sent", "empty" or "not sent: why"."""
    p = p or config.paths()
    from awb import when

    items, parked = collect(p, queue, runs, now=now)
    note_lines = notes(p=p, view="decisions")
    monday = when.today(now or datetime.datetime.now(datetime.timezone.utc)).weekday() == 0
    week = [ln for ln in [week_line(now)] + parked_questions(p) if ln] if monday else []
    if not items and not note_lines and not week:
        return "empty"
    if send is None:
        return "not sent: no mail path"      # `awb owner status --mail` (awb/tcp/owner.py) passes the key service's
    lines = render(items, parked, note_lines, parked_items=[], mail=True)
    if week:
        lines[1:1] = week      # near the top: a long mail loses its end (`fit`)
    unclear = sum(1 for it in items if it.unclear)
    if unclear:
        lines.insert(1, "%d unclear item%s, the project rewrites %s" % (
            unclear, "" if unclear == 1 else "s", "it" if unclear == 1 else "them"))
    body = fit(lines)
    failed = sum(1 for it in items if it.kind == "failed")
    subject = ("Workbench: %d unit%s FAILED, %d item%s wait on you" % (
        failed, "" if failed == 1 else "s", count(items), "" if count(items) == 1 else "s") if failed
               else "Workbench: %d item%s wait on you" % (count(items), "" if count(items) == 1 else "s") if items
               else "Workbench: nothing waits on you, %d note%s" % (len(note_lines), "" if len(note_lines) == 1 else "s"))
    try:
        word = send(subject, body)
    except Exception:
        return "not sent: refused"
    return "sent" if word == "sent" or word is True else "not sent: refused"
