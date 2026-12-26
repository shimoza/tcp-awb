"""The knowledge base: one checked fact per file (INTERFACES.md, Release 2, T-30 to T-36).

The folder is `Paths.kb` (AWB_KB in tests), a git repository of its own:

    entries/KB-XXXX.md   one fact: a header of `key: value` lines, a line `---`, then the statement
    INDEX.md             generated after every add, never edited by hand

Header keys, always in this order:

    id        KB-XXXX (four characters of the code alphabet, drawn at random)
    scope     tcp | hcs
    tags      a comma list from rules/tags.txt
    grade     live | contract | docs | said | assumed
    checked   ISO date of the check
    class     availability (30 days) | api (180 days) | stable (365 days)
    expires   `none` for a live fact of the class stable or api that does not change by itself and is no
              negative: it holds until a reason appears (`untimed`); checked plus the days of the class for every
              other one (`short_kind`: the class availability, prices, stock, flavor lists, quotas; a negative;
              every grade but live)
    source    where the fact comes from, one line
    tried     what was tried to prove a negative, `;`-separated, at least two (only when given)
    conflicts the facts this one conflicts with, `;`-separated, each `KB-XXXX KIND DATE` (KIND one of
              CONFLICT_KINDS, DATE the day the link was set); written on both entries by `conflict` (only when set)
    retired   ISO date the entry was withdrawn (only when it was)
    why       why it was withdrawn, one line (only when it was)

`add` refuses a text that is not English (Cyrillic letters, or more than 15 % German function words and at
least two of them), a price (a number with any currency symbol or code, a rate per hour, or a price word such as
billed, cost or fee with a number at most three words after it), a negative statement without two `--tried`
(contracted negations such as isn't and won't count, and so do "not offered" and "no longer"), an unknown tag, and a
statement whose word overlap with an entry of the same scope is above 0.6 (unless `--force-new`). The statement, the
source and every tried text are checked. No name, structured data, code, secret or token check runs inside (B-089,
the owner's word of 2026-11-25): the knowledge base is inside the DMZ and a fact is written and shown as written.
One narrow exception (H1 of the review of 2026-12-06, the owner's yes the same day): a fact whose source names a
customer (a CUST code, the words "customer tenant" or a tenant alias that is not a test tenant) is refused when its statement or a tried text
carries an IPv4 address, a UUID or a 32-character hex id (`customer_id_problems`); the harvest rule says "never a
resource name, an IP, an ID", and the knowledge base is shown to the session of every customer. The test tenants
(TEST_TENANTS) stay free.
A second narrow exception (decision A of the leak analysis of 2026-12-22, a server name of our test tenant had reached
the public dataset): `add` and `amend` refuse the name of a resource of a tenant (`resource_name_problems`, the list of
awb/labnames.py) in the statement, the source or a tried text of a fact of the scope tcp. The message names the field
and the count, never the name. A list that cannot be read refuses the fact; a missing list knows no name.

An entry may end with a check block: a line `--- check`, then `key: value` lines in this order (design F4 of
2026-10-14): tier (read | write | decision | none), event (an ISO date, optional), calls (read: `GET service
path`, `;`-separated; write: `recipe NAME k=v ...`), confirms, refutes, control, needs (none or what the host
cannot give). The statement ends at that line; an entry without it parses as before. A block without control is
refused, a write tier names a recipe of recipes/, a block whose needs is not none takes the tier decision or none.
`how` writes or replaces the block from standard input through the text checks of `add`; `show` prints it.

`level` gives the validation level of a fact (LEVELS: V4 kept live, V3 live, V2 contract, V1 docs, V0 recheck due)
from its grade, the tier of its check block and whether its recheck is due; every part that shows a level uses it.

`recheck` records a fresh check of an entry whose statement still holds: grade, source and check date become
those of the new check, and a negative needs two tried texts of the new check. `amend` corrects the statement of
an entry and keeps its id: the new statement goes through every check of
`add`, with the tried texts the entry already carries, and the checked date moves only when it is given, because
an amendment corrects the wording and is not a fresh check of the fact. `retire` withdraws an entry: the file
and the id stay, `find`, `scope`, `expired` and INDEX.md stop offering it, `show` still prints it with the date
and the reason, so someone following an id from an old note learns why it went away. A retired entry is no
longer compared for near duplicates, so the corrected fact can be added.

`merge KEEP DROP` joins a duplicate into the entry that stays (tcp-bytg ask 19 of 2026-11-21): DROP is retired with
the reason `merged into KEEP`, KEEP takes the sources, tags and tried texts of both. `show DROP` and `find DROP` name
KEEP. `renew ID --source URL` records that a standing entry still holds where it was read again: today's check date,
the new source, the grade kept. `expired --days N` adds the entries that expire in the next N days. All three run
the checks of `amend`. The dataset build leaves a merged entry out like every retired one.

The date in a statement (facts audit of 2026-12-22, pattern P2): `recheck` and `renew` refuse an entry whose
statement names a newest ISO date more than STALE_DAYS (30) before the new check, unless `--proved TEXT` says in one
sentence what the new check read; that sentence is added to the statement as "Checked again on DATE: TEXT." (at most
MAX_CHECK_NOTES such lines, the oldest dropped). So a fresh check date never stands over a dated reading that nobody
made again. The recheck run gives the sentence itself, in words (awb/tcp/recheck.py). The other way is `amend
--checked` with the statement of today.

The timer warning (pattern P3 of the same audit): `add` and `amend` warn on standard error when the entry they wrote
has no time expiry and its statement names a version number, a bug, a workaround or a measured time (AGING_KINDS),
and propose the class availability with the command. It is a warning, never a refusal. `reclass --why TEXT ID CLASS`
gives a standing entry another class; its expiry follows from the check date it has. `retag` adds tags of
rules/tags.txt to a standing entry or takes tags from it; one tag stays.

The price check (`price_hits`) leaves out a price word whose number is a place in a document: "price table of section
6.5.5", "price table 12", "prices of revision 18.11.2026". `amend` with the statement as it stands (a new source,
tried text or check date only) skips the similarity check: the wording is not new.

`conflict --kind KIND A B` links two standing facts of one scope that say different things (B-120, candidate S1 of
the questions of 2026-12-08): the documentation against a live test (docs-vs-live), a price page against the
service description (price-vs-sd), an old fact against a newer test (old-vs-new). Both entries get the header line
`conflicts` with the other id, the kind and the date; `conflict --clear A B` takes the link from both. Neither fact
changes otherwise: the link says that somebody has to find out which one holds. The dataset build carries a link
when both of its facts leave.

`purge ID... --owner-word TEXT` removes retired entries of another scope than tcp for good (the owner's word of
2026-11-26: no HCS, HCI or HCE knowledge on the TCP side). An active entry or a tcp entry is refused and nothing is
removed. The ids go into entries/PURGED with the date and his word, so `add` never draws a purged id, INDEX.md is
written again and the command commits exactly these paths. The pre-commit check lets a deletion of an entry file
pass only when that list of the same commit names its id.

`find` prints the first FIND_TOP entries (`--top N`, `--all`). Under a fact `find` and `show` name the release notes of
TCP that are newer than what the fact rests on and touch its subject, and `find` ends with a block of the notes that
answer the question, which are no checked facts (awb/tcp/relnotes.py). `add` and `amend` of the class availability or
of a negative name the newer notes on the service. Without a mirror nothing is said.

Nothing here prints, logs or raises with a refused value: messages carry field names, counts, ids and dates. What
`find`, `show`, `scope`, `expired` and the briefings print is the fact as written; no command needs the register.

The facts leave only at the exit (B-089): `exit_screen`, which `export` (and so `awb kb export` and the dataset build)
runs on every fact, leaves a fact out and counts it when it carries a registered name, a secret, a private key, a
token, a home path, a word of the owner's blocklist, a code (also as a part of a longer token) or the name of a
resource of a tenant (awb/labnames.py, counted apart as "resource name"). An identifier (an IP address, a host name, a URL, a
hash, a UUID, a tenant number) is never a finding. A name check that cannot run stops the export with exit 2: the
exit fails closed. The name check of the exit drops one kind of hit: a name hit that lies inside an occurrence of the
full name or short name of a service of rules/services.tsv, written as the service description writes it (whole
phrase, same case) and longer than the hit. A service named like a customer is a fact; the same word outside such a
name still hits.

The BSI stays out of the facts (the owner's word of 2026-12-05, which narrows his word of 2026-12-04): a fact may
say what TCP can do and what to set in TCP on such a topic, also as advice, but it never names or quotes a
recommendation of the BSI. `bsi_problems` reads rules/dataset-standards.txt and finds a statement, a tried text, a
tag or a source (its words and the slugs of its web addresses) that name the BSI in any form (the abbreviation, the full name, a TR number, IT-Grundschutz,
the C5 catalogue) and a source that is a BSI page. `add`, `amend`, `recheck`, `renew`, `merge` and `verify` refuse
such a fact of the scope tcp with the field, the site or the count, `export` leaves out one that is in already and
counts it as "names the BSI", the dataset build names its id. Other standards bodies are allowed: an RFC or a NIST
page as a source and what they recommend pass.

    awb kb add --scope S --tag T... --grade G --class C --source TEXT [--tried TEXT]... [--checked D]
               [--force-new] STATEMENT|-
    awb kb amend [--checked D] [--tried TEXT]... [--force-new] ID STATEMENT|-
    awb kb recheck --grade G --source TEXT [--tried TEXT]... [--checked D] [--proved TEXT] ID
    awb kb bench [--top N] FILE
    awb kb retire --why TEXT ID
    awb kb merge [--why TEXT] [--source TEXT] KEEP DROP
    awb kb purge --owner-word TEXT ID...     retired entries of another scope than tcp, removed and committed
    awb kb renew --source URL [--checked D] [--proved TEXT] ID
    awb kb reclass --why TEXT ID CLASS       another class, the expiry follows from the check date of the entry
    awb kb retag [--add TAG]... [--remove TAG]... ID
    awb kb conflict --kind docs-vs-live|price-vs-sd|old-vs-new ID ID
    awb kb conflict --clear ID ID
    awb kb find [--scope S] [--top N | --all] WORDS...
    awb kb show ID
    awb kb how ID -                          the check block from standard input
    awb kb recheck-run [--tier read|write] [--id ID]... [--project CODE] [--tenant ALIAS] [--cap-minutes N]
                       [--dry-run]
                                             awb/tcp/recheck.py: the expired entries checked by their block
    awb kb recheck-run --try --id ID... [--block FILE] [--out DIR]
                                             the read tier of the named entries now, nothing written back
    awb kb recheck-watch [--project CODE] [--tenant ALIAS]...
                                             awb/tcp/recheckwatch.py: the owner's reaper of expired resources
    awb kb scope [--scope S] TAG
    awb kb expired [--days N]
    awb kb index
    awb kb import [--update] [--release L] [--dry-run] FILE
    awb kb export --out FILE [--scope S] [--grade G]... [--tag T]... [--include-expired] [--force]
    awb kb review [--out DIR] [--date D]       the facts of the built dataset added or amended since the last
                                               release, with source and grade; writes the mark `awb dataset put`
                                               needs (awb/kbreview.py, G6 of the threat model)

Exit codes: 0 ok, 1 refused (add, amend, recheck, retire, merge, renew, reclass, retag, purge, conflict) or expired entries found (expired), 2 usage or error.
"""
from __future__ import annotations

import difflib
import fcntl
import functools
import json
import math
import os
import re
import secrets
import stat
import subprocess
import sys
import unicodedata
from contextlib import contextmanager
from contextvars import ContextVar
from dataclasses import dataclass, replace as _replace
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from typing import Iterable, Sequence

from awb import check, codes, config, gate, labnames, normalize, offered, patterns, register, safefile
from awb import jsonlimit

SCOPES = ("tcp", "hcs")
SCOPE_FILE = "SCOPE"
"""A file in the root of a knowledge base that names the one scope it holds (tcp or hcs). Without it a base
takes both, as the tests' temporary bases do."""
GRADES = ("live", "contract", "docs", "said", "assumed")
CLASSES = {"availability": 30, "api": 180, "stable": 365}
NEVER = "none"
"""The expiry of a fact that has no timer (the owner's word of 2026-12-05): it stays valid until a reason for a recheck
appears (awb/tcp/recheck.py: a changed section of the service description, a changed docs page, a refute or an
amendment at the last check, a docs or contract grade never checked live, a dispute of a project)."""
SHORT_TAGS = {"availability": "availability", "stock": "stock", "sellout": "stock", "flavor": "flavor list",
              "flavors": "flavor list", "quota": "quota", "quotas": "quota", "price": "price", "prices": "price"}
_SHORT_RE = (("stock", re.compile(r"(?i)\b(?:sold[ -]out|sell-?outs?|out of stock|in stock|stock)\b")),
             ("flavor list", re.compile(r"(?i)\bflavou?rs?\b")),
             ("quota", re.compile(r"(?i)\bquotas?\b")),
             ("price", re.compile(r"(?i)\bprices?\b")))
"""Class of a fact and the days until it has to be checked again."""
KEYS = ("id", "scope", "tags", "grade", "checked", "class", "expires", "source", "tried", "conflicts", "retired",
        "why")
REQUIRED = ("id", "scope", "tags", "grade", "checked", "class", "expires", "source")
"""The keys every entry file carries. `tried`, `retired` and `why` are written only when they are set, so an
entry written before they existed still parses. Listed by name, not by position in KEYS: a new key must be
decided to be required, never become required by being appended."""
SEPARATOR = "---"
CONFLICT_KINDS = ("docs-vs-live", "price-vs-sd", "old-vs-new")
"""What two conflicting facts set against each other (B-120): the documentation against a live test, a price page
against the service description, an old fact against a newer test."""
# the check block: what a run sends to prove the statement again, after the statement (design F4, section 1)
CHECK_SEPARATOR = "--- check"
CHECK_KEYS = ("tier", "event", "region", "calls", "expect", "confirms", "refutes", "control", "needs")
TIERS = ("read", "write", "decision", "none")
_READ_CALL_RE = re.compile(r"(?:GET|HEAD) [a-z0-9][a-z0-9-]* /\S*")
_READ_TEST_RE = re.compile(r"^(?:(?P<n>[1-9]):)?(?P<path>(?:[^\s\[]|\[[^\]]*\])+) (?P<op>is not|is|has|lacks) "
                           r"(?P<value>.+)$")
"""A test line of a read tier as the recheck run reads it (awb/tcp/recheck.py, the same form): the number of the
call, a path into its answer or `status` (a selector in brackets may hold spaces, such as a role name), an operator
and a value."""
_REGION_RE = re.compile(r"[a-z]{2}-[a-z]{2,}(?:-[0-9]{1,2})?")
"""The region a read tier sends its calls to (`region: eu-nl`); without it the tenant's first region."""
_EXPECT_RE = re.compile(r"(?:[1-9]:)?4[0-9]{2}(?:, ?(?:[1-9]:)?4[0-9]{2})*")
"""The answers other than 2xx a read tier takes as an answer (`expect: 404` or `expect: 2:403, 2:404`): a fact that an
endpoint is missing or refused is proven by its status; any other status than 2xx or one named here is undecided."""


def expected(value: str) -> dict[int, set[int]]:
    """{call number: statuses} of an expect line; a code without a number belongs to call 1."""
    out: dict[int, set[int]] = {}
    for part in value.split(","):
        n, colon, code = part.strip().partition(":")
        call, st = (int(n), int(code)) if colon else (1, int(n))
        out.setdefault(call, set()).add(st)
    return out
_RECIPE_CALL_RE = re.compile(r"recipe ([a-z0-9][a-z0-9-]{0,63})((?: [a-z_][a-z0-9_]*=\S+)*)")
ENTRIES = "entries"
INDEX = "INDEX.md"
PURGED = "PURGED"
"""The list of ids `awb kb purge` removed for good, in the entries folder: one line per id, `KB-XXXX DATE` and the
owner's word. A new entry never takes an id of the list, and a commit may delete an entry file only together with
its line in this list."""
TAGS_FILE = patterns.RULES_DIR / "tags.txt"
SYNONYMS_FILE = patterns.RULES_DIR / "kb-synonyms.txt"
SYNONYM_WEIGHT = 0.5
IDF_POWER = 1.5
"""How strongly a rare word of a query outweighs a common one: its weight is (log(N / carriers) + 1) ** IDF_POWER."""
"""A word that `find` adds from a group of rules/kb-synonyms.txt counts half as much as a word of the query."""

SIMILAR_LIMIT = 0.6
"""An entry of the same scope with a word overlap above this refuses the add (unless force_new)."""
SIMILAR_SHOWN = 3
GERMAN_LIMIT = 0.15
"""More than this share of German function words among the words of a text refuses it."""
MIN_TRIED = 2
MAX_STATEMENT = 2000
MAX_LINE = 300
MAX_FILE_BYTES = 1024 * 1024
_PINNED: ContextVar[dict[str, int]] = ContextVar("kb_directories", default={})

ID_RE = re.compile(codes.KB)
_FILE_RE = re.compile(codes.KB + r"\.md")
_DATE_RE = re.compile(r"[0-9]{4}-[0-9]{2}-[0-9]{2}")
_PURGED_RE = re.compile(r"(%s) ([0-9]{4}-[0-9]{2}-[0-9]{2})(?: |$)" % codes.KB)
_MERGED_RE = re.compile(r"merged into (%s)(?![A-Za-z0-9])" % codes.KB)
"""The reason `merge` writes into the entry it retires: `merged into KB-XXXX`, then `: ` and the reason given."""
FIND_TOP = 20
"""How many entries `awb kb find` prints unless --top or --all says otherwise."""
MERGE_CHAIN = 10
"""How many merges `awb kb find` and `show` follow from an id to the entry that stands."""
_TAG_RE = re.compile(r"[a-z0-9][a-z0-9.+_-]{0,47}")

MIN_GERMAN = 2
"""A text is refused as German only with at least this many German function words (a short English statement
with one look-alike word stays English)."""

# words that occur in German sentences and hardly ever in English technical text; words that are English too
# (in, an, am, so, was, will, also, man, war, es, er, da, bin, gut, hat) are left out on purpose
_GERMAN = frozenset("""
    der die das den dem des ein eine einer eines einem einen und oder aber nicht ist sind wird werden wurde
    wurden sein seine ihre haben hatte kann können koennen muss müssen muessen soll sollen darf dürfen
    duerfen mit von für fuer auf bei zu zum zur im ins vom beim als auch noch nur wie wenn dass daß sich ich wir
    sie ihr kein keine keinen keiner nach über ueber unter aus durch gegen ohne um dieser diese dieses diesen
    diesem jede jeder jedes welche welcher welches sehr schon bis dann denn weil ob zwischen wo wer hier dort
    jetzt nun doch ja nein bereits sowie damit jedoch mehr
""".split())
_LETTERS_RE = re.compile(r"[^\W\d_]+")

_NEGATIVE_RE = re.compile(
    r"(?i)\b(?:cannot|can\s+not|unavailable|unsupported|impossible"
    # every contracted negation: can't, won't, isn't, aren't, doesn't, didn't, hasn't, wouldn't ...
    r"|(?:ca|wo|is|are|was|were|does|do|did|has|have|had|would|could|should|must|need)n['’]t"
    r"|not\s+(?:\w+\s+)?(?:supported|possible|available|offered|provided|included|allowed|permitted|enabled"
    r"|released|planned|sold|listed)"
    r"|(?:does|do|did)\s+not\s+(?:exist|support|work)"
    r"|no\s+longer"
    r"|no\s+(?:\S+\s+){0,5}?available)\b"
)

_NUMBER = r"\d(?:[\d.,]*\d)?"
_CURRENCY_SYMBOL = r"[€$£¥₣]"
_CURRENCY_WORD = r"(?:eur|euros?|usd|chf|gbp|jpy|cny|rmb|dollars?|francs?|pounds?|cents?)"
_PRICE_WORD = r"(?:prices?|priced|pricing|costs?|costing|fees?|charged?|charges|billed|paid|tariffs?|discounts?)"
_PRICE_RE = re.compile(
    # a currency (symbol or code, any currency) next to a number
    r"(?i)(?:" + _CURRENCY_SYMBOL + r"|\b" + _CURRENCY_WORD + r"\b)\s?\d"
    r"|" + _NUMBER + r"\s?(?:" + _CURRENCY_SYMBOL + r"|" + _CURRENCY_WORD + r"\b)"
    # a rate per hour
    r"|" + _NUMBER + r"\s?(?:[^\W\d]+\s+){0,2}?(?:per\s+hour\b|/\s?hour\b|/\s?h\b)"
    # a price word with a number at most three words after it: "billed at 4200 per month", "the fee is 12"
    r"|\b" + _PRICE_WORD + r"\b(?:\s+[^\W\d]+){0,3}\s+" + _NUMBER
)

