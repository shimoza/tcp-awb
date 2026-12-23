"""The resources of a project that cost money and still live, from what the host already knows.

Three sources, none of them a cloud call:

- RESOURCES.md of the project: the rows whose state is not gone and whose type or cost class costs money;
- the daily snapshot of each test tenant (awb/tcp/tenants.py, `<shared>/tenants/ALIAS/snapshots/DATE.json`): the
  servers, disks and addresses with the tag of the project, their creation time and their expiry tag. A snapshot older
  than SNAPSHOT_DAYS is no word on what lives. The handle file of the tenant (the owner's) joins a row of
  RESOURCES.md to its item by the platform id, so nothing counts twice;
- the live creates of the open lab runs of the project (awb/labruns.py, the owner's side).

The price of an item is the monthly amount of the last estimate (`awb tenant cost`, cost.json), as a day of it. An
item the estimate does not have has no known cost: `derived` says so and never guesses.

`derived` is the question of a project that asks none: "N resources live since DATE, about X EUR per day: keep or
stop?" (his word of 2026-12-23: a big machine must not run on because the question about it got old). It leaves out
what the project records as wanted until a day that is not reached: the expiry column of RESOURCES.md, "until DATE"
in the note, the awb-expiry tag. Standard library only; core code: it reads the files and never imports awb.tcp.
"""
from __future__ import annotations

import datetime as dt
import json
import re
from dataclasses import dataclass, field
from decimal import Decimal, InvalidOperation
from pathlib import Path

SNAPSHOT_DAYS = 7
COST_DAYS = 31
"""An estimate older than this is no price of today: the cost is not known then."""
YOUNG = dt.timedelta(hours=24)
"""A resource younger than this is the work of the day and no question yet."""
_GONE = re.compile(r"^(?:deleted|removed|not created|gone|destroyed|recycled|replaced|released)\b", re.IGNORECASE)
_FREE = re.compile(r"\b(?:security[ -]?groups?|key ?pairs?|os-keypairs|polic(?:y|ies)|dns|subnets?|routes?|route tables?|"
                   r"peerings?|acl|vpcs?|ports?|virtual ip|iam|entra|roles?|certificate|mapping|obs (?:object|prefix))\b",
                   re.IGNORECASE)
_PAID = re.compile(r"\b(?:ecs|servers?|cloudservers?|virtual machines?|vms?|bms|evs|disks?|volumes?|eips?|"
                   r"(?:elastic|public) ips?|bandwidth|elb|load ?balancers?|rds|dds|gaussdb|dcs|databases?|nat|obs|buckets?|"
                   r"cce|clusters?|vpn|sfs|cbr|vaults?|backups?|stands?|images?|dms|css|dws|mrs)\b", re.IGNORECASE)
_HANDLE = re.compile(r"^[a-z][a-z0-9-]*-[0-9]+$")
_DAY = re.compile(r"(?<![0-9])([0-9]{4})-?([0-9]{2})-?([0-9]{2})(?=[^0-9]|$)")
_UNTIL = re.compile(r"\b(?:until|till|bis|до)\s+([0-9]{4}-[0-9]{2}-[0-9]{2})", re.IGNORECASE)
_NAME = re.compile(r"[A-Za-z][A-Za-z0-9]*(?:[-_][A-Za-z0-9]+)+")
_SEPARATOR = re.compile(r"^\|?[\s:|-]+\|?$")


@dataclass
class Live:
    """One resource. `monthly` None: its cost is not known."""
    kind: str
    id: str = ""
    names: set = field(default_factory=set)
    since: dt.date | None = None
    until: dt.date | None = None
    monthly: Decimal | None = None


def _date(text) -> dt.date | None:
    try:
        return dt.date.fromisoformat(str(text)[:10])
    except ValueError:
        return None


def _days(text: str) -> list[dt.date]:
    out = []
    for y, m, d in _DAY.findall(text):
        try:
            out.append(dt.date(int(y), int(m), int(d)))
        except ValueError:
            continue
    return [x for x in out if x.year >= 2020]


def costs_money(kind: str, handle: str = "", cost: str = "") -> bool:
    """Whether a row of RESOURCES.md costs money: its cost class when it names one, else its type, else the kind in
    its handle."""
    cost = cost.strip().lower()
    if cost.startswith("free"):
        return False
    if cost.strip("- "):
        return True
    said = kind or handle.rsplit("-", 1)[0].replace("-", " ")
    return bool(_PAID.search(said)) and not _FREE.search(said)


