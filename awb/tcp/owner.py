"""The owner level's status file (T9 step 2) and the intake counts behind it.

    awb owner status            first what runs now (item, since, ETA) and what ended in the last 24 hours, red ones
                                marked (the events file, awb/events.py, Q-0014); then one list of everything that
                                waits on the owner, each item with where it is done and a ready command block
                                (OPEN.md of the live projects, QUEUE.md, the build list)
    awb owner status --mail     the same list as one mail (the owner's timer, 08:00 Europe/Berlin)
    awb owner status --unpark CODE   the items of CODE parked after 21 days come back to the list (his yes U5)
    awb owner failed UNIT       what awb_unit_failed@UNIT.service runs (OnFailure= of every awb-* unit): one mail
                                at once with the unit, the time and the last journal lines (awb/unitfail.py)
    awb owner status --json     the status as the owner-actions service would show it
    awb owner status --write    write it to /var/lib/awb-owner-status/status.json (the timer of the owner, every minute)
                                and first writes the lock of the vault and the key service, the lapsed login of the
                                build user and the runs of the timer jobs to the events file and mails one push per
                                new red end, needs-you end, lock, lapsed login and answered blocking dev ask
                                (push_tick, Q-0014 phase 2)

The owner-actions service runs as its own system user and reads this one file and nothing else, so everything the
owner page shows comes from here: the state of the vault and of the key service from their pings, the deployed
release, the page facts, the runs of the UI queue, the intake counts per customer code and the project decisions.
Decision text and app lines are exported as written: the file goes to the owner, so it is inside and runs no content
check (B-089). Values are checked field by field for their shape before the file is written.

The intake and `awb register review` keep `<vault>/intake-counts.json`: per customer code the candidates that wait
for a review and the time of the last report. No report is opened to count.
"""
from __future__ import annotations

import argparse
import json
import os
import re
import sqlite3
import sys
import tempfile
from pathlib import Path

from awb import oserr
from awb import config, events, ownerwait
from awb.intake_counts import now_text, read_counts
from awb.status_shape import DAEMON_STATES, RUN_RE, RUN_STATES, SUMMARY_MAX, TIME_RE, StatusError
from awb.ownerwait import validate_status as validate
from awb import jsonlimit

STATUS = Path("/var/lib/awb-owner-status/status.json")
MAX_RUNS = 20


# --------------------------------------------------------------------------- the parts of the status


def reread_lab_runs() -> bool:
    """The daily status read of every lab run before the mail of the owner: the key service reads the old leftovers
    again and closes what is proven gone (labadmin.reread_stale, settle_ended). Reads only; a key service that does
    not answer never holds the mail."""
    from awb import labclient

    try:
        return bool(labclient._request({"op": "lab_run", "action": "status", "project": None}).get("ok"))
    except Exception:                                   # noqa: BLE001 - the list goes out either way
        return False


def daemons() -> dict:
    from awb import deploy

    states = deploy.owner_daemon_states()
    out = {}
    for name in ("vault", "keys"):
        d = states.get(name) or {}
        state = d.get("state") if d.get("state") in DAEMON_STATES else "unknown"
        out[name] = {"state": state, "since": d.get("since") if isinstance(d.get("since"), str) else None}
    return out


def deployed(root: Path | None = None) -> dict:
    from awb import deploy

    root = root or deploy.OPT
    journal = deploy.read_journal(root / deploy.JOURNAL_NAME) or {}
    return {"release": deploy.live_release(root), "journal": journal.get("state") if isinstance(
        journal.get("state"), str) and re.match(r"^[a-z]{1,20}$", journal["state"]) else None}


def page(root: Path | None = None) -> dict:
    from awb.tcp.web import publish

    root = root or publish.SRV
    index = root / publish.INDEX
    out = {"size": None, "time": None, "backup_time": None, "backups": 0}
    try:
        st = index.stat()
        out.update(size=st.st_size, time=now_text(st.st_mtime))
    except OSError:
        pass
    try:
        found = publish.backups(root)
    except OSError:
        found = []
    out["backups"] = len(found)
    if found:
        out["backup_time"] = now_text(found[-1].stat().st_mtime)
    return out


