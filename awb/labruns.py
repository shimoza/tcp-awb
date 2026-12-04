"""The records of the lab runs (task LR), owner side: <vault>/lab-runs/<run>.json, mode 600.

The key service (awb/tcp/labadmin.py) writes them; `awb owner status` (awb/ownerwait.py) reads them for the runs
open for more than OLD_AFTER seconds and the runs that ended with failed deletes. A record holds the run id, the
project code, the tenant alias, a note, the state (open, ended), the start, the count of calls and every resource
the run made with the call that deletes it and its state (live, removed, failed). Standard library only; core code,
so the owner status needs no module of the platform package.
"""
from __future__ import annotations

import json
import os
import re
import secrets as _secrets
import tempfile
import time
from datetime import datetime, timezone
from pathlib import Path

from awb import tenantname

OLD_AFTER = 2 * 3600
KEPT_DAYS = 7
"""Days a kept create of a run (task LK) shows in `awb owner status` after it was kept."""
RUN_RE = re.compile(r"^run-\d{8}-\d{6}-[a-z0-9]{4}$")
ANSWER_HOLD_DAYS = 15
"""The owner's rule of 2026-12-02 (ask 2026-12-02-tcp-j5sy-2): an open run that backs a customer answer keeps its
resources until he checked the answer and says so. The hold ends after these days (the 15-day stop limit of RDS):
the run is then reported and ended as any other."""
ANSWER_FOLDERS = ("deliverables", "reviews")
ANSWER_FILES_MAX = 400
ANSWER_FILE_BYTES = 2 * 1024 * 1024
ANSWER_MAX = 10


def runs_dir(p) -> Path:
    return Path(p.vault) / "lab-runs"


def save(p, run: dict) -> None:
    folder = runs_dir(p)
    folder.mkdir(parents=True, exist_ok=True)
    os.chmod(folder, 0o700)
    fd, tmp = tempfile.mkstemp(prefix=".run.", dir=folder)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as fh:
            json.dump(run, fh, indent=1, sort_keys=True)
        os.chmod(tmp, 0o600)
        os.replace(tmp, folder / ("%s.json" % run["id"]))
    except BaseException:
        if os.path.exists(tmp):
            os.unlink(tmp)
        raise


