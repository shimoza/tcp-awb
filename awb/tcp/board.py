"""The board: the status of every active project for management, on demand.

    awb board write [--out DIR]   write board-<date>-<time>.md and .html into DIR (default: presentations/board/
                                  of the repository) and print the two paths
    awb board show                the same as Markdown on the terminal

The same data as GET /api/board of the console (awb/tcp/web/projects_api.py, board()): the recorded status of each
active project (the Status: and Next: lines of STATE.md) with its time and the commits newer than it, what the
project waits on, its first open items, its deliverables by review state and its live resources. A project whose
status lags behind its commits or has no status line yet is marked, never updated: the session of the project does
that. Codes only, every text after the data check. The HTML prints on A4 as it is, for a PDF from the browser.
Both carry the line of the last wipe measurement of the refresh: "wipe: L leaks, M losses of N (date)", and the build
line of the self-build from <shared>/build/state.tsv, which the build runner writes (awb/buildrun.py): "build: B-012
done 14:02, B-013 running since 14:10, check C-001 passed; live eb928d2, main 1a2b3c4, 1 not deployed" (the three
newest checks of a branch from outside, awb build check). Every cell of that file is
matched against a fixed form or vocabulary before it reaches the line; anything else is dropped or cut to its word.
A task unit that failed while no runner watched (the oneshot awb-task-failed@.service, SB5) adds "; no runner
watched: B-012 failed 14:02 (timeout)" until the runner writes the file again. A task that waited on the owner long
enough for a mail of awb build nudge (A6) adds "; nudged: B-013 asked 23:30" until its state moves.
The recheck line comes from <shared>/recheck/state.tsv, one line per run of awb kb recheck-run (awb/tcp/recheck.py):
"recheck: read 2026-10-18 12 confirmed, 1 refuted, 3 undecided; write 2026-11-02 4 confirmed, inventory equal; 9 for
the owner", the newest run of each tier, counts and fixed words only; a cell outside its form or vocabulary is dropped.
The section "TCP platform" comes from <shared>/platform-status/state.tsv, which `awb platform-status pull` writes
(awb/tcp/platformstatus.py): the open incidents first (impact, regions, since, title), then the planned maintenances
by start, then "status of <time of pull>" or "status not pulled since <time>" once the last good pull is more than 2
hours old; "no open incident" when there is none. Every cell is matched against its form here as it was when written
(platform_row); the titles pass the data check like the project texts. `awb platform-status show` prints the section
alone and GET /api/board carries it as the field platform.
A parked project (awb projects park CODE, PD4: it waits on the customer or rests) is counted apart: the header reads "N
active, M parked project(s)", its OPEN.md items are in no count and no list, and the "Parked" section after the
active projects names code, customer, reason and the day it was parked. For an active project the items of OPEN.md
under a heading with closed, done, erledigt or abgeschlossen in it (any case) are left out as well
(projects.open_bullets).
The column "Waits on you" is the oldest open owner wait of each project, in hours, from <shared>/owner-waits/waits.tsv,
which the owner's hourly `awb owner status --record` writes (awb/ownerwaits.py); a summary older than 3 hours gives
the line "waits on you: not measured since <time>" and no hours.
The line "imports:" names the files whose import failed and that no `awb import CODE --redo STAMP` brought yet, per
project and import, from the intake logs of the outbox (awb/importfail.py); `awb board show` prints the redo command
as the step under it. No line while no file is failed.
While the vault is locked both commands open with "locked since <time>" (T3); the project texts are shown as
written all the same (B-088: the board runs no content check, so it needs no unlock).
"""
from __future__ import annotations

import datetime as dt
import html
import os
import re
import stat
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
DEFAULT_OUT = REPO / "presentations" / "board"
ZONE = "Europe/Berlin"


def when(value: str | None) -> str:
    """A time of the board as the readers in Germany read it: 06.10.2026 14:11 MESZ (`awb.when.german`; CEST before
    2026-12-02)."""
    from awb import when as when_

    if not value:
        return "unknown"
    return when_.german(dt.datetime.fromisoformat(value))


def _customer(p: dict) -> str:
    return "internal" if p.get("customer") in (None, "none") else p["customer"]


def _as_of(p: dict) -> str:
    s = p["status"]
    if not s.get("summary"):
        return "no status line yet"
    text = when(s.get("updated"))
    if s.get("behind"):
        text += ", %d change(s) since: may be out of date" % s["behind"]
    return text


def _line(text) -> str:
    """A Status: or Next: line as the board shows it: at most 300 characters, a longer one cut with ..."""
    from awb import status

    return status.cut(text) if text else text


def _deliverables(p: dict) -> str:
    d = p["deliverables"]
    if d["status"] != "available":
        return "cannot be read"
    if not d["counts"]:
        return "none"
    return ", ".join("%d %s" % (n, state) for state, n in sorted(d["counts"].items()))


def _more(block: dict) -> str:
    rest = block["total"] - len(block["items"])
    return " (and %d more)" % rest if rest > 0 else ""


def _parked_since(r: dict) -> str:
    return r.get("since") or "unknown"


def waits_cell(board: dict, code: str) -> str:
    """The column "Waits on you": the hours of the oldest open owner wait of CODE (awb/ownerwaits.py), else -."""
    from awb import ownerwaits

    h = ((board.get("waits") or {}).get("hours") or {}).get(code)
    return "-" if h is None else ownerwaits.hours_text(h)