_PRICE_WORD_RE = re.compile(
    # the last alternative of _PRICE_RE with the gap and the number named, so the gap can be read
    r"(?i)\b" + _PRICE_WORD + r"\b(?P<gap>(?:\s+[^\W\d]+){0,3})\s+(?P<number>" + _NUMBER + r")"
)
_REFERENCE_WORD_RE = re.compile(r"(?i)(?:sections?|chapters?|tables?|pages?|footnotes?|rows?|columns?|items?"
                                r"|revisions?|rev|paragraphs?|annex|appendix)\Z")
"""A word that makes the number after it a place in a document: "price table of section 6.5.5", "price table 12",
"prices of revision 18.11.2026" name where a price stands and carry none (facts audit of 2026-12-22, section 9.5)."""


def price_hits(text: str) -> list[str]:
    """The prices in `text`: every hit of _PRICE_RE but a price word whose number is a place in a document (the word
    right before the number is one of _REFERENCE_WORD_RE, or the price word itself is followed at once by such a
    word and the number). A currency or a rate per hour next to the number is a price whatever stands before it."""
    out: list[str] = []
    at = 0
    while True:
        m = _PRICE_RE.search(text, at)
        if m is None:
            return out
        w = _PRICE_WORD_RE.match(text, m.start())
        if w is not None and w.end() == m.end():
            gap = w.group("gap").split()
            if gap and _REFERENCE_WORD_RE.match(gap[-1]):
                at = m.start() + 1        # a place in a document; a real price may still start inside the match
                continue
        out.append(m.group(0))
        at = m.end()


_GATE_CLASSES = ("homepath", "secret", "token", "private-key", "blocklist")
"""What the exit of the facts checks besides a registered name (B-089): the identifier class is never a finding."""

_WORD_RE = re.compile(r"[a-z0-9]+(?:[.\-_/][a-z0-9]+)*")
_JOINERS = frozenset(".-_/")
_JOINER_RE = re.compile(r"[.\-_/]")
_STOP = frozenset("""
    the a an of to in on for is are be been was were and or with by at as it its this that these those from per
    can via into than then there their has have had which when where also only all any each
""".split())


# Words of a question that say nothing about which entry is wanted: the question words, the pronouns, "do" and the
# name of the platform, which nearly every question carries. Only the query drops them; entries keep every word, so
# the near-duplicate check is not touched. "does" and "can" stay: measured on the blind questions of 2026-09-22,
# they carry a negation or a capability often enough to help.
_QUERY_STOP = frozenset("""
    how what why who whom whose i me my we our us you your please do tcp
""".split())


_PLATFORM_RE = re.compile(r"(?i)\bt[\s-]*cloud[\s-]*public\b|\bopen\s+telekom\s+cloud\b")


@dataclass(frozen=True)
class Entry:
    id: str
    scope: str
    tags: tuple[str, ...]
    grade: str
    checked: str
    cls: str               # the header key is "class"
    expires: str
    source: str
    tried: tuple[str, ...]
    statement: str
    retired: str = ""      # the ISO date it was withdrawn, empty while the entry stands
    why: str = ""          # why it was withdrawn
    check: tuple[tuple[str, str], ...] = ()   # the check block as (key, value) in the order of CHECK_KEYS
    conflicts: tuple[tuple[str, str, str], ...] = ()   # (id, kind, date set) of every fact it conflicts with, by id
    path: Path | None = None

    @property
    def negative(self) -> bool:
        return is_negative(self.statement)

    @property
    def is_retired(self) -> bool:
        return bool(self.retired)

    @property
    def merged_into(self) -> str:
        """The id this entry was merged into (`merge`), empty when it was not."""
        m = _MERGED_RE.match(self.why) if self.retired else None
        return m.group(1) if m else ""

    @property
    def block(self) -> dict[str, str]:
        """The check block as a dict, empty when the entry has none."""
        return dict(self.check)

    @property
    def timed(self) -> bool:
        """False for a fact without a time expiry (NEVER)."""
        return self.expires != NEVER

    def is_expired(self, today: date | None = None) -> bool:
        return self.timed and date.fromisoformat(self.expires) < (today or date.today())


class KBError(Exception):
    """The knowledge base cannot do what was asked. The message carries field names, classes, counts, ids and
    dates, never a value that was given or found."""


class Refused(KBError):
    """`add`, `amend` or `retire` refused what was given. `reasons` are messages without values, `similar` the
    most similar entries as (overlap, Entry), best first."""

    def __init__(self, reasons: Sequence[str], similar: Sequence[tuple[float, Entry]] = ()):
        super().__init__("; ".join(reasons))
        self.reasons = list(reasons)
        self.similar = list(similar)


# --------------------------------------------------------------------------- places and rules


@contextmanager
def _directory(path: Path, *, create: bool = False):
    """Open each directory without following links; writers reuse their locked descriptors."""
    if "\0" in str(path):
        raise KBError("the path contains a NUL character")
    path = Path(os.path.abspath(path))
    pinned = _PINNED.get()
    if str(path) in pinned:
        fd = os.dup(pinned[str(path)])
    else:
        fd = os.open(path.anchor, os.O_RDONLY | os.O_DIRECTORY)
        try:
            for part in path.parts[1:]:
                if create:
                    try:
                        os.mkdir(part, dir_fd=fd)
                    except FileExistsError:
                        pass
                child = os.open(part, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW, dir_fd=fd)
                os.close(fd)
                fd = child
        except BaseException:
            os.close(fd)
            raise
    try:
        yield fd
    finally:
        os.close(fd)


def _read_text(path: Path) -> str:
    """A bounded UTF-8 snapshot of a regular file, with no linked ancestors or leaves."""
    if "\0" in str(path):
        raise KBError("the path contains a NUL character")
    with _directory(path.parent) as parent:
        fd = os.open(path.name, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK, dir_fd=parent)
        with os.fdopen(fd, "rb") as stream:
            st = os.fstat(stream.fileno())
            if not stat.S_ISREG(st.st_mode) or st.st_size > MAX_FILE_BYTES:
                raise KBError("the input must be a bounded regular file")
            data = stream.read(MAX_FILE_BYTES + 1)
            if len(data) > MAX_FILE_BYTES:
                raise KBError("the input is too large")
    return data.decode("utf-8")


def root(where=None) -> Path:
    """The knowledge base folder: `where` as a folder, the kb of a config.Paths, or config.paths().kb."""
    if where is None:
        return config.paths().kb
    if isinstance(where, config.Paths):
        return where.kb
    return Path(where)


def folder_scope(where=None) -> str | None:
    """The scope the knowledge base holds, from its SCOPE file, or None when it names none."""
    try:
        word = _read_text(root(where) / SCOPE_FILE).split()
    except FileNotFoundError:
        return None
    except (OSError, UnicodeDecodeError):
        raise KBError("the scope file cannot be read") from None
    if len(word) != 1 or word[0] not in SCOPES:
        raise KBError("the scope file must hold one scope: tcp or hcs")
    return word[0]


def known_tags(path: Path | None = None) -> tuple[str, ...]:
    """The controlled tag list of rules/tags.txt, in file order. Fails closed when it cannot be read."""
    f = Path(path) if path is not None else TAGS_FILE
    try:
        text = _read_text(f)
    except (OSError, UnicodeDecodeError):
        raise KBError("rules/tags.txt cannot be read, tags cannot be checked") from None
    out = [line.strip().lower() for line in text.splitlines()]
    return tuple(dict.fromkeys(t for t in out if t and not t.startswith("#")))


BSI_FILE = patterns.RULES_DIR / "dataset-standards.txt"
BSI_WORD = "the owner's word of 2026-12-05: a fact may say what TCP can do and what to set in TCP, it never names " \
           "or quotes a recommendation of the BSI; say the TCP setting without the name and keep the BSI text in " \
           "the notes of the project"
_SOURCE_HOST_RE = re.compile(r"(?<![a-z0-9.-])((?:[a-z0-9](?:[a-z0-9-]*[a-z0-9])?\.)+[a-z]{2,})(?![a-z0-9-])", re.I)
_SOURCE_ADDRESS_RE = re.compile(r"https?://[^\s,;)]+|(?<![a-z0-9.-])(?:[a-z0-9](?:[a-z0-9-]*[a-z0-9])?\.)+[a-z]{2,}"
                                r"(?:/[^\s,;)]*)?", re.I)


@functools.lru_cache(maxsize=4)
def _bsi_rules(path: str, stamp: tuple[int, int]):
    hosts: list[str] = []
    texts: list[re.Pattern] = []
    for n, line in enumerate(_read_text(Path(path)).splitlines(), start=1):
        line = line.strip()
        if not line or line.startswith("#"):
            continue
        kind, _, value = line.partition(" ")
        value = value.strip()
        try:
            if kind == "host" and value:
                hosts.append(value.lower())
            elif kind == "text" and value:
                texts.append(re.compile(value, re.I))
            else:
                raise ValueError
        except (ValueError, re.error):
            raise KBError("line %d of rules/%s is not a host or text line" % (n, Path(path).name)) from None
    if not hosts or not texts:
        raise KBError("rules/%s names no host or no text" % Path(path).name)
    return tuple(hosts), tuple(texts)


def bsi_rules(path: Path | None = None):
    """(sites of the BSI, forms of its name) of rules/dataset-standards.txt. Fails closed when the file cannot be
    read or a line is not understood."""
    f = Path(path) if path is not None else BSI_FILE
    try:
        st = f.stat()
        return _bsi_rules(str(f), (st.st_mtime_ns, st.st_size))
    except (OSError, UnicodeDecodeError):
        raise KBError("rules/%s cannot be read, a fact that names the BSI cannot be told from another"
                      % f.name) from None


_SLUG_SEPARATORS_RE = re.compile(r"%[0-9a-f]{2}|[-_/.:?=&#+~]", re.I)


def _unslugged(source: str) -> str:
    """The source with each web address written out as words: its separators (- _ / . and the rest, and the
    percent codes) become blanks, so a slug like bsi-c5-2020 or it-grundschutz reads as the words it carries."""
    return _SOURCE_ADDRESS_RE.sub(lambda m: " %s " % _SLUG_SEPARATORS_RE.sub(" ", m.group(0)), source or "")


TEST_TENANTS = frozenset({"10491", "10497", "10498", "10503"})
"""The digits of the test tenants (tcp-NNNNN and the old name test-NNNNN): a fact read there may carry an address or
an id (customer_id_problems). labadmin.ALLOWED is a subset (tests/test_kb_customer_ids.py)."""
_CUSTOMER_SOURCE_RE = re.compile(r"\b%s\b|(?i:\bcustomer(?:'s)? tenant\b)|\b(?:%s|%s)\b"
                                 % (codes.CUST, codes.TENANT.replace("[0-9]{5,6}", "([0-9]{5,6})"),
                                    codes.TENANT_OLD.replace("[0-9]{5,6}", "([0-9]{5,6})")))
_CUSTOMER_IDS = (
    ("an IPv4 address", re.compile(r"(?<![\w.])(?:(?:25[0-5]|2[0-4]\d|1?\d?\d)\.){3}(?:25[0-5]|2[0-4]\d|1?\d?\d)"
                                   r"(?!\w|\.\d|/\d)")),   # an address before a full stop counts too
    ("a UUID", re.compile(r"(?i)(?<![0-9a-f-])[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}(?![0-9a-f-])")),
    ("a 32-character id", re.compile(r"(?i)(?<![0-9a-f])[0-9a-f]{32}(?![0-9a-f])")),
)


_VERSION_WORD_RE = re.compile(r"(?i)(?:\bversion|\bbuild|\brelease|\bv)[ \t:=-]*$")


def _version_number(text: str, start: int, end: int) -> bool:
    """A dotted quad right after a version word (Veeam source-version 13.0.2.29, version 10.0.1.4, build 13.0.2.29)
    is a software version, not an address (ask 2026-12-16-tcp-bytg-2). Stricter than the name check: the word stands
    right before the number, so `version 13.0.2.29 runs on 10.12.4.7` still carries an address."""
    return _VERSION_WORD_RE.search(text, max(0, start - 40), start) is not None


def customer_source(source: str) -> bool:
    """True when the source names a customer: a CUST code, the words "customer tenant", or a tenant alias whose
    digits are not a test tenant."""
    for m in _CUSTOMER_SOURCE_RE.finditer(source or ""):
        digits = m.group(1) or m.group(2)
        if digits is None or digits not in TEST_TENANTS:
            return True
    return False


def customer_id_problems(statement: str, source: str, tried: Sequence[str] = ()) -> list[str]:
    """H1 of the review of 2026-12-06 (the owner's yes, narrow): a fact from a customer's tenant carries no IPv4
    address (a network with its prefix, 10.0.0.0/8, is not one), no UUID and no 32-character hex id in its statement
    or a tried text. The reason names the kind and the field, never the value. Nothing else is checked here (B-089)."""
    if not customer_source(source):
        return []
    out = []
    for label, text in [("the statement", statement), *[("tried %d" % i, x) for i, x in enumerate(tried, start=1)]]:
        for kind, rx in _CUSTOMER_IDS:
            if any(not (kind == "an IPv4 address" and _version_number(text, m.start(), m.end()))
                   for m in rx.finditer(text or "")):
                out.append("%s carries %s and the source names a customer: a fact from a customer's tenant never "
                           "carries a resource name, an address or an id (write the behaviour, not the resource)"
                           % (label, kind))
    return out


def _resource_names() -> labnames.Names:
    try:
        return labnames.load_kept()         # the owner's side notices a list that lost names
    except labnames.LabNamesError as err:
        raise KBError("%s, a fact with the name of a resource cannot be told from another" % err) from None


def _fields(statement: str, source: str, tried: Sequence[str]) -> list[tuple[str, str]]:
    return [("the statement", statement), ("the source", source),
            *[("tried %d" % i, t) for i, t in enumerate(tried, start=1)]]


def resource_name_problems(statement: str, source: str, tried: Sequence[str] = ()) -> list[str]:
    """F1 of the leak analysis of 2026-12-22 (decision A, the owner's yes of that day, for facts of the scope tcp only):
    a fact never holds the name of a resource that exists or existed on a tenant (awb/labnames.py). The reason names
    the field and the number of places, never the name. Raises KBError when the names cannot be read."""
    return labnames.problems(_fields(statement, source, tried), _resource_names())


def bsi_problems(statement: str, source: str, tried: Sequence[str] = (), path: Path | None = None, *,
                 tags: Sequence[str] = ()) -> list[str]:
    """Why a fact may not stand (the owner's word of 2026-12-05), as messages that name the field, the site and the
    count and never the text: its statement, a tried text, a tag or its source name the BSI in any form (the
    abbreviation, the full name, a TR number, IT-Grundschutz, the C5 catalogue), or its source is a BSI page. Every
    field leaves in the dataset, so the source is read with its web addresses too: a slug of a page of the platform
    (bsi-c5-2020, it-grundschutz) names the BSI as much as its words do (the follow-up of 2026-12-05 after the dry
    build of 2026-12-07). What TCP can do and what to set in TCP is a fact, also as advice; an RFC or a NIST page as a
    source and what another standards body recommends are no finding."""
    hosts, texts = bsi_rules(path)
    out: list[str] = []

    def named(text: str) -> int:
        return sum(len(rx.findall(text or "")) for rx in texts)

    for label, text in [("the statement", statement), *[("tried %d" % i, t) for i, t in enumerate(tried, start=1)],
                        *[("tag %d" % i, t) for i, t in enumerate(tags, start=1)]]:
        n = named(text)
        if n:
            out.append("%s names the BSI (%s); %s" % (label, _n(n, "place"), BSI_WORD))
    low = (source or "").lower()
    sites = sorted({h for found in _SOURCE_HOST_RE.findall(low) for h in hosts
                    if found == h or found.endswith("." + h)})
    if sites:
        out.append("the source is a BSI page (%s); %s" % (", ".join(sites), BSI_WORD))
    else:
        n = named(_unslugged(source))
        if n:
            out.append("the source names the BSI (%s); %s" % (_n(n, "place"), BSI_WORD))
    return out


def expires_for(checked: str, cls: str) -> str:
    """The expiry date of a fact of class `cls` checked on `checked` (ISO dates)."""
    if cls not in CLASSES:
        raise KBError("class must be one of: %s" % ", ".join(CLASSES))
    try:
        return (date.fromisoformat(checked) + timedelta(days=CLASSES[cls])).isoformat()
    except (ValueError, OverflowError, TypeError):
        raise KBError("checked must be an ISO date with a representable expiry") from None


def short_kind(cls: str, tags: Sequence[str] = (), statement: str = "") -> str:
    """What makes a fact change by itself, without a docs change: "availability" (its class), "stock", "flavor list",
    "quota" or "price" (a tag or a word of the statement); "" for a fact that holds until a reason appears. Only these
    keep a time expiry (the owner's word of 2026-12-05)."""
    if cls == "availability":
        return "availability"
    for t in tags:
        if t.lower() in SHORT_TAGS:
            return SHORT_TAGS[t.lower()]
    for kind, rx in _SHORT_RE:
        if rx.search(statement or ""):
            return kind
    return ""


UNTIMED_CLASSES = ("stable", "api")
"""The classes whose live facts lose the time expiry (the owner's word of 2026-12-05: a fact changes only when its
docs, release notes or service description change). A changed API shows up as a release note or a docs mirror
reason, so the class api holds until one appears too."""


def untimed(grade: str, cls: str, tags: Sequence[str] = (), statement: str = "", tried: Sequence[str] = ()) -> bool:
    """True for a fact without a time expiry: checked live, of a class of UNTIMED_CLASSES, not short-lived and no
    negative. A docs or contract fact keeps the timer of its class (it was never proven live, and the recheck queue
    takes it for that reason too); so do said and assumed statements. A negative (a fact with `tried`, "X is not
    offered") keeps it too: it rests on attempts, no docs page backs it, so no docs change would ever bring it back to
    the queue, while a new feature can end it."""
    return grade == "live" and cls in UNTIMED_CLASSES and not short_kind(cls, tags, statement) and not tried


def timer_label(grade: str, cls: str, tags: Sequence[str] = (), statement: str = "", tried: Sequence[str] = ()) -> str:
    """Why a fact keeps a time expiry, in words: its short-lived kind, else its grade (not live), else a negative, else
    its class."""
    return short_kind(cls, tags, statement) or ("grade %s" % grade if grade != "live" else
                                                "negative" if tried else "class %s" % cls)


def expiry(checked: str, cls: str, tags: Sequence[str] = (), statement: str = "", grade: str = "live",
           tried: Sequence[str] = ()) -> str:
    """The expires value a write gives: NEVER for a fact `untimed` names, the date of the class (`expires_for`) for
    every other one."""
    when = expires_for(checked, cls)      # the class and the date are checked for every fact
    return NEVER if untimed(grade, cls, tags, statement, tried) else when


AGING_KINDS = (
    ("version number", re.compile(r"(?i)(?:\bv|\bversions?\s+|\bbuild\s+|\brelease\s+|\bdriver\s+)\d+\.\d+(?:\.\d+)*"
                                  r"|\b\d+\.\d+\.\d+(?:[.-]\w+)*\b")),
    ("bug", re.compile(r"(?i)\bbugs?\b|\bdefects?\b|\bknown issue\b|\bregression\b")),
    ("workaround", re.compile(r"(?i)\bwork-?arounds?\b|\bway around\b|\buntil (?:it is|this is) fixed\b")),
    ("timing", re.compile(r"(?i)\b(?:took|takes|within|after|in|about|around|measured)\s+(?:about\s+|around\s+)?"
                          r"\d+(?:[.,]\d+)?(?:\s+(?:to|or)\s+\d+(?:[.,]\d+)?)?\s*(?:ms|s|seconds?|minutes?|min)\b")),
)
"""What makes a live fact age by itself although no docs page changes (facts audit of 2026-12-22, pattern P3: 179
facts without a time expiry named a version, a bug, a workaround or a measured time). `add` and `amend` warn and
propose the class; they never refuse for it."""
_ISO_IN_TEXT_RE = re.compile(r"(?<![0-9])(20[0-9]{2}-[0-9]{2}-[0-9]{2})(?![0-9])")


def aging_kind(statement: str) -> str:
    """The first of AGING_KINDS the statement shows, "" for none. A date is no version number."""
    text = _ISO_IN_TEXT_RE.sub(" ", statement or "")
    for kind, rx in AGING_KINDS:
        if rx.search(text):
            return kind
    return ""


