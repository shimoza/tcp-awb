"""How often a TCP service is needed: a heatmap of service by ISO week from the signals the Workbench already writes,
and a class per service that the recheck queue reads as a hint (the owner's word of 2026-12-06: a service we
practically never need is not refreshed ahead of demand; a service used often is kept in very good shape).

    awb kb demand [--weeks N] [--json] [--write]

The signals (docs/service-demand.md says why these and not others):
- ledger: an entry of the activity ledger (`<shared>/ledger/YYYY-Www.jsonl`) counts once for each service tag it
  carries, in the week of its date. Tags of rules/tags.txt that name no service (security, migration, pricing...)
  are left out (NOT_SERVICE).
- lab: a lab run log of a project (`notes/lab-runs/<run>.log` and its `full/` copy) counts once for each service it
  called in a week (the `## TIME METHOD SERVICE PATH` line of awb/labclient.py), however many calls it made.
- kb: the check history (`<shared>/recheck/history.tsv`): a dispute of a project counts once, the facts added to a
  service count once per day they were added (a harvest of thirty facts is one day of demand, not thirty).
The rechecks of our own runs are not demand and are not counted.

The class of a service, from the last COLD_WEEKS weeks (the current week included):
- hot: a signal in at least HOT_WEEKS of the last HOT_SPAN weeks;
- warm: a signal in the last COLD_WEEKS weeks, not hot;
- cold: no signal in the last COLD_WEEKS weeks (a service known only from the facts of the knowledge base);
- on-request: a service of COSTLY (a live run costs real money or hours) that is not hot, whatever its weeks.

`write` puts the heatmap as JSON into `<shared>/recheck/demand.json` (group readable, codes and counts only, never a
project code, a text or a path); the hourly work-side job `awb report --codes --to-shared` calls `refresh`, which
writes it once a day. `classes` reads it back for the recheck queue (awb/factqueue.py): a file older than STALE_DAYS
or missing gives no hint. Standard library and the core modules only.
"""
from __future__ import annotations

import datetime
import json
import os
import re
import sys
import time
from pathlib import Path

FILE = ("recheck", "demand.json")
WEEKS = 12
"""The weeks `awb kb demand` shows by default."""
COLD_WEEKS = 8
HOT_SPAN = 4
HOT_WEEKS = 3
COSTLY = frozenset({"mrs", "dli"})
"""Services whose live run costs real money or hours (a cluster, a queue of a big data job): run live only when a
partner asks a concrete question (the owner's word of 2026-12-06)."""
STALE_DAYS = 8
"""A demand file older than this gives the recheck queue no hint."""
CLASSES = ("hot", "warm", "cold", "on-request")
SIGNALS = ("ledger", "lab", "kb")
NOT_SERVICE = frozenset({
    "terraform", "ansible", "api", "pricing", "ms-licensing", "windows", "linux", "vdi", "sap", "backup", "dr",
    "migration", "network", "security", "monitoring", "logging", "identity", "storage", "database", "container", "ai",
    "hcs-general", "tender", "other", "openstack-projects", "ea10", "esa20", "eiece", "financial-dashboard",
    "consulting", "cloud-create", "managed-services", "marketplace", "image-management", "alert-service",
    "savings-plans", "oracle-optimized", "unknown"})
"""Tags of rules/tags.txt that name a topic, a tool or a contract, not a service."""
LAB_NAMES = {"premium-waf": "waf", "swr-api": "swr", "gaussdb-nosql": "geminidb", "gaussdb-mysql": "taurusdb",
             "antiddos": "anti-ddos", "rms": "config"}
"""The service name of a lab call where it differs from the tag of the service."""
LOG_CAP = 1024 * 1024 * 1024
"""What is read of one lab run log at most."""
_SERVICE_RE = re.compile(r"[a-z0-9][a-z0-9-]{0,39}")
_CALL_RE = re.compile(rb"^## (\d{4}-\d{2}-\d{2})\S* (?:GET|POST|PUT|DELETE|PATCH|HEAD) ([A-Za-z0-9][A-Za-z0-9-]{0,39}) ")


