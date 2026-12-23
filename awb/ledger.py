"""The activity ledger and the reports made from it.

    awb ledger add --kind K --done TEXT [--project C] [--customer C] [--partner C] [--tag T]... [--outcome TEXT]
                   [--deliverable P]... [--open TEXT]... [--date D]
                   [--qtype T [--services S,S] [--facts KB-XXXX]... [--gap TEXT]]     with --kind inquiry
    awb ledger list [--from D] [--to D]
    awb ledger request --done TEXT --started HH:MM|--start-words TEXT|--minutes N [--ended HH:MM] [--inside C]
                       [--tag T]... [--kind K] [--outcome TEXT] [--deliverable P]... [--date D]
    awb ledger fix-request [--started HH:MM] [--ended HH:MM] [--minutes N] [--inside C]
    awb ledger drop --date D --match TEXT [--inside C|--project C] [--reason TEXT] [--dry-run]
    awb ledger rename --date D --match TEXT (--done NEW|--set-project C) [--inside C|--project C] [--reason TEXT]
                      [--dry-run]
    awb report --by customer|tech|kind|project [--from D] [--to D] [--format md|html] [--steps]
    awb report --by questions                     the monthly count of replies that end with a question
    awb report --period [--from D] [--to D] ...   the period report in three blocks (awb/period.py)
    awb report --codes [--out FILE] [--put] ...   the codes file of the report workbook (awb/reportcodes.py)

One file per ISO week, `<shared>/ledger/YYYY-Www.jsonl` (the ISO year and week of the entry's date), one JSON
object per line with the fields of `FIELDS`. A line is appended under an exclusive `fcntl` lock on the week file
itself and written whole, so two sessions that append at the same time give two whole lines.

What goes in. The project is a project code or "none", the customer a top-level CUST code or "none", the partner
a top-level PART code or "none"; a value of another shape is refused and never repeated, because it may be a name
typed by mistake. Tags come from `rules/tags.txt`, the kind from `KINDS`. The texts (done, outcome, each
deliverable, each open item) are one line each without a control character and are kept as written: the ledger
runs no name, structured data or secret check inside (DMZ 4, owner's word of 2026-11-25). A name, an address, a
host name, a UUID or a key in a text is written and shown as it is; what leaves the host is checked at its exit.

What comes out. `awb ledger list` and `awb report` show the texts as written. A report is grouped by the key,
newest first inside a group. It carries codes, dates, kinds and tags besides his texts. It is written in plain
style: no em-dash and no comma before "and" or "or" (`plain` rewrites both in his texts too).

Requests. A side task the owner does inside a running project session (someone asks to look at something, a
document to fix) is its own item: when he says "write it to the report" ("Запиши в отчет") the session runs `awb
ledger request`. The entry carries five more fields, `REQUEST_FIELDS`: request (true), inside (the code of the host
project the session runs in or none), start and end (German time to the minute, `2026-12-02T18:10+01:00`, from
awb/when.py) and minutes (end minus start). Its project, customer and partner are none: the item is a plain
description of the task (he finds who asked in his work mail), never counted as work of the host project, and
every request is one line of its own. The start is given (--started HH:MM), taken from the session history
(--start-words: the newest prompt of this project's newest transcript that holds these words) or counted back
(--minutes N); the end is --ended HH:MM or now. `awb ledger fix-request` sets the start or the end of the newest
request again when the owner corrects them. An entry without the five fields is an ordinary entry, so every older
week file stays valid.

Drop and rename (dev ask 2026-12-11-tcp-bqxi-13). The report holds blocks of work, not every small step.
`awb ledger drop` removes the entries of one date whose done text holds a text (case-insensitive), at most
`MAX_DROP` at once; `awb ledger rename` sets the done text of exactly one. The week file is rewritten under the
same exclusive lock as an append. History stays append-only: every removed or renamed line goes whole into
`<shared>/ledger/dropped/YYYY-Www.jsonl` (`DROP_FIELDS`: dropped_at, action, reason, entry). A session that runs
in a project folder may touch only entries whose inside or project is that project's code.

Smaller steps. `awb report --by project` (and `awb report --period`, awb/period.py) folds the entries of one
project and one day of a kind of `STEP_KINDS` without a deliverable into one line "N smaller steps" under the block
entries of that day, when there are two or more; `--steps` lists every entry. A request is never folded.

Questions. An inquiry entry (kind inquiry) of a customer or partner question carries four more fields,
`INQUIRY_FIELDS`: qtype (the type of the question, one of `QTYPES`), services (the service keys it was about, as
`awb kb demand` knows them), facts (the ids of the facts that answered it) and gap (one short line what no fact
covered, empty when the facts covered it; a text like the others, kept as written). `awb kb questions`
(awb/inquiries.py) reads them. An entry without the four fields is an ordinary entry.

Messages name fields, counts, week files and line numbers. They never carry a text.
"""
from __future__ import annotations

try:
    import fcntl
except ImportError:          # Windows laptop: not on the clean path there (B-138)
    fcntl = None
import html
import json
import os
import re
import stat
import sys
import unicodedata
from contextlib import contextmanager
from dataclasses import dataclass, field
from datetime import date, timedelta
from pathlib import Path

from awb import oserr
from awb import rulesdir
from awb import codes, config
from awb import jsonlimit

EXIT_OK = 0
EXIT_FINDINGS = 1
EXIT_ERROR = 2

KINDS = ("proof", "inquiry", "pricing", "tender", "training", "tooling", "code", "other")
FIELDS = ("date", "project", "customer", "partner", "tags", "kind", "done", "outcome", "deliverables", "open")
REQUEST_FIELDS = ("request", "inside", "start", "end", "minutes")
"""The fields of a request entry (awb ledger request), on top of FIELDS; an ordinary entry has none of them."""
INQUIRY_FIELDS = ("qtype", "services", "facts", "gap")
"""The fields of a customer or partner question (awb ledger add --kind inquiry --qtype), on top of FIELDS."""
QTYPES = ("offered", "limit", "flavor-sizing", "price", "migration-path", "mapping", "api-behaviour", "how-to",
          "compliance", "other")
"""The types of a question; awb/inquiries.py reports by them."""
MAX_FACTS = 30
"""Fact ids of one inquiry at most."""
MAX_SERVICES = 12
REQUEST_KIND = "inquiry"
"""The kind of a request when the session gives none."""
MAX_MINUTES = 100 * 60
"""Minutes of one request at most."""
BY = ("customer", "tech", "kind", "project")
FORMATS = ("md", "html")
NONE = "none"
WITHHELD = "(withheld by the name check)"
"""What the checks of an exit (`projectfacts.export_hits` and its callers) write in place of a text."""

MAX_FILE_BYTES = 32 * 1024 * 1024
"""Maximum bytes read from one weekly ledger file."""

MAX_TEXT = 2000
"""Characters of done and outcome."""
MAX_ITEM = 500
"""Characters of one deliverable or open item."""
MAX_ITEMS = 50
"""Deliverables or open items of one entry."""

RULES_DIR = rulesdir.RULES_DIR
TAGS_FILE = RULES_DIR / "tags.txt"

_WEEK_FILE_RE = re.compile(r"(?P<year>[0-9]{4})-W(?P<week>[0-9]{2})\.jsonl")
_DATE_RE = re.compile(r"[0-9]{4}-[0-9]{2}-[0-9]{2}")
_TAG_RE = re.compile(r"[a-z0-9][a-z0-9.+-]{0,47}")
_DASH_RE = re.compile(r"\s*\u2014\s*|\s+\u2013\s+")
_COMMA_AND_OR_RE = re.compile(r",\s*(?=(?:and|or)\b)", re.IGNORECASE)
_SPACES_RE = re.compile(r"[ \t]{2,}")
MAX_DROP = 5
"""Entries one `awb ledger drop` removes at most."""
DROP_FIELDS = ("dropped_at", "action", "reason", "entry")
"""The fields of a line of `<shared>/ledger/dropped/YYYY-Www.jsonl`; entry is the removed line whole."""
DROPPED_DIR = "dropped"
STEP_KINDS = ("other", "proof", "inquiry")
"""Kinds of an entry that is a smaller step when it has no deliverable (`is_step`)."""
SHOW_CHARS = 80
"""Characters of a done text a drop or rename shows per match."""
_CHECK_CHUNK = 500_000
"""Characters per request of the joined name check (the vault daemon takes requests up to 4 MB)."""


