"""Fact statistics: the history of every check of a fact and what follows from it (the owner's word of 2026-12-05:
the measurement of owner waits learns about facts too).

    awb kb stats [--json] [--weeks N]          error rates, wasted rechecks and weekly growth
    awb kb history ID                          the checks of one fact, oldest first
    awb kb log-check ID --outcome O [--why W] [--grade G] [--cost R/M]
                                               a check done by hand (a project session, a console check)

The history is `<shared>/recheck/history.tsv`, one line per check, appended by both sides (the folder of the recheck
run, group writable): `ID<TAB>DATE<TAB>OUTCOME<TAB>GRADE<TAB>WHY<TAB>COST`.

- OUTCOME: confirmed (the statement held unchanged), amended (the check corrected it), refuted (the check proved it
  wrong), not run (the check could not run), disputed (a project reported a contradiction, `awb kb dispute`), added
  (the fact was added; it counts for the weekly growth only).
- GRADE: the grade of the fact's source at that check (live, contract, docs, said, assumed).
- WHY: for not run one of NOT_RUN (cap, deny list, console, stock, other); else a short note, never a value of a
  customer. A decided check written while a recheck request of its fact and its day stands in requested.tsv
  starts with AFTER_REQUEST: it answered that request (awb/factqueue.py).
- COST: `R/M`, the resources and minutes of the lab run that made the check, where the run recorded it; else empty.

Who writes: `awb kb recheck-run` for every entry it checked, skipped or listed for the owner; `awb refresh apply` for
every result it applied; the commands `awb kb add`, `awb kb recheck`, `awb kb renew`, `awb kb amend --checked` and
`awb kb log-check` of a session. A failed write of the history never fails the command it follows: the history is a
measurement, the knowledge base is the record.

What follows (`view`, the Facts section of the owner console and `awb kb stats`):

- the error rate (amended plus refuted over every decided check) by the grade of the source, by service (the first
  tag of the fact) and by class;
- wasted rechecks: a fact confirmed unchanged two or more times in a row, with the lab cost of those checks;
- weekly growth: facts added, amended, refuted and expired per ISO week;
- the order of the recheck queue (`priority`): a service or class with a high error rate first (Laplace smoothed, so
  a service with no check yet ranks in the middle), and `streak` for the rule that a fact confirmed unchanged
  LEAVE_AFTER times leaves the queue until a reason appears (awb/tcp/recheck.py), short-lived facts excepted
  (`can_leave`).

Nothing here prints a statement: lines carry ids, dates, counts, grades, tags and classes.
"""
from __future__ import annotations

import datetime
import json
import os
import re
import stat
import sys
from dataclasses import dataclass
from pathlib import Path

from awb import codes, safefile

HISTORY = ("recheck", "history.tsv")
OUTCOMES = ("confirmed", "amended", "refuted", "not run", "disputed", "added")
DECIDED = ("confirmed", "amended", "refuted")
ERRORS = ("amended", "refuted")
NOT_RUN = ("cap", "deny list", "console", "stock", "other")
AFTER_REQUEST = "after request"
"""The start of the WHY of a decided check made on the day of a recheck request of its fact that was in requested.tsv
when the check was written: that check answered the request (awb/factqueue.py queue_reasons, review of 2026-12-06,
F6)."""
LEAVE_AFTER = 3
"""A fact confirmed unchanged this many times in a row leaves the recheck queue until a reason appears."""
WASTED_FROM = 2
"""A fact confirmed unchanged this many times in a row counts as wasted rechecks."""
WEEKS = 8
RATE_ROWS = 100
GRADES = ("live", "contract", "docs", "said", "assumed")
FIELD_CHARS = 120
MAX_BYTES = 8 * 1024 * 1024
_DATE_RE = re.compile(r"[0-9]{4}-[0-9]{2}-[0-9]{2}")
_COST_RE = re.compile(r"([0-9]{1,4})/([0-9]{1,5})")
_NOT_RUN_WORDS = (
    ("cap", re.compile(r"(?i)\bcap\b|cost guard|budget|lifetime|too long|limit")),
    ("deny list", re.compile(r"(?i)\bdeny|denied")),
    ("console", re.compile(r"(?i)console|a person|by hand|decision")),
    ("stock", re.compile(r"(?i)stock|sold.?out|sellout|capacity|insufficient|no flavor|not enough")),
)


class StatsError(Exception):
    """The history cannot be written; one line without a value."""


