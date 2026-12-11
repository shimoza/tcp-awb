"""The period report for the owner: every project with activity in a period, in three blocks.

    awb report --period [--from D] [--to D] [--format md|html] [--steps] [--reveal [--out PATH] [--replace]]

What counts as activity of a project: its ledger entries, the commits of its repository and the changes of its
STATE.md (the commits that touch it and the time the file was last written), each on a date inside the period.
A project with none of them in the period is left out. A project code the ledger names but the project register
does not know is listed with the kind and state "-".

Each project goes into one block by the rules of `BLOCKS` and `block_of`, the one place they live; the report
prints them at its end. Per project: code, customer code, kind and state, first and last activity, the goal line
of SCOPE.md, the ledger kinds and technologies with counts, the files of deliverables/ by type, whether a test
tenant was used (rows of RESOURCES.md and calls of the key service's log, counts only) and the Status line of
STATE.md, then its work: one line per ledger entry (date, kind, done), the smaller steps of one day folded into one
line "N smaller steps" under the block entries of that day (`ledger.fold`, dev ask 2026-12-11-tcp-bqxi-13) unless
`--steps`. Above the blocks a summary: projects per block and per kind, ledger entries per kind and per technology.

Requests (`awb ledger request`, a side task done inside a project session) come after the three blocks in a block of
their own, one line per request: date, start and end in German time with the minutes, kind, technologies, the project
session it was done inside and the plain description. Below them the counts and minutes per technology and per
session. A request has no project of its own, so it never counts as activity of the project it was done inside.

The goal and the status are his texts and are shown as written: no name, data or secret check inside (DMZ 4).

Codes only by default. `--reveal` replaces each code by its registered name (`awb.reveal`). It is refused for the
work user and inside an assistant session, like `awb reveal`, and its output goes either to his own terminal or to
`--out PATH` (mode 600), never to a pipe and never to a place a session or the commit gate cannot see as such: the
shared side, the knowledge base, a registered project or any folder of a git working copy such as the repository.
"""
from __future__ import annotations

import html
import os
import re
import sys
from collections import Counter
from dataclasses import dataclass, field
from datetime import date, timedelta
from pathlib import Path

from awb import codes, config, ledger, projects
from awb.projectfacts import git_dates as _git_dates, mtime_date as _mtime_date, status_of

RECENT_DAYS = 30
"""The last days of the period that decide between active and finished customer work."""

BLOCKS = (
    (1, "Active customer work",
     "a customer code, state active and activity in the last %d days of the period" % RECENT_DAYS),
    (2, "Finished customer work",
     "a customer code, closed (or not active) or no activity in the last %d days of the period" % RECENT_DAYS),
    (3, "Technical questions", "kind query (or a kind that became query), or no customer"),
)
"""The three blocks: number, title and rule. `block_of` applies the rules in the order 3, 1, 2."""

UNKNOWN = "-"
OUT_HELP = ("where the named report goes, mode 600: a file of your own outside every git working copy (not under "
            "~/tcp-awb), outside the shared side, the knowledge base and the projects, for example "
            "~/reports/period-2026-H1.md; without --out it prints to your terminal only, never to a pipe")


def block_of(kind: str, customer: str, state: str, last: date, end: date) -> int:
    """The block of one project: the rules of BLOCKS, in one place."""
    if projects.LEGACY_KINDS.get(kind, kind) == "query" or customer in ("", projects.NO_CUSTOMER, UNKNOWN):
        return 3
    if state == "active" and last >= end - timedelta(days=RECENT_DAYS - 1):
        return 1
    return 2


class PeriodError(Exception):
    """The report cannot be made. The message carries codes, counts and reasons, never a text or a name."""


@dataclass
class Item:
    code: str
    customer: str = projects.NO_CUSTOMER
    kind: str = UNKNOWN
    state: str = UNKNOWN
    first: date | None = None
    last: date | None = None
    goal: str = ""
    status: str = ""
    sources: Counter = field(default_factory=Counter)        # ledger, commits, STATE.md -> dates in the period
    ledger_kinds: Counter = field(default_factory=Counter)
    tech: Counter = field(default_factory=Counter)
    deliverables: Counter = field(default_factory=Counter)
    resources: int = 0
    calls: int | None = 0                                    # None: the call log cannot be read here
    work: list = field(default_factory=list)                 # the ledger entries of the project, oldest first
    block: int = 3


# --------------------------------------------------------------------------- what a project folder holds