def waits_line(board: dict) -> str:
    """One line when the owner's wait summary is missing or old; nothing while it is current."""
    w = board.get("waits")
    if not w or w.get("state") == "ok":
        return ""
    if w.get("state") == "stale":
        return "waits on you: not measured since %s" % when(w["written"].replace("Z", "+00:00"))
    return "waits on you: not measured yet (the owner's hourly timer writes it)"


def markdown(board: dict, steps: bool = False) -> str:
    """The board as Markdown. `steps` (what `awb board show` passes) prints under a line whose step it is and the
    command (awb/statusstep.py); the file `awb board write` makes for management carries no step line (U-3 of the
    review of 2026-11-28: role words and internal commands stay on the terminal and the console)."""
    s = board["summary"]
    out = ["# Project status, %s" % when(board["generated_at"]), "",
           "%d active, %d parked project(s): %d with a current status, %d lagging behind their work, %d without a "
           "status line yet." % (s["projects"], len(board.get("parked") or []), s["current"], s["lagging"],
                                  s["without_status"]), ""]
    from awb import statusstep

    for k in ("host", "wipe", "build", "recheck", "packages", "imports", "imports_held"):     # each with whose step and command (statusstep)
        if board.get(k):
            out += [board[k]] + (statusstep.lines(board[k], "  ") if steps else []) + [""]
    if waits_line(board):
        out += [waits_line(board), ""]
    if board.get("platform"):
        lines = platform_lines(board["platform"])
        out += ["## TCP platform", ""] + ["- %s" % x for x in lines[:-1]] + ["", lines[-1], ""]
    out += ["| Project | Customer | Status | Next | Status as of | Open | Waits on you | Live |",
            "|---|---|---|---|---|---|---|---|"]

    def cell(text) -> str:
        return str(text).replace("|", "\\|").replace("\n", " ")
    for p in board["projects"]:
        st = p["status"]
        out.append("| %s (%s) | %s | %s | %s | %s | %s | %s | %s |" % (
            p["code"], p["kind"], _customer(p), cell(_line(st.get("summary")) or "-"), cell(_line(st.get("next")) or "-"),
            cell(_as_of(p)), "-" if p["open_items"] is None else p["open_items"], waits_cell(board, p["code"]),
            "-" if p["live_resources"] is None else p["live_resources"]))
    for p in board["projects"]:
        st = p["status"]
        out += ["", "## %s: %s" % (p["code"], p["goal"] or "no goal recorded"), "",
                "- Customer: %s, kind %s, created %s" % (_customer(p), p["kind"], p["created"]),
                "- Status: %s" % (_line(st.get("summary")) or "none recorded yet"),
                "- Next: %s" % (_line(st.get("next")) or "none recorded yet"),
                "- Status as of: %s" % _as_of(p)]
        if p["waiting_on"]["items"]:
            out.append("- Waiting on%s:" % _more(p["waiting_on"]))
            out += ["  - %s" % x for x in p["waiting_on"]["items"]]
        if p["open"]["items"]:
            out.append("- Open items, %d in all%s:" % (p["open"]["total"], _more(p["open"]) and ", the first five"))
            out += ["  - %s" % x for x in p["open"]["items"]]
        out += ["- Deliverables: %s" % _deliverables(p)]
        out += statusstep.lines(out[-1], "  - ") if steps else []
        out += ["- Live resources in the cloud: %s" % ("unknown" if p["live_resources"] is None
                                                       else p["live_resources"])]
    if board.get("parked"):
        out += ["", "## Parked", "", "| Project | Customer | Reason | Since |", "|---|---|---|---|"]
        out += ["| %s (%s) | %s | %s | %s |" % (r["code"], r["kind"], _customer(r), cell(r.get("reason") or "-"),
                                               _parked_since(r)) for r in board["parked"]]
    return "\n".join(out) + "\n"


STYLE = """
body{font:14px/1.5 system-ui,-apple-system,"Segoe UI",sans-serif;color:#1d1d1f;margin:32px auto;max-width:1100px;
padding:0 16px}
h1{font-size:22px;margin:0 0 6px}h2{font-size:16px;margin:28px 0 6px;border-top:1px solid #ddd;padding-top:14px}
p.lead{color:#555;margin:0 0 18px}table{border-collapse:collapse;width:100%;font-size:13px}
th,td{border-bottom:1px solid #e3e3e3;padding:6px 8px;text-align:left;vertical-align:top}
th{background:#f5f5f7}.late{color:#9a5b00;font-weight:600}.none{color:#888}ul{margin:4px 0 0 18px;padding:0}
dl{display:grid;grid-template-columns:max-content 1fr;gap:4px 14px;margin:0}dt{color:#666}dd{margin:0}
.wrap{overflow-x:auto}
@media print{body{margin:0;max-width:none}h2{break-after:avoid}section{break-inside:avoid}th{background:#eee}}
@page{size:A4;margin:14mm}
"""


