"""The runs of `awb kb bench` as files and the reminder the budget prints from them (awb/kbbench.py asks the
models and writes the runs; this module only reads them).

A run is one JSON file under `<shared>/kb-bench/`, named by its time (UTC) and its model. `awb budget` calls
`bench_due` with the decision before and the new one: a task class whose model changed and has no finished run of
the last REMIND_DAYS days is named in a reminder line. The reminder blocks nothing.

Standard library, the budget policy and the paths only: the units that import the budget pull in no model path.
"""
from __future__ import annotations

import json
import os
import re
from pathlib import Path

from awb import budget_core as core
from awb import config

FOLDER = "kb-bench"
VERSION = 1
REMIND_DAYS = 7
"""A class that changes to a model with no finished run of this many days gets the reminder."""
RUN_RE = re.compile(r"[0-9]{4}-[0-9]{2}-[0-9]{2}-[0-9]{6}-[A-Za-z0-9.\-]{1,64}")


def folder(where=None) -> Path:
    """`<shared>/kb-bench`: `where` as a folder, the shared side of a config.Paths, or of config.paths()."""
    if where is None:
        where = config.paths()
    return where.shared / FOLDER if isinstance(where, config.Paths) else Path(where)


def _read_run(path: Path) -> dict | None:
    try:
        if path.is_symlink() or path.stat().st_size > 4 << 20:
            return None
        obj = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    ok = (isinstance(obj, dict) and obj.get("version") == VERSION and isinstance(obj.get("model"), str)
          and isinstance(obj.get("at"), str) and isinstance(obj.get("rows"), list)
          and isinstance(obj.get("totals"), dict)
          and all(isinstance(r, dict) and isinstance(r.get("id"), str) and isinstance(r.get("verdict"), str)
                  for r in obj["rows"]))
    if not ok:
        return None
    try:
        core.parse_time(obj["at"])
    except core.BudgetError:
        return None
    return obj


def runs(where=None) -> list[tuple[str, dict]]:
    """(run id, run) of every readable run of the folder, newest first."""
    base = folder(where)
    try:
        names = sorted((n for n in os.listdir(base) if n.endswith(".json") and RUN_RE.fullmatch(n[:-5])),
                       reverse=True)
    except OSError:
        return []
    out = []
    for name in names[:500]:
        obj = _read_run(base / name)
        if obj is not None:
            out.append((name[:-5], obj))
    return out


def last_run(model: str, where=None) -> float | None:
    """The time of the newest finished run of a model (no cap stopped it), None when there is none."""
    for _, r in runs(where):
        if r["model"] == model and not r.get("stopped"):
            return float(core.parse_time(r["at"]))
    return None


# --------------------------------------------------------------------------- the reminder of the budget

def bench_due(before: dict | None, decision: dict, now: float, where=None) -> dict[str, str]:
    """{class: model id} of the classes whose model changed and has no finished run of the last REMIND_DAYS days.
    A class stays on the list from one decision to the next (`bench_due` of the decision before) until its model
    has a run or the class moves on. Never raises: a reminder must not break a decision."""
    try:
        was = (before or {}).get("models") if isinstance(before, dict) else None
        carried = (before or {}).get("bench_due") if isinstance(before, dict) else None
        out: dict[str, str] = {}
        seen: dict[str, bool] = {}
        for cls, m in (decision.get("models") or {}).items():
            mid = m.get("id") if isinstance(m, dict) else None
            if not isinstance(mid, str) or not mid.startswith("claude-"):
                continue
            old = was.get(cls, {}).get("id") if isinstance(was, dict) and isinstance(was.get(cls), dict) else None
            changed = old is not None and old != mid
            held = isinstance(carried, dict) and carried.get(cls) == mid
            if not (changed or held):
                continue
            if mid not in seen:
                last = last_run(mid, where)
                seen[mid] = last is not None and now - last <= REMIND_DAYS * core.DAY
            if not seen[mid]:
                out[cls] = mid
        return out
    except Exception:
        return {}


def reminder_lines(due: dict | None) -> list[str]:
    if not isinstance(due, dict):
        return []
    return ["the class %s changed to %s and that model has no bench run of the last %d days: awb kb bench run "
            "--model %s --class %s" % (cls, mid, REMIND_DAYS, mid, cls)
            for cls, mid in sorted(due.items()) if isinstance(cls, str) and isinstance(mid, str)]