def deliverable_types(folder: Path) -> Counter:
    """Files under deliverables/ by type (the suffix, "none" without one); hidden files and links are skipped."""
    out: Counter = Counter()
    root = folder / "deliverables"
    if root.is_symlink() or not root.is_dir():
        return out
    for dirpath, dirnames, filenames in os.walk(root):
        dirnames[:] = [d for d in dirnames if not d.startswith(".") and not os.path.islink(os.path.join(dirpath, d))]
        for name in filenames:
            if name.startswith(".") or os.path.islink(os.path.join(dirpath, name)):
                continue
            suffix = Path(name).suffix.lower().lstrip(".")
            out[suffix if re.fullmatch(r"[a-z0-9]{1,8}", suffix) else "none"] += 1
    return out


def resource_rows(folder: Path) -> int:
    """Data rows of the table in RESOURCES.md, whatever their state."""
    try:
        text = (folder / "RESOURCES.md").read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError):
        return 0
    rows, head = 0, False
    for line in text.splitlines():
        if not line.strip().startswith("|"):
            continue
        cells = [c.strip() for c in line.strip().strip("|").split("|")]
        if not head:
            head = True
            continue
        if all(set(c) <= set("-: ") for c in cells):
            continue
        rows += 1
    return rows


def call_counts(p: config.Paths, start: date | None, end: date) -> dict[str, int] | None:
    """Calls of the key service per project code in the period, from `<vault>/log/cloud-YYYY-MM.tsv`. None when the
    log folder cannot be read here (the work user of a sealed host); an empty dict when there is no log."""
    folder = p.vault / "log"
    try:
        names = sorted(n for n in os.listdir(folder) if re.fullmatch(r"cloud-[0-9]{4}-[0-9]{2}\.tsv", n))
    except FileNotFoundError:
        return {}
    except OSError:
        return None
    out: Counter = Counter()
    for name in names:
        month = name[len("cloud-"):-len(".tsv")]
        if (start and month < start.isoformat()[:7]) or month > end.isoformat()[:7]:
            continue
        try:
            text = (folder / name).read_text(encoding="utf-8", errors="replace")
        except OSError:
            return None
        for line in text.splitlines():
            cells = line.split("\t")
            if len(cells) < 9 or not codes.is_project_code(cells[8]):
                continue
            try:
                day = date.fromisoformat(cells[0][:10])
            except ValueError:
                continue
            if (start is None or day >= start) and day <= end:
                out[cells[8]] += 1
    return dict(out)


# --------------------------------------------------------------------------- gathering


def _inside(day: date | None, start: date | None, end: date) -> bool:
    return day is not None and (start is None or day >= start) and day <= end


def gather(p: config.Paths, start: date | None, end: date) -> tuple[list[Item], list[ledger.Entry]]:
    """Every project with activity in the period, with its block, and the ledger entries of the period."""
    entries = ledger.load(p, start, end)
    rows = {r.code: r for r in projects.load(p)}
    calls = call_counts(p, start, end)
    items: dict[str, Item] = {}
    dates: dict[str, list[date]] = {}

    def item(code: str) -> Item:
        if code not in items:
            items[code] = Item(code)
            dates[code] = []
        return items[code]

    for e in entries:
        if not codes.is_project_code(e.project):
            continue
        it = item(e.project)
        d = date.fromisoformat(e.date)
        dates[e.project].append(d)
        it.sources["ledger"] += 1
        it.work.append(e)
        it.ledger_kinds[e.kind] += 1
        it.tech.update(e.tags)
        if e.customer != ledger.NONE and e.project not in rows:
            it.customer = e.customer
    for code, row in rows.items():
        folder = Path(row.path)
        usable = folder.is_dir() and not folder.is_symlink()
        found = []
        if usable:
            commits = [d for d in _git_dates(folder) if _inside(d, start, end)]
            state = [d for d in _git_dates(folder, "STATE.md") if _inside(d, start, end)]
            written = _mtime_date(folder / "STATE.md")
            if _inside(written, start, end) and written not in state:
                state.append(written)
            found = commits + state
            if commits or state or code in items:
                it = item(code)
                it.sources["commits"] += len(commits)
                it.sources["STATE.md"] += len(state)
        if code not in items:
            continue
        it = items[code]
        dates[code] += found
        it.customer, it.kind, it.state = row.customer, row.kind, row.state
        if usable:
            it.goal = projects.goal_of(folder)
            it.status = status_of(folder)
            it.deliverables = deliverable_types(folder)
            it.resources = resource_rows(folder)
    for code, it in items.items():
        it.first, it.last = min(dates[code]), max(dates[code])
        it.calls = None if calls is None else calls.get(code, 0)
        it.block = block_of(it.kind, it.customer, it.state, it.last, end)
    ordered = sorted(items.values(), key=lambda it: (it.block, -it.last.toordinal(), it.code))
    return ordered, entries


