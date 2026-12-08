"""What customers and partners ask and where the facts fall short: the evidence for the features the public TCP Facts
MCP server needs (the owner's wish of 2026-12-08: tcp-j5sy gets about one question a day and nothing recorded them).

    awb kb questions [--weeks N] [--json]

Two signals, both written by the projects as they work:
- inquiries: an entry of the activity ledger of kind inquiry with a question type (`awb ledger add --kind inquiry
  --qtype T --services S --facts KB-XXXX --gap TEXT`, awb/ledger.py INQUIRY_FIELDS). The project rules ask for one
  entry for every customer or partner question a session answers: its type (QTYPES), the services it was about, the
  facts that answered it and, when no fact covered it, one short line what was missing (the gap).
- misses: when the prompt hook starts a new task and finds fewer than MISS_BELOW facts (awb/kbfirst.py), it appends
  one line to `<shared>/kb-misses/YYYY-Www.jsonl`: the date, the project code, the service keys it could tell (from
  SCOPE.md tags and the words of the prompt that are service keys of rules/tags.txt, a closed list) and the count of
  facts found. Never the prompt or its words: a prompt can carry a name. Best effort, bounded (MISS_FILE_MAX), never
  stops the prompt.

The report counts the inquiries by question type and service, the share answered by facts (facts named and no gap),
lists the gaps, counts the misses per service and names the candidates for the MCP server: a question type or a
service with at least CANDIDATE_MIN gaps and misses together, the most first. Read-only. docs/inquiry-capture.md
says why these signals. Standard library and the core modules only.
"""
from __future__ import annotations

import datetime
import json
import os
import re
import sys
from pathlib import Path

from awb.ledger import QTYPES

WEEKS = 8
"""The weeks `awb kb questions` reads by default."""
MISS_DIR = "kb-misses"
MISS_BELOW = 2
"""A new task that finds fewer facts than this is a miss."""
MISS_FILE_MAX = 4 * 1024 * 1024
"""A week file of misses that reached this size takes no more lines."""
MISS_SERVICES_MAX = 8
CANDIDATE_MIN = 3
"""Gaps and misses together that make a question type or a service a candidate for the MCP server."""
CANDIDATES_MAX = 10
GAPS_MAX = 50
"""Gaps listed at most, newest first."""
NO_SERVICE = "none"
_WORD_RE = re.compile(r"[a-z0-9][a-z0-9-]{1,39}")
_WEEK_FILE_RE = re.compile(r"(?P<year>[0-9]{4})-W(?P<week>[0-9]{2})\.jsonl")
_DAY_RE = re.compile(r"\d{4}-\d{2}-\d{2}")


def miss_dir(p) -> Path:
    return Path(p.shared) / MISS_DIR


def known_services() -> frozenset:
    """The service keys of rules/tags.txt (awb kb demand: a tag that names a service)."""
    from awb import demand, ledger

    try:
        return frozenset(s for s in (demand.service(t) for t in ledger.load_tags()) if s)
    except Exception:
        return frozenset()


def services_in(text: str, known: frozenset | None = None) -> list[str]:
    """The service keys among the words of `text`, in their order, each once: only words of the closed list."""
    known = known_services() if known is None else known
    out: list[str] = []
    for w in _WORD_RE.findall((text or "").lower()):
        for x in ((w,) if w in known else w.split("-")):
            if x in known and x not in out:
                out.append(x)
    return out


def record_miss(p, project: str, services, found: int, day: datetime.date | None = None) -> bool:
    """Append one miss line; True when written. Never raises: a lead for the report, never a gate."""
    try:
        from awb import codes, ledger

        day = day or datetime.date.today()
        if not (isinstance(project, str) and codes.PROJECT_RE.fullmatch(project)):
            project = "none"
        known = known_services()
        svc = [s for s in dict.fromkeys(services or ()) if s in known][:MISS_SERVICES_MAX]
        path = miss_dir(p) / ("%s.jsonl" % ledger.week_name(day))
        try:
            if os.lstat(path).st_size >= MISS_FILE_MAX:
                return False
        except FileNotFoundError:
            pass
        ledger.append_line(path, {"date": day.isoformat(), "project": project, "services": svc,
                                  "found": max(0, int(found))})
        return True
    except Exception:
        return False