def page(board: dict) -> str:
    e = html.escape
    s = board["summary"]
    platform = ""
    if board.get("platform"):
        lines = platform_lines(board["platform"])
        platform = "<section><h2>TCP platform</h2><ul>%s</ul><p class=\"lead\">%s</p></section>" % (
            "".join("<li>%s</li>" % e(x) for x in lines[:-1]), e(lines[-1]))

    def as_of(p: dict) -> str:
        text = e(_as_of(p))
        if not p["status"].get("summary"):
            return '<span class="none">%s</span>' % text
        return '<span class="late">%s</span>' % text if p["status"].get("behind") else text

    rows = "".join(
        "<tr><td>%s<br><span class=\"none\">%s</span></td><td>%s</td><td>%s</td><td>%s</td><td>%s</td>"
        "<td>%s</td><td>%s</td><td>%s</td></tr>" % (
            e(p["code"]), e(p["kind"]), e(_customer(p)), e(_line(p["status"].get("summary")) or "-"),
            e(_line(p["status"].get("next")) or "-"), as_of(p), "-" if p["open_items"] is None else p["open_items"],
            e(waits_cell(board, p["code"])),
            "-" if p["live_resources"] is None else p["live_resources"]) for p in board["projects"])

    def items(block: dict) -> str:
        return "<ul>%s</ul>%s" % ("".join("<li>%s</li>" % e(x) for x in block["items"]), e(_more(block)))
    sections = []
    for p in board["projects"]:
        st = p["status"]
        rows_dl = [("Customer", e("%s, kind %s, created %s" % (_customer(p), p["kind"], p["created"]))),
                   ("Status", e(_line(st.get("summary")) or "none recorded yet")),
                   ("Next", e(_line(st.get("next")) or "none recorded yet")),
                   ("Status as of", as_of(p))]
        if p["waiting_on"]["items"]:
            rows_dl.append(("Waiting on", items(p["waiting_on"])))
        if p["open"]["items"]:
            rows_dl.append(("Open items (%d)" % p["open"]["total"], items(p["open"])))
        rows_dl += [("Deliverables", e(_deliverables(p))),
                    ("Live resources", "unknown" if p["live_resources"] is None else str(p["live_resources"]))]
        sections.append("<section><h2>%s: %s</h2><dl>%s</dl></section>" % (
            e(p["code"]), e(p["goal"] or "no goal recorded"),
            "".join("<dt>%s</dt><dd>%s</dd>" % (k, v) for k, v in rows_dl)))
    parked = ""
    if board.get("parked"):
        parked = ("<section><h2>Parked</h2><div class=\"wrap\"><table><thead><tr><th>Project</th><th>Customer</th>"
                  "<th>Reason</th><th>Since</th></tr></thead><tbody>%s</tbody></table></div></section>" % "".join(
                      "<tr><td>%s<br><span class=\"none\">%s</span></td><td>%s</td><td>%s</td><td>%s</td></tr>" % (
                          e(r["code"]), e(r["kind"]), e(_customer(r)), e(r.get("reason") or "-"),
                          e(_parked_since(r))) for r in board["parked"]))
    return ("<!doctype html><html lang=\"en\"><head><meta charset=\"utf-8\"><meta name=\"viewport\" "
            "content=\"width=device-width,initial-scale=1\"><title>Project status %s</title><style>%s</style></head>"
            "<body><h1>Project status, %s</h1><p class=\"lead\">%d active, %d parked project(s): %d with a current "
            "status, %d lagging behind their work, %d without a status line yet.</p>%s%s<div class=\"wrap\"><table><thead><tr>"
            "<th>Project</th><th>Customer</th><th>Status</th><th>Next</th><th>Status as of</th><th>Open</th>"
            "<th>Waits on you</th><th>Live</th></tr></thead><tbody>%s</tbody></table></div>%s%s</body></html>\n" % (
                e(when(board["generated_at"])), STYLE, e(when(board["generated_at"])), s["projects"],
                len(board.get("parked") or []), s["current"],
                s["lagging"], s["without_status"],
                "".join('<p class="lead">%s</p>' % e(board[k]) for k in ("host", "wipe", "build", "recheck", "packages", "imports", "imports_held") if board.get(k))
                + ('<p class="lead">%s</p>' % e(waits_line(board)) if waits_line(board) else ""), platform, rows,
                "".join(sections), parked))


def write(board: dict, out: Path) -> tuple[Path, Path]:
    out.mkdir(parents=True, exist_ok=True)
    from awb import when as when_

    # the name carries the German time of the board, as its first line does (UTC before 2026-12-02)
    stamp = when_.local(dt.datetime.fromisoformat(board["generated_at"])).strftime("%Y-%m-%d-%H%M")
    md, page_path = out / ("board-%s.md" % stamp), out / ("board-%s.html" % stamp)
    md.write_text(markdown(board), encoding="utf-8")
    page_path.write_text(page(board), encoding="utf-8")
    return md, page_path


WIPE_COLUMNS = ("date", "cases", "leaks", "losses", "leaked_values", "lost_terms", "withheld", "errors", "release",
                "by_module")


def wipe_tsv(p) -> Path:
    return p.shared / "refresh" / "wipe.tsv"


def wipe_history(p) -> list[dict]:
    """The lines of <shared>/refresh/wipe.tsv (the wipe part of awb refresh writes them) as dicts, oldest first; a
    line that does not parse is skipped."""
    try:
        text = wipe_tsv(p).read_text(encoding="utf-8")
    except OSError:
        return []
    rows = []
    for line in text.splitlines():
        cells = line.split("\t")
        if len(cells) != len(WIPE_COLUMNS) or cells[0] == "date":
            continue
        row = dict(zip(WIPE_COLUMNS, cells))
        try:
            for key in ("cases", "leaks", "losses", "leaked_values", "lost_terms", "withheld", "errors"):
                row[key] = int(row[key])
        except ValueError:
            continue
        rows.append(row)
    return rows