# --------------------------------------------------------------------------- rendering


def _counts(c: Counter) -> str:
    items = sorted(((k, n) for k, n in c.items() if n), key=lambda kv: (-kv[1], kv[0]))
    return ", ".join("%s %d" % kv for kv in items) if items else "none"


def _tenant(it: Item) -> str:
    calls = "call log not readable here" if it.calls is None else "%d key service calls" % it.calls
    used = it.resources > 0 or bool(it.calls)
    return "%s (RESOURCES.md %d rows, %s)" % ("yes" if used else "no", it.resources, calls)


def _period_text(start: date | None, end: date, items: list[Item]) -> str:
    if start:
        return "%s to %s" % (start.isoformat(), end.isoformat())
    first = min((it.first for it in items), default=None)
    return "up to %s%s" % (end.isoformat(), " (first activity %s)" % first.isoformat() if first else "")


def _fields(it: Item) -> list[tuple[str, str]]:
    return [
        ("customer", it.customer),
        ("kind", "%s, state %s" % (it.kind, it.state)),
        ("activity", "%s to %s (%s)" % (it.first.isoformat(), it.last.isoformat(), _counts(it.sources))),
        ("goal", it.goal or "none"),
        ("ledger kinds", _counts(it.ledger_kinds)),
        ("technologies", _counts(it.tech)),
        ("deliverables", _counts(it.deliverables)),
        ("test tenant", _tenant(it)),
        ("status", it.status or "none"),
    ]


def work_lines(it: Item, steps: bool = False) -> list[str]:
    """The work of a project: one line per ledger entry, oldest first; smaller steps folded unless `steps`."""
    rows = it.work if steps else ledger.fold(it.work)
    return ["%s %s: %s" % (e.date, e.kind, e.done) if not e.folded else "%s %s (%s)" % (e.date, e.done, e.kind)
            for e in rows]


def _tally(rows: list[tuple[str, int]]) -> str:
    count: Counter = Counter()
    minutes: Counter = Counter()
    for key, m in rows:
        count[key] += 1
        minutes[key] += m
    keys = sorted(count, key=lambda k: (k == ledger.NONE, -minutes[k], k))
    return ", ".join("%s %d (%d min)" % (k, count[k], minutes[k]) for k in keys) if keys else "none"


def request_lines(entries: list[ledger.Entry]) -> tuple[list[str], list[tuple[str, str]]]:
    """The request block: one line per request (oldest first) and the counts per technology and per project it was
    done inside."""
    reqs = ledger.requests_of(entries)
    lines = ["%s %s (%d min), %s, %s, inside %s: %s" % (
        e.date, ledger.span_text(e), e.minutes, e.kind, "/".join(e.tags) or "no technology", e.inside, e.done)
        for e in reqs]
    counts = [("by technology", _tally([(t, e.minutes) for e in reqs for t in (e.tags or [ledger.NONE])])),
              ("by session done inside", _tally([(e.inside, e.minutes) for e in reqs]))]
    return lines, counts


REQUESTS_TITLE = "Requests"
REQUESTS_RULE = ("Requests: side tasks done inside a project session (awb ledger request), each its own item; they "
                 "are not counted as work of the project they were done inside.")


def _summary(items: list[Item], entries: list[ledger.Entry]) -> list[tuple[str, str]]:
    per_block = Counter({n: 0 for n, _, _ in BLOCKS})
    per_block.update(it.block for it in items)
    tech: Counter = Counter()
    for e in entries:
        tech.update(e.tags)
    return [
        ("projects", "%d (%s)" % (len(items), ", ".join("block %d: %d" % (n, per_block[n]) for n, _, _ in BLOCKS))),
        ("projects by kind", _counts(Counter(it.kind for it in items))),
        ("ledger entries", "%d, by kind: %s" % (len(entries), _counts(Counter(e.kind for e in entries)))),
        ("ledger entries by technology", _counts(tech)),
        ("requests", "%d, %d min" % (len(ledger.requests_of(entries)),
                                     sum(e.minutes for e in ledger.requests_of(entries)))),
    ]