def ui_runs(queue: Path | None = None, screen=None) -> list[dict]:
    """The newest runs of the UI queue: id, state, creation and finish time, PASS or FAIL, the size of the diff and
    whether it is the one run Publish would take (the newest PASS run that is completed or ready). With `screen`
    (see summary_screen) each run also carries the summary of its result.json as the screen lets it pass, else
    summary and withheld are None. The queue is opened read only."""
    from awb.tcp.web import publish

    queue = queue or publish.queue_dir()
    db = queue / "queue.sqlite3"
    try:
        # SQLite opens its own descriptor. Keep a checked descriptor and verify its identity after opening.
        with ownerwait._regular_file(db) as stream:
            before = os.fstat(stream.fileno())
            con = sqlite3.connect(db.absolute().as_uri() + "?mode=ro", uri=True)
            try:
                after = db.stat(follow_symlinks=False)
                if (before.st_dev, before.st_ino) != (after.st_dev, after.st_ino):
                    con.close()
                    return []
            except OSError:
                con.close()
                return []
    except (OSError, sqlite3.Error):
        return []
    try:
        rows = con.execute("SELECT id, state, created, finished, apply_changes FROM jobs ORDER BY created DESC, id "
                           "DESC LIMIT ?", (MAX_RUNS,)).fetchall()
    except sqlite3.Error:
        return []
    finally:
        con.close()
    out = []
    for run_id, state, created, finished, applies in rows:
        if not isinstance(run_id, str) or not RUN_RE.fullmatch(run_id) or run_id in (".", ".."):
            continue
        folder = queue / "runs" / run_id
        try:
            with ownerwait._regular_file(folder / "validation.txt") as stream:
                first = stream.read(4).decode("utf-8", errors="replace")
        except OSError:
            first = ""
        try:
            with ownerwait._regular_file(folder / "change.diff") as stream:
                diff = os.fstat(stream.fileno()).st_size
        except OSError:
            diff = None
        summary, withheld = screen(_summary_text(folder)) if screen else (None, None)
        summary = _format_summary(summary) if summary is not None else None
        out.append({"id": run_id, "state": state if state in RUN_STATES else "unknown",
                    "created": created if isinstance(created, str) and TIME_RE.match(created) else None,
                    "finished": finished if isinstance(finished, str) and TIME_RE.match(finished) else None,
                    "validation": "PASS" if first == "PASS" else "FAIL" if first else None,
                    "diff_bytes": diff, "candidate_only": not applies, "publishable": False,
                    "summary": summary, "withheld": withheld})
    for run in out:     # the newest first: the first PASS run whose state lets it be published
        if run["validation"] == "PASS" and run["state"] == ("ready" if run["candidate_only"] else "completed"):
            run["publishable"] = True
            break
    return out


FILE_RE = re.compile(r"(?:[\w.~-]*/)+[\w.-]*|\b[\w-]+(?:\.[\w-]+)*\.[A-Za-z][A-Za-z0-9]{0,7}\b")


def _summary_text(folder: Path) -> str | None:
    """Read the complete bounded summary before any display transformation or screening."""
    try:
        data = jsonlimit.loads(ownerwait._read_text(folder / "result.json", 65536))
    except (OSError, ValueError, RecursionError):
        return None
    text = data.get("summary") if isinstance(data, dict) else None
    return text if isinstance(text, str) and text else None


def _format_summary(text: str) -> str | None:
    text = FILE_RE.sub("[file]", " ".join("".join(c if c.isprintable() else " " for c in text).split()))
    if len(text) > SUMMARY_MAX:
        text = text[:SUMMARY_MAX - 3].rstrip() + "..."
    return text or None


def run_summary(folder: Path) -> str | None:
    """The bounded one-line display summary, with file names masked."""
    text = _summary_text(folder)
    return _format_summary(text) if text is not None else None


def summary_screen():
    """A screen for run summaries: text -> (text, None). No content check (B-089: the status goes to the owner); the
    pair keeps the shape the callers read (the second part is the class that withheld the text, here never)."""
    def screen(text: str | None) -> tuple[str | None, str | None]:
        return text, None

    return screen


def intake(p: config.Paths) -> list[dict]:
    return [{"customer": code, "waiting": v.get("waiting") if isinstance(v.get("waiting"), int) else None,
             "time": v.get("time") if isinstance(v.get("time"), str) and TIME_RE.match(v["time"]) else None}
            for code, v in sorted(read_counts(p).items())]


def imports(p: config.Paths) -> dict:
    """Per customer code of the intake rows the first lines of `awb import CODE --redo-list` (console gap 8); a
    customer without an import that wrote copies is left out. `--write` keeps the counts of the reports it read beside
    the status file (ownerextra.ReportCounts)."""
    from awb.tcp import ownerextra

    counts = ownerextra.ReportCounts(REUSE.parent / ownerextra.MEMORY_FILE) if REUSE is not None else None
    out = {}
    for code in sorted(read_counts(p)):
        rows = ownerextra.imports_of(p, code, counts)
        if rows:
            out[code] = rows
    if counts is not None:
        counts.save()
    return out


def de_words() -> dict:
    """The local German word list of the wipe (awb/dewords.py, D-W1): present, its word count, its build day."""
    try:
        from awb import dewords

        s = dewords.status()
        return {"present": bool(s["present"]), "words": int(s["words"]), "built": s["built"] or None}
    except Exception:
        return {"present": False, "words": 0, "built": None}


def browser() -> dict:
    """Whether the owner named the browser of project sessions (`browser_device` of the host file,
    awb/browserguard.py); never the id itself."""
    try:
        from awb import browserguard

        return {"set": browserguard.device() is not None}
    except Exception:
        return {"set": False}


