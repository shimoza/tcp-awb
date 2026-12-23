"""The shape of the owner level's status file (T9 step 2): every field checked before `awb owner status --write`
writes it and again when owner-actions reads it. Standard library only, so owner-actions imports nothing else."""
from __future__ import annotations

import re

from awb import codes
from awb.intake_counts import CUSTOMER_RE

RUN_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,63}$")
COMMIT_RE = re.compile(r"^(?:[0-9a-f]{7,40}|pre-deploy|plain)$")
TIME_RE = re.compile(r"^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}(?:\.\d+)?(?:Z|[+-]\d{2}:?\d{2})?$")
DAEMON_STATES = ("unlocked", "locked", "plain", "down", "unknown")
RUN_STATES = ("queued", "running", "ready", "completed", "failed", "cancelled", "unknown")
WITHHELD_RE = re.compile(r"^(?:unavailable|(?:name|secret|token|private-key)(?:,(?:secret|token|private-key))*)$")
SUMMARY_MAX = 300
RUN_KEYS = {"id", "state", "created", "finished", "validation", "diff_bytes", "candidate_only", "publishable",
            "summary", "withheld"}


class StatusError(Exception):
    """The status cannot be written; the text names a field or a class, never a value."""


def _word(value, words) -> bool:
    return value in words


def summary_ok(summary, withheld) -> bool:
    """A run summary is one printable line of at most SUMMARY_MAX characters, or None; withheld is None or the
    classes that withheld it, never both a summary and a class."""
    if withheld is not None:
        return summary is None and isinstance(withheld, str) and bool(WITHHELD_RE.match(withheld))
    return summary is None or (isinstance(summary, str) and 0 < len(summary) <= SUMMARY_MAX and summary.isprintable())


def validate(status: dict) -> None:
    """Every field of the status in its fixed shape, or StatusError naming the field."""
    def bad(field):
        raise StatusError("the status field %s has an unexpected shape" % field)

    def time_or_none(v):
        return v is None or (isinstance(v, str) and TIME_RE.match(v))

    def count_or_none(v):
        return v is None or (isinstance(v, int) and not isinstance(v, bool) and v >= 0)

    if set(status) != {"version", "written", "vault", "keys", "deployed", "page", "ui_runs", "intake"}:
        bad("set")
    if status["version"] != 1 or not time_or_none(status["written"]):
        bad("written")
    for name in ("vault", "keys"):
        d = status[name]
        if set(d) != {"state", "since"} or not _word(d["state"], DAEMON_STATES) or not time_or_none(d["since"]):
            bad(name)
    d = status["deployed"]
    if set(d) != {"release", "journal"} or not (d["release"] is None or COMMIT_RE.match(d["release"])) or not (
            d["journal"] is None or re.match(r"^[a-z]{1,20}$", d["journal"])):
        bad("deployed")
    d = status["page"]
    if set(d) != {"size", "time", "backup_time", "backups"} or not count_or_none(d["size"]) or not time_or_none(
            d["time"]) or not time_or_none(d["backup_time"]) or not count_or_none(d["backups"]):
        bad("page")
    for run in status["ui_runs"]:
        if set(run) != RUN_KEYS or not RUN_RE.match(run["id"]) or not _word(run["state"], RUN_STATES) or not \
                time_or_none(run["created"]) or not time_or_none(run["finished"]) or run["validation"] not in (
                "PASS", "FAIL", None) or not count_or_none(run["diff_bytes"]) or not isinstance(
                run["candidate_only"], bool) or not isinstance(run["publishable"], bool) or not summary_ok(
                run["summary"], run["withheld"]):
            bad("ui_runs")
    for row in status["intake"]:
        if set(row) != {"customer", "waiting", "time"} or not CUSTOMER_RE.match(row["customer"]) or not \
                count_or_none(row["waiting"]) or not time_or_none(row["time"]):
            bad("intake")


IMPORT_STAMP_RE = re.compile(r"^\d{4}-\d{2}-\d{2}-\d{6}$")                                    # awb.importcmd.STAMP_RE
IMPORTS_MAX = 5
IMPORT_KEYS = {"n", "stamp", "files", "folder"}
REDO_TOKENS_MAX = 10 ** 9


def imports_ok(rows) -> bool:
    """The imports of one customer in the optional status field `imports` (console gap 8): the first lines of `awb
    import CODE --redo-list`, each a number from 1, the stamp `--redo` takes, the count of files and whether it was
    a folder import."""
    if not isinstance(rows, list) or len(rows) > IMPORTS_MAX:
        return False
    for i, row in enumerate(rows, 1):
        # the import of the last redo carries redo_tokens {before, after} (awb/tcp/ownerextra.py imports_of)
        if (not isinstance(row, dict) or set(row) - {"redo_tokens"} != IMPORT_KEYS or type(row["n"]) is not int
                or row["n"] != i
                or not isinstance(row["stamp"], str) or not IMPORT_STAMP_RE.match(row["stamp"])
                or type(row["files"]) is not int or not 0 <= row["files"] <= 100000
                or not isinstance(row["folder"], bool)):
            return False
        if "redo_tokens" in row:
            t = row["redo_tokens"]
            if (not isinstance(t, dict) or set(t) != {"before", "after"}
                    or any(type(v) is not int or not 0 <= v <= REDO_TOKENS_MAX for v in t.values())):
                return False
    return True


# --------------------------------------------------------------------------- the extras (console gaps of 2026-11-28)

