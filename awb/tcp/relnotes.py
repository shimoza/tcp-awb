"""The release notes of T Cloud Public (TCP) where a question is answered and a fact is checked.

`awb mirror rn` keeps the notes under <mirrors>/release-notes/ (awb/tcp/mirror.py). This module reads them, read only,
for the commands that answer from checked facts, so that no answer misses a note that is newer than its fact:

- `under(entry)`: the notes under a hit of `awb kb find` and `awb kb show`. They name a service of the fact, touch
  its subject and are dated after what carries it (`carried`).
- `search(question)`: the block "release notes" of `awb kb find`, the best notes for the question, with the end of a
  flavor or a service first. A note is an announcement and never a checked fact.
- `flavor_end`, `ends_for`, `check_lines`: what a note takes out of sale, for `awb service check` and the flavor
  choice of `awb migrate map`. The flavors, the date and the regions are read from the note, no list is kept here.
- `hint(entry)`: the newer notes on the service, for the writer of `awb kb add` and `awb kb amend`.

Monthly image patches and worker node image updates never count (`ROUTINE_RE`). A mirror that is missing or cannot be
read gives nothing: no error and no word that nothing is newer. One older than MAX_AGE_DAYS is named (`age_line`).
"""
from __future__ import annotations

import functools
import math
import re
import unicodedata
from dataclasses import dataclass
from datetime import date, timedelta
from pathlib import Path

from awb import jsonlimit, kb, offered
from awb.tcp import mirrorpaths

SHOWN = 3
"""Notes under one fact and in one hint."""
FOUND = 5
"""Notes in the block of a search."""
MAX_AGE_DAYS = 7
"""A mirror read longer ago than this is named in the output of a search."""
HINT_DAYS = 90
"""The documentation follows a release note late: for a fact that is not live and names no state of its source, the
writer is shown the notes of this many days before his check."""
NOTE_BYTES = 64 * 1024
BLOCK_HEAD = "release notes (announcements of TCP, not checked facts):"

ROUTINE_RE = re.compile(r"(?i)\bimage\s+(?:security|sicherheits)|\bworker[ -]nodes?[ -]images?\b")
_ID_RE = re.compile(r"[0-9]{4}-[0-9]{2}-[0-9]{2}-[a-z0-9][a-z0-9._-]{0,150}")
_KINDS = (
    ("end of life", re.compile(r"(?i)\bend[- ]of[- ]li[fv]e\b|\bEOL\b|\bshut ?down\b|\bswitched off?\b|\bdecommission|"
                               r"\bdiscontinu|\bretir(?:e|es|ed|ing|ement)\b")),
    ("end of sale", re.compile(r"(?i)\bend[- ]of[- ]sales?\b|\bEOS\b|\bdisabl(?:ed|ing)\b")),
    ("end of maintenance", re.compile(r"(?i)\bend[- ]of[- ]maintenance\b|\bEOM\b")),
    ("end of service", re.compile(r"(?i)\bend[- ]of[- ]service\b|\bno longer (?:be )?(?:supported|available|offered)\b")),
)
_LATER_RE = re.compile(r"(?i)\b(?:postponed|extended|extension)\b")
_REGION_RE = re.compile(r"(?i)\beu-(?:de|nl|ch2)\b")
_MONTHS = ("january", "february", "march", "april", "may", "june", "july", "august", "september", "october",
           "november", "december")
_MONTH = r"(?P<%s>" + "|".join(_MONTHS) + r")"
_DATE_RE = re.compile(
    r"(?i)\b(?:(?P<iso>[0-9]{4}-[0-9]{2}-[0-9]{2})"
    r"|(?P<d1>[0-9]{1,2})\.(?P<m1>[0-9]{1,2})\.(?P<y1>[0-9]{4}|[0-9]{2})"
    r"|(?P<a>[0-9]{1,2})/(?P<b>[0-9]{1,2})/(?P<y2>[0-9]{4})"
    r"|(?P<d3>[0-9]{1,2})(?:st|nd|rd|th)?\s+(?:of\s+)?" + _MONTH % "m3" + r",?\s+(?P<y3>[0-9]{4})"
    r"|" + _MONTH % "m4" + r"\s+(?P<d4>[0-9]{1,2})(?:st|nd|rd|th)?,?\s+(?P<y4>[0-9]{4}))\b")
