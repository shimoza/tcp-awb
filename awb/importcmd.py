"""`awb import CODE [FILE...]`: customer material into a project in one command (owner side, T4).

    awb import CODE [FILE...] [--customer CUST-XXXX|new] [--review] [--redo [N]]
    awb import CODE --redo-list

The one door of wipe mode. It takes the FILE arguments, else every new file of the project's in/ and emails/
folders in the owner bucket (emails/ holds the correspondence, the owner's word of 2026-12-11; a file of it keeps
`emails/<name>` as its path in the copy and the report), else every file of the vault inbox, and says how many from where. It runs the intake for the
project's customer: the copies carry the customer as its code and every other name the candidate rules recognise as
a token, nothing stops and no editor opens. It prints the files taken, the copies written, the values wiped per
class, the pictures held and the files withheld, and leaves a notice for the sessions of the project (rulesync).
The command returns 0 when every file came, 1 when the final check withheld a file, 2 when the import did not run
and 3 when a file failed (EXIT_FAILED; a --redo keeps 0 and names the file). Each import has a stamp of its own
(intake.free_stamp): its report, its rows of the intake log, the board step, a retry and --redo mean the same import.

- The customer is the project's. A project without one runs with no customer code: every candidate becomes a token,
  nothing becomes a code and the copies and the public report go to the outbox under the project code. When a
  customer is to be issued, `--customer new` issues CUST- and the four characters of the project code (a random code
  when that one is taken or unsafe); `--customer CUST-XXXX` names one the register knows.
- A customer without an active form in the register is asked for its written forms on the terminal, one per line,
  an empty line ends; they are registered before the intake runs. Nothing is echoed. For a project without a
  customer a first empty line means "no forms": the code is issued without a form.
- `--review` stops once on the candidates and opens the review of `awb register review` (the marks register the
  names, the rest goes to the keep list), then the run goes on in wipe mode.
- `--redo` takes the originals of the customer's last import out of the vault and runs them again under their file
  ids with the keep list of now; the copies replace the earlier ones in the outbox. `--redo STAMP` takes the import
  `--redo-list` shows with that stamp (`2026-11-27-101500`), which lists the customer's imports that wrote copies,
  newest first: number, stamp, time, files and whether it was a folder import, never a name or a path. The stamp
  names the same import whatever came in since; `--redo N` takes line N of the list of now (1 is the newest), and
  an import or a redo in between moves the numbers.

A file whose extraction failed has no copy: its original is in the vault, the import prints "files failed: N, no
copy (F-...)" with `awb import CODE --redo STAMP`, its row stays in `intake-log.md` of the outbox and the owner
status, the board and the console name it (awb/importfail.py). The same file found in in/ again runs again from the
vault under its file id; a file of in/ that imported before is counted in one line, never skipped without a word.
The vault inbox is taken only for the files that did not come from in/ of another project.

A file is known by its content (sha256), never its name, across every import of the project (awb/importdupes.py):
a file whose import gave a copy is not imported again and gets no new file id, it leaves the vault inbox and in/
with one line "already in the project as F-XXXX (import STAMP)"; a file whose import failed runs again under its
file id; two files of the same content in one upload are imported once and the other is named as its duplicate. A
FILE of the command line is only left out, never deleted. A redo prints one line per file with its file id and
state and names another import only for a file that is really missing (no copy).

The report workbook of his laptop (a workbook with both sheets Names and Projects, awb/reportbook.py and
rules/report-workbook.txt) is held: nothing of it is imported, it stays where it is (in/ of the bucket, the vault
inbox or the path given), the run says `file N of M held: the report workbook never leaves the laptop` and he gets
one mail per file to remove it from in/ (`awb import --auto` the same, through its timer).

Refused for the work user with the one line of the work rules (`hold_line`): the forms prompt and the review carry
names. Inside an assistant session of the owner user (UX10, his yes 2026-11-12) two forms run: `awb import CODE
--trusted DIR|FILE...` and `awb import CODE` of the bucket folder in/ (never the vault inbox there); everything else
(--customer, --review, --redo, FILE without --trusted, --trusted without FILE, a customer whose forms are to be typed)
is refused with the same line. A DIR argument takes every regular file of the folder and its subfolders (links and
special files skipped); each copy carries the path of its file below the folder (`- path:`, wiped like the content,
written again by --redo). Nothing here prints a name, a form or a file name.

    awb import --auto

The owner's job of the timer awb-import-auto (seal/setup.sh, every 2 minutes, awb/importauto.py): the new files
of in/ of every active project whose import is not running, the clean copies of `awb clean` with --trusted and any
other file in wipe mode; the originals into the vault and out of in/, the "new input" notice, one log line per run.
An import holds the lock of its project (`<vault>/locks/import-<code>.lock`): a second import of the same project
at the same time is refused with one line.

    awb import --dry-failed [CODE] [--since YYYY-MM-DD] [--file F-XXXX]
    awb import dry-report [CODE]

The dry run of failed imports (awb/dryfailed.py): the intake of now on the vault originals of every file whose
newest row of the intake log has no copy, report only (`dry-failed-STAMP.md` in the outbox, nothing else written or
marked). The deploy wishes one after a change of awb/intake*, awb/extract* or rules/ (`--dry-failed --want`) and the
timer runs it; `awb import dry-report [CODE]` prints the newest report on any side, so development checks a fix
before the owner runs a redo. `--file F-XXXX` also tries a file that imported well (wrong replacements leave no
failure row): its row comes from its import record and says `imported`; every row shows the counts per class its
import replaced and those of now, so a finder fix shows as a drop in its class.

    awb import CODE --paste [--kind mail|transcript|table]

The same door for text he copies from a mail client, a meeting tool or a spreadsheet (`awb/pastein.py`). The text is
read from standard input (a pipe from the clipboard: `pbpaste |`, `wl-paste |` or `xclip -o -selection clipboard |`
or pasted into the terminal and ended with Ctrl-D without an echo) and never printed. It runs through the intake of
the project's customer in wipe mode. A secret refuses the whole paste with its class and line. The copy goes to
the outbox as `mail-<date>-<n>.md`, `transcript-<date>-<n>.md`, `table-<date>-<n>.csv` or `paste-<date>-<n>.md`
(no kind). The paste takes no FILE, --customer, --review or --redo. Refused for the work user and inside an assistant
session with `codes.PASTE_HOLD_LINE`.

The return path of a review round (B-133, awb/putbase.py): the key service records every text a session puts
(`awb xchg put`) in the vault. A text file of the import that comes back from such a put (the same bytes, the same
name with a copy tail and half its lines alike, or most of its lines alike) is diffed against the put: only the
lines the owner changed or added go through the name and secret checks, every other line stays as the project wrote
it, and the copy is the document itself, with no `# F-XXXX` head. The import prints one line per such file and the
public report lists every wiped line with its place against the put. A file that matches no put takes the normal
path.
"""
from __future__ import annotations

import base64
import os
import re
import shutil
import sys
import tempfile
import time
from pathlib import Path

from awb import oserr
from awb import codes, config, intake, register

EXIT_OK, EXIT_HELD, EXIT_ERROR = 0, 1, 2
EXIT_FAILED = 3
"""What the command `awb import` returns when a file of the import failed (no copy, its original is in the vault)
and the rest is in the project; it returned 0. A code of its own: 1 is a file the final check withheld, 2 an import
that did not run. Only the command returns it (`main`), and not for --redo: `run` keeps its result, so the callers inside the Workbench
(the timer job, the automatic redo, `awb start`) go on counting the failed files by LAST_FAILED and one failed file
turns no timer unit red."""


class ImportRefused(Exception):
    """The import cannot run. The message carries codes and counts, never a name."""


def _say(text: str) -> None:
    print(text)


def _progress(text: str) -> None:
    """One progress line on standard error while the import runs (a file id and a time, never a name)."""
    print(text, file=sys.stderr, flush=True)


