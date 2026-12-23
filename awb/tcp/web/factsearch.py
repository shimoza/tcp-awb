"""The search of the Knowledge page: the obvious question of a reader finds its fact.

`awb kb find` ranks by the words a session types. A person at the page asks "maximum disk size RDS PostgreSQL", and the
fact that answers says "capped at 4 TB of storage". So a word of the question also counts, a little less, when the
fact says the same thing with another everyday word (GROUPS), and a fact whose tags name a service of the question
goes before one that only mentions it. The order is the mean of both rankings, so an exact word search stays as good
as it was. Reads the knowledge base only; no model, no network.
"""
from __future__ import annotations

import math
import re
from pathlib import Path

from awb import codes

LIMITS, ROOM = 0, 2
GROUPS = (
    ("maximum", "max", "maximal", "biggest", "largest", "highest", "limit", "limited", "cap", "capped", "quota"),
    ("minimum", "min", "minimal", "smallest", "lowest"),
    ("disk", "storage", "volume", "size", "capacity"),
    ("price", "cost", "charge", "billing", "billed", "fee"),
    ("retention", "retain", "kept", "keep", "expire"),
    ("region", "location", "availability", "available", "offered"),
    ("postgresql", "postgres", "pg"),
    ("mssql", "sqlserver"),
    ("switzerland", "swiss", "ch2"),
    ("netherlands", "dutch", "nl"),
)
"""Everyday words that ask for the same thing, for the search of the page alone: too broad for rules/kb-synonyms.txt,
which every session's search reads."""
SAME = 0.85                     # another word of the group, against 1 for the word itself
TAG = 0.15                      # a tag of the fact names a service the question names
WEAK = 0.45                     # a fact below this share of the best score is left out: it only shares a word
AMOUNT = 0.5                    # the question asks how much room there is and the fact gives an amount of it
_AMOUNT_RE = re.compile(r"(?<![\w.])\d[\d,.]*\s?(?:GiB|GB|TiB|TB|PiB|PB)(?![\w/])")
_ID_RE = re.compile(r"(?i)\b%s\b" % codes.KB_WIDE)
_FILLER = frozenset("""what which how why who when where much many can could may do does did is are be an am my our your
    we you they there i it its have has get use please big long between""".split())
"""Words of a question that say nothing about the fact it looks for ("how big can", "is there")."""


def _groups():
    from awb import kb

    return [frozenset().union(*(kb.words(w) for w in group)) for group in GROUPS]


def find(text: str, where: Path | None = None) -> list[tuple[float, object, list[str]]]:
    """(score, entry, words of the question the entry has no word for), best first; entries without any match are
    left out. A retired entry never comes."""
    from awb import kb

    ids = {i.upper() for i in _ID_RE.findall(text)}
    if ids:                                      # an id is a name: the entry itself and nothing that looks like it
        return [(1.0, e, []) for e in kb.load(where) if e.id in ids and not e.is_retired]
    how_much = bool(re.search(r"(?i)\bhow (?:big|large|much|many)\b", text))
    asked = re.sub(r"[A-Za-z]+(?![\w.-])", lambda m: " " if m.group(0).lower() in _FILLER else m.group(0), text)
    if how_much:
        asked += " maximum"
    asked = asked if kb.concepts(asked) else text
    groups = _groups()
    units, labels = [], []
    for u in kb.concepts(asked):                 # "disk size" asks for one thing: one unit per group
        mate = next((i for i, other in enumerate(units) if any(g & u and g & other for g in groups)), None)
        if mate is None:
            units.append(u)
            labels.append(max(u, key=len))
        else:
            units[mate] |= u
    base = {e.id: score for score, e in kb.find(asked, where=where)}
    if not units:
        return []
    amount = all(any(groups[g] & u for u in units) for g in (LIMITS, ROOM))
    same = [frozenset().union(*(g for g in groups if g & u)) for u in units]
    entries = [e for e in kb.load(where) if not e.is_retired]
    sets = [(e, kb.words(e.statement) | kb.words(" ".join(e.tags)), {t.lower().split("-")[0] for t in e.tags})
            for e in entries]
    total = len(sets) or 1
    weight = [math.log(total / (1 + sum(1 for _, words, _ in sets if u & words))) + 1.0 for u in units]
    known = set().union(*(tags for _, _, tags in sets)) if sets else set()
    named = [t for t in known if any(t in u for u in units)]
    out = []
    for e, words, tags in sets:
        got, missing = 0.0, []
        for u, s, w, label in zip(units, same, weight, labels):
            if u & words:
                got += w
            elif s & words:
                got += SAME * w
            else:
                missing.append(label)
        if got:
            mine = got / sum(weight) + (TAG if any(t in tags for t in named) else 0.0)
            if amount and _AMOUNT_RE.search(e.statement):
                mine += AMOUNT
            out.append(((mine + base.get(e.id, 0.0)) / 2, e, missing))
    out.sort(key=lambda r: (-r[0], [-ord(c) for c in r[1].checked], r[1].id))
    return [r for r in out if r[0] >= WEAK * out[0][0]]