_FAMILY = r"[a-z]{1,4}[0-9]{1,2}[a-z]{0,2}"
_FAMILY_RE = re.compile(r"(?<![\w.-])(" + _FAMILY + r")(?!\w|\.\w)")
_FLAVOR_RE = re.compile(r"(?<![\w.-])(" + _FAMILY + r")\.([a-z0-9]+)\.([0-9]{1,2})(?![0-9a-z])")
_RATIO_RE = re.compile(r"(?<![\d:.])1:([0-9]{1,2})(?![\d:])")
_NAME_RE = re.compile(r"(" + _FAMILY + r")(?:\.[a-z0-9]+\.([0-9]{1,2})(?:[._-][\w.-]*)?)?(?:\s+1:([0-9]{1,2}))?")
FLAVOR_SERVICES = {"elasticcloudserv", "dedicathost"}      # offered.key of the services whose notes name flavors
TAG_SERVICES = {"esw": "Enterprise Switch", "dataarts": "DataArts Studio", "gaussdb": "TaurusDB"}
"""Tags of rules/tags.txt that are no name or short name of their service in rules/services.tsv."""

# the day a source was as it is cited: "docs mirror of D", "pull of D", "API reference state of D", "revision D"
_STATE_RE = re.compile(r"(?i)\b(?:mirror|pull|state|revision|revised|rev\.?)[\s(:]+(?:of\s+|from\s+|on\s+)?"
                       r"([0-9]{4}-[0-9]{2}-[0-9]{2}|[0-9]{2}\.[0-9]{2}\.[0-9]{4})\b")

def _word_list(text: str) -> frozenset[str]:
    """The words with the forms `kb.words` gives them."""
    return frozenset(text.split()) | kb.plain_words(text)


# words every note has: they make no subject
STOP = _word_list("""
    support supported supporting available availability announce announced announcement release released releasing
    general generally offer offered offering add added introduce introduced introducing provide provided enable enabled
    allow allowed update updated upgrade upgraded new now news feature function functionality improve improved
    improvement change changed launch launched ready free public beta part minor version latest final reminder
    region all service cloud platform customer user use used using tcp otc telekom open please learn more note
    end life live sale eol eos eom reach retire retirement retired decommission decommissioning discontinue discontinued
    postponed extended extension maintenance reached possible further longer no not will be does can could should would
    we our us you your they following further information existing create created creating date start starting day month
    january february march april may june july august september october november december eu de nl
    der die das fur und ist sind neu neue neuen verfugbar neu order still get have
    """)
# words of a whole area: one of them alone is no shared subject
WEAK = _word_list("""
    flavor flavour instance cluster node console image server type api size region az network data management storage
    disk database compute virtual machine purpose performance account tenant project resource group list name value
    field page request call parameter option default time number limit quota key policy rule configuration access
    connection address standard set system memory generation family high engine software tool file
    operation security application gateway test second minute hour id enterprise turbo old linux windows driver vcpu
    subnet traffic load balancer vpc direct connect interface virtual kubernetes policies tools range exist integration
    shared private public metadata through against selected
    """)


@dataclass(frozen=True, eq=False)
class Note:
    id: str
    date: str
    title: str
    text: str
    link: str
    services: tuple[str, ...]
    types: tuple[str, ...]

    @property
    def kind(self) -> str:
        """What the note ends (a name of _KINDS), empty for every other note. The title decides; the text only for a
        note the site files under its retirements, since a note may speak of an end in passing."""
        for text in (self.title, self.text if any("retire" in t.lower() for t in self.types) else ""):
            hits = [(m.start(), name) for name, rx in _KINDS for m in [rx.search(text)] if m]
            if hits:
                return min(hits)[1]
        return ""

    @property
    def ends(self) -> str:
        """The day of the end, as the text or else the title gives it; empty when neither names one."""
        return first_date(self.text) or first_date(self.title)

    @property
    def regions(self) -> tuple[str, ...]:
        """The regions the note names; empty when it names none or all."""
        both = "%s %s" % (self.title, self.text)
        return tuple(sorted({m.group().upper() for m in _REGION_RE.finditer(both)}))


@dataclass(frozen=True)
class Notes:
    items: tuple[Note, ...]            # newest first, the routine ones left out


@dataclass(frozen=True)
class End:
    kind: str
    date: str
    note: Note
    regions: tuple[str, ...]
    ratio: str = ""                    # "8" when the note takes only the 1:8 sizes

    def over(self, today: str | None = None) -> bool:
        return bool(self.date) and self.date <= (today or date.today().isoformat())

    def words(self) -> str:
        return "%s %s (release note of %s)" % (self.kind, self.date or "without a date", self.note.date)