@dataclass(frozen=True)
class Check:
    id: str
    date: str
    outcome: str
    grade: str = ""
    why: str = ""
    resources: int = 0
    minutes: int = 0

    @property
    def cost(self) -> str:
        return "%d/%d" % (self.resources, self.minutes) if self.resources or self.minutes else ""


# --------------------------------------------------------------------------- the file


def history_path(p=None) -> Path:
    from awb import config

    return (p or config.paths()).shared.joinpath(*HISTORY)


def _field(text) -> str:
    text = "".join(c if " " <= c <= "~" else " " for c in str(text or ""))
    return " ".join(text.split())[:FIELD_CHARS]


def not_run_why(text: str) -> str:
    """The kind of a check that could not run (NOT_RUN) from the words of its reason."""
    for kind, rx in _NOT_RUN_WORDS:
        if rx.search(text or ""):
            return kind
    return "other"


def line(c: Check) -> str:
    if not re.fullmatch(codes.KB, c.id) or not _DATE_RE.fullmatch(c.date) or c.outcome not in OUTCOMES:
        raise StatsError("a history line needs an id, an ISO date and one of the outcomes")
    why = c.why if c.outcome != "not run" or c.why in NOT_RUN else not_run_why(c.why)
    return "\t".join((c.id, c.date, c.outcome, _field(c.grade), _field(why), c.cost)) + "\n"


def _append(path: Path, text: str) -> None:
    """Append to a file of `<shared>/recheck`: the folder group writable with the setgid bit, the file SHARED, no link
    followed (the rules of awb/tcp/recheck.py append_shared, which the core does not import)."""
    folder = path.parent
    if os.path.islink(folder):
        raise StatsError("a link stands where the shared folder recheck should be")
    try:
        folder.mkdir(parents=True, exist_ok=True)
        st = os.lstat(folder)
        if stat.S_IMODE(st.st_mode) & safefile.SHARED_DIR != safefile.SHARED_DIR and st.st_uid == os.geteuid():
            os.chmod(folder, stat.S_IMODE(st.st_mode) | safefile.SHARED_DIR)
        fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_APPEND | os.O_NOFOLLOW | os.O_CLOEXEC, safefile.SHARED)
    except OSError:
        raise StatsError("the history of the checks cannot be written by this user") from None
    try:
        st = os.fstat(fd)
        if not stat.S_ISREG(st.st_mode):
            raise StatsError("the history of the checks is not a regular file")
        if stat.S_IMODE(st.st_mode) & safefile.SHARED != safefile.SHARED and st.st_uid == os.geteuid():
            os.fchmod(fd, stat.S_IMODE(st.st_mode) | safefile.SHARED)
        data = text.encode("utf-8")
        while data:
            data = data[os.write(fd, data):]
    finally:
        os.close(fd)


def _answering(checks, folder: Path) -> list:
    """The checks with AFTER_REQUEST at the start of their WHY where they are decided and a request of the same fact
    and the same day is in requested.tsv beside the history now: the request was written before the check, so the
    check answered it. The files carry days only; this mark is what tells a check of the morning from the check
    that answered a request of the afternoon."""
    from awb import factqueue

    checks = list(checks)
    if not any(c.outcome in DECIDED for c in checks):
        return checks
    try:
        asked = {(i, d) for i, d, _ in factqueue.requests(folder / factqueue.REQUESTED_TSV[-1])}
    except Exception:
        return checks
    out = []
    for c in checks:
        if c.outcome in DECIDED and (c.id, c.date) in asked and not c.why.startswith(AFTER_REQUEST):
            c = Check(c.id, c.date, c.outcome, c.grade, "%s: %s" % (AFTER_REQUEST, c.why) if c.why else AFTER_REQUEST,
                      c.resources, c.minutes)
        out.append(c)
    return out


def record(checks, path: Path | None = None) -> int:
    """Append the checks (Check rows); the number of lines written. Raises StatsError. A decided check of a fact on
    the day a recheck of it was requested before carries AFTER_REQUEST (`_answering`)."""
    path = Path(path) if path is not None else history_path()
    text = "".join(line(c) for c in _answering(checks, path.parent))
    if text:
        _append(path, text)
    return text.count("\n")


def record_quietly(checks, path: Path | None = None, err=None) -> int:
    """`record` for a command whose own work is done: a failure is one line on standard error, never an exit code."""
    try:
        return record(checks, path)
    except (StatsError, OSError) as exc:
        (err or (lambda s: print(s, file=sys.stderr)))("note: the check history was not written (%s)" % exc)
        return 0


