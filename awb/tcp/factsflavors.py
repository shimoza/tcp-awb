"""Flavors and availability of T Cloud Public (TCP) as tables for the TCP Facts dataset (item 12 of the design
note of 2026-12-04): a statement cannot be compared, a table row can.

    flavors.jsonl        one row per ECS flavor and region and one per RDS flavor, engine and region (service ecs or
                         rds): vCPU, RAM, family, GPU, the zone states with their capture date, the check date, the
                         source; an RDS row also the engine, its versions and the instance mode
    availability.jsonl   one row per service and region: offered yes or no, the check date, the source, the fact ids

The build part (`build_flavors`, `build_availability`, `write_tables`) takes what the dataset build already holds:
the public fact records (id, statement, source, grade, level, checked, negative), the price listings per region
(`awb.tcp.price.Record`) and the service catalogue (`awb.offered.Catalog`). It reads no file but the hand-kept
regional rows (`rules/facts-availability.tsv`) and the optional captures of the ECS and the RDS flavor lists.

Every row names where it comes from. A row is written only when a live source (a price listing, a captured flavor
list), the service description or a fact that is in the dataset stands behind it; what was left out and why is
counted (`Tables.left`). The rules, each with the fact it rests on:

- A flavor row from the price list carries vCPU, RAM, family and GPU as the price API gives them. The ECS families
  sit under several service names of the price API (KB-3KHR); only those names are read. A price record does not
  show that a flavor can be ordered (KB-XELM), so such a row says `basis: price list` and nothing about stock.
- The state of a flavor per availability zone comes only from a captured flavor list (`cond:operation:az`, the
  authoritative field, KB-GSI6, KB-25LL): a statement in prose is never parsed into a state. A zone of the region
  that field does not name takes the state of the whole flavor (`cond:operation:status`), when the capture lists
  the zones of the region. The states are normal, sellout (sold out) and abandon (not offered); obsolete reads as
  abandon and promotion as normal. `az_captured` is the day of the capture the states come from. Facts that name a
  flavor together with a zone are listed per zone in `az_facts` for the reader to open.
- An RDS row comes only from a captured RDS flavor list (GET /v3/{project_id}/flavors/{database_name} for each
  version of the engine): the spec code is the flavor, vCPU and RAM as the API gives them, the versions that list
  it and the zone states of `az_status` (unsupported reads as abandon). When two versions give one zone two states
  the row keeps the worse one, so a row never says normal where one version does not; when they give different
  sizes the row is left out.
- Two sources that give one flavor different vCPU or RAM leave no row (counted as "specs differ").
- A fact is attached to the rows of the regions it names; a fact that names no region is attached to every row of
  the flavor. A flavor only facts name gets a row with `basis: named in facts`, from a fact that names this one
  region and is not a negative.
- A service is offered when the service description lists it and does not mark it withdrawn. The row of a region
  says yes only with a proof for that region: price records of the service in that region's listing or a hand-kept
  row whose facts name the service and the region. Without one, only the row of region `*` (the platform as a
  whole) exists. A hand-kept row that the price list contradicts leaves no row for that region at all.
- A row that rests on facts alone carries `recheck_due` when every one of them waits for a recheck (level V0).

The query part (`flavor_find`, `flavor_compare`, `availability`, between the two marker lines) is pure: it takes the
rows as a list of dicts, imports nothing from the Workbench and can be copied into the single-file MCP server as
it stands (a test runs the block on its own).

The capture of a flavor list is `{"region": R, "captured": "YYYY-MM-DD", "flavors": [...], "zones": [...]}` with the
flavors as the ECS API returns them (GET /v1/{project_id}/cloudservers/flavors) and the zones of the region (GET
/v2.1/{project_id}/os-availability-zone, optional); `latest_capture` reads the newest one of a region from
`<shared>/flavors/tcp/<region>/<date>.json`. The capture of the RDS flavors is `{"region": R, "captured": D,
"service": "rds", "engines": [{"engine": "MySQL", "version": "8.0", "flavors": [...]}]}`, read by
`latest_rds_capture` from `<shared>/flavors/tcp/rds/<region>/<date>.json`. `awb dataset flavors`
(awb/tcp/flavorcapture.py) takes both through the key service, read-only; the weekly publish runs it before its build.

This module belongs to one platform and sits below the neutral core (T-88).
"""
from __future__ import annotations

import json
import re
from dataclasses import dataclass, field
from decimal import Decimal, InvalidOperation
from pathlib import Path

from awb import codes, offered, patterns

REGIONS = ("eu-de", "eu-nl")            # the regions of the service description, as awb/tcp/dataset.py has them
ANY_REGION = "*"                        # the platform as a whole: offered, the region not proven
FLAVORS_FILE = "flavors.jsonl"
AVAILABILITY_FILE = "availability.jsonl"
CURATED = patterns.RULES_DIR / "facts-availability.tsv"
# the service names of the price API that carry ECS flavors: the six of KB-3KHR and the disk-intensive family
FLAVOR_SERVICES = ("ecs", "ecsflex", "ecsnoc", "memo", "lms", "gpu", "dins")
# price service names that are ECS under another name (KB-3KHR): their records prove ECS in a region
ECS_NAMES = ("ecsflex", "ecsnoc", "memo", "lms", "gpu")
ECS_NAMES_FACT = "KB-3KHR"
PRICE_CAVEAT_FACT = "KB-XELM"
ZONE_FIELD = "cond:operation:az"
STATUS_FIELD = "cond:operation:status"
ZONE_STATES = ("normal", "sellout", "abandon")
# the other words of the ECS and RDS APIs for a state, read as one of the three
STATE_WORDS = {"normal": "normal", "sellout": "sellout", "abandon": "abandon", "obsolete": "abandon",
               "promotion": "normal", "unsupported": "abandon"}
RDS = "rds"
RDS_ENGINES = ("MySQL", "PostgreSQL", "SQLServer")      # the database names of the RDS API
_SPEC_RE = re.compile(r"[a-z0-9][a-z0-9._-]{2,80}")
_FAMILY_RE = re.compile(r"[a-z]{1,3}[0-9][a-z0-9]{0,3}")
_VERSION_RE = re.compile(r"[0-9][0-9A-Za-z._ -]{0,30}")