def wipe_learn(p: config.Paths) -> dict:
    """The learning loop of the wipe (awb/wipelearn.py): learned, waiting for review and refused words, counts only."""
    try:
        from awb import wipelearn

        t = wipelearn.totals(p)
        return {k: int(t[k]) for k in ("learned", "waiting", "refused")}
    except Exception:
        return {"learned": 0, "waiting": 0, "refused": 0}


def import_failed(p: config.Paths) -> list[dict]:
    """The files whose import failed and that no redo brought yet (awb/importfail.py): project, stamp, file id and
    state per file; never stops the status."""
    try:
        from awb import importfail

        return importfail.console_rows(p)
    except Exception:
        return []


def import_held(p: config.Paths) -> list[dict]:
    """The failed files a redo does not bring (awb/importfail.py console_held), same shape as import_failed; for
    development, never a step of the owner; never stops the status."""
    try:
        from awb import importfail

        return importfail.console_held(p)
    except Exception:
        return []


def import_redone(p: config.Paths) -> list[dict]:
    """The copies the timer awb-import-auto rebuilt by itself after an intake fix, or left with the reason, in the last
    14 days (awb/redoauto.py, decision U1), newest first; never stops the status."""
    try:
        from awb import redolog

        return redolog.console_rows(p)
    except Exception:
        return []


def requests(p: config.Paths) -> dict:
    """The request items of the ledger (awb/tcp/ownerextra.py); never stops the status."""
    from awb.tcp import ownerextra

    try:
        return ownerextra.requests(p)
    except Exception:
        return {"readable": False, "since": "1970-01-01", "rows": []}


def docs_reports() -> dict:
    """The drafts of issues for the documentation (awb/tcp/docsreport.py view); never stops the status."""
    from awb.tcp import docsreport

    try:
        return docsreport.view()
    except Exception:
        try:
            folder = str(docsreport.store())
        except Exception:
            folder = None
        return {"readable": False, "folder": folder, "rows": []}


BUDGET_NONE = {"readable": False}


def budget() -> dict:
    """The model budget (awb/budget.py view): read only, the serving build runner writes the decision and syncs the
    shared file (this unit has no network and a read-only home); never stops the status."""
    from awb import budget as model_budget

    try:
        return model_budget.view()
    except Exception:
        return dict(BUDGET_NONE)


def lean() -> dict:
    """Lean mode (awb/contextlean.py view): the switch of the host file, the state of its client settings and the
    week's counts per job; never stops the status."""
    try:
        from awb import contextlean

        return contextlean.view()
    except Exception:
        return {"readable": False}


FACTS_NONE = {"readable": False}
FACTS_EVERY = 15 * 60
"""Seconds between two rebuilds of the fact statistics: they read every entry of the knowledge base and the check
history, which change a few times a day, not each minute."""
_FACTS_CACHE: dict = {}


def facts(p: config.Paths | None = None, now: float | None = None) -> dict:
    """The fact statistics (awb/factstats.py view) with the recheck queue by reason (awb/factqueue.py): ids,
    counts, tags and classes only; never stops the status. Rebuilt at most every FACTS_EVERY seconds."""
    import time as _time

    import datetime as _dt

    from awb import factqueue, factstats, kb

    now = _time.time() if now is None else now
    if _FACTS_CACHE.get("at", -FACTS_EVERY) > now - FACTS_EVERY:
        return _FACTS_CACHE["view"]
    try:
        p = p or config.paths()
        checks = factstats.load(factstats.history_path(p))
        entries = kb.load(p)
        queue = factqueue.counts(entries, _dt.date.today(), factstats.by_id(checks))
        view = factstats.view(entries, checks, queue=queue)
    except Exception:
        return dict(FACTS_NONE)
    _FACTS_CACHE.update(at=now, view=view)
    return view


DEMAND_NONE = {"readable": False}
DEMAND_ROWS = 120
"""The services the console shows at most (the hot first, awb/demand.py view)."""


def demand(p: config.Paths | None = None) -> dict:
    """The service demand heatmap (awb/demand.py, written once a day into <shared>/recheck/demand.json by the hourly
    work-side job): the weeks, the class counts and per service its class, total, last week and one count per week.
    Service keys, week labels and counts only; a missing, unreadable or stale file gives {"readable": false}; never
    stops the status."""
    import json as _json
    import time as _time

    from awb import demand as _demand, safefile

    try:
        target = _demand.path(p or config.paths())
        if _time.time() - target.stat().st_mtime > _demand.STALE_DAYS * 86400:
            return dict(DEMAND_NONE)
        v = _json.loads(safefile.read_head(target, 4 * 1024 * 1024).decode("utf-8"))
        weeks = [w for w in v["weeks"] if isinstance(w, str)][-26:]
        rows = [{"service": r["service"], "class": r["class"], "total": int(r["total"]), "last": r["last"],
                 "cells": [int(r["weeks"].get(w, {}).get("total", 0)) for w in weeks]}
                for r in v["services"][:DEMAND_ROWS]]
        return {"readable": True, "generated": v.get("generated", ""), "today": v["today"], "weeks": weeks,
                "classes": {k: int(v["classes"].get(k, 0)) for k in _demand.CLASSES}, "services": rows}
    except Exception:
        return dict(DEMAND_NONE)


