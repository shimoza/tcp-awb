"""The dry run of failed imports: does an intake fix hold on the real originals, without the owner (2026-12-09).

    awb import --dry-failed [CODE] [--since YYYY-MM-DD] [--file F-XXXX ...]
    awb import --dry-failed --want [RELEASE]
    awb import dry-report [CODE]

tcp-7c7b needed redo after redo between 2026-12-03 and 2026-12-09, and each one showed the next symptom: the owner
was the test loop of every intake fix. The dry run takes his place. It runs on the owner side only (his own terminal,
the timer awb-import-auto), never for the work user and never inside an assistant session.

It finds every file whose newest row of the intake log (awb/importfail.py) has no copy: the copy is `no` or
`withheld`, or the state is failed or unreadable; a file that holds no text by its nature (`NOTHING_STATES`) is left
out. Rows older than SKIP_DAYS days are left out unless `--since` reaches back to them or `--file` names the file.
A file named with `--file` is tried even when it imported well (2026-12-10, tcp-x7k2: a file with wrong replacements
has no failure row): its row is built from its import record, the newest intake log row with a copy (the private
report of the import for a file older than the log), when its original lies in the vault and it belongs to the
project (the customer without a code); the report says `imported` as its state of then.
For each import stamp it runs the intake of now on the originals of these files in the vault, as `--redo STAMP`
would: the same extraction, detection, wipe and final check, in wipe mode. Nothing is written to the outbox, to
input/ of the lab bucket, to the intake log or to the vault, no file is marked and nothing is learned: the originals
are opened into a private temporary folder of the vault (`<vault>/tmp/dry-*`, mode 700), the copies go to a
temporary folder beside them and both are removed before the run ends.

The one thing it writes is `dry-failed-STAMP.md` in the outbox folder of each customer (of the project for a project
without one), next to `intake-log.md`: one row per file with its file id, project, import stamp, kind, the state of
the log, the state the import would have now (`ok` when a copy would be written), the values its import replaced per
class (from `intake-report-STAMP.md`, `-` when that report is gone), the values the wipe would replace now per class
and the classes of the final check that would withhold the copy. A finder fix shows as a drop in its class.
Its last column, headings (`heading N` in the line of dry-report), counts the names the wipe of now takes out of
the headings of the copy (a token or a code in a Markdown heading, an underlined title, a bold line or a lone short
line), so a heading fix is proven by its count; a registered or blocklist form the final check still finds in a
heading withholds the copy with the class `heading` (awb/intake/copycheck.py rule 4). A report written before has
no such column and reads `-`. Counts and fixed words only, never a
value, a form or a name. `awb import dry-report [CODE]` prints the newest of these reports for the work side, so a
development session checks its fix before anyone asks the owner for a redo. A file whose original is not in the vault
(a first import the final check withheld stays in the inbox) gets the row `no original`.

After every deploy whose diff touches awb/intake*, awb/extract* or rules/ the deploy leaves the wish for a dry run as
the owner (`--want`, WANT_NAME in the vault, carrying the release) and the next run of the timer awb-import-auto
runs it over every customer and writes one line into its log (awb/deploy.py `dry_failed`). The dry run takes no
vault lock: it moves and seals nothing, so a real import never waits behind it; a run that cannot start keeps the
wish for the next run of the timer.

The dry run reads in wipe mode: a file first imported with --trusted (a clean copy of the laptop) may show a
stricter result here than its redo would give.
"""
from __future__ import annotations

import datetime as dt
import os
import re
import shutil
import sys
import tempfile
from collections import Counter
from pathlib import Path

from awb import codes, config

REPORT_PREFIX = "dry-failed-"
REPORT_RE = re.compile(r"dry-failed-(\d{4}-\d{2}-\d{2}-\d{6})\.md")
WANT_NAME = "dry-failed.wanted"
SKIP_DAYS = 30
FILE_ID_RE = re.compile(r"F-[A-Z2-7]{4}")
_WORD_RE = re.compile(r"[a-z][a-z _-]{0,23}")
_RELEASE_RE = re.compile(r"[0-9a-f]{7,40}")
HEADER = ("# Dry run of failed imports %s\n\n"
          "- run: %s\n"
          "- release: %s\n"
          "- files: %d, would import now (ok): %d, still failing: %d\n\n"
          "The intake of this release ran on the originals in the vault of every file below whose newest row of "
          "intake-log.md has no copy and of every file named with --file (was: imported). Replaced then: the "
          "counts of its import; replaced now: the counts of this release; headings: the names it wipes in the "
          "headings of the copy (a name the final check still finds in a heading withholds the copy, class "
          "heading). Nothing was written, marked or learned: `awb import CODE --redo STAMP` brings the copies of "
          "the rows with ok. Counts and classes only.\n\n"
          "| file id | project | import stamp | kind | was | would be | replaced then | replaced now | final check "
          "| headings |\n"
          "| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |\n")
