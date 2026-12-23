"""The service mapping from AWS and Azure to T Cloud Public (TCP) as data for the TCP Facts dataset (item 11 of
the design note of 2026-12-04).

    rules/facts-mapping.tsv   the rows kept by hand: source cloud, source service, its other names, the TCP
                              service or none, the fit, a note, the gap, the fact ids, flavor families
    mapping.jsonl             what a build writes: the rows that passed the checks, each with the facts and the
                              availability and flavor rows that back it

A mapping is a judgement, so the build trusts no row of the file. `build_mapping` checks each one against the facts
of the dataset and the two tables of awb/tcp/factsflavors.py and writes it only when it holds:

- The TCP service must be one the service description offers today. A row that names a withdrawn or unknown
  service is left out.
- A fact id counts only when the fact is in the dataset. A row left without any fact is not written: a mapping row
  never goes out without its fact ids.
- The fit is one of four grades and the build only ever lowers it:
  same     the source service and the TCP service do the same job the same way. It stands only with a fact of the
           grade live or contract that names the TCP service and is inside its check period (not V0).
  close    the same job with differences a migration must plan for. It stands only with a fact inside its check
           period that names the TCP service. The row must name the differences (gap).
  partly   part of the job or a job done another way. The gap says what is missing.
  none     no counterpart on TCP. The row names no TCP service and rests on a fact that says so.
  A same or close row whose proof is missing or waits for a recheck becomes partly, with the reason put in front
  of its gap and the old grade kept in `lowered_from`. Anything unproven is partly.
- `recheck_due` is set when every fact of a row waits for a recheck (level V0).
- The row carries the keys of the availability rows of its TCP services and, for a row about machine sizes, the
  flavor families that have rows in the flavor table.

The Azure rows about virtual machine families follow the classes of the migration skill (awb/tcp/migrate.py,
AZURE_FAMILIES); the service rows were written from public knowledge of the two clouds and each was read against
the TCP facts it cites. Before a build writes anything it proves on planted rows that it can lower and refuse.

The query part (`service_map`, between the two marker lines) is pure: it takes the rows as a list of dicts, imports
nothing from the Workbench and can be copied into the single-file MCP server as it stands.

This module belongs to one platform and sits below the neutral core (T-88).
"""
from __future__ import annotations

import json
import re
from dataclasses import dataclass, field
from pathlib import Path

from awb import codes, offered, patterns
from awb.tcp import factsflavors

MAPPING_FILE = "mapping.jsonl"
SEED = patterns.RULES_DIR / "facts-mapping.tsv"
CLOUDS = ("aws", "azure")
FITS = ("same", "close", "partly", "none")
PROOF_GRADES = ("live", "contract")          # the grades that can prove "same"
COLUMNS = ("cloud", "service", "names", "tcp", "fit", "note", "gap", "facts", "families")
LOWERED_SAME = "no fact of the grade live or contract inside its check period proves the same behaviour"
LOWERED_CLOSE = "no fact inside its check period backs the fit"
_ID_RE = re.compile(codes.KB_WIDE)
_FAMILY_RE = re.compile(r"[a-z]{1,3}[0-9][a-z0-9]{0,3}")


class MappingError(Exception):
    """The seed file does not read. The message names the line, never a value."""


@dataclass
class Mapping:
    rows: list[dict]
    left: dict[str, int] = field(default_factory=dict)
    notes: list[str] = field(default_factory=list)

    def lines(self) -> list[str]:
        fits = {f: sum(1 for r in self.rows if r["fit"] == f) for f in FITS}
        clouds = {c: sum(1 for r in self.rows if r["cloud"] == c) for c in CLOUDS}
        return ["mapping: %d rows (%s), fit %s, %d lowered, %d wait for a recheck"
                % (len(self.rows), ", ".join("%s %d" % kv for kv in clouds.items()),
                   ", ".join("%s %d" % kv for kv in fits.items()),
                   sum(1 for r in self.rows if r.get("lowered_from")),
                   sum(1 for r in self.rows if r["recheck_due"])),
                "left out: " + (", ".join("%s %d" % kv for kv in sorted(self.left.items()) if kv[1]) or "nothing")
                ] + self.notes