DAY_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")
FIELD_OF = re.compile(r"^the status field ([a-z_]{1,30}) has an unexpected shape$")
OPTIONAL_FIELDS = ("dev_asks", "desk_asks", "queue", "running", "ended", "career_feed", "de_words", "browser",
                   "wipe_learn", "imports", "grants", "kept", "lab_runs", "winlab_sent", "migration", "host", "import_failed", "import_held",
                   "import_redone", "requests", "docs_reports", "budget", "facts", "channels", "demand", "questions", "check_ignores", "clients", "unread",
                   "lean")
"""The fields owner-actions reads with a default (awb/tcp/web/owner_actions.py answer): a status without one of
them is valid, so the writer leaves out a field whose shape it refuses and writes the rest (awb/tcp/owner.py)."""
EXTRA_FIELDS = ("career_feed", "de_words", "browser", "imports", "grants", "kept", "lab_runs", "wipe_learn", "host",
                "import_failed", "import_held", "import_redone", "requests", "docs_reports", "budget", "facts", "channels", "demand",
                "questions", "check_ignores", "clients", "unread",
                "lean")
UNREAD_FIELDS = OPTIONAL_FIELDS + ("intake", "winlab_rules")
"""The names the status field `unread` may carry: the fields that could not be read, or not in full (awb/tcp/unread.py)."""
FACTS_KEYS = {"readable", "date", "facts", "by_grade", "untimed", "expired", "checks", "outcomes", "not_run", "rates",
              "wasted", "wasted_count", "wasted_minutes", "left_queue", "weekly", "queue"}
FACTS_OPTIONAL = {"no_source"}
"""Fields a newer writer adds: a status written before them stays valid."""
FACTS_WORD_RE = re.compile(r"^[a-z0-9][a-z0-9.+_ -]{0,47}$")
FACTS_ROWS = 200
BUDGET_KEYS = {"readable", "at", "subscription", "credit", "runner", "fable_credit_usd", "models", "sync", "proposals",
               "warnings"}
BUDGET_OPTIONAL = {"account"}
"""Fields a newer writer adds (the claude.ai account reading, 2026-12-08): a status written before them stays valid."""
DOCS_REPORT_KEYS = {"id", "state", "repo", "kb", "checked", "title", "url", "drafted", "file"}
DOCS_REPORT_ID_RE = re.compile(r"^DR-[0-9]{4}$")                                                   # awb.tcp.docsreport.ID_RE
DOCS_REPORT_REPO_RE = re.compile(r"^opentelekomcloud-docs/[a-z0-9][a-z0-9._-]{0,99}$")
DOCS_REPORT_URL_RE = re.compile(r"^(?:https://docs\.otc\.t-systems\.com/[A-Za-z0-9._/-]{1,400}\.html)?$")
DOCS_REPORT_STATES = ("draft", "rework", "approved", "publishing", "published")
REQUEST_KEYS = {"date", "start", "end", "inside", "kind", "tags", "minutes", "done"}
REQUEST_TIME_RE = re.compile(r"^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}[+-]\d{2}:\d{2}$")           # awb.ledger.stamp
REQUEST_TEXT_MAX = 2000                                                                            # awb.ledger.MAX_TEXT
REQUEST_MINUTES_MAX = 100 * 60                                                                     # awb.ledger.MAX_MINUTES
TAG_RE = re.compile(r"^[a-z0-9][a-z0-9.+-]{0,47}$")                                                # awb.ledger._TAG_RE
KIND_RE = re.compile(r"^[a-z]{2,20}$")
IMPORT_FAILED_KEYS = {"project", "stamp", "file", "state"}
FILE_ID_RE = re.compile(r"^F-[A-Z2-7]{4}$")
STATE_WORD_RE = re.compile(r"^[a-z][a-z -]{0,23}$")
IMPORT_REDONE_KEYS = {"project", "stamp", "file", "at", "result", "why", "ask", "release"}
REDONE_WHY_RE = re.compile(r"^[a-z][a-z0-9 ,._()-]{0,99}$")
REDONE_ASK_RE = re.compile(r"^\d{4}-\d{2}-\d{2}-%s-[1-9][0-9]{0,3}$" % codes.PROJECT)
REDONE_STAMP_RE = re.compile(r"^(?:\d{4}-\d{2}-\d{2}-\d{6}|-)$")
REDONE_AT_RE = re.compile(r"^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}Z$")
SHORT_RELEASE_RE = re.compile(r"^[0-9a-f]{7}$")
HOST_STATES = ("off", "missing", "stale", "ok", "bad")
HOST_UNIT_RE = re.compile(r"^awb-[a-z0-9@-]{1,60}\.(?:service|timer)$")                          # awb.hostwatch.UNIT_RE
HOST_PATH_RE = re.compile(r"^(?:/[A-Za-z0-9._@/+-]{1,200}|(?:useradd|groupadd|usermod|gpasswd) [a-z][a-z0-9-]{0,31})$")
HOST_AREA_RE = re.compile(r"^[A-Za-z0-9._-]{1,80}(?:/[A-Za-z0-9._-]{1,80})?$")
HOST_WORD_RE = re.compile(r"^[a-z][a-z-]{0,29}$")