def load(path: Path | None = None) -> list[Check]:
    """Every well formed line of the history, in the order written; empty when the file is missing."""
    path = Path(path) if path is not None else history_path()
    try:
        text = safefile.read_head(path, MAX_BYTES).decode("utf-8", "replace")
    except OSError:                     # missing, a link or a named pipe in its place: no history, never a wait
        return []
    out = []
    for raw in text.splitlines():
        bits = raw.split("\t")
        if len(bits) != 6 or not re.fullmatch(codes.KB, bits[0]) or not _DATE_RE.fullmatch(bits[1]):
            continue
        if bits[2] not in OUTCOMES:
            continue
        m = _COST_RE.fullmatch(bits[5])
        out.append(Check(bits[0], bits[1], bits[2], bits[3], bits[4], int(m.group(1)) if m else 0,
                         int(m.group(2)) if m else 0))
    return out


def by_id(checks) -> dict[str, list[Check]]:
    """The checks of each id, oldest first (the order written breaks a tie of one day)."""
    out: dict[str, list[Check]] = {}
    for i, c in sorted(enumerate(checks), key=lambda x: (x[1].date, x[0])):
        out.setdefault(c.id, []).append(c)
    return out


# --------------------------------------------------------------------------- one fact


def last_decided(checks: list[Check]) -> Check | None:
    """The newest confirmed, amended or refuted check."""
    for c in reversed(checks):
        if c.outcome in DECIDED:
            return c
    return None


def streak(checks: list[Check]) -> int:
    """On how many days in a row, newest backwards, a decided check confirmed the fact unchanged (not run is
    skipped). Two confirmations of one day count once: a loop of one session on one day takes no fact out of the
    queue (review of 2026-12-06, F5)."""
    days = set()
    for c in reversed(checks):
        if c.outcome == "confirmed":
            days.add(c.date)
        elif c.outcome in ERRORS:
            break
    return len(days)


def unsettled(checks: list[Check]) -> Check | None:
    """The newest check when it amended or refuted the fact: the fact is checked again until it holds once
    unchanged."""
    c = last_decided(checks)
    return c if c is not None and c.outcome in ERRORS else None


# --------------------------------------------------------------------------- what follows


def service_of(e) -> str:
    """The service a fact belongs to for the statistics: its first tag."""
    return e.tags[0] if getattr(e, "tags", None) else "unknown"


def _rate(errors: int, n: int) -> float:
    return errors / n if n else 0.0


def rates(entries, checks) -> dict[str, list[dict]]:
    """The error rate of the decided checks by grade (the grade at the check), by service and by class (from the
    entry as it stands; a check of an entry that is gone counts by grade only). Each list sorted by rate, highest
    first, then by checks."""
    known = {e.id: e for e in entries}
    tables: dict[str, dict[str, list[int]]] = {"grade": {}, "service": {}, "class": {}}
    for c in checks:
        if c.outcome not in DECIDED:
            continue
        keys = [("grade", c.grade if c.grade in GRADES else "unknown")]
        e = known.get(c.id)
        if e is not None:
            keys += [("service", service_of(e)), ("class", e.cls)]
        for table, k in keys:
            row = tables[table].setdefault(k, [0, 0])
            row[0] += 1
            row[1] += c.outcome in ERRORS
    return {t: sorted(({"key": k, "checks": n, "errors": err, "rate": round(_rate(err, n), 3)}
                       for k, (n, err) in rows.items()), key=lambda r: (-r["rate"], -r["checks"], r["key"]))[:RATE_ROWS]
            for t, rows in tables.items()}


def priority(e, table: dict[str, list[dict]]) -> float:
    """The order key of the recheck queue: the higher Laplace smoothed error rate of the fact's service and class
    ((errors + 1) / (checks + 2)); a service with no check yet is 0.5."""
    def smooth(kind: str, key: str) -> float:
        row = next((r for r in table.get(kind, ()) if r["key"] == key), None)
        return ((row["errors"] if row else 0) + 1) / ((row["checks"] if row else 0) + 2)

    return max(smooth("service", service_of(e)), smooth("class", e.cls))


def can_leave(e) -> bool:
    """Whether a fact may leave the queue after LEAVE_AFTER unchanged confirmations: never a short-lived one (price,
    availability, stock, flavor list, quota), which changes without a docs change and keeps its timer (the steering
    session's word of 2026-12-05), and never a negative: no docs page backs it, so no docs change would bring it back
    (the reason `kb.untimed` keeps its timer; review of 2026-12-06, F3)."""
    from awb import kb
    if getattr(e, "tried", None):
        return False
    return not kb.short_kind(e.cls, e.tags, e.statement)