_ROW_RE = re.compile(r"^\| (F-[A-Z2-7]{4}) \| (%s|-) \| (\d{4}-\d{2}-\d{2}-\d{6}) \| ([^|]{1,40}) \| ([^|]{1,24}) "
                     r"\| ([^|]{1,24}) \| (?:([^|]{1,200}) \| )?([^|]{1,200}) \| ([^|]{1,200}) \|(?: (\d{1,6}|-) \|)?$"
                     % codes.TCP_PROJECT_WIDE)
OK = "ok"
IMPORTED = "imported"
_WORD_CLASS = {"name": "unknown", "registered": "name"}
"""The words of the public report (awb/report.py CLASS_WORDS) back to the class names of the wipe."""


class DryError(Exception):
    """The dry run cannot run. The message carries codes and counts, never a name."""


def _word(value, default: str = "unknown") -> str:
    value = str(value or "")
    return value if _WORD_RE.fullmatch(value) else default


def _counts(counts: Counter) -> str:
    """`person 3, mail 1` of the classes that hold a count; `-` for none. Class names are fixed words."""
    items = sorted((_word(cls), int(n)) for cls, n in counts.items() if n)
    return ", ".join("%s %d" % kv for kv in items) or "-"


def failing(row: dict) -> bool:
    """A row whose file has no copy: copy no or withheld, or a failed or unreadable state; never a file that holds
    no text by its nature."""
    from awb import importfail

    if row["state"] in importfail.NOTHING_STATES or row["state"] == "duplicate":
        return False
    return row["copy"] in ("no", "withheld") or row["state"] in importfail.FAIL_STATES


def _folders(p: config.Paths) -> list[str]:
    try:
        names = sorted(os.listdir(p.outbox))
    except OSError:
        return []
    return [n for n in names if re.fullmatch(codes.CUST + "|" + codes.TCP_PROJECT_WIDE, n)]


def _customer_of(p: config.Paths, code: str) -> str | None:
    from awb import projects

    try:
        pr = next((pr for pr in projects.load(p) if pr.code == code), None)
    except (projects.ProjectError, OSError):
        return None
    if pr is None:
        return None
    return pr.customer if pr.customer != projects.NO_CUSTOMER else code


def _belongs(row: dict, folder: str, code: str | None, own: str | None) -> bool:
    return not code or row["project"] == code or (row["project"] == "-" and folder in (code, own))


def _named_rows(p: config.Paths, folder: str, rows: list[dict], named: set[str], code: str | None,
                own: str | None) -> list[dict]:
    """The rows of named files of `folder` that have no failing newest row: built from their import record, the
    newest intake log row with a copy (the newest row at all without one), else the private report of an import
    older than the log. Only files whose original lies in the vault; `named` loses each one found."""
    from awb import candidates as _candidates
    from awb import importfail

    by_file: dict[str, list[dict]] = {}
    for row in rows:
        by_file.setdefault(row["file"], []).append(row)
    out = []
    for fid in sorted(named):
        if original_of(p, folder, fid) is None:
            continue
        mine = by_file.get(fid)
        if mine:
            if failing(mine[-1]):
                continue
            row = next((r for r in reversed(mine) if r["copy"] == "yes"), mine[-1])
        else:
            row = None
            try:
                for stamp, found, _paths in _candidates.import_rows(p, folder):
                    if importfail.STAMP_RE.fullmatch(stamp) and any(f == fid for f, _ in found):
                        row = {"stamp": stamp, "project": "-", "file": fid, "kind": "unknown", "state": IMPORTED,
                               "copy": "yes", "original": "vault", "customer": folder}
                        break
            except Exception:  # noqa: BLE001  an unreadable report: the file is not found, never a crash
                row = None
            if row is None:
                continue
        if not _belongs(row, folder, code, own):
            continue
        out.append(dict(row, named=True))
        named.discard(fid)
    return out