def week_of(day: datetime.date) -> str:
    y, w, _ = day.isocalendar()
    return "%d-W%02d" % (y, w)


def week_keys(today: datetime.date, weeks: int) -> list[str]:
    """The ISO weeks from `weeks - 1` weeks before the week of `today` to that week, oldest first."""
    monday = today - datetime.timedelta(days=today.weekday())
    return [week_of(monday - datetime.timedelta(weeks=k)) for k in range(weeks - 1, -1, -1)]


def service(name: str) -> str | None:
    """The service key of a tag or a lab service name, None for a topic tag or a malformed name."""
    s = LAB_NAMES.get(name.lower(), name.lower())
    if s in NOT_SERVICE or not _SERVICE_RE.fullmatch(s):
        return None
    return s


class Counts:
    """counts[service][week][signal], with what was read and what could not be."""

    def __init__(self):
        self.cells: dict[str, dict[str, dict[str, int]]] = {}
        self.read = {s: 0 for s in SIGNALS}
        self.unreadable = {s: 0 for s in SIGNALS}

    def add(self, name: str, week: str, signal: str, n: int = 1) -> None:
        s = service(name)
        if s is None:
            return
        cell = self.cells.setdefault(s, {}).setdefault(week, {})
        cell[signal] = cell.get(signal, 0) + n


# --------------------------------------------------------------------------- the signals


def from_ledger(c: Counts, entries, first: datetime.date) -> None:
    """One count per service tag of a ledger entry dated on or after `first`."""
    for e in entries:
        try:
            day = datetime.date.fromisoformat(e.date)
        except (TypeError, ValueError):
            continue
        if day < first:
            continue
        c.read["ledger"] += 1
        for t in dict.fromkeys(e.tags):
            c.add(t, week_of(day), "ledger")


def _log_names(folder: Path) -> list[Path]:
    out = []
    for sub in (folder, folder / "full"):
        try:
            with os.scandir(sub) as it:
                out += [Path(x.path) for x in it if x.name.endswith(".log") and x.is_file(follow_symlinks=False)]
        except OSError:
            continue
    return out


def scan_log(path: Path, first: datetime.date) -> set[tuple[str, str]]:
    """(service, week) of every call line of one lab run log dated on or after `first`. Raises OSError."""
    seen: set[tuple[str, str]] = set()
    low = first.isoformat().encode()
    fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK | os.O_CLOEXEC)
    with os.fdopen(fd, "rb") as fh:
        left = LOG_CAP
        for raw in fh:
            left -= len(raw)
            if left < 0:
                break
            if not raw.startswith(b"## "):
                continue
            m = _CALL_RE.match(raw)
            if m and m.group(1) >= low:
                seen.add((m.group(2).decode().lower(), week_of(datetime.date.fromisoformat(m.group(1).decode()))))
    return seen


def from_lab(c: Counts, folders, first: datetime.date) -> None:
    """One count per service a lab run log called in a week, for the logs of every project folder."""
    for folder in folders:
        for path in _log_names(Path(folder) / "notes" / "lab-runs"):
            try:
                pairs = scan_log(path, first)
            except OSError:
                c.unreadable["lab"] += 1
                continue
            c.read["lab"] += 1
            for name, week in pairs:
                c.add(name, week, "lab")


def from_history(c: Counts, checks, entries, first: datetime.date) -> None:
    """A dispute counts once; the facts added to a service count once per day."""
    by_id = {e.id: e for e in entries}
    days: set[tuple[str, str]] = set()
    for ch in checks:
        e = by_id.get(ch.id)
        if e is None or ch.outcome not in ("disputed", "added") or ch.date < first.isoformat():
            continue
        c.read["kb"] += 1
        name = e.tags[0] if e.tags else "unknown"
        week = week_of(datetime.date.fromisoformat(ch.date))
        if ch.outcome == "disputed":
            c.add(name, week, "kb")
        elif (name, ch.date) not in days:
            days.add((name, ch.date))
            c.add(name, week, "kb")


