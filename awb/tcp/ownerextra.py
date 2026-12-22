"""What the owner status file carries for the console beyond the lists (console gaps of 2026-11-28).

Built by the owner's timer (`awb owner status --write`, awb/tcp/owner.py), checked by awb/status_shape.py and served
by owner-actions: codes, counts, days and fixed words. The two free texts of a grant (his word, the reason of an
egress grant) go through the screen of the owner status.

    career_feed    gap 11: the newest cv-evidence-DATE.md of <shared>/career-feed/ (awb career feed): its date, its
                   records (the `## ev-` headings, a count and nothing of the text) and `late`, true when this week
                   has no feed and Saturday 12:00 German time has passed
    imports        gap 8: per customer of the intake rows the first IMPORTS_MAX lines of `awb import CODE
                   --redo-list` (number, stamp, files, folder import or not)
    grants         gap 6: the bucket grants (awb tenant bucket-grants) and the egress grants (awb egress allow --list)
    kept           gap 6: the buckets awb lab run end --keep left
    lab_runs       gap 9: the open lab runs with their age, calls and what an end would still delete
    migration      the kit buckets of the customer tenants and the targets of a migration a run kept (migrate-veeam)
    requests       the request items of the ledger (awb ledger request: a side task done inside a project session)
                   of the last REQUEST_DAYS days, newest first: date, start and end (German time), host project,
                   kind, tags, minutes and the plain description as written

The owner's timer also writes `<shared>/owner-waits/holds.json` (`holds`, `write_holds`): per project code the
bucket grants it holds, its kept buckets and its open lab run. The console data service reads it for the project
page (`awb.tcp.web.holds.read`): it cannot read the vault side, where the grants, the kept list and the run records live.
"""
from __future__ import annotations

import datetime as dt
import importlib
import os
import re
from pathlib import Path

from awb import codes
from awb.tcp.web import holds as _holds
from awb.tcp.web.holds import (NAMES_MAX, _BUCKET_RE, _DAY_RE, _PROJECT_RE, _REGION_RE, _RUN_RE, _TENANT_RE,
                               _TIME_RE, _full)

IMPORTS_MAX = 5
REQUEST_DAYS = 30
REQUEST_ROWS = 200
FEED_RE = re.compile(r"cv-evidence-(\d{4}-\d{2}-\d{2})\.md")
FEED_READ_MAX = 4 * 1024 * 1024
LATE_WEEKDAY, LATE_HOUR = 5, 12
"""The feed is written on Fridays: a week without one is late from Saturday 12:00 German time."""


def _utc_now() -> dt.datetime:
    return dt.datetime.now(dt.timezone.utc)


def career_feed(p, now: dt.datetime | None = None) -> dict:
    """{"date", "records", "late"} of the newest feed file; date and records None when the folder has none."""
    from awb import career, when
    from awb.tcp.web import nowhealth

    folder = Path(p.shared) / career.FEED_DIR
    days = []
    try:
        for name in os.listdir(folder):
            m = FEED_RE.fullmatch(name)
            if m:
                try:
                    days.append(dt.date.fromisoformat(m.group(1)))
                except ValueError:
                    continue
    except OSError:
        pass
    newest = max(days) if days else None
    records = None
    if newest is not None:
        raw = nowhealth._read_small(folder / (career.FEED_NAME % newest.isoformat()), FEED_READ_MAX)
        if raw is not None:
            records = sum(1 for line in raw.split(b"\n") if line.startswith(b"## ev-"))
    local = when.local(now or _utc_now())
    monday = local.date() - dt.timedelta(days=local.weekday())
    this_week = newest is not None and newest >= monday
    late = not this_week and (local.weekday(), local.hour) >= (LATE_WEEKDAY, LATE_HOUR)
    return {"date": newest.isoformat() if newest else None, "records": records, "late": late}