# --------------------------------------------------------------------------- reading


def _plain(text) -> str:
    """Text of a public page as one printable line."""
    if not isinstance(text, str):
        return ""
    return " ".join((text if text.isprintable() else "".join(c if c.isprintable() else " " for c in text)).split())


def _strings(value) -> tuple[str, ...]:
    return tuple(_plain(v) for v in value if isinstance(v, str)) if isinstance(value, list) else ()


def _read(path: Path) -> Note | None:
    try:
        with open(path, encoding="utf-8") as fh:
            d = jsonlimit.loads(fh.read(NOTE_BYTES))
        date.fromisoformat(d["date"])
    except (OSError, ValueError, KeyError, TypeError, RecursionError):
        return None
    link = d.get("link") if isinstance(d.get("link"), str) else ""
    if not re.fullmatch(r"https://[!-~]+", link) or not _plain(d.get("title")):
        return None
    return Note(path.stem, d["date"], _plain(d["title"]), _plain(d.get("text")), link, _strings(d.get("services")),
                _strings(d.get("types")))


@functools.lru_cache(maxsize=4)
def _load(folder: str, stamp: tuple) -> Notes | None:
    base = Path(folder)
    found = [_read(base / mirrorpaths.RN / "notes" / (nid + ".json")) for nid in mirrorpaths.load_rn_index(base)["notes"]
             if _ID_RE.fullmatch(nid)]
    items = sorted((n for n in found if n and not ROUTINE_RE.search(n.title)), key=lambda n: (n.date, n.id),
                   reverse=True)
    return Notes(tuple(items)) if items else None


def load(base: Path | None = None) -> Notes | None:
    """The notes of the mirror without the routine ones, None when there are none to read. Never raises."""
    try:
        base = base or mirrorpaths.root()
        st = (base / mirrorpaths.RN / mirrorpaths.INDEX).stat()
        return _load(str(base), (st.st_mtime_ns, st.st_size, st.st_ino))
    except (OSError, ValueError, AttributeError, TypeError, RecursionError):
        return None


def age_line(base: Path | None = None) -> str:
    """The line on a mirror older than MAX_AGE_DAYS, empty for a fresh one and for none."""
    try:
        days = mirrorpaths.rn_age(base or mirrorpaths.root())
    except (OSError, AttributeError, TypeError, RecursionError):
        return ""
    if days is None or days <= MAX_AGE_DAYS:
        return ""
    return ("the release notes here are %d days old: a newer note may be missing (awb mirror rn, owner side)" % days)


# --------------------------------------------------------------------------- the words and the services


def first_date(text: str) -> str:
    """The first full date in `text` as YYYY-MM-DD, empty without one. A date with slashes is read by the part that
    can only be the day; one that could be either is passed over."""
    for m in _DATE_RE.finditer(text):
        g = m.groupdict()
        if g["iso"]:
            y, mo, d = g["iso"].split("-")
        elif g["d1"]:
            y, mo, d = g["y1"] if len(g["y1"]) == 4 else "20" + g["y1"], g["m1"], g["d1"]
        elif g["a"]:
            a, b = int(g["a"]), int(g["b"])
            if a <= 12 and b <= 12 and a != b:
                continue
            y, mo, d = g["y2"], *((a, b) if a <= 12 else (b, a))
        elif g["d3"]:
            y, mo, d = g["y3"], _MONTHS.index(g["m3"].lower()) + 1, g["d3"]
        else:
            y, mo, d = g["y4"], _MONTHS.index(g["m4"].lower()) + 1, g["d4"]
        try:
            return date(int(y), int(mo), int(d)).isoformat()
        except ValueError:
            continue
    return ""


@functools.lru_cache(maxsize=1)
def _catalog() -> offered.Catalog:
    return offered.load()


@functools.lru_cache(maxsize=1)
def _short_tags() -> frozenset[str]:
    """The names of two letters that name a service: only those that are tags of the knowledge base (er, dc, as)."""
    return frozenset(t for t in kb.known_tags() if len(t) == 2)


@functools.lru_cache(maxsize=1024)
def _forms(name: str) -> tuple[str, ...]:
    """Every name of the service a note is tagged with: the ones of the catalogue, or for a service that is not in
    it the name itself, its part in brackets and its initials."""
    out: list[str] = []
    for part in name.split(" / "):
        short = re.search(r"\(([^)]+)\)", part)
        plain = re.sub(r"\s*\([^)]*\)", "", part).strip()
        found = []
        for n in (part, plain, short.group(1) if short else "", re.sub(r"\s+Service$", "", plain)):
            found = found or (_catalog().find(n) if n else [])
        if found:
            out += [f for s in found for f in s.forms()]
        elif offered.norm(part) != "news for users":
            out += [plain] + ([short.group(1)] if short else [])
            initials = "".join(w[0] for w in plain.split() if w[0].isupper())
            out += [initials] if len(initials) >= 3 else []
    return tuple(dict.fromkeys(f for f in out if len(f) > 2 or f.lower() in _short_tags()))