project_customer_code = intake.project_customer_code


def new_customer(p: config.Paths, code: str) -> tuple[str, bool]:
    """The code of a new customer for project `code`: CUST- and the project's four characters. The project
    exists, so a taken pair is refused: there is no second code to draw. Returns (code, True)."""
    entries = register.load(p.register)
    wanted = project_customer_code(code)
    if not intake.pair_is_free(p, entries, intake._Engine(entries), wanted):
        raise ImportRefused("%s is taken or not safe as a customer code: %s cannot get a customer of its own code"
                            % (wanted, code))
    return wanted, True


def _active_forms(p: config.Paths, customer: str) -> int:
    return sum(1 for e in register.load(p.register) if e.code == customer and e.status == "active")



def hold_line(code: str) -> str:
    """The one line of the work rules for a take or an import a session cannot do: what the owner runs, in his own
    terminal (the work rules hand out nothing else)."""
    return codes.HOLD_LINE % (code if codes.is_project_code(code or "") else "tcp-xxxx")


def paste_hold_line(code: str) -> str:
    """The one line of the work rules for a paste a session cannot take: the paste door the owner runs."""
    return codes.PASTE_HOLD_LINE % (code if codes.is_project_code(code or "") else "tcp-xxxx")


def ask_forms(p: config.Paths, customer: str, read=None, tty=None, allow_none: bool = False) -> int:
    """The written forms of a customer the register does not know yet, typed on the terminal, one per line, an empty
    line ends. Registered one by one; returns how many. Refused without a terminal. With `allow_none` (a project
    without a customer) an empty first line issues the code without a form: its outbox folder counts it as issued."""
    from awb import vault

    if vault.in_assistant_session() or not (tty if tty is not None else (sys.stdin.isatty() and sys.stdout.isatty())):
        raise ImportRefused("%s has no form in the register: run awb import in your own terminal, it asks for the "
                           "written forms" % customer)
    read = read or (lambda: sys.stdin.readline())
    _say("%s has no form in the register yet. Type its written forms in German, in English and in Russian, one per "
         "line: the full name, the short name, an acronym, the Cyrillic spelling; an empty line ends.%s"
         % (customer, " An empty first line issues it without a form." if allow_none else ""))
    added = 0
    while True:
        line = read()
        if not line or not line.strip():
            break
        try:
            register.add(p.register, customer, "CUST", line.rstrip("\r\n"))
            added += 1
        except register.RegisterError:
            _say("that line cannot go into the register (brackets, pipes, hashes or a form it holds already); "
                 "type it again or end with an empty line")
    if not added and not allow_none:
        raise ImportRefused("no form was typed: nothing was imported")
    config.make_dir(p.outbox / customer, 0o750, shared=True)
    _say("registered %d form(s) of %s" % (added, customer) if added else "issued %s without a form" % customer)
    return added


# why the last `_from_bucket` could not read the bucket folder: one line, or empty
BUCKET_CAUSE: list[str] = []


def _from_bucket(p: config.Paths, code: str) -> dict | None:
    """The result of `bucket.fetch` for the project's in/ folder (the new files downloaded into the vault inbox
    under "files"); None when the bucket cannot be read here (no key, no folder)."""
    from awb import bucket, obs

    BUCKET_CAUSE[:] = []
    try:
        c = bucket.client()
        with bucket.import_door():
            return bucket.fetch(p, c, code)
    except bucket.BucketError as err:
        BUCKET_CAUSE.append(" ".join(str(err).split()))        # codes, months and counts only, by its own rule
        return None
    except (obs.OBSError, OSError) as err:
        BUCKET_CAUSE.append(type(err).__name__)
        return None


def bucket_where(code: str, pulled: dict) -> str:
    """Where the files of a fetch came from, by folder: "the bucket folder in/ of tcp-xxxx", the same with emails/,
    or "the bucket folders in/ (2) and emails/ (1) of tcp-xxxx" (the owner's word of 2026-12-11)."""
    folders = {k: int(v) for k, v in (pulled.get("folders") or {}).items() if int(v or 0) > 0}
    if len(folders) > 1:
        return "the bucket folders %s of %s" % (" and ".join("%s (%d)" % kv for kv in folders.items()), code)
    return "the bucket folder %s of %s" % (next(iter(folders), "in/"), code)


def _bucket_lines(code: str, pulled: dict) -> None:
    """What the fetch saw beside the new files, never left unsaid (tcp-6edq 2026-12-02: the same three files put
    again were skipped as known without a word)."""
    again = len(pulled.get("retry") or [])
    known = int(pulled.get("known") or 0) - again
    if known > 0:
        _say("%s: %d file(s) in in/ were imported before (the same name and content) and are not taken again"
             % (code, known))
    if again:
        _say("%s: %d file(s) in in/ were put again after their import failed (%s): they run again from the vault "
             "under their file ids" % (code, again, ", ".join(fid for _, _, fid in pulled["retry"])))
    if pulled.get("get_errors"):
        _say("%s: %d file(s) of in/ could not be downloaded, the next import tries them again"
             % (code, pulled["get_errors"]))


def retry_failed(p: config.Paths, code: str, cust: str, fids: list[str], *, auto: bool = False,
                 project_dir: Path | None = None) -> int:
    """The failed files whose object (or content, awb/importdupes.py) was put into in/ again: each import they belong
    to is redone for these file ids alone, from the originals in the vault. A file id whose newest row of the intake
    log is no failure is left; the age of the failure does not count."""
    from awb import importdupes

    wanted = set(fids) - importdupes.held_pictures(p, cust)      # a held picture is not failed: nothing to redo
    rows = [r for fid, r in importdupes.newest_rows(p, cust).items()
            if fid in wanted and importdupes.failed(r) and r["project"] in (code, "-")]
    out = EXIT_OK
    failed: list[str] = []
    NOT_FOUND.clear()
    for stamp in sorted({r["stamp"] for r in rows}):
        only = {r["file"] for r in rows if r["stamp"] == stamp}
        out = max(out, _take(p, code, [], cust, review=False, redo=stamp, edit=None, confirm=None, trusted=False,
                             auto=auto, project_dir=project_dir, only=only))
        failed += LAST_FAILED          # each run starts its own list: the files of every stamp count, not the last
    LAST_FAILED[:] = list(dict.fromkeys(failed))
    return out


def _last_import(p: config.Paths, customer: str) -> list[tuple[str, Path]]:
    """(file id, original in the vault) of the newest private report of the customer that wrote copies."""
    return _last_report(p, customer)[0]


def _imports(p: config.Paths, customer: str, read=None) -> list[tuple[str, list[tuple[str, Path]], dict[str, str]]]:
    """The customer's imports that wrote copies, newest first: (stamp of the private report, its rows of
    `_last_import`, the relative path of each file of a folder import in its section Paths: file id -> path).
    `read(path)` reads a report (awb.wipelearn.Reports.text keeps each one read once); candidates.read_report when
    it is not given."""
    from awb import candidates

    return list(candidates.import_rows(p, customer, read))


STAMP_RE = re.compile(r"\d{4}-\d{2}-\d{2}-\d{6}")
REDO_STAMP_RE = re.compile(r"\d{4}-\d{2}-\d{2}-\d{6}(?:-[1-9]\d{0,2})?")
"""What --redo takes for a stamp: the stamp of an import, or the name of a report an older release wrote for the
second import of one second (STAMP-2). Since 2026-12-23 every import has a stamp of its own."""


def _last_report(p: config.Paths, customer: str, n: int | str = 1) -> tuple[list[tuple[str, Path]], dict[str, str]]:
    """The rows and paths of the `n`th import of `_imports` (1 = the newest) or of the import whose private report
    has the stamp `n` (a text: it names the same import whatever came in since); empty when there is none."""
    found = _imports(p, customer)
    if isinstance(n, str):
        return next(((rows, paths) for stamp, rows, paths in found if stamp == n), ([], {}))
    if not 1 <= n <= len(found):
        return [], {}
    return found[n - 1][1], found[n - 1][2]