def requests(p, today: dt.date | None = None) -> dict:
    """{"readable", "since", "rows"}: the request items of the ledger from REQUEST_DAYS days back, newest first, at
    most REQUEST_ROWS. A ledger that cannot be read gives no rows and readable false."""
    from awb import ledger

    day = today or ledger.today()
    since = day - dt.timedelta(days=REQUEST_DAYS - 1)
    try:
        reqs = ledger.requests_of(ledger.load(p, since, day))
    except (ledger.LedgerError, OSError):
        return {"readable": False, "since": since.isoformat(), "rows": []}
    rows = [{"date": e.date, "start": e.start, "end": e.end, "inside": e.inside, "kind": e.kind,
             "tags": list(e.tags), "minutes": e.minutes, "done": e.done} for e in reversed(reqs)]
    return {"readable": True, "since": since.isoformat(), "rows": rows[:REQUEST_ROWS]}


def _import_module():
    """awb/importcmd.py, loaded by name: `awb import` is a command of the owner and no daemon imports it; the
    owner's minute timer, which calls this, is a oneshot and runs new code at each start (DYNAMIC of awb/deploy.py)."""
    return importlib.import_module("awb.importcmd")


def imports_of(p, customer: str) -> list[dict]:
    """The newest IMPORTS_MAX imports of the customer that wrote copies, as `awb import CODE --redo-list` numbers
    them: {"n", "stamp", "files", "folder"} and on the import of the last redo "redo_tokens" {before, after} (the
    total tokens of `awb compare` of the earlier against the redo's report); [] when there is none or the reports cannot be read."""
    try:
        importcmd = _import_module()
        found = importcmd._imports(p, customer)
        last = importcmd.redo_compare(p, customer)
    except Exception:
        return []
    out = []
    for n, (stamp, rows, paths) in enumerate(found[:IMPORTS_MAX], 1):
        if not importcmd.STAMP_RE.fullmatch(stamp):
            continue
        row = {"n": n, "stamp": stamp, "files": len(rows), "folder": bool(paths)}
        if last and last.get("stamp") == stamp:
            row["redo_tokens"] = {"before": last["before"], "after": last["after"]}
        out.append(row)
    return out


# --------------------------------------------------------------------------- gaps 6 and 9: grants, kept, lab runs

ROWS_MAX = 200
TEXT_MAX = 200