@functools.lru_cache(maxsize=4096)
def _note_forms(n: Note) -> tuple[str, ...]:
    return tuple(dict.fromkeys(f for s in n.services for f in _forms(s)))


@functools.lru_cache(maxsize=4096)
def _keys(forms: tuple[str, ...]) -> frozenset[str]:
    return frozenset(offered.key(f) for f in forms)


class _Named:
    """Which service names a text and its tags carry."""

    def __init__(self, text: str, tags=(), *, question: bool = False):
        self.padded = " %s " % offered.norm(text)
        upper = re.findall(r"(?<![A-Za-z0-9])[A-Z][A-Za-z0-9]+(?![A-Za-z0-9])", text)
        self.capitals = {w for w in upper if len(w) >= 3 or question}
        self.lower = {w for w in self.padded.split() if len(w) >= 3} if question else set()
        self.tags = set()
        for t in tags:
            self.tags |= {offered.key(t), offered.key(TAG_SERVICES.get(t, t)), offered.key(t.split("-")[0])}

    def __call__(self, forms: tuple[str, ...]) -> bool:
        if self.tags & _keys(forms):
            return True
        for f in forms:
            if f.isupper() and " " not in f:
                if f in self.capitals or f.lower() in self.lower:
                    return True
            elif " %s " % offered.norm(f) in self.padded:
                return True
        return False


_PURE_RE = re.compile(r"v?[0-9]+|[0-9]+(?:[.\-_/][0-9]+){2,}")      # a number or a date; a version such as 3.4 stays


@functools.lru_cache(maxsize=8192)
def _name_words(services: tuple[str, ...]) -> frozenset[str]:
    """The words of the services a note is tagged with and their short names. A word that sets one mode of a service
    apart, such as Classic, is not among them: it is what the note is about."""
    short = [f for s in services for f in _forms(s) if f.isupper()]
    return frozenset().union(*(kb.words(x) for x in (*services, *short)))


@functools.lru_cache(maxsize=8192)
def _topic(text: str, services: tuple[str, ...]) -> frozenset[str]:
    """The words of `text` that say what it is about: no stop word, no number or date, no name of `services`."""
    names = _name_words(services)
    return frozenset(w for w in kb.plain_words(unicodedata.normalize("NFKC", text).lower()) - names if w not in STOP and not _PURE_RE.fullmatch(w)
                     and not _REGION_RE.fullmatch(w))


def _lines(words) -> set[str]:
    """The version lines among `words`: v1.36 and 1.35 are both of the line 1."""
    return {m.group(1) for w in words for m in [re.fullmatch(r"v?([0-9]+)\.[0-9]+", w)] if m}


def _shared(n: Note, words: set[str] | frozenset[str]) -> float:
    """How much of the subject of a note `words` carry: 1 and more when they touch it. One word of its title is
    enough, two of its text, and a word of WEAK counts a half of that. A new version in the title touches a text
    that speaks of the versions and names another one of the same line (1.35 and 1.36)."""
    if "version" in words and _lines(_topic(n.title, n.services)) & _lines(words):
        return 1.0
    title = _topic(n.title, n.services) & words
    text = (_topic(n.text, n.services) & words) - title
    title -= {kb._stem(w) for w in title}      # a word and its stem are one word
    text -= {kb._stem(w) for w in text | title}
    return sum(0.5 if w in WEAK else 1.0 for w in title) + sum(0.25 if w in WEAK else 0.5 for w in text)


# --------------------------------------------------------------------------- newer than a fact


def _iso(text: str) -> str:
    return "-".join(reversed(text.split("."))) if "." in text else text


def states(e: kb.Entry) -> list[str]:
    """The days the source of a fact stood as it is cited, from the source line and the statement."""
    return [_iso(d) for t in (e.source, e.statement) for d in _STATE_RE.findall(t)]


def carried(e: kb.Entry) -> str:
    """The day a fact rests on: its check, or for one that is not live the older state of the source it names. A
    documentation page read today in a mirror of last month says nothing about this month."""
    return min([e.checked] + (states(e) if e.grade != "live" else []))