def wasted(entries, checks) -> list[dict]:
    """The facts confirmed unchanged WASTED_FROM or more times in a row: id, service, class, streak, the lab cost of
    those checks where a run recorded it (resources, minutes) and whether the fact has left the queue (LEAVE_AFTER).
    Longest streak first."""
    known = {e.id: e for e in entries if not e.is_retired}
    out = []
    for i, cs in by_id(checks).items():
        e = known.get(i)
        n = streak(cs)
        if e is None or n < WASTED_FROM:
            continue
        tail = [c for c in cs if c.outcome == "confirmed"][-n:]
        out.append({"id": i, "service": service_of(e), "class": e.cls, "streak": n,
                    "resources": sum(c.resources for c in tail), "minutes": sum(c.minutes for c in tail),
                    "left_queue": n >= LEAVE_AFTER and can_leave(e)})
    return sorted(out, key=lambda r: (-r["streak"], -r["minutes"], r["id"]))


def week_of(day: str) -> str:
    y, w, _ = datetime.date.fromisoformat(day).isocalendar()
    return "%d-W%02d" % (y, w)


def weekly(entries, checks, today: datetime.date | None = None, weeks: int = WEEKS) -> list[dict]:
    """Per ISO week, the newest first, the last `weeks` weeks: facts added, amended, refuted (from the history) and
    expired (a time expiry of a standing fact that fell in the week)."""
    today = today or datetime.date.today()
    start = today - datetime.timedelta(days=today.weekday()) - datetime.timedelta(weeks=weeks - 1)
    rows = {}
    for k in range(weeks):
        day = start + datetime.timedelta(weeks=k)
        rows[week_of(day.isoformat())] = {"week": week_of(day.isoformat()), "from": day.isoformat(),
                                          "added": 0, "amended": 0, "refuted": 0, "expired": 0}
    for c in checks:
        if c.outcome in ("added", "amended", "refuted"):
            row = rows.get(week_of(c.date))
            if row is not None:
                row[c.outcome] += 1
    for e in entries:
        if e.is_retired or not e.timed or e.expires > today.isoformat():
            continue
        row = rows.get(week_of(e.expires))
        if row is not None:
            row["expired"] += 1
    return sorted(rows.values(), key=lambda r: r["from"], reverse=True)


def view(entries, checks, today: datetime.date | None = None, *, queue: dict | None = None) -> dict:
    """The Facts section of the owner console and `awb kb stats --json`: codes, counts, tags and classes only."""
    today = today or datetime.date.today()
    standing = [e for e in entries if not e.is_retired]
    grades: dict[str, int] = {}
    for e in standing:
        grades[e.grade] = grades.get(e.grade, 0) + 1
    outcomes: dict[str, int] = {}
    for c in checks:
        outcomes[c.outcome] = outcomes.get(c.outcome, 0) + 1
    not_run: dict[str, int] = {}
    for c in checks:
        if c.outcome == "not run":
            why = c.why if c.why in NOT_RUN else not_run_why(c.why)   # a free reason of a hand-written line is no key
            not_run[why] = not_run.get(why, 0) + 1
    r = rates(entries, checks)
    w = wasted(entries, checks)
    from awb import factqueue
    return {"no_source": len(factqueue.no_source(standing)), "readable": True, "date": today.isoformat(),
            "facts": len(standing), "by_grade": grades,
            "untimed": sum(1 for e in standing if not e.timed),
            "expired": sum(1 for e in standing if e.is_expired(today)),
            "checks": len(checks), "outcomes": outcomes, "not_run": not_run,
            "rates": r, "wasted": w[:50], "wasted_count": len(w),
            "wasted_minutes": sum(x["minutes"] for x in w),
            "left_queue": sum(1 for x in w if x["left_queue"]),
            "weekly": weekly(entries, checks, today),
            "queue": queue or {}}


def history_lines(kb_id: str, checks) -> list[str]:
    rows = by_id(checks).get(kb_id, [])
    if not rows:
        return ["%s: no check in the history" % kb_id]
    out = ["%s: %d check(s), confirmed unchanged %d time(s) in a row" % (kb_id, len(rows), streak(rows))]
    for c in rows:
        out.append("  %s  %-9s  %-8s  %s%s" % (c.date, c.outcome, c.grade or "-", c.why or "-",
                                             ("  lab %s resource(s), %s min" % (c.resources, c.minutes))
                                             if c.cost else ""))
    return out