def requests_ok(view) -> bool:
    """The optional status field `requests` (awb/tcp/ownerextra.py requests): the request items of the ledger (awb
    ledger request) of the last days: the day, start and end in German time, the host project code, a kind, tags,
    minutes and the text as written (B-089)."""
    if (not isinstance(view, dict) or set(view) != {"readable", "since", "rows"}
            or not isinstance(view["readable"], bool) or not (isinstance(view["since"], str)
                                                              and DAY_RE.match(view["since"]))
            or not isinstance(view["rows"], list) or len(view["rows"]) > LIST_MAX):
        return False
    for row in view["rows"]:
        if (not isinstance(row, dict) or set(row) != REQUEST_KEYS
                or not (isinstance(row["date"], str) and DAY_RE.match(row["date"]))
                or not (row["inside"] == "none" or (isinstance(row["inside"], str)
                                                    and PROJECT_CODE_RE.match(row["inside"])))
                or not all(isinstance(row[k], str) and REQUEST_TIME_RE.match(row[k]) for k in ("start", "end"))
                or not row["start"].startswith(row["date"])
                or not (isinstance(row["kind"], str) and KIND_RE.match(row["kind"]))
                or not isinstance(row["tags"], list) or len(row["tags"]) > 50
                or not all(isinstance(t, str) and TAG_RE.match(t) for t in row["tags"])
                or type(row["minutes"]) is not int or not 1 <= row["minutes"] <= REQUEST_MINUTES_MAX
                or not (isinstance(row["done"], str) and 0 < len(row["done"]) <= REQUEST_TEXT_MAX
                        and row["done"].isprintable())):
            return False
    return True


def budget_ok(view) -> bool:
    """The optional status field `budget` (awb/budget.py view): modes, numbers, times, grant names, model ids and
    fixed words, at most four levels deep; `{"readable": false}` when the timer could not build it."""
    def plain(v, depth) -> bool:
        if v is None or isinstance(v, bool):
            return True
        if isinstance(v, (int, float)):
            return -1e9 < v < 1e9
        if isinstance(v, str):
            return len(v) <= 300 and v.isprintable()
        if depth >= 4:
            return False
        if isinstance(v, list):
            return len(v) <= 20 and all(plain(x, depth + 1) for x in v)
        if isinstance(v, dict):
            return len(v) <= 20 and all(isinstance(k, str) and re.fullmatch(r"[a-z_]{1,30}", k) and plain(x, depth + 1)
                                        for k, x in v.items())
        return False

    if view == {"readable": False}:
        return True
    return (isinstance(view, dict) and BUDGET_KEYS <= set(view) <= BUDGET_KEYS | BUDGET_OPTIONAL and view["readable"] is True
            and isinstance(view["proposals"], list) and isinstance(view["warnings"], list) and plain(view, 0))


DEMAND_CLASSES = ("hot", "warm", "cold", "on-request")
DEMAND_KEYS = {"readable", "generated", "today", "weeks", "classes", "services"}
DEMAND_ROW_KEYS = {"service", "class", "total", "last", "cells"}
DEMAND_WEEK_RE = re.compile(r"^\d{4}-W\d{2}$")
DEMAND_SERVICE_RE = re.compile(r"^[a-z0-9][a-z0-9-]{0,39}$")
DEMAND_STAMP_RE = re.compile(r"^(\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}Z)?$")


def demand_ok(view) -> bool:
    """The optional status field `demand` (awb/tcp/owner.py demand): week labels, service keys, classes and counts;
    `{"readable": false}` when the file is missing, unreadable or stale."""
    def count(v):
        return type(v) is int and 0 <= v <= 10 ** 7

    if view == {"readable": False}:
        return True
    if not isinstance(view, dict) or set(view) != DEMAND_KEYS or view["readable"] is not True:
        return False
    weeks = view["weeks"]
    if (not isinstance(weeks, list) or len(weeks) > 26
            or not all(isinstance(w, str) and DEMAND_WEEK_RE.match(w) for w in weeks)):
        return False
    if not (isinstance(view["today"], str) and DAY_RE.match(view["today"])):
        return False
    if not (isinstance(view["generated"], str) and DEMAND_STAMP_RE.match(view["generated"])):
        return False
    cl = view["classes"]
    if not isinstance(cl, dict) or set(cl) != set(DEMAND_CLASSES) or not all(count(v) for v in cl.values()):
        return False
    rows = view["services"]
    if not isinstance(rows, list) or len(rows) > 200:
        return False
    for r in rows:
        if (not isinstance(r, dict) or set(r) != DEMAND_ROW_KEYS
                or not (isinstance(r["service"], str) and DEMAND_SERVICE_RE.match(r["service"]))
                or r["class"] not in DEMAND_CLASSES or not count(r["total"])
                or not (isinstance(r["last"], str) and (r["last"] == "" or DEMAND_WEEK_RE.match(r["last"])))
                or not isinstance(r["cells"], list) or len(r["cells"]) != len(weeks)
                or not all(count(c) for c in r["cells"])):
            return False
    return True


QUESTION_TYPES = ("offered", "limit", "flavor-sizing", "price", "migration-path", "mapping", "api-behaviour", "how-to",
                  "compliance", "other")                                                           # awb.ledger.QTYPES
QUESTIONS_KEYS = {"readable", "today", "since", "weeks", "inquiries", "answered", "misses", "cells", "gaps",
                  "miss_services", "candidates"}
QUESTIONS_GAP_MAX = 500                                                                            # awb.ledger.MAX_ITEM