QUESTIONS_NONE = {"readable": False}
QUESTIONS_ROWS = 120
QUESTIONS_GAPS = 50
QUESTIONS_SERVICES = 60
GAP_NOT_SHOWN = "(not shown here: unusual characters; awb kb questions prints it)"


def questions(p: config.Paths | None = None, today=None) -> dict:
    """The customer and partner questions of the projects (awb/inquiries.py, awb kb questions): the inquiries of the
    ledger by type and service with the count answered by facts, the gaps as written, the new tasks the facts missed
    per service and the candidates for the TCP Facts MCP server. Read from the ledger and <shared>/kb-misses each
    time, like the requests; a ledger that cannot be read gives {"readable": false}; never stops the status."""
    import datetime as _dt

    from awb import inquiries as _q

    try:
        v = _q.gather(today or _dt.date.today(), _q.WEEKS, p or config.paths())
        if v["unreadable"]["ledger"]:
            return dict(QUESTIONS_NONE)
        gaps = [dict(g, gap=g["gap"] if g["gap"].isprintable() else GAP_NOT_SHOWN)
                for g in v["gaps"][:QUESTIONS_GAPS]]
        return {"readable": True, "today": v["today"], "since": v["since"], "weeks": v["weeks"],
                "inquiries": v["inquiries"], "answered": v["answered"], "misses": v["misses"],
                "cells": v["cells"][:QUESTIONS_ROWS], "gaps": gaps,
                "miss_services": v["miss_services"][:QUESTIONS_SERVICES], "candidates": v["candidates"]}
    except Exception:
        return dict(QUESTIONS_NONE)


def career_feed(p: config.Paths) -> dict:
    from awb.tcp import ownerextra

    try:
        return ownerextra.career_feed(p)
    except Exception:
        return {"date": None, "records": None, "late": False}


DECISIONS_EVERY = 15 * 60
"""Seconds between two rebuilds of the decisions: the list runs the name check on every owner item of every project,
and a rebuild each minute (the timer) used up the owner's name check budget (2026-11-14, a write took 92 s)."""


def _decisions(p: config.Paths, path: Path | None = None) -> tuple[list, int]:
    """The decisions of the status file PATH while they are younger than DECISIONS_EVERY, else a new list. Without
    PATH (every caller but `--write`) the list is always new."""
    import time

    if path is None:
        return ownerwait.page_items(p), int(time.time())
    now = time.time()
    try:
        with ownerwait._regular_file(path) as stream:
            if not 0 <= now - os.fstat(stream.fileno()).st_mtime < DECISIONS_EVERY:
                raise ValueError("stale status")
            raw = stream.read(1024 * 1024 + 1)
        if len(raw) > 1024 * 1024:
            raise ValueError("status too large")
        old = jsonlimit.loads(raw)
        ownerwait._validate_decisions(old)
        built = old.get("decisions_built")
        if type(built) is int and 0 <= now - built < DECISIONS_EVERY and "decisions" in old and \
                all("digest" in row for row in old["decisions"]):      # a list of an older release: its buttons fail
            return old["decisions"], built
    except (OSError, ValueError, AttributeError, TypeError, RecursionError, StatusError):
        pass
    return ownerwait.page_items(p), int(time.time())


def _lists(p: config.Paths, path: Path | None = None) -> tuple[list, dict, int]:
    """The dev asks and the queue rows (Q-0025) of the status file PATH while they are younger than
    nowhealth.LISTS_EVERY, else new ones, their texts through the screen of the UI run summaries. Without PATH the
    lists are always new."""
    import time

    from awb.status_shape import validate_lists
    from awb.tcp.web import nowhealth

    now = time.time()
    if path is not None:
        try:
            with ownerwait._regular_file(path) as stream:
                if not 0 <= now - os.fstat(stream.fileno()).st_mtime < nowhealth.LISTS_EVERY:
                    raise ValueError("stale status")
                raw = stream.read(1024 * 1024 + 1)
            if len(raw) > 1024 * 1024:
                raise ValueError("status too large")
            old = jsonlimit.loads(raw)
            validate_lists(old)
            built = old.get("lists_built")
            if type(built) is int and 0 <= now - built < nowhealth.LISTS_EVERY and "dev_asks" in old \
                    and "queue" in old:
                return old["dev_asks"], old["queue"], built
        except (OSError, ValueError, AttributeError, TypeError, RecursionError, StatusError):
            pass
    screen = summary_screen()
    return nowhealth.ask_rows(p, screen), nowhealth.queue_rows(screen), int(now)


