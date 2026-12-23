"""The records of the lab runs (task LR), owner side: <vault>/lab-runs/<run>.json, mode 600.

The key service (awb/tcp/labadmin.py) writes them; `awb owner status` (awb/ownerwait.py) reads them for the runs
open for more than OLD_AFTER seconds and the runs that ended with failed deletes. A record holds the run id, the
project code, the tenant alias, a note, the state (open, ended), the start, the count of calls and every resource
the run made with the call that deletes it and its state (live, removed, failed). It also holds the progress the
session reports (`awb lab run progress`: step N of M and the next check), which the owner status, the console and
the mail at the end of the run read: the session writes it here through the key service and never into STATE.md. Standard library only; core code,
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


PROGRESS_STEPS = 99
PROGRESS_NEXT_MINUTES = 24 * 60
MAIL_MIN_SECONDS = 15 * 60
"""A run that was open at least this long mails its verdict when it ends; a shorter one only when it reported
progress or ends with something left (a clean probe of a few minutes stays silent)."""
_TIME_FORM = "%Y-%m-%dT%H:%M:%SZ"


def _time(text) -> datetime | None:
    try:
        return datetime.strptime(text, _TIME_FORM).replace(tzinfo=timezone.utc) if isinstance(text, str) else None
    except ValueError:
        return None


def new_progress(step, of, next_minutes=None, now: float | None = None) -> dict:
    """The progress a session reports for its open run (UX review 2026-12-21, fix 4): step N of M and, when it
    waits, in how many minutes it looks again. Counts and times only, no text of the session: the record is shown
    to the owner on the console and in a mail. ValueError names what is wrong."""
    if type(step) is not int or type(of) is not int or not 1 <= step <= of <= PROGRESS_STEPS:
        raise ValueError("progress is STEP OF, two whole numbers with 1 <= STEP <= OF <= %d" % PROGRESS_STEPS)
    if next_minutes is not None and (type(next_minutes) is not int
                                     or not 1 <= next_minutes <= PROGRESS_NEXT_MINUTES):
        raise ValueError("the next check is in 1 to %d minutes" % PROGRESS_NEXT_MINUTES)
    now = time.time() if now is None else now
    stamp = lambda t: datetime.fromtimestamp(t, timezone.utc).strftime(_TIME_FORM)  # noqa: E731
    return {"step": step, "of": of, "at": stamp(now),
            "next": stamp(now + next_minutes * 60) if next_minutes is not None else None}


def progress_of(run: dict) -> dict | None:
    """The progress of a run record in its checked form ({step, of, at, next}), else None."""
    pr = run.get("progress") if isinstance(run, dict) else None
    if not isinstance(pr, dict) or type(pr.get("step")) is not int or type(pr.get("of")) is not int \
            or not 1 <= pr["step"] <= pr["of"] <= PROGRESS_STEPS or _time(pr.get("at")) is None \
            or not (pr.get("next") is None or _time(pr.get("next")) is not None):
        return None
    return {"step": pr["step"], "of": pr["of"], "at": pr["at"], "next": pr.get("next")}


def progress_text(pr: dict, now: float | None = None) -> str:
    """`step 3 of 7, next check 14:20 MEZ` in German time; a check time that has passed reads `check was due`, a
    progress without one names when it was reported."""
    from awb import when

    now_t = datetime.fromtimestamp(time.time() if now is None else now, timezone.utc)
    day = when.today(now_t)
    head = "step %d of %d" % (pr["step"], pr["of"])
    nxt = _time(pr.get("next"))
    if nxt is None:
        return "%s, reported %s" % (head, when.hm(_time(pr["at"]), day))
    return "%s, %s %s" % (head, "next check" if nxt >= now_t else "check was due", when.hm(nxt, day))


def progress_lines(p, now: float | None = None) -> list[str]:
    """One line per open run that reported progress, for `awb owner status`: the project, the tenant and
    `progress_text`. The oldest run first."""
    out = []
    for run in sorted(load_runs(p), key=lambda r: str(r.get("started") or "")):
        pr = progress_of(run) if run.get("state") == "open" else None
        if pr is not None:
            out.append("%s  lab run on %s: %s" % (run.get("project") or "?", run.get("tenant") or "?",
                                                  progress_text(pr, now)))
    return out


def verdict(run: dict, now: float | None = None) -> tuple[str, str]:
    """(subject, message) of the one mail a run sends when it ends: clean or red with the counts by state, the kinds
    of what is left, how long it was open and its last progress. Codes, kinds, counts and times only: no name of a
    resource and no text of the session."""
    from awb import when

    rows = [c for c in run.get("created", []) if isinstance(c, dict)]
    count = lambda *states: sum(1 for c in rows if c.get("state") in states)  # noqa: E731
    left = [c for c in rows if c.get("state") in ("failed", "left", "unrecorded")]
    now = time.time() if now is None else now
    minutes = max(0, int((now - float(run.get("started_ts") or now)) // 60))
    word = "clean" if not left else "red, %d left" % len(left)
    subject = "Workbench: lab run of %s on %s ended %s" % (run.get("project"), run.get("tenant"), word)
    lines = ["Lab run %s of %s on %s ended %s." % (run.get("id"), run.get("project"), run.get("tenant"),
                                                   "clean" if not left else "red"),
             "Open %d h %02d min, until %s." % (minutes // 60, minutes % 60,
                                               when.full(datetime.fromtimestamp(now, timezone.utc))),
             "Created %d, removed %d, failed %d, kept %d, changed %d, calls %d." % (
                 len(rows), count("removed", "recycled"), len(left), count("kept"), len(run.get("changed") or []),
                 int(run.get("calls") or 0))]
    if left:
        kinds = sorted({str(c.get("label") or "resource") for c in left})
        lines.append("Left: %s. The project session runs awb lab run end --tenant %s again; awb owner status "
                     "lists it until then." % (", ".join(kinds)[:300], run.get("tenant")))
    pr = progress_of(run)
    if pr is not None:
        lines.append("Last progress: step %d of %d." % (pr["step"], pr["of"]))
    return subject, "\n".join(lines) + "\n"


END_WAIT_MAX = 40 * 60.0
"""Seconds the end of a run waits for the asynchronous deletes of CCE: the client sends its end again that long
(awb/labclient.py) and the key service holds the verdict mail that long (awb/tcp/labadmin.py)."""
CCE_WAITS = ("waits for its CCE node to go", "waits for its CCE cluster to go", "waits for the nodes of its CCE cluster")


def waits_on_cce(failed: list) -> bool:
    """True when every failed row of an end waits on an asynchronous CCE delete: a row the key service held back
    for its node or cluster, a CCE row still there after its delete, a Kubernetes object that goes with its cluster,
    or a network delete that answered 409 while a cluster of the run still holds it. At least one row is of CCE."""
    if not failed:
        return False
    cce = False
    for c in failed:
        label = str(c.get("label") or "").removeprefix("terraform ")
        error = str(c.get("error") or "")
        service = str(c.get("delete") or "").split(" ")[1:2]
        if error.startswith(CCE_WAITS) or label.startswith("cce") and (
                error.startswith("still there after delete") or error.startswith("not recorded")
                or error.startswith("HTTP 400")):
            cce = True
        elif not (error.startswith("HTTP 409") and service and service[0].split("-")[0] in ("vpc", "nat")):
            return False
    return cce


def mail_wanted(run: dict, now: float | None = None) -> bool:
    """True for the first end of a run that the owner followed or must hear of: it reported progress, was open at
    least MAIL_MIN_SECONDS or ends with something left. Once per run (`verdict_mailed`)."""
    if run.get("verdict_mailed"):
        return False
    now = time.time() if now is None else now
    left = any(isinstance(c, dict) and c.get("state") in ("failed", "left", "unrecorded")
               for c in run.get("created", []))
    return left or progress_of(run) is not None or now - float(run.get("started_ts") or now) >= MAIL_MIN_SECONDS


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