def questions_ok(view) -> bool:
    """The optional status field `questions` (awb/tcp/owner.py questions): the customer and partner questions of the
    ledger by type and service, the gaps as written (one line each), the misses per service and the candidates for
    the MCP server; `{"readable": false}` when the ledger could not be read."""
    def count(v):
        return type(v) is int and 0 <= v <= 10 ** 7

    def service(v):
        return isinstance(v, str) and (v == "none" or DEMAND_SERVICE_RE.match(v))

    if view == {"readable": False}:
        return True
    if not isinstance(view, dict) or set(view) != QUESTIONS_KEYS or view["readable"] is not True:
        return False
    if not all(isinstance(view[k], str) and DAY_RE.match(view[k]) for k in ("today", "since")):
        return False
    if not all(count(view[k]) for k in ("weeks", "inquiries", "answered", "misses")):
        return False
    for key, most in (("cells", 200), ("gaps", 50), ("miss_services", 200), ("candidates", 20)):
        if not isinstance(view[key], list) or len(view[key]) > most or not all(isinstance(r, dict) for r in view[key]):
            return False
    for r in view["cells"]:
        if (set(r) != {"qtype", "service", "asked", "answered", "gaps"} or r["qtype"] not in QUESTION_TYPES
                or not service(r["service"]) or not all(count(r[k]) for k in ("asked", "answered", "gaps"))):
            return False
    for r in view["gaps"]:
        if (set(r) != {"date", "project", "qtype", "services", "gap"}
                or not (isinstance(r["date"], str) and DAY_RE.match(r["date"]))
                or not (r["project"] == "none" or (isinstance(r["project"], str)
                                                   and PROJECT_CODE_RE.match(r["project"])))
                or r["qtype"] not in QUESTION_TYPES
                or not isinstance(r["services"], list) or len(r["services"]) > 12
                or not all(service(s) for s in r["services"])
                or not (isinstance(r["gap"], str) and 0 < len(r["gap"]) <= QUESTIONS_GAP_MAX
                        and r["gap"].isprintable())):
            return False
    for r in view["miss_services"]:
        if set(r) != {"service", "count"} or not service(r["service"]) or not count(r["count"]):
            return False
    for r in view["candidates"]:
        if (set(r) != {"kind", "key", "gaps", "misses"} or r["kind"] not in ("qtype", "service")
                or not (r["key"] in QUESTION_TYPES if r["kind"] == "qtype" else service(r["key"]))
                or not count(r["gaps"]) or not count(r["misses"])):
            return False
    return True


def facts_ok(view) -> bool:
    """The optional status field `facts` (awb/factstats.py view): counts, a day, grades, tags, classes, outcome words,
    week labels and fact ids; `{"readable": false}` when the timer could not build it."""
    def count(v):
        return type(v) is int and 0 <= v <= 10 ** 7

    def word(v):
        return isinstance(v, str) and bool(FACTS_WORD_RE.match(v))

    def counts(d):
        return isinstance(d, dict) and len(d) <= 50 and all(word(k) and count(v) for k, v in d.items())

    if view == {"readable": False}:
        return True
    if not isinstance(view, dict) or not FACTS_KEYS <= set(view) <= FACTS_KEYS | FACTS_OPTIONAL \
            or view["readable"] is not True:
        return False
    if not all(count(view[k]) for k in FACTS_OPTIONAL & set(view)):
        return False
    if not (isinstance(view["date"], str) and DAY_RE.match(view["date"])):
        return False
    if not all(count(view[k]) for k in ("facts", "untimed", "expired", "checks", "wasted_count", "wasted_minutes",
                                        "left_queue")):
        return False
    if not all(counts(view[k]) for k in ("by_grade", "outcomes", "not_run", "queue")):
        return False
    rates = view["rates"]
    if not isinstance(rates, dict) or not set(rates) <= {"grade", "service", "class"}:
        return False
    for rows in rates.values():
        if not isinstance(rows, list) or len(rows) > FACTS_ROWS:
            return False
        for r in rows:
            if (not isinstance(r, dict) or set(r) != {"key", "checks", "errors", "rate"} or not word(r["key"])
                    or not count(r["checks"]) or not count(r["errors"])
                    or not (isinstance(r["rate"], (int, float)) and not isinstance(r["rate"], bool)
                            and 0 <= r["rate"] <= 1)):
                return False
    if not isinstance(view["wasted"], list) or len(view["wasted"]) > FACTS_ROWS:
        return False
    for r in view["wasted"]:
        if (not isinstance(r, dict) or set(r) != {"id", "service", "class", "streak", "resources", "minutes",
                                                  "left_queue"}
                or not (isinstance(r["id"], str) and re.match(r"^%s$" % codes.KB, r["id"]))
                or not word(r["service"]) or not word(r["class"]) or not isinstance(r["left_queue"], bool)
                or not all(count(r[k]) for k in ("streak", "resources", "minutes"))):
            return False
    if not isinstance(view["weekly"], list) or len(view["weekly"]) > 60:
        return False
    for r in view["weekly"]:
        if (not isinstance(r, dict) or set(r) != {"week", "from", "added", "amended", "refuted", "expired"}
                or not (isinstance(r["week"], str) and re.match(r"^\d{4}-W\d{2}$", r["week"]))
                or not (isinstance(r["from"], str) and DAY_RE.match(r["from"]))
                or not all(count(r[k]) for k in ("added", "amended", "refuted", "expired"))):
            return False
    return True


def docs_reports_ok(view) -> bool:
    """The optional status field `docs_reports` (awb/tcp/docsreport.py view): the drafts of issues for
    the documentation that are not dropped, each with its id, state, repository, fact, check date, title, page
    address, day and file name, and the folder of the owner they lie in."""
    def text(v, cap):
        return isinstance(v, str) and len(v) <= cap and v.isprintable()

    if (not isinstance(view, dict) or set(view) != {"readable", "folder", "rows"}
            or not isinstance(view["readable"], bool) or not text(view["folder"], 300) or not view["folder"]
            or not isinstance(view["rows"], list) or len(view["rows"]) > LIST_MAX):
        return False
    for row in view["rows"]:
        if (not isinstance(row, dict) or set(row) != DOCS_REPORT_KEYS
                or not (isinstance(row["id"], str) and DOCS_REPORT_ID_RE.match(row["id"]))
                or row["state"] not in DOCS_REPORT_STATES
                or not (isinstance(row["repo"], str) and DOCS_REPORT_REPO_RE.match(row["repo"]))
                or not (isinstance(row["kb"], str) and re.match(r"^%s$" % codes.KB, row["kb"]))
                or not (isinstance(row["checked"], str) and DAY_RE.match(row["checked"]))
                or not (isinstance(row["drafted"], str) and DAY_RE.match(row["drafted"]))
                or not text(row["title"], 200)
                or not (isinstance(row["url"], str) and DOCS_REPORT_URL_RE.match(row["url"]))
                or row["file"] != row["id"] + ".md"):
            return False
    return True