def stats_lines(v: dict) -> list[str]:
    out = ["facts: %d standing (%s), %d without a time expiry, %d expired" % (
        v["facts"], ", ".join("%s %d" % kv for kv in sorted(v["by_grade"].items())) or "none", v["untimed"],
        v["expired"]),
        "no source that can change: %d fact(s) without a time expiry name no service of the catalogue and cite no "
        "docs page; they hold until a project disputes them" % v.get("no_source", 0),
        "checks in the history: %d (%s)" % (v["checks"], ", ".join("%s %d" % kv for kv in sorted(
            v["outcomes"].items())) or "none")]
    if v["not_run"]:
        out.append("not run: %s" % ", ".join("%s %d" % kv for kv in sorted(v["not_run"].items())))
    for kind in ("grade", "service", "class"):
        rows = v["rates"].get(kind, [])
        out.append("error rate by %s: %s" % (kind, "; ".join(
            "%s %d%% of %d" % (r["key"], round(r["rate"] * 100), r["checks"]) for r in rows[:12]) or "no check yet"))
    out.append("wasted rechecks: %d fact(s) confirmed unchanged %d+ times in a row, %d minute(s) of lab runs; %d left "
               "the queue (%d times)" % (v["wasted_count"], WASTED_FROM, v["wasted_minutes"], v["left_queue"],
                                         LEAVE_AFTER))
    for x in v["wasted"][:10]:
        out.append("  %s %s %s: %d times%s" % (x["id"], x["service"], x["class"], x["streak"],
                                               ", %d min of lab runs" % x["minutes"] if x["minutes"] else ""))
    out.append("week       added  amended  refuted  expired")
    for r in v["weekly"]:
        out.append("%-9s  %5d  %7d  %7d  %7d" % (r["week"], r["added"], r["amended"], r["refuted"], r["expired"]))
    q = v.get("queue") or {}
    if q:
        out.append("recheck queue: %s" % ", ".join("%s %d" % kv for kv in sorted(q.items())))
    return out


# --------------------------------------------------------------------------- the commands (inside awb kb)


def cmd_stats(args, today: datetime.date) -> int:
    from awb import kb

    entries, checks = kb.load(), load()
    v = view(entries, checks, today)
    if args.weeks:
        v["weekly"] = weekly(entries, checks, today, args.weeks)
    if args.json:
        print(json.dumps(v, indent=1, sort_keys=True))
    else:
        for x in stats_lines(v):
            print(x)
    return 0


def cmd_history(args, today: datetime.date) -> int:
    from awb import kb

    kb.get(args.id)
    for x in history_lines(args.id, load()):
        print(x)
    return 0


def cmd_log_check(args, today: datetime.date) -> int:
    from awb import kb

    e = kb.get(args.id)
    if args.outcome not in OUTCOMES or args.outcome == "added":
        print("awb kb log-check: the outcome is one of %s" % ", ".join(o for o in OUTCOMES if o != "added"),
              file=sys.stderr)
        return 2
    res = mins = 0
    if args.cost:
        m = _COST_RE.fullmatch(args.cost)
        if not m:
            print("awb kb log-check: --cost reads RESOURCES/MINUTES, like 1/12", file=sys.stderr)
            return 2
        res, mins = int(m.group(1)), int(m.group(2))
    why = args.why or ""
    if args.outcome == "not run":
        why = why if why in NOT_RUN else not_run_why(why)
    try:
        record([Check(e.id, today.isoformat(), args.outcome, args.grade or e.grade, why, res, mins)])
    except StatsError as exc:
        print("awb kb log-check: %s" % exc, file=sys.stderr)
        return 2
    print("logged %s: %s on %s" % (e.id, args.outcome, today.isoformat()))
    return 0


def add_parsers(sub) -> None:
    s = sub.add_parser("stats", help="the fact statistics: error rates, wasted rechecks, weekly growth")
    s.add_argument("--json", action="store_true", help="the view the owner console shows, as JSON")
    s.add_argument("--weeks", type=int, default=0, help="how many weeks of growth (default %d)" % WEEKS)
    s.set_defaults(func=cmd_stats)

    s = sub.add_parser("history", help="the checks of one fact, oldest first")
    s.add_argument("id")
    s.set_defaults(func=cmd_history)

    s = sub.add_parser("log-check", help="record a check done by hand in the history of the checks")
    s.add_argument("--outcome", required=True, help=", ".join(o for o in OUTCOMES if o != "added"))
    s.add_argument("--why", default="", help="for not run: cap, deny list, console, stock or the reason in words")
    s.add_argument("--grade", default="", help="the grade of the source of the check (default: the entry's)")
    s.add_argument("--cost", default="", help="RESOURCES/MINUTES of the lab run that made the check")
    s.add_argument("id")
    s.set_defaults(func=cmd_log_check)