def _cites(e: kb.Entry, n: Note) -> bool:
    """True when the fact names the note: its address, or "release note" with its date."""
    text = " ".join((e.source, e.statement) + tuple(e.tried))
    slug = n.link.rstrip("/").rsplit("/", 1)[-1]
    if re.search(r"release-notes/%s(?![\w-])" % re.escape(slug), text) or n.id in text:
        return True
    return bool(re.search(r"(?i)release notes?\b[^;.]{0,40}\b%s\b" % re.escape(n.date), text))


def newer(e: kb.Entry, rn: Notes | None) -> list[Note]:
    """The notes that a fact may have missed: on its service and its subject, dated after what it rests on, newest
    first. A note the fact names is known to it."""
    if rn is None or e.scope != "tcp" or e.is_retired:
        return []
    since = carried(e)
    named, words = _Named(e.statement, e.tags), kb.words(e.statement) | kb.words(" ".join(e.tags))
    out = []
    for n in rn.items:
        if n.date <= since:
            break
        if named(_note_forms(n)) and _shared(n, words) >= 1 and not _cites(e, n):
            out.append(n)
    return out


def _where(n: Note) -> str:
    """The regions of a note that its title does not say already."""
    left = [r for r in n.regions if r not in n.title.upper()]
    return " (%s)" % ", ".join(left) if left else ""


def under(e: kb.Entry, rn: Notes | None, seen: set[str] | None = None) -> list[str]:
    """The lines under a fact. A note in `seen` was written out under a fact above and is named by its date."""
    lines, above = [], []
    for n in newer(e, rn)[:SHOWN]:
        if seen is not None and n.id in seen:
            above.append(n.date)
            continue
        lines.append("    newer release note %s: %s%s %s" % (n.date, n.title, _where(n), n.link))
        if seen is not None:
            seen.add(n.id)
    if above:
        lines.append("    newer release note named above: %s" % ", ".join(above))
    return lines


def hint(e: kb.Entry, rn: Notes | None) -> list[str]:
    """For the writer of a fact on availability or of a negative: the notes on its service after what it rests on,
    those on its subject first."""
    if rn is None or e.scope != "tcp" or not (e.cls == "availability" or e.negative):
        return []
    since = carried(e)
    if e.grade != "live" and not states(e):
        since = (date.fromisoformat(e.checked) - timedelta(days=HINT_DAYS)).isoformat()
    named, words = _Named(e.statement, e.tags), kb.words(e.statement)
    found = [n for n in rn.items if n.date > since and named(_note_forms(n))]
    if any(_cites(e, n) for n in found):       # the writer has been there
        return []
    found.sort(key=lambda n: _shared(n, words) < 1)
    if not found:
        return []
    more = " (%d of %d)" % (SHOWN, len(found)) if len(found) > SHOWN else ""
    return ["look at the newer release notes on this service%s before the fact is used:" % more] + [
        "  %s  %s%s  %s" % (n.date, n.title, _where(n), n.link) for n in found[:SHOWN]]


# --------------------------------------------------------------------------- the end of a flavor or a service


@functools.lru_cache(maxsize=4096)
def _flavors(n: Note) -> tuple[frozenset[str], frozenset[str], str]:
    """What an end note of a server service names: whole flavors, families and the ratio ("8" for 1:8)."""
    if not n.kind or not FLAVOR_SERVICES & _keys(_note_forms(n)):
        return frozenset(), frozenset(), ""
    both = "%s %s" % (n.title, n.text)
    whole = frozenset(m.group() for m in _FLAVOR_RE.finditer(both))
    ratio = _RATIO_RE.search(both)
    return whole, frozenset(_FAMILY_RE.findall(both)), ratio.group(1) if ratio else ""


def _hits_flavor(n: Note, family: str, ratio: str, name: str) -> bool:
    whole, families, only = _flavors(n)
    if whole:
        return name in whole
    return family in families and not (only and ratio and only != ratio)


def flavor_end(name: str, rn: Notes | None, region: str = "") -> End | None:
    """The end a note sets for a flavor (s3.large.8), a family (s3) or a family with its ratio ("s3 1:8"): one that
    is over before one to come, else the newest. A note that names other regions than `region` does not count, and
    a note that postpones an end replaces the older ones."""
    m = _NAME_RE.fullmatch(name.strip().lower())
    if rn is None or not m:
        return None
    family, ratio = m.group(1), m.group(2) or m.group(3) or ""
    ends = []
    for n in rn.items:
        if not _hits_flavor(n, family, ratio, name.strip().lower()):
            continue
        if region and n.regions and region.upper() not in n.regions:
            continue
        ends.append(End(n.kind, n.ends, n, n.regions, "" if ratio else _flavors(n)[2]))
        if _LATER_RE.search("%s %s" % (n.title, n.text)):
            break
    return next((e for e in ends if e.over()), ends[0] if ends else None)