def _desk_asks(p: config.Paths, path: Path | None, built: int) -> list[dict]:
    """The open desk asks (console gap 3): the list of the status file while its lists are the ones `_lists` just
    reused (the same `lists_built`), else built new with the same screen."""
    from awb.status_shape import validate_lists
    from awb.tcp.web import nowhealth

    if path is not None:
        try:
            with ownerwait._regular_file(path) as stream:
                raw = stream.read(1024 * 1024 + 1)
            old = jsonlimit.loads(raw) if len(raw) <= 1024 * 1024 else None
            validate_lists(old)
            if old.get("lists_built") == built and "desk_asks" in old:
                return old["desk_asks"]
        except (OSError, ValueError, AttributeError, TypeError, RecursionError, StatusError):
            pass
    try:
        return nowhealth.ask_rows(p, summary_screen(), "desk")
    except Exception:
        return []


EGRESS_FOLDER: Path | None = None
"""The folder of the owner's egress grants; None is ~/.config/awb of the owner (the tests set another)."""
EXTRA_KEYS = ("grants", "kept", "lab_runs")


def _extras(p: config.Paths, path: Path | None, built: int) -> dict:
    """`grants`, `kept` and `lab_runs` of the status (console gaps 6 and 9, awb/tcp/ownerextra.py): the ones of
    the status file while its lists are the ones `_lists` just reused (the same `lists_built`), else read new. A
    reader that fails gives an empty list and never stops the status; grants that cannot be read say so."""
    from awb.status_shape import validate_extras
    from awb.tcp import ownerextra

    if path is not None:
        try:
            with ownerwait._regular_file(path) as stream:
                raw = stream.read(1024 * 1024 + 1)
            old = jsonlimit.loads(raw) if len(raw) <= 1024 * 1024 else None
            validate_extras(old)
            if old.get("lists_built") == built and all(k in old for k in EXTRA_KEYS):
                return {k: old[k] for k in EXTRA_KEYS}
        except (OSError, ValueError, AttributeError, TypeError, RecursionError, StatusError):
            pass
    try:
        grants = ownerextra.grants(p, summary_screen(), EGRESS_FOLDER)
    except Exception:
        grants = {"readable": False, "bucket": [], "egress": []}
    try:
        kept = ownerextra.kept(p)
    except Exception:
        kept = []
    try:
        runs = ownerextra.lab_runs(p, kept)
    except Exception:
        runs = []
    return {"grants": grants, "kept": kept, "lab_runs": runs}


def write_holds(p: config.Paths, status: dict) -> bool:
    """The summary for the project pages (`<shared>/owner-waits/holds.json`) from the grants, the kept buckets and
    the open runs of STATUS; False when it could not be written. Never raises."""
    from awb.tcp import ownerextra

    try:
        return ownerextra.write_holds(p, ownerextra.holds(status.get("grants", {}), status.get("kept", []),
                                                          status.get("lab_runs", []),
                                                          readable=not {"kept", "lab_runs"} & set(status.get("unread", []))))
    except Exception:
        return False


REUSE: Path | None = None
"""The file `--write` writes, set by main for the run: its decisions are reused while fresh. None for every other
caller, which always builds a new list (and never reads the host's status file)."""


def collect(p: config.Paths | None = None) -> dict:
    p = p or config.paths()
    decisions, built = _decisions(p, REUSE)
    asks, queue, lists_built = _lists(p, REUSE)
    status = {"version": 1, "written": now_text(), **daemons(), "deployed": deployed(), "page": page(),
            "ui_runs": ui_runs(screen=summary_screen()), "intake": intake(p), "decisions": decisions,
            "decisions_built": built, "dev_asks": asks, "desk_asks": _desk_asks(p, REUSE, lists_built), "queue": queue,
            "lists_built": lists_built,
            "running": events.running_rows(p), "ended": events.ended_rows(p), "career_feed": career_feed(p),
            "de_words": de_words(), "browser": browser(), "wipe_learn": wipe_learn(p), "imports": imports(p),
            "import_failed": import_failed(p), "import_held": import_held(p), "import_redone": import_redone(p),
            **_extras(p, REUSE, lists_built),
            "winlab_sent": winlab_sent(), "migration": migration(p), "host": host(), "requests": requests(p),
            "docs_reports": docs_reports(), "budget": budget(), "facts": facts(p), "channels": channels(),
            "lean": lean(), "demand": demand(p), "questions": questions(p), "check_ignores": check_ignores(p), "clients": clients()}
    from awb.tcp import unread

    return dict(status, unread=unread.unread(p, status))


def check_ignores(p: config.Paths) -> list[dict]:
    """{project, count} of check fingerprints per live project that has any (awb check ignore, B-122); never a reason
    or a value."""
    from awb import checktier

    try:
        return [{"project": k, "count": v} for k, v in sorted(checktier.project_counts(p).items())][:1000]
    except Exception:
        return []


def channels() -> dict:
    """The liveness of the owner's alert channels (awb/channels.py view); never stops the status. No row at all is
    no answer: awb/tcp/unread.py names the field then and the tile is not green (C1)."""
    from awb import channels as ch
    from awb.tcp import channelwatch  # noqa: F401  (fills ch.PLATFORM)

    try:
        return ch.view()
    except Exception:
        return {"rows": [], "bad": 0}