# family, size word, ratio: s3.medium.1, m9.144xlarge.8 and the short forms of the price API (c4ne.16xl.2,
# x1.2slarge.2). The size word keeps a version number such as v1.30.14 from reading as a flavor.
_FLAVOR_RE = re.compile(r"[a-z]{1,3}[0-9][a-z0-9]{0,3}\.(?:[0-9]{1,3})?(?:small|medium|large|xlarge|slarge|xl)"
                        r"\.[0-9]{1,2}")
_FLAVOR_IN_TEXT = re.compile(r"(?<![A-Za-z0-9.])(%s)(?![A-Za-z0-9])" % _FLAVOR_RE.pattern)
_REGION_IN_TEXT = re.compile(r"(?i)(?<![A-Za-z0-9])(eu-(?:de|nl))(?:-(0[1-9]))?(?![A-Za-z0-9])")
_RAM_RE = re.compile(r"^\s*([0-9]+(?:\.[0-9]+)?)\s*(GiB|GB|MiB|MB)?\s*$", re.I)
_SPEC_IN_TEXT = r"\s*\(\s*([0-9]{1,4}) vCPUs?, ([0-9]{1,5}(?:\.[0-9]+)?) (?:GiB|GB)\b"
_ZONE_RE = re.compile(r"([a-z]{2}-[a-z]{2,10}-[0-9]{2})\(([a-z]+)\)")
_DAY_RE = re.compile(r"[0-9]{4}-[0-9]{2}-[0-9]{2}")
_ID_RE = re.compile(codes.KB_WIDE)


class TablesError(Exception):
    """An input that cannot be read as what it should be. The message names the input, never a value of it."""


@dataclass
class Tables:
    flavors: list[dict]
    availability: list[dict]
    left: dict[str, int] = field(default_factory=dict)       # what was not written and why
    notes: list[str] = field(default_factory=list)           # one line per row that was left out for a conflict

    def lines(self) -> list[str]:
        by_basis: dict[str, int] = {}
        for r in self.flavors:
            by_basis[r["basis"]] = by_basis.get(r["basis"], 0) + 1
        zones = sum(1 for r in self.flavors if r["az"])
        rds = sum(1 for r in self.flavors if r.get("service") == RDS)
        yes = sum(1 for r in self.availability if r["offered"] == "yes" and r["region"] != ANY_REGION)
        no = sum(1 for r in self.availability if r["offered"] == "no")
        out = ["flavors: %d rows (%s), %d with zone states, %d with facts"
               % (len(self.flavors), ", ".join("%s %d" % kv for kv in sorted(by_basis.items())) or "none", zones,
                  sum(1 for r in self.flavors if r["facts"])) + (", %d of RDS" % rds if rds else ""),
               "availability: %d rows, %d yes in a region, %d no, %d of the platform as a whole"
               % (len(self.availability), yes, no,
                  sum(1 for r in self.availability if r["region"] == ANY_REGION and r["offered"] == "yes")),
               "left out: " + (", ".join("%s %d" % kv for kv in sorted(self.left.items()) if kv[1]) or "nothing")]
        return out + self.notes


# --------------------------------------------------------------------------- facts


def fact_regions(record: dict) -> tuple[list[str], dict[str, list[str]]]:
    """(regions, zones per region) a fact names: in its statement and, when the statement names no region, in its
    source. A zone (eu-de-01) names its region too."""
    for text in (str(record.get("statement") or ""), str(record.get("source") or "")):
        regions: list[str] = []
        zones: dict[str, list[str]] = {}
        for m in _REGION_IN_TEXT.finditer(text):
            region = m.group(1).lower()
            if region not in regions:
                regions.append(region)
            if m.group(2):
                zone = "%s-%s" % (region, m.group(2))
                if zone not in zones.setdefault(region, []):
                    zones[region].append(zone)
        if regions:
            return regions, zones
    return [], {}


def fact_flavors(record: dict) -> list[str]:
    """The flavor names a statement holds, each once, in the order they appear."""
    out: list[str] = []
    for m in _FLAVOR_IN_TEXT.finditer(str(record.get("statement") or "")):
        if m.group(1) not in out:
            out.append(m.group(1))
    return out


def _due(ids: list[str], by_id: dict[str, dict]) -> bool:
    """True when every fact of the list waits for a recheck. An empty list is not due: it rests on a live source."""
    return bool(ids) and all(by_id[i].get("level") == "V0" for i in ids)


def _newest(ids: list[str], by_id: dict[str, dict]) -> str:
    return max((str(by_id[i].get("checked") or "") for i in ids), default="")


# --------------------------------------------------------------------------- flavors


def _number(value) -> Decimal | None:
    try:
        d = Decimal(str(value).strip())
    except (InvalidOperation, ValueError):
        return None
    return d if d.is_finite() and d > 0 else None


def _plain(d: Decimal | None):
    """An int when the value is whole, else a float: what a JSON row carries."""
    if d is None:
        return None
    return int(d) if d == d.to_integral_value() else float(d)


def _ram_gib(text) -> Decimal | None:
    m = _RAM_RE.match(str(text if text is not None else ""))
    if not m:
        return None
    d = _number(m.group(1))
    if d is None:
        return None
    return d / 1024 if (m.group(2) or "").lower() in ("mib", "mb") else d


def flavor_row_key(flavor: str, region: str) -> str:
    return "F:%s:%s" % (flavor, region)