def aging_warning(e: "Entry") -> str:
    """The warning of `add` and `amend` for an entry without a time expiry whose statement ages by itself, "" for
    every other one. It proposes the class and the command; the entry is written either way."""
    kind = "" if e.timed else aging_kind(e.statement)
    if not kind:
        return ""
    return ("%s has no time expiry, but its statement names a %s, which ages by itself: the class availability "
            "gives it a recheck after %d days (awb kb reclass %s availability --why TEXT)"
            % (e.id, kind, CLASSES["availability"], e.id))


STALE_DAYS = 30
"""A check date more than this many days after the newest date the statement itself names is a stale date: the
reader sees a fresh check on a reading that was not made again (facts audit of 2026-12-22, pattern P2: 78 facts)."""
MAX_CHECK_NOTES = 3
_CHECK_NOTE_RE = re.compile(r"^(?:Checked again on|On) \d{4}-\d{2}-\d{2}(?::| the state is:) ")


def statement_date(statement: str) -> str:
    """The newest ISO date the statement names, "" when it names none. A date that is no calendar day is skipped."""
    days = [d for d in _ISO_IN_TEXT_RE.findall(statement or "") if _valid_date(d)]
    return max(days) if days else ""


def stale_date(statement: str, checked: str) -> str:
    """The newest date of the statement when a check on `checked` would be more than STALE_DAYS younger than it,
    else "". A statement without a date, or with a date in the future of the check, is never stale."""
    newest = statement_date(statement)
    if not newest or not _valid_date(checked):
        return ""
    return newest if (date.fromisoformat(checked) - date.fromisoformat(newest)).days > STALE_DAYS else ""


def with_check_note(statement: str, day: str, proved: str) -> str:
    """The statement with one more line "Checked again on DAY: PROVED.", the oldest such line (and the older form
    "On DAY the state is: ...") dropped while there would be more than MAX_CHECK_NOTES."""
    lines = statement.split("\n")
    notes = [i for i, x in enumerate(lines) if _CHECK_NOTE_RE.match(x)]
    while len(notes) >= MAX_CHECK_NOTES:
        del lines[notes[0]]
        notes = [i for i, x in enumerate(lines) if _CHECK_NOTE_RE.match(x)]
    lines.append("Checked again on %s: %s." % (day, " ".join(proved.split()).rstrip(".")))
    return "\n".join(lines)


def _stale_problems(statement: str, when: str) -> list[str]:
    newest = stale_date(statement, when)
    if not newest:
        return []
    return ["the statement names %s as its newest date, more than %d days before this check: say in one sentence "
            "what the new check read with --proved TEXT (it is added to the statement with the date), or write the "
            "statement of today with awb kb amend --checked" % (newest, STALE_DAYS)]


# --------------------------------------------------------------------------- text checks


def is_negative(text: str) -> bool:
    """True for a statement that says something cannot be done, is not supported or does not exist."""
    return bool(_NEGATIVE_RE.search(normalize.normalize(text).text))


def german_share(text: str) -> tuple[int, int]:
    """(German function words, all words) of `text`."""
    words = [w.lower() for w in _LETTERS_RE.findall(text)]
    return sum(1 for w in words if w in _GERMAN), len(words)


def _cyrillic(text: str) -> bool:
    return any(ord(c) > 0x3FF and "CYRILLIC" in unicodedata.name(c, "") for c in text)


def _count(text: str, norm: str, find) -> int:
    """Hits of `find` (a pattern or a detector) in the text as given or in its normalised form, whichever is more."""
    if isinstance(find, re.Pattern):
        return max(len(find.findall(text)), len(find.findall(norm)))
    return max(len(find(text)), len(find(norm)))


def _n(count: int, singular: str, plural: str | None = None) -> str:
    """"1 entry", "2 entries"."""
    return "%d %s" % (count, singular if count == 1 else (plural or singular + "s"))


def _counts(pairs: Iterable[tuple[str, int]]) -> str:
    return ", ".join("%s %d" % (cls, n) for cls, n in pairs if n)


def _unavailable(err: Exception) -> str:
    """The reason the name check could not run. The vault daemon's reasons (check.CheckUnavailable: locked, its rate
    limit, a reload, a dropped connection) are fixed, value-free texts and pass as they are; a register read here
    that is broken stays "the register cannot be read"."""
    text = str(err)
    if isinstance(err, check.CheckUnavailable) and text.startswith("name check unavailable: "):
        return text
    return "name check unavailable: the register cannot be read"


def register_of(register_path: Path | None = None) -> Path:
    return Path(register_path) if register_path is not None else config.paths().register


NO_FORM = "the register holds no form, names cannot be checked"


def _require_register(register_path: Path) -> None:
    """Refuse to run on a readable vault folder that holds no register and on a register that holds no active form:
    names could not be checked at all."""
    try:
        kind, entries = check.register_source(register_path)
    except register.RegisterError as err:
        raise KBError(_unavailable(err)) from None
    if kind == check.MISSING:
        raise KBError("no register found, names cannot be checked")
    if kind == check.LOCAL and not any(e.status == "active" for e in entries):
        raise KBError(NO_FORM)
    if kind == check.REMOTE:
        _name_hits("", register_path)


FILE_SUFFIXES = frozenset(("log", "txt", "xml", "json", "ini", "cfg", "conf", "yaml", "yml", "csv", "evtx", "etl",
                           "dll", "exe", "sys", "inf", "cat", "ps1", "psm1", "bat", "cmd", "sh", "py", "md", "reg",
                           "msi", "cab", "vhd", "vhdx", "qcow2", "img", "iso", "tar", "gz", "zip", "out", "err"))
"""File suffixes: a web-address hit followed at once by `.SUFFIX` is a file name such as setupapi.dev.log (tcp-bytg
ask 2 of 2026-11-21: the `.dev` inside it read as a domain)."""


def _without_file_names(text: str, hits: list) -> list:
    out = []
    for h in hits:
        if isinstance(h, dict) and h.get("cls") == "url" and isinstance(h.get("start"), int) \
                and isinstance(h.get("length"), int):
            span = text[h["start"]:h["start"] + h["length"]]
            m = re.match(r"\.([A-Za-z0-9]{1,6})(?![A-Za-z0-9.])", text[h["start"] + h["length"]:])
            if m and m.group(1).lower() in FILE_SUFFIXES and "/" not in span and ":" not in span and "@" not in span:
                continue
        out.append(h)
    return out


def _name_hits(text: str, register_path: Path) -> list[dict]:
    try:
        hits = check.check_text(text, register_path)
    except register.RegisterError as err:   # check.CheckUnavailable included
        raise KBError(_unavailable(err)) from None
    return _without_file_names(text, _without_service_names(text, hits))


@functools.lru_cache(maxsize=4)
def _service_patterns(path: str, stamp: tuple[int, int]) -> tuple[tuple[str, re.Pattern], ...]:
    names: set[str] = set()
    for line in _read_text(Path(path)).splitlines():
        if line.strip() and not line.startswith("#"):
            fields = (line.split("\t") + [""] * 5)[:5]
            names.add(fields[1].strip())
            names.update(a.strip() for a in fields[4].split("|"))
    names.discard("")
    return tuple((n, re.compile(r"(?<!\w)%s(?!\w)" % re.escape(n))) for n in sorted(names))


def service_names() -> tuple[tuple[str, re.Pattern], ...]:
    """The names and short names of the services of rules/services.tsv (offered.CATALOG), each with the pattern of
    its whole phrase. Empty when the file cannot be read: then no hit is dropped."""
    path = Path(offered.CATALOG)
    try:
        st = path.stat()
        return _service_patterns(str(path), (st.st_mtime_ns, st.st_size))
    except (OSError, UnicodeDecodeError, KBError):
        return ()


def _without_service_names(text: str, hits: list[dict]) -> list[dict]:
    """`hits` without the name hits that lie inside a full service name of rules/services.tsv (B-015). The hits
    point into the normalised text; an occurrence counts only where the original text under it is the name as the
    service description writes it and only when it is longer than the hit. The text is normalised as the check
    read it (with its decoded and reversed views), so the positions agree; an occurrence in a view does not count."""
    names = [h for h in hits if isinstance(h, dict) and h.get("cls") == "name"]
    if not names:
        return hits
    services = service_names()
    if not services:
        return hits
    scanned = check.with_hidden_views(text)
    views = check._bidi_views(scanned)
    if views:
        scanned += "".join("\n\n" + v for v in views)
    n = normalize.normalize(scanned)
    spans: list[tuple[int, int]] = []
    for name, pattern in services:
        for m in pattern.finditer(n.text):
            a, b = m.span()
            lo, hi = n.to_original[a], n.to_original_end[b - 1]
            if hi <= len(text) and text[lo:hi] == name:
                spans.append((a, b))
    if not spans:
        return hits

    def inside(h: dict) -> bool:
        try:
            start, end = int(h["start"]), int(h["start"]) + int(h["length"])
        except (KeyError, TypeError, ValueError):
            return False
        if end <= start:
            return False
        return any(a <= start and end <= b and b - a > end - start for a, b in spans)

    return [h for h in hits if not (isinstance(h, dict) and h.get("cls") == "name" and inside(h))]


def _record_block(text: str, hits: list[dict]) -> None:
    """Record a block of the name check of the knowledge base (kb add, amend, verify and the commit hook) for the
    learning of awb/fplearn.py, as the other doors do: the strings go to the owner's side only. Never fails."""
    try:
        from awb import fplearn

        fplearn.record("kb", check.with_hidden_views(text), hits)
    except Exception:
        pass


def text_problems(label: str, text: str, register_path: Path, *, language: bool = True,
                  paths: bool = False) -> list[str]:
    """Why `text` may not go into the knowledge base, as messages that name `label` and never the text: English and
    no price. A name, structured data, a code and a secret are no reason here (B-089, the owner's word of 2026-11-25:
    the knowledge base is inside); the exit of the facts (`exit_screen`) checks the names and the secrets. `paths`
    (the calls and test lines of a check block) is kept for the callers and changes nothing."""
    norm = normalize.normalize(text).text
    out: list[str] = []
    if _cyrillic(norm):
        out.append("%s is not in English (Cyrillic letters)" % label)
    elif language:
        german, total = german_share(norm)
        if german >= MIN_GERMAN and german / total > GERMAN_LIMIT:
            out.append("%s is not in English (%d of %d words are German function words)" % (label, german, total))
    n_price = _count(text, norm, price_hits)
    if n_price:
        out.append("%s carries a price (%d); prices come from the live price API (awb price), never from the "
                   "knowledge base" % (label, n_price))
    return out


# --------------------------------------------------------------------------- similarity


def _stem(w: str) -> str | None:
    """The root of an ordinary English verb or noun form, or None when there is nothing to take off.

    Deliberately small: -ing and -ed off, a doubled final consonant collapsed, and a final -e dropped so
    that "listing", "listed" and "lists" all reach "list" and "create" reaches the same root as "creating".
    It is only used to ADD a form, never to replace one, so an over-eager cut costs recall, not precision.
    """
    if not w.isalpha() or len(w) < 5:
        return None
    for suffix in ("ing", "ed"):
        if w.endswith(suffix) and len(w) - len(suffix) >= 3:
            s = w[:-len(suffix)]
            if len(s) > 3 and s[-1] == s[-2] and s[-1] not in "aeiou":
                s = s[:-1]
            return s
    if w.endswith("e"):
        return w[:-1]
    return None


def words(text: str) -> set[str]:
    """Content words of `text` for the overlap: lower case, compound tokens (s3.large.2, eu-de) and their parts,
    a plural s dropped, common English function words left out.

    A word also brings its stem, so a question asking how to "list" something reaches an entry that calls it
    the "listing". Both forms stay in the set: the exact word still scores, the stem only adds a way in.
    """
    return set(_words(text))


@functools.lru_cache(maxsize=32768)
def _words(text: str) -> frozenset[str]:
    """`words` behind a cache: a search reads every entry, and the same statements come back on every search."""
    if _AS_WRITTEN_RE.fullmatch(text) and "xn--" not in text:
        return plain_words(text.lower())
    return plain_words(normalize.normalize(text).text.lower())


_AS_WRITTEN_RE = re.compile(r"[A-Za-z0-9 .,:;()/+*'\"!<>\[\]$@#|~`_-]*")
"""A text of these characters alone is what `normalize` makes of it: none of them starts an escape, an entity, an
encoded word or a line break. Most statements are such texts, and a search reads every one of them."""


def plain_words(text: str) -> frozenset[str]:
    """`words` of a text that is plain and in lower case already: no hidden character is looked for."""
    return frozenset().union(*map(_forms, set(_WORD_RE.findall(text))))


@functools.lru_cache(maxsize=65536)
def _forms(tok: str) -> frozenset[str]:
    """The words one token brings: itself and its parts, each without its plural s, and their stems."""
    out: set[str] = set()
    parts = [tok]
    if not _JOINERS.isdisjoint(tok):
        parts += _JOINER_RE.split(tok)
    for w in parts:
        if len(w) > 3 and w.isalpha() and w.endswith("s") and not w.endswith("ss"):
            w = w[:-1]
        if len(w) >= 2 and w not in _STOP:
            out.add(w)
            root = _stem(w)
            if root and len(root) >= 3 and root not in _STOP:
                out.add(root)
    return frozenset(out)


def overlap(a: set[str], b: set[str]) -> float:
    """Word overlap of two word sets: shared words over all words (0 to 1)."""
    if not a or not b:
        return 0.0
    return len(a & b) / len(a | b)


def similar(statement: str, entries: Iterable[Entry], n: int = SIMILAR_SHOWN) -> list[tuple[float, Entry]]:
    """The `n` entries whose statements overlap most with `statement`, best first, overlap above 0 only."""
    q = words(statement)
    scored = [(overlap(q, words(e.statement)), e) for e in entries]
    scored = [s for s in scored if s[0] > 0]
    scored.sort(key=lambda t: (-t[0], t[1].id))
    return scored[:n]


# --------------------------------------------------------------------------- entry files


def render(e: Entry) -> str:
    """The file text of an entry."""
    lines = [
        "id: %s" % e.id,
        "scope: %s" % e.scope,
        "tags: %s" % ", ".join(e.tags),
        "grade: %s" % e.grade,
        "checked: %s" % e.checked,
        "class: %s" % e.cls,
        "expires: %s" % e.expires,
        "source: %s" % e.source,
    ]
    if e.tried:
        lines.append("tried: %s" % "; ".join(e.tried))
    if e.conflicts:
        lines.append("conflicts: %s" % "; ".join(" ".join(c) for c in e.conflicts))
    if e.retired:
        lines += ["retired: %s" % e.retired, "why: %s" % e.why]
    text = "\n".join(lines) + "\n" + SEPARATOR + "\n" + e.statement + "\n"
    if e.check:
        block = e.block
        text += CHECK_SEPARATOR + "\n" + "".join("%s: %s\n" % (k, block[k]) for k in CHECK_KEYS if k in block)
    return text


def _valid_date(value: str) -> bool:
    if not _DATE_RE.fullmatch(value):
        return False
    try:
        date.fromisoformat(value)
    except ValueError:
        return False
    return True


def parse(text: str, name: str = "entry", path: Path | None = None) -> Entry:
    """An entry from its file text. Strict: KBError with the entry id and a line number, never the content."""
    name = name if isinstance(name, str) and ID_RE.fullmatch(name) else "entry"
    if not isinstance(text, str) or len(text) > MAX_FILE_BYTES:
        raise KBError("the entry must be bounded text")
    lines = text.replace("\r\n", "\n").split("\n")
    try:
        sep = lines.index(SEPARATOR)
    except ValueError:
        raise KBError("%s: no line --- between the header and the statement" % name) from None
    fields: dict[str, str] = {}
    at: dict[str, int] = {}
    for i, line in enumerate(lines[:sep], start=1):
        key, colon, value = line.partition(":")
        key = key.strip()
        if not colon or key not in KEYS:
            raise KBError("%s line %d: not a header line with a known key" % (name, i))
        if key in fields:
            raise KBError("%s line %d: the key %s appears twice" % (name, i, key))
        fields[key] = value.strip()
        at[key] = i
    missing = [k for k in REQUIRED if k not in fields]
    if missing:
        raise KBError("%s: missing header keys: %s" % (name, ", ".join(missing)))

    def bad(key: str, why: str) -> KBError:
        return KBError("%s line %d: %s %s" % (name, at[key], key, why))

    if not ID_RE.fullmatch(fields["id"]):
        raise bad("id", "is not a knowledge base id")
    if name != "entry" and fields["id"] != name:
        raise bad("id", "does not match the file name")
    if fields["scope"] not in SCOPES:
        raise bad("scope", "must be one of: %s" % ", ".join(SCOPES))
    if fields["grade"] not in GRADES:
        raise bad("grade", "must be one of: %s" % ", ".join(GRADES))
    if fields["class"] not in CLASSES:
        raise bad("class", "must be one of: %s" % ", ".join(CLASSES))
    for key in ("checked", "expires", "retired"):
        if key == "expires" and fields.get(key) == NEVER:
            continue
        if key in fields and not _valid_date(fields[key]):
            raise bad(key, "is not an ISO date (YYYY-MM-DD)")
    # both keys of a withdrawal or neither: one of them alone is a file somebody edited by hand
    if "why" in fields and not fields["why"]:
        raise bad("why", "is empty")
    if "retired" in fields and "why" not in fields:
        raise bad("retired", "needs the key why, the reason the entry was withdrawn")
    if "why" in fields and "retired" not in fields:
        raise bad("why", "needs the key retired, the date the entry was withdrawn")
    tags = tuple(t.strip() for t in fields["tags"].split(",") if t.strip())
    if not tags or not all(_TAG_RE.fullmatch(t) for t in tags):
        raise bad("tags", "must be a comma list of tags")
    if not fields["source"]:
        raise bad("source", "is empty")
    tried = tuple(t.strip() for t in fields.get("tried", "").split(";") if t.strip())
    conflicts = []
    if "conflicts" in fields:
        for item in fields["conflicts"].split(";"):
            parts = item.split()
            if len(parts) != 3 or not ID_RE.fullmatch(parts[0]) or parts[1] not in CONFLICT_KINDS \
                    or not _valid_date(parts[2]):
                raise bad("conflicts", "must be a ;-list of KB-XXXX KIND DATE, KIND one of %s"
                          % ", ".join(CONFLICT_KINDS))
            if parts[0] == fields["id"] or parts[0] in [c[0] for c in conflicts]:
                raise bad("conflicts", "names its own id or one id twice")
            conflicts.append(tuple(parts))
    body = lines[sep + 1:]
    # the statement ends at the line --- check; an entry without it parses as before
    end = body.index(CHECK_SEPARATOR) if CHECK_SEPARATOR in body else len(body)
    statement = "\n".join(body[:end]).strip()
    if not statement:
        raise KBError("%s: the statement is empty" % name)
    check = ()
    if end < len(body):
        check = parse_block(body[end + 1:], name, first=sep + end + 3)
    return Entry(id=fields["id"], scope=fields["scope"], tags=tags, grade=fields["grade"], checked=fields["checked"],
                 cls=fields["class"], expires=fields["expires"], source=fields["source"], tried=tried,
                 statement=statement, retired=fields.get("retired", ""), why=fields.get("why", ""), check=check,
                 conflicts=tuple(sorted(conflicts)), path=path)


def parse_block(lines: Sequence[str], name: str = "entry", first: int = 1) -> tuple[tuple[str, str], ...]:
    """The check block from its `key: value` lines, in the order of CHECK_KEYS. Strict about the form (a known key,
    once, a known tier): KBError with the entry id and a line number (`first` is the number of the first line),
    never the content. Blank lines are skipped. What the fields say is judged by `block_problems`."""
    name = name if isinstance(name, str) and (ID_RE.fullmatch(name) or name == "the check block") else "entry"
    fields: dict[str, str] = {}
    for i, line in enumerate(lines, start=first):
        if not line.strip():
            continue
        key, colon, value = line.partition(":")
        key = key.strip()
        if not colon or key not in CHECK_KEYS:
            raise KBError("%s line %d: not a check line with a known key (%s)" % (name, i, ", ".join(CHECK_KEYS)))
        if key in fields:
            raise KBError("%s line %d: the check key %s appears twice" % (name, i, key))
        value = value.strip()
        if not value:
            raise KBError("%s line %d: the check key %s is empty" % (name, i, key))
        if key == "tier" and value not in TIERS:
            raise KBError("%s line %d: tier must be one of: %s" % (name, i, ", ".join(TIERS)))
        fields[key] = value
    if not fields:
        raise KBError("%s: the check block is empty" % name)
    return tuple((k, fields[k]) for k in CHECK_KEYS if k in fields)