def clients() -> dict:
    """The Claude Code clients of the host and the end of their logins (awb/clients.py); never stops the status."""
    from awb import clients as cl

    try:
        return cl.read()
    except Exception:
        return {"written": None, "rows": []}


def host() -> dict:
    """The view of the regular host check (awb/hostwatch.py): units whose last run failed, files of the seal that
    differ from the release, files of the owner the work user cannot read; the units whose OnFailure= mail went out
    (awb/unitfail.py) come first; never stops the status."""
    from awb import hostwatch, unitfail

    try:
        view = hostwatch.read()
    except Exception:
        view = {"state": "missing", "written": None, "units": [], "drift": [], "access": [], "unchecked": []}
    try:
        # a unit whose OnFailure= mail went out is there at once, first (UX review 2026-12-21, fix 2)
        return unitfail.merge(view, unitfail.current())
    except Exception:
        return view


def migration(p: config.Paths) -> dict:
    """The kit buckets and the kept targets of a migration (awb/tcp/ownerextra.py); never stops the status."""
    from awb.tcp import ownerextra

    try:
        return ownerextra.migration(p)
    except Exception:
        return {"readable": False, "kit": [], "targets": []}


def winlab_sent() -> dict:
    """What went out to the lab machines, for the owner page: the answer of the lab broker (awb.winlab.sent), or no
    rows and readable false when it does not answer; and the egress rule of every machine as the last open or
    close saw it (awb.winlab.egress_rows)."""
    from awb import winlab

    answer = winlab.sent()
    return {"readable": answer is not None, **(answer or {"rows": [], "refused": []}),
            "rules": winlab.egress_rows()}


# --------------------------------------------------------------------------- the push of the minute timer (Q-0014)

PUSH_STATE = "events-push.json"
"""Beside the status file: the keys of the events already pushed and where each timer job stands (mode 600)."""


def login_lapsed(runs: Path | None = None) -> bool | None:
    """True when the newest run of a build task is held for a missing login of the build user (the runner's
    `held: login missing`, awb/buildrun.py LOGIN_HELD), False when none is, None when the runs cannot be read. The run
    folders are read directly, as ownerwait.build_items does."""
    import os

    runs = Path(runs) if runs else Path(os.environ.get("AWB_BUILD_RUNS") or config.build_root() / "runs")
    try:
        ids = [n for n in os.listdir(runs) if re.fullmatch(r"B-[0-9]{3,4}", n)]
    except OSError:
        return None
    for tid in ids:
        try:
            nums = sorted(int(n) for n in os.listdir(runs / tid) if re.fullmatch(r"[1-9][0-9]*", n))
            raw = ownerwait._read_text(runs / tid / str(nums[-1]) / "state", 512)
        except (OSError, ValueError, IndexError):
            continue
        if raw.split("\t", 1)[0].strip() == "held: login missing":
            return True
    return False


def ask_blocks(p: config.Paths):
    """`blocking(handle)` of events.push: True when the dev ask HANDLE of <shared>/notices/dev blocked its
    project."""
    from awb import devask

    def blocking(handle: str) -> bool:
        try:
            return devask.read(devask.folder(p) / (handle + ".md"))["blocks"] is True
        except Exception:
            return False
    return blocking


def push_check(text: str) -> str:
    """The check of a push: "passed" (no content check since B-089), or what a checker given to name_check says."""
    try:
        return name_check(text)
    except StatusError:
        return "found"


def push_tick(status: dict, p: config.Paths | None = None, state_path: Path | None = None, send=None,
              units=None, now=None) -> dict:
    """What the owner's minute timer adds to `awb owner status --write`: the lock of the vault and the key
    service from STATUS, the login of the build user, the runs of the timer jobs, then one mail per new event that
    needs him (events.push). STATUS gets `running` and `ended` again after the writes. Returns the counts of the
    push; never raises."""
    try:
        p = p or config.paths()
        state_path = state_path or STATUS.parent / PUSH_STATE
        if send is None:
            from awb.tcp import keys

            send = lambda subject, body: keys.send_mail(subject, body) == "sent"   # noqa: E731
        board = events.folder(p)
        state = events.read_state(state_path)
        events.observe_locks({"vault": status.get("vault"), "keys": status.get("keys")}, board=board, now=now)
        events.observe_login(login_lapsed(), board=board, now=now)
        jobs = events.observe_jobs(events.job_units() if units is None else units,
                                   None if state is None else state.get("jobs"), board=board, now=now)
        sent, counts = events.push(state, send, check=push_check, blocking=ask_blocks(p), board=board, now=now)
        events.write_state(state_path, {"sent": sent["sent"], "jobs": jobs})
        status["running"] = events.running_rows(p, now)
        status["ended"] = events.ended_rows(p, now)
        return counts
    except Exception:
        return {"new": 0, "sent": 0, "held": 0, "withheld": 0}


# --------------------------------------------------------------------------- the checks before the write


def name_check(text: str) -> str:
    """Always 'passed': the status and the pushes go to the owner, so they are inside and run no content check
    (B-089). The function and its words stay for the callers that take a checker."""
    return "passed"