# --------------------------------------------------------------------------- the classes and the view


def classify(cells: dict[str, dict[str, int]], name: str, today: datetime.date) -> str:
    weeks = week_keys(today, COLD_WEEKS)
    busy = [w for w in weeks if sum(cells.get(w, {}).values())]
    hot = len([w for w in busy if w in weeks[-HOT_SPAN:]]) >= HOT_WEEKS
    if name in COSTLY and not hot:
        return "on-request"
    return "hot" if hot else "warm" if busy else "cold"


def view(c: Counts, known, today: datetime.date, weeks: int = WEEKS) -> dict:
    """The heatmap: the weeks shown, and per service its class, the total of the weeks shown, the last week with a
    signal and, for each week shown that has one, the count by signal and the total. `known` are the services of the
    knowledge base, listed (cold) even without a signal."""
    keys = week_keys(today, weeks)
    names = set(c.cells)
    for k in known:
        s = service(k)
        if s:
            names.add(s)
    rows = []
    for name in names:
        cells = c.cells.get(name, {})
        shown = {}
        for w in keys:
            cell = cells.get(w)
            if cell:
                shown[w] = dict(sorted(cell.items()), total=sum(cell.values()))
        busy = sorted(w for w, cell in cells.items() if sum(cell.values()))
        rows.append({"service": name, "class": classify(cells, name, today),
                     "total": sum(x["total"] for x in shown.values()), "last": busy[-1] if busy else "",
                     "weeks": shown})
    rank = {k: i for i, k in enumerate(CLASSES)}
    rows.sort(key=lambda r: (rank[r["class"]], -r["total"], r["service"]))
    return {"today": today.isoformat(), "weeks": keys, "signals": list(SIGNALS),
            "rule": {"hot": "a signal in at least %d of the last %d weeks" % (HOT_WEEKS, HOT_SPAN),
                     "warm": "a signal in the last %d weeks, not hot" % COLD_WEEKS,
                     "cold": "no signal in the last %d weeks" % COLD_WEEKS,
                     "on-request": "costly to run live (%s) and not hot" % ", ".join(sorted(COSTLY))},
            "read": dict(c.read), "unreadable": dict(c.unreadable),
            "classes": {k: sum(r["class"] == k for r in rows) for k in CLASSES},
            "services": rows}


def gather(today: datetime.date, weeks: int = WEEKS, p=None) -> dict:
    """The view from the signals of this host. A signal that cannot be read counts as unreadable, never fails."""
    from awb import config, factstats, kb, ledger, projects

    p = p or config.paths()
    span = max(weeks, COLD_WEEKS)
    first = today - datetime.timedelta(days=today.weekday()) - datetime.timedelta(weeks=span - 1)
    c = Counts()
    try:
        from_ledger(c, ledger.load(p, start=first.isoformat()), first)
    except (ledger.LedgerError, OSError):
        c.unreadable["ledger"] += 1
    try:
        folders = [r.path for r in projects.load(p) if r.state != "deleted"]
    except (projects.ProjectError, OSError):
        folders = []
        c.unreadable["lab"] += 1
    from_lab(c, folders, first)
    try:
        entries = [e for e in kb.load() if not e.is_retired]
    except (kb.KBError, OSError):
        entries = []
        c.unreadable["kb"] += 1
    from_history(c, factstats.load(), entries, first)
    return view(c, {e.tags[0] for e in entries if e.tags}, today, weeks)


# --------------------------------------------------------------------------- the file


def path(p=None) -> Path:
    from awb import config

    return (p or config.paths()).shared.joinpath(*FILE)


def write(v: dict, target: Path | None = None) -> Path:
    """The view as JSON into the shared folder recheck, group readable, in one step."""
    from awb import safefile

    target = Path(target) if target is not None else path()
    target.parent.mkdir(parents=True, exist_ok=True)
    data = dict(v, generated=time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()))
    safefile.publish_shared(target, json.dumps(data, indent=1, sort_keys=True) + "\n")
    return target