RECIPES_DIR = Path(__file__).resolve().parent.parent / "recipes"
RECIPES_ENV = "AWB_RECIPES"
"""Where a write tier's recipe must exist: the folder `awb lab` reads (awb/tcp/lab.py, the same variable). The core
never imports the platform package, so the place is named here again."""


def _recipe_exists(recipe: str) -> bool:
    try:
        _read_text(Path(os.environ.get(RECIPES_ENV) or RECIPES_DIR) / ("%s.json" % recipe))
        return True
    except (OSError, UnicodeError, KBError):
        return False


def _read_test(line: str):
    """(call, path, op, value) of a read tier's test line, None when the line is not a test."""
    m = _READ_TEST_RE.match(line.strip())
    return (int(m.group("n") or 1), m.group("path"), m.group("op"), m.group("value").strip()) if m else None


def block_problems(check: Sequence[tuple[str, str]]) -> list[str]:
    """Why a check block cannot stand, as messages that name fields and never their values: the tier and the
    control are required; a read tier sends GET or HEAD calls; a write tier names a recipe of recipes/; a read or
    write tier says what confirms and what refutes; `needs` other than none means the tier decision or none. A read
    tier's test lines must be able to tell something: a line that tests `status` alone proves nothing (a call that
    does not answer 2xx is undecided before any test runs) and a confirms line that equals the control line has no
    control (review of 2026-10-16, finding R3). `region` and `expect` belong to a read tier only; with `expect` a
    status test of a call that names its status stands (a missing endpoint proven by its 404)."""
    b = dict(check)
    out: list[str] = ["check %s is longer than %d characters" % (k, MAX_LINE) for k, v in check if len(v) > MAX_LINE]
    for key, value in check:
        try:
            _one_line_field(value, "check " + key)
        except KBError as err:
            out.append(str(err))
    tier = b.get("tier")
    if tier is None:
        out.append("the check block has no tier (%s)" % ", ".join(TIERS))
    elif tier not in TIERS:
        out.append("tier must be one of: %s" % ", ".join(TIERS))
    if "control" not in b:
        out.append("the check block has no control: a check that cannot tell a confirm from a refute proves nothing")
    if "needs" not in b:
        out.append("the check block has no needs (none or what the host cannot give)")
    if "event" in b and not _valid_date(b["event"]):
        out.append("event is not an ISO date (YYYY-MM-DD)")
    needs = b.get("needs", "none")
    if needs != "none" and tier in ("read", "write"):
        out.append("a block whose needs is not none takes the tier decision or none, not %s" % tier)
    if tier == "decision" and needs == "none":
        out.append("a decision tier names what it needs")
    calls = b.get("calls")
    if tier in ("read", "write"):
        for key in ("calls", "confirms", "refutes"):
            if key not in b:
                out.append("a %s tier needs %s" % (tier, key))
    if tier == "none" and calls is not None:
        out.append("a none tier sends nothing and carries no calls")
    if calls is not None and tier == "read":
        parts = [c.strip() for c in calls.split(";")]
        if not all(_READ_CALL_RE.fullmatch(c) for c in parts):
            out.append("a read tier sends calls of the form GET service path, separated by ;")
    for key, rx, form in (("region", _REGION_RE, "a region such as eu-nl"),
                          ("expect", _EXPECT_RE, "4xx statuses, each with its call: 404 or 2:403, 2:404")):
        if key in b:
            if tier != "read":
                out.append("only a read tier carries %s" % key)
            elif not rx.fullmatch(b[key]):
                out.append("%s is not %s" % (key, form))
    if tier == "read":
        tests = {k: _read_test(b[k]) for k in ("confirms", "refutes", "control") if k in b}
        exp = expected(b["expect"]) if "expect" in b and _EXPECT_RE.fullmatch(b["expect"]) else {}
        for key, test in tests.items():
            if test is not None and test[1] == "status" and test[0] not in exp:
                out.append("the %s line of a read tier tests status alone: a call that does not answer 2xx is "
                           "undecided before any test, so the line proves nothing unless expect names a status of its call"
                           % key)
        if tests.get("confirms") is not None and tests["confirms"] == tests.get("control"):
            out.append("the confirms line equals the control line: a control that is the confirm cannot tell a "
                       "confirm from a refute")
    if calls is not None and tier in ("write", "decision"):
        m = _RECIPE_CALL_RE.fullmatch(calls)
        if not m:
            out.append("a %s tier names a recipe: calls is recipe NAME k=v ..." % tier)
        elif not _recipe_exists(m.group(1)):
            out.append("the recipe of calls is not a recipe of recipes/")
    return out


def load(where=None) -> list[Entry]:
    """Every entry of the knowledge base, sorted by id. A missing folder is an empty list. Only files named
    KB-XXXX.md are entries; a malformed one is a KBError (id and line number only)."""
    folder = root(where) / ENTRIES
    try:
        with _directory(folder) as fd:
            names = sorted(os.listdir(fd))
            out = []
            token = _PINNED.set({**_PINNED.get(), str(Path(os.path.abspath(folder))): fd})
            try:
                for name in names:
                    if _FILE_RE.fullmatch(name):
                        path = folder / name
                        try:
                            text = _read_text(path)
                        except (OSError, UnicodeError) as err:
                            raise KBError("%s cannot be read (%s)" % (name[:-3], type(err).__name__)) from None
                        out.append(parse(text, name[:-3], path))
            finally:
                _PINNED.reset(token)
    except FileNotFoundError:
        return []
    except OSError as err:
        raise KBError("the knowledge base cannot be read (%s)" % type(err).__name__) from None
    return out


def get(kb_id: str, where=None) -> Entry:
    """One entry by id."""
    if not isinstance(kb_id, str) or not ID_RE.fullmatch(kb_id):
        raise KBError("the argument is not a knowledge base id (KB-XXXX)")
    path = root(where) / ENTRIES / (kb_id + ".md")
    try:
        text = _read_text(path)
    except FileNotFoundError:
        gone = purged(where).get(kb_id)
        if gone:
            raise KBError("%s was purged on %s and is gone for good" % (kb_id, gone)) from None
        raise KBError("there is no entry %s" % kb_id) from None
    except (OSError, UnicodeDecodeError) as err:
        raise KBError("%s cannot be read (%s)" % (kb_id, type(err).__name__)) from None
    return parse(text, kb_id, path)


def purged_in(text: str) -> dict[str, str]:
    """{id: date} of the lines of a PURGED list; a line that does not start with an id and a date is skipped."""
    out: dict[str, str] = {}
    for line in text.splitlines():
        m = _PURGED_RE.match(line)
        if m:
            out.setdefault(m.group(1), m.group(2))
    return out


def purged(where=None) -> dict[str, str]:
    """{id: date} of the entries `awb kb purge` removed. No list, no id."""
    try:
        return purged_in(_read_text(root(where) / ENTRIES / PURGED))
    except FileNotFoundError:
        return {}
    except (OSError, UnicodeDecodeError) as err:
        raise KBError("the list of purged ids cannot be read (%s)" % type(err).__name__) from None


def _write_atomic(path: Path, text: str, *, overwrite: bool = True) -> None:
    if "\0" in str(path):
        raise KBError("the path contains a NUL character")
    with _directory(path.parent) as parent:
        try:
            st = os.stat(path.name, dir_fd=parent, follow_symlinks=False)
        except FileNotFoundError:
            st = None
        if st is not None:
            if not overwrite:
                raise KBError("the output file exists; give --force to replace it")
            if not stat.S_ISREG(st.st_mode):
                raise KBError("the output must be a regular file")
        safefile.write_atomic(path.name, text, dir_fd=parent, mode=0o640, chmod=True, overwrite=overwrite,
                              temp=lambda name: ".%s.%s.tmp" % (name, secrets.token_hex(12)))


@contextmanager
def _locked(folder: Path):
    """One writer at a time: an exclusive lock on the entries folder itself (no lock file in the repository)."""
    with _directory(folder, create=True) as parent:
        try:
            os.mkdir(ENTRIES, dir_fd=parent)
        except FileExistsError:
            pass
        fd = os.open(ENTRIES, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW, dir_fd=parent)
        try:
            fcntl.flock(fd, fcntl.LOCK_EX)
            token = _PINNED.set({**_PINNED.get(), str(Path(os.path.abspath(folder))): parent,
                                 str(Path(os.path.abspath(folder / ENTRIES))): fd})
            try:
                yield
            finally:
                _PINNED.reset(token)
        finally:
            os.close(fd)


def _new_id(folder: Path) -> str:
    with _directory(folder / ENTRIES) as fd:
        taken = set(os.listdir(fd))
    gone = purged(folder)
    for _ in range(1000):
        kb_id = "KB-" + "".join(secrets.choice(codes.ALPHABET) for _ in range(4))
        if kb_id + ".md" not in taken and kb_id not in gone:
            return kb_id
    raise KBError("could not find a free knowledge base id")


# --------------------------------------------------------------------------- the index


def _one_line(text: str, width: int = 120) -> str:
    s = " ".join(text.split())
    return s if len(s) <= width else s[: width - 3].rstrip() + "..."


def _cell(text: str) -> str:
    return text.replace("|", "\\|")


def render_index(entries: Sequence[Entry], today: date | None = None) -> str:
    today = today or date.today()
    rows = sorted((e for e in entries if not e.is_retired), key=lambda e: (e.scope, e.tags[0] if e.tags else "", e.id))
    out = [
        "# Knowledge base",
        "",
        "Generated by `awb kb` on %s. Do not edit: every `awb kb add` writes this file again." % today.isoformat(),
        "",
        "%s, one file per fact in %s/." % (_n(len(rows), "entry", "entries"), ENTRIES),
    ]
    gone = len(entries) - len(rows)
    if gone:
        out += ["", "%s retired and not listed; the files stay and `awb kb show` still prints them."
                % _n(gone, "entry", "entries")]
    out += [
        "",
        "| id | scope | tags | grade | checked | expires | statement |",
        "|----|-------|------|-------|---------|---------|-----------|",
    ]
    for e in rows:
        out.append("| [%s](%s/%s.md) | %s | %s | %s | %s | %s | %s |" % (
            e.id, ENTRIES, e.id, e.scope, ", ".join(e.tags), e.grade, e.checked, e.expires,
            _cell(_one_line(e.statement, 100))))
    return "\n".join(out) + "\n"


def write_index(where=None, entries: Sequence[Entry] | None = None, today: date | None = None,
                *, register_path: Path | None = None) -> Path:
    """Write INDEX.md from the entries (all of them when not given). Returns its path.

    Reading and writing go under one lock when the entries are not given: a retire that lands between the two
    would otherwise be overwritten and the generated index would keep offering a withdrawn fact as current. A
    caller that already holds the lock hands over its entries, so it never asks for the lock a second time.
    """
    folder = root(where)
    if entries is not None:
        return _index_file(folder, entries, today, register_path)
    with _locked(folder):
        return _index_file(folder, load(folder), today, register_path)


def _index_file(folder: Path, entries: Sequence[Entry], today: date | None,
                register_path: Path | None = None) -> Path:
    shown, _ = screen(entries, register_path)
    path = folder / INDEX
    with _directory(folder, create=True):
        _write_atomic(path, render_index(shown, today))
    return path


# --------------------------------------------------------------------------- add


def _checked(value, today: date) -> str:
    if value is None or value == "":
        return today.isoformat()
    if isinstance(value, date):
        value = value.isoformat()
    if not isinstance(value, str) or not _valid_date(value):
        raise KBError("checked must be an ISO date (YYYY-MM-DD)")
    if date.fromisoformat(value) > today:
        raise KBError("checked must not be in the future")
    return value


def _one_line_field(value, label: str) -> str:
    if not isinstance(value, str):
        raise KBError("%s must be text" % label)
    value = value.strip()
    if not value:
        raise KBError("%s is empty" % label)
    if len(value) > MAX_LINE:
        raise KBError("%s is longer than %d characters" % (label, MAX_LINE))
    if any(unicodedata.category(c) in ("Cc", "Cf", "Zl", "Zp") for c in value):
        raise KBError("%s must be one line without control or invisible characters" % label)
    return value


def _clean_statement(statement) -> str:
    if not isinstance(statement, str):
        raise KBError("the statement must be text")
    statement = statement.replace("\r\n", "\n").replace("\r", "\n").strip()
    if not statement:
        raise KBError("the statement is empty")
    if len(statement) > MAX_STATEMENT:
        raise KBError("the statement is longer than %d characters" % MAX_STATEMENT)
    if any(unicodedata.category(c) in ("Cc", "Cf", "Zl", "Zp") and c not in "\n\t" for c in statement):
        raise KBError("the statement carries control or invisible characters")
    if any(line.strip() in (SEPARATOR, CHECK_SEPARATOR) for line in statement.split("\n")):
        raise KBError("the statement must not carry a line --- or --- check")
    return statement


def _negative_problems(statement: str, tried: Sequence[str], hint: str) -> list[str]:
    """Why a negative statement is not backed: it needs MIN_TRIED different tried texts. `hint` names where
    they come from, the option of `add` or the entry an amendment keeps."""
    distinct = len({" ".join(t.lower().split()) for t in tried})
    if is_negative(statement) and distinct < MIN_TRIED:
        return ["the statement is negative and needs %d different %s (what was done to prove it), %d given"
                % (MIN_TRIED, hint, distinct)]
    return []


def _near(statement: str, entries: Iterable[Entry], scope: str, skip_id: str | None = None):
    """The most similar entries of the same scope. A retired entry is left out, so a withdrawn wrong fact does
    not block the corrected one, and so is `skip_id`, so an amendment is not a duplicate of itself."""
    return similar(statement, [e for e in entries
                               if e.scope == scope and not e.is_retired and e.id != skip_id])


def _duplicate_problems(near: Sequence[tuple[float, Entry]], force_new: bool) -> list[str]:
    over = [s for s, _ in near if s > SIMILAR_LIMIT]
    if not over or force_new:
        return []
    return ["the statement is too similar to %s (word overlap above %.1f); "
            "use --force-new when it is a different fact"
            % (_n(len(over), "existing entry", "existing entries"), SIMILAR_LIMIT)]


def _pick(entries: Sequence[Entry], kb_id: str) -> Entry:
    for e in entries:
        if e.id == kb_id:
            return e
    raise KBError("there is no entry %s" % kb_id)


def _clean_tags(tags) -> tuple[list[str], list[str]]:
    """(tags, refusals). Tags are lower case, comma lists split, duplicates dropped, unknown tags refused."""
    if isinstance(tags, str):
        tags = [tags]
    given: list[str] = []
    for t in tags:
        if not isinstance(t, str):
            raise KBError("tags must be text")
        given.extend(p.strip().lower() for p in t.split(",") if p.strip())
    given = list(dict.fromkeys(given))
    if not given:
        raise KBError("give at least one --tag from rules/tags.txt")
    known = set(known_tags())
    refusals = []
    for i, t in enumerate(given, start=1):
        if t in known:
            continue
        # UX review 2026-12-18: name the nearest known tags (words of rules/tags.txt only, never the given text)
        near = difflib.get_close_matches(t, sorted(known), n=3, cutoff=0.6)
        refusals.append("tag %d is not in rules/tags.txt%s" % (i, "; the nearest: %s" % ", ".join(near) if near else
                                                                "; rules/tags.txt lists them"))
    return given, refusals


def add(statement: str, *, scope: str, tags: Sequence[str], grade: str, cls: str, source: str,
        tried: Sequence[str] = (), checked: str | date | None = None, force_new: bool = False,
        where=None, register_path: Path | None = None, today: date | None = None) -> Entry:
    """Check a fact and write it as a new entry, then write INDEX.md again. Raises Refused (with the reasons
    and the most similar entries) or KBError. Nothing is written unless every check passed."""
    today = today or date.today()
    if scope not in SCOPES:
        raise KBError("scope must be one of: %s" % ", ".join(SCOPES))
    holds = folder_scope(where)
    if holds and scope != holds:
        raise KBError("this knowledge base holds %s facts only; a fact of scope %s belongs to the %s knowledge base"
                      % (holds, scope, scope))
    if grade not in GRADES:
        raise KBError("grade must be one of: %s" % ", ".join(GRADES))
    if cls not in CLASSES:
        raise KBError("class must be one of: %s" % ", ".join(CLASSES))
    checked = _checked(checked, today)
    statement = _clean_statement(statement)
    source = _one_line_field(source, "the source")
    if isinstance(tried, str):
        tried = [tried]
    tried = [_one_line_field(t, "tried %d" % i) for i, t in enumerate(tried, start=1)]
    for i, t in enumerate(tried, start=1):
        if ";" in t:
            raise KBError("tried %d must not carry a semicolon (it separates the tried texts)" % i)
    tag_list, reasons = _clean_tags(tags)

    reg = register_of(register_path)
    reasons += text_problems("the statement", statement, reg)
    reasons += text_problems("the source", source, reg, language=False)
    for i, t in enumerate(tried, start=1):
        reasons += text_problems("tried %d" % i, t, reg)
    reasons += _negative_problems(statement, tried, "--tried")
    if scope == "tcp":
        reasons += bsi_problems(statement, source, tried, tags=tags)
        reasons += resource_name_problems(statement, source, tried)
    reasons += customer_id_problems(statement, source, tried)

    folder = root(where)

    def judge(entries: list[Entry]) -> tuple[list[tuple[float, Entry]], list[str]]:
        near = _near(statement, entries, scope)
        return near, reasons + _duplicate_problems(near, force_new)

    if reasons:   # refused already: nothing is created, not even the folder
        near, out = judge(load(folder))
        raise Refused(out, near)
    with _locked(folder):
        entries = load(folder)
        near, out = judge(entries)
        if out:
            raise Refused(out, near)
        kb_id = _new_id(folder)
        path = folder / ENTRIES / (kb_id + ".md")
        entry = Entry(id=kb_id, scope=scope, tags=tuple(tag_list), grade=grade, checked=checked, cls=cls,
                      expires=expiry(checked, cls, tag_list, statement, grade, tuple(tried)), source=source, tried=tuple(tried),
                      statement=statement,
                      path=path)
        _store(folder, entries + [entry], entry, today, reg, previous=None)
    return entry


# --------------------------------------------------------------------------- amend and retire


def _save(folder: Path, entries: Sequence[Entry], entry: Entry, today: date,
          register_path: Path | None = None) -> Entry:
    """Write one changed entry and INDEX.md again. Called under `_locked(folder)`."""
    path = folder / ENTRIES / (entry.id + ".md")
    previous = _read_text(path)
    _store(folder, [entry if e.id == entry.id else e for e in entries], entry, today, register_path,
           previous=previous)
    return entry


def _store(folder: Path, entries: Sequence[Entry], entry: Entry, today: date,
           register_path: Path | None, *, previous: str | None) -> None:
    """Keep a failed index publication from leaving a partly applied mutation, under the writer lock."""
    path = folder / ENTRIES / (entry.id + ".md")
    _write_atomic(path, render(entry), overwrite=previous is not None)
    try:
        write_index(folder, entries, today, register_path=register_path)
    except BaseException:
        if previous is None:
            with _directory(path.parent) as parent:
                os.unlink(path.name, dir_fd=parent)
        else:
            _write_atomic(path, previous)
        raise