class LedgerError(Exception):
    """A usage or data problem. The message names fields, classes, counts, files and lines, never a value."""


class Refused(LedgerError):
    """Kept for the callers that catch it: no text check inside raises it any more (DMZ 4). Exit 1."""


@dataclass
class Entry:
    date: str
    project: str = NONE
    customer: str = NONE
    partner: str = NONE
    tags: list[str] = field(default_factory=list)
    kind: str = "other"
    done: str = ""
    outcome: str = ""
    deliverables: list[str] = field(default_factory=list)
    open: list[str] = field(default_factory=list)
    request: bool = False
    inside: str = NONE
    start: str = ""
    end: str = ""
    minutes: int = 0
    qtype: str = ""
    services: list[str] = field(default_factory=list)
    facts: list[str] = field(default_factory=list)
    gap: str = ""
    folded: int = 0
    """Only on a line of a report (`fold`): the number of smaller steps it stands for. Never written."""

    def as_dict(self) -> dict:
        keys = FIELDS + (REQUEST_FIELDS if self.request else ()) + (INQUIRY_FIELDS if self.qtype else ())
        return {k: (list(getattr(self, k)) if isinstance(getattr(self, k), list) else getattr(self, k))
                for k in keys}


def today() -> date:
    """The date of today. Tests replace it."""
    return date.today()


# --------------------------------------------------------------------------- small helpers


def plain(text: str) -> str:
    """`text` in plain style: an em-dash (or an en dash between spaces) becomes a comma, a comma directly before
    "and" or "or" goes. Nothing else changes."""
    text = _DASH_RE.sub(", ", text)
    text = _COMMA_AND_OR_RE.sub(" ", text)
    text = _SPACES_RE.sub(" ", text)
    text = text.replace(" ,", ",").replace(",,", ",")
    return text.strip().strip(",").strip()


def parse_date(value) -> date:
    """An ISO date (YYYY-MM-DD) as a date. Raises ValueError without the value."""
    if isinstance(value, date):
        return value
    if not isinstance(value, str) or not _DATE_RE.fullmatch(value):
        raise ValueError("not an ISO date (YYYY-MM-DD)")
    try:
        return date.fromisoformat(value)
    except ValueError:
        raise ValueError("not a valid date") from None


def iso_date(value: str) -> date:
    """argparse type: an ISO date. The error never repeats the value (SafeParser masks it)."""
    return parse_date(value)


def week_name(day) -> str:
    """The ISO week of a date as YYYY-Www, the ISO year included (2027-01-01 is 2026-W53)."""
    y, w, _ = parse_date(day).isocalendar()
    return "%04d-W%02d" % (y, w)


def week_file(p: config.Paths, day) -> Path:
    """The ledger file of the week of `day`."""
    return p.ledger / ("%s.jsonl" % week_name(day))


def _week_span(name: str) -> tuple[date, date] | None:
    m = _WEEK_FILE_RE.fullmatch(name)
    if not m:
        return None
    try:
        monday = date.fromisocalendar(int(m.group("year")), int(m.group("week")), 1)
    except ValueError:
        return None
    return monday, monday + timedelta(days=min(6, (date.max - monday).days))


def load_tags(path: Path | None = None) -> list[str]:
    """The controlled tag list: one tag per line, # starts a comment line."""
    f = Path(path) if path is not None else TAGS_FILE
    try:
        with _directory(f.parent) as folder:
            text = _read_file(folder, f.name, 256 * 1024)
    except (OSError, UnicodeDecodeError):
        raise LedgerError("the tag list rules/tags.txt cannot be read") from None
    out: list[str] = []
    for line in text.splitlines():
        line = line.strip()
        if line and not line.startswith("#") and line not in out:
            out.append(line)
    return out


def clean_tags(tags, known: list[str] | None) -> list[str]:
    """Tags as a list without repeats. A comma list inside one value is split. Unknown tags are refused when
    `known` is given; the message counts them and names none."""
    if tags is None:
        return []
    if isinstance(tags, str):
        tags = [tags]
    out: list[str] = []
    for t in tags:
        if not isinstance(t, str):
            raise LedgerError("tags must be text")
        for part in t.split(","):
            part = part.strip().lower()
            if not part:
                continue
            if not _TAG_RE.fullmatch(part):
                raise LedgerError("a tag must be lower-case letters, digits, dots, plus signs or hyphens")
            if part not in out:
                out.append(part)
    if known is not None:
        unknown = [t for t in out if t not in known]
        if unknown:
            raise LedgerError("%d tag(s) are not in rules/tags.txt; add a tag there before using it" % len(unknown))
    return out


def clean_text(value, what: str, *, required: bool = False, limit: int = MAX_TEXT) -> str:
    """One line of text, stripped. `what` names the field in a message, the value is never shown."""
    if value is None:
        value = ""
    if not isinstance(value, str):
        raise LedgerError("%s must be text" % what)
    value = value.strip()
    if required and not value:
        raise LedgerError("%s is empty" % what)
    if len(value) > limit:
        raise LedgerError("%s is longer than %d characters" % (what, limit))
    if any(unicodedata.category(c) in ("Cc", "Cf", "Cs", "Zl", "Zp") for c in value):
        raise LedgerError("%s must be one line without control or invisible characters" % what)
    return value


def clean_items(values, what: str) -> list[str]:
    if values is None:
        return []
    if isinstance(values, str):
        values = [values]
    out: list[str] = []
    for n, v in enumerate(values, start=1):
        v = clean_text(v, "%s %d" % (what, n), required=True, limit=MAX_ITEM)
        out.append(v)
    if len(out) > MAX_ITEMS:
        raise LedgerError("more than %d %ss" % (MAX_ITEMS, what))
    return out


def clean_code(value, what: str) -> str:
    """"none" or a code of the right shape for the field: project, customer (top-level CUST), partner (top-level
    PART). The value is never repeated: a wrong one may be a name typed by mistake."""
    if value is None or value == "" or value == NONE:
        return NONE
    if not isinstance(value, str):
        raise LedgerError("%s must be a code or none" % what)
    if what == "project":
        if codes.is_project_code(value):
            return value
        raise LedgerError("project must be a project code (tcp- and four characters) or none")
    kind = {"customer": "CUST", "partner": "PART"}[what]
    if codes.is_code(value) and value.count("-") == 1 and codes.kind_of(value) == kind:
        return value
    raise LedgerError("%s must be a top-level %s code or none" % (what, kind))


# --------------------------------------------------------------------------- the check of an exit


def _detectors() -> dict:
    """The pattern detectors of an exit check (secret, private key, token, home path, blocklist). The identifier class
    is never a finding (B-089)."""
    try:
        from awb import gate
    except ImportError:
        raise LedgerError("pattern checks unavailable") from None
    detectors = getattr(gate, "DETECTORS", {})
    expected = {"secret", "private-key", "token", "homepath", "blocklist"}
    if not isinstance(detectors, dict) or not expected.issubset(detectors):
        raise LedgerError("pattern checks unavailable")
    return {cls: detectors[cls] for cls in expected}


def register_path(p: config.Paths | None = None) -> Path:
    return (p or config.paths()).register


def ensure_checkable(reg: Path) -> None:
    """Refuse to go on when a readable vault folder holds no register at all: the names could not be checked.
    Every other case (a readable register, the vault daemon) is left to `check.check_text`."""
    from awb import check

    try:
        kind, _ = check.register_source(reg)
    except Exception as err:  # RegisterError: a broken register
        raise LedgerError(_check_reason(err)) from None
    if kind == check.MISSING:
        raise LedgerError("no register found, names cannot be checked")


def _check_reason(err: Exception) -> str:
    from awb import check

    if isinstance(err, check.CheckUnavailable):
        return "name check unavailable"
    return "the register cannot be read"


def _name_hits(text: str, reg: Path | None) -> list:
    from awb import check

    hits = check.check_text(text, reg, entry=True)     # an address, a host name and a URL are no finding (B-089)
    if not isinstance(hits, list):
        raise LedgerError("invalid name check response")
    return hits