def rows(text: str, today: dt.date) -> list[Live]:
    """The living paid rows of a RESOURCES.md. Every table with a handle or an id and a type or a state column counts;
    a row of another width is read by its handle and a state word alone."""
    from awb import projects

    out: list[Live] = []
    head: list[str] | None = None
    before: list[str] | None = None
    for line in text.splitlines():
        if not line.strip().startswith("|"):
            head = before = None
            continue
        cells = [projects._plain(c) for c in line.strip().strip("|").split("|")]
        if _SEPARATOR.match(line.strip()):
            head = [c.lower() for c in before] if before else None
            before = None
            continue
        if head is None:
            before = cells
            continue
        if not {"handle", "id"} & set(head):
            continue
        if len(cells) == len(head):
            row = dict(zip(head, cells))
            state = next((v for k, v in row.items() if k.startswith("state")), "")
        else:
            row = {"handle": cells[0]}
            state = next((c for c in cells if c.lower() in ("live", "kept", "creating")), "deleted")
        handle, rid = row.get("handle", ""), row.get("id", "")
        kind = row.get("type", "")
        if _GONE.match(state) or not costs_money(kind, handle, row.get("cost class", "")):
            continue
        seen = [d for d in _days(" ".join(c for c in cells if c != rid)) if d <= today]
        until = [d for d in [_date(row.get("expiry", ""))] + [_date(x) for x in _UNTIL.findall(row.get("note", ""))] if d]
        names = {n.lower() for n in _NAME.findall(kind) if len(n) >= 6 and re.search(r"[0-9]", n)}
        if _HANDLE.match(handle):
            names.add(handle.lower())
        out.append(Live(kind or handle, rid, names, min(seen) if seen else None, max(until) if until else None))
    return out


def named(text: str, live: list[Live]) -> list[Live]:
    """The resources of LIVE an item names: by id (or its first eight signs), by handle or by name."""
    low = text.lower()
    out = []
    for r in live:
        keys = set(r.names)
        if len(r.id) >= 8:
            keys |= {r.id.lower()} | ({r.id.lower()[:8]} if re.match(r"[0-9a-f]{8}", r.id) else set())
        if any(re.search(r"(?<![a-z0-9-])%s(?![a-z0-9]|-[a-z0-9])" % re.escape(k), low) for k in keys if k):
            out.append(r)
    return out


def per_day(live: list[Live]) -> Decimal | None:
    """The known cost of LIVE per day, None when no part of it is known."""
    known = [r.monthly for r in live if r.monthly is not None]
    return (sum(known, Decimal(0)) * 24 / 730).quantize(Decimal("0.01")) if known else None