def host_ok(view) -> bool:
    """The view of the regular host check (awb/hostwatch.py read) in the optional status field `host`: a state word,
    a time, unit names, host paths, areas of the shared side, fixed words and counts."""
    def time_ok(v):
        return isinstance(v, str) and bool(TIME_RE.match(v))

    def word(v):
        return isinstance(v, str) and bool(HOST_WORD_RE.match(v))

    if (not isinstance(view, dict) or set(view) != {"state", "written", "units", "drift", "access", "unchecked"}
            or view["state"] not in HOST_STATES or not (view["written"] is None or time_ok(view["written"]))
            or not all(isinstance(view[k], list) and len(view[k]) <= 50 for k in ("units", "drift", "access",
                                                                                   "unchecked"))):
        return False
    for u in view["units"]:
        if (not isinstance(u, dict) or set(u) != {"unit", "result", "since"} or not isinstance(u["unit"], str)
                or not HOST_UNIT_RE.match(u["unit"]) or not word(u["result"]) or not time_ok(u["since"])):
            return False
    for d in view["drift"]:
        if (not isinstance(d, dict) or set(d) != {"path", "what", "repair", "since"} or not isinstance(d["path"], str)
                or not HOST_PATH_RE.match(d["path"]) or not word(d["what"]) or not word(d["repair"])
                or not time_ok(d["since"])):
            return False
    for a in view["access"]:
        if (not isinstance(a, dict) or set(a) != {"area", "count"} or not isinstance(a["area"], str)
                or not HOST_AREA_RE.match(a["area"]) or type(a["count"]) is not int or not 1 <= a["count"] <= 10 ** 7):
            return False
    return all(word(w) for w in view["unchecked"])
TENANT_RE = re.compile("^" + codes.NOT_A_PROJECT + r"[a-z][a-z0-9-]{1,30}$")     # every alias of the tenant register (C4)
BUCKET_RE = re.compile(r"^[a-z0-9][a-z0-9.-]{1,61}[a-z0-9]$")
HOST_RE = re.compile(r"^(?=.{1,253}$)(?:[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?\.)+[a-z]{2,63}$")    # awb.egressgrant
REGION_RE = re.compile(r"^[a-z]{2}-[a-z]{2,12}(?:-[0-9a-z]{1,4})?$")
LAB_RUN_RE = re.compile(r"^run-\d{8}-\d{6}-[a-z0-9]{4}$")                                        # awb.labruns.RUN_RE
GRANT_TEXT_MAX = 200
BUCKET_GRANT_KEYS = {"tenant", "bucket", "project", "day", "word", "withheld"}
EGRESS_GRANT_KEYS = {"host", "project", "until", "active", "why", "withheld"}
KEPT_KEYS = {"project", "tenant", "region", "bucket", "run", "date"}
LAB_RUN_KEYS = {"project", "id", "tenant", "started", "last_call", "calls", "live_creates", "kept"}


def lab_progress_ok(value) -> bool:
    """The progress of an open lab run as awb/labruns.py writes it: {step, of, at, next}, 1 <= step <= of <= 99, at
    a time and next a time or null. Counts and times only."""
    time_re = re.compile(r"\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}Z")
    return (isinstance(value, dict) and set(value) == {"step", "of", "at", "next"}
            and type(value["step"]) is int and type(value["of"]) is int and 1 <= value["step"] <= value["of"] <= 99
            and isinstance(value["at"], str) and bool(time_re.fullmatch(value["at"]))
            and (value["next"] is None or (isinstance(value["next"], str)
                                           and bool(time_re.fullmatch(value["next"])))))
"""The optional fields of awb/tcp/ownerextra.py; an older status file has none and stays valid."""


def check_ignores_ok(view) -> bool:
    """The optional status field `check_ignores` (awb/checktier.py): {project, count} per live project with check
    fingerprints, at most 1000."""
    from awb import codes

    return isinstance(view, list) and len(view) <= 1000 and all(
        isinstance(r, dict) and set(r) == {"project", "count"} and isinstance(r["project"], str)
        and codes.is_project_code(r["project"]) and type(r["count"]) is int and 0 <= r["count"] <= 10 ** 6
        for r in view)


