"""`awb clean`: the anonymization of project material on the owner's laptop, before anything reaches the host (task
lc-laptop-clean, his yes of 2026-10-22).

    awb clean use tcp-xxxx [--month YYYY-MM]
    awb clean layout [ROOT] [--save]
    awb clean FILE... [--project tcp-xxxx] [--kind docs|logs] [--out DIR] [--put] [--llm [URL]]
    awb clean teach keep WORD | wipe WORD [--kind person|company|place] | list
    awb clean measure [--llm [URL]] [--only MODULE ...]
    awb clean put [--project tcp-xxxx]
    awb clean serve [--port 8765]
    awb clean register CUST-XXXX
    awb clean init
    awb clean shell
    awb clean fetch [tcp-xxxx] [--to DIR] [--save] [--again NAME]
    awb clean report [--dir DIR] [--save]
    awb clean inventory ROOT... [--project tcp-xxxx] [--label LABEL] [--put] [--include-onedrive]
    awb clean files plan [STAMP|latest]
    awb clean files apply [STAMP] [--go] [--include-onedrive]
    awb clean files undo [STAMP]
    awb clean update [--boot | --quiet]
    awb clean apt-hook [--check]
    awb clean doctor

The project is named once (task LC4): `awb clean use tcp-xxxx` keeps it as the current project of the laptop and
makes its work folder `~/work/tcp-xxxx` (AWB_WORK_HOME names another root). A run takes `--project` first, then
the project whose work folder holds the current directory, then the current project, and prints it in its first
line. Without `--project` the copies go into `clean/` of the work folder (with it into ./clean/, as before).
`--kind` defaults to logs for a file ending in .log and to docs for every other file. A customer that is not
registered on the laptop is asked for once on the terminal, as `awb clean register` asks (no terminal: refused).
`awb clean put` sends the clean copies listed in the reports of the last run of the project, without cleaning
again. A Windows path (D:\\Documents\\x.docx or D:/Documents/x.docx) is read as /mnt/d/Documents/x.docx under WSL
and as it is on Windows.
`awb clean serve` is the same flow as a local page (awb/cleanserve.py, task LC5).

It runs on a plain Linux (Ubuntu under WSL) and natively on Windows 11 with the Python of Windows (B-138: a pip
install of the zip of the public main, awb/portable.py for what differs, docs/install.md "Windows without WSL"), with
no vault daemon, no key service and no work user, and opens no network connection: the only network use is his own `--put`, `awb clean put`, `awb clean fetch` and `awb clean
update` (`awb clean serve` listens on 127.0.0.1 only and connects nowhere; `--llm` calls a local model on a loopback
address only, never through a proxy).

`--llm [URL]` adds a second pass of a docs run by a local model (awb/cleanlm.py, task B-051): after the rules, which
run unchanged, the model proposes spans of the cleaned text that are still names; a span that stands in its piece
and is no public word becomes a token of wipe mode. `awb clean teach keep|wipe|list` keeps the owner's corrections in
the vault folder (teach.tsv), which every run reads; `awb clean measure` runs the wipe pack with the rules alone and
with the model.

- `docs` (docx, pptx, xlsx, odt, ods, odp, pdf, and text, Markdown, html and mail files): the body text only.
  Pictures (logos), document properties, headers, footers, comments, tracked changes and hidden parts are read for
  detection and never written. The registered forms of his customers become their codes, persons, companies,
  places, mail addresses and phone numbers their tokens by the rules of wipe mode (awb/intake/wipe), secrets
  [secret]. One Markdown file per input, `<name>.clean.md`.
- `logs` (text, log, csv, json, yaml, conf and the like): mail addresses, phone numbers, user names, IP
  addresses, internal host names and FQDNs that are no public product or service host, keys, tokens and passwords
  are wiped (awb/cleanlogs.py); no name is guessed from the shape of a word, so the technical words stay. One file
  per input with its own suffix, `<name>.clean.<suffix>`.

The customer of the project is CUST- and its four characters (one code per project). Its written forms are typed
once with `awb clean register`; they stay in the laptop's vault folder (awb/laptop.py) with the mapping of every
run. Every output gets the final check of the intake (the registered forms, the structured data, the second check
and, for docs, the candidates); an output that fails it is not written. A report per run in the output folder,
`clean-report-<stamp>.md`, gives kinds and counts per file, never a value.

`--put` puts the clean copies, never the originals, into `<YYYY-MM>/tcp-xxxx/in/` of the bucket awb (region eu-de)
with his own key from AWB_OBS_AK and AWB_OBS_SK (AWB_OBS_BUCKET and AWB_OBS_REGION name another bucket or region).
The project's folder is looked for under every month and used where it is; a missing one is created under this
month with its in/ and out/ (awb/bucket_layout.py). On the host `awb import --auto` takes them in.

`awb clean fetch tcp-xxxx [--to DIR] [--save]` brings the revealed deliverables of `out/` back to the laptop
(awb/cleanfetch.py), through the same key and the same proxy as `--put`.

`awb clean report [--dir DIR] [--save]` brings the codes file of the report workbook, `reports/projects.csv` of the
bucket, and the KPI file `reports/projects-kpi.csv` into the report folder (awb/cleanreport.py), through the same key and the same proxy; it never uploads. The
report workbook never leaves the laptop (rules/report-workbook.txt): a run, `--put`, `awb clean put`, the page and
`awb clean fetch --to` refuse a path in the report folder; a run and the puts refuse a workbook with both sheets
Names and Projects, with the one line of `reportbook.REFUSED`.

`awb clean inventory ROOT...` lists the files under the folders he names without their content (awb/cleaninventory.py,
the row format of awb/inventory.py): the full list with the real paths stays in the vault folder of the laptop, the
coded copy carries every path segment through the same name machinery and `[withheld]` for a path that still
carries something; `--put` sends the coded copy alone to `reports/inventory/` of the bucket with the same key and
proxy. The report folder and the report workbook are skipped.

`awb clean layout ROOT` sets the layout root of presentations/reports-design/DESIGN.md §3.3 once (a Windows path
D:\\Work is read as /mnt/d/Work; replacing one set before needs `--save`; without ROOT it prints the one set). After
it a project lives in `<root>/YYYY-MM/tcp-xxxx/` with private/, clean/, out/ and _archive/: `awb clean use` makes
private/, clean/ and out/ and takes clean/ as the work folder (the month of the folder found under the root, else
`--month`, else that of the project's bucket folder when his key is set, else this month), `awb clean FILE` writes
its copies into clean/ and `awb clean fetch` without `--to` lands in out/. `awb clean files plan|apply|undo` carry out
the move plan of the host on the laptop (awb/cleanfiles.py): the plan printed with the real paths, a dry run, the
moves with `--go` (never a delete, never an overwrite, each file checked against the sha256 of the inventory) and
the undo from the journal in the vault folder.

`awb clean update` brings the lists of public words up to date (rules/common-words.txt, rules/tech-terms.txt,
rules/allowed-terms.txt, rules/allow-domains.txt and the other allow lists) from the public repository: a
`git pull --ff-only` of the clone, or for an install without git a download of those files over HTTPS checked
against the blob ids of the repository tree. It sends nothing of his files and prints the counts that changed.
It updates itself without him (awb/cleanupdate.py): `awb clean shell` adds the start of `awb clean update --boot`
at the first shell after a WSL boot (in the background, once per boot), `awb clean apt-hook` prints the one sudo
command that makes `sudo apt update` run `awb clean update --quiet` as his user. On a terminal every `awb clean`
command prints first `awb clean <short commit> (<commit date>)` and once what the last of those updates did; an
update never touches local changes (ff-only), a refusal keeps the old version.

`awb clean doctor` prints the proxy variables (the host and port only, never a user or a password), sends one HEAD
request through the environment's proxy to the object storage of the region and to github.com and names the fix
when one fails: the proxy cannot be reached, the proxy wants a login, or TLS verification failed (a TLS-inspecting
corporate proxy: its root certificate through update-ca-certificates, then SSL_CERT_FILE if Python needs it).
`--put` and `awb clean update` go through the same proxy (urllib and git read HTTPS_PROXY and https_proxy).
"""
from __future__ import annotations

import hashlib
import io
import json
import os
import re
import secrets
import stat
import subprocess
import sys
import time
import urllib.request
from collections import Counter
from dataclasses import dataclass, field
from datetime import date, datetime
from pathlib import Path

from awb import cleanlogs, codes, laptop, portable
from awb import jsonlimit

EXIT_OK, EXIT_HELD, EXIT_ERROR = 0, 1, 2
KINDS = ("docs", "logs")
COPY_THERE = ("a copy of that name is in the output folder already: delete it or name another folder with --out, "
              "then run again")
LOG_SUFFIXES = (".txt", ".log", ".csv", ".tsv", ".json", ".jsonl", ".ndjson", ".yaml", ".yml", ".conf", ".cfg",
                ".ini", ".xml", ".out", ".err", ".toml", ".properties", ".env", ".trace")
DOC_EXTRACT_KINDS = ("docx", "xlsx", "pptx", "odt", "ods", "odp", "pdf", "text", "html", "csv", "json", "eml",
                     "mbox")
CLEAN_NAME_RE = re.compile(r"\.clean(?: \(\d+\))?(?:\.md|%s)$" % "|".join(re.escape(s) for s in LOG_SUFFIXES))
"""The name of a clean copy, also after the bucket download renamed it ("x.clean (2).md"): `awb import --auto`
takes such a file with --trusted."""
REMOVED_META = (("image_count", "pictures"), ("header_footer_parts", "header and footer parts"),
                ("comment_count", "comments"), ("deleted_count", "tracked deletions"),
                ("revision_authors", "revision authors"))