def candidates(p: config.Paths, code: str | None = None, *, since: dt.date | None = None,
               files: list[str] | None = None, now: dt.datetime | None = None) -> dict[str, list[dict]]:
    """Outbox folder -> the newest rows of its failing files (`failing`), oldest first. `code`: the rows of that
    project (a row without a project counts in the project's own folder). A row older than SKIP_DAYS days counts
    only when `since` reaches back to it or `files` names it; `files` alone keeps the named files only. A named file
    that did not fail is tried as well, from its import record (`_named_rows`, the row carries named=True)."""
    from awb import importfail

    named = set(files or [])
    limit = dt.datetime.combine(since, dt.time()) if since else (now or dt.datetime.now()) - dt.timedelta(
        days=SKIP_DAYS)
    own = _customer_of(p, code) if code else None
    out: dict[str, list[dict]] = {}
    left = set(named)
    for folder in _folders(p):
        newest: dict[str, dict] = {}
        rows = importfail.read(p, folder)
        for row in rows:
            newest[row["file"]] = row
        for fid, row in newest.items():
            if not failing(row):
                continue
            if named and fid not in named:
                continue
            if not _belongs(row, folder, code, own):
                continue
            when = importfail._when(row["stamp"])
            if fid not in named and (when is None or when < limit):
                continue
            out.setdefault(folder, []).append(row)
            left.discard(fid)
        if left and (not code or folder in (code, own)):
            built = _named_rows(p, folder, rows, left, code, own)
            if built:
                out.setdefault(folder, []).extend(built)
    for rows in out.values():
        rows.sort(key=lambda r: (r["stamp"], r["file"]))
    return out


def original_of(p: config.Paths, cust: str, fid: str) -> Path | None:
    """The original of a file id in the vault (`<vault>/originals/<cust>/<fid>[.suffix][.gpg]`), or None."""
    folder = p.originals / cust
    try:
        names = sorted(os.listdir(folder))
    except OSError:
        return None
    for name in names:
        if name == fid or name.startswith(fid + "."):
            path = folder / name
            if path.is_file() and not path.is_symlink():
                return path
    return None


def _was(row: dict) -> str:
    if row.get("named") and not failing(row):
        return IMPORTED
    return row["state"] if row["copy"] != "withheld" else "withheld"


def _result(row: dict, would: str, replaced: Counter | None = None, check: Counter | None = None,
            kind: str | None = None, before: str = "-", headings: int | None = None) -> dict:
    return {"file": row["file"], "project": row["project"], "stamp": row["stamp"],
            "kind": re.sub(r"[^A-Za-z0-9 ._+/-]", "", str(kind or row["kind"]))[:40].strip() or "unknown",
            "was": _was(row), "would": would, "before": before,
            "replaced": _counts(replaced or Counter()), "check": _counts(check or Counter()),
            "headings": "-" if headings is None else str(int(headings))}


def _parse_counts(text: str) -> Counter:
    """The counts of a `replaced` cell (`person 3, registered 1`) as class names of the wipe."""
    counts: Counter = Counter()
    for part in text.strip().split(", "):
        word, _, n = part.rpartition(" ")
        if word and n.isdigit():
            counts[_WORD_CLASS.get(word, word)] += int(n)
    return counts


def _part_counts(text: str, row_re: re.Pattern) -> dict[str, Counter]:
    """File id -> the counts of its parts summed (part ids F-XXXX, F-XXXX.1, F-XXXX.1.2) from the rows `row_re`
    matches: group 1 the part id, group 2 the replaced cell."""
    out: dict[str, Counter] = {}
    for line in text.splitlines():
        m = row_re.match(line)
        if m:
            out.setdefault(m.group(1).split(".", 1)[0], Counter()).update(_parse_counts(m.group(2)))
    return out


_PUBLIC_ROW_RE = re.compile(r"^\| (F-[A-Z2-7]{4}(?:\.\d+)*) \| [^|]{0,80} \| [^|]{0,40} \| ([^|]{0,300}) \|")
_PRIVATE_PART_RE = re.compile(r"^\| (F-[A-Z2-7]{4}(?:\.\d+)*) \| [^|]{0,400} \| [^|]{0,80} \| [^|]{0,40} \| "
                              r"([^|]{0,300}) \|")


