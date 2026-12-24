"""The new prices the service description announces, beside the price API (2026-12-24).

The service description is the text of the contract. A coming price stands there under the present one:

    NAT Gateway xlarge            9.20        9.20
                                  from        from
                            01.12.2026: 01.12.2026:
                              0.599000    0.599000

On its day the new value holds, while the public price API may still serve the old one: since 2026-12-01 up to 15
times too much for a NAT gateway. This module reads those rows from the text of the mirror (`awb mirror`, pdftotext
-layout) and says which API record one of them is about.

Reading is conservative: a row that is not read with certainty is left out, never guessed. Read is only a table whose
head names nothing but the name, a charging unit, a tier and the region columns, with the hourly or monthly price of
EU-DE and EU-NL first; of a row only the values under these two; a tier only when it says n. a. The machine tables
(vCPU, operating system), a tiered price, a row broken by a page and a new price without an old one stay out.
A record matches only when its name is the name of the row and its PAYG value is the old value of its region, so an
API that has taken over the new price matches nothing and nothing is said.

Loaded by name from awb/tcp/price.py (deploy.DYNAMIC): no unit of the host needs it.
"""
from __future__ import annotations

import datetime
import re
from dataclasses import dataclass, field
from decimal import Decimal
from pathlib import Path

from awb.tcp import mirror

NOT_READ = "service description not read"
REGIONS = ("eu-de", "eu-nl")                    # the first two value columns of a table that is read
MAX_TEXT = 20_000_000
MAX_SHIFT = 9                                   # characters between the middle of a value and of the date under it

_NUMBER = r"\d{1,3}(?:,\d{3})+\.\d+|\d+\.\d+"
_CELL_RE = re.compile(r"(?<!\S)(?:%s|n\.\s?a\.)(?!\S)" % _NUMBER)
_NEW_RE = re.compile(r"(?<!\S)(?:%s)(?!\S)" % _NUMBER)
_FROM_RE = re.compile(r"(?<!\S)from(?!\S)")
_DATE_RE = re.compile(r"(?<!\S)(\d{2})\.(\d{2})\.(\d{4}):(?!\S)")
_SECTION_RE = re.compile(r"^\s{0,3}(\d+(?:\.\d+)+)\s{2,}(\S.*?)\s*$")
_HEAD_RE = re.compile(r"^\s*Name\s{2,}(\S.*?)\s*$")
_HEAD_CELLS_RE = re.compile(r"^(charging\s{2,})?(Tier\s{2,})?((?:(?:price EU-|EU-DE|EU-NL)(?:\s+|$)){2,})$")
_REVISION_RE = re.compile(r"Last revised:\s*(\d{2})\.(\d{2})\.(\d{4})")


@dataclass(frozen=True)
class Announced:
    """One row of the text with one effective date."""
    name: str
    date: datetime.date
    prices: dict                                # region -> (old, new), only the regions the text announces
    section: str


@dataclass(frozen=True)
class Hit:
    """An announced price that is about one API record."""
    name: str
    old: Decimal
    new: Decimal
    date: datetime.date
    revision: str
    section: str

    def passed(self, today: datetime.date) -> bool:
        return self.date <= today

    def line(self, today: datetime.date) -> str:
        """The sentence for a person."""
        if self.passed(today):
            return ("%s: the service description of %s gives %s from %s, the API still has %s: take %s"
                    % (self.name, self.revision, self.new, self.date, self.old, self.new))
        return "%s: %s until %s, then %s (service description %s)" % (self.name, self.old, self.date, self.new,
                                                                      self.revision)

    def priced_line(self, today: datetime.date) -> str:
        """The note on a line that was priced with the API value."""
        if self.passed(today):
            return ("priced with the outdated API value %s: the service description of %s gives %s from %s"
                    % (self.old, self.revision, self.new, self.date))
        return "%s until %s, then %s (service description %s)" % (self.old, self.date, self.new, self.revision)

    def summary(self, today: datetime.date) -> dict:
        passed = self.passed(today)
        return {"old": str(self.old), "new": str(self.new), "from": self.date.isoformat(), "in_force": passed,
                "take": str(self.new if passed else self.old), "revision": self.revision, "section": self.section}


@dataclass
class Contract:
    revision: str | None = None                 # YYYY-MM-DD, None: not read
    rows: list = field(default_factory=list)

    @property
    def read(self) -> bool:
        return self.revision is not None

    def match(self, rec) -> Hit | None:
        """The announced price of a price.Record: the same name and the old value of its region, else None. Two rows
        that fit and say different things are no answer."""
        value = rec.price("PAYG")
        if not self.read or not value or (rec.currency or "EUR") != "EUR":
            return None
        hits = {(r.date, r.prices[rec.region][1]): r for r in self.rows
                if rec.region in r.prices and _key(r.name) == _key(rec.name) and r.prices[rec.region][0] == value}
        if len(hits) != 1:
            return None
        (date, new), row = next(iter(hits.items()))
        return Hit(rec.name, value, new, date, self.revision, row.section)


def _key(name: str) -> str:
    return " ".join((name or "").lower().split())