def imports_line(p) -> str:
    """The line of the files whose import failed and that no redo brought yet (awb/importfail.py, the intake logs of
    the outbox): "imports: 2 file(s) failed, originals in the vault: tcp-q7m4 2026-12-02-130400 F-ABCD, F-EFGH";
    empty when there is none or the outbox cannot be read."""
    from awb import importfail

    try:
        return importfail.board_line(importfail.all_open(p))
    except OSError:
        return ""


def imports_held_line(p) -> str:
    """The line of the failed imports a redo does not bring (awb/importfail.py held_line): for development, no step
    of the owner; empty when there is none or the outbox cannot be read."""
    from awb import importfail

    try:
        return importfail.held_line(importfail.all_open(p))
    except OSError:
        return ""


def wipe_line(p) -> str:
    """The line of the board: "wipe: L leaks, M losses of N (date)" from the last line of wipe.tsv."""
    rows = wipe_history(p)
    if not rows:
        return "wipe: not measured yet"
    r = rows[-1]
    return "wipe: %d leaks, %d losses of %d (%s)" % (r["leaks"], r["losses"], r["cases"], r["date"])


# --------------------------------------------------------------------------- the build line (self-build SB4)

BUILD_TSV_MAX = 256 << 10
DONE_SHOWN = 3
_ID = re.compile(r"B-[0-9]{3,4}")                        # awb.build.ID_RE
_CHECK_ID = re.compile(r"C-[0-9]{3,4}")                  # awb.build.CHECK_ID_RE
CHECKS_SHOWN = 3                                         # awb.build.CHECKS_SHOWN
_STAMP = re.compile(r"\d{4}-\d{2}-\d{2}T(\d{2}:\d{2}):\d{2}")    # awb.build._STAMP
_SHORT = re.compile(r"[0-9a-f]{7}")
BUILD_WORDS = ("queued", "running", "green", "done", "asked", "answered", "widened", "interrupted", "stale", "hung",
               "red", "stopped", "held", "passed")
"""The state words of awb.build.STATES; a reason after `word: ` shows only when it is in BUILD_REASONS."""
GATE_CLASSES = ("name", "secret", "private-key", "token", "homepath", "blocklist", "identifier", "opaque",
                "attribution", "owner-date", "too-large", "local-licence")   # awb.gate.CLASSES
BUILD_REASONS = {
    "hung": ("suite",),
    "red": ("no commit", "second branch", "not on main", "too many commits", "merge commit", "dirty tree",
            "blob too big", "message too big", "identity", "outside paths", "link or submodule", "changelog",
            "tests.json", "rules list lost lines", "suite", "tests lost",
            "check", "rebase conflict", "protected path") + tuple("gate %s" % c for c in GATE_CLASSES),
    "stopped": ("by_owner", "no_result", "session_gone", "error", "error_max_turns", "error_during_execution",
                "error_max_budget_usd"),
    "held": ("checks pending", "push refused", "push pending", "prompt", "prepare", "model endpoint", "no main",
             "baseline", "gate selftest", "login missing", "changelog week", "rebase",
             "unit start"),
}
"""The fixed phrases of the runner (a test reads them out of awb/buildrun.py)."""
QUEUE_HELD = ("vault locked", "no vault daemon", "key service not loaded", "no key service", "gate selftest",
              "build root full", "build root missing", "no identity", "model key", "systemd-run as the build user",
              "build model", "login missing", "model endpoint", "no resolver for the task unit")
"""The reasons the runner holds the whole queue for (awb/buildrun.py, preconditions)."""
UNIT_RESULTS = ("success", "exit-code", "signal", "core-dump", "timeout", "watchdog", "start-limit-hit", "resources",
                "oom-kill", "protocol", "exec-condition", "start-failed", "unknown")
"""awb.buildrun.RESULTS and `unknown`: the result of a task unit that failed while no runner watched (SB5)."""
_TASK_UNIT = re.compile(r"awb-task-([BC]-[0-9]{3,4}(?:-(?:prep|hand|suite))?)")    # awb.buildrun.UNIT_RE, the probe out


def build_tsv(p) -> Path:
    return p.shared / "build" / "state.tsv"


def _read_small(path: Path, cap: int) -> str | None:
    """A regular file, never through a link, under a cap, UTF-8; else None."""
    try:
        fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_CLOEXEC)
    except OSError:
        return None
    try:
        if not stat.S_ISREG(os.fstat(fd).st_mode):
            return None
        data = os.read(fd, cap + 1)
    except OSError:
        return None
    finally:
        os.close(fd)
    if len(data) > cap:
        return None
    try:
        return data.decode("utf-8")
    except UnicodeDecodeError:
        return None


def build_state_word(state: str) -> str | None:
    """The state as the line may print it: the word, with its reason only when the reason is a fixed phrase."""
    word, sep, reason = state.partition(": ")
    if word not in BUILD_WORDS:
        return None
    return "%s: %s" % (word, reason) if sep and reason in BUILD_REASONS.get(word, ()) else word