def refresh(today: datetime.date | None = None, target: Path | None = None, err=None) -> bool:
    """Write the file when it is missing or was written before today; never fails its caller (the hourly job of
    the report codes). True when it was written."""
    today = today or datetime.date.today()
    target = Path(target) if target is not None else path()
    try:
        st = os.lstat(target)
        if datetime.date.fromtimestamp(st.st_mtime) >= today:
            return False
    except FileNotFoundError:
        pass
    except OSError:
        return False
    try:
        write(gather(today), target)
        return True
    except Exception as exc:           # noqa: BLE001 - a hint, never the reason the report job fails
        (err or (lambda s: print(s, file=sys.stderr)))("note: the service demand was not written (%s)"
                                                       % type(exc).__name__)
        return False


def classes(target: Path | None = None, now: float | None = None) -> dict[str, str]:
    """service -> class from the demand file; empty (no hint) when it is missing, unreadable or older than
    STALE_DAYS."""
    from awb import safefile

    target = Path(target) if target is not None else path()
    try:
        st = os.lstat(target)
        if (now if now is not None else time.time()) - st.st_mtime > STALE_DAYS * 86400:
            return {}
        v = json.loads(safefile.read_head(target, 4 * 1024 * 1024).decode("utf-8"))
        return {r["service"]: r["class"] for r in v.get("services", ())
                if isinstance(r, dict) and r.get("class") in CLASSES and isinstance(r.get("service"), str)}
    except (OSError, ValueError, AttributeError, TypeError):
        return {}


# --------------------------------------------------------------------------- the command


def lines(v: dict) -> list[str]:
    weeks = v["weeks"]
    out = ["service demand, weeks %s to %s (signals: %s; a cell is the total of the week, . for none)"
           % (weeks[0], weeks[-1], ", ".join(v["signals"])),
           "classes: " + ", ".join("%s %d" % (k, v["classes"][k]) for k in CLASSES),
           "%-14s %-10s %5s  %s" % ("service", "class", "total", " ".join(w[-3:] for w in weeks))]
    for r in v["services"]:
        cells = " ".join("%3s" % (r["weeks"][w]["total"] if w in r["weeks"] else ".") for w in weeks)
        out.append("%-14s %-10s %5d  %s" % (r["service"], r["class"], r["total"], cells))
    out.append("read: " + ", ".join("%s %d" % (k, v["read"][k]) for k in v["signals"]))
    bad = [k for k in v["signals"] if v["unreadable"].get(k)]
    if bad:
        out.append("unreadable: " + ", ".join("%s %d" % (k, v["unreadable"][k]) for k in bad))
    for k in CLASSES:
        out.append("%s: %s" % (k, v["rule"][k]))
    return out


def cmd_demand(args, today: datetime.date) -> int:
    if not 1 <= args.weeks <= 104:
        print("awb kb demand: --weeks takes 1 to 104", file=sys.stderr)
        return 2
    v = gather(today, args.weeks)
    if args.write:
        try:
            print("written %s" % write(v))
        except OSError as exc:
            print("awb kb demand: the demand file was not written (%s)" % type(exc).__name__, file=sys.stderr)
            return 1
    if args.json:
        print(json.dumps(v, indent=1, sort_keys=True))
    elif not args.write:
        for x in lines(v):
            print(x)
    return 0


def add_parsers(sub) -> None:
    s = sub.add_parser("demand", help="how often each TCP service is needed: a heatmap of service by week and a "
                                      "class (hot, warm, cold, on-request) the recheck queue reads as a hint")
    s.add_argument("--weeks", type=int, default=WEEKS, help="how many weeks to show (default %d)" % WEEKS)
    s.add_argument("--json", action="store_true", help="the heatmap as JSON, the data of the console")
    s.add_argument("--write", action="store_true", help="write the heatmap to <shared>/%s" % "/".join(FILE))
    s.set_defaults(func=cmd_demand)