def read_seed(path: Path = SEED) -> list[dict]:
    """The rows of the seed file. Tab separated, # starts a comment; names, tcp, facts and families hold several
    values (names and tcp split at |, facts and families at spaces). A line that does not read is an error."""
    rows = []
    try:
        lines = Path(path).read_text(encoding="utf-8").splitlines()
    except OSError:
        raise MappingError("the mapping seed cannot be read") from None
    seen: set[tuple[str, str]] = set()
    for n, line in enumerate(lines, start=1):
        if not line.strip() or line.lstrip().startswith("#"):
            continue
        parts = line.split("\t")
        if len(parts) > len(COLUMNS):
            raise MappingError("line %d of the mapping seed has too many columns" % n)
        v = dict(zip(COLUMNS, (x.strip() for x in parts + [""] * len(COLUMNS))))
        row = {"cloud": v["cloud"].lower(), "service": v["service"],
               "names": [x.strip() for x in v["names"].split("|") if x.strip()],
               "tcp": [x.strip() for x in v["tcp"].split("|") if x.strip() and x.strip().lower() != "none"],
               "fit": v["fit"].lower(), "note": v["note"], "gap": v["gap"], "facts": v["facts"].split(),
               "families": v["families"].split(), "line": n}
        key = (row["cloud"], _m_key(row["service"]))
        if (row["cloud"] not in CLOUDS or not row["service"] or row["fit"] not in FITS or not row["note"]
                or not row["facts"] or not all(_ID_RE.fullmatch(i) for i in row["facts"])
                or not all(_FAMILY_RE.fullmatch(f) for f in row["families"])
                or (row["fit"] == "none") != (not row["tcp"])
                or (row["fit"] in ("close", "partly") and not row["gap"]) or key in seen
                or not set(_ID_RE.findall(row["note"] + " " + row["gap"])) <= set(row["facts"])):
            raise MappingError("line %d of the mapping seed does not read" % n)
        seen.add(key)
        rows.append(row)
    return rows


def mapping_row_key(cloud: str, service: str) -> str:
    return "M:%s:%s" % (cloud, re.sub(r"[^a-z0-9]+", "-", service.lower()).strip("-"))


def _follow(row: dict, merged: dict[str, str]) -> dict:
    """The seed row with every merged fact id replaced by the id that stays, each named once in `facts`."""
    def stays(i: str) -> str:
        seen = {i}
        while i in merged and merged[i] not in seen:
            i = merged[i]
            seen.add(i)
        return i

    text = {k: _ID_RE.sub(lambda m: stays(m.group(0)), row[k]) for k in ("note", "gap")}
    return dict(row, facts=list(dict.fromkeys(stays(i) for i in row["facts"])), **text)