def load_runs(p) -> list[dict]:
    out = []
    try:
        names = sorted(os.listdir(runs_dir(p)))
    except OSError:
        return []
    for name in names:
        if not name.endswith(".json") or not RUN_RE.match(name[:-5]):
            continue
        try:
            run = json.loads((runs_dir(p) / name).read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        if isinstance(run, dict) and run.get("id") == name[:-5]:
            out.append(run)
    return out


def open_run(p, project: str, tenant: str) -> dict | None:
    return next((r for r in load_runs(p) if r.get("project") == project and tenantname.same(r.get("tenant"), tenant)
                 and r.get("state") == "open"), None)


def leftovers(run: dict) -> list[dict]:
    return [c for c in run.get("created", []) if c.get("state") in ("live", "failed", "left", "unrecorded")]


def unproven(run: dict) -> list[dict]:
    """The creates a delete of the session set to removed whose read after it was not done yet (their delete answered
    2xx, which proves nothing): copies in the state "unproven". The end of the run reads them again; until then the
    status and the owner status list them (ask 2026-12-02-tcp-j5sy-4)."""
    return [dict(c, state="unproven") for c in run.get("created", []) if c.get("state") == "removed"
            and c.get("unproven")]


def answer_files(folder, run_id: str) -> list[str]:
    """The files under deliverables/ and reviews/ of the project folder that cite the run id (a claim's evidence
    notes/lab-runs/<run>.log, a line of a deliverable): the link of a run to the answer it backs. Relative paths,
    at most ANSWER_MAX; links, large and unreadable files are skipped; [] when the folder cannot be read."""
    if not isinstance(run_id, str) or not RUN_RE.match(run_id):
        return []
    needle = run_id.encode()
    out: list[str] = []
    seen = 0
    root = Path(folder)
    for top in ANSWER_FOLDERS:
        for base, dirs, files in os.walk(root / top):
            dirs[:] = sorted(d for d in dirs if not d.startswith("."))
            for name in sorted(files):
                seen += 1
                if seen > ANSWER_FILES_MAX or len(out) >= ANSWER_MAX:
                    return out
                path = Path(base) / name
                try:
                    if path.is_symlink() or path.stat().st_size > ANSWER_FILE_BYTES:
                        continue
                    if needle in path.read_bytes():
                        out.append(path.relative_to(root).as_posix())
                except (OSError, ValueError):
                    continue
    return out


def held_for_answer(run: dict, now: float | None = None) -> bool:
    """True while an open run backs an answer the owner has not checked: it names an answer (`awb lab run answer`
    or a cited file), carries no owner's word of the check and is younger than ANSWER_HOLD_DAYS days."""
    now = time.time() if now is None else now
    return (run.get("state") == "open" and bool(run.get("answers")) and not run.get("answer_checked")
            and now - float(run.get("started_ts") or now) < ANSWER_HOLD_DAYS * 86400)


def kept_dir(p) -> Path:
    return Path(p.vault) / "lab-kept"


def load_kept(p, project: str | None = None) -> list[dict]:
    """The buckets kept past the end of a run (`awb lab run end --keep`), one record per bucket: project, tenant,
    region, kind, name, run, date and the deletes (the bucket and the objects the run made in it)."""
    out = []
    try:
        names = sorted(os.listdir(kept_dir(p)))
    except OSError:
        return []
    for name in names:
        code = name[:-5]
        if not name.endswith(".json") or (project is not None and code != project):
            continue
        try:
            rows = json.loads((kept_dir(p) / name).read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        if isinstance(rows, list):
            out += [dict(r, project=code) for r in rows if isinstance(r, dict) and r.get("name")]
    return out


def save_kept(p, project: str, rows: list[dict]) -> None:
    folder = kept_dir(p)
    folder.mkdir(parents=True, exist_ok=True)
    os.chmod(folder, 0o700)
    fd, tmp = tempfile.mkstemp(prefix=".kept.", dir=folder)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as fh:
            json.dump([{k: v for k, v in r.items() if k != "project"} for r in rows], fh, indent=1, sort_keys=True)
        os.chmod(tmp, 0o600)
        os.replace(tmp, folder / ("%s.json" % project))
    except BaseException:
        if os.path.exists(tmp):
            os.unlink(tmp)
        raise


def new_id(clock=time.time) -> str:
    stamp = datetime.fromtimestamp(clock(), timezone.utc).strftime("%Y%m%d-%H%M%S")
    return "run-%s-%s" % (stamp, "".join(_secrets.choice("abcdefghijkmnpqrstuvwxyz23456789") for _ in range(4)))


def attention(p, now: float | None = None) -> list[dict]:
    """The runs the owner hears of: open for more than OLD_AFTER seconds, or ended with failed deletes."""
    now = time.time() if now is None else now
    out = []
    for run in load_runs(p):
        left = leftovers(run) + unproven(run)
        if run.get("state") == "open" and now - float(run.get("started_ts") or now) > OLD_AFTER:
            try:                        # every call of the run rewrites its record: the last change is the last call
                last = os.stat(runs_dir(p) / ("%s.json" % run["id"])).st_mtime
            except OSError:
                last = None
            out.append(dict(run, why="open", hours=int((now - float(run["started_ts"])) // 3600), left=left,
                            last_ts=last, held=held_for_answer(run, now)))
        elif run.get("state") == "ended" and any(c.get("state") in ("failed", "unrecorded", "unproven")
                                                     for c in left):
            out.append(dict(run, why="failed", left=left))
    return out


def kept(p, now: float | None = None) -> list[dict]:
    """The creates kept on purpose (task LK) within KEPT_DAYS days: project, tenant, run, label, id, reason."""
    now = time.time() if now is None else now
    out = []
    for run in load_runs(p):
        for c in run.get("created", []):
            if c.get("state") == "kept" and now - float(c.get("kept_ts") or 0) <= KEPT_DAYS * 86400:
                d = c.get("delete") or {}
                rid = str(d.get("path") or "").rstrip("/").rsplit("/", 1)[-1]
                servers = (d.get("body") or {}).get("servers") if isinstance(d.get("body"), dict) else None
                if isinstance(servers, list) and servers and isinstance(servers[0], dict):
                    rid = str(servers[0].get("id") or rid)
                out.append({"project": run.get("project"), "tenant": run.get("tenant"), "run": run.get("id"),
                            "label": c.get("label"), "id": rid, "reason": c.get("reason") or "",
                            "kept_ts": float(c.get("kept_ts") or 0)})
    return out