def _status_text(status: dict, checker) -> tuple[str, str]:
    validate(status)
    text = json.dumps(status, sort_keys=True, indent=1) + "\n"
    result = checker(text)
    if result == "unavailable":
        status = dict(status)
        if "decisions" in status:
            status["decisions"] = []
            status["decisions_built"] = 0
        status["ui_runs"] = [dict(run, summary=None, withheld="unavailable") if run.get("summary") else run
                             for run in status["ui_runs"]]
        from awb.tcp.web import nowhealth

        status = nowhealth.withhold_lists(status)
        text = json.dumps(status, sort_keys=True, indent=1) + "\n"
    return text, result


DROPPED: list[str] = []
"""The optional fields the last `write` of this process left out because their shape was refused."""


def without_refused(status: dict) -> dict:
    """STATUS without the optional fields whose shape the check refuses (status_shape.OPTIONAL_FIELDS: the page reads
    each with a default); their names go to DROPPED. A refused field that is not optional still raises. One field
    of a wrong shape stopped every write for three days (2026-11-29 to 2026-12-02) and froze the owner console."""
    from awb.status_shape import FIELD_OF, OPTIONAL_FIELDS

    DROPPED.clear()
    for _ in OPTIONAL_FIELDS:
        try:
            validate(status)
            return status
        except StatusError as err:
            if not isinstance(status, dict):
                raise
            status = dict(status)
            m = FIELD_OF.match(str(err))
            if not m or m.group(1) not in OPTIONAL_FIELDS or m.group(1) not in status:
                raise
            del status[m.group(1)]
            DROPPED.append(m.group(1))
    validate(status)
    return status


def write(status: dict, path: Path = STATUS, checker=name_check) -> str:
    """Write the status atomically (mode 640); returns the result of the checker ("passed" for the default). An
    optional field of a refused shape is left out (without_refused) and named in DROPPED."""
    text, result = _status_text(without_refused(status), checker)
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(prefix=".status.", dir=path.parent)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as fh:
            fh.write(text)
        os.chmod(tmp, 0o640)
        os.replace(tmp, path)
    except BaseException:
        if os.path.exists(tmp):
            os.unlink(tmp)
        raise
    return result