def hit_indexes(texts: list[str], reg: Path | None) -> set[int]:
    """Indexes of the texts that the name check finds anything in. One check over all texts joined first (the
    common case: nothing); a chunk with a finding is halved until the texts with findings are single, so k findings
    among n texts cost about k * 2 * log2(n) checks instead of n. Raises LedgerError when the check cannot run."""
    if any(not isinstance(t, str) or len(t) > _CHECK_CHUNK or
           any(unicodedata.category(c) == "Cs" for c in t) for t in texts):
        raise LedgerError("name check text is invalid or too long")
    idx = [i for i, t in enumerate(texts) if t]
    if not idx:
        return set()
    if reg is not None:
        ensure_checkable(reg)
    try:
        suspects: list[list[int]] = []
        chunk: list[int] = []
        size = 0
        for i in idx + [None]:
            if i is not None and size + len(texts[i]) <= _CHECK_CHUNK:
                chunk.append(i)
                size += len(texts[i]) + 2
                continue
            if chunk and _name_hits("\n\n".join(texts[j] for j in chunk), reg):
                suspects.append(chunk)
            chunk, size = ([i], len(texts[i]) + 2) if i is not None else ([], 0)
        found: set[int] = set()

        def split(group: list[int]) -> None:
            # a group whose joined text has a finding: halve it until single texts are left (2026-11-14: one
            # finding among 500 owner status texts sent each text alone, hundreds of checks, the budget gone)
            if len(group) == 1:
                found.add(group[0])
                return
            half = len(group) // 2
            parts = (group[:half], group[half:])
            flagged = [bool(_name_hits("\n\n".join(texts[j] for j in part), reg)) for part in parts]
            if not any(flagged):
                # Normalisation can match a name across fields. Splitting must not erase that finding.
                found.update(group)
            else:
                for part, hit in zip(parts, flagged):
                    if hit:
                        split(part)

        for group in suspects:
            split(group)
        return found
    except Exception as err:  # CheckUnavailable and RegisterError
        raise LedgerError(_check_reason(err)) from None


# --------------------------------------------------------------------------- entries


def clean_minutes(value) -> int:
    """The minutes of a request: a whole number from 1 to MAX_MINUTES."""
    if type(value) is not int or not 1 <= value <= MAX_MINUTES:
        raise LedgerError("minutes must be a whole number from 1 to %d" % MAX_MINUTES)
    return value


def moment(value):
    """A time of a request as an aware datetime in German time to the minute: a datetime (a naive one is UTC) or
    the ISO text of `stamp`. Raises LedgerError without the value."""
    from datetime import datetime
    from awb import when

    if isinstance(value, str):
        try:
            value = datetime.fromisoformat(value)
        except ValueError:
            raise LedgerError("start and end must be ISO times with their offset") from None
        if value.tzinfo is None:
            raise LedgerError("start and end must be ISO times with their offset")
    if not isinstance(value, datetime):
        raise LedgerError("start and end must be times")
    return when.local(value).replace(second=0, microsecond=0)


def stamp(t) -> str:
    """`2026-12-02T18:10+01:00`: a time of a request as written into the ledger."""
    return moment(t).isoformat(timespec="minutes")


def span_text(e: "Entry") -> str:
    """`18:10 to 18:45 MEZ` (the end with its date when it falls on another day)."""
    from awb import when

    a, b = moment(e.start), moment(e.end)
    tail = b.strftime("%H:%M") if a.date() == b.date() else b.strftime("%Y-%m-%d %H:%M")
    return "%s to %s %s" % (a.strftime("%H:%M"), tail, when.word(b))


def clean_inquiry(kind: str, qtype, services=(), facts=(), gap="") -> dict:
    """The four fields of a question, empty without a qtype. Service keys are the tags `awb kb demand` counts as a
    service, fact ids have the form KB-XXXX, the gap is one line (`none` is no gap)."""
    from awb import demand

    if qtype in (None, ""):
        if services or facts or gap not in (None, ""):
            raise LedgerError("services, facts and gap belong to an inquiry with a qtype")
        return {}
    if kind != "inquiry":
        raise LedgerError("a qtype belongs to the kind inquiry")
    if qtype not in QTYPES:
        raise LedgerError("qtype must be one of %s" % ", ".join(QTYPES))
    for name, values, most in (("services", services, MAX_SERVICES), ("facts", facts, MAX_FACTS)):
        if isinstance(values, str) or not all(isinstance(v, str) for v in values):
            raise LedgerError("%s must be a list of texts" % name)
        if len(values) > most:
            raise LedgerError("at most %d %s" % (most, name))
    svc = list(dict.fromkeys(services))
    if any(demand.service(s) != s for s in svc):
        raise LedgerError("a service must be a service key of awb kb demand (lower case, a tag that names a service)")
    ids = list(dict.fromkeys(facts))
    if not all(re.fullmatch(codes.KB, i) for i in ids):
        raise LedgerError("a fact must be an id of the knowledge base (KB-XXXX)")
    gap = clean_text(gap or "", "gap", limit=MAX_ITEM)
    return {"qtype": qtype, "services": svc, "facts": ids, "gap": "" if gap.lower() == NONE else gap}


def make_entry(*, kind: str, done: str, project=None, customer=None, partner=None, tags=(), outcome="",
               deliverables=(), open_items=(), day=None, known_tags: list[str] | None = None,
               request: bool = False, inside=None, start=None, end=None, minutes=None,
               qtype=None, services=(), facts=(), gap="") -> Entry:
    """A validated entry. Shapes only. A request (`request` true) has no project, customer or partner of its own:
    `inside` names the host project, `start` and `end` when it happened; its date is the German day of the start
    and its minutes follow from the two (a stored `minutes` must match them)."""
    if kind not in KINDS:
        raise LedgerError("kind must be one of %s" % ", ".join(KINDS))
    question = clean_inquiry(kind, qtype, services, facts, gap)
    extra = {}
    if request is True:
        if NONE != clean_code(project, "project"):
            raise LedgerError("a request has no project of its own; the host project goes into inside")
        if clean_code(customer, "customer") != NONE or clean_code(partner, "partner") != NONE:
            raise LedgerError("a request carries no customer or partner code; it is a plain description")
        try:
            inside = clean_code(inside, "project")
        except LedgerError:
            raise LedgerError("inside must be a project code (tcp- and four characters) or none") from None
        if start is None or end is None:
            raise LedgerError("a request needs its start and end")
        a, b = moment(start), moment(end)
        spent = round((b - a).total_seconds() / 60)
        if minutes is not None and minutes != spent:
            raise LedgerError("minutes do not match start and end")
        extra = {"request": True, "inside": inside, "start": stamp(a), "end": stamp(b),
                 "minutes": clean_minutes(spent)}
        if day is not None and parse_date(day) != a.date():
            raise LedgerError("the date of a request is the day of its start")
        day = a.date()
    elif request is not False:
        raise LedgerError("request must be true")
    elif inside not in (None, NONE) or minutes is not None or start is not None or end is not None:
        raise LedgerError("inside, start, end and minutes belong to a request")
    if day is None:
        day = today()
    try:
        d = parse_date(day)
    except ValueError as err:
        raise LedgerError("date: %s" % err) from None
    return Entry(
        date=d.isoformat(),
        project=clean_code(project, "project"),
        customer=clean_code(customer, "customer"),
        partner=clean_code(partner, "partner"),
        tags=clean_tags(tags, known_tags),
        kind=kind,
        done=clean_text(done, "done", required=True),
        outcome=clean_text(outcome, "outcome"),
        deliverables=clean_items(deliverables, "deliverable"),
        open=clean_items(open_items, "open item"),
        **extra, **question,
    )