def render(items: list[Item], entries: list[ledger.Entry], start: date | None, end: date, fmt: str = "md",
           written: date | None = None, steps: bool = False) -> str:
    """The report as Markdown or as a small HTML page. Codes only."""
    if fmt not in ledger.FORMATS:
        raise PeriodError("format must be md or html")
    title = "Period report %s" % _period_text(start, end, items)
    intro = "Written %s from the ledger, the project register and the project folders. Codes only." % (
        (written or ledger.today()).isoformat())
    summary = _summary(items, entries)
    blocks = [(n, name, [it for it in items if it.block == n]) for n, name, _ in BLOCKS]
    rules = ["%d %s: %s." % (n, name, rule) for n, name, rule in BLOCKS]
    rules.append("Activity: ledger entries, commits of the project's repository and changes of its STATE.md in the "
                 "period. The rules are applied in the order 3, 1, 2.")
    rules.append(REQUESTS_RULE)
    if not steps:
        rules.append(ledger.FOLD_RULE)
    work = {it.code: work_lines(it, steps) for it in items}
    req_lines, req_counts = request_lines(entries)
    if fmt == "html":
        return _render_html(title, intro, summary, blocks, rules, req_lines, req_counts, work)
    out = ["# %s" % title, "", intro, "", "## Summary", ""]
    out += ["- %s: %s" % kv for kv in summary]
    out.append("")
    for n, name, its in blocks:
        out += ["## %d %s (%d)" % (n, name, len(its)), ""]
        if not its:
            out += ["none", ""]
        for it in its:
            out += ["### %s" % it.code, ""]
            out += ["- %s: %s" % kv for kv in _fields(it)]
            if work[it.code]:
                out.append("- work:")
                out += ["  - %s" % line for line in work[it.code]]
            out.append("")
    out += ["## %s (%d)" % (REQUESTS_TITLE, len(req_lines)), ""]
    out += ["- %s" % line for line in req_lines] or ["none"]
    out.append("")
    if req_lines:
        out += ["- %s: %s" % kv for kv in req_counts]
        out.append("")
    out += ["## Block rules", ""]
    out += ["- %s" % r for r in rules]
    return "\n".join(_plain_md(line) for line in out) + "\n"


def _plain_md(line: str) -> str:
    """`ledger.plain` on a line, the indent of a nested list item kept."""
    if line.startswith("  - "):
        return "  - " + ledger.plain(line[4:])
    return ledger.plain(line) if line else line


def _render_html(title, intro, summary, blocks, rules, req_lines=(), req_counts=(), work=None) -> str:
    esc = lambda s: html.escape(ledger.plain(s))  # noqa: E731
    out = ["<!DOCTYPE html>", '<html lang="en">', "<head>", '<meta charset="utf-8">',
           "<title>%s</title>" % esc(title), "<style>%s</style>" % ledger._STYLE, "</head>", "<body>",
           "<h1>%s</h1>" % esc(title), "<p>%s</p>" % esc(intro), "<h2>Summary</h2>", "<table><tbody>"]
    out += ["<tr><th>%s</th><td>%s</td></tr>" % (esc(k), esc(v)) for k, v in summary]
    out.append("</tbody></table>")
    for n, name, its in blocks:
        out.append("<h2>%d %s (%d)</h2>" % (n, esc(name), len(its)))
        if not its:
            out.append("<p>none</p>")
        for it in its:
            out += ["<h3>%s</h3>" % esc(it.code), "<table><tbody>"]
            out += ["<tr><th>%s</th><td>%s</td></tr>" % (esc(k), esc(v)) for k, v in _fields(it)]
            lines = (work or {}).get(it.code) or []
            if lines:
                out.append("<tr><th>work</th><td><ul>%s</ul></td></tr>" % "".join("<li>%s</li>" % esc(x)
                                                                                for x in lines))
            out.append("</tbody></table>")
    out.append("<h2>%s (%d)</h2>" % (REQUESTS_TITLE, len(req_lines)))
    if not req_lines:
        out.append("<p>none</p>")
    else:
        out += ["<ul>"] + ["<li>%s</li>" % esc(line) for line in req_lines] + ["</ul>", "<table><tbody>"]
        out += ["<tr><th>%s</th><td>%s</td></tr>" % (esc(k), esc(v)) for k, v in req_counts]
        out.append("</tbody></table>")
    out += ["<h2>Block rules</h2>", "<ul>"] + ["<li>%s</li>" % esc(r) for r in rules] + ["</ul>", "</body>", "</html>"]
    return "\n".join(out) + "\n"


def report(start=None, end=None, fmt: str = "md", p: config.Paths | None = None, steps: bool = False) -> str:
    """Gather and render, the texts as written."""
    p = p or config.paths()
    start = ledger.parse_date(start) if start is not None else None
    end = ledger.parse_date(end) if end is not None else ledger.today()
    if start is not None and start > end:
        raise PeriodError("--from is after --to")
    items, entries = gather(p, start, end)
    return render(items, entries, start, end, fmt, steps=steps)