def build_mapping(records: list[dict], catalog: offered.Catalog, day: str, availability: list[dict],
                  flavors: list[dict], seed: list[dict] | None = None, *, prove: bool = True,
                  merged: dict[str, str] | None = None) -> Mapping:
    """The mapping rows that hold against the facts and the tables. `seed` None reads the file of the repository,
    `availability` and `flavors` are the rows of awb/tcp/factsflavors.py. `merged` ({old id: the id it was merged
    into}): a row that cites a merged fact cites the one that stays (2026-12-23: 10 rows, EKS and IAM among them,
    left the dataset because a facts audit had merged what they cite)."""
    if prove:
        _prove()
    seed = read_seed() if seed is None else seed
    by_id = {r["id"]: r for r in records}
    seed = [_follow(s, merged or {}) for s in seed]
    left = {"TCP service unknown or withdrawn": 0, "no fact of the dataset": 0,
            "its text cites a fact the dataset no longer holds": 0}
    notes: list[str] = []
    families = {r["family"] for r in flavors}
    by_section: dict[str, list[str]] = {}
    for a in availability:
        if a.get("section"):
            by_section.setdefault(a["section"], []).append(a["row"])
    rows = []
    for s in seed:
        services = []
        for name in s["tcp"]:
            found = [x for x in catalog.find(name) if not x.withdrawn(day)]
            if len(found) != 1:
                services = None
                break
            services.append(found[0])
        if services is None:
            left["TCP service unknown or withdrawn"] += 1
            notes.append("%s %s: a TCP service of the row is not one the service description offers, no row"
                         % (s["cloud"], s["service"]))
            continue
        facts = [i for i in s["facts"] if i in by_id]
        if not facts:
            left["no fact of the dataset"] += 1
            continue
        if any(i not in by_id for i in _ID_RE.findall(s["note"] + " " + s["gap"])):
            left["its text cites a fact the dataset no longer holds"] += 1
            notes.append("%s %s: the note or the gap cites a fact the dataset does not hold, no row"
                         % (s["cloud"], s["service"]))
            continue
        naming = [i for i in facts if any(
            factsflavors._names_in(str(by_id[i].get("statement") or ""), list(by_id[i].get("tags") or []), x)
            for x in services)]
        current = [i for i in naming if by_id[i].get("level") != "V0"]
        fit, gap, lowered = s["fit"], s["gap"], ""
        if fit == "same" and not any(by_id[i].get("grade") in PROOF_GRADES for i in current):
            fit, lowered, gap = "partly", "same", "; ".join(x for x in (LOWERED_SAME, gap) if x)
        elif fit == "close" and not current:
            fit, lowered, gap = "partly", "close", "; ".join(x for x in (LOWERED_CLOSE, gap) if x)
        row = {"row": mapping_row_key(s["cloud"], s["service"]), "cloud": s["cloud"], "service": s["service"],
               "names": [s["service"]] + s["names"], "tcp": [x.name for x in services],
               "tcp_short": [factsflavors._short(x) for x in services], "fit": fit, "note": s["note"], "gap": gap,
               "facts": facts, "facts_waiting": [i for i in facts if by_id[i].get("level") == "V0"],
               "recheck_due": all(by_id[i].get("level") == "V0" for i in facts),
               "availability": sorted(k for x in services for k in by_section.get(x.number, [])),
               "flavor_families": [f for f in s["families"] if f in families]}
        if lowered:
            row["lowered_from"] = lowered
        rows.append(row)
    rows.sort(key=lambda r: (r["cloud"], r["service"].lower()))
    known = {a["row"] for a in availability}
    for row in rows:                                    # the rule of the mapping, checked on the result itself
        if (not row["facts"] or any(i not in by_id for i in row["facts"]) or (row["fit"] == "none") != (not row["tcp"])
                or (row["fit"] in ("close", "partly") and not row["gap"])
                or any(k not in known for k in row["availability"])):
            raise MappingError("a mapping row failed the final check; nothing was written")
    return Mapping(rows, left, notes)


def write_mapping(root: Path, mapping: Mapping, day: str) -> Path:
    path = Path(root) / MAPPING_FILE
    head = {"table": "mapping", "date": day, "count": len(mapping.rows),
            "instructions": "One row per AWS or Azure service. fit is same, close, partly or none; read the gap "
                            "with every row that is not same and cite the facts of the row. A mapping is a "
                            "judgement backed by the facts named, not a promise. No row is no statement."}
    path.write_text(factsflavors.jsonl(mapping.rows, head), encoding="utf-8")
    return path