class World:
    """What the host knows, read once per list."""

    def __init__(self, p, now: dt.datetime | None = None):
        self.p = p
        self.now = now or dt.datetime.now(dt.timezone.utc)
        self.today = self.now.date()
        self.items: list[tuple[str, dict, str]] = []          # (project, item, platform id or "")
        self.runs: dict[str, list[dict]] = {}
        try:
            self._tenants(Path(p.shared) / "tenants")
        except (OSError, ValueError, TypeError, AttributeError):
            pass
        self._runs()

    @staticmethod
    def _json(path: Path) -> dict:
        from awb import ownerwait

        try:
            data = json.loads(ownerwait._read_text(path, 8 * 1024 * 1024))
        except (OSError, ValueError):
            return {}
        return data if isinstance(data, dict) else {}

    def _tenants(self, folder: Path) -> None:
        cost = self._json(folder / "cost.json")
        made = _date(cost.get("computed") or "")
        fresh = made is not None and (self.today - made).days <= COST_DAYS and cost.get("currency") == "EUR"
        prices: dict[tuple, dict] = {(i.get("tenant"), i.get("handle")): i for i in cost.get("items") or []
                                     if isinstance(i, dict)}
        for tenant in sorted(folder.iterdir()):
            shots = sorted((tenant / "snapshots").glob("????-??-??.json")) if tenant.is_dir() else []
            if not shots or (self.today - (_date(shots[-1].stem) or dt.date.min)).days > SNAPSHOT_DAYS:
                continue
            handles = self._json(tenant / "handles.json").get("handles")
            handles = handles if isinstance(handles, dict) else {}
            found = [i for i in self._json(shots[-1]).get("items") or [] if isinstance(i, dict) and i.get("handle")]
            owner = {i["handle"]: i.get("project") or "" for i in found}
            for i in found:
                price = prices.get((tenant.name, i["handle"])) or {}
                # a disk without a tag belongs to the project of its server
                code = i.get("project") or next((owner[h] for h in str(i.get("attached") or "").split(",")
                                                 if owner.get(h)), "")
                monthly = price.get("monthly") if fresh and price.get("status") == "priced" else None
                self.items.append((code, dict(i, monthly=monthly), str(handles.get(i["handle"]) or "")))

    def _runs(self) -> None:
        from awb import labruns

        try:
            for run in labruns.load_runs(self.p):
                if run.get("state") == "open":
                    self.runs.setdefault(str(run.get("project") or ""), []).append(run)
        except Exception:
            pass

    @staticmethod
    def _monthly(value) -> Decimal | None:
        try:
            return Decimal(str(value)) if value is not None else None
        except InvalidOperation:
            return None

    def of(self, code: str) -> list[Live] | None:
        """The living paid resources of project CODE; None when its RESOURCES.md cannot be read, which says
        nothing about what lives."""
        from awb import ownerwait

        try:
            out = rows(ownerwait._read_text(Path(self.p.projects_root) / code / "RESOURCES.md"), self.today)
        except (OSError, ValueError):
            out = None
        found = out or []
        by_id = {r.id: r for r in found if r.id}
        for owner, item, rid in self.items:
            r = by_id.get(rid) if rid else None
            if r is None and owner != code:
                continue
            if r is None:
                r = Live(str(item.get("kind") or ""), rid)
                found.append(r)
                if rid:
                    by_id[rid] = r
            r.names.add(str(item["handle"]).lower())
            r.monthly = self._monthly(item.get("monthly"))
            r.since = _date(item.get("created")) or r.since
            r.until = _date(item.get("expiry")) or r.until
        for run in self.runs.get(code, []):
            for c in run.get("created") or []:
                if not isinstance(c, dict) or c.get("state") not in ("live", "failed", "left", "unrecorded"):
                    continue
                label = str(c.get("label") or "")
                delete = c.get("delete") if isinstance(c.get("delete"), dict) else {}
                body = delete.get("body") if isinstance(delete.get("body"), dict) else {}
                servers = body.get("servers") if isinstance(body.get("servers"), list) else []
                rid = (str(servers[0].get("id") or "") if servers and isinstance(servers[0], dict)
                       else str(delete.get("path") or "").rstrip("/").rsplit("/", 1)[-1])
                if rid and rid in by_id or not costs_money(label.replace("-", " ")):
                    continue
                r = Live(label, rid, set(), _date(run.get("started")))
                found.append(r)
                if rid:
                    by_id[rid] = r
        return found if found or out is not None else None


@dataclass
class Question:
    """The derived question of a project."""
    text: str
    live: list
    since: dt.date | None
    per_day: Decimal | None


def derived(live: list[Live], asked: list[str], now: dt.datetime) -> Question | None:
    """The question about the resources of LIVE no open item asks about, None when there is none. ASKED: the texts of
    the open owner items. An item that names resources covers those; an item that names none covers them all when it
    speaks of a resource that runs or bills. In doubt the question is asked: a machine must not run on unseen."""
    from awb import ownerage

    today = now.date()
    left = [r for r in live if not (r.until and r.until > today)
            and not (r.since and now - ownerage.midnight(r.since) < YOUNG)]
    for text in asked:
        hit = named(text, live)
        if hit:
            left = [r for r in left if r not in hit]
        elif ownerage.RESOURCE.search(text) and _BILLS.search(text):
            return None
    if not left:
        return None
    days = [r.since for r in left if r.since]
    cost, unknown = per_day(left), sum(1 for r in left if r.monthly is None)
    said = "cost not known" if cost is None else "about %s EUR per day%s" % (
        cost, ", cost of %d not known" % unknown if unknown else "")
    text = "%d resource%s live%s, %s: keep or stop?" % (len(left), "" if len(left) == 1 else "s",
                                                        " since %s" % min(days) if days else ", start not known", said)
    return Question(text, left, min(days) if days else None, cost)



_BILLS = re.compile(r"\b(?:bills?|billed|costs?|keep\w* running|runs? on|läuft weiter|kostet|стоит|работает дальше)\b",
                    re.IGNORECASE)