def validate_extras(status: dict) -> None:
    def bad(field):
        raise StatusError("the status field %s has an unexpected shape" % field)

    names = status.get("unread", [])
    if (not isinstance(names, list) or len(names) > len(UNREAD_FIELDS) or len(set(map(str, names))) != len(names)
            or not all(isinstance(n, str) and n in UNREAD_FIELDS for n in names)):
        bad("unread")

    if "career_feed" in status:
        feed = status["career_feed"]
        if (not isinstance(feed, dict) or set(feed) != {"date", "records", "late"}
                or not (feed["date"] is None or (isinstance(feed["date"], str) and DAY_RE.match(feed["date"])))
                or not (feed["records"] is None or (type(feed["records"]) is int and 0 <= feed["records"] <= 100000))
                or not isinstance(feed["late"], bool)):
            bad("career_feed")
    if "de_words" in status:
        dw = status["de_words"]
        if (not isinstance(dw, dict) or set(dw) != {"present", "words", "built"} or not isinstance(dw["present"], bool)
                or not (type(dw["words"]) is int and 0 <= dw["words"] <= 10 ** 7)
                or not (dw["built"] is None or (isinstance(dw["built"], str) and DAY_RE.match(dw["built"])))):
            bad("de_words")
    if "browser" in status:
        br = status["browser"]
        if not isinstance(br, dict) or set(br) != {"set"} or not isinstance(br["set"], bool):
            bad("browser")
    if "wipe_learn" in status:
        wl = status["wipe_learn"]
        if (not isinstance(wl, dict) or set(wl) != {"learned", "waiting", "refused"}
                or not all(type(wl[k]) is int and 0 <= wl[k] <= 10 ** 7 for k in wl)):
            bad("wipe_learn")
    def is_str(rx, v):
        return isinstance(v, str) and bool(rx.match(v))

    for field in ("import_failed", "import_held"):
        failed = status.get(field, [])
        if not isinstance(failed, list) or len(failed) > LIST_MAX:
            bad(field)
        for row in failed:
            if (not isinstance(row, dict) or set(row) != IMPORT_FAILED_KEYS
                    or not (is_str(PROJECT_CODE_RE, row["project"]) or row["project"] == "tcp-xxxx")
                    or not is_str(IMPORT_STAMP_RE, row["stamp"]) or not is_str(FILE_ID_RE, row["file"])
                    or not is_str(STATE_WORD_RE, row["state"])):
                bad(field)

    redone = status.get("import_redone", [])
    if not isinstance(redone, list) or len(redone) > LIST_MAX:
        bad("import_redone")
    for row in redone:
        if (not isinstance(row, dict) or set(row) != IMPORT_REDONE_KEYS
                or not (is_str(PROJECT_CODE_RE, row["project"]) or row["project"] == "tcp-xxxx")
                or not is_str(REDONE_STAMP_RE, row["stamp"]) or not is_str(FILE_ID_RE, row["file"])
                or not is_str(REDONE_AT_RE, row["at"]) or row["result"] not in ("redone", "left")
                or not is_str(REDONE_WHY_RE, row["why"]) or not is_str(REDONE_ASK_RE, row["ask"])
                or not is_str(SHORT_RELEASE_RE, row["release"])):
            bad("import_redone")

    def count(v):
        return type(v) is int and 0 <= v <= 10 ** 7

    grants = status.get("grants", {"readable": True, "bucket": [], "egress": []})
    if (not isinstance(grants, dict) or set(grants) != {"readable", "bucket", "egress"}
            or not isinstance(grants["readable"], bool) or not isinstance(grants["bucket"], list)
            or not isinstance(grants["egress"], list) or len(grants["bucket"]) > LIST_MAX
            or len(grants["egress"]) > LIST_MAX):
        bad("grants")
    for row in grants["bucket"]:
        if (not isinstance(row, dict) or set(row) != BUCKET_GRANT_KEYS or not is_str(TENANT_RE, row["tenant"])
                or not is_str(BUCKET_RE, row["bucket"]) or not is_str(PROJECT_CODE_RE, row["project"])
                or not is_str(DAY_RE, row["day"]) or not _text_ok(row["word"], row["withheld"], GRANT_TEXT_MAX)):
            bad("grants")
    for row in grants["egress"]:
        if (not isinstance(row, dict) or set(row) != EGRESS_GRANT_KEYS or not is_str(HOST_RE, row["host"])
                or not is_str(PROJECT_CODE_RE, row["project"]) or not is_str(DAY_RE, row["until"])
                or not isinstance(row["active"], bool)
                or not _text_ok(row["why"], row["withheld"], GRANT_TEXT_MAX)):
            bad("grants")
    kept = status.get("kept", [])
    if not isinstance(kept, list) or len(kept) > LIST_MAX:
        bad("kept")
    for row in kept:
        if (not isinstance(row, dict) or set(row) != KEPT_KEYS or not is_str(PROJECT_CODE_RE, row["project"])
                or not is_str(TENANT_RE, row["tenant"]) or not is_str(BUCKET_RE, row["bucket"])
                or not (row["region"] is None or is_str(REGION_RE, row["region"]))
                or not (row["run"] is None or is_str(LAB_RUN_RE, row["run"]))
                or not (row["date"] is None or is_str(DAY_RE, row["date"]))):
            bad("kept")
    runs = status.get("lab_runs", [])
    if not isinstance(runs, list) or len(runs) > LIST_MAX:
        bad("lab_runs")
    for row in runs:
        if (not isinstance(row, dict) or set(row) - {"for_answer", "progress"} != LAB_RUN_KEYS
                or row.get("for_answer", True) is not True or not is_str(PROJECT_CODE_RE, row["project"])
                or ("progress" in row and not lab_progress_ok(row["progress"]))
                or not is_str(LAB_RUN_RE, row["id"]) or not is_str(TENANT_RE, row["tenant"])
                or not is_str(TIME_RE, row["started"])
                or not (row["last_call"] is None or is_str(TIME_RE, row["last_call"]))
                or not count(row["calls"]) or not count(row["live_creates"]) or not count(row["kept"])):
            bad("lab_runs")
    if "host" in status and not host_ok(status["host"]):
        bad("host")
    if "requests" in status and not requests_ok(status["requests"]):
        bad("requests")
    if "docs_reports" in status and not docs_reports_ok(status["docs_reports"]):
        bad("docs_reports")
    if "budget" in status and not budget_ok(status["budget"]):
        bad("budget")
    if "facts" in status and not facts_ok(status["facts"]):
        bad("facts")
    if "demand" in status and not demand_ok(status["demand"]):
        bad("demand")
    if "questions" in status and not questions_ok(status["questions"]):
        bad("questions")
    if "check_ignores" in status and not check_ignores_ok(status["check_ignores"]):
        bad("check_ignores")
    if "clients" in status:
        from awb import clients

        if not clients.view_ok(status["clients"]):
            bad("clients")
    if "lean" in status:
        from awb import contextlean

        if not contextlean.view_ok(status["lean"]):
            bad("lean")
    if "channels" in status:
        from awb import channels

        if not channels.view_ok(status["channels"]):
            bad("channels")
    imports = status.get("imports", {})
    if (not isinstance(imports, dict) or len(imports) > LIST_MAX
            or not all(isinstance(k, str) and CUSTOMER_RE.match(k) and imports_ok(v) and v
                       for k, v in imports.items())):
        bad("imports")