def _price_flavors(records, left: dict, notes: list[str], region: str) -> dict[str, dict]:
    """Flavor -> its values from the price records of one region. A flavor whose records disagree is left out."""
    found: dict[str, dict] = {}
    bad: set[str] = set()
    for r in records:
        raw = getattr(r, "raw", None) or {}
        name = (r.flavor or "").strip()
        if r.service not in FLAVOR_SERVICES or not _FLAVOR_RE.fullmatch(name):
            continue
        vcpu, ram = _number(raw.get("vCpu")), _ram_gib(raw.get("ram"))
        if vcpu is None or ram is None:
            left["no vCPU or RAM in the price record"] += 1
            continue
        gpu = str(raw.get("additionalText") or "").strip() if r.service == "gpu" else ""
        new = {"vcpu": vcpu, "ram": ram, "gpu": gpu, "service": r.service, "ids": [r.id],
               "category": str(raw.get("productCategory") or "").strip()}
        old = found.get(name)
        if old is None:
            found[name] = new
        elif (old["vcpu"], old["ram"]) != (vcpu, ram) or (gpu and old["gpu"] and gpu != old["gpu"]):
            bad.add(name)
        else:
            old["ids"].append(r.id)
            old["gpu"] = old["gpu"] or gpu
    for name in sorted(bad):
        del found[name]
        left["specs differ"] += 1
        notes.append("flavor %s in %s: the price records disagree on vCPU, RAM or GPU, no row" % (name, region))
    return found


def parse_zones(value, zones=(), status=None) -> list[dict]:
    """`eu-de-01(normal),eu-de-03(sellout)` as [{"az": ..., "state": ...}]; a state the platform does not use is
    left out. A zone of `zones` the value does not name takes `status`, the state of the whole flavor, when it
    reads."""
    out = []
    for zone, state in _ZONE_RE.findall(str(value or "")):
        if state in STATE_WORDS and zone not in [z["az"] for z in out]:
            out.append({"az": zone, "state": STATE_WORDS[state]})
    whole = STATE_WORDS.get(str(status or "").strip().lower())
    if whole:
        for zone in zones:
            if zone not in [z["az"] for z in out]:
                out.append({"az": zone, "state": whole})
    return sorted(out, key=lambda z: z["az"])