MAX_LOG_BYTES = 200 * 1024 * 1024

UPDATE_FILES = ("common-words.txt", "name-words.txt", "tech-terms.txt", "allowed-terms.txt", "allow-domains.txt", "known-words.txt",
                "known-phrases.txt", "known-words-de.txt", "known-words-ru.txt", "vendor-names.txt", "standards.txt",
                "source-platforms.txt", "talk-words.txt")
"""The lists of public terms `awb clean update` fetches: every one only ever keeps a word, none adds a candidate."""
PUBLIC_REPO = "https://github.com/shimoza/tcp-awb.git"
PUBLIC_BRANCH = "main"
TREE_URL = "https://api.github.com/repos/shimoza/tcp-awb/git/trees/main?recursive=1"
RAW_URL = "https://raw.githubusercontent.com/shimoza/tcp-awb/main/rules/%s"
USER_AGENT = "tcp-awb-clean-update"


WINDOWS_PATH_RE = re.compile(r"^([A-Za-z]):[\\/](.*)$", re.S)


def expand_files(args: list[str]) -> list[Path]:
    """The file arguments as paths. A pattern with * or ? is expanded here, sorted, because PowerShell and cmd hand it
    over as it is (bash expands it before awb sees it); a pattern that matches nothing stays as it is and is reported
    as a missing file. A name that exists as written is never expanded. A folder stands for the files in it (not the
    ones of its folders, no hidden file, no link), so a folder of transcripts is one argument."""
    import glob

    out: list[Path] = []
    for raw in args:
        text = windows_path(raw)
        if any(c in text for c in "*?") and not os.path.exists(text):
            hits = sorted(h for h in glob.glob(text) if os.path.isfile(h))
            if hits:
                out.extend(Path(h) for h in hits)
                continue
        path = Path(text)
        if path.is_dir() and not path.is_symlink():
            hits = sorted(f for f in path.iterdir()
                          if not f.name.startswith(".") and f.is_file() and not f.is_symlink())
            if hits:
                out.extend(hits)
                continue
        out.append(path)
    return out


def windows_path(text: str) -> str:
    """A Windows path as WSL sees it: D:\\Documents\\x.docx and D:/Documents/x.docx are /mnt/d/Documents/x.docx.
    Any other text, and every text on native Windows, is returned as it is (without the quotes around it)."""
    text = (text or "").strip()
    if len(text) >= 2 and text[0] == text[-1] and text[0] in "\"'":
        text = text[1:-1]
    if portable.windows():
        return text                                     # Windows Python reads D:\x itself (B-138)
    m = WINDOWS_PATH_RE.match(text)
    if not m:
        return text
    return "/mnt/%s/%s" % (m.group(1).lower(), m.group(2).replace("\\", "/").lstrip("/"))


def default_kind(path: Path) -> str:
    """logs for a file ending in .log, docs for every other file (nothing else is guessed)."""
    return "logs" if Path(path).suffix.lower() == ".log" else "docs"


def kind_groups(files: list[Path], kind: str | None) -> list[tuple[str, list[Path]]]:
    """The runs of one call: one with --kind, else docs and logs by the default rule, in this order."""
    if kind:
        return [(kind, list(files))]
    groups: dict[str, list[Path]] = {}
    for f in files:
        groups.setdefault(default_kind(f), []).append(f)
    return [(k, groups[k]) for k in KINDS if k in groups]


def report_outputs(report: Path) -> list[Path]:
    """The clean copies a report lists (the rows in state clean), where they are now."""
    out = []
    try:
        lines = _regular_bytes(Path(report)).decode("utf-8").splitlines()
    except (CleanError, OSError, UnicodeError):
        return out
    for line in lines:
        cells = [c.strip() for c in line.strip().strip("|").split("|")]
        if len(cells) == 5 and cells[2] == "clean" and is_clean_name(cells[0]) and "/" not in cells[0]:
            path = Path(report).parent / cells[0]
            if path.is_file() and not path.is_symlink():
                out.append(path)
    return out


def put_last(project: str, *, client=None, say=print) -> list[str]:
    """`awb clean put`: the clean copies of the last run of `project` into its in/, nothing cleaned again."""
    reports = laptop.last_run(project)
    if not reports:
        raise CleanError("%s has no run on this laptop yet: awb clean FILE... first" % project)
    files = [f for r in reports for f in report_outputs(r)]
    if not files:
        raise CleanError("the last run of %s left no clean copy to send" % project)
    say("put: %d clean cop%s of the last run" % (len(files), "y" if len(files) == 1 else "ies"))
    return put_files(project, files, client=client, say=say)


def _refuse_report(files: list[Path]) -> None:
    """The laptop refusal of rules/report-workbook.txt: nothing of the report folder and no workbook with both sheets
    Names and Projects is cleaned or sent."""
    from awb import cleanreport, reportbook

    for i, f in enumerate(files, start=1):
        if cleanreport.refused(f):
            raise CleanError("file %d of %d: %s" % (i, len(files), reportbook.REFUSED))


def keys_present() -> bool:
    return all(os.environ.get(k) for k in laptop.PUT_ENV)


class CleanError(Exception):
    """A run cannot start. The message carries codes, kinds and counts, never a form, a value or a file name."""


def is_clean_name(name: str) -> bool:
    return bool(name and not re.search(r"[/\\\x00-\x1f\x7f]", name) and CLEAN_NAME_RE.search(name))


def _no_links(path: Path) -> None:
    """Reject links in the named path, including a dangling link and linked parents. On macOS /tmp, /var and /etc are
    links of the system itself and pass (`portable.system_path`)."""
    path = portable.system_path(path)
    if any(p.is_symlink() for p in (path, *path.parents)):
        raise CleanError("a file or folder path contains a symbolic link")


def _regular_bytes(path: Path, *, dir_fd: int | None = None, limit: int | None = None) -> bytes:
    """Read a regular file through the checked descriptor, without following a final link or blocking on a FIFO."""
    try:
        fd = os.open(path, os.O_RDONLY | portable.NOFOLLOW | portable.NONBLOCK | portable.BINARY, dir_fd=dir_fd)
        with os.fdopen(fd, "rb") as fh:
            if not stat.S_ISREG(os.fstat(fh.fileno()).st_mode):
                raise CleanError("a file is not a regular file")
            data = fh.read() if limit is None else fh.read(limit + 1)
            if limit is not None and len(data) > limit:
                raise CleanError("a file is larger than the read limit")
            return data
    except FileNotFoundError:
        raise
    except OSError:
        raise CleanError("a file could not be read safely") from None


@dataclass
class FileResult:
    number: int
    kind: str
    output: Path | None = None
    counts: Counter = field(default_factory=Counter)
    removed: Counter = field(default_factory=Counter)
    state: str = "clean"
    why: str = ""
    llm: Counter = field(default_factory=Counter)


@dataclass
class RunResult:
    files: list[FileResult]
    report: Path | None
    mapping: Path | None
    put: list[str] = field(default_factory=list)

    @property
    def outputs(self) -> list[Path]:
        return [f.output for f in self.files if f.output is not None]


# --------------------------------------------------------------------------- one run

_SAFE_NAME_RE = re.compile(r"[^\w.-]+")


def _safe_stem(engine, src: Path, taken: set[str], number: int) -> str:
    """The stem of the copy: the original stem with its registered forms, names and data replaced, in plain file
    name characters; `file-N` when the replaced stem still carries something."""
    # Do this before changing separators, which can destroy a token or a keyed secret's syntax.
    counts = Counter()
    raw = cleanlogs.drop_secret_lines(_secret_pass(src.stem, counts), counts)
    clean, _ = engine.sanitize(re.sub(r"[_]+", " ", raw), "file name")
    stem = _SAFE_NAME_RE.sub("-", clean).strip("-.")[:80] or "file-%d" % number
    if engine.leaks(stem.replace("-", " "), candidates=False):
        stem = "file-%d" % number
    base, n = stem, 1
    while stem.casefold() in taken:
        n += 1
        stem = "%s-%d" % (base, n)
    taken.add(stem.casefold())
    return stem


def _read_log(src: Path) -> str | None:
    data = _regular_bytes(src, limit=MAX_LOG_BYTES)
    if b"\x00" in data[:8192] and not data.startswith((b"\xff\xfe", b"\xfe\xff")):
        return None
    for bom, enc in ((b"\xef\xbb\xbf", "utf-8"), (b"\xff\xfe", "utf-16-le"), (b"\xfe\xff", "utf-16-be")):
        if data.startswith(bom):
            return data[len(bom):].decode(enc, errors="replace")
    try:
        return data.decode("utf-8")
    except UnicodeDecodeError:
        return data.decode("cp1252", errors="replace")


def _final_hits(engine, text: str, docs: bool) -> Counter:
    from awb.intake.engine import _body_hits

    hits = engine.leaks(text, candidates=False)
    if docs:
        hits += _body_hits(engine, text)
    return Counter(h.cls for h in hits)


def _secret_pass(text: str, counts: Counter) -> str:
    return cleanlogs.wipe_secrets(text, counts)