def build_state(p, stamps: bool = False) -> dict | None:
    """The rows of state.tsv, each cell matched before use; None without a readable file. `stamps`: each check also
    carries its full start as `stamp` (the build line's 48 hours window, Q-0007); the board's data never does."""
    text = _read_small(build_tsv(p), BUILD_TSV_MAX)
    if text is None:
        return None
    out = {"queue": None, "tasks": [], "live": "unknown", "main": "unknown", "not_deployed": None, "behind": [],
           "failed": [], "checks": [], "nudged": []}
    seen = set()
    for row in text.splitlines():
        cells = row.split("\t")
        kind = cells[0]
        if kind == "queue" and len(cells) == 3 and cells[1] == "held":
            out["queue"] = cells[2] if cells[2] in QUEUE_HELD else "held"
        elif kind == "task" and len(cells) == 7:
            tid, n, state, since, commit, mail = cells[1:]
            word = build_state_word(state)
            m = _STAMP.fullmatch(since)
            if not _ID.fullmatch(tid) or tid in seen or not n.isdigit() or word is None:
                continue
            seen.add(tid)
            out["tasks"].append({"id": tid, "state": word, "since": since if m else "", "time": m.group(1) if m else "",
                                 "commit": commit if _SHORT.fullmatch(commit) else "",
                                 "mail_not_sent": mail == "not_sent"})
        elif kind == "check" and len(cells) == 5:
            cid, state, since, commit = cells[1:]
            word = build_state_word(state)
            m = _STAMP.fullmatch(since)
            if not _CHECK_ID.fullmatch(cid) or cid in seen or word is None:
                continue
            seen.add(cid)
            out["checks"].append({"id": cid, "state": word, "time": m.group(1) if m else "",
                                  "commit": commit if _SHORT.fullmatch(commit) else ""})
            if stamps:
                out["checks"][-1]["stamp"] = since if m else ""
        elif kind in ("live", "main") and len(cells) == 2 and _SHORT.fullmatch(cells[1]):
            out[kind] = cells[1]
        elif kind == "not_deployed" and len(cells) == 2 and cells[1].isdigit() and len(cells[1]) <= 4:
            out["not_deployed"] = int(cells[1])
        elif kind == "daemons" and len(cells) == 2:
            out["behind"] = [d for d in ("vault", "keys") if d in cells[1].split(",")]
        elif kind == "nudged" and len(cells) == 4:
            word, m = build_state_word(cells[2]), _STAMP.fullmatch(cells[3])
            if _ID.fullmatch(cells[1]) and word is not None and m:
                out["nudged"].append({"id": cells[1], "state": word, "time": m.group(1)})
        elif kind == "failed" and len(cells) == 4:
            m_unit, m = _TASK_UNIT.fullmatch(cells[1]), _STAMP.fullmatch(cells[3])
            if m_unit and m and cells[2] in UNIT_RESULTS:
                out["failed"].append({"unit": m_unit.group(1), "result": cells[2], "time": m.group(1)})
    return out


def host_line(now: dt.datetime | None = None) -> str:
    """The board's host line from the state of the regular host check (awb/hostwatch.py): the awb units whose last
    run failed and the files of the seal that differ from the live release, "" when there is nothing to say."""
    from awb import hostwatch

    try:
        view = hostwatch.read(now=now)
    except Exception:
        return "host: the state of the host check cannot be read"
    for rows in (view["units"], view["drift"]):
        for row in rows:
            row["since"] = when(row["since"])
    if view["written"]:
        view["written"] = when(view["written"])
    text = hostwatch.line(view)
    from awb import clients

    logins = "; ".join(words for _, words in clients.warnings(clients.read()))
    return "; ".join(t for t in (text, ("" if text else "host: ") + logins if logins else "") if t)


def packages_line(p) -> str:
    """The board's packages line from <shared>/packages.tsv (awb/packages.py): slug, version, state and the
    staleness reasons that count, as the last status of each package wrote them."""
    from awb import packages

    try:
        return packages.line(p)
    except OSError:
        return "packages: the register cannot be read"


ENDED_HOURS = 48
ENDED_WORDS = ("done", "stopped", "passed")
"""A task or check in one of these states leaves the build line once it is ENDED_HOURS older than the newest row of
state.tsv (Q-0007): the line keeps what runs and what ended lately, not the history of the runner."""


def ended_dropped(tasks: list[dict], checks: list[dict]) -> tuple[list[dict], list[dict]]:
    """The tasks and checks without the ones that ended more than ENDED_HOURS before the newest start in the file. A
    row without a full start stays."""
    def at(x, key):
        try:
            return dt.datetime.strptime(x.get(key) or "", "%Y-%m-%dT%H:%M:%S")
        except ValueError:
            return None

    rows = [(t, at(t, "since")) for t in tasks] + [(c, at(c, "stamp")) for c in checks]
    known = [when for _, when in rows if when is not None]
    if not known:
        return tasks, checks
    cutoff = max(known) - dt.timedelta(hours=ENDED_HOURS)

    def keep(x, when):
        return not (x["state"].split(": ")[0] in ENDED_WORDS and when is not None and when < cutoff)

    return ([t for t in tasks if keep(t, at(t, "since"))], [c for c in checks if keep(c, at(c, "stamp"))])


def superseded_dropped(checks: list[dict], live: str) -> list[dict]:
    """The checks without a red one that a later passed check of the live release superseded: its fix went live
    through that check, so its step (awb build wait C-NNN) is done (2026-12-06, C-537 stayed red on the board after
    C-538 of the same fix passed and went live). A red check with no later passed live check stays."""
    def at(c):
        return c.get("stamp") or ""

    live_passed = [at(c) for c in checks if c["state"] == "passed" and live and c.get("commit")
                   and (live.startswith(c["commit"]) or c["commit"].startswith(live)) and at(c)]
    if not live_passed:
        return checks
    newest = max(live_passed)
    return [c for c in checks
            if not (c["state"].split(": ")[0] == "red" and at(c) and at(c) < newest)]