def _private_counts(p: config.Paths, cust: str, stamp: str) -> dict[str, Counter]:
    """File id -> the counts of its parts in the private report of the import `stamp` (its Parts section, the
    import record of a file whose public report is gone or older than the stamped copies); {} when it cannot be
    read. The dry run runs on the owner side, where the private reports lie."""
    from awb import candidates as _candidates

    folder = p.private_reports / cust
    try:
        reports = sorted(f for f in folder.glob(stamp + ".md*") if f.is_file() and f.name.split(".", 1)[0] == stamp)
        if not reports:
            return {}
        text = _candidates.read_report(reports[0])
    except Exception:  # noqa: BLE001  a sealed report of a locked vault: the counts of then stay unknown
        return {}
    inside = text.split("\n## Parts", 1)[1].split("\n## ", 1)[0] if "\n## Parts" in text else ""
    return _part_counts(inside, _PRIVATE_PART_RE)


def counts_then(p: config.Paths, cust: str, stamp: str) -> dict[str, str]:
    """File id -> the counts per class its import replaced, written as `_counts` writes them: from the public report
    of that import (`intake-report-STAMP.md` in the outbox), the parts of a file summed, and for a file that report
    lacks (it is gone, or the import is older than the stamped reports) from the import record, the private report
    of that import (2026-12-10: a named file that imported showed `-`). {} when neither is there."""
    from awb import importfail

    if not importfail.STAMP_RE.fullmatch(stamp or ""):
        return {}
    try:
        found = _part_counts(_read(p.outbox / cust / (importfail.REPORT_STAMPED % stamp)), _PUBLIC_ROW_RE)
    except (OSError, ValueError):
        found = {}
    for fid, counts in _private_counts(p, cust, stamp).items():
        found.setdefault(fid, counts)
    return {fid: _counts(counts) for fid, counts in found.items()}


def _paths_of(p: config.Paths, cust: str, stamp: str) -> dict[str, str]:
    """File id -> the relative path of a folder import, from the private report of the import; {} when it has none
    or cannot be read."""
    from awb import candidates as _candidates

    try:
        for found, _rows, paths in _candidates.import_rows(p, cust):
            if found == stamp:
                return paths
    except Exception:  # noqa: BLE001  a path is a detail of the dry run, never its failure
        return {}
    return {}


def _dry_group(p: config.Paths, cust: str, stamp: str, rows: list[dict]) -> list[dict]:
    """The intake of now on the originals of one import's failing files, as its redo would run them, writing nothing
    that stays. One result per row."""
    from awb import candidates as _candidates
    from awb import intake

    out: dict[str, dict] = {}
    todo: list[tuple[dict, Path]] = []
    then = counts_then(p, cust, stamp)
    for row in rows:
        original = original_of(p, cust, row["file"])
        if original is None:
            out[row["file"]] = _result(row, "no original", before=then.get(row["file"], "-"))
        else:
            todo.append((row, original))
    if todo:
        config.make_dir(p.vault / "tmp", 0o700)
        tmp = Path(tempfile.mkdtemp(prefix="dry-", dir=p.vault / "tmp"))
        try:
            src, dst = tmp / "in", tmp / "out"
            src.mkdir(mode=0o700)
            dst.mkdir(mode=0o700)
            mapping: dict[Path, tuple[str, Path]] = {}
            for row, original in todo:
                try:
                    copy = _candidates.copy_out(p, original, src)
                except Exception as err:  # noqa: BLE001  a sealed original of a locked vault: one row says so
                    out[row["file"]] = _result(row, "not read (%s)" % _word(type(err).__name__.lower(), "error"),
                                               before=then.get(row["file"], "-"))
                    continue
                mapping[copy] = (row["file"], original)
            if mapping:
                files = list(mapping)
                by_fid = {fid: path for path, (fid, _) in mapping.items()}
                rel = {by_fid[fid]: path for fid, path in _paths_of(p, cust, stamp).items() if fid in by_fid}
                by_row = {r["file"]: r for r, _ in todo}
                try:
                    _c, engine, rec, extractions, _now, _sources = intake._detect_all(files, cust, p, mapping,
                                                                                       False, rel)
                    outputs: list[Path] = []
                    check_failed: set[str] = set()
                    intake._write_outputs(rec, extractions, engine, dst, outputs, check_failed)
                except intake.IntakeError:
                    for fid in by_fid:
                        out[fid] = _result(by_row[fid], "intake error", before=then.get(fid, "-"))
                else:
                    for fr in rec.files:
                        replaced = fr.counts()
                        if fr.file_id in check_failed:
                            would = "withheld"
                        elif fr.output is not None:
                            would = OK
                        else:
                            would = _word(fr.state, "failed") if fr.state != "ok" else "no copy"
                        out[fr.file_id] = _result(by_row[fr.file_id], would, replaced, fr.check_classes, fr.kind,
                                                  then.get(fr.file_id, "-"), fr.headings)
        finally:
            shutil.rmtree(tmp, ignore_errors=True)
    return [out[r["file"]] for r in rows if r["file"] in out]