def redo_choice(text: str) -> int | str:
    """The value of --redo: a number of --redo-list (an int) or the stamp of an import (a text)."""
    if REDO_STAMP_RE.fullmatch(text):
        return text
    if re.fullmatch(r"-?\d{1,6}", text):
        return int(text)
    raise ValueError("--redo takes a number or a stamp of --redo-list")


def redo_list(p: config.Paths, customer: str) -> list[str]:
    """One line per import of `_imports`: number, stamp of the report (what `--redo STAMP` takes), its time, files,
    folder import. No name, no path."""
    from awb import when as when_

    out = []
    for i, (stamp, rows, paths) in enumerate(_imports(p, customer), 1):
        t = when_.of_stamp(stamp)          # the stamp is UTC; he reads its German time beside it
        when = when_.full(t) if t else stamp
        out.append("%d  %s  %s  %d file(s)  folder import: %s"
                   % (i, stamp, when, len(rows), "yes" if paths else "no"))
    return out


def _copy_out(p: config.Paths, original: Path, folder: Path) -> Path:
    """A plaintext copy of an original of the vault in `folder` (candidates.copy_out)."""
    from awb import candidates

    return candidates.copy_out(p, original, folder)


def run_redo_list(p: config.Paths, code: str) -> int:
    """`awb import CODE --redo-list`: the lines of `redo_list` for the project's customer (the project code for a
    project without one). Owner side only, like --redo; an assistant session of the owner user may run it (his
    word of 2026-11-28, Q-A of the UX review), the work user never."""
    from awb import projects

    if config.is_work_user():
        raise ImportRefused(hold_line(code))
    if not codes.is_project_code(code or ""):
        raise ImportRefused("a project code reads tcp-xxxx")
    project = next((pr for pr in projects.load(p) if pr.code == code), None)
    if project is None:
        raise ImportRefused("%s is not a project" % code)
    cust = project.customer if project.customer != projects.NO_CUSTOMER else code
    lines = redo_list(p, cust)
    for line in lines:
        print(line)
    if not lines:
        _say("%s has no import to redo" % cust)
    return EXIT_OK


def session_may(files: list[Path], *, customer: str | None, review: bool, redo: bool, trusted: bool,
                pulled: bool = False, auto: bool = False) -> bool:
    """What an assistant session of the owner user may import (UX10, his yes 2026-11-12): files it vouches for with
    --trusted, or the bucket folder in/ of the project; since his word of 2026-11-28 (Q-A of the UX review) also a
    redo of an earlier import, alone: no file, no --trusted (no name is typed, the originals stay in the vault).
    Never a customer, the review or the timer's job."""
    if customer or review or auto:
        return False
    if redo:
        return not files and not trusted
    if files:
        return trusted or pulled
    return not trusted


def run(p: config.Paths, code: str, files: list[Path], *, customer: str | None = None, review: bool = False,
        redo: bool = False, read=None, tty=None, edit=None, confirm=None, trusted: bool = False,
        auto: bool = False, pulled: bool = False, paths: dict | None = None, origins: dict | None = None,
        retry: list[str] | None = None, only: list[str] | None = None) -> int:
    """`pulled`: the files came from the bucket folder in/ (awb start), not from the command line. `paths`: file ->
    its relative path below the folder given (`folder_files`), carried wiped into the copy. `origins`: file -> (key,
    etag) of its object in in/ (the timer), so a failed file is known when it is put again. `retry` (the timer, no
    FILE): the file ids of failed files that were put into in/ again, run again from the vault (`retry_failed`).
    `only` (the timer's redo after an intake fix, awb/redoauto.py): with `redo` STAMP, the file ids of that import
    that run again; the other files of the import stay as they are."""
    from awb import projects, vault

    session = vault.in_assistant_session()
    if config.is_work_user() or (session and not session_may(files, customer=customer, review=review, redo=redo,
                                                             trusted=trusted, pulled=pulled, auto=auto)):
        raise ImportRefused(hold_line(code))
    if not codes.is_project_code(code or ""):
        raise ImportRefused("a project code reads tcp-xxxx")
    project = next((pr for pr in projects.load(p) if pr.code == code), None)
    if project is None or project.state not in projects.LIVE_STATES:
        raise ImportRefused("%s is not an active project" % code)
    _refuse_ask(p, code)
    own = project.customer if project.customer != projects.NO_CUSTOMER else None
    if customer == "new":
        if own:
            raise ImportRefused("%s has the customer %s already" % (code, own))
        cust, _own = new_customer(p, code)
        _say("new customer %s" % cust)
    elif customer:
        if not (codes.is_code(customer) and codes.kind_of(customer) == "CUST" and customer.count("-") == 1):
            raise ImportRefused("a customer code reads CUST-XXXX or new")
        if own and customer != own:
            raise ImportRefused("%s is not the customer of %s" % (customer, code))
        cust = customer
    elif own:
        cust = own
    else:
        # no customer: wipe mode with no customer code, the copies go out under the project code
        cust = code
        if review:
            raise ImportRefused("%s has no customer: --review registers codes of a customer, run without it or with "
                                "--customer new" % code)
    if cust != code and _active_forms(p, cust) == 0:
        if (p.outbox / cust).is_dir():
            # issued without a form (awb start --customer new, an empty first line): nothing to ask again; the
            # other customers' forms and the secret checks still run
            _say("%s was issued without a form: the copies are checked against the forms of the register" % cust)
        else:
            ask_forms(p, cust, read=read, tty=tty, allow_none=own is None)
    if review and not (tty if tty is not None else (sys.stdin.isatty() and sys.stdout.isatty())) and edit is None:
        raise ImportRefused("--review opens an editor: run it in your own terminal")

    from awb import importauto

    if redo:
        wait_in_line(p, code)
    with importauto.project_lock(p, code) as got:
        if not got:
            raise ImportRefused("an import of %s is running (awb import --auto or another terminal): try again when "
                                "it ends" % code)
        DUPLICATES.clear()
        NOT_FOUND.clear()
        if retry is not None:
            LAST_FAILED.clear()
            return retry_failed(p, code, cust, retry, auto=auto, project_dir=Path(project.path))
        RETRY.clear()
        if only is not None and not (isinstance(redo, str) and only):
            raise ImportRefused("only file ids of a redo STAMP run again alone")
        out = _take(p, code, files, cust, review=review, redo=redo, edit=edit, confirm=confirm, trusted=trusted,
                    auto=auto, paths=paths, project_dir=Path(project.path), origins=origins,
                    only=set(only) if only is not None else None)
        if RETRY:
            again, failed = list(RETRY), list(LAST_FAILED)
            RETRY.clear()
            out = max(out, retry_failed(p, code, cust, again, auto=auto, project_dir=Path(project.path)))
            LAST_FAILED[:] = list(dict.fromkeys(failed + LAST_FAILED))
        return out


REDO_WAIT = 30 * 60
"""Seconds a redo waits behind a running import before it goes on to the refusal it had."""
REDO_POLL = 2.0


def wait_in_line(p: config.Paths, code: str, *, wait: float = REDO_WAIT, sleep=None, clock=None,
                 say=None) -> bool:
    """A redo behind a running import waits (item 3 of the UX review of 2026-11-28): while another process holds an
    import lock of a project or the vault (an intake of any project), one line "waits for the import of tcp-xxxx"
    is printed once and the redo looks again every REDO_POLL seconds, up to `wait` seconds. True when the way is
    free; False after the wait, and the import then runs into the refusal it had before."""
    from awb import importauto, vault

    say, sleep, clock = say or _say, sleep or time.sleep, clock or time.monotonic
    deadline = clock() + wait
    told = False
    while True:
        busy = importauto.running(p)
        held = False
        if not busy:
            try:
                with vault.vault_lock(p, wait=0):
                    pass
            except vault.VaultError:
                held = True
            except OSError:
                return True
        if not busy and not held:
            return True
        if not told:
            say("%s: waits for the import of %s" % (code, ", ".join(busy) if busy else "another project"))
            told = True
        if clock() >= deadline:
            return False
        sleep(REDO_POLL)