def load_misses(p, first: datetime.date) -> tuple[list[dict], int]:
    """(the miss lines dated on or after `first`, the count of lines or files that could not be read)."""
    from awb import codes, ledger

    out: list[dict] = []
    bad = 0
    folder = miss_dir(p)
    try:
        names = sorted(n for n in os.listdir(folder) if _WEEK_FILE_RE.fullmatch(n))
    except OSError:
        return out, 0
    low = ledger.week_name(first)
    for name in names:
        if name[:-len(".jsonl")] < low:
            continue
        try:
            with ledger._directory(folder) as fd:
                text = ledger._read_file(fd, name, MISS_FILE_MAX + 65536)
        except (OSError, UnicodeError, ledger.LedgerError):
            bad += 1
            continue
        for line in text.splitlines():
            try:
                obj = json.loads(line)
                day = obj["date"]
                ok = (isinstance(day, str) and _DAY_RE.fullmatch(day)
                      and isinstance(obj["project"], str)
                      and (obj["project"] == "none" or codes.PROJECT_RE.fullmatch(obj["project"]))
                      and isinstance(obj["services"], list)
                      and all(isinstance(s, str) and _WORD_RE.fullmatch(s) for s in obj["services"])
                      and type(obj["found"]) is int)
            except (ValueError, KeyError, TypeError):
                ok = False
            if not ok:
                bad += 1
                continue
            if day >= first.isoformat():
                out.append({"date": day, "project": obj["project"], "services": list(obj["services"]),
                            "found": obj["found"]})
    return out, bad


def first_day(today: datetime.date, weeks: int) -> datetime.date:
    return today - datetime.timedelta(days=today.weekday()) - datetime.timedelta(weeks=weeks - 1)


def view(entries, misses, today: datetime.date, weeks: int, unreadable: dict | None = None) -> dict:
    """The report from inquiry entries (ledger entries with a qtype) and miss lines."""
    inq = [e for e in entries if getattr(e, "qtype", "")]
    cells: dict[tuple[str, str], dict] = {}
    for e in inq:
        for s in (e.services or [NO_SERVICE]):
            c = cells.setdefault((e.qtype, s), {"qtype": e.qtype, "service": s, "asked": 0, "answered": 0, "gaps": 0})
            c["asked"] += 1
            c["answered"] += int(answered(e))
            c["gaps"] += int(bool(e.gap))
    rows = sorted(cells.values(), key=lambda r: (-r["asked"], r["qtype"], r["service"]))
    by_qtype = {q: {"asked": 0, "answered": 0, "gaps": 0} for q in QTYPES}
    for e in inq:
        b = by_qtype.setdefault(e.qtype, {"asked": 0, "answered": 0, "gaps": 0})
        b["asked"] += 1
        b["answered"] += int(answered(e))
        b["gaps"] += int(bool(e.gap))
    gaps = [{"date": e.date, "project": e.project, "qtype": e.qtype, "services": list(e.services), "gap": e.gap}
            for e in reversed(inq) if e.gap][:GAPS_MAX]
    miss_by: dict[str, int] = {}
    for m in misses:
        for s in (m["services"] or [NO_SERVICE]):
            miss_by[s] = miss_by.get(s, 0) + 1
    svc_gaps: dict[str, int] = {}
    for e in inq:
        if e.gap:
            for s in (e.services or [NO_SERVICE]):
                svc_gaps[s] = svc_gaps.get(s, 0) + 1
    cand = []
    for q, b in by_qtype.items():
        if b["gaps"] >= CANDIDATE_MIN:
            cand.append({"kind": "qtype", "key": q, "gaps": b["gaps"], "misses": 0, "score": b["gaps"]})
    for s in set(svc_gaps) | set(miss_by):
        if s == NO_SERVICE:
            continue
        g, m = svc_gaps.get(s, 0), miss_by.get(s, 0)
        if g + m >= CANDIDATE_MIN:
            cand.append({"kind": "service", "key": s, "gaps": g, "misses": m, "score": g + m})
    cand.sort(key=lambda c: (-c["score"], c["kind"], c["key"]))
    n_ans = sum(answered(e) for e in inq)
    return {"today": today.isoformat(), "since": first_day(today, weeks).isoformat(), "weeks": weeks,
            "inquiries": len(inq), "answered": n_ans,
            "share": round(n_ans / len(inq), 3) if inq else 0.0,
            "by_qtype": [dict(qtype=q, **b) for q, b in by_qtype.items()],
            "cells": rows, "gaps": gaps,
            "misses": len(misses),
            "miss_services": [{"service": s, "count": n} for s, n in sorted(miss_by.items(), key=lambda x: (-x[1], x[0]))],
            "candidates": [{k: c[k] for k in ("kind", "key", "gaps", "misses")} for c in cand[:CANDIDATES_MAX]],
            "unreadable": dict(unreadable or {"ledger": 0, "misses": 0})}