def amend(kb_id: str, statement: str, *, checked: str | date | None = None, force_new: bool = False,
          tried: Sequence[str] | None = None, source: str | None = None, where=None,
          register_path: Path | None = None, today: date | None = None) -> Entry:
    """Correct the statement of an entry, keeping its id, its scope, its tags, its grade, its class, its source
    and its tried texts. `source` replaces the source in the same step, for a fact whose old source may no longer
    stand (a BSI page): neither amend nor recheck could take it out alone, each one checks the half it keeps; the
    grade stays, so the new source must carry what the grade says. The new statement goes through every check of
    `add`, a negative against the tried texts the entry already carries, or against `tried` when given: those
    replace the old ones, because they prove the corrected statement. `checked` moves only when a date is given, because an amendment corrects the wording and
    is not a fresh check of the fact; an empty one is refused, never read as today; `expires` follows it. Raises
    Refused or KBError. Nothing is written unless every check passed."""
    today = today or date.today()
    folder = root(where)
    get(kb_id, folder)   # the id, the file and its form, before anything is locked or written
    statement = _clean_statement(statement)
    new_tried: list[str] | None = None
    if tried is not None:
        new_tried = [_one_line_field(t, "tried %d" % i) for i, t in enumerate([tried] if isinstance(tried, str)
                                                                                else tried, start=1)]
        for i, t in enumerate(new_tried, start=1):
            if ";" in t:
                raise KBError("tried %d must not carry a semicolon (it separates the tried texts)" % i)
    if checked is not None and not str(checked).strip():
        # a shell variable that did not expand arrives here as "", and `_checked` reads that as today: the fact
        # would leave `awb kb expired` with a full class of freshness nobody checked. It fails loudly instead.
        raise KBError("checked is empty; leave it out to keep the date of the entry")
    when = None if checked is None else _checked(checked, today)
    if source is not None:
        source = _one_line_field(source, "the source")
    reg = register_of(register_path)
    problems = text_problems("the statement", statement, reg)
    if source is not None:
        problems += text_problems("the source", source, reg, language=False)
    for i, t in enumerate(new_tried or [], start=1):
        problems += text_problems("tried %d" % i, t, reg)
    # the rest of the checks read the entry, so they run under the lock and on what is on disk now
    with _locked(folder):
        entries = load(folder)
        old = _pick(entries, kb_id)
        near = _near(statement, entries, old.scope, skip_id=kb_id)
        reasons: list[str] = []
        if old.is_retired:
            reasons.append("%s is retired (retired %s); add the corrected fact as a new entry"
                           % (kb_id, old.retired))
        reasons += problems
        if new_tried is None:
            reasons += _negative_problems(statement, old.tried, "tried texts of the entry")
        else:
            reasons += _negative_problems(statement, new_tried, "--tried")
        if old.scope == "tcp":
            reasons += bsi_problems(statement, old.source if source is None else source,
                                    old.tried if new_tried is None else new_tried, tags=old.tags)
            reasons += resource_name_problems(statement, old.source if source is None else source,
                                              old.tried if new_tried is None else new_tried)
        reasons += customer_id_problems(statement, old.source if source is None else source,
                                        old.tried if new_tried is None else new_tried)
        if statement != old.statement:
            # a new source, tried text or check date with the statement as it stands is no new wording: the entry
            # passed the similarity check when it was written (facts audit of 2026-12-22, KB-6RL5)
            reasons += _duplicate_problems(near, force_new)
        if reasons:
            raise Refused(reasons, near)
        at = when or old.checked
        return _save(folder, entries, _replace(old, statement=statement, checked=at,
                                               source=old.source if source is None else source,
                                               tried=old.tried if new_tried is None else tuple(new_tried),
                                               expires=expiry(at, old.cls, old.tags, statement, old.grade,
                                                              old.tried if new_tried is None else tuple(new_tried))),
                     today, reg)


def _proved_field(proved: str | None) -> str | None:
    if proved is None:
        return None
    proved = _one_line_field(proved, "the proved text")
    if any(line.strip() in (SEPARATOR, CHECK_SEPARATOR) for line in proved.split("\n")):
        raise KBError("the proved text must not carry a line --- or --- check")
    return proved


def _noted(statement: str, when: str, proved: str | None) -> str:
    """The statement a recheck or a renewal writes: as it stands, or with the note of the new check."""
    if proved is None:
        return statement
    noted = with_check_note(statement, when, proved)
    if len(noted) > MAX_STATEMENT:
        raise KBError("the statement with the proved text is longer than %d characters; write the statement of "
                      "today with awb kb amend --checked" % MAX_STATEMENT)
    return noted


def recheck(kb_id: str, *, grade: str, source: str, tried: Sequence[str] = (), checked: str | date | None = None,
            proved: str | None = None, where=None, register_path: Path | None = None,
            today: date | None = None) -> Entry:
    """Record a fresh check of an entry whose statement still holds. The statement, scope, tags and class stay;
    the grade, the source and the check date become those of the new check, `expires` follows. A negative needs
    two tried texts of the new check, because the old ones proved it on another day. `checked` defaults to today:
    a recheck is a check. A statement whose own newest date is more than STALE_DAYS older than the new check is
    refused without `proved` (`stale_date`: the new date would stand over a reading nobody made again); `proved`, one
    sentence on what the new check read, is added to the statement as "Checked again on DATE: ..." (`with_check_note`)
    and goes through the text checks of a statement. Raises Refused or KBError. Nothing is written unless every
    check passed."""
    today = today or date.today()
    folder = root(where)
    get(kb_id, folder)
    if grade not in GRADES:
        raise KBError("grade must be one of: %s" % ", ".join(GRADES))
    if checked is not None and not str(checked).strip():
        raise KBError("checked is empty; leave it out for today")
    when = _checked(checked, today)
    source = _one_line_field(source, "the source")
    if isinstance(tried, str):
        tried = [tried]
    tried = [_one_line_field(t, "tried %d" % i) for i, t in enumerate(tried, start=1)]
    for i, t in enumerate(tried, start=1):
        if ";" in t:
            raise KBError("tried %d must not carry a semicolon (it separates the tried texts)" % i)
    proved = _proved_field(proved)
    reg = register_of(register_path)
    problems = text_problems("the source", source, reg, language=False)
    for i, t in enumerate(tried, start=1):
        problems += text_problems("tried %d" % i, t, reg)
    if proved is not None:
        problems += text_problems("the proved text", proved, reg)
    with _locked(folder):
        entries = load(folder)
        old = _pick(entries, kb_id)
        reasons: list[str] = []
        if old.is_retired:
            reasons.append("%s is retired (retired %s); add the fact again as a new entry" % (kb_id, old.retired))
        reasons += problems
        reasons += _negative_problems(old.statement, tried, "--tried of the new check")
        if proved is None:
            reasons += _stale_problems(old.statement, when)
        statement = _noted(old.statement, when, proved)
        if old.scope == "tcp":
            reasons += bsi_problems(statement, source, tried if tried else old.tried, tags=old.tags)
            if proved is not None:
                reasons += resource_name_problems(statement, source, tried if tried else old.tried)
        reasons += customer_id_problems(statement, source, tried if tried else old.tried)
        if reasons:
            raise Refused(reasons)
        return _save(folder, entries, _replace(old, grade=grade, source=source, statement=statement,
                                               tried=tuple(tried) if tried else old.tried, checked=when,
                                               expires=expiry(when, old.cls, old.tags, statement, grade,
                                                              tuple(tried) if tried else old.tried)),
                     today, reg)


def retire(kb_id: str, why: str, *, where=None, register_path: Path | None = None,
           today: date | None = None) -> Entry:
    """Withdraw an entry: the file, its history and its id stay, the readers stop offering it. The reason goes
    through the same text checks as a statement, so a withdrawal cannot smuggle in a name, a code or a path.
    Raises Refused or KBError."""
    today = today or date.today()
    folder = root(where)
    get(kb_id, folder)
    why = _one_line_field(why, "the reason")
    reg = register_of(register_path)
    problems = text_problems("the reason", why, reg)
    with _locked(folder):
        entries = load(folder)
        old = _pick(entries, kb_id)
        reasons: list[str] = []
        if old.is_retired:
            reasons.append("%s is retired already (retired %s)" % (kb_id, old.retired))
        reasons += problems
        if reasons:
            raise Refused(reasons)
        return _save(folder, entries, _replace(old, retired=today.isoformat(), why=why), today, reg)


def _kb_git(folder: Path, *args: str) -> subprocess.CompletedProcess:
    try:
        return subprocess.run(["git", "-C", str(folder), *args], capture_output=True, text=True, check=False,
                              timeout=120)
    except (OSError, subprocess.SubprocessError) as err:
        raise KBError("git cannot be run (%s)" % type(err).__name__) from None


def purge(ids: Sequence[str], owner_word: str, *, where=None, register_path: Path | None = None,
          today: date | None = None, now: datetime | None = None) -> list[str]:
    """Remove retired entries of another scope than tcp for good (the owner's word of 2026-11-26: no HCS, HCI or
    HCE knowledge on the TCP side). Every id must be an entry that is retired and does not have scope tcp, or
    nothing is removed. The ids go into entries/PURGED with the date and the owner's word, the files are deleted,
    INDEX.md is written again and the knowledge base repository gets one commit of exactly these paths. When the
    commit fails (the pre-commit check, git) the files are back as they were. Returns the ids purged.
    Raises Refused or KBError."""
    from awb import ownerword

    today = today or date.today()
    now = now or datetime.now(timezone.utc)
    folder = root(where)
    wanted = list(dict.fromkeys(i.strip() if isinstance(i, str) else i for i in ids))
    reasons: list[str] = []
    if not wanted:
        raise Refused(["give at least one entry id"])
    for kb_id in wanted:
        if not isinstance(kb_id, str) or not ID_RE.fullmatch(kb_id):
            reasons.append("the argument is not a knowledge base id (KB-XXXX)")
    try:
        stamp = ownerword.stamp(owner_word, now)
    except ownerword.WordError as err:
        reasons.append(str(err))
    if reasons:
        raise Refused(reasons)
    reg = register_of(register_path)
    with _locked(folder):
        entries = load(folder)
        by_id = {e.id: e for e in entries}
        for kb_id in wanted:
            e = by_id.get(kb_id)
            if e is None:
                reasons.append("there is no entry %s" % kb_id)
            elif not e.is_retired:
                reasons.append("%s is not retired; only a retired entry is purged, an active one is withdrawn "
                               "with awb kb retire" % kb_id)
            elif e.scope == "tcp":
                reasons.append("%s has scope tcp; only an entry of another scope (hcs, hci, hce) is purged" % kb_id)
        if reasons:
            raise Refused(reasons)
        top = _kb_git(folder, "rev-parse", "--show-toplevel")
        if top.returncode != 0:
            raise Refused(["the knowledge base is not a git repository, so the purge cannot be committed"])
        names = [ENTRIES + "/" + kb_id + ".md" for kb_id in wanted]
        tracked = _kb_git(folder, "ls-files", "--error-unmatch", "--", *names)
        if tracked.returncode != 0:
            raise Refused(["an entry to purge is not committed in the knowledge base yet; nothing was removed"])
        listed = _kb_git(folder, "ls-files", "--", INDEX).stdout.strip() != ""
        paths = names + [ENTRIES + "/" + PURGED] + ([INDEX] if listed else [])

        list_path = folder / ENTRIES / PURGED
        try:
            before = _read_text(list_path)
        except FileNotFoundError:
            before = None
        texts = {e.id: _read_text(folder / ENTRIES / (e.id + ".md")) for e in entries if e.id in wanted}
        try:
            index_before = _read_text(folder / INDEX)
        except FileNotFoundError:
            index_before = None
        added = "".join("%s %s %s\n" % (kb_id, today.isoformat(), stamp) for kb_id in wanted)

        def restore() -> None:
            for kb_id, text in texts.items():
                _write_atomic(folder / ENTRIES / (kb_id + ".md"), text)
            with _directory(list_path.parent) as parent:
                if before is None:
                    try:
                        os.unlink(PURGED, dir_fd=parent)
                    except FileNotFoundError:
                        pass
                else:
                    _write_atomic(list_path, before)
                if index_before is not None:
                    _write_atomic(folder / INDEX, index_before)

        try:
            _write_atomic(list_path, (before or "") + ("" if not before or before.endswith("\n") else "\n") + added)
            with _directory(list_path.parent) as parent:
                for kb_id in wanted:
                    os.unlink(kb_id + ".md", dir_fd=parent)
            _index_file(folder, [e for e in entries if e.id not in wanted], today, reg)
            for step in (("add", "--", *[p for p in paths if p not in names]),
                         ("commit", "-q", "-m", "kb purge: %s removed for good" % ", ".join(wanted), "--", *paths)):
                done = _kb_git(folder, *step)
                if done.returncode != 0:
                    detail = " ".join((done.stderr or done.stdout).split())[-300:]
                    raise KBError("git %s refused the purge%s" % (step[0], ": " + detail if detail else ""))
        except BaseException:
            _kb_git(folder, "reset", "-q", "--", *paths)
            restore()
            raise
    return wanted


def _joined(first: Sequence[str], second: Sequence[str]) -> tuple[str, ...]:
    """The items of both, each once (compared without case and extra spaces), the first ones first."""
    seen: set[str] = set()
    out: list[str] = []
    for item in [*first, *second]:
        key = " ".join(item.lower().split())
        if key not in seen:
            seen.add(key)
            out.append(item)
    return tuple(out)


def merge(keep_id: str, drop_id: str, *, why: str | None = None, source: str | None = None, where=None,
          register_path: Path | None = None, today: date | None = None) -> tuple[Entry, Entry]:
    """Merge a duplicate into the entry that stays: DROP is retired with the reason `merged into KEEP` (and `why`
    when given), KEEP takes the sources, the tags and the tried texts of both, its statement, grade, class and
    check date stay and `expires` follows (`expiry`): the tried texts taken over give the fact the days of its
    class. The joined source is one line: when both sources do not fit in MAX_LINE, `source` gives the
    line that replaces them. The checks of `amend`: both entries stand and are of one scope, every new text (the
    reason, the joined source, a tried text taken over) goes through the text checks of `add`, the tags must be
    known. Returns (KEEP, DROP) as written. Raises Refused or KBError. Nothing is written unless every check
    passed; both files and INDEX.md are written under one lock and put back when one write fails."""
    today = today or date.today()
    folder = root(where)
    if keep_id == drop_id:
        raise KBError("an entry cannot be merged into itself")
    get(keep_id, folder)
    get(drop_id, folder)
    if why is not None:
        why = _one_line_field(why, "the reason")
    if source is not None:
        source = _one_line_field(source, "the source")
    reg = register_of(register_path)
    problems = text_problems("the reason", why, reg) if why is not None else []
    with _locked(folder):
        entries = load(folder)
        keep, drop = _pick(entries, keep_id), _pick(entries, drop_id)
        reasons: list[str] = []
        for e in (keep, drop):
            if e.is_retired:
                reasons.append("%s is retired (retired %s); merge only entries that stand" % (e.id, e.retired))
        if keep.scope != drop.scope:
            reasons.append("%s is of scope %s and %s of scope %s; merge only entries of one scope"
                           % (keep.id, keep.scope, drop.id, drop.scope))
        reasons += problems
        joined = source
        if joined is None:
            joined = "; ".join(_joined([keep.source], [drop.source]))
            if len(joined) > MAX_LINE:
                reasons.append("the two sources joined are longer than %d characters; give --source with one line "
                               "that names both" % MAX_LINE)
        reasons += text_problems("the source", joined, reg, language=False)
        tried = _joined(keep.tried, drop.tried)
        if keep.scope == "tcp":
            reasons += bsi_problems(keep.statement, joined, tried, tags=keep.tags)
        reasons += customer_id_problems(keep.statement, joined, tried)
        for i, t in enumerate(tried[len(keep.tried):], start=1):
            reasons += text_problems("tried %d of %s" % (i, drop.id), t, reg)
        tags = _joined(keep.tags, drop.tags)
        try:
            reasons += _clean_tags(list(tags))[1]
        except KBError as err:
            reasons.append(str(err))
        if reasons:
            raise Refused(reasons)
        reason = "merged into %s" % keep.id + (": %s" % why if why else "")
        if len(reason) > MAX_LINE:
            raise Refused(["the reason is longer than %d characters with the words merged into %s"
                           % (MAX_LINE, keep.id)])
        new_keep = _replace(keep, source=joined, tags=tags, tried=tried,
                            expires=expiry(keep.checked, keep.cls, tags, keep.statement, keep.grade, tried))
        new_drop = _replace(drop, retired=today.isoformat(), why=reason)
        paths = [folder / ENTRIES / (e.id + ".md") for e in (new_keep, new_drop)]
        previous = [_read_text(p) for p in paths]
        written: list[tuple[Path, str]] = []
        try:
            for path, e, old in zip(paths, (new_keep, new_drop), previous):
                _write_atomic(path, render(e))
                written.append((path, old))
            write_index(folder, [new_keep if e.id == keep.id else new_drop if e.id == drop.id else e
                                 for e in entries], today, register_path=reg)
        except BaseException:
            for path, old in written:
                _write_atomic(path, old)
            raise
        return new_keep, new_drop


def renew(kb_id: str, *, source: str, checked: str | date | None = None, proved: str | None = None, where=None,
          register_path: Path | None = None, today: date | None = None) -> Entry:
    """Record that an expired (or any standing) entry still holds, seen again at `source`, a web address: the check
    date becomes `checked` (today by default) and the source becomes `source`; the statement, grade, class, tags and
    tried texts stay. A `recheck` without a new grade, for a project that read the fact again where it stands. The
    checks of `amend`: the entry stands, the source goes through the text checks of `add`, a negative keeps the
    tried texts it carries. A statement with a stale date needs `proved`, as in `recheck`. Raises Refused or KBError.
    Nothing is written unless every check passed."""
    today = today or date.today()
    folder = root(where)
    get(kb_id, folder)
    if checked is not None and not str(checked).strip():
        raise KBError("checked is empty; leave it out for today")
    when = _checked(checked, today)
    source = _one_line_field(source, "the source")
    if not re.match(r"https?://\S", source):
        raise KBError("the source of a renewal is the web address where the fact was read again (http or https)")
    proved = _proved_field(proved)
    reg = register_of(register_path)
    problems = text_problems("the source", source, reg, language=False)
    if proved is not None:
        problems += text_problems("the proved text", proved, reg)
    with _locked(folder):
        entries = load(folder)
        old = _pick(entries, kb_id)
        reasons: list[str] = []
        if old.is_retired:
            reasons.append("%s is retired (retired %s); add the fact again as a new entry" % (kb_id, old.retired))
        reasons += problems
        reasons += _negative_problems(old.statement, old.tried, "tried texts of the entry")
        if proved is None:
            reasons += _stale_problems(old.statement, when)
        statement = _noted(old.statement, when, proved)
        if old.scope == "tcp":
            reasons += bsi_problems(statement, source, old.tried, tags=old.tags)
            if proved is not None:
                reasons += resource_name_problems(statement, source, old.tried)
        reasons += customer_id_problems(statement, source, old.tried)
        if reasons:
            raise Refused(reasons)
        return _save(folder, entries, _replace(old, source=source, checked=when, statement=statement,
                                               expires=expiry(when, old.cls, old.tags, statement, old.grade,
                                                              old.tried)),
                     today, reg)


def reclass(kb_id: str, cls: str, *, where=None, register_path: Path | None = None,
            today: date | None = None) -> Entry:
    """Give a standing entry another class: the statement, the grade, the source and the check date stay, `expires`
    follows the new class from the check date the entry has (`expiry`). So a fact that ages by itself and moves to
    availability is due as soon as its check is older than the days of that class, and one that moves to stable
    or api loses its timer only when `untimed` says so. Nothing else is checked: no text changes. Raises Refused
    (retired, or the class it has already) or KBError."""
    today = today or date.today()
    folder = root(where)
    get(kb_id, folder)
    if cls not in CLASSES:
        raise KBError("class must be one of: %s" % ", ".join(CLASSES))
    reg = register_of(register_path)
    with _locked(folder):
        entries = load(folder)
        old = _pick(entries, kb_id)
        if old.is_retired:
            raise Refused(["%s is retired (retired %s)" % (kb_id, old.retired)])
        if old.cls == cls:
            raise Refused(["%s has the class %s already" % (kb_id, cls)])
        return _save(folder, entries, _replace(old, cls=cls, expires=expiry(old.checked, cls, old.tags, old.statement,
                                                                             old.grade, old.tried)), today, reg)


def retag(kb_id: str, *, add: Sequence[str] = (), remove: Sequence[str] = (), where=None,
          register_path: Path | None = None, today: date | None = None) -> Entry:
    """Add tags to a standing entry and take tags from it: a new tag is one of rules/tags.txt, a tag to remove is
    one the entry carries, and at least one tag stays. `expires` follows, because a tag can make a fact short-lived
    (SHORT_TAGS). A fact of the scope tcp must not come to name the BSI by a tag. Raises Refused or KBError."""
    today = today or date.today()
    folder = root(where)
    get(kb_id, folder)
    more, reasons = _clean_tags(list(add)) if add else ([], [])
    less = list(dict.fromkeys(p.strip().lower() for t in remove for p in t.split(",") if p.strip()))
    if not more and not less:
        raise KBError("give at least one --add or --remove")
    reg = register_of(register_path)
    with _locked(folder):
        entries = load(folder)
        old = _pick(entries, kb_id)
        if old.is_retired:
            reasons.append("%s is retired (retired %s)" % (kb_id, old.retired))
        for i, t in enumerate(less, start=1):
            if t not in old.tags:
                reasons.append("the entry does not carry the tag to remove %d" % i)
        tags = tuple(t for t in old.tags if t not in less) + tuple(t for t in more if t not in old.tags)
        if not tags:
            reasons.append("an entry keeps at least one tag")
        elif tags == old.tags:
            reasons.append("%s carries these tags already" % kb_id)
        if old.scope == "tcp" and not reasons:
            reasons += bsi_problems(old.statement, old.source, old.tried, tags=tags)
        if reasons:
            raise Refused(reasons)
        return _save(folder, entries, _replace(old, tags=tags, expires=expiry(old.checked, old.cls, tags,
                                                                              old.statement, old.grade, old.tried)),
                     today, reg)