BEFORE_NAME = "intake-report-before-%s.md"
REDO_COMPARE = "redo-compare.json"
"""The last redo comparison of a customer, in its private report folder: {stamp, before, after} (total tokens)."""


def keep_before(p: config.Paths, cust: str, project_dir: Path | None) -> tuple[str, str] | None:
    """Before a redo writes its new public report: the earlier `intake-report.md` of the outbox (and of the project's
    input/ folder) is kept next to it as `intake-report-before-STAMP.md`, STAMP the import it came from (the newest
    import of now). An existing before file is never overwritten. (stamp, text of the earlier report) or None."""
    from awb import report as _report

    outbox = p.outbox / cust / _report.PUBLIC_NAME
    try:
        text = outbox.read_text(encoding="utf-8")
    except OSError:
        return None
    found = _imports(p, cust)
    stamp = found[0][0] if found and STAMP_RE.fullmatch(found[0][0]) else "unknown"
    for folder in (outbox.parent, project_dir / "input" if project_dir else None):
        if folder is None or not (folder / _report.PUBLIC_NAME).is_file():
            continue
        target = folder / (BEFORE_NAME % stamp)
        if target.exists():
            continue
        source = (folder / _report.PUBLIC_NAME).stat()
        if folder != outbox.parent and source.st_uid != os.geteuid():
            # input/ belongs to the work user: a file of the owner there could be neither read nor committed by
            # the project (tcp-snjy, tcp-bj3o 2026-11-29); the earlier report stays with the reports in the outbox
            _say("the earlier report stays in the outbox: input/ belongs to the work user")
            continue
        try:
            shutil.copy2(folder / _report.PUBLIC_NAME, target)
            if target.stat().st_gid != source.st_gid:
                os.chown(target, -1, source.st_gid)
        except OSError:
            target.unlink(missing_ok=True)
            _say("the earlier report could not be kept in %s" % ("the outbox" if folder == outbox.parent
                                                                  else "input/"))
    return stamp, text


def _own_before(p: config.Paths, cust: str, n: int | str, kept: tuple[str, str] | None) -> tuple[str, str] | None:
    """What a redo is compared with: the public report of the import it redoes, kept in the outbox under its stamp
    (`importfail.keep_report`). `kept` (the report that lay in the outbox, of the newest import of any stamp) is
    the fallback for an import older than the kept reports: a redo of an older import was compared with the report
    of another import and the totals of the console came from there."""
    from awb import importfail

    found = _imports(p, cust)
    stamp = n if isinstance(n, str) else found[n - 1][0] if 1 <= n <= len(found) else None
    if stamp and STAMP_RE.fullmatch(stamp):
        try:
            return stamp, (p.outbox / cust / (importfail.REPORT_STAMPED % stamp)).read_text(encoding="utf-8")
        except (OSError, UnicodeDecodeError):
            pass
    return kept


def redo_source_line(p: config.Paths, cust: str, n: int | str, only: set[str] | None = None) -> str | None:
    """The line a redo prints about the import it takes: its stamp and file count. Another import is named only when
    a file of it is really missing from the project (its newest row of the intake log says failed or no copy) and
    this redo does not bring it: then the line says which `--redo STAMP` does. tcp-7c7b 2026-11-29 asked for the
    warning, tcp-6edq 2026-12-02 was confused by it when nothing was missing. Codes and counts only."""
    from awb import importdupes

    found = _imports(p, cust)
    i = next((k for k, row in enumerate(found) if row[0] == n), None) if isinstance(n, str) else n - 1
    if i is None or not 0 <= i < len(found):
        return None
    stamp, rows = found[i][0], found[i][1]
    line = "redo of the import %s: %d file(s)" % (stamp, len(rows))
    if only is not None:
        # a retry of some files of the import said the count of all of them, then "1 file(s) from the vault"
        line = "redo of the import %s: %d of its %d file(s)" % (stamp, len([f for f, _ in rows if f in only]),
                                                               len(rows))
    here = {fid for fid, _ in rows}
    newest = importdupes.newest_rows(p, cust)
    missing: dict[str, list[str]] = {}
    pictures = importdupes.held_pictures(p, cust)      # held, no copy is due: never "missing"
    for fid in dict.fromkeys(fid for _, other_rows, _ in found for fid, _ in other_rows):
        if fid not in here and fid not in pictures and importdupes.failed(newest.get(fid)):
            missing.setdefault(newest[fid]["stamp"], []).append(fid)
    for other, fids in sorted(missing.items()):
        line += "; %s missing, no copy: --redo %s takes %s" % (", ".join(fids), other,
                                                               "it" if len(fids) == 1 else "them")
    return line


def _compare_after_redo(p: config.Paths, cust: str, stamp: str, before: str) -> None:
    """The last block of a redo: `awb compare` of the earlier against the new public report (rule names and counts
    only), and its totals for the owner console (REDO_COMPARE)."""
    import json

    from awb import report as _report
    from awb import reportcompare

    try:
        after = (p.outbox / cust / _report.PUBLIC_NAME).read_text(encoding="utf-8")
    except OSError:
        return
    rows = reportcompare.compare(before, after)
    _say("compared with the report of %s:" % stamp)
    _say(reportcompare.render(rows))
    found = _imports(p, cust)
    record = {"stamp": found[0][0] if found else None, "before": sum(r[1] for r in rows),
              "after": sum(r[2] for r in rows)}
    try:
        (p.private_reports / cust / REDO_COMPARE).write_text(json.dumps(record), encoding="utf-8")
    except OSError:
        pass