def build_line(p) -> str:
    """The board's build line: the tasks that are not done, the newest done ones, live / main / not deployed, the
    daemon code behind and a mail that was not sent. What ended long ago is left out first (ended_dropped)."""
    data = build_state(p, stamps=True)
    if data is None:
        return "build: no runner state yet"
    data["tasks"], data["checks"] = ended_dropped(data["tasks"], data["checks"])
    data["checks"] = superseded_dropped(data["checks"], data.get("live") or "")
    tasks = sorted(data["tasks"], key=lambda t: (t["since"], t["id"]))
    done = [t for t in tasks if t["state"] == "done"]
    shown = [t for t in tasks if t["state"] != "done" or t in done[-DONE_SHOWN:]]
    parts = []
    if data["queue"]:
        parts.append("queue held" if data["queue"] == "held" else "queue held: %s" % data["queue"])
    for t in shown:
        if t["state"] == "done":
            parts.append("%s done %s" % (t["id"], t["time"] or "unknown"))
        elif t["state"] == "running":
            parts.append("%s running since %s" % (t["id"], t["time"] or "unknown"))
        else:
            parts.append("%s %s" % (t["id"], t["state"]))
    if len(done) > DONE_SHOWN:
        parts.append("%d more done" % (len(done) - DONE_SHOWN))
    for c in data["checks"][-CHECKS_SHOWN:]:
        if c["state"] == "running":
            parts.append("check %s running since %s" % (c["id"], c["time"] or "unknown"))
        else:
            parts.append("check %s %s" % (c["id"], c["state"]))
    line = "build: " + (", ".join(parts) or "no task yet")
    nd = data["not_deployed"]
    line += "; live %s, main %s, %s not deployed" % (data["live"], data["main"], "unknown" if nd is None else nd)
    if data["behind"]:
        line += "; daemon code behind: %s" % ", ".join(data["behind"])
    unsent = [t["id"] for t in tasks if t["mail_not_sent"]]
    if unsent:
        line += "; mail not sent: %s" % " ".join(unsent)
    if data["nudged"]:
        line += "; nudged: %s" % ", ".join("%s %s %s" % (n["id"], n["state"], n["time"]) for n in data["nudged"])
    if data["failed"]:
        line += "; no runner watched: %s" % ", ".join(
            "%s failed %s (%s)" % (f["unit"], f["time"], f["result"]) for f in data["failed"][-DONE_SHOWN:])
    return line


# --------------------------------------------------------------------------- the recheck line (fact-check F6)

RECHECK_TSV_MAX = 64 << 10
RECHECK_TIERS = ("read", "write")                         # awb.tcp.recheck.TIERS
RECHECK_INVENTORY = ("equal", "differs", "unknown")       # awb.tcp.recheck: the inventory cell; none shows nothing
RECHECK_EXITS = ("0", "2", "4")                           # awb.tcp.recheck: EXIT_OK, EXIT_STOPPED, EXIT_LEFT
_DATE = re.compile(r"\d{4}-\d{2}-\d{2}")
_COUNT = re.compile(r"[0-9]{1,5}")


def recheck_tsv(p) -> Path:
    return p.shared / "recheck" / "state.tsv"


def recheck_runs(p) -> list[dict] | None:
    """The lines of <shared>/recheck/state.tsv (date, tier, confirmed, refuted, undecided, for the owner, exit,
    inventory) as dicts, oldest first; None without a readable file. A line whose date, tier or counts do not match
    is skipped; an exit or an inventory cell outside the vocabulary is dropped."""
    text = _read_small(recheck_tsv(p), RECHECK_TSV_MAX)
    if text is None:
        return None
    out = []
    for row in text.splitlines():
        cells = row.split("\t")
        if len(cells) != 8:
            continue
        day, tier, conf, ref, und, owner, code, inv = cells
        if not _DATE.fullmatch(day) or tier not in RECHECK_TIERS or not all(
                _COUNT.fullmatch(c) for c in (conf, ref, und, owner)):
            continue
        out.append({"date": day, "tier": tier, "confirmed": int(conf), "refuted": int(ref), "undecided": int(und),
                    "owner": int(owner), "exit": code if code in RECHECK_EXITS else "",
                    "inventory": inv if inv in RECHECK_INVENTORY else ""})
    return out


def recheck_queue(p) -> tuple[str, int] | None:
    """(date, entries for the owner) of the newest line of <shared>/recheck/queue.tsv (date, tier, for the owner),
    written by `awb kb recheck-run --dry-run`; None without a readable line."""
    text = _read_small(p.shared / "recheck" / "queue.tsv", RECHECK_TSV_MAX)
    best = None
    for row in (text or "").splitlines():
        cells = row.split("\t")
        if len(cells) == 3 and _DATE.fullmatch(cells[0]) and cells[1] in RECHECK_TIERS and _COUNT.fullmatch(cells[2]):
            if best is None or cells[0] >= best[0]:
                best = (cells[0], int(cells[2]))
    return best