def load_capture(path: Path) -> dict:
    """A captured flavor list, checked for its shape."""
    try:
        data = json.loads(Path(path).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        raise TablesError("a flavor capture cannot be read") from None
    if (not isinstance(data, dict) or not isinstance(data.get("flavors"), list)
            or not _DAY_RE.fullmatch(str(data.get("captured") or ""))
            or not _REGION_IN_TEXT.fullmatch(str(data.get("region") or ""))
            or not all(isinstance(f, dict) for f in data["flavors"])
            or not isinstance(data.get("zones", []), list)
            or not all(isinstance(z, str) and _ZONE_RE.fullmatch(z + "(normal)") for z in data.get("zones", []))):
        raise TablesError("a flavor capture is malformed")
    return data


def load_rds_capture(path: Path) -> dict:
    """A captured RDS flavor list, checked for its shape."""
    try:
        data = json.loads(Path(path).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        raise TablesError("an RDS flavor capture cannot be read") from None
    if (not isinstance(data, dict) or data.get("service") != RDS or not isinstance(data.get("engines"), list)
            or not _DAY_RE.fullmatch(str(data.get("captured") or ""))
            or not _REGION_IN_TEXT.fullmatch(str(data.get("region") or ""))
            or not all(isinstance(e, dict) and e.get("engine") in RDS_ENGINES
                       and _VERSION_RE.fullmatch(str(e.get("version") or ""))
                       and isinstance(e.get("flavors"), list) and all(isinstance(f, dict) for f in e["flavors"])
                       for e in data["engines"])):
        raise TablesError("an RDS flavor capture is malformed")
    return data


def capture_dir(shared: Path) -> Path:
    return Path(shared) / "flavors" / "tcp"


def rds_capture_dir(shared: Path) -> Path:
    return capture_dir(shared) / RDS


def latest_capture(shared: Path, region: str) -> dict | None:
    """The newest capture of a region under <shared>/flavors/tcp/<region>/, None when there is none."""
    files = sorted((capture_dir(shared) / region).glob("????-??-??.json"))
    return load_capture(files[-1]) if files else None


def latest_rds_capture(shared: Path, region: str) -> dict | None:
    """The newest RDS capture of a region under <shared>/flavors/tcp/rds/<region>/, None when there is none."""
    files = sorted((rds_capture_dir(shared) / region).glob("????-??-??.json"))
    return load_rds_capture(files[-1]) if files else None


def _capture_flavors(capture: dict | None, region: str) -> dict[str, dict]:
    found: dict[str, dict] = {}
    if not capture:
        return found
    if capture.get("region") != region:
        raise TablesError("a flavor capture is of another region")
    zones = [z for z in capture.get("zones") or [] if z.startswith(region + "-")]
    for f in capture["flavors"]:
        name = str(f.get("name") or "").strip()
        if not _FLAVOR_RE.fullmatch(name):
            continue
        ram = _number(f.get("ram"))
        specs = f.get("os_extra_specs") if isinstance(f.get("os_extra_specs"), dict) else {}
        found[name] = {"vcpu": _number(f.get("vcpus")), "ram": ram / 1024 if ram is not None else None,
                       "az": parse_zones(specs.get(ZONE_FIELD), zones, specs.get(STATUS_FIELD))}
    return found


def build_flavors(records: list[dict], snapshots: dict, captures: dict | None = None,
                  regions: tuple[str, ...] = REGIONS) -> tuple[list[dict], dict[str, int], list[str]]:
    """(rows, left, notes). `snapshots` is region -> (meta, price records) as the dataset build holds it, `captures`
    region -> a capture (`load_capture`)."""
    left = {"no vCPU or RAM in the price record": 0, "specs differ": 0, "named in no positive fact of one region": 0}
    notes: list[str] = []
    by_id = {r["id"]: r for r in records}
    named: dict[str, list[tuple[str, list[str], dict]]] = {}        # flavor -> (fact id, regions, zones)
    for r in records:
        flavors = fact_flavors(r)
        if flavors:
            fact_reg, zones = fact_regions(r)
            for name in flavors:
                named.setdefault(name, []).append((r["id"], fact_reg, zones))

    rows: list[dict] = []
    for region in regions:
        meta, recs = snapshots.get(region, ({}, []))
        priced = _price_flavors(recs, left, notes, region)
        fetched = str(meta.get("fetched_at") or "")
        captured = _capture_flavors((captures or {}).get(region), region)
        capture_day = str(((captures or {}).get(region) or {}).get("captured") or "")
        fact_named = sorted(n for n, uses in named.items() if any(region in reg for _, reg, _ in uses))
        for name in sorted(set(priced) | set(captured) | set(fact_named)):
            p, c = priced.get(name), captured.get(name)
            ids = sorted({i for i, reg, _ in named.get(name, []) if not reg or region in reg})
            az_facts: dict[str, list[str]] = {}
            for i, _, zones in named.get(name, []):
                for zone in zones.get(region, []):
                    if i not in az_facts.setdefault(zone, []):
                        az_facts[zone].append(i)
            vcpu = ram = None
            sources: list[str] = []
            if p and c and c["vcpu"] is not None and c["ram"] is not None \
                    and (p["vcpu"], p["ram"]) != (c["vcpu"], c["ram"]):
                left["specs differ"] += 1
                notes.append("flavor %s in %s: the price list and the flavor list disagree on vCPU or RAM, no row"
                             % (name, region))
                continue
            if p:
                vcpu, ram, basis, checked = p["vcpu"], p["ram"], "price list", fetched[:10]
                shown = sorted(p["ids"])
                sources.append("price list of %s fetched %s, service name %s, record%s %s%s"
                               % (region, fetched, p["service"], "" if len(shown) == 1 else "s",
                                  ", ".join(shown[:3]), " and %d more" % (len(shown) - 3) if len(shown) > 3 else ""))
            if c:
                if not p:
                    vcpu, ram, basis, checked = c["vcpu"], c["ram"], "flavor list", capture_day
                else:
                    checked = max(checked, capture_day)
                sources.append("flavor list of the ECS API in %s, captured %s" % (region, capture_day))
            if not p and not c:
                # a fact that names two regions may say "here, not there": only a fact of this one region counts
                positive = [i for i, reg, _ in named[name] if reg == [region] and not by_id[i].get("negative")]
                if not positive:
                    left["named in no positive fact of one region"] += 1
                    continue
                basis, checked = "named in facts", _newest(positive, by_id)
                for i in positive:                      # a size given right behind the name, nothing looser
                    m = re.search(re.escape(name) + _SPEC_IN_TEXT, str(by_id[i].get("statement") or ""))
                    if m:
                        vcpu, ram = _number(m.group(1)), _number(m.group(2))
                        sources.append("the size as %s states it" % i)
                        break
                sources.append("facts that name the flavor in %s" % region)
            row = {"row": flavor_row_key(name, region), "flavor": name, "service": "ecs",
                   "family": name.split(".", 1)[0], "az_captured": capture_day if c else "",
                   "vcpu": _plain(vcpu), "ram_gib": _plain(ram), "gpu": (p or {}).get("gpu", ""),
                   "category": (p or {}).get("category", ""), "region": region, "az": (c or {}).get("az", []),
                   "az_facts": {z: sorted(v) for z, v in sorted(az_facts.items())}, "checked": checked,
                   "basis": basis, "source": "; ".join(sources), "facts": ids,
                   "recheck_due": basis == "named in facts" and _due(ids, by_id)}
            rows.append(row)
    rows.sort(key=lambda r: (r["region"], r["family"], r["vcpu"] or 0, r["ram_gib"] or 0, r["flavor"]))
    return rows, left, notes


_WORSE = {"normal": 0, "sellout": 1, "abandon": 2}


def _version_key(version: str) -> tuple:
    return tuple(int(x) for x in re.findall(r"[0-9]+", version))


def rds_row_key(engine: str, spec: str, region: str) -> str:
    return "F:rds:%s:%s:%s" % (engine, spec, region)


def build_rds_flavors(captures: dict | None,
                      regions: tuple[str, ...] = REGIONS) -> tuple[list[dict], dict[str, int], list[str]]:
    """(rows, left, notes): one row per RDS flavor (spec code), engine and region from `captures`, region -> a
    capture (`load_rds_capture`). A flavor whose versions give it different sizes is left out; a zone two versions
    give two states keeps the worse one."""
    left = {"RDS flavor without a spec code, vCPU or RAM": 0, "RDS specs differ between versions": 0}
    notes: list[str] = []
    rows: list[dict] = []
    for region in regions:
        capture = (captures or {}).get(region)
        if not capture:
            continue
        if capture.get("region") != region:
            raise TablesError("an RDS flavor capture is of another region")
        day = str(capture["captured"])
        found: dict[tuple[str, str], dict] = {}
        bad: set[tuple[str, str]] = set()
        for block in capture["engines"]:
            engine, version = block["engine"].lower(), str(block["version"]).strip()
            for f in block["flavors"]:
                spec = str(f.get("spec_code") or "").strip().lower()
                vcpu, ram = _number(f.get("vcpus")), _number(f.get("ram"))
                if not _SPEC_RE.fullmatch(spec) or vcpu is None or ram is None:
                    left["RDS flavor without a spec code, vCPU or RAM"] += 1
                    continue
                states = f.get("az_status") if isinstance(f.get("az_status"), dict) else {}
                zones = {z: STATE_WORDS[str(s).lower()] for z, s in states.items()
                         if isinstance(z, str) and z.startswith(region + "-") and _ZONE_RE.fullmatch(z + "(normal)")
                         and str(s).lower() in STATE_WORDS}
                key = (engine, spec)
                old = found.get(key)
                if old is None:
                    found[key] = {"vcpu": vcpu, "ram": ram, "versions": [version], "zones": zones,
                                  "mode": str(f.get("instance_mode") or "").strip().lower()}
                    continue
                if (old["vcpu"], old["ram"]) != (vcpu, ram):
                    bad.add(key)
                    continue
                if version not in old["versions"]:
                    old["versions"].append(version)
                for z, s in zones.items():
                    if z not in old["zones"] or _WORSE[s] > _WORSE[old["zones"][z]]:
                        old["zones"][z] = s
        for key in sorted(bad):
            del found[key]
            left["RDS specs differ between versions"] += 1
            notes.append("RDS flavor %s of %s in %s: the versions disagree on vCPU or RAM, no row"
                         % (key[1], key[0], region))
        for (engine, spec), v in found.items():
            versions = sorted(v["versions"], key=_version_key)
            rows.append({"row": rds_row_key(engine, spec, region), "flavor": spec, "service": RDS, "engine": engine,
                         "versions": versions, "instance_mode": v["mode"],
                         "family": next((x for x in spec.split(".") if _FAMILY_RE.fullmatch(x)), ""),
                         "vcpu": _plain(v["vcpu"]), "ram_gib": _plain(v["ram"]), "gpu": "", "category": "",
                         "region": region, "az": [{"az": z, "state": s} for z, s in sorted(v["zones"].items())],
                         "az_captured": day, "az_facts": {}, "checked": day, "basis": "flavor list",
                         "source": "flavor list of the RDS API in %s for %s %s, captured %s"
                                   % (region, engine, ", ".join(versions), day),
                         "facts": [], "recheck_due": False})
    rows.sort(key=lambda r: (r["region"], r["engine"], r["vcpu"] or 0, r["ram_gib"] or 0, r["flavor"]))
    return rows, left, notes


# --------------------------------------------------------------------------- availability


def availability_row_key(section: str, region: str) -> str:
    return "A:%s:%s" % (section, region)


def _short(s: offered.Service) -> str:
    return next((a for a in s.aliases if a.isupper() and 2 <= len(a) <= 6), "")


def price_services(records, catalog: offered.Catalog, have_ecs_fact: bool) -> dict[str, dict[str, int]]:
    """Section number of a service -> {price service name: records}, for the records of one region. A price
    service name counts for a service only when its name and its code point at that one service and nothing else:
    the code alone, the product name alone or both. The ECS families under other names count for ECS only while the
    fact that says so (KB-3KHR) is in the dataset."""
    pairs: dict[tuple[str, str], int] = {}
    for r in records:
        raw = getattr(r, "raw", None) or {}
        pair = (r.service, str(raw.get("productId") or "").strip())
        pairs[pair] = pairs.get(pair, 0) + 1
    ecs = catalog.find("Elastic Cloud Server")
    out: dict[str, dict[str, int]] = {}
    for (code, name), n in pairs.items():
        hits: dict[str, offered.Service] = {}
        for form in (code, name, re.sub(r"\s*\([^)]*\)", "", name).strip()):
            if form:
                for s in catalog.find(form):
                    hits[s.number] = s
        if not hits and code in ECS_NAMES and have_ecs_fact and len(ecs) == 1:
            hits[ecs[0].number] = ecs[0]
        if len(hits) == 1:
            number = next(iter(hits))
            out.setdefault(number, {})[code] = out.get(number, {}).get(code, 0) + n
    return out


def _names_in(statement: str, tags: list[str], s: offered.Service) -> bool:
    """True when a fact names the service: its name, a short name of three letters or more as a whole word (in the
    case the catalogue writes it) or a tag that equals a short name."""
    for form in s.forms():
        if len(form) < 3:
            continue
        if form.isupper():
            if re.search(r"(?<![A-Za-z0-9])%s(?![A-Za-z0-9])" % re.escape(form), statement):
                return True
        elif (" %s " % offered.norm(form)) in (" %s " % offered.norm(statement)):
            return True
    return any(t.lower() in {a.lower() for a in s.aliases if len(a) >= 3} for t in tags)


def _covers(record: dict, region: str, verdict: str) -> bool:
    """True when a fact speaks about the region: it names it or, for a no, it names only other regions and says
    "only" ("offered in eu-de only")."""
    regions = fact_regions(record)[0]
    if region in regions:
        return True
    return verdict == "no" and bool(regions) and re.search(r"\bonly\b", str(record.get("statement") or "")) is not None


def read_curated(path: Path = CURATED) -> list[dict]:
    """The hand-kept regional rows: service, region, offered (yes or no), fact ids, a note; tab separated, # starts
    a comment. A line that does not read is an error: a typo must not drop a row silently."""
    rows = []
    try:
        lines = Path(path).read_text(encoding="utf-8").splitlines()
    except OSError:
        return rows
    for n, line in enumerate(lines, start=1):
        if not line.strip() or line.lstrip().startswith("#"):
            continue
        parts = (line.split("\t") + [""] * 5)[:5]
        service, region, verdict, ids, note = (x.strip() for x in parts)
        facts = ids.split()
        if not service or verdict not in ("yes", "no") or not facts or not all(_ID_RE.fullmatch(i) for i in facts):
            raise TablesError("line %d of the hand-kept availability rows does not read" % n)
        rows.append({"service": service, "region": region, "offered": verdict, "facts": facts, "note": note})
    return rows


def build_availability(records: list[dict], snapshots: dict, catalog: offered.Catalog, day: str,
                       curated: list[dict] | None = None,
                       regions: tuple[str, ...] = REGIONS) -> tuple[list[dict], dict[str, int], list[str]]:
    """(rows, left, notes). `day` is the day of the build, `curated` the hand-kept rows (`read_curated`)."""
    left = {"hand-kept row without a fact of the dataset": 0, "hand-kept row of an unknown service or region": 0,
            "hand-kept row against the price list": 0, "hand-kept rows that disagree": 0}
    notes: list[str] = []
    by_id = {r["id"]: r for r in records}
    revision = offered.revision_label(catalog) or "unknown"
    rev_day = catalog.revision or day
    rows: dict[str, dict] = {}

    def base(s: offered.Service, region: str) -> dict:
        return {"row": availability_row_key(s.number, region), "service": s.name, "short": _short(s),
                "names": s.forms(), "section": s.number, "status": s.status, "region": region}

    priced = {region: price_services(snapshots.get(region, ({}, []))[1], catalog, ECS_NAMES_FACT in by_id)
              for region in regions}
    for s in catalog.services:
        where = "service description revision %s, section %s" % (revision, s.number)
        if s.withdrawn(day):
            rows[availability_row_key(s.number, ANY_REGION)] = dict(
                base(s, ANY_REGION), offered="no", basis="service description", checked=rev_day, facts=[],
                source=where, recheck_due=False,
                note="no longer %s from %s%s" % (s.end_kind, s.ends, "; existing installations keep running"
                                                 if s.end_kind == "bookable" else ""))
            continue
        ends = "no longer %s from %s" % (s.end_kind, s.ends) if s.ends else ""
        status = {"optional": "an optional service", "preview": "a preview, meant for testing"}.get(s.status, "")
        rows[availability_row_key(s.number, ANY_REGION)] = dict(
            base(s, ANY_REGION), offered="yes", basis="service description", checked=rev_day, facts=[],
            source=where, recheck_due=False, note="; ".join(x for x in (status, ends) if x))
        for region in regions:
            codes = priced[region].get(s.number)
            if not codes:
                continue
            meta = snapshots[region][0]
            fetched = str(meta.get("fetched_at") or "")
            facts = [ECS_NAMES_FACT] if set(codes) & set(ECS_NAMES) else []
            rows[availability_row_key(s.number, region)] = dict(
                base(s, region), offered="yes", basis="service description and price list", checked=fetched[:10],
                facts=facts, recheck_due=False,
                source="%s; price list of %s fetched %s: %s" % (
                    where, region, fetched, ", ".join("%d records under %s" % (n, c)
                                                      for c, n in sorted(codes.items()))),
                note="; ".join(x for x in (status, ends) if x))
    for n, names in enumerate(catalog.not_offered, start=1):
        key = "A:not-offered-%d:%s" % (n, ANY_REGION)
        rows[key] = {"row": key, "service": names[0], "short": next((a for a in names[1:] if a.isupper()), ""),
                     "names": list(names), "section": "", "status": "not offered", "region": ANY_REGION,
                     "offered": "no", "basis": "service description", "checked": rev_day, "facts": [],
                     "source": "service description revision %s: no section lists it" % revision,
                     "recheck_due": False,
                     "note": "the documentation or the price API may still know it, which is no offer"}

    verdicts: dict[tuple[str, str], set[str]] = {}
    for c in curated or []:
        found = catalog.find(c["service"])
        if len(found) == 1 and c["region"] in regions and not found[0].withdrawn(day):
            verdicts.setdefault((found[0].number, c["region"]), set()).add(c["offered"])
    for c in curated or []:
        found = catalog.find(c["service"])
        if len(found) != 1 or c["region"] not in regions or found[0].withdrawn(day):
            left["hand-kept row of an unknown service or region"] += 1
            continue
        s, region = found[0], c["region"]
        key = availability_row_key(s.number, region)
        if len(verdicts[(s.number, region)]) > 1:
            left["hand-kept rows that disagree"] += 1
            rows.pop(key, None)
            continue
        facts = [i for i in c["facts"] if i in by_id and _covers(by_id[i], region, c["offered"])
                 and _names_in(str(by_id[i].get("statement") or ""), list(by_id[i].get("tags") or []), s)]
        if not facts:
            left["hand-kept row without a fact of the dataset"] += 1
            continue
        old = rows.get(key)
        if old is not None and old["basis"] != "facts" and old["offered"] != c["offered"]:
            left["hand-kept row against the price list"] += 1
            notes.append("%s in %s: a hand-kept row says %s and the price list says %s, no row for that region"
                         % (s.name, region, c["offered"], old["offered"]))
            del rows[key]
            continue
        if old is not None:
            old["facts"] = sorted(set(old["facts"]) | set(facts))
            if old["basis"] == "facts":
                old["checked"] = _newest(old["facts"], by_id)
                old["recheck_due"] = _due(old["facts"], by_id)
            old["note"] = "; ".join(x for x in (old["note"], c["note"]) if x and x not in old["note"]) or old["note"]
            continue
        rows[key] = dict(base(s, region), offered=c["offered"], basis="facts", checked=_newest(facts, by_id),
                         facts=sorted(facts), recheck_due=_due(facts, by_id), note=c["note"],
                         source="the facts named, read against the service description revision %s" % revision)
    out = sorted(rows.values(), key=lambda r: ([int(x) for x in r["section"].split(".")] if r["section"] else [99],
                                               r["service"], r["region"]))
    return out, left, notes


# --------------------------------------------------------------------------- the build


def build_tables(records: list[dict], snapshots: dict, catalog: offered.Catalog, day: str, *,
                 captures: dict | None = None, curated: list[dict] | None = None,
                 regions: tuple[str, ...] = REGIONS, rds_captures: dict | None = None) -> Tables:
    """Both tables from what the dataset build holds. `curated` None reads the file of the repository;
    `rds_captures` is region -> an RDS capture (`load_rds_capture`)."""
    _prove()
    flavors, left_f, notes_f = build_flavors(records, snapshots, captures, regions)
    rds, left_r, notes_r = build_rds_flavors(rds_captures, regions)
    flavors, left_f, notes_f = flavors + rds, {**left_f, **left_r}, notes_f + notes_r
    rows, left_a, notes_a = build_availability(records, snapshots, catalog, day,
                                               read_curated() if curated is None else curated, regions)
    by_id = {r["id"] for r in records}
    for row in flavors + rows:                              # the rule of the tables, checked on the result itself
        if not row["source"] or any(i not in by_id for i in row["facts"]):
            raise TablesError("a row without a source or with a fact outside the dataset; nothing was written")
    return Tables(flavors, rows, {**left_f, **left_a}, notes_f + notes_a)


def jsonl(rows: list[dict], head: dict) -> str:
    """The text of a table file: one line of metadata, then one row per line, keys sorted."""
    return "".join(json.dumps(x, ensure_ascii=False, sort_keys=True) + "\n" for x in [head] + rows)


def write_tables(root: Path, tables: Tables, day: str) -> list[Path]:
    """flavors.jsonl and availability.jsonl in `root`, each with a first line that says what the table is."""
    out = []
    for name, rows, what in (
            (FLAVORS_FILE, tables.flavors,
             "One row per flavor and region, service ecs or rds (an RDS row per engine too, with its versions). "
             "basis says where the size comes from; a price list row does not show that the flavor can be ordered; "
             "az holds zone states (normal, sellout: sold out, abandon: not offered) only from a captured flavor "
             "list, az_captured the day of that capture."),
            (AVAILABILITY_FILE, tables.availability,
             "One row per service and region. Region * is the platform as a whole by the service description; a "
             "region row says yes only with a proof for that region. No row is no statement.")):
        path = Path(root) / name
        path.write_text(jsonl(rows, {"table": name[:-len(".jsonl")], "date": day, "count": len(rows),
                                     "instructions": what}), encoding="utf-8")
        out.append(path)
    return out


def read_rows(path_or_text) -> list[dict]:
    """The rows of a table file (a path or its text), without its first line of metadata."""
    text = path_or_text.read_text(encoding="utf-8") if isinstance(path_or_text, Path) else path_or_text
    rows = [json.loads(line) for line in text.splitlines() if line.strip()]
    return [r for r in rows if isinstance(r, dict) and r.get("row")]


def _prove() -> None:
    """The build proves on planted rows that it can refuse, before it writes anything."""
    class _Rec:
        def __init__(self, rid, flavor, vcpu, ram, service="ecs"):
            self.id, self.flavor, self.service = rid, flavor, service
            self.raw = {"vCpu": vcpu, "ram": ram, "productId": "ELASTIC CLOUD SERVER"}
    plant = {"eu-de": ({"fetched_at": "2000-01-01 00:00 UTC"},
                       [_Rec("P1", "zz1.large.2", "2", "4 GiB"), _Rec("P2", "zz1.large.2", "2", "8 GiB"),
                        _Rec("P3", "zz1.xlarge.2", "4", "8 GiB"), _Rec("P4", "vss.ssd", "0", "0 GiB")])}
    facts = [{"id": "KB-0001", "statement": "No zz9.large.2 is listed in eu-de.", "negative": True, "level": "V3",
              "checked": "2000-01-01", "source": ""}]
    rows, left, _ = build_flavors(facts, plant, None, ("eu-de",))
    if [r["flavor"] for r in rows] != ["zz1.xlarge.2"] or left["specs differ"] != 1 \
            or left["named in no positive fact of one region"] != 1:
        raise TablesError("the flavor table failed its own test; nothing was written")


# ---- query part: pure functions over the rows, standard library only (copy from here) ----

def _q_key(text) -> str:
    """The comparing form of a service name: lower case, letters and digits only, plural and -er endings taken off."""
    import re as _re
    out = []
    for w in _re.sub(r"[^a-z0-9]+", " ", str(text or "").lower()).split():
        if w in ("and", "for", "of", "the", "a", "an"):
            continue
        changed = True
        while changed and len(w) > 4:
            changed = False
            for suffix in ("ing", "er", "s"):
                if w.endswith(suffix) and len(w) - len(suffix) >= 4:
                    w, changed = w[:-len(suffix)], True
                    break
        out.append(w)
    return "".join(out)


FLAVOR_FILTERS = ("service", "flavor", "family", "engine", "region", "az", "az_state", "vcpu", "vcpu_min", "vcpu_max",
                  "ram_gib", "ram_gib_min", "ram_gib_max", "gpu", "limit")
FLAVOR_SERVICES_Q = ("ecs", "rds")
FLAVOR_STATES = ("normal", "sellout", "abandon", "any")
FLAVOR_ENGINES = {"mysql": "mysql", "postgresql": "postgresql", "postgres": "postgresql", "pg": "postgresql",
                  "sqlserver": "sqlserver", "sql server": "sqlserver", "mssql": "sqlserver"}
FLAVOR_CAVEAT = ("A row with basis price list shows that the flavor is priced, not that it can be ordered; a zone "
                 "state (normal, sellout: sold out, abandon: not offered) is the catalog state on the day az_captured "
                 "names, not a stock guarantee. Name the check date of a row.")
FLAVOR_COMPARED = ("service", "engine", "versions", "family", "vcpu", "ram_gib", "gpu", "category", "region", "az",
                   "basis", "checked")


def _q_service(value) -> str:
    """The service filter: ecs (the default) or rds; a row without one is an ECS row (a table before 2026-12-09)."""
    service = str(value or "ecs").strip().lower()
    if service not in FLAVOR_SERVICES_Q:
        raise ValueError("service is one of %s" % ", ".join(FLAVOR_SERVICES_Q))
    return service


def flavor_find(rows: list, filters: dict | None = None) -> dict:
    """The flavor rows that pass every filter, smallest first.

    Filters: service (ecs by default or rds), flavor (the name, a * at the end matches a prefix), family, engine
    (an RDS engine: mysql, postgresql or sqlserver), region, az (a zone), az_state (normal, sellout, abandon or any),
    vcpu, vcpu_min, vcpu_max, ram_gib, ram_gib_min, ram_gib_max, gpu (true: any GPU, false: none, a text: part of the
    GPU field) and limit (default 50). With az a row passes when its captured state in that zone is az_state
    (default normal: it can be ordered there); az_state alone keeps the rows with a zone in that state; any takes a
    captured state of every kind. A filter on a number leaves out the rows that do not carry it. An unknown filter
    is an error, so a typo never widens a search."""
    filters = dict(filters or {})
    unknown = sorted(set(filters) - set(FLAVOR_FILTERS))
    if unknown:
        raise ValueError("unknown filter: %s; the filters are %s" % (", ".join(unknown), ", ".join(FLAVOR_FILTERS)))
    service = _q_service(filters.get("service"))
    state = str(filters.get("az_state") or "").strip().lower()
    if state and state not in FLAVOR_STATES:
        raise ValueError("az_state is one of %s" % ", ".join(FLAVOR_STATES))
    engine = str(filters.get("engine") or "").strip().lower()
    if engine and engine not in FLAVOR_ENGINES:
        raise ValueError("engine is one of mysql, postgresql, sqlserver")
    engine = FLAVOR_ENGINES.get(engine, "")

    def num(name):
        v = filters.get(name)
        if v is None or isinstance(v, bool):
            if v is not None:
                raise ValueError("%s takes a number" % name)
            return None
        try:
            return float(v)
        except (TypeError, ValueError):
            raise ValueError("%s takes a number" % name) from None

    limit = filters.get("limit", 50)
    if isinstance(limit, bool) or not isinstance(limit, int) or limit < 1:
        raise ValueError("limit takes a whole number from 1")
    name = str(filters.get("flavor") or "").strip().lower()
    family = str(filters.get("family") or "").strip().lower()
    region = str(filters.get("region") or "").strip().lower()
    zone = str(filters.get("az") or "").strip().lower()
    gpu = filters.get("gpu")
    bounds = {k: num(k) for k in ("vcpu", "vcpu_min", "vcpu_max", "ram_gib", "ram_gib_min", "ram_gib_max")}
    if zone and not state:
        state = "normal"
    hits = []
    for r in rows:
        if (r.get("service") or "ecs") != service:
            continue
        if engine and r.get("engine") != engine:
            continue
        if name and not (r["flavor"].startswith(name[:-1]) if name.endswith("*") else r["flavor"] == name):
            continue
        if family and r["family"] != family:
            continue
        if region and r["region"] != region:
            continue
        states = [z["state"] for z in r.get("az") or [] if not zone or z["az"] == zone]
        if state and not (states if state == "any" else state in states):
            continue
        if gpu is True and not r.get("gpu"):
            continue
        if gpu is False and r.get("gpu"):
            continue
        if isinstance(gpu, str) and gpu.strip().lower() not in str(r.get("gpu") or "").lower():
            continue
        ok = True
        for field_name, exact, low, high in (("vcpu", "vcpu", "vcpu_min", "vcpu_max"),
                                             ("ram_gib", "ram_gib", "ram_gib_min", "ram_gib_max")):
            asked = [bounds[exact], bounds[low], bounds[high]]
            if all(a is None for a in asked):
                continue
            value = r.get(field_name)
            if value is None or (asked[0] is not None and value != asked[0]) \
                    or (asked[1] is not None and value < asked[1]) or (asked[2] is not None and value > asked[2]):
                ok = False
        if ok:
            hits.append(r)
    hits.sort(key=lambda r: (r.get("vcpu") is None, r.get("vcpu") or 0, r.get("ram_gib") or 0, r["flavor"],
                             r["region"]))
    return {"count": len(hits), "shown": min(len(hits), limit), "rows": hits[:limit], "note": FLAVOR_CAVEAT}


def flavor_compare(rows: list, a: str, b: str, region: str | None = None, service: str | None = None) -> dict:
    """Two flavors of one service (ecs by default or rds) side by side. Without a region the first region that
    holds both is taken. The answer names the fields that differ with both values, the fields that are the same and
    both rows with their sources and facts; a flavor without a row is said so and nothing is guessed for it."""
    a, b = str(a or "").strip().lower(), str(b or "").strip().lower()
    wanted = str(region or "").strip().lower()
    service = _q_service(service)
    by, elsewhere = {}, {}
    for r in rows:
        if (r.get("service") or "ecs") == service:
            by.setdefault(r["flavor"], {})[r["region"]] = r
        else:
            elsewhere[r["flavor"]] = r.get("service") or "ecs"
    regions_a, regions_b = by.get(a, {}), by.get(b, {})
    if wanted:
        used = wanted
    else:
        both = sorted(set(regions_a) & set(regions_b))
        used = both[0] if both else ""
    row_a = regions_a.get(used) if used else (regions_a[sorted(regions_a)[0]] if regions_a else None)
    row_b = regions_b.get(used) if used else (regions_b[sorted(regions_b)[0]] if regions_b else None)
    out = {"a": row_a, "b": row_b, "region": used, "differences": {}, "same": [], "note": FLAVOR_CAVEAT}
    missing = [n for n, r in ((a, row_a), (b, row_b)) if r is None]
    if missing:
        other = ["%s is a flavor of service %s, ask with that service" % (n, elsewhere[n])
                 for n in missing if n in elsewhere and n not in by]
        out["note"] = "no row for %s%s%s; nothing is compared. %s" % (
            " and ".join(missing), " in %s" % used if used else "", "".join("; " + x for x in other), FLAVOR_CAVEAT)
        return out
    if not used:
        out["note"] = "the two flavors have no row in one common region: the rows are of %s and %s. %s" % (
            row_a["region"], row_b["region"], FLAVOR_CAVEAT)
    for name in FLAVOR_COMPARED:
        if row_a.get(name) == row_b.get(name):
            out["same"].append(name)
        else:
            out["differences"][name] = [row_a.get(name), row_b.get(name)]
    return out


def availability(rows: list, service: str, region: str | None = None) -> dict:
    """Is a service offered, in a region when one is given.

    The answer is "yes" or "no" only from a row: the row of the region when there is one, else the row of the
    platform as a whole (region *), which for a yes leaves the region open and says so. A service or a region
    without a row is "unknown": no row is no statement."""
    key = _q_key(service)
    wanted = str(region or "").strip().lower()
    mine = [r for r in rows if key and key in {_q_key(n) for n in [r["service"], r.get("short", "")]
                                               + list(r.get("names") or [])}]
    out = {"service": str(service or "").strip(), "region": wanted, "offered": "unknown", "row": None, "rows": mine,
           "note": ""}
    if not mine:
        out["note"] = ("no row names this service: the tables hold nothing on it, which is no statement that it is "
                       "or is not offered")
        return out
    sections = sorted({r["service"] for r in mine})
    if len(sections) > 1:
        out["note"] = "the name fits several services, ask for one of them: %s" % "; ".join(sections)
        return out
    whole = next((r for r in mine if r["region"] == "*"), None)
    here = next((r for r in mine if r["region"] == wanted), None) if wanted else None
    if whole is not None and whole["offered"] == "no":
        out.update(offered="no", row=whole, note=whole.get("note") or "not offered on the platform")
    elif here is not None:
        out.update(offered=here["offered"], row=here, note=here.get("note") or "")
    elif wanted:
        out["row"] = whole
        out["note"] = ("the service description lists the service, but no row proves it for %s: the region is "
                       "open, check it before it is promised" % wanted) if whole is not None else \
            "no row for %s" % wanted
    elif whole is not None:
        proven = sorted(r["region"] for r in mine if r["region"] != "*" and r["offered"] == "yes")
        refused = sorted(r["region"] for r in mine if r["region"] != "*" and r["offered"] == "no")
        out.update(offered=whole["offered"], row=whole, note="; ".join(x for x in (
            whole.get("note") or "", "proven for %s" % ", ".join(proven) if proven else
            "no region is proven by a row", "not offered in %s" % ", ".join(refused) if refused else "") if x))
    if out["row"] is not None and out["row"].get("recheck_due"):
        out["note"] = "; ".join(x for x in (out["note"], "the facts behind this row wait for a recheck") if x)
    return out

# ---- end of the query part ----