def _pdf_missing(ex) -> bool:
    """The PDF could not be read because pdftotext or pdfinfo is missing (B-138)."""
    from awb.extract import pdf

    return any(n in (pdf.MISSING_NOTE, portable.POPPLER_HINT_WINDOWS, portable.POPPLER_HINT_MAC) for n in ex.notes)


def run(files: list[Path], project: str, kind: str, out: Path | None = None, *, put: bool = False,
        say=print, llm=None) -> RunResult:
    """Clean `files` for `project` into `out` (default ./clean/). See the module text. `llm` (a cleanlm.Model) adds
    the pass of the local model to a docs run."""
    from awb import cleanlm, intake
    from awb import extract as _extract

    if kind not in KINDS:
        raise CleanError("--kind is docs or logs")
    customer = laptop.customer_of(project)
    if not laptop.known(customer):
        raise CleanError("%s has no form on this laptop yet: run awb clean register %s once" % (customer, customer))
    files = [Path(f) for f in files]
    if not files:
        raise CleanError("no file given")
    for i, f in enumerate(files, start=1):
        if f.is_symlink() or not f.is_file():
            raise CleanError("file %d of %d is not a regular file" % (i, len(files)))
    _refuse_report(files)
    failed = intake.selftest()
    if failed:
        raise CleanError("the intake failed its self-test, nothing is cleaned: %s" % "; ".join(failed))
    out = Path(out) if out is not None else Path.cwd() / "clean"
    _no_links(out)
    out.mkdir(parents=True, exist_ok=True)
    portable.chmod(out, 0o700)

    # the owner's local corrections (teach.tsv): wipe words matched like registered forms, keep words never wiped
    engine = cleanlm.engine(laptop.entries(), cleanlm.wipe_words())
    keep = cleanlm.keep_words()
    if keep:
        engine.keep = keep
    model = llm if kind == "docs" else None
    public = cleanlm.public_terms() if model is not None else None
    llm_taken: dict[str, str] = {}
    engine.wipe.trusted = kind == "logs"
    if kind == "logs":
        cleanlogs.log_view(engine)
    tokens = cleanlogs.Tokens()
    results: list[FileResult] = []
    sources: list[tuple[FileResult, Path, object]] = []

    # detection over every file first: a name one file teaches (a comment author, a mail header) is wiped in all
    for number, src in enumerate(files, start=1):
        fr = FileResult(number=number, kind=kind)
        results.append(fr)
        if kind == "logs":
            if src.suffix.lower() not in LOG_SUFFIXES:
                fr.state, fr.why = "skipped", "not a log, config or ticket file (its suffix), use --kind docs"
                continue
            if src.stat().st_size > MAX_LOG_BYTES:
                fr.state, fr.why = "skipped", "larger than %d MB" % (MAX_LOG_BYTES // (1024 * 1024))
                continue
            text = _read_log(src)
            if text is None:
                fr.state, fr.why = "skipped", "not text"
                continue
            engine.detect("%d detect" % number, text, names_only=True)
            sources.append((fr, src, text))
            continue
        with _extract.temp_root(laptop.tmp_dir()):
            ex = _extract.extract(src)
        fr.kind = ex.kind
        if ex.kind not in DOC_EXTRACT_KINDS or ex.state == "failed" or not (ex.text or "").strip():
            fr.state, fr.why = "skipped", "no text could be read (%s)" % ex.kind
            if ex.kind == "pdf" and _pdf_missing(ex):
                fr.why = "no text could be read (pdf): %s" % portable.poppler_hint()
            continue
        for part_id, pex in intake._walk(ex, str(number)):
            pieces = [pex.detect_text or ""]
            if pex.text and pex.text not in pieces[0]:
                pieces.append(pex.text)
            pieces.append(intake._meta_text(pex.meta))
            engine.detect("%s detect" % part_id, "\n".join(t for t in pieces if t))
            raw_parts = (getattr(pex, "scan_text", ""), getattr(pex, "scan_binary", ""))
            engine.detect("%s raw parts" % part_id, "\n".join(t for t in raw_parts if t), names_only=True)
            for key, label in REMOVED_META:
                value = pex.meta.get(key)
                if isinstance(value, int) and not isinstance(value, bool) and value:
                    fr.removed[label] += value
            props = [k for k, v in pex.meta.items() if isinstance(v, str) and v.strip() and k != "extractor"]
            if props:
                fr.removed["document properties"] += len(props)
        sources.append((fr, src, ex))

    taken: set[str] = set()
    written: list[Path] = []
    for fr, src, item in sources:
        stem = _safe_stem(engine, src, taken, fr.number)
        if kind == "logs":
            suffix = src.suffix.lower()
            name = "%s.clean%s" % (stem, suffix)
            text = _secret_pass(item, fr.counts)
            text = cleanlogs.wipe_log(text, tokens, fr.counts)
            body, c = engine.sanitize(text, name)
            fr.counts.update(c)
        else:
            name = "%s.clean.md" % stem
            bodies = []
            for i, (part_id, pex) in enumerate(intake._walk(item, str(fr.number))):
                text = _secret_pass(pex.text or "", fr.counts)
                clean, c = engine.sanitize(text, name)
                fr.counts.update(c)
                if clean.strip():
                    bodies.append(clean.strip("\n") if i == 0 else "## part %d\n\n%s" % (i, clean.strip("\n")))
            body = "\n\n".join(bodies) + "\n"
            if model is not None:
                body, c, fr.llm = cleanlm.model_pass(engine, body, name, model, llm_taken, public=public, keep=keep)
                fr.counts.update(c)
                if any(v.casefold() in stem.casefold() for v in llm_taken):
                    taken.discard(stem.casefold())
                    stem = "file-%d" % fr.number
                    taken.add(stem)
                    name = "%s.clean.md" % stem
        body = cleanlogs.drop_secret_lines(body, fr.counts)
        left = _final_hits(engine, body, kind == "docs")
        if left:
            fr.state = "withheld"
            fr.why = "the final check found %s, no copy written" % ", ".join("%s %d" % kv for kv in sorted(left.items()))
            continue
        path = out / name
        if path.exists():
            fr.state, fr.why = "skipped", COPY_THERE
            continue
        try:
            fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL | portable.BINARY, 0o600)
        except FileExistsError:
            fr.state, fr.why = "skipped", COPY_THERE
            continue
        with os.fdopen(fd, "w", encoding="utf-8", newline="") as fh:
            fh.write(body)
        fr.output = path
        written.append(path)

    rows = [(h.token, h.cls, h.value, ",".join(sorted(h.where))) for h in engine.hits.values()]
    rows += [(tok, cls, value, "") for tok, cls, value in tokens.rows]
    mapping = laptop.write_map(project, rows)
    report = _write_report(out, project, customer, kind, results, llm=model is not None)
    res = RunResult(files=results, report=report, mapping=mapping)
    if put and written:
        res.put = put_files(project, written, say=say)
    return res


def _counts_text(counts: Counter) -> str:
    return ", ".join("%s %d" % kv for kv in sorted(counts.items()) if kv[1]) or "nothing"


def _write_report(out: Path, project: str, customer: str, kind: str, results: list[FileResult],
                  llm: bool = False) -> Path:
    from awb import cleanlm

    stamp = datetime.now().strftime("%Y-%m-%d-%H%M%S")
    path, n = out / ("clean-report-%s.md" % stamp), 1
    lines = ["# awb clean %s" % stamp, "", "- project: %s" % project, "- customer: %s" % customer,
             "- kind: %s" % kind, "- files: %d" % len(results), "", "| file | read as | state | replaced | removed |",
             "| --- | --- | --- | --- | --- |"]
    for fr in results:
        label = fr.output.name if fr.output else "file %d" % fr.number
        state = fr.state + (" (%s)" % fr.why if fr.why else "")
        lines.append("| %s | %s | %s | %s | %s |" % (label, fr.kind, state, _counts_text(fr.counts),
                                                      _counts_text(fr.removed)))
    if llm:
        lines += ["", "## Local model", ""]
        for fr in results:
            label = fr.output.name if fr.output else "file %d" % fr.number
            lines.append("- %s: %s" % (label, cleanlm.stats_line(fr.llm)))
    lines += ["", "Kinds and counts only. The values and their tokens stay in the vault folder of this laptop."]
    while True:
        try:
            fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL | portable.BINARY, 0o600)
            break
        except FileExistsError:
            n += 1
            path = out / ("clean-report-%s-%d.md" % (stamp, n))
    with os.fdopen(fd, "w", encoding="utf-8", newline="\n") as fh:
        fh.write("\n".join(lines) + "\n")
    return path


# --------------------------------------------------------------------------- the bucket


def _client(what: str = "--put"):
    """His own key from the environment, the bucket awb in eu-de unless the environment names others."""
    from awb import bucket_layout, obs

    ak, sk = (os.environ.get(k) or "" for k in laptop.PUT_ENV)
    if not ak or not sk:
        raise CleanError("%s needs his own key in %s and %s" % ((what,) + laptop.PUT_ENV))
    return obs.Client(os.environ.get("AWB_OBS_BUCKET") or bucket_layout.OWNER_BUCKET, obs.Keys(ak, sk),
                      region=os.environ.get("AWB_OBS_REGION") or bucket_layout.REGION)