def _middle(m: re.Match) -> float:
    return (m.start() + m.end()) / 2


def _decimal(text: str) -> Decimal:
    return Decimal(text.replace(",", ""))


@dataclass
class _Head:
    unit: bool
    tier: bool
    columns: int


def _head(line: str, below: str) -> _Head | None:
    """The shape of a table from the line with Name and the line below, or None for a table that is not read."""
    m = _HEAD_RE.match(line)
    cells = _HEAD_CELLS_RE.match(m.group(1)) if m else None
    if not cells:
        return None
    columns = re.findall(r"price EU-|EU-DE|EU-NL", cells.group(3))
    unit = bool(cells.group(1))
    if columns[:2] == ["price EU-", "price EU-"]:
        fine = re.match(r"^\s*(?:unit\s+)?DE in Euro\s+NL in Euro(?:\s|$)", below)
    elif columns[:2] == ["EU-DE", "EU-NL"]:
        fine = re.match(r"^\s*Open\s+Open(?:\s|$)", below)
    else:
        fine = None
    return _Head(unit, bool(cells.group(2)), len(columns)) if fine else None


def _row(line: str, head: _Head):
    """(name, column of the name, the value cells) of a line with values, or None."""
    cells = list(_CELL_RE.finditer(line))
    want = head.columns + (1 if head.tier else 0)
    if len(cells) != want:
        return None
    if head.tier and not cells[0].group(0).startswith("n"):
        return None                             # a tier of its own: which value the record is about is not certain
    left = line[:cells[0].start()]
    if any(line[a.end():b.start()].strip() for a, b in zip(cells, cells[1:])):
        return None
    parts = re.split(r"\s{2,}", left.strip())
    if len(parts) != (2 if head.unit else 1) or not parts[0]:
        return None
    return parts[0], len(left) - len(left.lstrip()), cells[1:] if head.tier else cells


def _announced(lines: list[str], i: int, head: _Head, section: str) -> list[Announced]:
    """The row whose dates stand in line i: its values two lines above, `from` one above, the new values below."""
    if i < 2 or i + 1 >= len(lines):
        return []
    row = _row(lines[i - 2], head)
    if row is None:
        return []
    name, column, cells = row
    froms = list(_FROM_RE.finditer(lines[i - 1]))
    dates = list(_DATE_RE.finditer(lines[i]))
    news = list(_NEW_RE.finditer(lines[i + 1]))
    if not dates or not len(froms) == len(dates) == len(news):
        return []
    # a long name goes on in its own column beside the three lines; nothing else may stand there
    for text, first, found in ((lines[i - 1], froms[0], froms), (lines[i], dates[0], dates), (lines[i + 1], news[0], news)):
        left = text[:first.start()]
        if left.strip():
            if abs(len(left) - len(left.lstrip()) - column) > 1 or re.search(r"\S\s{2,}\S", left):
                return []
            name += " " + left.strip()
        rest = text[first.start():]
        for m in found:
            rest = rest.replace(m.group(0), "", 1)
        if rest.strip():
            return []
    by_date: dict = {}
    taken = set()
    for d, n in zip(dates, news):
        near = sorted(range(len(cells)), key=lambda k: abs(_middle(cells[k]) - _middle(d)))
        k = near[0]
        if k in taken or abs(_middle(cells[k]) - _middle(d)) > MAX_SHIFT or abs(_middle(n) - _middle(d)) > MAX_SHIFT:
            return []
        taken.add(k)
        if k >= len(REGIONS) or cells[k].group(0).startswith("n"):
            continue                            # a reserved column, or no old price to compare with
        try:
            day = datetime.date(int(d.group(3)), int(d.group(2)), int(d.group(1)))
        except ValueError:
            return []
        by_date.setdefault(day, {})[REGIONS[k]] = (_decimal(cells[k].group(0)), _decimal(n.group(0)))
    return [Announced(name, day, prices, section) for day, prices in by_date.items()]


def parse(text: str) -> list[Announced]:
    """Every announced price of the text that is read with certainty."""
    lines = text.replace("\f", "\n").split("\n")
    out: list[Announced] = []
    section, head = "", None
    for i, line in enumerate(lines):
        m = _SECTION_RE.match(line)
        if m:
            section, head = "%s %s" % (m.group(1), " ".join(m.group(2).split())), None
        elif re.match(r"^\s*Name\s{2,}", line):
            head = _head(line, lines[i + 1] if i + 1 < len(lines) else "")
        elif head is not None and _DATE_RE.search(line):
            out += _announced(lines, i, head, section)
    return out


def of_text(text: str) -> Contract:
    m = _REVISION_RE.search(text)
    if not m:
        return Contract()
    return Contract("%s-%s-%s" % (m.group(3), m.group(2), m.group(1)), parse(text))


def load(base: Path | None = None) -> Contract:
    """The announced prices of the mirrored service description; a Contract that is not `read` when there is no
    mirror or no text that can be read."""
    try:
        path = mirror.current_sd(base or mirror.root())
        if path is None or path.stat().st_size > MAX_TEXT:
            return Contract()
        return of_text(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return Contract()