def _prove() -> None:
    """Planted rows: a same without a live or contract proof and a close without a current fact must be lowered, a
    row with no fact of the dataset, a row of a withdrawn service and a row whose text cites a fact the dataset does
    not hold must be refused."""
    catalog = offered.Catalog("2000-01-01", [
        offered.Service("9.1", "Planted Block Store", "Storage", "offered", ["PBS"]),
        offered.Service("9.2", "Planted Old Thing", "Storage", "offered", ["POT"], "1999-01-01", "available")], [])
    facts = [{"id": "KB-0001", "statement": "Planted Block Store (PBS) keeps volumes.", "grade": "docs",
              "level": "V1", "tags": []},
             {"id": "KB-0002", "statement": "Planted Block Store (PBS) kept volumes.", "grade": "live",
              "level": "V0", "tags": []},
             {"id": "KB-0003", "statement": "PBS volumes were attached live.", "grade": "live", "level": "V3",
              "tags": []}]

    def seed(service, tcp, fit, ids, gap="g"):
        return {"cloud": "aws", "service": service, "names": [], "tcp": tcp, "fit": fit, "note": "n", "gap": gap,
                "facts": ids, "families": [], "line": 0}
    m = build_mapping(facts, catalog, "2000-06-01", [], [], [
        seed("a", ["Planted Block Store"], "same", ["KB-0001"]),
        seed("b", ["Planted Block Store"], "close", ["KB-0002"]),
        seed("c", ["Planted Block Store"], "same", ["KB-0003"]),
        seed("d", ["Planted Block Store"], "close", ["KB-9999"]),
        seed("e", ["Planted Old Thing"], "close", ["KB-0001"]),
        seed("f", ["Planted Block Store"], "partly", ["KB-0003"], "smaller volumes (KB-9999)")], prove=False)
    got = {r["service"]: (r["fit"], r.get("lowered_from", "")) for r in m.rows}
    if got != {"a": ("partly", "same"), "b": ("partly", "close"), "c": ("same", "")} \
            or m.left != {"TCP service unknown or withdrawn": 1, "no fact of the dataset": 1,
                          "its text cites a fact the dataset no longer holds": 1}:
        raise MappingError("the mapping check failed its own test; nothing was written")


# ---- query part: pure function over the rows, standard library only (copy from here) ----

MAP_CLOUDS = {"aws": "aws", "amazon": "aws", "amazon web services": "aws", "azure": "azure",
              "microsoft azure": "azure", "microsoft": "azure"}
MAP_NOTE = ("A mapping is a judgement backed by the facts of the row: cite them, read the gap with every fit that "
            "is not same and check the region in the availability rows before a service is promised.")


def _m_key(text) -> str:
    """The comparing form of a source service name: lower case, letters and digits only, the words that only say
    whose service it is (Amazon, AWS, Azure, Microsoft) and "service" taken off."""
    import re as _re
    words = _re.sub(r"[^a-z0-9]+", " ", str(text or "").lower()).split()
    return "".join(w for w in words if w not in ("amazon", "aws", "azure", "microsoft", "service", "services",
                                                 "for", "the", "of"))


def service_map(rows: list, cloud: str, service: str) -> dict:
    """The mapping row of a service of AWS or Azure: the TCP service or none, the fit, the note, the gap, the facts
    and the table rows behind it. A name that fits no row exactly gets the rows whose names hold it as candidates.
    No row is no statement: the answer says so and never guesses a counterpart."""
    c = MAP_CLOUDS.get(str(cloud or "").strip().lower())
    out = {"cloud": c or str(cloud or "").strip(), "service": str(service or "").strip(), "found": False,
           "rows": [], "candidates": [], "note": MAP_NOTE}
    if c is None:
        out["note"] = "the mapping covers aws and azure only"
        return out
    key = _m_key(service)
    if not key:
        out["note"] = "name a service of %s" % c
        return out
    mine = [r for r in rows if r["cloud"] == c]
    exact = [r for r in mine if key in {_m_key(n) for n in r["names"]}]
    if exact:
        out.update(found=True, rows=exact)
        return out
    near = [r for r in mine if len(key) >= 3 and any(key in _m_key(n) or (len(_m_key(n)) >= 3 and _m_key(n) in key)
                                                     for n in r["names"])]
    out["candidates"] = [{"row": r["row"], "service": r["service"], "tcp": r["tcp"], "fit": r["fit"]}
                         for r in near[:10]]
    out["note"] = ("no row for this service: the mapping holds nothing on it, which is no statement that TCP has "
                   "or lacks a counterpart" + ("; rows with a similar name are listed as candidates" if near else ""))
    return out

# ---- end of the query part ----