@contextmanager
def _directory(path: Path, *, create: bool = False):
    """Walk without following links and keep the directory pinned for all later file operations."""
    path = Path(path).absolute()
    fd = os.open(path.anchor, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
    try:
        for part in path.parts[1:]:
            if part == "..":
                raise LedgerError("parent traversal is not allowed")
            if create:
                try:
                    os.mkdir(part, dir_fd=fd)
                except FileExistsError:
                    pass
            nxt = os.open(part, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW, dir_fd=fd)
            os.close(fd)
            fd = nxt
        yield fd
    finally:
        os.close(fd)


@contextmanager
def _regular(folder: int, name: str, flags: int, mode: int = 0o640):
    fd = os.open(name, flags | os.O_NOFOLLOW | os.O_NONBLOCK, mode, dir_fd=folder)
    try:
        info = os.fstat(fd)
        if not stat.S_ISREG(info.st_mode) or info.st_nlink != 1:
            raise LedgerError("expected a regular file with one link")
        yield fd
    finally:
        os.close(fd)


def _read_file(folder: int, name: str, limit: int = MAX_FILE_BYTES) -> str:
    with _regular(folder, name, os.O_RDONLY) as fd:
        fcntl.flock(fd, fcntl.LOCK_SH)
        if os.fstat(fd).st_size > limit:
            raise LedgerError("file is too large")
        data = bytearray()
        while True:
            chunk = os.read(fd, min(65536, limit + 1 - len(data)))
            if not chunk:
                return data.decode("utf-8")
            data.extend(chunk)
            if len(data) > limit:
                raise LedgerError("file is too large")


def append_line(path: Path, obj: dict, mode: int = 0o640) -> None:
    """Append under an exclusive file lock. Restore the original length if a write fails."""
    try:
        data = (json.dumps(obj, ensure_ascii=False) + "\n").encode("utf-8")
    except (ValueError, TypeError, RecursionError):
        raise LedgerError("entry cannot be encoded as JSON") from None
    with _directory(path.parent, create=True) as folder:
        with _regular(folder, path.name, os.O_RDWR | os.O_APPEND | os.O_CREAT, mode) as fd:
            fcntl.flock(fd, fcntl.LOCK_EX)
            size = os.fstat(fd).st_size
            try:
                if size and os.pread(fd, 1, size - 1) != b"\n":
                    data = b"\n" + data
                view = memoryview(data)
                while view:
                    written = os.write(fd, view)
                    if written <= 0:
                        raise LedgerError("ledger write made no progress")
                    view = view[written:]
                os.fsync(fd)
            except BaseException:
                os.ftruncate(fd, size)
                raise


def add(kind: str, done: str, *, project=None, customer=None, partner=None, tags=(), outcome="",
        deliverables=(), open_items=(), day=None, p: config.Paths | None = None, request: bool = False,
        inside=None, start=None, end=None, qtype=None, services=(), facts=(), gap="") -> Entry:
    """Validate and append one entry to the week file of its date. Returns the entry. Raises LedgerError on a
    wrong shape."""
    p = p or config.paths()
    e = make_entry(kind=kind, done=done, project=project, customer=customer, partner=partner, tags=tags,
                   outcome=outcome, deliverables=deliverables, open_items=open_items, day=day,
                   known_tags=load_tags(), request=request, inside=inside, start=start, end=end,
                   qtype=qtype, services=services, facts=facts, gap=gap)
    append_line(week_file(p, e.date), e.as_dict())
    return e


def _entry_from(obj, known_tags=None) -> Entry:
    if not isinstance(obj, dict):
        raise LedgerError("not a JSON object")
    keys = set(obj)
    is_request = bool(keys & set(REQUEST_FIELDS))
    is_question = bool(keys & set(INQUIRY_FIELDS))
    expected = set(FIELDS) | (set(REQUEST_FIELDS) if is_request else set()) | (
        set(INQUIRY_FIELDS) if is_question else set())
    if keys != expected:
        missing = len(expected - keys)
        extra = len(keys - expected)
        raise LedgerError("fields do not match (%d missing, %d unknown)" % (missing, extra))
    if is_request and (obj["request"] is not True or not all(isinstance(obj[k], str) for k in ("inside", "start", "end"))
                       or type(obj["minutes"]) is not int):
        raise LedgerError("request must be true, inside, start and end text and minutes a whole number")
    for name in ("date", "project", "customer", "partner", "kind", "done", "outcome"):
        if not isinstance(obj[name], str):
            raise LedgerError("%s must be text" % name)
    for name in ("tags", "deliverables", "open"):
        if not isinstance(obj[name], list):
            raise LedgerError("%s must be a list" % name)
    question = {}
    if is_question:
        if (not isinstance(obj["qtype"], str) or not obj["qtype"] or not isinstance(obj["gap"], str)
                or not isinstance(obj["services"], list) or not isinstance(obj["facts"], list)):
            raise LedgerError("qtype and gap must be text, services and facts lists")
        question = {k: obj[k] for k in INQUIRY_FIELDS}
    return make_entry(kind=obj["kind"], done=obj["done"], project=obj["project"], customer=obj["customer"],
                      partner=obj["partner"], tags=obj["tags"], outcome=obj["outcome"],
                      deliverables=obj["deliverables"], open_items=obj["open"], day=obj["date"],
                      known_tags=known_tags, request=is_request,
                      inside=obj["inside"] if is_request else None, start=obj["start"] if is_request else None,
                      end=obj["end"] if is_request else None, minutes=obj["minutes"] if is_request else None,
                      **question)


def load(p: config.Paths | None = None, start=None, end=None) -> list[Entry]:
    """Every entry with start <= date <= end (both optional, inclusive), oldest first, in the order written.
    Strict: a malformed line raises LedgerError with the week file and the line number, never its content."""
    p = p or config.paths()
    start = parse_date(start) if start is not None else None
    end = parse_date(end) if end is not None else None
    try:
        with _directory(p.ledger) as folder:
            return _load_folder(folder, start, end)
    except FileNotFoundError:
        return []
    except OSError as err:
        raise LedgerError("the ledger folder cannot be read (%s)" % type(err).__name__) from None


def _unique_object(pairs):
    obj = {}
    for key, value in pairs:
        if key in obj:
            raise ValueError("duplicate field")
        obj[key] = value
    return obj


def _load_folder(folder: int, start, end) -> list[Entry]:
    names = sorted(n for n in os.listdir(folder) if _WEEK_FILE_RE.fullmatch(n))
    out: list[Entry] = []
    for name in names:
        span = _week_span(name)
        if span is None:
            raise LedgerError("ledger %s: not a valid ISO week" % name)
        if (start and span[1] < start) or (end and span[0] > end):
            continue
        try:
            text = _read_file(folder, name)
        except UnicodeDecodeError:
            raise LedgerError("ledger %s is not valid UTF-8" % name) from None
        except OSError as err:
            raise LedgerError("ledger %s cannot be read (%s)" % (name, type(err).__name__)) from None
        lines = text.split("\n")
        if lines and lines[-1] == "":
            lines.pop()
        for n, line in enumerate(lines, start=1):
            where = "ledger %s line %d" % (name, n)
            if not line.strip():
                raise LedgerError("%s: blank line" % where)
            try:
                obj = jsonlimit.loads(line, object_pairs_hook=_unique_object)
            except (ValueError, RecursionError):
                raise LedgerError("%s: not a JSON object" % where) from None
            try:
                e = _entry_from(obj)
            except LedgerError as err:
                raise LedgerError("%s: %s" % (where, err)) from None
            if week_name(e.date) != name[:-len(".jsonl")]:
                raise LedgerError("%s: the date is not in the week of the file" % where)
            d = date.fromisoformat(e.date)
            if (start and d < start) or (end and d > end):
                continue
            out.append(e)
    out.sort(key=lambda e: e.date)   # stable: the order written inside a date
    return out


# --------------------------------------------------------------------------- reports


def _keys(e: Entry, by: str) -> list[str]:
    if by == "customer":
        return [e.customer]
    if by == "project":
        return [e.project]
    if by == "kind":
        return [e.kind]
    if by == "tech":
        return list(dict.fromkeys(e.tags)) or [NONE]
    raise LedgerError("by must be one of %s" % ", ".join(BY))


def group(entries: list[Entry], by: str) -> dict[str, list[Entry]]:
    """Entries grouped by the key, groups in key order with "none" last, newest first inside a group (the one
    written later first on the same date). With by="tech" an entry is listed under each of its tags."""
    if by not in BY:
        raise LedgerError("by must be one of %s" % ", ".join(BY))
    seq = {id(e): n for n, e in enumerate(entries)}
    groups: dict[str, list[Entry]] = {}
    for e in entries:
        for k in _keys(e, by):
            groups.setdefault(k, []).append(e)
    ordered: dict[str, list[Entry]] = {}
    for k in sorted(groups, key=lambda k: (k == NONE, k)):
        ordered[k] = sorted(groups[k], key=lambda e: (e.date, seq[id(e)]), reverse=True)
    return ordered


COLUMNS = ("Date", "Kind", "Project", "Customer", "Partner", "Tech", "Done", "Outcome", "Deliverables", "Open")


def request_mark(e: Entry) -> str:
    """How a request shows beside its kind: `request inside tcp-xxxx, 18:10 to 18:45 MEZ, 35 min`; empty for an
    ordinary entry."""
    return "request inside %s, %s, %d min" % (e.inside, span_text(e), e.minutes) if e.request else ""


def _cells(e: Entry) -> list[str]:
    kind = "%s (%s)" % (e.kind, request_mark(e)) if e.request else e.kind
    return [plain(c) for c in (e.date, kind, e.project, e.customer, e.partner, ", ".join(e.tags), e.done,
                               e.outcome, ", ".join(e.deliverables), "; ".join(e.open))]


def _period(entries: list[Entry], start: date | None, end: date | None) -> str:
    if start and end:
        return "from %s to %s" % (start.isoformat(), end.isoformat())
    if start:
        return "from %s" % start.isoformat()
    if end:
        return "up to %s" % end.isoformat()
    if entries:
        return "all entries, %s to %s" % (entries[0].date, entries[-1].date)
    return "all entries"


def _plural(n: int, word: str) -> str:
    return "%d %s%s" % (n, word, "" if n == 1 else "s")


_BY_TITLE = {"customer": "customer", "tech": "technology", "kind": "kind of work", "project": "project"}


def _entries_word(n: int) -> str:
    return "%d %s" % (n, "entry" if n == 1 else "entries")


def is_step(e: Entry) -> bool:
    """A smaller step: an entry of a project, a kind of STEP_KINDS and no deliverable; never a request."""
    return not e.request and e.project != NONE and e.kind in STEP_KINDS and not e.deliverables


FOLD_RULE = ("Smaller steps (kind %s without a deliverable) of one project and one day are one line \"N smaller "
             "steps\" under the block entries of that day; --steps lists every entry." % (", ".join(STEP_KINDS[:-1]) + " or " + STEP_KINDS[-1]))


def fold(entries: list[Entry]) -> list[Entry]:
    """The entries with the smaller steps of one project and one day folded into one line after the other entries
    of that project and day, when there are two or more of them. The days and the entries keep their order. A
    folded line is an Entry made for the report only (`folded` holds the count, kind the kinds with counts)."""
    days: dict[tuple[str, str], list[Entry]] = {}
    for e in entries:
        days.setdefault((e.project, e.date), []).append(e)
    out: list[Entry] = []
    for (project, day), rows in days.items():
        steps = [e for e in rows if is_step(e)]
        if len(steps) < 2:
            out += rows
            continue
        out += [e for e in rows if not is_step(e)]
        kinds: dict[str, int] = {}
        for e in steps:
            kinds[e.kind] = kinds.get(e.kind, 0) + 1
        customers = {e.customer for e in steps}
        partners = {e.partner for e in steps}
        out.append(Entry(
            date=day, project=project, customer=customers.pop() if len(customers) == 1 else NONE,
            partner=partners.pop() if len(partners) == 1 else NONE,
            tags=list(dict.fromkeys(t for e in steps for t in e.tags)),
            kind=", ".join("%s %d" % kv for kv in sorted(kinds.items(), key=lambda kv: (-kv[1], kv[0]))),
            done="%d smaller steps" % len(steps), folded=len(steps)))
    return out


def render(entries: list[Entry], by: str, fmt: str = "md", start=None, end=None, steps: bool = False) -> str:
    """The report text: Markdown or a small HTML page with one table per group. By project the smaller steps of
    one day are folded (`fold`) unless `steps`."""
    if fmt not in FORMATS:
        raise LedgerError("format must be md or html")
    start = parse_date(start) if start is not None else None
    end = parse_date(end) if end is not None else None
    groups = group(entries, by)
    title = "Ledger report by %s" % _BY_TITLE[by]
    summary = ["Period: %s." % _period(entries, start, end),
               "%s in %s." % (_entries_word(len(entries)), _plural(len(groups), "group"))]
    if by == "tech":
        summary.append("An entry with several tags is listed under each tag.")
    shown = groups
    if by == "project" and not steps:
        shown = {k: fold(rows) for k, rows in groups.items()}
        if any(e.folded for rows in shown.values() for e in rows):
            summary.append(FOLD_RULE)
    if fmt == "html":
        return _render_html(title, summary, groups, shown)
    return _render_md(title, summary, groups, shown)


def _md_cell(text: str) -> str:
    return text.replace("\\", "\\\\").replace("|", "\\|")


def _render_md(title: str, summary: list[str], groups: dict[str, list[Entry]], shown=None) -> str:
    shown = groups if shown is None else shown
    out = ["# %s" % title, "", " ".join(summary), ""]
    if not groups:
        out.append("No entries in the period.")
        return "\n".join(plain(l) if l else l for l in out) + "\n"
    out += ["| Group | Entries | Newest |", "| --- | --- | --- |"]
    for k, rows in groups.items():
        out.append("| %s | %d | %s |" % (_md_cell(k), len(rows), rows[0].date))
    out.append("")
    for k, rows in groups.items():
        out += ["## %s (%s)" % (k, _entries_word(len(rows))), ""]
        out.append("| %s |" % " | ".join(COLUMNS))
        out.append("|%s" % (" --- |" * len(COLUMNS)))
        for e in shown[k]:
            out.append("| %s |" % " | ".join(_md_cell(c) for c in _cells(e)))
        out.append("")
    return "\n".join(out).rstrip("\n") + "\n"


_STYLE = ("body{font-family:sans-serif;margin:1.5em;color:#222}"
          "table{border-collapse:collapse;margin:0 0 1.5em 0}"
          "th,td{border:1px solid #bbb;padding:4px 8px;text-align:left;vertical-align:top}"
          "th{background:#eee}")


def _render_html(title: str, summary: list[str], groups: dict[str, list[Entry]], shown=None) -> str:
    shown = groups if shown is None else shown
    esc = html.escape
    out = ["<!DOCTYPE html>", '<html lang="en">', "<head>", '<meta charset="utf-8">',
           "<title>%s</title>" % esc(title), "<style>%s</style>" % _STYLE, "</head>", "<body>",
           "<h1>%s</h1>" % esc(title), "<p>%s</p>" % esc(" ".join(summary))]
    if not groups:
        out.append("<p>No entries in the period.</p>")
    else:
        out.append("<table>")
        out.append("<thead><tr><th>Group</th><th>Entries</th><th>Newest</th></tr></thead>")
        out.append("<tbody>")
        for k, rows in groups.items():
            out.append("<tr><td>%s</td><td>%d</td><td>%s</td></tr>" % (esc(k), len(rows), esc(rows[0].date)))
        out.append("</tbody>")
        out.append("</table>")
        for k, rows in groups.items():
            out.append("<h2>%s (%s)</h2>" % (esc(k), _entries_word(len(rows))))
            out.append("<table>")
            out.append("<thead><tr>%s</tr></thead>" % "".join("<th>%s</th>" % c for c in COLUMNS))
            out.append("<tbody>")
            for e in shown[k]:
                out.append("<tr>%s</tr>" % "".join("<td>%s</td>" % esc(c) for c in _cells(e)))
            out.append("</tbody>")
            out.append("</table>")
    out += ["</body>", "</html>"]
    return "\n".join(out) + "\n"


def report(by: str, start=None, end=None, fmt: str = "md", p: config.Paths | None = None,
           steps: bool = False) -> str:
    """Load and render the entries as written."""
    p = p or config.paths()
    if start is not None and end is not None and parse_date(start) > parse_date(end):
        raise LedgerError("--from is after --to")
    return render(load(p, start, end), by, fmt, start, end, steps)


# --------------------------------------------------------------------------- requests


TRANSCRIPT_MAX = 64 * 1024 * 1024
"""Bytes read from one transcript when the minutes of a request are estimated."""


def _words(text: str) -> str:
    return " ".join(unicodedata.normalize("NFKC", text).casefold().split())


def _prompts(path: Path) -> list[tuple[object, str]]:
    """(time, text) of each prompt of the main thread of one transcript: a user entry with text and without a tool
    result, its time from `timestamp`. A line of another shape is skipped."""
    from datetime import datetime, timezone

    try:
        with open(path, "rb") as fh:
            fh.seek(0, 2)
            size = fh.tell()
            fh.seek(max(0, size - TRANSCRIPT_MAX))
            raw = fh.read().decode("utf-8", "replace")
    except OSError:
        return []
    out = []
    for line in raw.splitlines():
        try:
            obj = jsonlimit.loads(line)
        except ValueError:
            continue
        if (not isinstance(obj, dict) or obj.get("type") != "user" or obj.get("isSidechain")
                or obj.get("isMeta") or not isinstance(obj.get("timestamp"), str)):
            continue
        message = obj.get("message")
        content = message.get("content") if isinstance(message, dict) else None
        blocks = [{"type": "text", "text": content}] if isinstance(content, str) else (
            content if isinstance(content, list) else [])
        if any(isinstance(b, dict) and b.get("type") == "tool_result" for b in blocks):
            continue
        text = " ".join(str(b.get("text", "")) for b in blocks if isinstance(b, dict) and b.get("type") == "text")
        if not text.strip():
            continue
        try:
            t = datetime.fromisoformat(obj["timestamp"].replace("Z", "+00:00"))
        except ValueError:
            continue
        if t.tzinfo is None:
            t = t.replace(tzinfo=timezone.utc)
        out.append((t, text))
    return out


def session_start(start_words: str, root: Path, home: Path):
    """The time of the newest prompt of the project's newest transcript that holds `start_words` (case and spacing
    ignored): the start of a request taken from the session history. Raises LedgerError, which never repeats the
    words, when no transcript or no such prompt is found."""
    from awb import lessons

    words = _words(clean_text(start_words, "start words", required=True, limit=MAX_ITEM))
    files = lessons.transcripts(Path(root), Path(home))
    if not files:
        raise LedgerError("no transcript of this project's sessions was found; give --started or --minutes")
    newest = max(files, key=lambda f: f.stat().st_mtime)
    found = [t for t, text in _prompts(newest) if words in _words(text)]
    if not found:
        raise LedgerError("no prompt of this session holds the start words; give --started or --minutes")
    return moment(found[-1])


def at(hhmm: str, day=None, what: str = "--started"):
    """HH:MM German time on `day` (default today German time) as an aware datetime."""
    from datetime import datetime, time
    from awb import when

    m = re.fullmatch(r"([01]?[0-9]|2[0-3]):([0-5][0-9])", hhmm or "")
    if not m:
        raise LedgerError("%s must be a time HH:MM (German time)" % what)
    d = parse_date(day) if day is not None else when.now().date()
    return datetime.combine(d, time(int(m.group(1)), int(m.group(2))), tzinfo=when.zone())


def host_project(cwd: Path | None = None) -> str:
    """The project code of the folder the session runs in (the first folder up whose name is a project code), or
    none."""
    here = Path(os.path.abspath(cwd or Path.cwd()))
    for d in [here, *here.parents]:
        if codes.is_project_code(d.name):
            return d.name
    return NONE


def requests_of(entries: list[Entry]) -> list[Entry]:
    return [e for e in entries if e.request]


def fix_request(started=None, ended=None, minutes=None, inside=None, p: config.Paths | None = None,
                day=None) -> Entry:
    """Set the start (HH:MM), the end (HH:MM) or the minutes (the start counted back from the end) of the newest
    request (of the week of `day` and the week before; with `inside` the newest one done inside that project) and
    return it. A time is on the day of the request's start. The week file is rewritten in place under its exclusive
    lock, so an append of another session waits. Raises LedgerError when there is none."""
    p = p or config.paths()
    if started is None and ended is None and minutes is None:
        raise LedgerError("give --started, --ended or --minutes")
    if started is not None and minutes is not None:
        raise LedgerError("give --started or --minutes, not both")
    if minutes is not None:
        clean_minutes(minutes)
    inside = clean_code(inside, "project") if inside not in (None, NONE) else None
    d = parse_date(day) if day is not None else today()
    for week_day in (d, d - timedelta(days=7)):
        path = week_file(p, week_day)
        try:
            with _directory(path.parent) as folder:
                with _regular(folder, path.name, os.O_RDWR) as fd:
                    fcntl.flock(fd, fcntl.LOCK_EX)
                    if os.fstat(fd).st_size > MAX_FILE_BYTES:
                        raise LedgerError("ledger %s is too large" % path.name)
                    data = os.pread(fd, MAX_FILE_BYTES, 0).decode("utf-8")
                    lines = data.split("\n")
                    for n in range(len(lines) - 1, -1, -1):
                        if not lines[n].strip():
                            continue
                        try:
                            e = _entry_from(jsonlimit.loads(lines[n], object_pairs_hook=_unique_object))
                        except (ValueError, LedgerError):
                            raise LedgerError("ledger %s line %d cannot be read" % (path.name, n + 1)) from None
                        if not e.request or (inside and e.inside != inside):
                            continue
                        first = moment(e.start).date()
                        end = at(ended, first, "--ended") if ended is not None else moment(e.end)
                        start = (at(started, first) if started is not None
                                 else end - timedelta(minutes=minutes) if minutes is not None else moment(e.start))
                        if start >= end:
                            raise LedgerError("the start must lie before the end")
                        if week_name(start.date()) != path.name[:-len(".jsonl")]:
                            raise LedgerError("the start must stay in the week of the request")
                        e = make_entry(kind=e.kind, done=e.done, tags=e.tags, outcome=e.outcome,
                                       deliverables=e.deliverables, open_items=e.open, request=True,
                                       inside=e.inside, start=start, end=end, qtype=e.qtype or None,
                                       services=e.services, facts=e.facts, gap=e.gap)
                        lines[n] = json.dumps(e.as_dict(), ensure_ascii=False)
                        new = "\n".join(lines).encode("utf-8")
                        os.pwrite(fd, new, 0)
                        os.ftruncate(fd, len(new))
                        os.fsync(fd)
                        return e
        except FileNotFoundError:
            continue
        except UnicodeDecodeError:
            raise LedgerError("ledger %s is not valid UTF-8" % path.name) from None
    raise LedgerError("no request in this week or the week before%s" % (" inside that project" if inside else ""))


# --------------------------------------------------------------------------- drop and rename


@dataclass
class Changed:
    """What a drop or rename found (and did unless dry): the week file, the matched entries, the new done text."""
    week: str
    matches: list[Entry]
    done: str = ""
    dry: bool = False
    project: str = ""


def _shown(e: Entry) -> str:
    """One match as a drop or rename shows it: date, start-end and the first SHOW_CHARS characters of done."""
    span = "%s-%s" % (moment(e.start).strftime("%H:%M"), moment(e.end).strftime("%H:%M")) if e.request else "-"
    text = e.done if len(e.done) <= SHOW_CHARS else e.done[:SHOW_CHARS] + "..."
    return "%s %s %s" % (e.date, span, text)


def _owned_by(e: Entry, code: str) -> bool:
    return e.inside == code or e.project == code


def _scope(inside, project, host: str) -> tuple[str | None, str | None]:
    """The filters of a drop or rename, checked against the project of the session (`host`, none outside one)."""
    if inside not in (None, "") and project not in (None, ""):
        raise LedgerError("give --inside or --project, not both")
    inside = clean_code(inside, "project") if inside not in (None, "") else None
    project = clean_code(project, "project") if project not in (None, "") else None
    if host != NONE:
        given = inside or project
        if given not in (None, host):
            raise LedgerError("a project session drops or renames only entries of its own project %s" % host)
    return inside, project


def change(day, match: str, *, new_done=None, inside=None, project=None, reason="", dry_run: bool = False,
           host: str | None = None, p: config.Paths | None = None, new_project=None) -> Changed:
    """Drop (new_done None) or rename the entries of `day` whose done text holds `match` (case-insensitive) and
    whose inside or project matches the filter. A drop takes 1 to MAX_DROP entries, a rename exactly one; otherwise
    LedgerError names the count and shows each match. The removed or old lines go whole into the dropped file of
    the week first, then the week file is rewritten under its exclusive lock (the lock of `append_line`)."""
    from awb import when

    p = p or config.paths()
    d = parse_date(day)
    match = clean_text(match, "--match", required=True, limit=MAX_TEXT)
    reason = clean_text(reason, "--reason", limit=MAX_ITEM)
    if new_done is not None:
        new_done = clean_text(new_done, "--done", required=True)
    host = host_project() if host is None else host
    if new_project is not None:
        # ask 2026-12-19-tcp-q4zj-1: an entry recorded with project none gets its project; a project session sets
        # only its own code
        new_project = clean_code(new_project, "project")
        if host != NONE and new_project != host:
            raise LedgerError("a project session sets only its own project %s" % host)
    inside, project = _scope(inside, project, host)
    needle = match.casefold()
    path = week_file(p, d)
    action = "drop" if new_done is None and new_project is None else "rename"
    try:
        with _directory(path.parent) as folder:
            with _regular(folder, path.name, os.O_RDWR) as fd:
                fcntl.flock(fd, fcntl.LOCK_EX)
                if os.fstat(fd).st_size > MAX_FILE_BYTES:
                    raise LedgerError("ledger %s is too large" % path.name)
                lines = os.pread(fd, MAX_FILE_BYTES, 0).decode("utf-8").split("\n")
                found: list[tuple[int, dict, Entry]] = []
                for n, line in enumerate(lines):
                    if not line.strip():
                        continue
                    try:
                        obj = jsonlimit.loads(line, object_pairs_hook=_unique_object)
                        e = _entry_from(obj)
                    except (ValueError, RecursionError, LedgerError):
                        raise LedgerError("ledger %s line %d cannot be read" % (path.name, n + 1)) from None
                    if e.date != d.isoformat() or needle not in e.done.casefold():
                        continue
                    if (inside and e.inside != inside) or (project and e.project != project):
                        continue
                    if host != NONE and not _owned_by(e, host) and not (new_project == host and e.project == NONE):
                        continue
                    found.append((n, obj, e))
                most = MAX_DROP if action == "drop" else 1
                if not found or len(found) > most:
                    shown = "".join("\n  %s" % _shown(e) for _, _, e in found)
                    raise LedgerError("%d entries of %s match; %s takes %s%s" % (
                        len(found), d.isoformat(), action, "1 to %d" % most if most > 1 else "exactly 1", shown))
                result = Changed(path.name[:-len(".jsonl")], [e for _, _, e in found], new_done or "", dry_run,
                                 new_project or "")
                if dry_run:
                    return result
                at_now = stamp(when.now())
                drop = {n for n, _, _ in found}
                if action == "drop":
                    lines = [line for n, line in enumerate(lines) if n not in drop]
                else:
                    # the new line is made first: a rename the entry rules refuse left its old line in dropped/
                    # as a rename that never happened
                    n, obj, _ = found[0]
                    lines[n] = json.dumps(_entry_from(dict(obj, done=new_done or obj["done"],
                                                           project=new_project or obj["project"])).as_dict(),
                                          ensure_ascii=False)
                for _, obj, _ in found:
                    append_line(path.parent / DROPPED_DIR / path.name,
                                {"dropped_at": at_now, "action": action, "reason": reason, "entry": obj})
                new = "\n".join(lines).encode("utf-8")
                os.pwrite(fd, new, 0)
                os.ftruncate(fd, len(new))
                os.fsync(fd)
                return result
    except FileNotFoundError:
        raise LedgerError("no ledger file for %s" % d.isoformat()) from None
    except UnicodeDecodeError:
        raise LedgerError("ledger %s is not valid UTF-8" % path.name) from None


# --------------------------------------------------------------------------- command line


def _exit_code(exc: SystemExit) -> int:
    if exc.code is None:
        return EXIT_OK
    return exc.code if isinstance(exc.code, int) else EXIT_ERROR


def _fail(prog: str, err: Exception) -> int:
    if isinstance(err, OSError):
        print("%s: %s" % (prog, oserr.line(err)), file=sys.stderr)
        return EXIT_ERROR
    print("%s: %s" % (prog, err), file=sys.stderr)
    return EXIT_FINDINGS if isinstance(err, Refused) else EXIT_ERROR


def _range_args(ap) -> None:
    ap.add_argument("--from", dest="start", type=iso_date, default=None, metavar="D", help="first date (ISO)")
    ap.add_argument("--to", dest="end", type=iso_date, default=None, metavar="D", help="last date (ISO)")


def _split(values) -> list[str]:
    """`a,b` and repeated options as one list."""
    return [x for v in values for x in v.replace(",", " ").split()]


def _cmd_add(args, p: config.Paths) -> int:
    # an entry added inside a project folder without --project belongs to that project (ask 2026-12-19-tcp-q4zj-1)
    project = args.project if args.project is not None or host_project() == NONE else host_project()
    e = add(args.kind, args.done, project=project, customer=args.customer, partner=args.partner,
            tags=args.tag, outcome=args.outcome, deliverables=args.deliverable, open_items=args.open,
            day=args.date, p=p, qtype=args.qtype,
            services=_split(args.services), facts=_split(args.facts),
            gap=args.gap)
    print("ledger: added one entry to %s (%s, project %s, customer %s, partner %s)"
          % (week_name(e.date), e.kind, e.project, e.customer, e.partner))
    if e.qtype:
        print("ledger: question of type %s, %d service(s), %d fact(s), %s"
              % (e.qtype, len(e.services), len(e.facts), "a gap" if e.gap else "no gap"))
    return EXIT_OK


def _cmd_request(args, p: config.Paths) -> int:
    from awb import when

    given = [x for x in (args.minutes, args.started, args.start_words) if x is not None]
    if len(given) != 1:
        raise LedgerError("give one of --started, --start-words or --minutes")
    if args.date is not None and args.ended is None:
        raise LedgerError("--date goes with --ended (and --started or --minutes)")
    if args.date is not None and args.start_words is not None:
        raise LedgerError("--start-words takes today's session; give --started for another day")
    inside = args.inside if args.inside is not None else host_project()
    end = at(args.ended, args.date, "--ended") if args.ended is not None else moment(when.now())
    if args.minutes is not None:
        clean_minutes(args.minutes)
        start, how = end - timedelta(minutes=args.minutes), "counted back from the end"
    elif args.started is not None:
        start, how = at(args.started, args.date or end.date()), "as given"
    else:
        root = Path.cwd()
        for d in [root, *root.parents]:
            if codes.is_project_code(d.name):
                root = d
                break
        start, how = session_start(args.start_words, root, Path.home()), "from the session history"
    if start >= end:
        raise LedgerError("the start must lie before the end")
    e = add(args.kind, args.done, tags=args.tag, outcome=args.outcome, deliverables=args.deliverable, p=p,
            request=True, inside=inside, start=start, end=end)
    print("ledger: one request recorded in %s (%s, inside %s, %s %s, %s, %d min)"
          % (week_name(e.date), e.kind, e.inside, e.date, span_text(e), how, e.minutes))
    print("ledger: to correct the time: awb ledger fix-request --started HH:MM --ended HH:MM --inside %s" % e.inside)
    return EXIT_OK


def _cmd_fix_request(args, p: config.Paths) -> int:
    e = fix_request(args.started, args.ended, args.minutes, args.inside, p)
    print("ledger: the request of %s inside %s now runs %s, %d min" % (e.date, e.inside, span_text(e), e.minutes))
    return EXIT_OK


def _cmd_change(args, p: config.Paths) -> int:
    new = getattr(args, "done", None)
    new_project = getattr(args, "set_project", None)
    if args.func is _cmd_change and getattr(args, "renaming", False) and new is None and new_project is None:
        raise LedgerError("rename needs --done NEW or --set-project C")
    r = change(args.date, args.match, new_done=new, inside=args.inside, project=args.project, reason=args.reason,
               dry_run=args.dry_run, p=p, new_project=new_project)
    verb = ("would drop" if r.dry else "dropped") if new is None and new_project is None else (
        "would rename" if r.dry else "renamed")
    print("ledger: %s %d entr%s of %s:" % (verb, len(r.matches), "y" if len(r.matches) == 1 else "ies", r.week))
    for e in r.matches:
        print("  %s" % _shown(e))
    if new is not None:
        print("ledger: new done text: %s" % new)
    if new_project is not None:
        print("ledger: new project: %s" % r.project)
    if not r.dry:
        print("ledger: the old line%s kept whole in %s/%s/%s.jsonl" % (
            " is" if len(r.matches) == 1 else "s are", "ledger", DROPPED_DIR, r.week))
    return EXIT_OK


def _cmd_list(args, p: config.Paths) -> int:
    if args.start and args.end and args.start > args.end:
        raise LedgerError("--from is after --to")
    entries = load(p, args.start, args.end)
    if not entries:
        print("no entries")
        return EXIT_OK
    for e in entries:
        print("%s  %-8s  %-8s  %-9s  %-9s  %s" % (e.date, e.kind, e.project, e.customer, e.partner,
                                                  ",".join(e.tags) or NONE))
        print("    done: %s" % e.done)
        if e.request:
            print("    %s" % request_mark(e))
        if e.outcome:
            print("    outcome: %s" % e.outcome)
        if e.qtype:
            print("    question: %s, services %s, facts %s" % (e.qtype, ",".join(e.services) or NONE,
                                                             ",".join(e.facts) or NONE))
            if e.gap:
                print("    gap: %s" % e.gap)
        for d in e.deliverables:
            print("    deliverable: %s" % d)
        for o in e.open:
            print("    open: %s" % o)
    return EXIT_OK


def _codes_module():
    """awb/reportcodes.py, loaded by name: a command of the owner and his timer, which no daemon reaches (it holds
    the bucket client; awb/deploy.py DYNAMIC)."""
    import importlib

    return importlib.import_module("awb.reportcodes")


def _main_report(argv: list[str]) -> int:
    from awb.cli import SafeParser

    if "--period" in argv:                   # the period report in three blocks
        from awb import period
        return period.main(argv)
    if "--codes" in argv:                    # the codes file of the report workbook, one row per project
        return _codes_module().main(argv)
    prog = "awb report"
    ap = SafeParser(prog=prog, description="A report from the ledger, grouped by a key. Codes only.")
    ap.add_argument("--by", required=True, choices=BY + ("questions",))
    _range_args(ap)
    ap.add_argument("--format", dest="fmt", choices=FORMATS, default="md")
    ap.add_argument("--steps", action="store_true",
                    help="by project: list every smaller step instead of one line per project and day")
    try:
        args = ap.parse_args(argv)
    except SystemExit as exc:
        return _exit_code(exc)
    if args.by == "questions":               # the monthly counts of the stop hook (T13), counts only
        from awb import questions
        sys.stdout.write(questions.render(config.paths()))
        return EXIT_OK
    try:
        text = report(args.by, args.start, args.end, args.fmt, steps=args.steps)
    except (LedgerError, OSError) as err:
        return _fail(prog, err)
    sys.stdout.write(text)
    return EXIT_OK


def main(argv: list[str] | None = None) -> int:
    """`awb ledger add|list ...` and `awb report ...` when argv[0] is "report"."""
    from awb.cli import SafeParser

    argv = list(sys.argv[1:] if argv is None else argv)
    if argv and argv[0] == "report":
        return _main_report(argv[1:])
    prog = "awb ledger"
    ap = SafeParser(prog=prog, description="The activity ledger. Codes only; the texts are kept as written.")
    sub = ap.add_subparsers(dest="command", parser_class=SafeParser)
    s = sub.add_parser("add", help="add one entry")
    s.add_argument("--kind", required=True, choices=KINDS)
    s.add_argument("--done", required=True, help="what was done (one line)")
    s.add_argument("--project", default=None, help="a project code or none")
    s.add_argument("--customer", default=None, help="a CUST code or none")
    s.add_argument("--partner", default=None, help="a PART code or none")
    s.add_argument("--tag", action="append", default=[], help="a tag of rules/tags.txt (repeat for more)")
    s.add_argument("--outcome", default="", help="the outcome (one line)")
    s.add_argument("--deliverable", action="append", default=[], metavar="P", help="a deliverable path")
    s.add_argument("--open", action="append", default=[], metavar="TEXT", help="an open item")
    s.add_argument("--date", type=iso_date, default=None, metavar="D", help="the date (ISO, default today)")
    s.add_argument("--qtype", choices=QTYPES, default=None,
                   help="with --kind inquiry: the type of the customer or partner question")
    s.add_argument("--services", action="append", default=[], metavar="S,S",
                   help="the services the question was about (service keys as awb kb demand shows them)")
    s.add_argument("--facts", action="append", default=[], metavar="KB-XXXX",
                   help="a fact that answered the question (repeat for more)")
    s.add_argument("--gap", default="", metavar="TEXT",
                   help="none, or one short line what no fact covered")
    s.set_defaults(func=_cmd_add)
    s = sub.add_parser("list", help="list entries")
    _range_args(s)
    s.set_defaults(func=_cmd_list)
    s = sub.add_parser("request", help="record a side task done inside a project session as its own request item "
                                       "(\"write it to the report\")")
    s.add_argument("--done", required=True, help="what was asked and done, a plain description without any name "
                                                 "(one line)")
    s.add_argument("--kind", choices=KINDS, default=REQUEST_KIND)
    s.add_argument("--inside", default=None, help="the host project code (default: the project folder of the "
                                                  "session) or none")
    s.add_argument("--tag", action="append", default=[], help="a technology of rules/tags.txt (repeat for more)")
    s.add_argument("--outcome", default="", help="the outcome (one line)")
    s.add_argument("--deliverable", action="append", default=[], metavar="P", help="a deliverable path")
    s.add_argument("--started", default=None, metavar="HH:MM", help="the start of the task, German time")
    s.add_argument("--start-words", dest="start_words", default=None, metavar="TEXT",
                   help="a few words of the prompt that started the task: its time in the session history")
    s.add_argument("--minutes", type=int, default=None, metavar="N", help="the time spent, counted back from the end")
    s.add_argument("--ended", default=None, metavar="HH:MM", help="the end of the task, German time (default now)")
    s.add_argument("--date", type=iso_date, default=None, metavar="D",
                   help="the day of --started and --ended (ISO, default today)")
    s.set_defaults(func=_cmd_request)
    s = sub.add_parser("fix-request", help="set the start or the end of the newest request again (the owner's "
                                           "correction)")
    s.add_argument("--started", default=None, metavar="HH:MM", help="the new start, German time")
    s.add_argument("--ended", default=None, metavar="HH:MM", help="the new end, German time")
    s.add_argument("--minutes", type=int, default=None, metavar="N", help="the start counted back from the end")
    s.add_argument("--inside", default=None, help="the host project code of the request")
    s.set_defaults(func=_cmd_fix_request)
    for name, text in (("drop", "remove up to %d entries of one day whose done text holds TEXT; the lines are kept "
                                "whole in ledger/dropped/" % MAX_DROP),
                       ("rename", "set the done text or the project of exactly one entry of one day; the old line "
                                  "is kept whole in ledger/dropped/")):
        s = sub.add_parser(name, help=text)
        s.add_argument("--date", required=True, type=iso_date, metavar="D", help="the date of the entries (ISO)")
        s.add_argument("--match", required=True, metavar="TEXT",
                       help="a text the done text holds (case-insensitive)")
        if name == "rename":
            s.add_argument("--done", default=None, metavar="NEW", help="the new done text (one line)")
            s.add_argument("--set-project", dest="set_project", default=None, metavar="C",
                           help="the project of the entry (an entry recorded with project none; a project session "
                                "sets only its own code)")
            s.set_defaults(renaming=True)
        s.add_argument("--inside", default=None, metavar="C", help="only entries done inside this project")
        s.add_argument("--project", default=None, metavar="C", help="only entries of this project")
        s.add_argument("--reason", default="", metavar="TEXT", help="why, kept in the dropped file")
        s.add_argument("--dry-run", dest="dry_run", action="store_true", help="list the matches, change nothing")
        s.set_defaults(func=_cmd_change)
    try:
        args = ap.parse_args(argv)
    except SystemExit as exc:
        return _exit_code(exc)
    func = getattr(args, "func", None)
    if func is None:
        ap.print_usage(sys.stderr)
        return EXIT_ERROR
    try:
        return func(args, config.paths())
    except (LedgerError, OSError) as err:
        return _fail(prog, err)


if __name__ == "__main__":
    sys.exit(main())