def conflict(first_id: str, second_id: str, kind: str | None = None, *, clear: bool = False, where=None,
             register_path: Path | None = None, today: date | None = None) -> tuple[Entry, Entry]:
    """Link two facts that say different things, on both entries: each names the other with `kind` (one of
    CONFLICT_KINDS) and today's date. With `clear` the link goes from both, also when only one of them still carried
    it. Both entries stand and are of one scope; a link that is there already is refused (clear it first, then set
    another kind) and so is a clear of facts that are not linked. Returns both entries as written. Raises Refused or
    KBError. Both files and INDEX.md are written under one lock and put back when one write fails."""
    today = today or date.today()
    folder = root(where)
    first_id, second_id = first_id.strip().upper(), second_id.strip().upper()
    if first_id == second_id:
        raise KBError("a fact cannot conflict with itself")
    if clear == (kind is not None):
        raise KBError("give a kind (%s) to set the link or clear it" % ", ".join(CONFLICT_KINDS))
    if kind is not None and kind not in CONFLICT_KINDS:
        raise KBError("the kind is one of %s" % ", ".join(CONFLICT_KINDS))
    get(first_id, folder)
    get(second_id, folder)
    reg = register_of(register_path)
    with _locked(folder):
        entries = load(folder)
        a, b = _pick(entries, first_id), _pick(entries, second_id)
        linked = [c for c in a.conflicts if c[0] == b.id] + [c for c in b.conflicts if c[0] == a.id]
        reasons: list[str] = []
        if clear:
            if not linked:
                reasons.append("%s and %s are not linked as conflicting" % (a.id, b.id))
        else:
            for e in (a, b):
                if e.is_retired:
                    reasons.append("%s is retired (retired %s); link only entries that stand" % (e.id, e.retired))
            if a.scope != b.scope:
                reasons.append("%s is of scope %s and %s of scope %s; link only entries of one scope"
                               % (a.id, a.scope, b.id, b.scope))
            if linked:
                reasons.append("%s and %s are linked already (%s since %s); clear the link first to set another kind"
                               % (a.id, b.id, linked[0][1], linked[0][2]))
        if reasons:
            raise Refused(reasons)

        def relinked(e: Entry, other: str) -> Entry:
            kept = [c for c in e.conflicts if c[0] != other]
            if not clear:
                kept.append((other, kind, today.isoformat()))
            return _replace(e, conflicts=tuple(sorted(kept)))

        new_a, new_b = relinked(a, b.id), relinked(b, a.id)
        paths = [folder / ENTRIES / (e.id + ".md") for e in (new_a, new_b)]
        previous = [_read_text(path) for path in paths]
        written: list[tuple[Path, str]] = []
        try:
            for path, e, old in zip(paths, (new_a, new_b), previous):
                _write_atomic(path, render(e))
                written.append((path, old))
            write_index(folder, [new_a if e.id == a.id else new_b if e.id == b.id else e for e in entries], today,
                        register_path=reg)
        except BaseException:
            for path, old in written:
                _write_atomic(path, old)
            raise
        return new_a, new_b


def merged_target(kb_id: str, where=None) -> list[str]:
    """The ids from `kb_id` along its merges to the entry that stands: [kb_id] when it was not merged, empty when
    there is no such entry. Follows at most MERGE_CHAIN merges and stops at a loop."""
    chain: list[str] = []
    current = kb_id
    while current and current not in chain and len(chain) <= MERGE_CHAIN:
        try:
            e = get(current, where)
        except KBError:
            return chain
        chain.append(current)
        current = e.merged_into
    return chain


# --------------------------------------------------------------------------- the check block


def _block_text_problems(check: Sequence[tuple[str, str]], register_path: Path) -> list[str]:
    """The text checks of `add` over the values of a check block; the calls, the event, the region and the expected
    statuses are not prose, so they skip the language check, and a path in the calls or a test line is no web
    address (text_problems, paths)."""
    out: list[str] = []
    for key, value in check:
        if key == "tier":
            continue
        out += text_problems("check %s" % key, value, register_path,
                             language=key not in ("calls", "event", "region", "expect"),
                             paths=key in ("calls", "confirms", "refutes", "control"))
    return out


def how(kb_id: str, text: str, *, where=None, register_path: Path | None = None,
        today: date | None = None) -> Entry:
    """Write or replace the check block of an entry from its `key: value` lines. The block goes through
    `block_problems` and the text checks of `add` (English, no name, no code, no price, no secret); header and
    statement stay as they are, `checked` does not move: a block says how to check, it is not a check. Raises
    Refused or KBError. Nothing is written unless every check passed."""
    today = today or date.today()
    folder = root(where)
    get(kb_id, folder)
    if not isinstance(text, str) or len(text) > MAX_FILE_BYTES:
        raise KBError("the check block must be bounded text")
    lines = text.replace("\r\n", "\n").replace("\r", "\n").split("\n")
    if lines and lines[0].strip() == CHECK_SEPARATOR:
        lines = lines[1:]
    for i, line in enumerate(lines, start=1):
        if any(unicodedata.category(c) in ("Cc", "Cf", "Zl", "Zp") and c != "\t" for c in line):
            raise KBError("check line %d carries control or invisible characters" % i)
    check = parse_block(lines, "the check block")
    reg = register_of(register_path)
    problems = block_problems(check) + _block_text_problems(check, reg)
    with _locked(folder):
        entries = load(folder)
        old = _pick(entries, kb_id)
        reasons: list[str] = []
        if old.is_retired:
            reasons.append("%s is retired (retired %s); a retired entry is not checked again" % (kb_id, old.retired))
        reasons += problems
        if reasons:
            raise Refused(reasons)
        return _save(folder, entries, _replace(old, check=check), today, reg)


# --------------------------------------------------------------------------- reading


# --------------------------------------------------------------------------- verify: the checks of add over entry files


def verify_text(text: str, name: str, register_path: Path) -> list[str]:
    """Why an entry file would not pass `kb add`: its form, its fields, the expiry its class gives, its tags and
    every check of its statement, source, tried texts and withdrawal reason. `name` is the file name. The
    near-duplicate scan is left out: it guards a new fact, not the ones already in."""
    base = Path(name).name
    kb_id = base[:-3] if _FILE_RE.fullmatch(base) else "entry"
    try:
        e = parse(text, kb_id)
        _clean_statement(e.statement)
        for label, value in [("the source", e.source), *[("tried", t) for t in e.tried]]:
            _one_line_field(value, label)
        if e.why:
            _one_line_field(e.why, "the reason why")
    except KBError as err:
        return [str(err)]
    out: list[str] = []
    try:
        out += _clean_tags(list(e.tags))[1]
    except KBError as err:
        out.append(str(err))
    try:
        dated = expires_for(e.checked, e.cls)
        kind = short_kind(e.cls, e.tags, e.statement)
        if e.expires == NEVER and not untimed(e.grade, e.cls, e.tags, e.statement, e.tried):
            out.append("expires is none, but %s keeps the %d days of its class" % (
                "a fact of the kind %s changes by itself and" % kind if kind else
                "a fact of the grade %s" % e.grade if e.grade != "live" else "a negative",
                CLASSES[e.cls]))
        elif e.expires != NEVER and e.expires != dated:
            out.append("expires does not follow checked and class (%s gives %d days)" % (e.cls, CLASSES[e.cls]))
    except KBError as err:
        out.append(str(err))
    out += text_problems("the statement", e.statement, register_path)
    out += text_problems("the source", e.source, register_path, language=False)
    for i, tried in enumerate(e.tried, start=1):
        out += text_problems("tried %d" % i, tried, register_path)
    out += _negative_problems(e.statement, e.tried, "tried texts")
    if e.scope == "tcp" and not e.is_retired:
        out += bsi_problems(e.statement, e.source, e.tried, tags=e.tags)
    if e.why:
        out += text_problems("the reason why", e.why, register_path)
    if e.check:
        out += block_problems(e.check)
        out += _block_text_problems(e.check, register_path)
    return out


def _staged_deletions(repo: Path) -> list[str]:
    from awb import gate
    top = gate._toplevel(Path(repo))
    out = gate._git(top, "diff", "--cached", "--name-only", "-z", "--no-renames", "--diff-filter=D")
    return [os.fsdecode(x) for x in out.split(b"\0") if x]


def verify(files: Sequence[Path] = (), *, staged_repo: Path | None = None,
           register_path: Path | None = None) -> list[tuple[str, str]]:
    """(file, reason) for every entry file that would not pass `kb add`: the files given and, with
    `staged_repo`, every entry a commit of that repository carries. A staged deletion of an entry is a reason
    too: a wrong fact is withdrawn with `awb kb retire`, which keeps its file, its history and its id. A deletion
    passes only when entries/PURGED of the same commit lists its id (`awb kb purge` writes it); a staged entry
    that takes a purged id is a reason too.
    Raises KBError when the name check cannot run."""
    reg = register_of(register_path)
    items: list[tuple[str, str | None]] = []
    for f in files:
        try:
            items.append((str(f), _read_text(Path(f))))
        except (OSError, UnicodeDecodeError, KBError):
            items.append((str(f), None))
    problems: list[tuple[str, str]] = []
    if staged_repo is not None:
        from awb import gate
        try:
            staged = gate.staged_blobs(staged_repo)
            deleted = _staged_deletions(staged_repo)
            modes = {rel: mode for rel, mode, _ in gate._staged_entries(gate._toplevel(staged_repo))}
        except gate.GateError:
            raise KBError("the staged entries cannot be read") from None
        listed: dict[str, str] = {}
        for rel, data in staged:
            if rel == ENTRIES + "/" + PURGED and data is not None and len(data) <= MAX_FILE_BYTES:
                listed = purged_in(data.decode("utf-8", "replace"))
        try:
            old_list = purged_in(gate._git(gate._toplevel(staged_repo), "show", "HEAD:%s/%s" % (ENTRIES, PURGED))
                                 .decode("utf-8", "replace"))
        except gate.GateError:
            old_list = {}
        for rel, data in staged:
            if rel.startswith(ENTRIES + "/") and rel.endswith(".md"):
                try:
                    text = data.decode("utf-8") if data is not None and len(data) <= MAX_FILE_BYTES else None
                except UnicodeDecodeError:
                    text = None
                items.append((rel, text if modes.get(rel) in ("100644", "100755") else None))
                if Path(rel).stem in listed or Path(rel).stem in old_list:
                    problems.append((rel, "the id was purged and is never taken again"))
        for rel in deleted:
            if rel.startswith(ENTRIES + "/") and rel.endswith(".md") and Path(rel).stem not in listed:
                problems.append((rel, "the entry is deleted; withdraw a wrong fact with awb kb retire instead "
                                      "(awb kb purge removes a retired entry of another scope than tcp)"))
    for label, text in items:
        if text is None:
            problems.append((label, "the file cannot be read as text"))
            continue
        problems.extend((label, why) for why in verify_text(text, Path(label).name, reg))
    return problems


def find(query: str | Sequence[str], where=None, scope: str | None = None) -> list[tuple[float, Entry]]:
    """Entries ranked by the share of the query an entry carries, each query word weighted by how rare it is
    in the base, then by the overlap of both word sets (the more focused entry first), then the newer check.
    Entries without a shared word are left out.

    A word that half the base uses says almost nothing about which entry is wanted, and a plain count of
    shared words lets it outvote the one word that does. At 77 entries that hardly showed; at 1356 it
    decided the ranking, and questions whose answer was present came back behind entries that merely shared
    "vpc" and "api". Each word is weighted by log(N / entries carrying it), so the rare word wins.
    """
    text = query if isinstance(query, str) else " ".join(query)
    text = _PLATFORM_RE.sub(" ", text)   # the platform's long names say nothing; "public ip" and "cloud eye" do
    q = words(text)
    # one unit per word of the query: the word and its stem count once, never twice ("instance" and "instanc")
    units = [u for u in concepts(text) if not u <= _QUERY_STOP] or concepts(text)
    if not units:
        return []
    q = set().union(*units)            # the tie-break below weighs the same words the score counts
    other = expand(q, synonym_groups())
    entries = [e for e in load(where) if not e.is_retired and (scope is None or e.scope == scope)]
    sets = [(e, words(e.statement) | words(" ".join(e.tags))) for e in entries]
    n = len(sets) or 1
    weight = [(math.log(n / (1 + sum(1 for _, ew in sets if u & ew))) + 1.0) ** IDF_POWER for u in units]
    # a term of a group counts only when an entry carries all its words, and a group credits an entry once
    term_seen = {t: sum(1 for _, ew in sets if t <= ew) for terms in other for t in terms}
    term_weight = {t: SYNONYM_WEIGHT * (math.log(n / (1 + c)) + 1.0) for t, c in term_seen.items()}
    total = sum(weight) or 1.0
    ranked: list[tuple[float, float, int, str, Entry]] = []
    for e, ew in sets:
        got = sum(w for u, w in zip(units, weight) if u & ew)
        via = sum(max((term_weight[t] for t in terms if t <= ew), default=0.0) for terms in other)
        if got or via:
            ranked.append(((got + via) / total, overlap(q, ew), date.fromisoformat(e.checked).toordinal(), e.id, e))
    ranked.sort(key=lambda t: (-t[0], -t[1], -t[2], t[3]))
    return [(min(t[0], 1.0), t[4]) for t in ranked]


def concepts(text: str) -> list[frozenset[str]]:
    """The content words of `text` as units: each word with its stem, and units that share a form merged, so that
    "listing" and "list" in one query are one unit. Built like `words`, which is the union of all units."""
    units: list[set[str]] = []
    for tok in _WORD_RE.findall(normalize.normalize(text).text.lower()):
        parts = [tok]
        if not _JOINERS.isdisjoint(tok):
            parts += _JOINER_RE.split(tok)
        for w in parts:
            if len(w) > 3 and w.isalpha() and w.endswith("s") and not w.endswith("ss"):
                w = w[:-1]
            if len(w) < 2 or w in _STOP:
                continue
            forms = {w}
            root = _stem(w)
            if root and len(root) >= 3 and root not in _STOP:
                forms.add(root)
            joined = [u for u in units if u & forms]
            for u in joined:
                forms |= u
                units.remove(u)
            units.append(forms)
    return [frozenset(u) for u in units]


def bench(questions: Sequence[dict], where=None, top: int = 5) -> dict:
    """How well `find` answers questions whose answering entries are known: {"answerable", "hit1", "hit_top",
    "top", "misses"} where misses are the positions of the questions whose entries are not in the first `top`.
    A question counts only while one of its accepted entries stands, so a retirement never reads as a miss."""
    _validate_questions(questions)
    if not isinstance(top, int) or isinstance(top, bool) or top < 1:
        raise KBError("top must be a positive integer")
    live = {e.id for e in load(where) if not e.is_retired}
    n = hit1 = hit_top = 0
    misses: list[int] = []
    for i, q in enumerate(questions):
        accept = [a for a in (q.get("accept") or []) if a in live]
        if not accept or not isinstance(q.get("question"), str):
            continue
        n += 1
        ranked = [e.id for _, e in find(q["question"], where)[:top]]
        rank = next((k + 1 for k, x in enumerate(ranked) if x in accept), 0)
        hit1 += rank == 1
        hit_top += rank > 0
        if not rank:
            misses.append(i)
    return {"answerable": n, "hit1": hit1, "hit_top": hit_top, "top": top, "misses": misses}


def _validate_questions(questions) -> None:
    if not isinstance(questions, (list, tuple)) or not all(isinstance(q, dict) for q in questions):
        raise KBError("the question file holds no list of questions")
    for q in questions:
        if (not isinstance(q.get("question"), str) or not isinstance(q.get("accept"), list)
                or not all(isinstance(a, str) and ID_RE.fullmatch(a) for a in q["accept"])):
            raise KBError("a question needs text and a list of knowledge base ids")


def load_bench(path: Path) -> list[dict]:
    """A question file: a JSON list of {"question", "accept": [ids]}, or an object that holds it under
    "questions". Raises KBError when it is neither."""
    try:
        data = jsonlimit.loads(_read_text(Path(path)))
    except (OSError, ValueError, RecursionError) as err:
        raise KBError("the question file cannot be read (%s)" % type(err).__name__) from None
    questions = data.get("questions") if isinstance(data, dict) else data
    _validate_questions(questions)
    return questions


def synonym_groups(path: Path | None = None) -> list[list[frozenset[str]]]:
    """The groups of rules/kb-synonyms.txt, each a list of terms as word sets. No file, no group: the search
    works without them."""
    f = Path(path) if path is not None else SYNONYMS_FILE
    try:
        text = _read_text(f)
    except (OSError, UnicodeDecodeError, KBError):
        return []
    groups = []
    for line in text.splitlines():
        line = line.split("#", 1)[0].strip()
        terms = [frozenset(words(t)) for t in line.split(",")] if line else []
        terms = [t for t in terms if t]
        if len(terms) >= 2:
            groups.append(terms)
    return groups


def expand(q: set[str], groups: Sequence[Sequence[frozenset[str]]]) -> list[list[frozenset[str]]]:
    """For every group in which `q` carries one term in full, the other terms of that group (the ones `q` does not
    carry already)."""
    out = []
    for terms in groups:
        if any(t <= q for t in terms):
            rest = [t for t in terms if not t <= q]
            if rest:
                out.append(rest)
    return out


def expired(where=None, today: date | None = None) -> list[Entry]:
    """Entries past their expiry date, the oldest expiry first. `where` may be a config.Paths or a folder."""
    today = today or date.today()
    return sorted((e for e in load(where) if not e.is_retired and e.is_expired(today)),
                  key=lambda e: (e.expires, e.id))


@dataclass(frozen=True)
class ExpiryChange:
    entry: Entry
    old: str
    new: str
    why: str


def expiry_plan(entries: Iterable[Entry]) -> tuple[list[ExpiryChange], dict[str, int]]:
    """What `migrate_expiry` changes (the owner's word of 2026-12-05: no three-month timer). A live fact that does not
    change by itself loses its time expiry (NEVER); a short-lived one (`short_kind`) and one of another grade keep the
    date of their class, and get it back when they carry NEVER. Retired entries stay as they are. Returns (changes,
    the facts that keep their timer, by kind: the short-lived kind, else "grade G")."""
    changes: list[ExpiryChange] = []
    kept: dict[str, int] = {}
    for e in sorted(entries, key=lambda x: x.id):
        if e.is_retired:
            continue
        timed = not untimed(e.grade, e.cls, e.tags, e.statement, e.tried)
        label = timer_label(e.grade, e.cls, e.tags, e.statement, e.tried)
        if timed and e.expires == NEVER:
            changes.append(ExpiryChange(e, e.expires, expires_for(e.checked, e.cls),
                                        "keeps a timer (%s): the %d days of its class" % (label, CLASSES[e.cls])))
        elif timed:
            kept[label] = kept.get(label, 0) + 1
        elif e.expires != NEVER:
            changes.append(ExpiryChange(e, e.expires, NEVER, "holds until a reason (grade %s, class %s)"
                                        % (e.grade, e.cls)))
    return changes, kept


def migrate_expiry(where=None, *, go: bool = False, today: date | None = None,
                   register_path: Path | None = None) -> tuple[list[ExpiryChange], dict[str, int]]:
    """`awb kb migrate-expiry`: the plan of `expiry_plan` over the knowledge base, written only with `go` (every changed
    entry file and INDEX.md under the writer lock; a failed write puts back what was written). Nothing but the expires
    line of an entry changes."""
    today = today or date.today()
    folder = root(where)
    if not go:
        return expiry_plan(load(folder))
    with _locked(folder):
        entries = load(folder)
        changes, kept = expiry_plan(entries)
        if not changes:
            return changes, kept
        new = {c.entry.id: _replace(c.entry, expires=c.new) for c in changes}
        written: list[tuple[Path, str]] = []
        try:
            for e in new.values():
                path = folder / ENTRIES / (e.id + ".md")
                old = _read_text(path)
                _write_atomic(path, render(e))
                written.append((path, old))
            write_index(folder, [new.get(e.id, e) for e in entries], today, register_path=register_of(register_path))
        except BaseException:
            for path, old in written:
                _write_atomic(path, old)
            raise
    return changes, kept


def expiry_lines(changes: Sequence[ExpiryChange], kept: dict[str, int], go: bool) -> list[str]:
    """The lines `awb kb migrate-expiry` prints: one per changed entry, then the counts."""
    out = ["%s: expires %s -> %s, %s" % (c.entry.id, c.old, c.new, c.why) for c in changes]
    drop = [c for c in changes if c.new == NEVER]
    back = len(changes) - len(drop)
    grades: dict[str, int] = {}
    for c in drop:
        grades[c.entry.grade] = grades.get(c.entry.grade, 0) + 1
    out.append("%s: %d lose their time expiry (%s), %d get the date of their class back, %d keep their timer (%s)" % (
        "written" if go else "dry run, nothing written", len(drop),
        ", ".join("%s %d" % kv for kv in sorted(grades.items())) or "none", back, sum(kept.values()),
        ", ".join("%s %d" % kv for kv in sorted(kept.items())) or "none"))
    return out