def main(argv: list[str] | None = None) -> int:
    from awb.cli import SafeParser

    ap = SafeParser(prog="awb owner", description="The owner level's status file.")
    sub = ap.add_subparsers(dest="cmd", required=True)
    s = sub.add_parser("status", help="what runs now with its ETA and what ended in the last 24 hours, then "
                                      "everything that waits on the owner, one line each with a ready command; "
                                      "--mail sends it, --json and --write give the status of the owner page")
    s.add_argument("--write", action="store_true", help="write the status file for owner-actions")
    s.add_argument("--json", action="store_true", help="print the status of the owner page as JSON")
    s.add_argument("--mail", action="store_true", help="send the list as one mail (the owner's timer)")
    s.add_argument("--dev", action="store_true", help="print the tooling and steering items the list leaves out")
    s.add_argument("--all", nargs="?", const="", metavar="CODE",
                   help="print every item as it is, or every item of project CODE")
    s.add_argument("--history", metavar="CODE",
                   help="the closed and open waits of project CODE from the wait history: start, end, hours, where")
    s.add_argument("--record", action="store_true",
                   help="record the items in the wait history and print one line (the owner's hourly timer)")
    s.add_argument("--aged", nargs="?", const="", metavar="CODE",
                   help="list the items he did not answer in 14 days: the defaults in force and the parked ones, of "
                        "every project or of project CODE")
    s.add_argument("--unpark", metavar="CODE|HANDLE",
                   help="bring the aged and parked items of project CODE, or the one item of HANDLE, back to the "
                        "list: their days count from now")
    s.add_argument("--out", help=argparse.SUPPRESS)
    s = sub.add_parser("answer", help="his answer to owner items by their handles (q7m4-417, printed by owner status): "
                                      "one note with his word per item into its project, shown at its next prompt; "
                                      "the desk runs it as the work user on his dictated word")
    s.add_argument("handles", nargs="+", metavar="HANDLE", help="the four signs of the project code and the digits "
                                                                "owner status prints after it, q7m4-417")
    s.add_argument("--default", action="store_true", help="take the Default: of each item")
    fl = sub.add_parser("failed", help="as the owner, run by awb_unit_failed@UNIT.service (OnFailure= of every awb-* "
                                       "unit): mail him the failed unit at once with its last journal lines")
    fl.add_argument("unit", metavar="UNIT", help="the failed unit, awb-NAME.service")
    last = sub.add_parser("last", help="the last owner commands a session handed him (import, start, images "
                                       "release, register keep, tenant bucket-grant), newest first: time, command, "
                                       "project code, exit code and counts, so nothing is pasted back")
    last.add_argument("code", nargs="?", default=None, metavar="CODE", help="only the runs of this project")
    last.add_argument("-n", type=int, default=10, metavar="N", help="how many runs (default 10)")
    s.add_argument("--word", metavar="TEXT", help="his words for one item")
    qs = sub.add_parser("questions", help="the questions the project sessions asked in the chat alone: the closing "
                                          "words of the final messages of the last days that are no item of OPEN.md "
                                          "and that no message of his followed; project, time and question only, "
                                          "read only, no model")
    qs.add_argument("--days", type=int, default=7, metavar="N", help="how many days back (default 7)")
    qs.add_argument("--read", action="store_true", help=argparse.SUPPRESS)
    try:
        a = ap.parse_args(sys.argv[1:] if argv is None else argv)
    except SystemExit as exc:
        return 0 if exc.code in (0, None) else 2
    if a.cmd == "failed":
        from awb import unitfail
        from awb.tcp import keys

        try:
            word = unitfail.handle(a.unit, send=keys.send_mail, check=push_check)
        except ValueError as err:
            print("awb owner failed: %s" % err, file=sys.stderr)
            return 2
        print("awb owner failed: %s, mail %s" % (a.unit, word))
        # "quiet" is the planned third failure of a window (unitfail.REPEAT_HOURS): the handler did its work
        return 0 if word in ("sent", "skipped", "quiet") else 1
    if a.cmd == "questions":
        from awb import chatquestions

        return chatquestions.main(max(1, min(a.days, 60)), a.read)
    if a.cmd == "last":
        from awb import ownerrun

        return ownerrun.main_last(a.code, max(1, min(a.n, 200)))
    if a.cmd == "answer":
        from awb import owneranswer

        try:
            print("\n".join(owneranswer.answer(config.paths(), a.handles, a.word, a.default)))
            return 0
        except owneranswer.AnswerError as exc:
            print("awb owner answer: %s" % exc, file=sys.stderr)
            return 2
        except OSError as exc:
            print("awb owner answer: %s" % oserr.line(exc), file=sys.stderr)
            return 2
    if config.is_work_user():
        print("awb owner: the work user has no owner status", file=sys.stderr)
        return 2
    try:
        if a.unpark is not None:
            from awb import ownerwait

            try:
                n = ownerwait.unpark(a.unpark)
            except ValueError as err:
                print("awb owner: %s" % err, file=sys.stderr)
                return 2
            print("awb owner: %d open wait%s of %s touched, back on the list" % (n, "" if n == 1 else "s", a.unpark))
            return 0
        if a.history is not None:
            from awb import ownerwaits

            print("\n".join(ownerwaits.history_lines(a.history, ownerwaits.load())))
            return 0
        if a.aged is not None:
            from awb import ownerwait

            ownerwait.collect(view="all")
            print("\n".join(ownerwait.aged_lines(code=a.aged or None)))
            return 0
        if a.record:
            from awb import ownerwait

            ownerwait.collect(view="all", record=True)
            print("awb owner: waits %s" % ownerwait.LAST_RECORD)
            return 0 if ownerwait.LAST_RECORD.startswith(tuple("0123456789")) else 1
        if not a.write and not a.json:
            from awb import ownerwait
            from awb.tcp import keys

            if a.mail:
                from awb import channels as ch
                from awb.tcp import channelwatch  # noqa: F401  (fills ch.PLATFORM)

                reread_lab_runs()
                word = ownerwait.mail(send=keys.send_mail)
                print("awb owner: mail %s" % word)
                # the delivery check of every day and the test mail of the week (awb/channels.py)
                for w in ch.weekly():
                    print("awb owner: channels %s" % w)
                return 0 if word in ("sent", "empty") else 1
            view = "all" if a.all is not None else "dev" if a.dev else "decisions"
            items, parked = ownerwait.collect(view=view, code=a.all or None, record=True)
            from awb import buildbudget, checktier, contextlean

            ignores = checktier.status_line(config.paths())
            print("\n".join(events.status_lines(events.folder()) + [buildbudget.host_line(),
                                                                     contextlean.status_line()]
                            + ([ignores] if ignores else []) + [""]
                            + ownerwait.render(items, parked, ownerwait.notes_for(view))))
            return 0
        global REUSE
        REUSE = (Path(a.out) if a.out else STATUS) if a.write else None
        status = collect()
        if a.write and not a.out:
            push_tick(status)
            write_holds(config.paths(), status)
        if a.write:
            result = write(status, Path(a.out) if a.out else STATUS)
            print("written: %d runs, %d customers, name check %s" % (len(status["ui_runs"]), len(status["intake"]),
                                                                       result))
            if DROPPED:
                # the page has the rest; the exit code fails the unit, so the host check names it (awb/hostwatch.py)
                print("awb owner: written without %s (the status field has an unexpected shape)"
                      % ", ".join(DROPPED), file=sys.stderr)
                return 1
        else:
            text, _ = _status_text(status, name_check)
            print(text, end="")
    except StatusError as err:
        print("awb owner: %s" % err, file=sys.stderr)
        return 1
    except OSError as err:
        print("awb owner: %s" % oserr.line(err), file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main())