# --------------------------------------------------------------------------- the dev asks and the queue (Q-0025)

ASK_FILE_RE = re.compile(r"^\d{4}-\d{2}-\d{2}-%s-[1-9][0-9]{0,3}\.md$" % codes.PROJECT)   # awb.devask.FILE_RE
PROJECT_CODE_RE = re.compile(r"^(?:%s|%s)$" % (codes.PROJECT, codes.TCP_PROJECT_WIDE))
QUEUE_ID_RE = re.compile(r"^[A-Za-z][A-Za-z0-9-]{0,39}$")                                       # awb.workqueue.HANDLE
QUEUE_WHO_RE = re.compile(r"^(?:owner|desk|development|session:[A-Za-z][A-Za-z0-9-]{0,39})$")
TITLE_MAX = 120
LIST_MAX = 200
ASK_KEYS = {"code", "file", "title", "withheld", "created", "blocks"}
QUEUE_KEYS = {"id", "who", "project", "what", "next", "withheld", "created", "next_changed", "stale"}
ASK_REOPENED_MAX = 999
LIST_FIELDS = ("dev_asks", "desk_asks", "queue", "lists_built")
"""The optional fields of the status that the owner page shows as Dev asks and Queue (Q-0025). An older status file
has none of them and stays valid."""


def _text_ok(text, withheld, top: int) -> bool:
    if withheld is not None:
        return text is None and isinstance(withheld, str) and bool(WITHHELD_RE.match(withheld))
    return text is None or (isinstance(text, str) and 0 < len(text) <= top and text.isprintable())


def validate_lists(status: dict) -> None:
    """The dev asks and the queue rows of the status, each field in its fixed shape or StatusError. A free text is
    one printable line that passed the name check or None with the classes that withheld it."""
    def bad(field):
        raise StatusError("the status field %s has an unexpected shape" % field)

    def time_ok(v):
        return isinstance(v, str) and bool(TIME_RE.match(v))

    built = status.get("lists_built", 0)
    if type(built) is not int or built < 0:
        bad("lists_built")
    for field in ("dev_asks", "desk_asks"):
        # desk_asks: the open asks to the desk (awb desk ask), the same row. A row of an ask that came back
        # carries `reopened`, its count; a row without the key was never reopened.
        asks = status.get(field, [])
        if not isinstance(asks, list) or len(asks) > LIST_MAX:
            bad(field)
        for row in asks:
            if (not isinstance(row, dict) or set(row) - {"reopened"} != ASK_KEYS or not isinstance(row["code"], str)
                    or not PROJECT_CODE_RE.match(row["code"]) or not isinstance(row["file"], str)
                    or not ASK_FILE_RE.match(row["file"]) or not row["file"][11:].startswith(row["code"] + "-")
                    or not _text_ok(row["title"], row["withheld"], TITLE_MAX) or not time_ok(row["created"])
                    or not isinstance(row["blocks"], bool)
                    or ("reopened" in row and (type(row["reopened"]) is not int
                                               or not 0 < row["reopened"] <= ASK_REOPENED_MAX))):
                bad(field)
    queue = status.get("queue", {"readable": True, "rows": []})
    if (not isinstance(queue, dict) or set(queue) != {"readable", "rows"} or not isinstance(queue["readable"], bool)
            or not isinstance(queue["rows"], list) or len(queue["rows"]) > LIST_MAX):
        bad("queue")
    seen = set()
    for row in queue["rows"]:
        if (not isinstance(row, dict) or set(row) != QUEUE_KEYS or not isinstance(row["id"], str)
                or not QUEUE_ID_RE.match(row["id"]) or row["id"] in seen or not isinstance(row["who"], str)
                or not QUEUE_WHO_RE.match(row["who"])
                or not (row["project"] is None or (isinstance(row["project"], str)
                                                   and PROJECT_CODE_RE.match(row["project"])))
                or not _text_ok(row["what"], row["withheld"], SUMMARY_MAX)
                or not _text_ok(row["next"], row["withheld"], SUMMARY_MAX)
                or not time_ok(row["created"]) or not time_ok(row["next_changed"])
                or not isinstance(row["stale"], bool)):
            bad("queue")
        seen.add(row["id"])


# --------------------------------------------------------------------------- what runs now (Q-0014)

RUNNING_KINDS = ("task", "check", "deploy", "lab", "ask", "labrun", "job", "vault", "keys", "login",
                 "budget", "transfer")  # events.KINDS
RUNNING_ID_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._@/-]{0,79}$")                               # awb.events.ID_RE
RUNNING_KEYS = {"kind", "id", "project", "since", "eta", "overdue"}
RUNNING_FIELDS = ("running", "ended")
"""The optional fields of the status with the open and the ended items of the events file (awb/events.py); an older
status file has none and stays valid."""
ENDED_KEYS = {"kind", "id", "project", "start", "end", "outcome"}
ENDED_OUTCOMES = ("ok", "red", "stopped", "needs-you")                                         # awb.events.OUTCOMES