def recheck_line(p) -> str:
    """The board's recheck line: the newest run of each tier with its counts, the inventory of a write run and the
    entries for the owner of the newest run: "recheck: read 2026-10-18 12 confirmed, 1 refuted, 3 undecided; write
    2026-11-02 4 confirmed, inventory equal; 9 for the owner". When a dry run of the queue (`recheck_queue`) is newer
    than the newest run, its count stands with its date: "6 for the owner, queue of 2026-12-10". Counts and fixed
    words only."""
    runs = recheck_runs(p)
    if not runs:
        return "recheck: no run yet"
    newest = {r["tier"]: r for r in sorted(runs, key=lambda r: r["date"])}
    parts = []
    for tier in RECHECK_TIERS:
        r = newest.get(tier)
        if r is None:
            continue
        counts = ["%d %s" % (r[v], v) for v in ("confirmed", "refuted", "undecided") if r[v]]
        text = "%s %s %s" % (tier, r["date"], ", ".join(counts) or "nothing checked")
        if tier == "write" and r["inventory"]:
            text += ", inventory %s" % r["inventory"]
        if r["exit"] and r["exit"] != "0":
            text += ", exit %s" % r["exit"]
        parts.append(text)
    last = max(newest.values(), key=lambda r: r["date"])
    queue = recheck_queue(p)
    if queue is not None and queue[0] > last["date"]:
        parts.append("%d for the owner, queue of %s" % (queue[1], queue[0]))
    else:
        parts.append("%d for the owner" % last["owner"])
    return "recheck: " + "; ".join(parts)


# --------------------------------------------------------------------------- the platform section (B-042)

PLATFORM_TSV_MAX = 256 << 10
PLATFORM_TYPES = ("incident", "maintenance", "info")
PLATFORM_STATUSES = ("analysing", "fixing", "impact changed", "observing", "resolved", "reopened", "changed",
                     "planned", "in progress", "modified", "completed", "cancelled")
PLATFORM_CLOSED = ("resolved", "completed")               # an incident with one of these is no longer open
PLATFORM_CALLED_OFF = PLATFORM_CLOSED + ("cancelled",)    # a planned event with one of these is not planned any more
PLATFORM_REGIONS = ("EU-DE", "EU-NL", "EU-CH2", "Global")
PLATFORM_FAILS = ("timeout", "http", "json")              # awb.tcp.platformstatus: the reason of a failed pull
PLATFORM_STALE = dt.timedelta(hours=2)
PLATFORM_TITLE_MAX = 100
_ISO_Z = re.compile(r"\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}Z")
_EVENT_ID = re.compile(r"[0-9]{1,9}")


def platform_tsv(p) -> Path:
    return p.shared / "platform-status" / "state.tsv"