def is_due(e: Entry, today: date | None = None, days: int = 0, requested: dict[str, list[str]] | None = None
           ) -> bool:
    """True when the entry expires before `today` plus `days`, or a recheck of it was requested (refresh: a release
    note, a new revision of the service description, a changed page of the docs mirror) on a date up to that limit
    and it was not checked on or after that date."""
    limit = (today or date.today()) + timedelta(days=days)
    if e.is_expired(limit):
        return True
    return any(d <= limit.isoformat() and e.checked < d for d in (requested or {}).get(e.id, ()))


def due(where=None, today: date | None = None, days: int = 0, requested: dict[str, list[str]] | None = None
        ) -> list[Entry]:
    """Entries that expire before `today` plus `days` (the expired ones among them) or whose requested recheck is
    open (`is_due`), the oldest expiry first: what a weekly recheck must take so that no entry expires before its next
    run (task KS). `requested` maps an id to the dates of its requests (awb/tcp/recheck.py, requested.tsv)."""
    return sorted((e for e in load(where) if not e.is_retired and is_due(e, today, days, requested)),
                  key=lambda e: (e.expires, e.id))


def screen(entries: Sequence[Entry], register_path: Path | None = None) -> tuple[list[Entry], int]:
    """(the entries, 0). The knowledge base is inside the DMZ and runs no content check (B-089): a find, a show, a
    briefing, the index and the asks print a fact as written. The exit is `exit_screen` (the dataset, `kb export`)."""
    return list(entries), 0


RESOURCE_NAME = "resource name"
PROJECT_CODE = "project code"


def project_codes() -> frozenset[str]:
    """The four characters of every project code of the project register, whatever its state: a public text never holds
    one, also not as a part of a name (S7 and S8 of the leak analysis of 2026-12-22). Empty without a register."""
    try:
        text = config.paths().projects_register.read_text(encoding="utf-8")
    except FileNotFoundError:
        return frozenset()
    except (OSError, UnicodeDecodeError):
        raise KBError("the project register cannot be read, a project code in a fact cannot be found") from None
    first = (line.split("\t")[0].strip() for line in text.splitlines())
    return frozenset(c[4:] for c in first if codes.is_project_code(c))


def exit_screen(entries: Sequence[Entry], register_path: Path | None = None) -> tuple[list[Entry], int]:
    """(entries that may leave, count left out): `exit_reasons` without the reasons."""
    shown, held = exit_reasons(entries, register_path)
    return shown, len(held)


def exit_reasons(entries: Sequence[Entry], register_path: Path | None = None) -> tuple[list[Entry], dict[str, str]]:
    """(entries that may leave, {id: why it stays}). The exit of the facts (the dataset build and `kb export`, B-089)
    checks every fact: a registered name, a secret, a private key, a token, a home path, a word of the owner's
    blocklist, a register or project code (a project code also as a part of a token) and, for the scope tcp, the name
    of a resource of a tenant (RESOURCE_NAME). An identifier (an IP address, a host name, a URL, a hash, a UUID, a
    tenant number) is no finding. The reason is a class word, never a value. Raises KBError when a check cannot run."""
    entries = list(entries)
    reg = register_of(register_path)
    _require_register(reg)
    held: dict[str, str] = {}
    if not entries:
        return [], held
    names = _resource_names()
    ours = project_codes()
    every = entries
    entries = []
    for e in every:
        if e.scope == "tcp" and any(names.count(t) for _, t in _fields(e.statement, e.source, e.tried)):
            held[e.id] = RESOURCE_NAME
        elif codes.code_parts(_entry_text(e), ours):
            held[e.id] = PROJECT_CODE
        else:
            entries.append(e)
    if not entries:
        return [], held

    def dirty(group: list[Entry]) -> str:
        text = "\n\n".join(_entry_text(e) for e in group)
        if any(unicodedata.category(c) in ("Cc", "Cf", "Zl", "Zp") and c not in "\n\t" for c in text):
            return "invisible character"
        # tags get every check but the name check: a name in a tag is refused where it would leave (the dataset
        # build stops on it), never left out here without a word
        hits = _name_hits("\n\n".join(_entry_text(e, tags=False) for e in group), reg)
        if any(isinstance(h, dict) and h.get("cls") == "name" for h in hits):
            return "name"
        norm = normalize.normalize(text).text
        if max(sum(codes.count_codes(text)), sum(codes.count_codes(norm))):
            return "code"
        return next((cls for cls in _GATE_CLASSES
                     if cls in gate.DETECTORS and _count(text, norm, gate.DETECTORS[cls])), "")

    def clean(group: list[Entry]) -> list[Entry]:
        # halves instead of one check per entry: a few requests for a long list, so the export never runs into the
        # rate limit of the vault daemon
        why = dirty(group)
        if not why:
            return group
        if len(group) == 1:
            held[group[0].id] = why
            return []
        mid = len(group) // 2
        return clean(group[:mid]) + clean(group[mid:])

    return clean(entries), held


EXPORT_GRADES = ("live", "contract", "docs")
"""What an export carries unless --grade says otherwise: a statement of the product team (said) may be
confidential and needs a clearance before it leaves; an assumption (assumed) is a lead, not a fact."""


LEVELS = (
    ("V4", "kept live", "Tested live on a TCP tenant, no recheck due.",
     "A check block repeats the test by itself: the weekly run takes it when its recheck is due."),
    ("V3", "live", "Tested live on a TCP tenant, no recheck due.",
     "No check block yet: it is tested again when a reason appears, a fact that changes by itself when it expires."),
    ("V2", "contract", "Stated by the current service description and inside its check period.",
     "Checked again when the service description gets a new revision."),
    ("V1", "docs", "Taken from the vendor documentation and inside its check period.",
     "Checked again when its documentation page changes."),
    ("V0", "recheck due", "Its source changed, its check period ended or a recheck contradicted it.",
     "Use it only with its check date and say that it waits for a recheck."),
)
"""The validation levels of a fact, highest first: (level, name, what it means, how it stays true). They follow from
what an entry carries and nothing else: its grade, the tier of its check block and whether its recheck is due. There
is no level above V4: no outside party confirms a fact (his decision of 2026-11-09)."""
LEVEL_NAMES = {lv: name for lv, name, _, _ in LEVELS}
_GRADE_LEVEL = {"live": "V3", "contract": "V2", "docs": "V1"}


def level(grade: str, *, due: bool, tier: str = "", needs: str = "none", refuted: bool = False) -> str:
    """The validation level of a fact (LEVELS), the one function every part uses (dataset, MCP data, reports).

    V0 when its recheck is due (past its check date, or requested) or a recheck refuted it and it waits; else V4 for
    a live fact whose check block the weekly recheck takes (tier read or write, needs none), V3 for any other live
    fact, V2 for contract and V1 for docs. A said or assumed statement that is not due has no level: "" (it never
    leaves the base)."""
    if due or refuted:
        return "V0"
    if grade == "live" and tier in ("read", "write") and (needs or "none") == "none":
        return "V4"
    return _GRADE_LEVEL.get(grade, "")


def level_label(lv: str) -> str:
    """"V3 live" for "V3"; "" for no level."""
    return "%s %s" % (lv, LEVEL_NAMES[lv]) if lv in LEVEL_NAMES else ""


def entry_level(e: Entry, today: date | None = None, *, requested: dict[str, list[str]] | None = None,
                refuted: dict[str, str] | None = None, days: int = 0) -> str:
    """The level of an entry: `level` over its grade, its block and whether it is due (`is_due`)."""
    b = e.block
    gone = bool(refuted and refuted.get(e.id, "") >= e.checked)
    return level(e.grade, due=is_due(e, today, days, requested), tier=b.get("tier", ""),
                 needs=b.get("needs", "none"), refuted=gone)


def export_record(e: Entry, today: date) -> dict:
    return {"id": e.id, "scope": e.scope, "statement": e.statement, "grade": e.grade, "checked": e.checked,
            "expires": e.expires, "expired": e.is_expired(today), "class": e.cls, "tags": list(e.tags),
            "source": e.source, "negative": e.negative, "tried": list(e.tried),
            **({"conflicts": [{"id": i, "kind": k, "since": d} for i, k, d in e.conflicts]} if e.conflicts else {})}


CUSTOMER_READ = "live read on a customer tenant, %s"
TEST_READ = "live read on a test tenant, %s"
_CUSTOMER_TENANT_RE = re.compile(r"(?i)\bcustomer(?:'s)? tenant\b")


def code_free_source(source: str, grade: str, checked: str) -> str:
    """The source of the copy of a fact that leaves in the dataset (finding H2 of the review of 2026-12-06, the
    steering decision of that day). A fact read live carries the project or customer code of its read in the source
    (the harvest rule orders "live read on CUST-XXXX tenant, tcp-xxxx, DATE"), and the exit check withheld every
    such fact for it. The copy says where it was read and when and nothing else: CUSTOMER_READ for a source that
    names a customer code or a customer tenant, TEST_READ for any other, with the last date of the source (the check
    date without one). A source without a code and the source of a fact that was not read live stay as they are; the
    knowledge base itself keeps the code."""
    if grade != "live" or not sum(codes.count_codes(source)):
        return source
    dates = _DATE_RE.findall(source)
    customer = bool(codes.CUST_RE.search(codes.fold_for_codes(source)) or codes.CUST_RE.search(source)
                    or _CUSTOMER_TENANT_RE.search(source))
    return (CUSTOMER_READ if customer else TEST_READ) % (dates[-1] if dates else checked)


CUSTOMER_TENANT = "a customer tenant"


def customer_tenant_free(text: str, ours: frozenset[str]) -> str:
    """`text` with each key alias of a customer tenant (`xxxx-key`, `xxxx-ro`: the code of a project and the kind of
    its key) written as CUSTOMER_TENANT (S7 of the leak analysis of 2026-12-22)."""
    if not ours:
        return text
    return re.sub(r"(?i)\b(?:(?:the|a)\s+)?(?:(?:customer\s+)?tenant\s+)?(?<![\w-])(?:tcp-)?(?:%s)-(?:key|ro)(?![\w-])"
                  % "|".join(sorted(ours)), CUSTOMER_TENANT, text)


class Left(dict):
    """The counts of what an export left out and why; `held` is {id: reason} of the facts the exit check kept in."""
    held: dict = {}


def export(where=None, *, scope: str | None = "tcp", grades: Sequence[str] = EXPORT_GRADES,
           tags: Sequence[str] = (), include_expired: bool = False, today: date | None = None,
           register_path: Path | None = None, code_free_sources: bool = False
           ) -> tuple[list[dict], dict[str, int]]:
    """The entries fit to leave as a dataset, as records, and the counts of what was left out and why. Retired
    entries never leave; expired ones only when asked; a fact that names the BSI never leaves (`bsi_problems`, the
    owner's word of 2026-12-05); every entry passes the exit check first (`exit_screen`). With `code_free_sources`
    (the dataset build) the source of a live fact that carries a code leaves as `code_free_source` writes it and the
    key alias of a customer tenant as CUSTOMER_TENANT, and the exit check reads that copy: a code anywhere else in the
    entry still keeps it in."""
    today = today or date.today()
    bad = [g for g in grades if g not in GRADES]
    if bad:
        raise KBError("a grade is one of %s" % ", ".join(GRADES))
    left = Left({"retired": 0, "other scope": 0, "grade": 0, "tag": 0, "expired": 0, "names the BSI": 0,
                 RESOURCE_NAME: 0, "withheld": 0})
    keep: list[Entry] = []
    for e in load(where):
        if e.is_retired:
            left["retired"] += 1
        elif scope and e.scope != scope:
            left["other scope"] += 1
        elif e.grade not in grades:
            left["grade"] += 1
        elif tags and not set(tags) & set(e.tags):
            left["tag"] += 1
        elif e.is_expired(today) and not include_expired:
            left["expired"] += 1
        elif e.scope == "tcp" and bsi_problems(e.statement, e.source, e.tried, tags=e.tags):
            left["names the BSI"] += 1
        else:
            keep.append(e)
    if code_free_sources:
        keep = [e if (s := code_free_source(e.source, e.grade, e.checked)) == e.source
                else _replace(e, source=s) for e in keep]
        ours = project_codes()
        keep = [_replace(e, statement=customer_tenant_free(e.statement, ours),
                         source=customer_tenant_free(e.source, ours),
                         tried=tuple(customer_tenant_free(t, ours) for t in e.tried)) for e in keep]
    shown, held = exit_reasons(keep, register_path)
    left[RESOURCE_NAME] = sum(1 for why in held.values() if why == RESOURCE_NAME)
    left["withheld"] = len(held) - left[RESOURCE_NAME]
    left.held = held
    return [export_record(e, today) for e in sorted(shown, key=lambda x: x.id)], left


def _entry_text(e: Entry, *, tags: bool = True) -> str:
    return "\n".join([*(e.tags if tags else ()), e.statement, e.source, e.why, *e.tried, *(v for _, v in e.check)])


def _withheld_line(n: int) -> str:
    return ("%s withheld: %s hits of the exit check now, fix by hand in %s/"
            % (_n(n, "entry", "entries"), "it carries" if n == 1 else "they carry", ENTRIES))


def render_briefing(tag: str, entries: Sequence[Entry], today: date | None = None, withheld: int = 0) -> str:
    """The Markdown briefing of one tag: facts by grade, negatives with what was tried, expired entries."""
    today = today or date.today()
    live = [e for e in entries if not e.is_expired(today)]
    facts = [e for e in live if not e.negative]
    negatives = [e for e in live if e.negative]
    old = sorted((e for e in entries if e.is_expired(today)), key=lambda e: (e.expires, e.id))
    out = [
        "# Knowledge briefing: %s" % tag,
        "",
        "%s tagged %s on %s: %s, %s, %d expired."
        % (_n(len(entries), "entry", "entries"), tag, today.isoformat(), _n(len(facts), "fact"),
           _n(len(negatives), "negative"), len(old)),
    ]
    if withheld:
        out += ["", _withheld_line(withheld) + "."]
    out += ["", "## Facts by grade"]
    if not facts:
        out += ["", "none"]
    for grade in GRADES:
        group = sorted((e for e in facts if e.grade == grade), key=lambda e: (e.checked, e.id), reverse=True)
        if not group:
            continue
        out += ["", "### %s" % grade, ""]
        for e in group:
            out.append("- %s (%s, checked %s, expires %s): %s" % (e.id, e.scope, e.checked, e.expires,
                                                                 _one_line(e.statement, 600)))
            out.append("  source: %s" % e.source)
    out += ["", "## Negatives and what was tried"]
    if not negatives:
        out += ["", "none"]
    else:
        out.append("")
        for e in sorted(negatives, key=lambda e: (GRADES.index(e.grade), e.id)):
            out.append("- %s (%s, grade %s, checked %s, expires %s): %s" % (
                e.id, e.scope, e.grade, e.checked, e.expires, _one_line(e.statement, 600)))
            out += ["  - tried: %s" % t for t in e.tried]
    out += ["", "## Expired entries"]
    if not old:
        out += ["", "none"]
    else:
        out.append("")
        for e in old:
            out.append("- %s (%s, grade %s, checked %s, expired %s): %s" % (
                e.id, e.scope, e.grade, e.checked, e.expires, _one_line(e.statement, 600)))
            out += ["  - tried: %s" % t for t in e.tried]
    return "\n".join(out) + "\n"


def briefing(tag: str, where=None, *, scope: str | None = None, today: date | None = None,
             register_path: Path | None = None) -> str:
    """`awb kb scope TAG`: the briefing of every entry with the tag (of one scope when given), name-checked."""
    tag = (tag or "").strip().lower()
    if tag not in known_tags():
        raise KBError("the tag is not in rules/tags.txt")
    if scope is not None and scope not in SCOPES:
        raise KBError("scope must be one of: %s" % ", ".join(SCOPES))
    chosen = [e for e in load(where)
              if tag in e.tags and not e.is_retired and (scope is None or e.scope == scope)]
    shown, withheld = screen(chosen, register_path)
    return render_briefing(tag, shown, today, withheld)


# --------------------------------------------------------------------------- command line


def _list_line(e: Entry, today: date, score: float | None = None) -> str:
    parts = [e.id]
    if score is not None:
        parts.append("%.2f" % score)
    parts += [e.scope, e.grade, "checked %s" % e.checked]
    if e.is_expired(today):
        parts.append("EXPIRED")
    parts.append(_one_line(e.statement))
    return "  ".join(parts)


def _print_similar(near: Sequence[tuple[float, Entry]], reg: Path, today: date) -> None:
    if not near:
        return
    shown, withheld = screen([e for _, e in near], reg)
    keep = {e.id for e in shown}
    print("most similar entries:")
    for score, e in near:
        if e.id in keep:
            print("  " + _list_line(e, today, score))
    if withheld:
        print("  " + _withheld_line(withheld))


def _stdin(limit: int) -> str:
    try:
        text = sys.stdin.read(limit + 1)
    except UnicodeError:
        raise KBError("standard input cannot be read as text") from None
    if len(text) > limit:
        raise KBError("standard input is too large")
    return text


def _statement_of(parts: Sequence[str]) -> str:
    text = " ".join(parts)
    return _stdin(MAX_STATEMENT) if text == "-" else text


def _refused(command: str, ref: Refused, reg: Path, today: date) -> int:
    # tcp-bytg ask 2 of 2026-11-21: the list of similar entries came after the refusal and hid it; the refusal is
    # the last thing said, with "nothing was added" so it cannot be missed
    _print_similar(ref.similar, reg, today)
    sys.stdout.flush()
    for reason in ref.reasons:
        print("awb kb %s: refused: %s" % (command, reason), file=sys.stderr)
    print("awb kb %s: nothing was %s" % (command, "added" if command == "add" else "changed"), file=sys.stderr)
    return 1


def _history(entry: Entry, outcome: str, today: date) -> None:
    """One line of the check history (awb/factstats.py) after a command of a session; never fails the command."""
    from awb import factstats

    factstats.record_quietly([factstats.Check(entry.id, today.isoformat(), outcome, entry.grade)])


def _warn_aging(command: str, entry: Entry) -> None:
    """The timer warning of `add` and `amend`, after everything else so it is the last thing said. Never a refusal."""
    line = aging_warning(entry)
    if line:
        sys.stdout.flush()
        print("awb kb %s: warning: %s" % (command, line), file=sys.stderr)


RELEASE_NOTES = None
"""Gives the reader of the release notes (awb/tcp/relnotes.py); awb/cli.py sets it, the core never imports the
platform package. None: nothing is said about notes."""


def _notes():
    """The release notes of the mirror and the module that reads them, (None, None) without a mirror."""
    relnotes = RELEASE_NOTES() if RELEASE_NOTES else None
    rn = relnotes.load() if relnotes else None
    return (rn, relnotes) if rn else (None, None)


def _hint_notes(command: str, entry: Entry) -> None:
    """The newer release notes on the service of a fact on availability or of a negative. A hint, never a refusal."""
    rn, relnotes = _notes()
    lines = relnotes.hint(entry, rn) if rn else []
    if lines:
        sys.stdout.flush()
        print("awb kb %s: %s" % (command, "\n".join(lines)), file=sys.stderr)


def _cmd_add(args, today: date) -> int:
    reg = register_of()
    try:
        entry = add(_statement_of(args.statement), scope=args.scope, tags=args.tag, grade=args.grade, cls=args.cls,
                    source=args.source, tried=args.tried, checked=args.checked, force_new=args.force_new,
                    today=today)
    except Refused as ref:
        return _refused("add", ref, reg, today)
    print("added %s (scope %s, grade %s, class %s, expires %s)" % (entry.id, entry.scope, entry.grade, entry.cls,
                                                                   entry.expires))
    _history(entry, "added", today)
    _print_similar(_near(entry.statement, load(), entry.scope, skip_id=entry.id), reg, today)
    _hint_notes("add", entry)
    _warn_aging("add", entry)
    return 0


def _cmd_amend(args, today: date) -> int:
    reg = register_of()
    try:
        entry = amend(args.id, _statement_of(args.statement), checked=args.checked, force_new=args.force_new,
                      tried=args.tried, source=args.source, today=today)
    except Refused as ref:
        return _refused("amend", ref, reg, today)
    print("amended %s: the statement is replaced (checked %s, expires %s)" % (entry.id, entry.checked,
                                                                              entry.expires))
    if args.checked:       # a new check date: the check corrected the fact; without one it is a wording fix
        _history(entry, "amended", today)
    _print_similar(_near(entry.statement, load(), entry.scope, skip_id=entry.id), reg, today)
    _hint_notes("amend", entry)
    _warn_aging("amend", entry)
    return 0