def put_files(project: str, files: list[Path], *, client=None, today: date | None = None, say=print) -> list[str]:
    """The clean copies into <YYYY-MM>/<project>/in/: the folder under any month, else a new one under this month
    with its in/ (the results lie flat in the folder, docs/bucket-layout.md). A copy of a name that is in in/ already is not replaced. Returns the keys written."""
    from awb import bucket, bucket_layout, obs

    laptop.customer_of(project)
    files = [Path(f) for f in files]
    for f in files:
        if not is_clean_name(f.name):
            raise CleanError("--put takes the clean copies of awb clean only")
        if f.is_symlink() or not f.is_file():
            raise CleanError("--put needs regular clean copies")
    _refuse_report([Path(f) for f in files])
    # Snapshot before any bucket call so a later link swap cannot send another file.
    try:
        copies = [(f, _regular_bytes(f)) for f in files]
    except OSError:
        raise CleanError("a clean copy could not be read") from None
    c = client or _client()
    try:
        folder = bucket.find_folder(c, project)
        if folder is None:
            folder = bucket_layout.folder_of((today or date.today()).strftime("%Y-%m"), project)
            for key in (folder, folder + bucket_layout.IN):
                if c.head(key) is None:
                    c.put_bytes(key, b"")
            say("bucket: created %s" % folder)
        written = []
        for f, data in copies:
            key = folder + bucket_layout.IN + f.name
            if c.head(key) is not None:
                say("bucket: %s is in %sin/ already, not replaced" % (f.name, folder))
                continue
            ctype = "text/markdown" if f.suffix == ".md" else "text/plain"
            c.put_bytes(key, data, ctype)
            written.append(key)
        say("bucket: %d clean cop%s into %s" % (len(written), "y" if len(written) == 1 else "ies",
                                                 folder + bucket_layout.IN))
        return written
    except (obs.OBSError, bucket.BucketError):
        raise CleanError("the bucket request failed; check the connection and project folder") from None


# --------------------------------------------------------------------------- awb clean update


def _list_count(data: bytes) -> int:
    return sum(1 for line in data.decode("utf-8", errors="replace").splitlines()
               if line.strip() and not line.lstrip().startswith("#"))


def _snapshot(rules: Path, *, dir_fd: int | None = None) -> dict[str, bytes]:
    out = {}
    for name in UPDATE_FILES:
        try:
            out[name] = _regular_bytes(rules / name if dir_fd is None else Path(name), dir_fd=dir_fd)
        except FileNotFoundError:
            out[name] = b""
    return out


def _changes(before: dict[str, bytes], after: dict[str, bytes]) -> list[str]:
    lines = []
    for name in UPDATE_FILES:
        a, b = before.get(name, b""), after.get(name, b"")
        if a == b:
            continue
        old = {x.strip() for x in a.decode("utf-8", "replace").splitlines() if x.strip() and not x.lstrip().startswith("#")}
        new = {x.strip() for x in b.decode("utf-8", "replace").splitlines() if x.strip() and not x.lstrip().startswith("#")}
        lines.append("%s: %d -> %d entries (%d added, %d removed)" % (name, len(old), len(new), len(new - old),
                                                                     len(old - new)))
    return lines


def git_blob_id(data: bytes) -> str:
    return hashlib.sha1(b"blob %d\x00" % len(data) + data).hexdigest()


class _HTTPSRedirect(urllib.request.HTTPRedirectHandler):
    """The repository tree is the trust anchor for blobs, so redirects must keep TLS."""

    def redirect_request(self, req, fp, code, msg, headers, newurl):
        import urllib.parse

        if urllib.parse.urlsplit(newurl).scheme != "https":
            raise CleanError("the public repository redirected outside HTTPS")
        return super().redirect_request(req, fp, code, msg, headers, newurl)


def _fetch(url: str, limit: int = 32 * 1024 * 1024) -> bytes:
    import http.client
    import urllib.error

    req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
    # a fresh opener reads the proxy of the environment as it is now (urlopen keeps the first one it built)
    try:
        with urllib.request.build_opener(_HTTPSRedirect()).open(req, timeout=60) as resp:
            data = resp.read(limit + 1)
    except urllib.error.URLError as err:
        # Preserve the transport exception type without its potentially credential-bearing URL/reason.
        if isinstance(err, urllib.error.HTTPError):
            err.close()
        raise urllib.error.URLError("the public repository request failed") from None
    except (OSError, ValueError, http.client.HTTPException):
        raise CleanError("the public repository request could not be completed") from None
    if len(data) > limit:
        raise CleanError("an answer of the public repository is larger than the limit")
    return data


def _update_git(repo: Path, run=subprocess.run) -> None:
    dirty = run(["git", "-C", str(repo), "status", "--porcelain", "--untracked-files=no"], capture_output=True,
                text=True)
    if dirty.returncode != 0:
        raise CleanError("git cannot read the clone (exit %d)" % dirty.returncode)
    if dirty.stdout.strip():
        raise CleanError("the clone has local changes: commit or drop them, then awb clean update")
    got = run(["git", "-C", str(repo), "pull", "--ff-only", "--quiet", PUBLIC_REPO, PUBLIC_BRANCH],
              capture_output=True, text=True)
    if got.returncode != 0:
        raise CleanError("git pull --ff-only of the public repository failed (exit %d)" % got.returncode)


def _update_https(rules: Path, fetch=_fetch, *, dir_fd: int | None = None) -> str | None:
    """Returns the sha of the tree the lists were checked against, when the answer names it."""
    try:
        tree = jsonlimit.loads(fetch(TREE_URL).decode("utf-8"))
    except (ValueError, UnicodeError, RecursionError):
        raise CleanError("the public repository tree is not valid JSON") from None
    if (not isinstance(tree, dict) or tree.get("truncated", False) is not False
            or not isinstance(tree.get("tree"), list)):
        raise CleanError("the public repository tree is malformed or incomplete")
    blobs = {}
    for entry in tree["tree"]:
        if not isinstance(entry, dict) or not isinstance(entry.get("path"), str):
            raise CleanError("the public repository tree has a malformed entry")
        path = entry["path"]
        if path not in {"rules/" + name for name in UPDATE_FILES}:
            continue
        sha = entry.get("sha")
        if (path in blobs or not isinstance(sha, str) or not re.fullmatch(r"[0-9a-f]{40}", sha)
                or entry.get("type", "blob") != "blob" or entry.get("mode", "100644") not in ("100644", "100755")):
            raise CleanError("the public repository tree has an invalid rule entry")
        blobs[path] = sha
    if not blobs:
        raise CleanError("the public repository tree contains no supported lists")
    fresh = {}
    for name in UPDATE_FILES:
        want = blobs.get("rules/" + name)
        if not want:
            continue
        data = fetch(RAW_URL % name)
        if git_blob_id(data) != want:
            raise CleanError("%s does not match the checksum of the repository tree: nothing was changed" % name)
        fresh[name] = data
    staged = []
    try:
        for name, data in fresh.items():
            tmp = ".%s.%s.tmp" % (name, secrets.token_hex(16))
            tmp = rules / tmp if dir_fd is None else Path(tmp)
            fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600, dir_fd=dir_fd)
            staged.append((tmp, name))
            with os.fdopen(fd, "wb") as fh:
                fh.write(data)
                # Installed public lists remain readable by the other local tools.
                os.fchmod(fh.fileno(), 0o644)
        for tmp, name in staged:
            os.replace(tmp, rules / name if dir_fd is None else name, src_dir_fd=dir_fd, dst_dir_fd=dir_fd)
    finally:
        for tmp, _ in staged:
            try:
                os.unlink(tmp, dir_fd=dir_fd)
            except FileNotFoundError:
                pass
    sha = tree.get("sha")
    return sha if isinstance(sha, str) else None