def report_text(folder: str, stamp: str, release: str, results: list[dict]) -> str:
    ok = sum(1 for r in results if r["would"] == OK)
    text = HEADER % (folder, stamp, release or "unknown", len(results), ok, len(results) - ok)
    for r in results:
        text += "| %s | %s | %s | %s | %s | %s | %s | %s | %s | %s |\n" % (
            r["file"], r["project"], r["stamp"], r["kind"], r["was"], r["would"], r.get("before") or "-",
            r["replaced"], r["check"], r.get("headings") or "-")
    return text


def live_release() -> str:
    """The live release (awb/version.py, the deploy journal or the installed source link) for a run that names none:
    the owner's own `--dry-failed` and a wish without a release (2026-12-10: the report said unknown). "" when it is
    not known."""
    from awb import version

    try:
        release = version.live().get("release")
    except Exception:  # noqa: BLE001  the release is a detail of the report, never its failure
        return ""
    return release if isinstance(release, str) and _RELEASE_RE.fullmatch(release) else ""


def _refuse_side() -> str | None:
    from awb import vault

    if config.is_work_user() or vault.in_assistant_session():
        return ("awb import --dry-failed: the owner's job, run by the timer awb-import-auto or in his own terminal; "
                "awb import dry-report reads its result")
    return None


def run(p: config.Paths, code: str | None = None, *, since: dt.date | None = None, files: list[str] | None = None,
        release: str = "", now: dt.datetime | None = None, say=print) -> dict:
    """One dry run. Returns {folder: report path} and prints one line per folder with counts and the report name.
    Raises DryError when it cannot run (the work side, an assistant session, a failed self-test)."""
    from awb import intake, report as _report

    why = _refuse_side()
    if why:
        raise DryError(why)
    release = release if _RELEASE_RE.fullmatch(release or "") else live_release()
    found = candidates(p, code, since=since, files=files, now=now)
    if not found:
        say("dry run: no failed import to try%s%s" % (" for %s" % code if code else "",
                                                       "; no named file with its original in the vault"
                                                       if files else ""))
        return {}
    stamp = (now or dt.datetime.now()).strftime("%Y-%m-%d-%H%M%S")
    written: dict[str, Path] = {}
    if intake.selftest():
        raise DryError("the intake failed its self-test: no dry run")
    for folder, rows in found.items():
        results: list[dict] = []
        for st in sorted({r["stamp"] for r in rows}):
            results += _dry_group(p, folder, st, [r for r in rows if r["stamp"] == st])
        text = report_text(folder, stamp, release, results)
        path = p.outbox / folder / (REPORT_PREFIX + stamp + ".md")
        config.make_dir(path.parent, 0o750, shared=True)
        written[folder] = _report.write_replace(path, text, 0o640, 0o750)
        ok = sum(1 for r in results if r["would"] == OK)
        say("dry run %s: %d file(s), %d would import now, %d still failing: %s"
            % (folder, len(results), ok, len(results) - ok, path.name))
    return written


# --------------------------------------------------------------------------- the wish of a deploy


def want(p: config.Paths, release: str = "") -> Path:
    """Leave the wish for a dry run in the vault (the deploy, as the owner); the timer runs it."""
    release = release if _RELEASE_RE.fullmatch(release or "") else ""
    path = Path(p.vault) / WANT_NAME
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_TRUNC | os.O_NOFOLLOW, 0o600)
    with os.fdopen(fd, "w", encoding="ascii") as fh:
        fh.write(release + "\n")
    return path