# --------------------------------------------------------------------------- names back, owner side only


def reveal_report(text: str, p: config.Paths, fmt: str) -> tuple[str, int]:
    """Every registered code of `text` replaced by its display form (HTML-escaped in an HTML page)."""
    from awb import register, reveal

    forms, _ = reveal.display_forms(register.load(p.register))
    n = 0

    def one(m) -> str:
        nonlocal n
        form = forms.get(m.group(0))
        if form is None:
            return m.group(0)
        n += 1
        return html.escape(form) if fmt == "html" else form

    return codes.PLACEHOLDER_RE.sub(one, text), n


def owner_only() -> None:
    from awb import vault

    if config.is_work_user():
        raise PeriodError("--reveal is for the owner, in your own shell")
    if vault.in_assistant_session():
        raise PeriodError("--reveal never runs inside an assistant session; run it in your own terminal")


def _in_git_tree(path: Path) -> bool:
    return any((d / ".git").exists() for d in path.parents)


def check_out(out: Path, p: config.Paths) -> Path:
    """The real path of `out`, refused where a session reads or inside a git working copy."""
    from awb import reveal

    real = Path(os.path.realpath(out))
    places = reveal.session_places(p) + [Path(os.path.realpath(projects.REPO))]
    if any(real == place or reveal._inside(real, place) for place in places) or _in_git_tree(real):
        raise PeriodError("the named report must not go into the shared side, the knowledge base, a project or a "
                          "git working copy such as the repository")
    return real


def write_out(text: str, out: Path, replace: bool) -> None:
    flags = os.O_WRONLY | os.O_CREAT | os.O_NOFOLLOW | (os.O_TRUNC if replace else os.O_EXCL)
    try:
        fd = os.open(out, flags, 0o600)
    except FileExistsError:
        raise PeriodError("the output file exists; give --replace to overwrite it") from None
    with os.fdopen(fd, "w", encoding="utf-8") as fh:
        fh.write(text)
    os.chmod(out, 0o600)


# --------------------------------------------------------------------------- command line


def main(argv: list[str]) -> int:
    """`awb report --period ...`. Exit 0 written, 1 a text refused, 2 refused or an error."""
    from awb import register
    from awb.cli import SafeParser

    prog = "awb report --period"
    ap = SafeParser(prog="awb report", description="The period report: every project with activity in the period "
                    "in three blocks (active customer work, finished customer work, technical questions). Codes "
                    "only unless --reveal.")
    ap.add_argument("--period", action="store_true", required=True)
    ap.add_argument("--from", dest="start", type=ledger.iso_date, default=None, metavar="D",
                    help="first date (ISO); default the first activity")
    ap.add_argument("--to", dest="end", type=ledger.iso_date, default=None, metavar="D",
                    help="last date (ISO); default today")
    ap.add_argument("--format", dest="fmt", choices=ledger.FORMATS, default="md")
    ap.add_argument("--steps", action="store_true",
                    help="list every smaller step of a project instead of one line per project and day")
    ap.add_argument("--reveal", action="store_true",
                    help="put the registered names back: the owner only, in his own terminal, never inside an "
                         "assistant session; to the terminal or to --out")
    ap.add_argument("--out", type=Path, default=None, metavar="PATH", help=OUT_HELP)
    ap.add_argument("--replace", action="store_true", help="overwrite an existing --out file")
    try:
        args = ap.parse_args(argv)
    except SystemExit as exc:
        return ledger._exit_code(exc)
    try:
        if (args.out or args.replace) and not args.reveal:
            raise PeriodError("--out and --replace go with --reveal; the codes-only report prints to standard output")
        p = config.paths()
        out = None
        if args.reveal:
            owner_only()
            if args.out is not None:
                out = check_out(args.out, p)
            elif not sys.stdout.isatty():
                raise PeriodError("--reveal prints to a terminal only, never to a pipe or a file; give --out PATH")
        text = report(args.start, args.end, args.fmt, p, steps=args.steps)
        if args.reveal:
            text, n = reveal_report(text, p, args.fmt)
            if out is not None:
                write_out(text, out, args.replace)
                print("%s: %d codes replaced; written to %s (mode 600)" % (prog, n, out))
            else:
                sys.stdout.write(text)
        else:
            sys.stdout.write(text)
    except (PeriodError, ledger.LedgerError, projects.ProjectError, register.RegisterError, OSError) as err:
        return ledger._fail(prog, err)
    return ledger.EXIT_OK