def update(rules: Path | None = None, *, run=subprocess.run, fetch=_fetch) -> list[str]:
    """`awb clean update`: the lists of public terms from the public repository. Returns the lines of what changed."""
    from awb import cleanupdate, patterns

    rules = Path(rules or patterns.RULES_DIR)
    repo = rules.parent
    _no_links(rules)
    if portable.windows():
        return _update_windows(rules, run=run, fetch=fetch)
    try:
        fd = os.open(rules, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
        try:
            # Lock the directory inode, not a replaceable lock file. Independent runs serialize the full update.
            portable.lock(fd)
            before = _snapshot(rules, dir_fd=fd)
            if (repo / ".git").exists():
                _no_links(repo / ".git")
            old = cleanupdate.version(rules)
            if (repo / ".git").exists():
                _update_git(repo, run=run)
                how = "git pull --ff-only of %s" % PUBLIC_REPO
            else:
                tree_sha = _update_https(rules, fetch=fetch, dir_fd=fd)
                cleanupdate.write_stamp(rules, tree_sha, fetch, dir_fd=fd)
                how = "download over HTTPS, checked against the blob ids of the repository tree"
            changed = _changes(before, _snapshot(rules, dir_fd=fd))
            new = cleanupdate.version(rules)
        finally:
            os.close(fd)
    except OSError as err:
        import urllib.error

        if isinstance(err, urllib.error.URLError):
            raise
        raise CleanError("the rule lists could not be read or updated safely") from None
    moved = ("version: updated %s -> %s" % (cleanupdate.short(old), cleanupdate.short(new)) if old != new
             else "version: still %s" % cleanupdate.short(new))
    return ["update: %s" % how, moved] + (changed or ["the lists are up to date: nothing changed"])


def _update_windows(rules: Path, *, run=subprocess.run, fetch=_fetch) -> list[str]:
    """`awb clean update` on Windows (B-138): Windows cannot open or lock a folder, so a lock file of the laptop
    folder serializes the runs. A clone is pulled ff-only as on Linux; a pip install is installed again from the zip
    of the commit of the public main (awb/cleanupdate.py, update_pip), with the same version line and counts."""
    import urllib.error

    from awb import cleanupdate

    repo = rules.parent
    try:
        home = cleanupdate._home()
        fd = os.open(home / cleanupdate.RULES_LOCK, os.O_RDWR | os.O_CREAT | portable.BINARY, 0o600)
        try:
            portable.lock(fd)
            before = _snapshot(rules)
            old = cleanupdate.version(rules)
            if (repo / ".git").exists():
                _no_links(repo / ".git")
                _update_git(repo, run=run)
                how = "git pull --ff-only of %s" % PUBLIC_REPO
            else:
                how = cleanupdate.update_pip(rules, fetch=fetch, run=run)
            changed = _changes(before, _snapshot(rules))
            new = cleanupdate.version(rules)
        finally:
            os.close(fd)
    except OSError as err:
        if isinstance(err, urllib.error.URLError):
            raise
        raise CleanError("the rule lists could not be read or updated safely") from None
    moved = ("version: updated %s -> %s" % (cleanupdate.short(old), cleanupdate.short(new)) if old != new
             else "version: still %s" % cleanupdate.short(new))
    return ["update: %s" % how, moved] + (changed or ["the lists are up to date: nothing changed"])


# --------------------------------------------------------------------------- awb clean doctor

PROXY_VARS = ("HTTPS_PROXY", "https_proxy", "HTTP_PROXY", "http_proxy", "NO_PROXY", "no_proxy")
CA_BUNDLE = "/etc/ssl/certs/ca-certificates.crt"
FIX_UNREACHABLE = ("the proxy cannot be reached: check the host and port in HTTPS_PROXY and https_proxy (ask IT for "
                   "the proxy of the office network and of the VPN)")
FIX_NO_ROUTE = ("no direct way out: this network needs a proxy, export HTTPS_PROXY and https_proxy (the proxy "
                "section of the WSL guide)")
FIX_LOGIN = ("the proxy wants a login: put user and password into the proxy URL for this shell only "
             "(read -s, the WSL guide), never into a file")
FIX_TLS = ("TLS verification failed: a TLS-inspecting corporate proxy. Copy its root certificate (.crt, PEM) to "
           "/usr/local/share/ca-certificates/, run sudo update-ca-certificates, and if Python still fails export "
           "SSL_CERT_FILE=%s" % CA_BUNDLE)


FIX_TLS_WINDOWS = ("TLS verification failed: Python on Windows trusts the Windows certificate store, so the root "
                   "certificate of the TLS-inspecting corporate proxy is missing there: ask IT to roll it out, or "
                   "import its .crt with certmgr.msc into Trusted Root Certification Authorities of your user")
FIX_NO_ROUTE_WINDOWS = ("no direct way out: this network needs a proxy, set it in Windows Settings, Network, Proxy, or "
                        "for this PowerShell only $env:HTTPS_PROXY = \"http://HOST:PORT\"")
FIX_LOGIN_WINDOWS = ("the proxy wants a login: put user and password into the proxy URL of $env:HTTPS_PROXY for this "
                     "PowerShell only, never into a file or setx")
FIX_UNREACHABLE_WINDOWS = ("the proxy cannot be reached: check the host and port of the proxy in Windows Settings, "
                           "Network, Proxy and in HTTPS_PROXY (ask IT for the proxy of the office network and of the "
                           "VPN)")
MODEL_HINT = ("in GPT4All open Settings, Application, tick Enable Local API Server (port 4891), download one small "
              "model and leave GPT4All running; another server: AWB_CLEAN_LLM_URL")


def proxy_host(value: str | None) -> str:
    """The host and port of a proxy URL, never the user or the password in it."""
    import urllib.parse

    if not value:
        return "not set"
    try:
        if re.search(r"[\s\\\x00-\x1f\x7f]", value):
            return "set, not a URL"
        u = urllib.parse.urlsplit(value if "://" in value else "http://" + value)
        host = u.hostname
        port = u.port
        if (u.scheme not in ("http", "https") or not host or u.path not in ("", "/") or u.query or u.fragment
                or not re.fullmatch(r"[a-zA-Z0-9.:-]+", host)):
            return "set, not a URL"
    except ValueError:
        return "set, not a URL"
    login = " (with a login)" if u.username or u.password else ""
    return "%s%s%s" % (host, ":%d" % port if port else "", login)


def _proxy_bypass(value: str | None) -> str:
    """Only the conventional public loopback bypasses are safe to echo."""
    if not value:
        return "not set"
    if all(part.strip() in ("localhost", "127.0.0.1", "::1", "[::1]") for part in value.split(",")) \
            and not re.search(r"[\x00-\x1f\x7f]", value):
        return value
    return "set (private bypass list)"


def classify(err: BaseException) -> str:
    """The fix for the failure of one doctor request. Never the text of the error: it can carry the proxy URL."""
    import ssl
    import urllib.error

    reason = getattr(err, "reason", err) if isinstance(err, urllib.error.URLError) else err
    text = str(reason)
    win = portable.windows()
    if isinstance(reason, ssl.SSLCertVerificationError) or "CERTIFICATE_VERIFY_FAILED" in text:
        return FIX_TLS_WINDOWS if win else FIX_TLS
    if "407" in text:
        return FIX_LOGIN_WINDOWS if win else FIX_LOGIN
    proxied = any(os.environ.get(k) for k in PROXY_VARS[:4]) or (win and bool(_system_proxy()))
    if win:
        return FIX_UNREACHABLE_WINDOWS if proxied else FIX_NO_ROUTE_WINDOWS
    if isinstance(reason, (ConnectionRefusedError, TimeoutError, OSError)) or "timed out" in text:
        return FIX_UNREACHABLE if proxied else FIX_NO_ROUTE
    return FIX_UNREACHABLE if proxied else FIX_NO_ROUTE


def _system_proxy() -> str | None:
    """The https proxy urllib uses: the environment, else on Windows the proxy of Windows Settings (the registry)."""
    try:
        got = urllib.request.getproxies()
    except Exception:  # noqa: BLE001 - a doctor line, never a crash
        return None
    return got.get("https") or got.get("http") or None


def doctor_targets() -> list[tuple[str, str]]:
    from awb import bucket_layout, obs

    region = os.environ.get("AWB_OBS_REGION") or bucket_layout.REGION
    if not re.fullmatch(r"[a-z]{2}-[a-z]{2,12}[0-9]?", region):
        raise CleanError("AWB_OBS_REGION is not a region code")
    return [("object storage %s" % region, "https://obs.%s.%s/" % (region, obs.DOMAIN)),
            ("github.com", "https://github.com/")]


def windows_home_line() -> str:
    """Where the laptop folder is and what keeps it private on Windows, which has no folder modes (B-138)."""
    home = laptop.home()
    where = "%s (%s)" % (home, "AWB_LAPTOP_HOME" if os.environ.get(laptop.HOME_ENV) else "%USERPROFILE%\\awb-laptop")
    state = "there" if home.is_dir() else "not there yet, awb clean init makes it"
    profile = os.environ.get("USERPROFILE") or str(Path.home())
    try:
        inside = home.resolve().is_relative_to(Path(profile).resolve())
    except (OSError, ValueError):
        inside = False
    if inside:
        return ("laptop home: %s, %s; Windows has no folder modes (700, 600 change nothing there): the ACL of your "
                "user profile keeps the vault folder to your user" % (where, state))
    return ("laptop home: %s, %s; it is NOT under your user profile, so no profile ACL keeps the vault folder to your "
            "user: set AWB_LAPTOP_HOME under %%USERPROFILE%% or unset it" % (where, state))


def words_line() -> str:
    """Whether the long German word list is on this laptop: without it more plain nouns go as names."""
    from awb import dewords

    s = dewords.status()
    if s["present"]:
        return "German word list: %d words" % s["words"]
    return ("German word list: absent, the short list alone and no search for a lone word no list knows; copy "
            "/etc/awb/rules-local/de-words.txt of the Workbench host to %s" % dewords.laptop_file())


def poppler_lines() -> list[str]:
    """One line per poppler tool awb clean uses (where it was found) and the hint when one is missing."""
    found = {name: portable.poppler(name) for name in portable.POPPLER_TOOLS}
    folder = os.environ.get(portable.POPPLER_ENV)
    lines = ["poppler: %s" % ", ".join("%s %s" % (n, "found" if p else "MISSING") for n, p in found.items())
             + (" (AWB_POPPLER is set)" if folder else " (on PATH; AWB_POPPLER not set)")]
    if not all(found.values()):
        lines.append(portable.poppler_hint())
    return lines


def awb_path_line() -> str:
    """Whether PowerShell finds awb.exe of this install (Windows): the Scripts folder of the install on PATH, and no
    other awb.exe before it."""
    import shutil

    scripts = laptop.scripts_dir()
    exe = scripts / "awb.exe"
    found = shutil.which("awb")
    same = bool(found) and os.path.normcase(os.path.normpath(os.path.dirname(found))) == os.path.normcase(
        os.path.normpath(str(scripts)))
    if found and not same:
        return ("awb.exe: PATH finds another awb first (%s), not the one of this install (%s): an older install; "
                "remove it or put the folder of this install first (awb clean shell prints the line)"
                % (found, exe))
    if found or laptop._on_path(scripts):
        return "awb.exe: on PATH (%s)" % scripts
    return ("awb.exe: NOT on PATH: PowerShell does not find awb, because %s is not in PATH; fix: py -m awb clean "
            "shell prints the line that adds it, then open a new PowerShell window (until then every command "
            "works as py -m awb ...)" % scripts)


def model_lines(url: str | None = None, opener=None, timeout: float = 5.0) -> list[str]:
    """The local model of --llm: GET <server>/v1/models on loopback, never through a proxy, and the model names it
    lists (the names of public models, cut to plain characters), or the hint to switch the API server on."""
    import urllib.parse

    from awb import cleanlm

    try:
        chat = cleanlm.check_url(url or os.environ.get(cleanlm.URL_ENV) or cleanlm.DEFAULT_URL)
    except cleanlm.LLMError:
        return ["local model: AWB_CLEAN_LLM_URL is not a loopback URL, awb clean --llm refuses it"]
    u = urllib.parse.urlsplit(chat)
    base = "%s://%s" % (u.scheme, u.netloc)
    models_url = base + "/v1/models"
    opener = opener or urllib.request.build_opener(urllib.request.ProxyHandler({}))
    try:
        with opener.open(urllib.request.Request(models_url, headers={"User-Agent": USER_AGENT}),
                         timeout=timeout) as resp:
            data = jsonlimit.loads(resp.read(cleanlm.MAX_ANSWER).decode("utf-8"))
        names = [str(m.get("id")) for m in data.get("data", []) if isinstance(m, dict) and m.get("id")]
    except Exception:  # noqa: BLE001 - every failure gets the hint, never its text
        return ["local model: no answer at %s; %s" % (models_url, MODEL_HINT)]
    names = [re.sub(r"[^\w .:+()/-]", "", n)[:80] for n in names][:20]
    if not names:
        return ["local model: %s answers but lists no model; download one small model in GPT4All" % models_url]
    lines = ["local model: %s answers, models: %s" % (models_url, "; ".join(names))]
    want = os.environ.get(cleanlm.MODEL_ENV) or cleanlm.DEFAULT_MODEL
    if want not in names:
        how = ('the line export AWB_CLEAN_LLM_MODEL="NAME" in ~/.zshrc' if portable.mac()
               else 'setx AWB_CLEAN_LLM_MODEL "NAME"')
        lines.append("local model: awb clean --llm asks for the model %s, which is not among them: set "
                     "AWB_CLEAN_LLM_MODEL to one of the names above (%s, then open a new terminal)"
                     % (re.sub(r"[^\w .:+()/-]", "", want)[:80], how))
    return lines


def doctor(opener=None, model_opener=None) -> tuple[list[str], int]:
    """`awb clean doctor`: the proxy settings and one HEAD request to each target through the environment's proxy.
    On Windows also Python, the install, the laptop home and its ACL, poppler, the proxy of Windows Settings and the
    local model of --llm (B-138); on macOS the same without the proxy of the system. Returns the lines and the exit
    code (0 all reachable, 1 a target failed)."""
    import platform
    import urllib.error

    from awb import cleanupdate

    win = portable.windows()
    lines = []
    if win:
        lines.append("python: %s" % platform.python_version())
        lines.append("install: %s" % ("a git clone" if cleanupdate.is_clone() else
                                      "pip%s (awb clean update installs the public main again)"
                                      % (" --user" if cleanupdate.user_install() else "")))
        lines.append(windows_home_line())
        lines.append(awb_path_line())
        lines.extend(poppler_lines())
    elif portable.mac():
        home = laptop.home()
        lines.append("python: %s" % platform.python_version())
        lines.append("laptop home: %s, %s" % (home, "there" if home.is_dir() else
                                              "not there yet, awb clean init makes it"))
        lines.extend(poppler_lines())
    lines.append(words_line())
    if win or portable.mac() or os.environ.get("AWB_REPO"):
        from awb import cleanlm

        lines.append(cleanlm.pack_line())
    lines += ["%s: %s" % (k, proxy_host(os.environ.get(k)) if "NO_PROXY" not in k.upper()
                          else _proxy_bypass(os.environ.get(k))) for k in PROXY_VARS]
    if win:
        lines.append("proxy in use (environment, else Windows Settings): %s" % proxy_host(_system_proxy()))
    if os.environ.get("SSL_CERT_FILE"):
        lines.append("SSL_CERT_FILE: set")
    hint = laptop.shell_hint()
    if hint:
        lines.append(hint)
    code = EXIT_OK
    try:
        targets = doctor_targets()
    except CleanError as err:
        lines.append(str(err))
        return lines, EXIT_ERROR
    try:
        opener = opener or urllib.request.build_opener()
    except (OSError, ValueError):
        lines.append("the proxy settings could not be read")
        return lines, EXIT_ERROR
    for label, url in targets:
        req = urllib.request.Request(url, method="HEAD", headers={"User-Agent": USER_AGENT})
        try:
            with opener.open(req, timeout=20) as resp:
                lines.append("%s: reachable (HTTP %d)" % (label, resp.status))
        except urllib.error.HTTPError as err:
            if err.code == 407:
                lines.append("%s: failed, %s" % (label, FIX_LOGIN_WINDOWS if win else FIX_LOGIN))
                code = EXIT_HELD
            else:
                lines.append("%s: reachable (HTTP %d)" % (label, err.code))
            err.close()
        except Exception as err:  # noqa: BLE001 - every failure gets its fix, never its text
            lines.append("%s: failed, %s" % (label, classify(err)))
            code = EXIT_HELD
    if win or portable.mac():
        lines.extend(model_lines(opener=model_opener))
    return lines, code


# --------------------------------------------------------------------------- the command


def _parser_files():
    from awb.cli import SafeParser

    ap = SafeParser(prog="awb clean", description="Clean project material on the laptop, offline: docs (office "
                    "and pdf files) or logs (logs, configs, tickets); also awb clean use tcp-xxxx, put, serve, "
                    "register CUST-XXXX, init, shell, fetch, report, inventory, layout, files, teach, measure, update, apt-hook "
                    "and doctor.")
    ap.add_argument("files", nargs="+", metavar="FILE", help="the files to clean, or a folder for the files in it; "
                    "the originals are never changed")
    ap.add_argument("--project", default=None, metavar="tcp-xxxx", help="the project code (default: the work "
                    "folder of the current directory, else the project of awb clean use); its customer is CUST- and "
                    "the four characters")
    ap.add_argument("--kind", default=None, choices=KINDS, help="docs: body text of documents, logos, properties, "
                    "headers, footers and comments out, names wiped; logs: users, hosts, addresses and secrets wiped, "
                    "technical words kept, no name guessed (default: logs for a .log file, docs for any other)")
    ap.add_argument("--out", default=None, metavar="DIR", help="the folder of the clean copies (default: clean/ of "
                    "the work folder; with --project ./clean/)")
    ap.add_argument("--put", action="store_true", help="put the clean copies into <YYYY-MM>/tcp-xxxx/in/ of the "
                    "bucket awb with the key of AWB_OBS_AK and AWB_OBS_SK")
    ap.add_argument("--llm", nargs="?", const="", default=None, metavar="URL", help="a second pass of a docs run by "
                    "a local model that proposes the names the rules missed (default URL "
                    "http://localhost:4891/v1/chat/completions of GPT4All, else AWB_CLEAN_LLM_URL; the model "
                    "AWB_CLEAN_LLM_MODEL); loopback only, no proxy")
    return ap


def _fetch_main(argv: list[str]) -> int:
    from awb import cleanfetch
    from awb.cli import SafeParser

    ap = SafeParser(prog="awb clean fetch", description="The finished files of out/ of a project from the bucket "
                    "into a folder of this laptop, with the key of AWB_OBS_AK and AWB_OBS_SK; in/ is never touched.")
    ap.add_argument("project", metavar="tcp-xxxx", nargs="?", default=None,
                    help="the project (default: the work folder of the current directory, else awb clean use)")
    ap.add_argument("--to", default=None, metavar="DIR", help="the folder (default: the one saved with --save)")
    ap.add_argument("--save", action="store_true", help="keep --to as the default folder")
    ap.add_argument("--again", action="append", default=[], metavar="NAME",
                    help="fetch the file NAME of out/ again although it was fetched; a local file of that name stays "
                         "and the new one gets a (2) name (repeatable)")
    try:
        args = ap.parse_args(argv)
    except SystemExit as exc:
        return 0 if exc.code in (0, None) else EXIT_ERROR
    if args.save and not args.to:
        print("awb clean fetch: --save goes with --to DIR", file=sys.stderr)
        return EXIT_ERROR
    try:
        project, source = laptop.resolve_project(args.project)
        print(_project_line(project, source))
        failed = cleanfetch.fetch(project, Path(windows_path(args.to)) if args.to else None, save=args.save,
                                  again=args.again)
    except (laptop.LaptopError, CleanError, cleanfetch.FetchError) as err:
        print("awb clean fetch: %s" % err, file=sys.stderr)
        return EXIT_ERROR
    except OSError as err:
        print("awb clean fetch: %s (operating system error)" % type(err).__name__, file=sys.stderr)
        return EXIT_ERROR
    return EXIT_HELD if failed else EXIT_OK


def _report_main(argv: list[str]) -> int:
    from awb import cleanreport
    from awb.cli import SafeParser

    ap = SafeParser(prog="awb clean report", description="The codes file of the report workbook (reports/projects.csv "
                    "of the bucket) and the KPI file (reports/projects-kpi.csv) into the report folder, with the key "
                    "of AWB_OBS_AK and AWB_OBS_SK; the sha256 of each sidecar is checked, the file before is kept as "
                    "projects.previous.csv and projects-kpi.previous.csv. It never uploads.")
    ap.add_argument("--dir", default=None, metavar="DIR", help="the report folder (default: the one saved with "
                    "--save), for example \"C:\\Users\\<you>\\awb-report\"")
    ap.add_argument("--save", action="store_true", help="keep --dir as the report folder")
    try:
        args = ap.parse_args(argv)
    except SystemExit as exc:
        return 0 if exc.code in (0, None) else EXIT_ERROR
    if args.save and not args.dir:
        print("awb clean report: --save goes with --dir DIR", file=sys.stderr)
        return EXIT_ERROR
    try:
        folder = Path(windows_path(args.dir)) if args.dir else None
        cleanreport.fetch(folder, save=args.save)
        cleanreport.fetch_kpi(folder)
    except cleanreport.Held as err:
        print("awb clean report: %s" % err, file=sys.stderr)
        return EXIT_HELD
    except (CleanError, cleanreport.ReportError) as err:
        print("awb clean report: %s" % err, file=sys.stderr)
        return EXIT_ERROR
    except OSError as err:
        print("awb clean report: %s (operating system error)" % type(err).__name__, file=sys.stderr)
        return EXIT_ERROR
    return EXIT_OK


def _inventory_main(argv: list[str]) -> int:
    from awb import cleaninventory, inventory
    from awb.cli import SafeParser

    ap = SafeParser(prog="awb clean inventory", description="The files under the folders you name, without their "
                    "content: the full list with the real paths stays in the vault folder of this laptop, the coded "
                    "copy (paths coded or [withheld], suffix, size, mtime, sha256, md5) is for the move plan.")
    ap.add_argument("roots", nargs="+", metavar="ROOT", help="the folders to list, Windows paths accepted")
    ap.add_argument("--project", default=None, metavar="tcp-xxxx", help="the project of every file listed "
                    "(default none: the plan assigns by hash)")
    ap.add_argument("--label", default=None, metavar="LABEL", help="one word for the file name of the coded copy, "
                    "checked like a path")
    ap.add_argument("--put", action="store_true", help="send the coded copy to reports/inventory/ of the bucket awb "
                    "with the key of AWB_OBS_AK and AWB_OBS_SK")
    ap.add_argument("--include-onedrive", action="store_true", help="take a root under OneDrive (hashing downloads "
                    "its cloud-only files)")
    try:
        args = ap.parse_args(argv)
    except SystemExit as exc:
        return 0 if exc.code in (0, None) else EXIT_ERROR
    try:
        res = cleaninventory.run([Path(windows_path(r)) for r in args.roots], project=args.project,
                                 label=args.label, put=args.put, include_onedrive=args.include_onedrive)
    except (laptop.LaptopError, CleanError, cleaninventory.InventoryError, inventory.InventoryError) as err:
        print("awb clean inventory: %s" % err, file=sys.stderr)
        return EXIT_ERROR
    except OSError as err:
        print("awb clean inventory: %s (operating system error)" % type(err).__name__, file=sys.stderr)
        return EXIT_ERROR
    print("\n".join(cleaninventory.summary(res)))
    if not args.put:
        print("next: --put sends the coded copy for the move plan")
    return EXIT_OK


def main(argv: list[str] | None = None) -> int:
    from awb import register
    from awb.cli import SafeParser

    argv = list(sys.argv[1:] if argv is None else argv)
    from awb import cleanupdate

    portable.utf8_console()                             # a cp1252 console of Windows never crashes on a character
    try:
        cleanupdate.banner(argv)
    except Exception:  # noqa: BLE001 - the version line never stops a command
        pass
    try:
        if argv[:1] == ["register"]:
            ap = SafeParser(prog="awb clean register", description="Type the written forms of a customer once, on "
                            "this laptop only.")
            ap.add_argument("customer", metavar="CUST-XXXX|tcp-xxxx")
            args = ap.parse_args(argv[1:])
            cust = args.customer if not codes.is_project_code(args.customer) else laptop.customer_of(args.customer)
            laptop.ask_forms(cust)
            return EXIT_OK
        if argv[:1] == ["init"]:
            SafeParser(prog="awb clean init", description="The folders of the laptop.").parse_args(argv[1:])
            print("\n".join(laptop.init_lines()))
            return EXIT_OK
        if argv[:1] == ["shell"]:
            SafeParser(prog="awb clean shell", description="The PATH line of ~/.local/bin and the source line of "
                       "~/.config/winrelay.sh: a marked block in ~/.bashrc and, when ~/.oh-my-zsh exists, the file "
                       "awb.zsh of its custom folder; ~/.zshrc is never touched. Also the start of awb clean update "
                       "--boot at the first shell after a boot (a second block, awb-update.zsh), in the background "
                       "with a timeout of 60 s. On Windows it prints the PowerShell lines of the user PATH (the "
                       "Scripts folder of awb.exe) and of AWB_POPPLER and writes nothing.").parse_args(argv[1:])
            if portable.windows():
                print("\n".join(laptop.powershell_lines()))
                return EXIT_OK
            print("\n".join(laptop.shell_setup() + cleanupdate.boot_setup()))
            return EXIT_OK
        if argv[:1] == ["apt-hook"]:
            return cleanupdate.apt_hook_main(argv[1:])
        if argv[:1] == ["doctor"]:
            SafeParser(prog="awb clean doctor", description="The proxy settings and whether the object storage and "
                       "github.com can be reached through them, with the fix when not, and how many commits this "
                       "install is behind the public main. On Windows also Python, the install, the laptop home, the "
                       "poppler tools, the proxy of Windows Settings and the local model of --llm (GET "
                       "http://localhost:4891/v1/models); on macOS also Python, the laptop home, poppler and the "
                       "local model.").parse_args(argv[1:])
            lines, code = doctor()
            lines.append(cleanupdate.behind_line())
            print("\n".join(lines))
            return code
        if argv[:1] == ["fetch"]:
            return _fetch_main(argv[1:])
        if argv[:1] == ["report"]:
            return _report_main(argv[1:])
        if argv[:1] == ["inventory"]:
            return _inventory_main(argv[1:])
        if argv[:1] == ["use"]:
            return _use_main(argv[1:])
        if argv[:1] == ["layout"]:
            return _layout_main(argv[1:])
        if argv[:1] == ["files"]:
            from awb import cleanfiles

            return cleanfiles.main(argv[1:])
        if argv[:1] == ["put"]:
            return _put_main(argv[1:])
        if argv[:1] == ["teach"]:
            from awb import cleanlm

            return cleanlm.teach_main(argv[1:])
        if argv[:1] == ["measure"]:
            from awb import cleanlm

            return cleanlm.measure_main(argv[1:])
        if argv[:1] == ["serve"]:
            return _serve_main(argv[1:])
        if argv[:1] == ["update"]:
            ap = SafeParser(prog="awb clean update", description="The lists of public terms (and the clone) from "
                            "the public repository, ff-only: local changes are never touched. A pip install on "
                            "Windows is installed again from the zip of the public main (py -m pip).")
            mode = ap.add_mutually_exclusive_group()
            mode.add_argument("--boot", action="store_true", help="the start after a boot: once per boot (boot id "
                              "against ~/awb-laptop/boot-update.id), the result printed once by the next command")
            mode.add_argument("--quiet", action="store_true", help="the apt hook: no output, exit 0, the result "
                              "printed once by the next command and in ~/awb-laptop/update.log")
            args = ap.parse_args(argv[1:])
            if args.boot:
                return cleanupdate.boot()
            if args.quiet:
                return cleanupdate.run_quiet("apt")
            try:
                print("\n".join(update()))
            except CleanError as err:
                print("awb clean update: refused: %s; nothing changed, still on %s"
                      % (err, cleanupdate.short(cleanupdate.version())), file=sys.stderr)
                return EXIT_ERROR
            return EXIT_OK
        args = _parser_files().parse_args(argv)
    except SystemExit as exc:
        return 0 if exc.code in (0, None) else EXIT_ERROR
    except (laptop.LaptopError, CleanError, register.RegisterError) as err:
        print("awb clean: %s" % err, file=sys.stderr)
        return EXIT_ERROR
    except OSError as err:
        print("awb clean: %s (operating system error)" % type(err).__name__, file=sys.stderr)
        return EXIT_ERROR
    model = None
    if args.llm is not None:
        from awb import cleanlm

        try:
            model = cleanlm.Model(args.llm or None)      # the loopback check, before anything is read or sent
        except cleanlm.LLMError as err:
            print("awb clean: %s" % err, file=sys.stderr)
            return EXIT_ERROR
    try:
        project, source = laptop.resolve_project(args.project)
        files = expand_files(args.files)
        if args.out:
            out = Path(windows_path(args.out))
        elif source == "--project":
            out = Path.cwd() / "clean"                        # as before LC4
        else:
            out = laptop.clean_dir(project)
        print(_project_line(project, source))
        customer = laptop.customer_of(project)
        if not laptop.known(customer) and _interactive():
            print("%s is not registered on this laptop yet." % customer)
            laptop.ask_forms(customer, tty=True)
        started = time.monotonic()
        runs = run_files(files, project, args.kind, out, put=args.put, llm=model)
    except (laptop.LaptopError, CleanError, register.RegisterError) as err:
        print("awb clean: %s" % err, file=sys.stderr)
        return EXIT_ERROR
    except OSError as err:
        print("awb clean: %s (operating system error)" % type(err).__name__, file=sys.stderr)
        return EXIT_ERROR
    ok, copies = True, 0
    for kind, how, res in runs:
        print("kind: %s (%s)" % (kind, how))
        for fr in res.files:
            label = fr.output.name if fr.output else "file %d" % fr.number
            print("%s: %s; replaced %s; removed %s%s" % (label, fr.state, _counts_text(fr.counts),
                                                         _counts_text(fr.removed), " (%s)" % fr.why if fr.why else ""))
        print("clean copies: %d of %d in %.1f s; report %s" % (len(res.outputs), len(res.files),
                                                               time.monotonic() - started, res.report.name))
        ok = ok and all(fr.output for fr in res.files)
        copies += len(res.outputs)
        if model is not None and kind == "logs":
            print("local model: no pass on a logs run (no name is guessed in logs)")
    if model is not None and model.sent:
        print("local model: %d piece%s sent, %d missed (the rules alone for those)"
              % (model.sent, "" if model.sent == 1 else "s", model.missed))
        if model.missed >= model.sent:
            # never a run that looks like a model pass when the model said nothing (the measure of 2026-12-22)
            print("local model: NO piece was answered, the copies are the rules alone; awb clean doctor names the "
                  "local server and its models")
    if copies and not args.put:
        print("next: awb clean put sends the %d clean cop%s of this run" % (copies, "y" if copies == 1 else "ies"))
    return EXIT_OK if ok else EXIT_HELD


def _interactive() -> bool:
    return sys.stdin.isatty() and sys.stdout.isatty()


def _project_line(project: str, source: str) -> str:
    return "project: %s (from %s), customer %s" % (project, source, laptop.customer_of(project))


def run_files(files: list[Path], project: str, kind: str | None, out: Path | None, *, put: bool = False,
              say=print, llm=None) -> list[tuple[str, str, RunResult]]:
    """One call of `awb clean` or of the page: a run per kind (--kind, else the default rule), its reports kept as
    the last run of the project. Returns (kind, how it was chosen, result) per run."""
    if not files:
        raise CleanError("no file given")
    how = "--kind" if kind else None
    runs = []
    for k, group in kind_groups(files, kind):
        res = run(group, project, k, out, put=put, say=say, llm=llm)
        runs.append((k, how or ("a .log file" if k == "logs" else "default for a file not ending in .log"), res))
    laptop.record_run(project, [r.report for _, _, r in runs if r.report is not None])
    return runs


def _use_main(argv: list[str]) -> int:
    from awb.cli import SafeParser

    ap = SafeParser(prog="awb clean use", description="Name the project once: it becomes the current project of "
                    "this laptop and its work folder ~/work/tcp-xxxx is made (with a layout root clean/ of "
                    "<root>/YYYY-MM/tcp-xxxx/ next to private/ and out/); without a code it prints the current one.")
    ap.add_argument("project", metavar="tcp-xxxx", nargs="?", default=None)
    ap.add_argument("--month", default=None, metavar="YYYY-MM", help="the month of a project that has no folder "
                    "under the layout root yet (default: that of its bucket folder, else this month)")
    try:
        args = ap.parse_args(argv)
    except SystemExit as exc:
        return 0 if exc.code in (0, None) else EXIT_ERROR
    try:
        if not args.project:
            project, source = laptop.resolve_project(None)
            print(_project_line(project, source))
            return EXIT_OK
        laptop.customer_of(args.project)
        month, note = args.month, None
        if laptop.layout_root() is not None and laptop.layout_project(args.project) is None and not month:
            month, note = _bucket_month(args.project)
        folder = laptop.use(args.project, month)
    except (laptop.LaptopError, CleanError) as err:
        print("awb clean use: %s" % err, file=sys.stderr)
        return EXIT_ERROR
    except OSError as err:
        print("awb clean use: %s (operating system error)" % type(err).__name__, file=sys.stderr)
        return EXIT_ERROR
    customer = laptop.customer_of(args.project)
    print(_project_line(args.project, "awb clean use"))
    print("folder: %s" % folder)
    if note:
        print(note)
    print("customer: %s" % ("registered on this laptop" if laptop.known(customer)
                            else "not registered yet, the first run asks its forms"))
    return EXIT_OK


def _bucket_month(project: str) -> tuple[str | None, str]:
    """The month of the project's bucket folder when his key is set, else None (this month); also the line that
    says which."""
    from awb import bucket, obs

    if not keys_present():
        return None, "month: this month (no key to ask the bucket; --month YYYY-MM names another)"
    try:
        base = bucket.find_folder(_client("awb clean use"), project)
    except (obs.OBSError, bucket.BucketError):
        raise CleanError("the bucket cannot tell the month: give --month YYYY-MM") from None
    if base is None:
        return None, "month: this month (no folder in the bucket yet; --month YYYY-MM names another)"
    return base[:7], "month: %s, that of the bucket folder" % base[:7]


def _layout_main(argv: list[str]) -> int:
    from awb import cleanreport
    from awb.cli import SafeParser

    ap = SafeParser(prog="awb clean layout", description="Set the layout root once: every project then lives in "
                    "<root>/YYYY-MM/tcp-xxxx/ with private/, clean/, out/ and _archive/; without ROOT it prints the "
                    "one set.")
    ap.add_argument("root", nargs="?", default=None, metavar="ROOT", help="the folder, for example \"D:\\Work\"")
    ap.add_argument("--save", action="store_true", help="replace a layout root set before")
    try:
        args = ap.parse_args(argv)
    except SystemExit as exc:
        return 0 if exc.code in (0, None) else EXIT_ERROR
    current = laptop.layout_root()
    if not args.root:
        print("layout root: %s" % current if current else "layout root: not set; awb clean layout ROOT sets it")
        return EXIT_OK
    root = Path(os.path.abspath(Path(windows_path(args.root)).expanduser()))
    refusal = None
    if current is not None and Path(os.path.abspath(current)) != root and not args.save:
        refusal = "a layout root is set already: add --save to replace it"
    elif cleanreport.in_report_folder(root):
        refusal = "the report folder takes projects.csv of awb clean report only: choose another root"
    elif os.path.realpath(root).startswith(os.path.realpath(laptop.home())):
        refusal = "the laptop folder is no layout root: choose another"
    elif root.exists() and (root.is_symlink() or not root.is_dir()):
        refusal = "the root is not a folder"
    elif not root.parent.is_dir():
        refusal = "the folder above the root does not exist"
    if refusal:
        print("awb clean layout: %s" % refusal, file=sys.stderr)
        return EXIT_ERROR
    try:
        root.mkdir(exist_ok=True)
        laptop.save_layout(root)
    except OSError as err:
        print("awb clean layout: %s (operating system error)" % type(err).__name__, file=sys.stderr)
        return EXIT_ERROR
    print("layout root: %s" % root)
    print("a project lives in YYYY-MM/tcp-xxxx/ there with private/, clean/, out/ and _archive/: awb clean use "
          "tcp-xxxx makes them, awb clean fetch lands in out/")
    try:
        old = sorted(d.name for d in laptop.work_root().iterdir()
                     if d.is_dir() and codes.is_project_code(d.name) and d.name.startswith("tcp-"))
    except OSError:
        old = []
    if old:
        print("%d work folder%s under %s stay%s where %s: awb clean inventory and the move plan bring the files "
              "under the layout" % (len(old), "" if len(old) == 1 else "s", laptop.work_root(),
                                     "s" if len(old) == 1 else "", "it is" if len(old) == 1 else "they are"))
    return EXIT_OK


def _put_main(argv: list[str]) -> int:
    from awb.cli import SafeParser

    ap = SafeParser(prog="awb clean put", description="Send the clean copies of the last run of the project (the "
                    "ones its report lists) into <YYYY-MM>/tcp-xxxx/in/ of the bucket, without cleaning again; the "
                    "key of AWB_OBS_AK and AWB_OBS_SK.")
    ap.add_argument("--project", default=None, metavar="tcp-xxxx", help="the project (default: the work folder of "
                    "the current directory, else awb clean use)")
    try:
        args = ap.parse_args(argv)
    except SystemExit as exc:
        return 0 if exc.code in (0, None) else EXIT_ERROR
    try:
        project, source = laptop.resolve_project(args.project)
        print(_project_line(project, source))
        put_last(project)
    except (laptop.LaptopError, CleanError) as err:
        print("awb clean put: %s" % err, file=sys.stderr)
        return EXIT_ERROR
    except OSError as err:
        print("awb clean put: %s (operating system error)" % type(err).__name__, file=sys.stderr)
        return EXIT_ERROR
    return EXIT_OK


def _serve_main(argv: list[str]) -> int:
    from awb import cleanserve
    from awb.cli import SafeParser

    ap = SafeParser(prog="awb clean serve", description="The same flow as a local page on 127.0.0.1: open the URL "
                    "it prints (with its token) in the Windows browser; Ctrl-C ends it.")
    ap.add_argument("--port", type=int, default=cleanserve.DEFAULT_PORT, help="the port (default %d)"
                    % cleanserve.DEFAULT_PORT)
    try:
        args = ap.parse_args(argv)
    except SystemExit as exc:
        return 0 if exc.code in (0, None) else EXIT_ERROR
    return cleanserve.serve(args.port)


if __name__ == "__main__":
    sys.exit(main())