def _z(t: dt.datetime) -> str:
    return t.astimezone(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _text(value) -> str:
    from awb.tcp.web import nowhealth

    return nowhealth._line(value if isinstance(value, str) else "", TEXT_MAX)


def grants(p, screen, egress_folder: Path | None = None, now: float | None = None) -> dict:
    """{"readable", "bucket", "egress"}: the bucket grants of `awb tenant bucket-grants` (tenant, bucket, project,
    day, his word) and the egress grants of `awb egress allow --list` (host, project, until, active, the reason).
    His word and the reason pass `screen` (the screen of the queue texts) and are withheld with the class on a
    finding. readable is False when a grants file is there and cannot be trusted or parsed (C-47: never shown as
    "no grant")."""
    import time

    from awb import egressgrant
    from awb.tcp import bucketgrant
    from awb.tcp.web import nowhealth

    readable = True
    try:
        held = sorted(bucketgrant._load_for_write(p), key=lambda e: (e["tenant"], e["bucket"]))[:ROWS_MAX]
    except Exception:
        held, readable = [], False
    now = time.time() if now is None else now
    try:
        folder = egress_folder if egress_folder is not None else egressgrant.Owner().dir()
        text = egressgrant.read_trusted(Path(folder) / egressgrant.GRANTS_FILE, os.getuid()) or ""
        allowed, bad = egressgrant.parse(text)
        readable = readable and not bad
    except Exception:
        allowed, readable = [], False
    allowed = sorted(allowed, key=lambda g: (g.until, g.host, g.project))[:ROWS_MAX]
    shown = nowhealth.screen_all([_text(e["word"]) for e in held] + [_text(g.why) for g in allowed], screen)
    words, whys = shown[:len(held)], shown[len(held):]
    return {"readable": readable,
            "bucket": [{"tenant": e["tenant"], "bucket": e["bucket"], "project": e["project"], "day": e["day"],
                        "word": word or None, "withheld": withheld} for e, (word, withheld) in zip(held, words)],
            "egress": [{"host": g.host, "project": g.project, "until": g.until, "active": g.active(now),
                        "why": why or None, "withheld": withheld} for g, (why, withheld) in zip(allowed, whys)]}


MIGRATION_ALIAS_RE = re.compile(r"[a-z][a-z0-9-]{1,31}")
MIGRATION_NAME_RE = re.compile(r"migr-vm-[a-z0-9][a-z0-9-]{0,60}")
MIGRATION_TOKEN_RE = re.compile(r"<bucket:%s:[a-z0-9][a-z0-9-]{0,30}>" % codes.CUST)


def migration(p) -> dict:
    """{"readable", "kit", "targets"} (D1 and D3 of the migrate-veeam design, 2026-11-30): the kit buckets of the
    customer tenants (awb tenant kit: tenant, bucket as its token when its name is registered, day) and what a lab run
    on a customer tenant kept as the target of a migration (project, tenant, kind, name migr-vm-*, run, day). Codes,
    aliases, tokens and plain names of the target only."""
    from awb import handles, labruns
    from awb.tcp import kitbucket

    readable = True
    try:
        kits = kitbucket._load_for_write(p)
    except Exception:
        kits, readable = [], False
    kit = []
    for e in kits[:ROWS_MAX]:
        bucket = handles.mask(e["bucket"])
        if _full(MIGRATION_ALIAS_RE, e["tenant"]) and _full(_DAY_RE, e["day"]) and (
                _full(_BUCKET_RE, bucket) or _full(MIGRATION_TOKEN_RE, bucket)):
            kit.append({"tenant": e["tenant"], "bucket": bucket, "day": e["day"]})
    targets = []
    try:
        runs = labruns.load_runs(p)
    except Exception:
        runs, readable = [], False
    for run in runs:
        if not _full(_RUN_RE, run.get("id")) or not _full(_PROJECT_RE, run.get("project")) \
                or not _full(MIGRATION_ALIAS_RE, run.get("tenant")):
            continue
        servers = {str(c.get("target_name")) for c in run.get("created", []) if c.get("target_name")}
        for c in run.get("created", []):
            if not c.get("target") or c.get("state") != "kept":
                continue
            name = c.get("target_name") or next((s_ for s_ in servers if str(c.get("name") or "").startswith(s_)), None)
            if not _full(MIGRATION_NAME_RE, name or ""):
                continue
            day = str(c.get("kept_at") or "")[:10]
            targets.append({"project": run["project"], "tenant": run["tenant"],
                            "kind": "server" if c.get("target_name") else "volume", "name": name, "run": run["id"],
                            "day": day if _full(_DAY_RE, day) else None})
    return {"readable": readable, "kit": sorted(kit, key=lambda r: r["tenant"]),
            "targets": sorted(targets, key=lambda r: (r["project"], r["run"], r["name"]))[:ROWS_MAX]}


def kept(p) -> list[dict]:
    """The buckets `awb lab run end --keep` left (B-083): project, tenant, region, bucket, run, date; a record of
    another shape is left out."""
    from awb import labruns

    out = []
    for r in labruns.load_kept(p):
        row = {"project": r.get("project"), "tenant": r.get("tenant"), "region": r.get("region"),
               "bucket": r.get("name"), "run": r.get("run"), "date": r.get("date")}
        if (_full(_PROJECT_RE, row["project"]) and _full(_TENANT_RE, row["tenant"]) and _full(_BUCKET_RE, row["bucket"])
                and (row["region"] is None or _full(_REGION_RE, row["region"]))
                and (row["run"] is None or _full(_RUN_RE, row["run"]))
                and (row["date"] is None or _full(_DAY_RE, row["date"]))):
            out.append(row)
    return sorted(out, key=lambda r: (r["project"], r["bucket"]))[:ROWS_MAX]


def lab_runs(p, kept_rows: list[dict] | None = None) -> list[dict]:
    """The open lab runs (awb lab run): project, id, tenant, started, last_call (the last change of the run
    record: every call rewrites it), calls, live_creates (what an end would still delete) and kept, the kept
    buckets of the project, and for_answer: true only on a run that backs an answer the owner has not checked
    (labruns.held_for_answer: an answer the run names or a file of the project that cites it; the end waits for his
    word), and progress ({step, of, at, next}) only on a run whose session reported it (`awb lab run progress`).
    Codes, counts and times only; the oldest first."""
    from awb import labruns

    kept_rows = kept(p) if kept_rows is None else kept_rows
    out = []
    for run in labruns.load_runs(p):
        if run.get("state") != "open" or not _full(_RUN_RE, run.get("id")) or not _full(_PROJECT_RE, run.get("project")) \
                or not _full(_TENANT_RE, run.get("tenant")) or not _full(_TIME_RE, run.get("started")):
            continue
        try:
            last = _z(dt.datetime.fromtimestamp(os.stat(labruns.runs_dir(p) / ("%s.json" % run["id"])).st_mtime,
                                                dt.timezone.utc))
        except OSError:
            last = None
        calls = run.get("calls")
        row = {"project": run["project"], "id": run["id"], "tenant": run["tenant"], "started": run["started"],
               "last_call": last, "calls": calls if type(calls) is int and 0 <= calls <= 10 ** 7 else 0,
               "live_creates": min(len(labruns.leftovers(run)), 10 ** 5),
               "kept": sum(1 for k in kept_rows if k["project"] == run["project"])}
        if _held_for_answer(p, run):
            row["for_answer"] = True
        progress = labruns.progress_of(run)
        if progress is not None:
            row["progress"] = progress      # step N of M and the next check, as the session reported it
        out.append(row)
    return sorted(out, key=lambda r: (r["started"], r["id"]))[:ROWS_MAX]


def _held_for_answer(p, run: dict) -> bool:
    """labruns.held_for_answer, with the files of the project that cite the run (read when the folder can be read
    from here; the key service records them in the run at its first end anyway)."""
    from awb import labruns, projects

    if labruns.held_for_answer(run):
        return True
    if run.get("answer_checked"):
        return False
    try:
        row = next((r for r in projects.load(p) if r.code == run["project"]), None)
        folder = getattr(row, "path", None)
        cited = labruns.answer_files(folder, run["id"]) if isinstance(folder, str) and folder else []
    except Exception:
        return False
    return bool(cited) and labruns.held_for_answer(dict(run, answers=cited))


def holds(grant_data: dict, kept_rows: list[dict], runs: list[dict], now: dt.datetime | None = None) -> dict:
    """The summary for the project pages, per project code: the bucket grants it holds (tenant, bucket), its kept
    buckets (names) and its open lab run. The console data service reads it (it cannot read the vault side)."""
    projects: dict[str, dict] = {}

    def of(code):
        return projects.setdefault(code, {"bucket_grants": [], "kept_buckets": [], "lab_run": None})

    for g in grant_data.get("bucket", []):
        if len(of(g["project"])["bucket_grants"]) < NAMES_MAX:
            of(g["project"])["bucket_grants"].append({"tenant": g["tenant"], "bucket": g["bucket"]})
    for k in kept_rows:
        if len(of(k["project"])["kept_buckets"]) < NAMES_MAX:
            of(k["project"])["kept_buckets"].append(k["bucket"])
    for r in runs:
        if of(r["project"])["lab_run"] is None:
            of(r["project"])["lab_run"] = {k: r[k] for k in ("id", "tenant", "started", "last_call", "calls",
                                                             "live_creates", "kept", "for_answer", "progress")
                                           if k in r}
    return {"version": 1, "written": _z(now or _utc_now()), "grants_readable": bool(grant_data.get("readable")),
            "projects": projects}


holds_path = _holds.path


def write_holds(p, data: dict) -> bool:
    """Write the summary into the folder of the shared side that seal/setup.sh made (mode 640); False when the
    folder is not there or cannot be written. The folder is never made here."""
    import json
    import stat
    import tempfile

    path = holds_path(p)
    try:
        if not stat.S_ISDIR(os.lstat(path.parent).st_mode):
            return False
        fd, tmp = tempfile.mkstemp(prefix=".holds.", dir=path.parent)
    except OSError:
        return False
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as fh:
            fh.write(json.dumps(data, sort_keys=True) + "\n")
        os.chmod(tmp, 0o640)
        os.replace(tmp, path)
    except OSError:
        if os.path.exists(tmp):
            os.unlink(tmp)
        return False
    return True