def platform_time(text: str) -> dt.datetime | None:
    """A cell of the form 2026-11-07T10:00:00Z as a time, else None."""
    if not _ISO_Z.fullmatch(text):
        return None
    try:
        return dt.datetime.strptime(text, "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=dt.timezone.utc)
    except ValueError:
        return None


def platform_title(text: str) -> str:
    """The title cut to 100 characters when it is only printable characters without | or a tab, else empty."""
    text = text[:PLATFORM_TITLE_MAX]
    return text if text.isprintable() and "|" not in text and "\t" not in text else ""


def platform_row(cells: list[str]) -> dict | None:
    """The cells type, status, impact, start, end, regions, title and id of one event, each matched against its form:
    a row with a cell of type, status, impact, start, end or id outside its form is dropped (None); a region outside
    the list leaves the list and a title outside its form leaves the cell empty, so the event itself stays. This is
    the one rule of the writer (awb/tcp/platformstatus.py) and of the reader."""
    if len(cells) != 8:
        return None
    kind, status, impact, start, end, regions, title, event = cells
    if (kind not in PLATFORM_TYPES or status not in PLATFORM_STATUSES or impact not in ("0", "1", "2", "3")
            or not _EVENT_ID.fullmatch(event)):
        return None
    begin, finish = platform_time(start), platform_time(end) if end else None
    if begin is None or (end and finish is None):
        return None
    wanted = [r for r in regions.split(",") if r in PLATFORM_REGIONS]
    return {"type": kind, "status": status, "impact": int(impact), "start": start, "end": end or None,
            "regions": [r for r in PLATFORM_REGIONS if r in wanted], "title": platform_title(title),
            "id": int(event)}


def platform_cells(row: dict) -> list[str]:
    """The cells of a row as the file holds them, the inverse of platform_row."""
    return [row["type"], row["status"], str(row["impact"]), row["start"], row["end"] or "",
            ",".join(row["regions"]), row["title"], str(row["id"])]


def platform_state(p) -> dict | None:
    """state.tsv of the platform status as {"attempted", "result", "pulled", "rows"}: the time of the last pull, ok
    or its reason, the time of the last good pull and the rows that match their forms. The header row is `pull`
    with the time, the result and the time of the last good pull (a header of three cells holds no last good time
    unless the result is ok). None without a readable file or a header that matches."""
    text = _read_small(platform_tsv(p), PLATFORM_TSV_MAX)
    if text is None:
        return None
    out = {"attempted": None, "result": "", "pulled": None, "rows": []}
    for line in text.splitlines():
        cells = line.split("\t")
        if cells[0] == "pull" and len(cells) in (3, 4) and out["attempted"] is None:
            when_, result = cells[1], cells[2]
            good = cells[3] if len(cells) == 4 else (when_ if result == "ok" else "")
            if platform_time(when_) is None or result not in ("ok",) + PLATFORM_FAILS or (
                    good and platform_time(good) is None) or (result == "ok" and good != when_):
                return None
            out.update(attempted=when_, result=result, pulled=good or None)
        elif cells[0] == "event":
            row = platform_row(cells[1:])
            if row is not None:
                out["rows"].append(row)
    return out if out["attempted"] else None


def platform_data(p, now: dt.datetime | None = None) -> dict:
    """What the board shows of the platform: `events`, the open incidents (impact, then start) and then the planned
    events and maintenances in progress (by start), `pulled` (the last good pull or None), `attempted`, `result` and
    `stale` (the last good pull is older than 2 hours or there is none). The rows come from state.tsv and are
    matched again here; "open" is judged at this time, not at the time of the pull."""
    now = now or dt.datetime.now(dt.timezone.utc)
    state = platform_state(p)
    if state is None:
        return {"events": [], "pulled": None, "attempted": None, "result": "none", "stale": True}
    incidents, planned = [], []
    for r in state["rows"]:
        end = platform_time(r["end"]) if r["end"] else None
        if r["type"] == "incident":
            if r["status"] not in PLATFORM_CLOSED and (end is None or end > now):
                incidents.append(r)
        elif r["status"] not in PLATFORM_CALLED_OFF and (end > now if end else platform_time(r["start"]) > now):
            planned.append(r)
    incidents.sort(key=lambda r: (-r["impact"], r["start"], r["id"]))
    planned.sort(key=lambda r: (r["start"], r["id"]))
    good = platform_time(state["pulled"]) if state["pulled"] else None
    return {"events": incidents + planned, "pulled": state["pulled"], "attempted": state["attempted"],
            "result": state["result"], "stale": good is None or now - good > PLATFORM_STALE}


def _platform_regions(r: dict) -> str:
    return ", ".join(r["regions"]) or "no region"


def platform_lines(platform: dict) -> list[str]:
    """The section of the board as lines: the open incidents (impact, regions, since, title) or "no open incident",
    the planned maintenances by start and the line of the pull."""
    events = platform["events"]
    out = []
    incidents = [r for r in events if r["type"] == "incident"]
    for r in incidents:
        out.append("incident, impact %d, %s, since %s: %s" % (
            r["impact"], _platform_regions(r), when(r["start"].replace("Z", "+00:00")), r["title"] or "no title"))
    if not incidents:
        out.append("no open incident")
    for r in events:
        if r["type"] != "incident":
            out.append("%s %s, impact %d, %s, starts %s: %s" % (
                r["type"], r["status"], r["impact"], _platform_regions(r), when(r["start"].replace("Z", "+00:00")),
                r["title"] or "no title"))
    out.append(platform_pull_line(platform))
    return out


def platform_pull_line(platform: dict) -> str:
    """"status of <time of pull>", "status not pulled since <time>" when the last good pull is older than 2 hours,
    and "status not pulled yet" without one; a failed last pull adds its one-word reason."""
    def at(text):
        return when(text.replace("Z", "+00:00"))
    if platform["pulled"] is None:
        line = "status not pulled yet"
    elif platform["stale"]:
        line = "status not pulled since %s" % at(platform["pulled"])
    else:
        line = "status of %s" % at(platform["pulled"])
    if platform["result"] in PLATFORM_FAILS:
        line += " (the pull of %s failed: %s)" % (at(platform["attempted"]), platform["result"])
    return line


def locked(p) -> str | None:
    """"locked since <time>" while the vault daemon says it is locked, else None (also without a daemon)."""
    from awb import vault

    try:
        state = vault.ping_state(p.check_socket)
    except (vault.VaultError, OSError):
        return None
    return vault.locked_line(state["since"]) if state["state"] == "locked" else None


def main(argv: list[str] | None = None) -> int:
    from awb import config
    from awb.cli import SafeParser
    from awb.tcp.web import projects_api

    ap = SafeParser(prog="awb board", description="The status of every active project for management.")
    sub = ap.add_subparsers(dest="command")
    w = sub.add_parser("write", help="write the board as Markdown and HTML")
    w.add_argument("--out", default=str(DEFAULT_OUT), help="the folder for the two files")
    sub.add_parser("show", help="print the board as Markdown")
    try:
        args = ap.parse_args(argv)
    except SystemExit as exc:
        return 0 if exc.code in (0, None) else 2
    if args.command not in ("write", "show"):
        ap.print_usage(sys.stderr)
        return 2
    p = config.paths()
    line = locked(p)
    if line:
        print(line, flush=True)
    try:
        board = projects_api.board(p)
    except projects_api.Unavailable as err:
        print("awb board: %s" % err, file=sys.stderr)
        return 1
    board["host"] = host_line()
    board["wipe"] = wipe_line(p)
    board["build"] = build_line(p)
    board["recheck"] = recheck_line(p)
    board["packages"] = packages_line(p)
    board["imports"] = imports_line(p)
    board["imports_held"] = imports_held_line(p)
    from awb import ownerwaits

    board["waits"] = ownerwaits.read_summary(p)
    if args.command == "show":
        from awb import hooks

        print(markdown(board, steps=True), end="")
        print("\n%s" % hooks.refused_line(p))
        return 0
    try:
        md, page_path = write(board, Path(args.out).expanduser())
    except OSError as err:
        # a folder that cannot be made (a file of that name, a tree this user may not write) ended in a traceback
        from awb import oserr

        print("awb board: the board cannot be written to the folder given with --out: %s" % oserr.line(err),
              file=sys.stderr)
        return 2
    s = board["summary"]
    print("awb board: %d active project(s), %d current, %d lagging, %d without a status line%s" % (
        s["projects"], s["current"], s["lagging"], s["without_status"],
        ", %d parked" % len(board["parked"]) if board.get("parked") else ""))
    print(md)
    print(page_path)
    return 0


if __name__ == "__main__":
    sys.exit(main())