def ends_for(region: str, rn: Notes | None = None):
    """The function `awb migrate map` asks for each flavor: its End in `region` or None."""
    rn = rn or load()
    return functools.lru_cache(maxsize=None)(lambda name: flavor_end(name, rn, region))


def _marked(n: Note) -> str:
    end = "%s%s: " % (n.kind.upper(), " " + n.ends if n.ends else "") if n.kind else ""
    return "  %s  %s%s%s  %s" % (n.date, end, n.title, _where(n), n.link)


def check_lines(name: str, rn: Notes | None) -> tuple[list[str], bool | None]:
    """For `awb service check NAME`: the lines on what the notes end and, when NAME is a flavor a note ends, whether
    it is over (None for a service or a name no note ends)."""
    if rn is None:
        return [], None
    end = flavor_end(name, rn)
    if end:
        what = "%s%s: %s%s" % (name, ", the 1:%s sizes" % end.ratio if end.ratio else "", end.words(),
                               " in %s" % ", ".join(end.regions) if end.regions else "")
        return ["%s. Never propose it without that word. %s" % (what, end.note.link)], end.over() and not end.ratio
    named = _Named(name, (name,), question=True)
    found = [n for n in rn.items if n.kind and named(_note_forms(n))]
    if not found:
        return [], None
    # the end of the whole service first, then the newest ends inside it
    found.sort(key=lambda n: bool(_topic(n.title, n.services)))
    return ["  release notes that end this service or a part of it (the title says which):"] + [
        "  " + _marked(n) for n in found[:SHOWN]], None


# --------------------------------------------------------------------------- the search


def search(question: str, rn: Notes | None) -> list[Note]:
    """The notes for a question, best first, at most FOUND. A question that names a service gets the notes of that
    service on its subject; one that names none gets the notes that carry half of its words by weight. An end comes
    first when the question names its service or its flavor."""
    if rn is None:
        return []
    question = kb._PLATFORM_RE.sub(" ", question)
    named = _Named(question, question=True)
    asked = {n.id for n in rn.items if named(_note_forms(n))}
    flavors = [(m.group(1), m.group(3), m.group()) for m in _FLAVOR_RE.finditer(question.lower())]
    ratio = _RATIO_RE.search(question)
    flavors += [(f, ratio.group(1) if ratio else "", f) for f in _FAMILY_RE.findall(question.lower())]
    names = set().union(*(_name_words(n.services) for n in rn.items if n.id in asked))
    units = [u for u in kb.concepts(question) if not u & (STOP | kb._QUERY_STOP) and not u & names
             and not all(_PURE_RE.fullmatch(w) for w in u)]
    # the notes of another service cannot answer a question that names its own, so they are not even read
    pool = [n for n in rn.items if not asked or n.id in asked or n.kind and flavors]
    words = {n.id: _topic(n.title, ()) | _topic(n.text, ()) for n in pool}
    size = len(pool) or 1
    weight = [math.log(size / (1 + sum(1 for w in words.values() if u & w))) + 1.0 for u in units]
    weight = [max(w, 0.1) for w in weight]
    total = sum(weight)
    out = []
    for n in pool:
        got = sum(w for u, w in zip(units, weight) if u & words[n.id])
        ended = bool(n.kind) and any(_hits_flavor(n, *f) for f in flavors)
        if n.id in asked:
            whole = bool(n.kind) and not _topic(n.title, n.services)
            hit = not units or whole or got >= total / 4 or _shared(n, set().union(*units)) >= 1
        else:
            hit = bool(units) and not asked and got >= total / 2
        if hit or ended:
            first = bool(n.kind) and (ended or n.id in asked)
            out.append((not ended, not first, -got, -date.fromisoformat(n.date).toordinal(), n.id, n))
    return [t[-1] for t in sorted(out, key=lambda t: t[:-1])[:FOUND]]


def block(question: str, rn: Notes | None) -> list[str]:
    """The block "release notes" of a search, empty when no note answers."""
    found = search(question, rn)
    return [BLOCK_HEAD] + [_marked(n) for n in found] if found else []