WINLAB_FIELDS = ("winlab_sent",)
"""The optional field of the status with what went out to the lab machines (the exit check of WinLab, F5): an older
status file has none and stays valid."""


def validate_winlab_sent(status: dict) -> None:
    """{"readable": bool, "rows": [...], "refused": [...], "rules": [...]}: the rows per machine and project and the
    last refusals of the exit check as awb.winlab.sent_shape takes them, and per machine the state of its egress
    rule (F5 variant C1: on, missing, changed or unknown) with the time it was read or None; machine names, project
    codes, numbers, class and state words and times only."""
    from awb import winlab

    if "winlab_sent" not in status:
        return
    value = status["winlab_sent"]
    try:
        if set(value) != {"readable", "rows", "refused", "rules"} or type(value["readable"]) is not bool:
            raise ValueError("keys")
        winlab.sent_shape(value)
        rules = value["rules"]
        if not isinstance(rules, list) or len(rules) > LIST_MAX:
            raise ValueError("rules")
        for row in rules:
            if (set(row) != {"machine", "state", "at"} or not winlab.NAME_RE.match(row["machine"])
                    or row["state"] not in winlab.EGRESS_STATES
                    or not (row["at"] is None or winlab.SENT_TIME_RE.match(row["at"]))):
                raise ValueError("rule")
    except (AttributeError, TypeError, ValueError, KeyError):
        raise StatusError("the status field winlab_sent has an unexpected shape") from None


MIGRATION_FIELDS = ("migration",)
"""The optional field of the status with the kit buckets and the kept targets of a migration (migrate-veeam, D1 and
D3): an older status file has none and stays valid."""
_ALIAS_RE = re.compile(r"^[a-z][a-z0-9-]{1,31}$")
_KIT_TOKEN_RE = re.compile(r"^<bucket:%s:[a-z0-9][a-z0-9-]{0,30}>$" % codes.CUST)
_TARGET_NAME_RE = re.compile(r"^migr-vm-[a-z0-9][a-z0-9-]{0,60}$")


def validate_migration(status: dict) -> None:
    """{"readable": bool, "kit": [{tenant, bucket, day}], "targets": [{project, tenant, kind, name, run, day}]}."""
    if "migration" not in status:
        return
    value = status["migration"]
    try:
        if set(value) != {"readable", "kit", "targets"} or type(value["readable"]) is not bool:
            raise ValueError("keys")
        if not isinstance(value["kit"], list) or not isinstance(value["targets"], list) \
                or len(value["kit"]) > LIST_MAX or len(value["targets"]) > LIST_MAX:
            raise ValueError("lists")
        for row in value["kit"]:
            if (set(row) != {"tenant", "bucket", "day"} or not _ALIAS_RE.match(row["tenant"])
                    or not (BUCKET_RE.match(row["bucket"]) or _KIT_TOKEN_RE.match(row["bucket"]))
                    or not DAY_RE.match(row["day"])):
                raise ValueError("kit")
        for row in value["targets"]:
            if (set(row) != {"project", "tenant", "kind", "name", "run", "day"}
                    or not PROJECT_CODE_RE.match(row["project"]) or not _ALIAS_RE.match(row["tenant"])
                    or row["kind"] not in ("server", "volume") or not _TARGET_NAME_RE.match(row["name"])
                    or not LAB_RUN_RE.match(row["run"]) or not (row["day"] is None or DAY_RE.match(row["day"]))):
                raise ValueError("target")
    except (AttributeError, TypeError, ValueError, KeyError):
        raise StatusError("the status field migration has an unexpected shape") from None


def validate_running(status: dict) -> None:
    """The open items of the events file: kind, id, project code or None, since, ETA or None, overdue."""
    def bad():
        raise StatusError("the status field running has an unexpected shape")

    rows = status.get("running", [])
    if not isinstance(rows, list) or len(rows) > LIST_MAX:
        bad()
    for row in rows:
        if (not isinstance(row, dict) or set(row) != RUNNING_KEYS or row["kind"] not in RUNNING_KINDS
                or not isinstance(row["id"], str) or not RUNNING_ID_RE.fullmatch(row["id"])
                or not (row["project"] is None or (isinstance(row["project"], str)
                                                   and PROJECT_CODE_RE.match(row["project"])))
                or not isinstance(row["since"], str) or not TIME_RE.match(row["since"])
                or not (row["eta"] is None or (isinstance(row["eta"], str) and TIME_RE.match(row["eta"])))
                or not isinstance(row["overdue"], bool)):
            bad()
    validate_ended(status)


def validate_ended(status: dict) -> None:
    """The items of the events file that ended in the last 24 hours (Q-0014 phase 2): kind, id, project code or
    None, start or None, end, outcome."""
    def bad():
        raise StatusError("the status field ended has an unexpected shape")

    rows = status.get("ended", [])
    if not isinstance(rows, list) or len(rows) > LIST_MAX:
        bad()
    for row in rows:
        if (not isinstance(row, dict) or set(row) != ENDED_KEYS or row["kind"] not in RUNNING_KINDS
                or not isinstance(row["id"], str) or not RUNNING_ID_RE.fullmatch(row["id"])
                or not (row["project"] is None or (isinstance(row["project"], str)
                                                   and PROJECT_CODE_RE.match(row["project"])))
                or not (row["start"] is None or (isinstance(row["start"], str) and TIME_RE.match(row["start"])))
                or not isinstance(row["end"], str) or not TIME_RE.match(row["end"])
                or row["outcome"] not in ENDED_OUTCOMES):
            bad()