def wanted(p: config.Paths) -> str | None:
    """The release of a waiting wish ("" for none named), or None when no dry run is wanted."""
    try:
        fd = os.open(Path(p.vault) / WANT_NAME, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
    except OSError:
        return None
    with os.fdopen(fd, "r", encoding="ascii", errors="replace") as fh:
        text = fh.read(100).strip()
    return text if _RELEASE_RE.fullmatch(text) else ""


def run_wanted(p: config.Paths, now: dt.datetime | None = None) -> str | None:
    """The timer's part: run the wished dry run over every customer and drop the wish; a run that cannot start keeps
    the wish for the next run. Returns the line for the timer's log, None when nothing was wanted."""
    release = wanted(p)
    if release is None:
        return None
    lines: list[str] = []
    try:
        written = run(p, release=release, now=now, say=lines.append)
    except DryError as err:
        return "dry run after deploy %s: %s" % (release or "-", err)
    try:
        os.unlink(Path(p.vault) / WANT_NAME)
    except OSError:
        pass
    return "dry run after deploy %s: %s" % (release or "-", "; ".join(lines) if written else
                                            "no failed import to try")


# --------------------------------------------------------------------------- the reader of the work side


def parse(text: str) -> tuple[dict, list[dict]]:
    """(head fields, rows) of a dry report; rows out of their form are skipped."""
    head = {}
    for key in ("run", "release", "files"):
        m = re.search(r"^- %s: (.{1,200})$" % key, text, re.M)
        head[key] = m.group(1) if m else ""
    rows = []
    for line in text.splitlines():
        m = _ROW_RE.match(line)
        if m:
            rows.append(dict(zip(("file", "project", "stamp", "kind", "was", "would", "before", "replaced", "check",
                                  "headings"),
                                 ((g or "-").strip() for g in m.groups()))))
    return head, rows


def newest(p: config.Paths, folder: str) -> Path | None:
    try:
        names = sorted(n for n in os.listdir(p.outbox / folder) if REPORT_RE.fullmatch(n))
    except OSError:
        return None
    return p.outbox / folder / names[-1] if names else None


def _read(path: Path) -> str:
    fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
    with os.fdopen(fd, "rb") as fh:
        return fh.read(4 * 1024 * 1024).decode("utf-8", "replace")


def report_lines(p: config.Paths, code: str | None = None) -> list[str]:
    """The newest dry report of each outbox folder (of `code` alone when given: its rows, and the rows without a
    project in its own folder and in the folder of its customer), one head line and one line per file."""
    out = []
    own = _customer_of(p, code) if code else None
    for folder in _folders(p):
        path = newest(p, folder)
        if path is None:
            continue
        try:
            head, rows = parse(_read(path))
        except OSError:
            continue
        if code:
            # a row without a project (a named file from its import record) counts in the folder of the project's
            # customer (2026-12-10: dry-report CODE said no report)
            rows = [r for r in rows if r["project"] == code or (r["project"] == "-" and folder in (code, own))]
            if not rows:
                continue
        ok = sum(1 for r in rows if r["would"] == OK)
        out.append("%s: dry run %s, release %s: %d file(s), %d would import now, %d still failing (%s)"
                   % (folder, head["run"], head["release"], len(rows), ok, len(rows) - ok, path.name))
        for r in rows:
            out.append("  %s %s import %s, %s: was %s, now %s; replaced then %s, now %s; final check %s; heading %s"
                       % (r["file"], r["project"], r["stamp"], r["kind"], r["was"], r["would"], r["before"],
                          r["replaced"], r["check"], r["headings"]))
    return out


def report_main(argv: list[str]) -> int:
    """`awb import dry-report [CODE]`: any side, it reads the outbox only."""
    if len(argv) > 1 or (argv and not codes.is_project_code(argv[0])):
        print("awb import dry-report: takes one project code, tcp-xxxx, or none", file=sys.stderr)
        return 2
    code = argv[0] if argv else None
    lines = report_lines(config.paths(), code)
    if not lines:
        print("no dry run of failed imports%s yet" % (" for %s" % code if code else ""))
        return 0
    for line in lines:
        print(line)
    return 0