def answered(e) -> bool:
    """An inquiry is answered by the facts when it names facts and no gap."""
    return bool(e.facts) and not e.gap


def gather(today: datetime.date, weeks: int = WEEKS, p=None) -> dict:
    """The report from this host. A source that cannot be read counts as unreadable, never fails."""
    from awb import config, ledger

    p = p or config.paths()
    first = first_day(today, weeks)
    bad = {"ledger": 0, "misses": 0}
    try:
        entries = [e for e in ledger.load(p, start=first.isoformat()) if e.kind == "inquiry"]
    except (ledger.LedgerError, OSError):
        entries = []
        bad["ledger"] = 1
    misses, bad["misses"] = load_misses(p, first)
    return view(entries, misses, today, weeks, bad)


# --------------------------------------------------------------------------- the command


def _pct(n: int, d: int) -> str:
    return "%d%%" % round(100 * n / d) if d else "-"


def lines(v: dict) -> list[str]:
    out = ["customer and partner questions since %s (%d weeks): %d recorded, %d answered by facts (%s)"
           % (v["since"], v["weeks"], v["inquiries"], v["answered"], _pct(v["answered"], v["inquiries"]))]
    if v["cells"]:
        out.append("%-15s %-14s %5s %8s %5s" % ("type", "service", "asked", "answered", "gaps"))
        for r in v["cells"]:
            out.append("%-15s %-14s %5d %8d %5d" % (r["qtype"], r["service"], r["asked"], r["answered"], r["gaps"]))
    out.append("by type: " + (", ".join("%s %d (%s answered)" % (b["qtype"], b["asked"], _pct(b["answered"], b["asked"]))
                                        for b in v["by_qtype"] if b["asked"]) or "none"))
    out.append("gaps (%d, newest first):" % len(v["gaps"]))
    for g in v["gaps"]:
        out.append("  %s %s %s [%s] %s" % (g["date"], g["project"], g["qtype"], ", ".join(g["services"]) or NO_SERVICE,
                                           g["gap"]))
    out.append("new tasks with fewer than %d facts: %d; by service: %s" % (
        MISS_BELOW, v["misses"], ", ".join("%s %d" % (m["service"], m["count"]) for m in v["miss_services"]) or "none"))
    out.append("candidates for the MCP server (%d or more gaps and misses):" % CANDIDATE_MIN)
    if not v["candidates"]:
        out.append("  none yet")
    for c in v["candidates"]:
        out.append("  %s %s: %d gaps, %d misses" % (c["kind"], c["key"], c["gaps"], c["misses"]))
    bad = [k for k, n in v["unreadable"].items() if n]
    if bad:
        out.append("unreadable: " + ", ".join("%s %d" % (k, v["unreadable"][k]) for k in bad))
    return out


def cmd_questions(args, today: datetime.date) -> int:
    if not 1 <= args.weeks <= 104:
        print("awb kb questions: --weeks takes 1 to 104", file=sys.stderr)
        return 2
    v = gather(today, args.weeks)
    if args.json:
        print(json.dumps(v, indent=1, sort_keys=True))
    else:
        for x in lines(v):
            print(x)
    return 0


def add_parsers(sub) -> None:
    s = sub.add_parser("questions", help="the customer and partner questions of the projects by type and service, "
                                         "the share answered by facts, the gaps, the tasks the facts missed and the "
                                         "candidates for the MCP server")
    s.add_argument("--weeks", type=int, default=WEEKS, help="how many weeks to read (default %d)" % WEEKS)
    s.add_argument("--json", action="store_true", help="the report as JSON")
    s.set_defaults(func=cmd_questions)