def _cmd_recheck(args, today: date) -> int:
    reg = register_of()
    try:
        entry = recheck(args.id, grade=args.grade, source=args.source, tried=args.tried, checked=args.checked,
                        proved=args.proved, today=today)
    except Refused as ref:
        return _refused("recheck", ref, reg, today)
    print("rechecked %s: grade %s, checked %s, expires %s" % (entry.id, entry.grade, entry.checked, entry.expires))
    _history(entry, "confirmed", today)
    return 0


def _cmd_how(args, today: date) -> int:
    if args.block != "-":
        print("awb kb how: give - and the block on standard input", file=sys.stderr)
        return 2
    reg = register_of()
    try:
        entry = how(args.id, _stdin(MAX_FILE_BYTES), today=today)
    except Refused as ref:
        return _refused("how", ref, reg, today)
    print("%s: the check block is written (tier %s)" % (entry.id, entry.block["tier"]))
    return 0


def _cmd_bench(args, today: date) -> int:
    questions = load_bench(args.file)
    r = bench(questions, top=args.top)
    n = r["answerable"] or 1
    print("awb kb bench: %d answerable question(s), the answering entry first for %d (%d%%), in the first %d for %d "
          "(%d%%)" % (r["answerable"], r["hit1"], round(100 * r["hit1"] / n), r["top"], r["hit_top"],
                      round(100 * r["hit_top"] / n)))
    for i in r["misses"]:
        question = questions[i]["question"]
        print("  missed #%d: %s" % (i, " ".join(question.split())[:110]))
    return 0


def _cmd_retire(args, today: date) -> int:
    reg = register_of()
    try:
        entry = retire(args.id, args.why, today=today)
    except Refused as ref:
        return _refused("retire", ref, reg, today)
    print("retired %s on %s: find, scope, expired and INDEX.md no longer offer it, show still does"
          % (entry.id, entry.retired))
    return 0


def _cmd_purge(args, today: date) -> int:
    try:
        ids = purge(args.ids, args.owner_word, today=today)
    except Refused as ref:
        for why in ref.reasons:
            print(why)
        print("nothing was purged")
        return 1
    print("purged %s: the files are removed and committed, the ids are in %s/%s and are never used again"
          % (", ".join(ids), ENTRIES, PURGED))
    return 0


def _merged_lines(words: Sequence[str], today: date) -> list[str]:
    """For every id among the words of a find that was merged: where it went, and the entry that stands."""
    out: list[str] = []
    for word in dict.fromkeys(w.strip().upper() for w in words):
        if not ID_RE.fullmatch(word):
            continue
        chain = merged_target(word)
        if len(chain) < 2:
            continue
        out.append("%s was merged into %s" % (word, " then ".join(chain[1:])))
        last = get(chain[-1])
        if not last.is_retired:
            out.append(_list_line(last, today))
    return out


def _cmd_find(args, today: date) -> int:
    ranked = find(args.words, scope=args.scope)
    lines = _merged_lines(args.words, today)
    limit = len(ranked) if args.all else args.top
    if limit < 1:
        print("awb kb find: --top must be at least 1", file=sys.stderr)
        return 2
    shown = ranked[:limit]
    at = len(shown)
    for line in lines:
        print(line)
    if not ranked and not lines:
        print("no entry matches")
    rn, relnotes = _notes() if args.scope in (None, "tcp") and folder_scope() in (None, "tcp") else (None, None)
    seen: set[str] = set()
    for score, e in shown:
        print(_list_line(e, today, score))
        for line in relnotes.under(e, rn, seen) if rn else ():
            print(line)
    if at < len(ranked):
        print("%s more %s: --top N or --all prints them"
              % (len(ranked) - at, "match" if len(ranked) - at == 1 else "matches"))
    if rn:
        for line in relnotes.block(" ".join(args.words), rn) + [relnotes.age_line()]:
            if line:
                print(line)
    return 0


def _cmd_show(args, today: date) -> int:
    e = get(args.id)
    sys.stdout.write(render(e))
    if e.is_retired:
        # an id in an old note leads here, and the reason is the answer to why the fact went away
        print("RETIRED on %s: %s" % (e.retired, e.why))
        chain = merged_target(e.id)
        if len(chain) > 1:
            print("MERGED into %s: awb kb show %s" % (" then ".join(chain[1:]), chain[-1]))
    elif e.is_expired(today):
        print("EXPIRED since %s: check the fact again" % e.expires)
    rn, relnotes = _notes()
    for line in relnotes.under(e, rn) if rn else ():
        print(line.strip())
    return 0


def _cmd_scope(args, today: date) -> int:
    sys.stdout.write(briefing(args.tag, scope=args.scope, today=today))
    return 0


def _cmd_import(args, today: date) -> int:
    from awb import kbimport

    result = kbimport.import_facts(kbimport.read_source(args.file), release=args.release, update=args.update,
                                   dry_run=args.dry_run, today=today)
    for line in kbimport.summary(result, args.dry_run):
        print(line, file=sys.stderr if line.startswith("refused by") else sys.stdout)
    return 1 if result["refused"] else 0


def _cmd_export(args, today: date) -> int:
    out = Path(args.out)
    if out.exists() and not args.force:
        print("awb kb export: the output file exists; give --force to replace it", file=sys.stderr)
        return 2
    if out.is_symlink():
        print("awb kb export: the output file is a link", file=sys.stderr)
        return 2
    records, left = export(scope=args.scope or None, grades=args.grade or EXPORT_GRADES, tags=args.tag,
                           include_expired=args.include_expired, today=today)
    text = "".join(json.dumps(r, ensure_ascii=False, sort_keys=True) + "\n" for r in records)
    _write_atomic(out, text, overwrite=args.force)
    grades = sorted({r["grade"] for r in records})
    print("exported %s (grades %s)" % (_n(len(records), "entry", "entries"), ", ".join(grades) or "-"))
    print("left out: %s" % ", ".join("%s %d" % kv for kv in left.items() if kv[1]) or "left out: nothing")
    return 0


def _cmd_review(args, today: date) -> int:
    from awb import kbreview

    try:
        lines = kbreview.review(config.paths(), out=args.out, day=args.date)
    except kbreview.ReviewError as err:
        print("awb kb review: %s" % err, file=sys.stderr)
        return 2
    for line in lines:
        print(line)
    return 0


def _cmd_expired(args, today: date) -> int:
    if args.days < 0:
        print("awb kb expired: --days must be 0 or more", file=sys.stderr)
        return 2
    old = due(today=today, days=args.days) if args.days else expired(today=today)
    shown, withheld = screen(old)
    if not old:
        print("no expired entries" if not args.days else "no entry expires in the next %d days" % args.days)
        return 0
    for e in shown:
        print("  ".join([e.id, "%s %s" % ("expired" if e.is_expired(today) else "expires", e.expires), e.scope,
                         e.grade, "checked %s" % e.checked, _one_line(e.statement)]))
    if withheld:
        print(_withheld_line(withheld))
    print("%s %s" % (_n(len(old), "entry", "entries"),
                     "expired" if not args.days else "expired or expiring in the next %d days" % args.days))
    print("act on one: awb kb renew ID --source URL (it still holds), awb kb retire ID --why TEXT (it does not), "
          "awb kb merge KEEP DROP (a duplicate)")
    return 1


def _cmd_merge(args, today: date) -> int:
    reg = register_of()
    try:
        keep, drop = merge(args.keep, args.drop, why=args.why, source=args.source, today=today)
    except Refused as ref:
        return _refused("merge", ref, reg, today)
    print("merged %s into %s: %s is retired on %s, %s carries the sources, tags and tried texts of both"
          % (drop.id, keep.id, drop.id, drop.retired, keep.id))
    return 0


def _cmd_renew(args, today: date) -> int:
    reg = register_of()
    try:
        entry = renew(args.id, source=args.source, checked=args.checked, proved=args.proved, today=today)
    except Refused as ref:
        return _refused("renew", ref, reg, today)
    print("renewed %s: checked %s, expires %s, grade %s kept" % (entry.id, entry.checked, entry.expires,
                                                                  entry.grade))
    _history(entry, "confirmed", today)
    return 0


def _cmd_reclass(args, today: date) -> int:
    reg = register_of()
    why = _one_line_field(args.why, "the reason")
    try:
        before = get(args.id)
        entry = reclass(args.id, args.cls, today=today)
    except Refused as ref:
        return _refused("reclass", ref, reg, today)
    print("reclassed %s: class %s to %s, expires %s to %s (%s)" % (entry.id, before.cls, entry.cls, before.expires,
                                                                 entry.expires, why))
    return 0


def _cmd_retag(args, today: date) -> int:
    reg = register_of()
    try:
        entry = retag(args.id, add=args.add, remove=args.remove, today=today)
    except Refused as ref:
        return _refused("retag", ref, reg, today)
    print("retagged %s: tags %s, expires %s" % (entry.id, ", ".join(entry.tags), entry.expires))
    return 0


def _cmd_conflict(args, today: date) -> int:
    reg = register_of()
    try:
        a, b = conflict(args.first, args.second, args.kind, clear=args.clear, today=today)
    except Refused as ref:
        return _refused("conflict", ref, reg, today)
    if args.clear:
        print("cleared the conflict of %s and %s on both entries" % (a.id, b.id))
    else:
        print("linked %s and %s as conflicting (%s) on both entries, since %s"
              % (a.id, b.id, args.kind, today.isoformat()))
    return 0


def _cmd_migrate_expiry(args, today: date) -> int:
    if args.dry_run == args.go:
        print("awb kb migrate-expiry: give --dry-run or --go", file=sys.stderr)
        return 2
    changes, kept = migrate_expiry(go=args.go, today=today)
    for line in expiry_lines(changes, kept, args.go):
        print(line)
    return 0


def _cmd_verify(args, today: date) -> int:
    if not (args.staged or args.paths):
        print("awb kb verify: give --staged or at least one entry file", file=sys.stderr)
        return 2
    repo = (args.repo if args.repo is not None else Path.cwd()) if args.staged else None
    problems = verify(args.paths, staged_repo=repo)
    for label, why in problems:
        base = Path(label).name
        print("%s: %s" % (base if _FILE_RE.fullmatch(base) else "entry", why))
    if problems:
        return 1
    print("awb kb verify: every entry passes the checks of kb add")
    return 0


def _cmd_index(args, today: date) -> int:
    path = write_index(today=today)
    print("wrote %s" % path.name)
    return 0


def _parser():
    from awb.cli import SafeParser

    ap = SafeParser(prog="awb kb", description="The knowledge base: one checked fact per file.")
    sub = ap.add_subparsers(dest="command", parser_class=SafeParser)

    s = sub.add_parser("add", help="check a fact and add it",
                       usage="awb kb add --scope SCOPE --tag TAG --grade GRADE --class CLS --source SOURCE "
                             "[--tried TEXT] [--checked DATE] [--force-new] STATEMENT\n"
                             "       required: --scope, --tag, --grade, --class, --source and the statement")
    s.add_argument("--scope", required=True, help="tcp or hcs")
    s.add_argument("--tag", action="append", required=True, help="a tag of rules/tags.txt (repeat or comma list)")
    s.add_argument("--grade", required=True, help=", ".join(GRADES))
    s.add_argument("--class", dest="cls", required=True, help=", ".join(CLASSES))
    s.add_argument("--source", required=True, help="where the fact comes from, one line")
    s.add_argument("--tried", action="append", default=[], help="what was tried to prove a negative (twice)")
    s.add_argument("--checked", default=None, help="ISO date of the check (default: today)")
    s.add_argument("--force-new", action="store_true", help="add even when a similar entry exists")
    s.add_argument("statement", nargs="+", help="the statement, or - to read it from standard input")
    s.set_defaults(func=_cmd_add)

    s = sub.add_parser("amend", help="correct the statement of an entry, keeping its id")
    s.add_argument("--checked", default=None, help="ISO date of a new check (default: the date of the entry)")
    s.add_argument("--tried", action="append", default=None,
                   help="what proves the corrected statement, for a negative (twice); replaces the old tried texts")
    s.add_argument("--source", default=None,
                   help="a new source, one line, replacing the old one in the same step (the grade stays)")
    s.add_argument("--force-new", action="store_true", help="amend even when a similar entry exists")
    s.add_argument("id")
    s.add_argument("statement", nargs="+", help="the new statement, or - to read it from standard input")
    s.set_defaults(func=_cmd_amend)

    s = sub.add_parser("how", help="write or replace the check block of an entry from standard input")
    s.add_argument("id")
    s.add_argument("block", help="- to read the block (key: value lines) from standard input")
    s.set_defaults(func=_cmd_how)

    s = sub.add_parser("bench", help="how well find answers questions whose answering entries are known")
    s.add_argument("--top", type=int, default=5)
    s.add_argument("file", type=Path)
    s.set_defaults(func=_cmd_bench)

    s = sub.add_parser("recheck", help="record a fresh check of an entry whose statement still holds")
    s.add_argument("--grade", required=True, help="live, contract, docs, said, assumed: what the new check was")
    s.add_argument("--source", required=True, help="where the new check comes from, one line")
    s.add_argument("--tried", action="append", default=[], help="what the new check tried, for a negative (twice)")
    s.add_argument("--checked", default=None, help="ISO date of the check (default: today)")
    s.add_argument("--proved", default=None, metavar="TEXT",
                   help="one sentence on what the new check read; needed when the newest date in the statement is "
                        "more than %d days older than the check, and added to the statement" % STALE_DAYS)
    s.add_argument("id")
    s.set_defaults(func=_cmd_recheck)

    s = sub.add_parser("retire", help="withdraw an entry; the file stays and the id is never reused")
    s.add_argument("--why", required=True, help="why it is withdrawn, one line")
    s.add_argument("id")
    s.set_defaults(func=_cmd_retire)

    s = sub.add_parser("purge", help="remove retired entries of another scope than tcp for good, and commit")
    s.add_argument("--owner-word", required=True, metavar="TEXT", help="his words, written into the list of purged ids")
    s.add_argument("ids", nargs="+", metavar="ID", help="a retired entry of scope hcs, hci or hce")
    s.set_defaults(func=_cmd_purge)

    s = sub.add_parser("merge", help="merge a duplicate: DROP is retired into KEEP, KEEP takes the sources of both")
    s.add_argument("--why", default=None, help="why they are one fact, one line (optional)")
    s.add_argument("--source", default=None,
                   help="the source of KEEP when both sources joined are longer than one line allows")
    s.add_argument("keep", help="the entry that stays")
    s.add_argument("drop", help="the duplicate, retired with the reason merged into KEEP")
    s.set_defaults(func=_cmd_merge)

    s = sub.add_parser("renew", help="an entry still holds, read again at a web address: checked today, grade kept")
    s.add_argument("--source", required=True, help="the web address where the fact was read again")
    s.add_argument("--checked", default=None, help="ISO date it was read (default: today)")
    s.add_argument("--proved", default=None, metavar="TEXT",
                   help="one sentence on what was read again; needed when the newest date in the statement is more "
                        "than %d days older than the check, and added to the statement" % STALE_DAYS)
    s.add_argument("id")
    s.set_defaults(func=_cmd_renew)

    s = sub.add_parser("reclass", help="give an entry another class; the expiry follows from its check date")
    s.add_argument("--why", required=True, help="why the class changes, one line (printed, not stored)")
    s.add_argument("id")
    s.add_argument("cls", metavar="CLASS", help="availability, api, stable")
    s.set_defaults(func=_cmd_reclass)

    s = sub.add_parser("retag", help="add tags of rules/tags.txt to an entry or take tags from it")
    s.add_argument("--add", action="append", default=[], metavar="TAG", help="a tag to add (repeat or comma list)")
    s.add_argument("--remove", action="append", default=[], metavar="TAG", help="a tag to take away")
    s.add_argument("id")
    s.set_defaults(func=_cmd_retag)

    s = sub.add_parser("conflict", help="link two facts that say different things, on both entries or clear the link")
    group = s.add_mutually_exclusive_group(required=True)
    group.add_argument("--kind", choices=CONFLICT_KINDS, default=None, help="what the two facts set against each other")
    group.add_argument("--clear", action="store_true", help="take the link from both entries")
    s.add_argument("first")
    s.add_argument("second")
    s.set_defaults(func=_cmd_conflict)

    s = sub.add_parser("find", help="entries ranked by word overlap")
    s.add_argument("--scope", default=None, choices=SCOPES)
    s.add_argument("--top", type=int, default=FIND_TOP, help="how many entries to print (default %d)" % FIND_TOP)
    s.add_argument("--all", action="store_true", help="print every entry that matches")
    s.add_argument("words", nargs="+")
    s.set_defaults(func=_cmd_find)

    s = sub.add_parser("show", help="one entry")
    s.add_argument("id")
    s.set_defaults(func=_cmd_show)

    s = sub.add_parser("scope", help="a Markdown briefing of one tag")
    s.add_argument("--scope", default=None, choices=SCOPES)
    s.add_argument("tag")
    s.set_defaults(func=_cmd_scope)

    s = sub.add_parser("expired", help="entries past their expiry date")
    s.add_argument("--days", type=int, default=0, help="also the entries that expire in the next N days")
    s.set_defaults(func=_cmd_expired)

    s = sub.add_parser("export", help="the facts fit to leave as a dataset, one JSON object per line")
    s.add_argument("--out", required=True, help="the JSON Lines file to write")
    s.add_argument("--scope", default="tcp", help="tcp or hcs; empty for both")
    s.add_argument("--grade", action="append", default=[], help="a grade to export (default: live, contract, docs)")
    s.add_argument("--tag", action="append", default=[], help="only entries with one of these tags")
    s.add_argument("--include-expired", action="store_true", help="also entries past their expiry, marked expired")
    s.add_argument("--force", action="store_true", help="replace an existing output file")
    s.set_defaults(func=_cmd_export)

    s = sub.add_parser("import", help="the facts of a TCP Facts release (facts.jsonl or the zip) into this knowledge base")
    s.add_argument("--update", action="store_true",
                   help="replace an entry that came from the same dataset and has an older check date")
    s.add_argument("--release", default=None, help="the label recorded in the source (default: the date of the release)")
    s.add_argument("--dry-run", action="store_true", help="count what would happen and write nothing")
    s.add_argument("file", type=Path, help="facts.jsonl of a release, or its zip")
    s.set_defaults(func=_cmd_import)

    s = sub.add_parser("review", help="the facts of the built dataset added or amended since the last release, "
                                      "with source and grade; the mark awb dataset put needs")
    s.add_argument("--out", type=Path, default=None, help="where the built datasets are (default: <shared>/datasets)")
    s.add_argument("--date", default=None, help="the dataset of that date (default: the newest)")
    s.set_defaults(func=_cmd_review)

    from awb import demand, factstats, inquiries

    factstats.add_parsers(sub)
    demand.add_parsers(sub)
    inquiries.add_parsers(sub)

    s = sub.add_parser("migrate-expiry", help="drop the time expiry of the facts that hold until a reason; the "
                                              "short-lived ones (prices, availability, stock, flavor lists, quotas) keep it")
    s.add_argument("--dry-run", action="store_true", help="print what would change and write nothing")
    s.add_argument("--go", action="store_true", help="write the change")
    s.set_defaults(func=_cmd_migrate_expiry)

    s = sub.add_parser("index", help="write INDEX.md again")
    s.set_defaults(func=_cmd_index)

    s = sub.add_parser("verify", help="check entry files with the checks of add (the commit hook runs --staged)")
    s.add_argument("--staged", action="store_true", help="check every entry a commit carries")
    s.add_argument("--repo", type=Path, default=None, help="the repository for --staged (default: the current one)")
    s.add_argument("paths", nargs="*", type=Path, help="entry files")
    s.set_defaults(func=_cmd_verify)
    return ap


def main(argv: list[str] | None = None) -> int:
    """`awb kb ...`. Exit 0 ok, 1 refused or expired entries found, 2 usage or error."""
    ap = _parser()
    try:
        args = ap.parse_args(argv)
    except SystemExit as exc:
        return exc.code if isinstance(exc.code, int) else 2
    func = getattr(args, "func", None)
    if func is None:
        ap.print_usage(sys.stderr)
        return 2
    try:
        return func(args, date.today())
    except KBError as err:
        print("awb kb: %s" % err, file=sys.stderr)
        return 2
    except OSError as err:
        print("awb kb: %s (operating system error)" % type(err).__name__, file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