def redo_compare(p: config.Paths, cust: str) -> dict | None:
    """The last redo comparison of REDO_COMPARE, or None."""
    import json

    try:
        data = json.loads((p.private_reports / cust / REDO_COMPARE).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    if not isinstance(data, dict) or not all(type(data.get(k)) is int for k in ("before", "after")):
        return None
    return data


def _take(p: config.Paths, code: str, files: list[Path], cust: str, *, review: bool, redo: bool, edit, confirm,
          trusted: bool, auto: bool = False, paths: dict | None = None, project_dir: Path | None = None,
          origins: dict | None = None, only: set[str] | None = None) -> int:
    """The files of the import (the arguments, the bucket, the vault inbox or the last import) through the intake,
    under the import lock of the project. `only`: the file ids of a redo that run again, the others of that import
    stay as they are."""
    from awb import bucket, rulesync, vault

    LAST_FAILED.clear()
    tmp: Path | None = None
    mapping = None
    dupes = None
    kept_before: tuple[str, str] | None = None
    BUCKET_CAUSE[:] = []
    try:
        if redo:
            if files:
                raise ImportRefused("--redo takes the files of the last import, give no FILE")
            n = 1 if redo is True else redo if isinstance(redo, str) else int(redo)
            last, last_paths = _last_report(p, cust, n)
            if only is not None and last:
                last = [row for row in last if row[0] in only]
                if not last:
                    # the import named holds none of these file ids: nothing ran, and that is no success (it read
                    # as "imported" and the object left in/)
                    LAST_FAILED[:] = sorted(only)
                    NOT_FOUND.extend(f for f in sorted(only) if f not in NOT_FOUND)
                    _say("%s: the import %s holds none of %s: nothing ran again (awb import %s --redo-list)"
                         % (code, n, ", ".join(sorted(only)), code))
                    return EXIT_OK
            if not last:
                if isinstance(n, str) and _imports(p, cust):
                    raise ImportRefused("%s has no import with the stamp %s (awb import CODE --redo-list)"
                                        % (cust, n))
                if n != 1 and _imports(p, cust):
                    raise ImportRefused("%s has no import number %d (awb import CODE --redo-list)" % (cust, n))
                raise ImportRefused("%s has no import to redo" % cust)
            config.make_dir(p.vault / "tmp", 0o700)
            tmp = Path(tempfile.mkdtemp(prefix="redo-", dir=p.vault / "tmp"))
            mapping, paths = {}, {}
            for fid, original in last:
                copy = _copy_out(p, original, tmp)
                mapping[copy] = (fid, original)
                if last_paths.get(fid):
                    paths[copy] = last_paths[fid]     # the copy keeps the path of the first import
            files = list(mapping)
            told = redo_source_line(p, cust, n, only)
            if told:
                _say(told)
            kept_before = _own_before(p, cust, n, keep_before(p, cust, project_dir))
            where = "the vault (the %s of %s)" % ("import %s" % n if isinstance(n, str) else "last import", cust)
        elif files:
            where = "the command line"
        else:
            pulled = _from_bucket(p, code)
            if pulled is not None:
                _bucket_lines(code, pulled)
                RETRY[:] = [fid for _, _, fid in pulled.get("retry") or []]
                origins = {f: (k, e) for f, k, e in zip(pulled["files"], pulled["keys"], pulled.get("etags") or [])}
            if pulled and pulled["files"]:
                files, where = pulled["files"], bucket_where(code, pulled)
                paths = {**(paths or {}), **(pulled.get("paths") or {})}
            elif vault.in_assistant_session():
                # the vault inbox may hold files of another customer: a session takes the bucket folder alone
                if pulled is None:
                    raise ImportRefused("%s: the bucket folder in/ cannot be read here" % code)
                if not RETRY:
                    _say("%s: no new file in the bucket folder in/" % code)
                return EXIT_OK
            else:
                # a file the fetch of another project left in the vault inbox is that project's, never this one's
                origin = bucket.inbox_origin(p)
                found = intake.inbox_files(p)
                files = [f for f in found if origin.get(f.name, code) == code]
                where = "the vault inbox"
                if len(files) != len(found):
                    others = sorted({origin[f.name] for f in found if origin.get(f.name, code) != code})
                    _say("%s: %d file(s) of the vault inbox came from in/ of %s and stay there: awb import of that "
                         "project takes them" % (code, len(found) - len(files), ", ".join(others)))
        if not files:
            if BUCKET_CAUSE:
                # the bucket could not be read at all (the key service locked or down, no folder): "no new file in
                # the bucket folder" said the opposite of what happened
                _say("%s: the bucket folder in/ could not be read (%s), so no new file from it, and none in the "
                     "vault inbox: nothing was imported" % (code, BUCKET_CAUSE[0]))
            elif not RETRY:
                _say("%s: no new file in the bucket folder in/ and none in the vault inbox" % code)
            return EXIT_OK
        if where == "the vault inbox" and BUCKET_CAUSE:
            _say("%s: the bucket folder in/ could not be read (%s)" % (code, BUCKET_CAUSE[0]))
        _say("%s: %d file(s) from %s" % (code, len(files), where))
        files = _hold_report_workbooks(p, code, files)
        if not files:
            return EXIT_HELD
        if not redo:
            files, dupes = _duplicates(p, code, cust, files, origins, auto=auto)
            if not files:
                _after_duplicates(p, code, cust, dupes, {}, None)
                return EXIT_OK
        if trusted:
            _say("trusted: no name is guessed; registered forms, secrets, mail addresses and phones are still wiped")
        res = intake.run(files, cust, p, review=review, edit=edit, confirm=confirm, redo=mapping, trusted=trusted,
                         progress=_progress, paths=paths, learn=True, project=code)
    finally:
        if tmp is not None:
            shutil.rmtree(tmp, ignore_errors=True)
    copies = [o for o in res.outputs if o.name != "intake-report.md"]
    from awb import ownerrun

    LAST_FAILED[:] = list(res.failed)
    ownerrun.note(code, files=len(res.states), copies=len(copies), pictures=res.pictures, withheld=len(res.held),
                  failed=len(res.failed),
                  gate_left=len(res.gate_left), redo=int(bool(redo)), learned=int(res.learn.get("learned", 0)),
                  learn_waiting=int(res.learn.get("waiting", 0)), learn_refused=int(res.learn.get("refused", 0)))
    _say("files taken: %d" % len(res.states))
    _say("copies written: %d%s" % (len(copies), " (replacing the earlier ones)" if redo else ""))
    if res.members.get("copied") or res.members.get("withheld"):
        # a source package: each text member a wiped copy of its own, its folder tree kept (dev asks of 2026-12-10)
        _say("member copies of packages: %d in %s, %d withheld; the project's awb inbox take --outbox puts them into "
             "input/<file id>/" % (res.members.get("copied", 0), ", ".join("%s/" % f for f in sorted(res.trees)) or "-",
                                   res.members.get("withheld", 0)))
    if res.lab_input:
        from awb import inputcopy

        _say("lab bucket input/: %s" % inputcopy.counts_text(res.lab_input))
    _say("wiped: %s" % intake.wiped_text(res.wiped))
    _say("kept as written: %s" % intake.kept_text(res.kept))
    if res.learn:
        from awb import wipelearn

        _say("wipe learning: %s" % wipelearn.counts_text(res.learn))
    for fid, r in sorted(res.returned.items()):
        # the return path of a review round (B-133): the file came back from a put of the project
        _say("%s: back from a put of the project (%s%s): %d line(s) as the project wrote them, %d owner line(s) "
             "checked, %d wiped%s" % (fid, r.get("date") or "-", ", same bytes" if r.get("same") else "",
                                      r.get("kept", 0), r.get("checked", 0), len(r.get("wipes") or ()),
                                      " (each with its line in intake-report.md)" if r.get("wipes") else ""))
    pkg = res.members.get("pictures", 0)
    # a PNG or JPEG member of a package is held like every picture and released at its path in the tree (dev ask
    # 2026-12-11-tcp-bqxi-1)
    _say("pictures held: %d%s" % (res.pictures, " (%d of them members of packages, awb images release puts them at "
                                               "their path in the tree in input/<file id>-img/)" % pkg if pkg else ""))
    if res.picture_files:
        # a PNG, JPEG or WEBP of its own, his screenshots (ask 2026-12-17-tcp-bqxi-4): held as pictures, never a failed
        # text; his look is their name check and one command releases them
        _say("pictures of their own: %d (%s), held on the vault side; nothing reads text out of a picture, your look "
             "is its name check: look and release on the owner console (Projects, Pictures), or after the look: "
             "awb images release %s %s --all"
             % (len(res.picture_files), ", ".join(res.picture_files), res.customer, " ".join(res.picture_files)))
    if res.gate_left:
        left = sorted({c for classes in res.gate_left.values() for c in classes})
        _say("gate check: %d of %d copies hold %s" % (len(res.gate_left), len(copies), ", ".join(left)))
    else:
        _say("%d copies, gate clean" % len(copies))
    _say("files withheld: %d" % len(res.held))
    if res.held:
        # the final check withheld files: the count goes to the learning (awb/fplearn.py), the strings stay in the
        # private report of the intake
        from awb import fplearn

        fplearn.record("import", extra={"withheld": len(res.held)}, p=p)
    _note_objects(p, code, cust, files, res, origins, bool(redo))
    if redo:
        written = {o.stem for o in copies}
        for fid, state in res.states.items():
            # what happened to the copy, read from what was written: a file without a copy said "copy replaced"
            # and a failed one "failed, failed, no copy"
            if fid in res.held:
                _say("%s: %s, withheld by the final check" % (fid, state))
            elif fid in res.failed:
                _say("%s: failed, no copy" % fid if state == "failed" else "%s: %s, failed, no copy" % (fid, state))
            elif fid in res.picture_files:
                _say("%s: held as a picture, no copy is due" % fid)
            elif fid in written:
                _say("%s: %s, copy replaced" % (fid, state))
            else:
                _say("%s: %s, no copy" % (fid, state))
    else:
        fid_of = dict(zip(files, res.states))
        _record_hashes(p, code, dupes, fid_of, res)
        if dupes:
            _after_duplicates(p, code, cust, dupes, fid_of, res.stamp)
    if res.failed:
        from awb import importfail

        _say("files failed: %d, no copy (%s); the originals are in the vault. Once the cause is fixed: %s"
             % (len(res.failed), ", ".join(res.failed), importfail.redo_command(code, res.stamp)))
    if copies or res.failed:
        rulesync.post_input(p, res.customer, code, [o.stem for o in copies], replaced=bool(redo), auto=auto,
                            failed=res.failed, failed_stamp=res.stamp)
    if kept_before:
        _compare_after_redo(p, cust, *kept_before)
    return EXIT_HELD if res.held or res.unsealed else EXIT_OK


DUPLICATES: list[tuple[Path, str, str | None]] = []
"""The files of the last import of this process left out as duplicates by content: (file, "known" | "again" |
"batch", the file id it duplicates or None); `awb import --auto` counts them apart and drops them from in/ like
the files it took."""


def _duplicates(p: config.Paths, code: str, cust: str, files: list[Path], origins: dict | None, *,
                auto: bool) -> tuple[list[Path], dict]:
    """The files of an import whose content (sha256) the project has already (awb/importdupes.py) or that came
    twice in this upload. Returns the files to import and what was left out: {"hash": file -> sha256, "known":
    [(file, fid, stamp)], "again": [(file, fid, stamp)], "batch": [(file, first file)]}. A left-out file leaves the
    vault inbox (in/ too: the timer drops it, a plain import here) and a FILE of the command line stays where it
    is. The file id of an "again" file runs again from the vault after the import (RETRY)."""
    from awb import importdupes, projects

    out = {"hash": {}, "known": [], "again": [], "batch": []}
    hashes = {}
    for f in files:
        try:
            hashes[f] = importdupes.digest(f)
        except OSError:
            pass
    if not hashes:
        return files, out
    single = cust == code or sum(1 for pr in projects.load(p) if pr.customer == cust) <= 1
    importdupes.backfill(p, code, cust, single=single)
    seen = importdupes.known(p, code)
    newest = importdupes.newest_rows(p, cust)
    first: dict[str, Path] = {}
    take = []
    pictures = importdupes.held_pictures(p, cust)
    for f in files:
        sha = hashes.get(f)
        if sha is None:
            take.append(f)
            continue
        if sha in seen:
            fid, stamp = seen[sha]
            if fid in pictures:
                # a picture of its own is held, not failed: nothing to run again
                out["known"].append((f, fid, stamp))
                _say("%s: the same picture as %s, held on the vault side since the import %s: nothing runs again"
                     % (code, fid, stamp))
            elif importdupes.failed(newest.get(fid)):
                out["again"].append((f, fid, newest[fid]["stamp"]))
                _say("%s: the same content as %s, whose import %s failed: it runs again from the vault under %s"
                     % (code, fid, newest[fid]["stamp"], fid))
                if fid not in RETRY:
                    RETRY.append(fid)
            else:
                out["known"].append((f, fid, stamp))
                _say("%s: already in the project as %s (import %s)" % (code, fid, stamp))
        elif sha in first:
            out["batch"].append((f, first[sha]))
        else:
            first[sha] = f
            take.append(f)
    out["hash"] = hashes
    gone = [f for f, *_ in out["known"]] + [f for f, *_ in out["again"]] + [f for f, _ in out["batch"]]
    drop = []
    for kind in ("known", "again", "batch"):
        DUPLICATES.extend((x[0], kind, x[1] if kind != "batch" else None) for x in out[kind])
    for f in gone:
        try:
            inbox = f.parent.resolve() == Path(p.inbox).resolve()
        except OSError:
            inbox = False
        if inbox:
            try:
                f.unlink()
            except OSError:
                pass
        if not auto and origins and f in origins:
            drop.append(origins[f])
    if drop:
        _drop_in(drop)
    return take, out


def _drop_in(pairs: list[tuple[str, str]]) -> None:
    """Drop the objects of duplicates from in/ in a plain `awb import CODE` (the timer drops them itself)."""
    from awb import bucket, obs

    try:
        c = bucket.client()
        for key, etag in pairs:
            c.drop_in(key, etag) if etag else c.drop_in(key)
    except (bucket.BucketError, obs.OBSError, OSError):
        _say("a duplicate could not be dropped from in/, the next import finds it again")


def _record_hashes(p: config.Paths, code: str, dupes: dict | None, fid_of: dict, res) -> None:
    """The hash of each file this import moved into the vault (not one the final check withheld)."""
    from awb import importdupes

    hashes = (dupes or {}).get("hash") or {}
    rows = [(hashes[f], fid, res.stamp) for f, fid in fid_of.items() if f in hashes and fid not in res.held]
    importdupes.record(p, code, rows)


def _after_duplicates(p: config.Paths, code: str, cust: str, dupes: dict, fid_of: dict, stamp: str | None) -> None:
    """The lines of the files of one upload with the same content and the rows of every duplicate in the intake
    log of the outbox (state duplicate)."""
    import datetime as _dt

    from awb import importdupes, importfail

    newest = importdupes.newest_rows(p, cust)
    rows = []
    for f, fid, _ in dupes["known"]:
        rows.append(importdupes.log_row(fid, newest.get(fid)))
    for f, firstf in dupes["batch"]:
        fid = fid_of.get(firstf)
        if fid is None:
            continue
        _say("%s: a second file of this upload has the same content as %s and was not imported twice" % (code, fid))
        rows.append(importdupes.log_row(fid, newest.get(fid)))
    if not rows:
        return
    try:
        importfail.append(p, cust, stamp or _dt.datetime.now().strftime("%Y-%m-%d-%H%M%S"), code, rows)
    except OSError:
        pass


NOT_FOUND: list[str] = []
"""The file ids of the last retry for which nothing ran, because the import named for them holds none of them. They
are in LAST_FAILED too; `awb import --auto` keeps their objects in in/ (nothing proves the vault has them)."""
LAST_FAILED: list[str] = []
"""The file ids that failed in the last import of this process (`awb import --auto` counts them)."""
RETRY: list[str] = []
"""The file ids of failed files the last fetch found in in/ again: `run` redoes them after the new files."""


def _note_objects(p: config.Paths, code: str, cust: str, files: list[Path], res, origins: dict | None,
                  redo: bool) -> None:
    """The memory of the files of in/ whose import failed (bucket-failed.tsv). A failed file with its object is
    remembered; a redo that wrote a copy forgets its file id; a new file put under the name of a failed one that
    imported well closes the old failure with a row "replaced" in the intake log and one line."""
    from awb import bucket, importfail

    fids = list(res.states)
    if redo:
        bucket.forget_failed(p, {fid for fid in fids if fid not in res.failed})
        return
    if not origins:
        return
    old = {key: fid for (key, _), (proj, fid) in bucket.failed_objects(p).items() if proj == code}
    pairs, closed = [], []
    for f, fid in zip(files, fids):
        if f not in origins:
            continue
        key, etag = origins[f]
        if fid in res.failed:
            pairs.append((key, etag, fid))
        elif key in old and old[key] != fid:
            closed.append((old[key], fid))
    if closed:
        try:
            importfail.append(p, cust, res.stamp, code, [(was, "file", "replaced", "replaced", "vault")
                                                         for was, _ in closed])
        except OSError:
            pass
        bucket.forget_failed(p, {was for was, _ in closed})
        _say("replaced: %s" % ", ".join("%s by the new file of the same name %s" % pair for pair in closed))
    if pairs:
        bucket.note_failed(p, code, pairs)

HELD_MARK = "report-workbook.mailed"


def _expand(args: list[str]) -> list[Path]:
    """The FILE arguments, a folder (not a link to one) as every regular file of it and its subfolders, as awb start
    --from takes it; the count of the links and special files skipped goes to standard error."""
    return _expand_paths(args)[0]


def folder_files(root: Path, files: list[Path]) -> dict[Path, str]:
    """file -> its path below `root` with forward slashes (src/app/main.py): the tree a project rebuilds from the
    copies of a folder import."""
    return {f: f.relative_to(root).as_posix() for f in files}


def _expand_paths(args: list[str]) -> tuple[list[Path], dict[Path, str]]:
    """`_expand` and the relative path of every file found in a folder argument (`folder_files`)."""
    from awb import start

    out: list[Path] = []
    paths: dict[Path, str] = {}
    for arg in args:
        path = Path(arg)
        if path.is_dir() and not path.is_symlink():
            try:
                found, skipped = start.walk_from(arg)
            except start.StartError as err:
                raise ImportRefused(str(err).replace("--from", "a folder")) from None
            if skipped:
                _progress("a folder: %d link(s) or special file(s) skipped" % skipped)
            out += found
            paths.update(folder_files(path, found))
        else:
            out.append(path)
    return out, paths


def _send_mail(subject: str, message: str) -> bool:
    """A mail through the key service's notify, as the owner's commands send it (projects.mail_owner_commands)."""
    import importlib

    keys = importlib.import_module("awb.tcp.keys")      # the core reaches the platform package this way
    return keys.send_mail(subject, message) == "sent"


def _hold_report_workbooks(p: config.Paths, code: str, files: list[Path]) -> list[Path]:
    """The files without the report workbook (rules/report-workbook.txt). A held file is not imported and not
    moved; one mail per file and project (its sha256 in `<vault>/report-workbook.mailed`, written when it was sent)
    asks him to remove it from in/. Nothing here names the file."""
    import hashlib

    from awb import reportbook

    keep, held = [], []
    for i, f in enumerate(files, start=1):
        if reportbook.is_report_workbook(f):
            held.append(f)
            _say("file %d of %d held: %s; nothing of it is imported, remove it from in/ of %s"
                 % (i, len(files), reportbook.REFUSED, code))
        else:
            keep.append(f)
    if not held:
        return keep
    mark = Path(p.vault) / HELD_MARK
    try:
        done = set(mark.read_text(encoding="utf-8").split())
    except OSError:
        done = set()
    sent = []
    for f in held:
        try:
            key = "%s:%s" % (code, hashlib.sha256(f.read_bytes()).hexdigest()[:16])
        except OSError:
            continue
        if key in done:
            continue
        body = ("Project %s: a file in in/ of its bucket folder is the report workbook (both sheets Names and "
                "Projects). Nothing of it was imported. The report workbook never leaves the laptop: delete it from "
                "in/ in the OBS console or Total Commander.\n" % code)
        try:
            ok = bool(_send_mail("Workbench %s: the report workbook is in in/" % code, body))
        except Exception:  # noqa: BLE001 - a mail that fails is tried again at the next import
            ok = False
        if ok:
            done.add(key)
            sent.append(key)
    if sent:
        fd = os.open(mark, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
        with os.fdopen(fd, "w", encoding="utf-8") as fh:
            fh.write("\n".join(sorted(done)) + "\n")
    return keep


def read_stdin(stdin=None) -> bytes:
    """The bytes on standard input. From a terminal the text is read to Ctrl-D with the echo off, so that the
    terminal does not print it back; the hint goes to standard error."""
    stdin = stdin if stdin is not None else sys.stdin
    raw = getattr(stdin, "buffer", None)
    tty = getattr(stdin, "isatty", lambda: False)()
    saved = None
    if tty:
        print("paste the text now, then end with Ctrl-D (nothing is shown)", file=sys.stderr)
        try:
            import termios

            saved = termios.tcgetattr(stdin.fileno())
            quiet = termios.tcgetattr(stdin.fileno())
            quiet[3] &= ~termios.ECHO
            termios.tcsetattr(stdin.fileno(), termios.TCSADRAIN, quiet)
        except (ImportError, OSError, ValueError):
            saved = None
    try:
        data = (raw or stdin).read()
    finally:
        if saved is not None:
            import termios

            termios.tcsetattr(stdin.fileno(), termios.TCSADRAIN, saved)
    return data if isinstance(data, bytes) else data.encode("utf-8", "surrogatepass")


def _refuse_ask(p: config.Paths, code: str) -> None:
    """No material ever enters an ask project (awb/askkind.py)."""
    from awb import askkind

    if askkind.refuses_material(p, code):
        raise ImportRefused(askkind.MATERIAL_LINE % code)


def run_paste(p: config.Paths, code: str, kind: str | None = None, *, stdin=None, today=None) -> int:
    """`awb import CODE --paste`: the text on standard input through the intake of the project's customer. The checks
    of who may run it and of the project come before the text is read."""
    from awb import pastein, projects, rulesync, vault

    if config.is_work_user() or vault.in_assistant_session():
        raise ImportRefused(paste_hold_line(code))
    if not codes.is_project_code(code or ""):
        raise ImportRefused("a project code reads tcp-xxxx")
    project = next((pr for pr in projects.load(p) if pr.code == code), None)
    if project is None or project.state not in projects.LIVE_STATES:
        raise ImportRefused("%s is not an active project" % code)
    _refuse_ask(p, code)
    own = project.customer if project.customer != projects.NO_CUSTOMER else None
    cust = own or code
    if own and _active_forms(p, own) == 0:
        raise ImportRefused("%s has no form in the register: run awb import %s once, it asks for the written forms, "
                            "before a paste" % (own, code))
    try:
        text = pastein.read_text(read_stdin(stdin))
        res = pastein.run(p, cust, text, kind, input_dir=Path(project.path) / "input", today=today)
    except pastein.PasteHeld as err:
        print("awb import: %s" % err, file=sys.stderr)
        return EXIT_HELD
    except pastein.PasteRefused as err:
        raise ImportRefused(str(err)) from None
    (copy,) = res.outputs
    _say("%s: paste of kind %s, %d lines" % (code, kind or "text", text.count("\n") + (not text.endswith("\n"))))
    _say("copies written: 1 (%s)" % copy.name)
    _say("wiped: %s" % intake.wiped_text(res.wiped))
    _say("kept as written: %s" % intake.kept_text(res.kept))
    rulesync.post_input(p, res.customer, code, [copy.name])
    return EXIT_HELD if res.unsealed else EXIT_OK


_CODE_ARG_RE = re.compile(codes.TCP_PROJECT_WIDE)


def _code_after_redo(argv: list[str]) -> list[str]:
    """`awb import --redo tcp-xxxx`: the code right after a bare --redo is the CODE, not the value of --redo (the
    form of the hint lines from before --redo took a value; C-15 of the review of 2026-11-28)."""
    out = list(argv)
    for i, tok in enumerate(out[:-1]):
        if tok == "--redo" and _CODE_ARG_RE.fullmatch(out[i + 1]):
            code = out.pop(i + 1)
            return [code] + out
    return out


def main(argv: list[str] | None = None) -> int:
    from awb import pastein
    from awb.cli import SafeParser

    argv = sys.argv[1:] if argv is None else list(argv)
    if argv[:1] == ["dry-report"]:
        from awb import dryfailed

        return dryfailed.report_main(argv[1:])
    ap = SafeParser(prog="awb import", description="Customer material into a project in one command (owner side).")
    ap.add_argument("code", metavar="CODE", nargs="?", default=None, help="the project code, tcp-xxxx (none with --auto)")
    ap.add_argument("files", nargs="*", metavar="FILE",
                    help="files or folders to take in (default: the bucket folder in/, then the vault inbox)")
    ap.add_argument("--customer", default=None, metavar="CUST-XXXX|new",
                    help="only when a project without a customer gets one: new issues CUST- and the project's four "
                         "characters; without it such a project runs with no customer code")
    ap.add_argument("--review", action="store_true", help="stop once on the candidates and review them in an editor")
    ap.add_argument("--trusted", action="store_true", help="the owner vouches that the files hold no name: the "
                    "trusted fast path guesses no name; registered forms, blocklist words, secrets, mail addresses, "
                    "phones and home paths are still wiped and a member with one left is withheld alone")
    ap.add_argument("--auto", action="store_true", help="the owner's job of the timer awb-import-auto: the new "
                    "files of in/ of every active project, the clean copies of awb clean with --trusted, the rest in "
                    "wipe mode; the originals into the vault and out of the bucket, one log line per run")
    ap.add_argument("--redo", nargs="?", const=1, type=redo_choice, default=None, metavar="STAMP|N",
                    help="run the originals of the last import again with the keep list of now, the copies replace "
                         "the earlier ones; STAMP (2026-11-27-101500) names one import of --redo-list for good, N "
                         "is line N of the list of now and moves with every import")
    ap.add_argument("--redo-list", action="store_true",
                    help="the imports of the project's customer that --redo takes, newest first: number, stamp, "
                         "time, files, folder import")
    ap.add_argument("--paste", action="store_true",
                    help="take pasted text from standard input instead of files: pbpaste | awb import CODE --paste "
                         "(wl-paste or xclip -o -selection clipboard on Linux) or paste into the terminal and end "
                         "with Ctrl-D; a secret refuses the whole paste")
    ap.add_argument("--kind", choices=pastein.KINDS, default=None,
                    help="with --paste: a mail (signature and quoted header wiped as a whole), a meeting transcript "
                         "(speakers as [person 1], timestamps kept, filler dropped) or a table copied from a "
                         "spreadsheet (tab-separated, people and mail columns wiped as a whole); without it plain text")
    ap.add_argument("--dry-failed", action="store_true",
                    help="the intake of now on the vault originals of the failed imports (of CODE alone when given), "
                         "report only: dry-failed-STAMP.md in the outbox, nothing else written or marked; awb import "
                         "dry-report [CODE] reads it")
    ap.add_argument("--since", default=None, metavar="YYYY-MM-DD",
                    help="with --dry-failed: rows from this day on (default the last %d days)" % 30)
    ap.add_argument("--file", action="append", default=[], metavar="F-XXXX",
                    help="with --dry-failed: this file id alone, whatever its age, also one that imported well "
                         "(was: imported) when its original lies in the vault; the report shows the counts per "
                         "class then and now (repeatable)")
    ap.add_argument("--want", nargs="?", const="", default=None, metavar="RELEASE",
                    help="with --dry-failed: leave the wish for the timer awb-import-auto (the deploy's step)")
    try:
        # intermixed: a FILE after an option (`CODE --paste FILE`) is a FILE on Python 3.12 too, so the paste can
        # refuse it with its own line instead of the parser's "unrecognized arguments"
        args = ap.parse_intermixed_args(_code_after_redo(argv))
    except SystemExit as exc:
        return 0 if exc.code in (0, None) else EXIT_ERROR
    from awb import projects, vault

    if args.dry_failed or args.since or args.file or args.want is not None:
        return _dry_failed(args)
    if args.auto:
        if args.code or args.files or args.customer or args.review or args.redo or args.paste or args.trusted:
            print("awb import: --auto takes no CODE, FILE or other option", file=sys.stderr)
            return EXIT_ERROR
        from awb import importauto

        return importauto.run(config.paths())
    if not args.code:
        print("awb import: a project code reads tcp-xxxx", file=sys.stderr)
        return EXIT_ERROR
    if args.kind and not args.paste:
        print("awb import: --kind goes with --paste", file=sys.stderr)
        return EXIT_ERROR
    if isinstance(args.redo, int) and args.redo < 1:
        print("awb import: --redo N counts from 1 (awb import CODE --redo-list)", file=sys.stderr)
        return EXIT_ERROR
    if args.redo_list and (args.files or args.customer or args.review or args.redo or args.paste or args.trusted):
        print("awb import: --redo-list takes no FILE or other option", file=sys.stderr)
        return EXIT_ERROR
    if args.paste and (args.files or args.customer or args.review or args.redo):
        print("awb import: --paste takes no FILE, --customer, --review or --redo", file=sys.stderr)
        return EXIT_ERROR
    try:
        if args.redo_list:
            return run_redo_list(config.paths(), args.code)
        if args.paste:
            return run_paste(config.paths(), args.code, args.kind)
        files, paths = _expand_paths(args.files)
        out = run(config.paths(), args.code, files, customer=args.customer,
                  review=args.review, redo=args.redo, trusted=args.trusted, paths=paths)
        # a file that failed is no success of the command: it returned 0 after "files failed: 1, no copy". A redo
        # keeps 0: tests/test_import_failed_visible.py pins it for a redo that fails again (open point of the report)
        return EXIT_FAILED if out == EXIT_OK and LAST_FAILED and not args.redo else out
    except (ImportRefused, intake.IntakeError, register.RegisterError, projects.ProjectError, vault.VaultError) as err:
        text = str(err)
        print(text if text.startswith("held: ") else "awb import: %s" % text, file=sys.stderr)
        return EXIT_ERROR
    except OSError as err:
        print("awb import: %s" % oserr.line(err), file=sys.stderr)
        return EXIT_ERROR


def _dry_failed(args) -> int:
    """`awb import --dry-failed [CODE] [--since DATE] [--file F-XXXX]` and `--dry-failed --want [RELEASE]`
    (awb/dryfailed.py)."""
    import datetime as dt

    from awb import dryfailed

    if not args.dry_failed:
        print("awb import: --since, --file and --want go with --dry-failed", file=sys.stderr)
        return EXIT_ERROR
    if args.files or args.customer or args.review or args.redo or args.redo_list or args.paste or args.trusted \
            or args.auto or args.kind:
        print("awb import: --dry-failed takes CODE, --since, --file and --want only", file=sys.stderr)
        return EXIT_ERROR
    if args.code and not codes.is_project_code(args.code):
        print("awb import: a project code reads tcp-xxxx", file=sys.stderr)
        return EXIT_ERROR
    if args.want is not None:
        if args.code or args.since or args.file:
            print("awb import: --want takes no CODE, --since or --file", file=sys.stderr)
            return EXIT_ERROR
        if config.is_work_user():
            print("awb import: --want is the owner's step of the deploy", file=sys.stderr)
            return EXIT_ERROR
        dryfailed.want(config.paths(), args.want)
        print("dry run of failed imports wanted: the timer awb-import-auto runs it")
        return EXIT_OK
    try:
        since = dt.date.fromisoformat(args.since) if args.since else None
    except ValueError:
        print("awb import: --since reads YYYY-MM-DD", file=sys.stderr)
        return EXIT_ERROR
    if not all(dryfailed.FILE_ID_RE.fullmatch(f) for f in args.file):
        print("awb import: --file reads F-XXXX", file=sys.stderr)
        return EXIT_ERROR
    try:
        dryfailed.run(config.paths(), args.code, since=since, files=args.file)
    except dryfailed.DryError as err:
        print(str(err), file=sys.stderr)
        return EXIT_ERROR
    except OSError as err:
        print("awb import: %s" % oserr.line(err), file=sys.stderr)
        return EXIT_ERROR
    return EXIT_OK


if __name__ == "__main__":
    sys.exit(main())
