"""The candidates of an intake stopped for the review, sorted in one pass (owner side).

Wipe mode replaces every candidate by a token and never stops. `awb import CODE --review` (and `awb intake
--review`) stops once: the private report of the stop lists the candidates, real names of people and companies
next to brands, products, terms and headings, and this review opens them before the run goes on (`awb register
review CUST-XXXX` opens the newest such report by hand). This command opens
the candidates still open in an editor on the owner's own terminal, one per line. He marks the real names and
leaves every other line as it is:

    p  a person: a new PERS code under the customer     o  another company or organisation: a new ORG code
    c  one more written form of this customer           s  a place: a new SITE code under the customer
    +  one more form of the name on the marked line above (the same person, company or place)
    -  decide later: the candidate stays open (the run that follows wipes it as a token)
    no mark: not a name; it goes to the keep list and is never a candidate again

Before anything is written he sees the counts and confirms them. Then the marked names go into the register in one
save (codes issued in order) and the unmarked phrases into the keep list in one write. Nothing is printed but
counts. The review file lives in the vault's tmp folder, mode 600, and is removed afterwards. Refused for the work
user, inside an assistant session and without a terminal: what the editor shows carries names.
"""
from __future__ import annotations

import base64
import os
import shlex
import shutil
import subprocess
import sys
import tempfile
from collections import Counter
from dataclasses import dataclass, field
from datetime import date
from pathlib import Path

from awb import config, intake, register

MARKS = {"p": "PERS", "o": "ORG", "c": "CUST", "s": "SITE"}
HEADER = (
    "# The candidates of the intake for {customer}: {count} words that look like names.\n"
    "# Put a letter in front of each real name, leave every other line as it is.\n"
    "#   p  a person                o  another company or organisation\n"
    "#   c  this customer           s  a place\n"
    "#   +  one more form of the marked line above (the same person, company or place)\n"
    "#   -  decide later\n"
    "#   no letter: not a name (a brand, a product, a term, a heading); it passes and is not asked again\n"
    "# Save and close the editor. You see the counts and confirm them before anything is written.\n"
    "\n"
)


class ReviewError(Exception):
    """A review that cannot be applied. The message names a line number at most, never a phrase."""


@dataclass
class Decisions:
    keep: list[str] = field(default_factory=list)
    names: list[tuple[str, list[str]]] = field(default_factory=list)   # (mark, its forms), one per new name
    later: int = 0

    def summary(self) -> Counter:
        out = Counter(MARKS[mark] for mark, _ in self.names if mark != "c")
        out["CUST forms"] = sum(len(forms) for mark, forms in self.names if mark == "c")
        return out


def key(phrase: str) -> str:
    return intake.keep_key(phrase)


def latest_report(p: config.Paths, customer: str) -> Path:
    folder = p.private_reports / customer
    reports = sorted(f for f in folder.glob("*.md*") if f.is_file()) if folder.is_dir() else []
    if not reports:
        raise ReviewError("no private report of %s: run awb intake --customer %s first" % (customer, customer))
    return reports[-1]


def read_report(path: Path) -> str:
    """The text of a private report; a sealed one through the vault daemon."""
    if path.suffix != ".gpg":
        return path.read_text(encoding="utf-8")
    import base64

    from awb import vault

    answer = vault.admin_call("open_file", path=str(path.resolve()))
    try:
        return base64.b64decode(answer.get("data") or "", validate=True).decode("utf-8")
    except (ValueError, UnicodeDecodeError):
        raise ReviewError("the vault daemon answered in an unexpected form") from None


def _cells(row: str) -> list[str]:
    """The cells of one Markdown table row as awb.report writes them (a pipe inside a cell is escaped)."""
    cells, cur, i, body = [], [], 0, row.strip()[1:-1]
    while i < len(body):
        ch = body[i]
        if ch == "\\" and i + 1 < len(body):
            cur.append(body[i + 1])
            i += 2
            continue
        if ch == "|":
            cells.append("".join(cur).strip())
            cur = []
        else:
            cur.append(ch)
        i += 1
    cells.append("".join(cur).strip())
    return cells


def parse_candidates(report: str) -> list[str]:
    """The candidates of a private report, each once, in the order of the report."""
    out, seen, inside = [], set(), False
    for line in report.splitlines():
        if line.startswith("## "):
            inside = line.strip() == "## Candidates"
            continue
        if not inside or not line.startswith("|") or line.startswith("| part id") or line.startswith("| ---"):
            continue
        cells = _cells(line)
        if len(cells) == 2 and cells[1] and key(cells[1]) not in seen:
            seen.add(key(cells[1]))
            out.append(cells[1])
    return out


def still_open(p: config.Paths, candidates: list[str]) -> list[str]:
    """The candidates that are neither an active form of the register nor on the keep list."""
    done = {key(e.form) for e in register.load(p.register) if e.status == "active"}
    done |= {key(k) for k in intake.load_keep(p)}
    return [c for c in candidates if key(c) not in done]


def review_text(customer: str, candidates: list[str]) -> str:
    return HEADER.format(customer=customer, count=len(candidates)) + "".join("   %s\n" % c for c in candidates)


def parse_review(text: str, candidates: list[str]) -> Decisions:
    """The decisions of an edited review file. Refuses an unknown mark, a + without a marked line above and an
    unmarked line that is not one of the candidates. A deleted line leaves its candidate open."""
    known = {key(c) for c in candidates}
    d = Decisions()
    seen: set[str] = set()
    current: tuple[str, list[str]] | None = None
    for n, raw in enumerate(text.splitlines(), start=1):
        line = raw.rstrip()
        if not line.strip() or line.lstrip().startswith("#"):
            continue
        first, _, rest = line.lstrip().partition(" ")
        if line[:1].isspace() or len(first) != 1 or not rest.strip():
            mark, phrase = "", line.strip()
        else:
            mark, phrase = first.lower(), rest.strip()
            if mark not in MARKS and mark not in "+-":
                raise ReviewError("line %d starts with a letter that is not p, o, c, s, + or -" % n)
        phrase = " ".join(phrase.split())
        if key(phrase) in seen:
            continue
        seen.add(key(phrase))
        if mark == "":
            if key(phrase) not in known:
                raise ReviewError("line %d is not one of the candidates: mark it or delete the line" % n)
            d.keep.append(phrase)
        elif mark == "-":
            d.later += 1
        elif mark == "+":
            if current is None:
                raise ReviewError("line %d: + needs a marked name on a line above" % n)
            current[1].append(phrase)
        else:
            current = (mark, [phrase])
            d.names.append(current)
    d.later += sum(1 for c in candidates if key(c) not in seen)
    return d


def apply(p: config.Paths, customer: str, d: Decisions) -> tuple[Counter, int]:
    """Register the names (one save) and keep the rest (one write). Returns the counts and the phrases kept."""
    from awb import vault

    with vault.vault_lock(p, wait=10):
        entries = register.load(p.register)
        if customer not in register.codes(entries):
            raise ReviewError("%s is not in the register" % customer)
        today = date.today().isoformat()
        new: list[register.Entry] = []
        for mark, forms in d.names:
            kind = MARKS[mark]
            if mark == "c":
                code = customer
            elif kind in ("PERS", "SITE"):
                code = register.next_sub_code(entries + new, customer, kind)
            else:
                code = intake.safe_new_code(entries + new, kind, intake.issued_codes(p) | {e.code for e in new})
            for form in forms:
                entry = register.Entry(code, kind, form, today, "active")
                try:
                    register.check_entry(entry, "review")
                except register.RegisterError:
                    raise ReviewError("a marked name cannot go into the register: brackets, pipes, hashes and "
                                      "notes are not allowed in a name; nothing was changed") from None
                if not any(e.code == code and key(e.form) == key(form) for e in entries + new):
                    new.append(entry)
        if new:
            register.save(p.register, entries + new)
    kept = intake.keep_phrases(p, d.keep)[0] if d.keep else 0
    return d.summary(), kept


EDITORS = ("vim", "vi", "nano")
"""The editors tried in this order when neither VISUAL nor EDITOR names one (the owner uses vim)."""


def _editor() -> list[str]:
    chosen = os.environ.get("VISUAL") or os.environ.get("EDITOR")
    if chosen:
        return shlex.split(chosen)
    for name in EDITORS:
        if shutil.which(name):
            return [name]
    raise ReviewError("no editor found: set EDITOR")


def _ask(question: str) -> bool:
    try:
        return input(question).strip().lower() in ("y", "yes", "j", "ja", "д", "да")
    except EOFError:
        return False


def review(p: config.Paths, customer: str, report: Path | None = None, *, edit=None, confirm=None,
           out=print, next_step: bool = True) -> int:
    """One review: the open candidates into a private file, the editor, the counts to confirm, then the register
    and the keep list. `edit` and `confirm` stand in for the editor and the question in the tests. Without
    `next_step` the closing line that names the next command is left out (`--review` goes on by itself)."""
    path = report or latest_report(p, customer)
    candidates = still_open(p, parse_candidates(read_report(path)))
    from awb import intake_counts
    if not candidates:
        intake_counts.record_intake(p, customer, 0)
        out("every candidate of %s is sorted%s" % (customer, ": run awb import CODE" if next_step else ""))
        return 0
    tmp_dir = p.vault / "tmp"
    tmp_dir.mkdir(parents=True, exist_ok=True)
    os.chmod(tmp_dir, 0o700)
    fd, name = tempfile.mkstemp(prefix="review-", suffix=".txt", dir=tmp_dir)
    review_file = Path(name)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as fh:
            fh.write(review_text(customer, candidates))
        os.chmod(review_file, 0o600)
        while True:
            if edit is None:
                if subprocess.run(_editor() + [str(review_file)]).returncode != 0:
                    raise ReviewError("the editor ended with an error: nothing was changed")
            else:
                edit(review_file)
            text = review_file.read_text(encoding="utf-8")
            try:
                decisions = parse_review(text, candidates)
                break
            except ReviewError as err:
                if edit is not None:
                    raise
                # his marks stay: the file opens again with the reason on top
                body = "".join(line + "\n" for line in text.splitlines() if not line.startswith("# FIX: "))
                review_file.write_text("# FIX: %s\n" % err + body, encoding="utf-8")
                out("%s; the editor opens again with your marks" % err)
    finally:
        review_file.unlink(missing_ok=True)
    s = decisions.summary()
    question = ("register %d people, %d companies, %d places and %d more forms of %s; keep %d as not a name; "
                "leave %d for later. Apply? [y/N] " % (s["PERS"], s["ORG"], s["SITE"], s["CUST forms"], customer,
                                                       len(decisions.keep), decisions.later))
    if not (confirm or _ask)(question):
        out("nothing was changed")
        return 1
    counts, kept = apply(p, customer, decisions)
    intake_counts.record_intake(p, customer, decisions.later)
    out("registered %d people, %d companies, %d places, %d more forms of %s; kept %d as not a name; %d left for "
        "later" % (counts["PERS"], counts["ORG"], counts["SITE"], counts["CUST forms"], customer, kept,
                   decisions.later))
    if next_step:
        out("now run: awb import CODE for the project of %s" % customer)
    return 0


def command(args, p: config.Paths) -> int:
    """`awb register review CUST-XXXX [--report FILE]`: the owner's own terminal only."""
    from awb import vault

    if config.is_work_user():
        print("awb register review: the review is for the owner", file=sys.stderr)
        return 2
    if vault.in_assistant_session():
        print("awb register review: never inside an assistant session; run it in your own terminal",
              file=sys.stderr)
        return 2
    if not (sys.stdin.isatty() and sys.stdout.isatty()):
        print("awb register review: it needs a terminal (an editor opens)", file=sys.stderr)
        return 2
    try:
        return review(p, args.customer, Path(args.report).expanduser() if args.report else None)
    except ReviewError as err:
        print("awb register review: %s" % err, file=sys.stderr)
        return 2


# --------------------------------------------------------------------------- keep by token (tcp-ui5o ask 2, 2026-11-23)

def _token_key(token: str) -> str:
    """"[name 2]", "name 2" or "NAME 2" -> "[name 2]"; anything else -> ""."""
    from awb.intake.wipe.runstate import TOKEN_RE

    t = " ".join(token.strip().strip("[]").split()).lower()
    t = "[%s]" % t
    return t if TOKEN_RE.fullmatch(t) else ""


def _report_files(report: str) -> set[str]:
    out, inside = set(), False
    for line in report.splitlines():
        if line.startswith("## "):
            inside = line.strip() == "## Files"
            continue
        if inside and line.startswith("|") and not line.startswith("| file id") and not line.startswith("| ---"):
            out.add(_cells(line)[0])
    return out


def wiped_values(report: str) -> dict[str, list[str]]:
    """token -> the values the candidate rules wiped under it (section Wiped of a private report). Only the tokens
    of wipe mode ([person N], [company N], [place N], [name N]): a register code or a data code (URL-XXXX, MAIL-XXXX)
    never comes out of here."""
    out: dict[str, list[str]] = {}
    inside = False
    for line in report.splitlines():
        if line.startswith("## "):
            inside = line.strip() == "## Wiped"
            continue
        if not inside or not line.startswith("|") or line.startswith("| value") or line.startswith("| ---"):
            continue
        cells = _cells(line)
        if len(cells) >= 3 and _token_key(cells[2]) and cells[0]:
            out.setdefault(_token_key(cells[2]), []).append(cells[0])
    return out


def report_for(p: config.Paths, customer: str, file_id: str | None = None) -> Path:
    """The newest private report of `customer`; with `file_id` the newest one whose run took that file."""
    if file_id is None:
        return latest_report(p, customer)
    folder = p.private_reports / customer
    reports = sorted(f for f in folder.glob("*.md*") if f.is_file()) if folder.is_dir() else []
    for path in reversed(reports):
        if file_id in _report_files(read_report(path)):
            return path
    raise ReviewError("no private report of %s took the file %s" % (customer, file_id))


def keep_tokens(p: config.Paths, code: str, tokens: list[str], file_id: str | None = None) -> tuple[int, int, list[str]]:
    """Put the values behind wipe tokens of a project's import on the keep list, without anyone typing or seeing
    them: a public term the wipe took for a name (owner side, the private report is read through the vault).
    Returns (added, phrases in the keep list, tokens not found). Nothing here prints a value."""
    from awb import projects

    project = next((pr for pr in projects.load(p) if pr.code == code), None)
    if project is None:
        raise ReviewError("%s is not a project of this host" % code)
    customer = project.customer if project.customer != projects.NO_CUSTOMER else code
    wanted = []
    for t in tokens:
        k = _token_key(t)
        if not k:
            raise ReviewError("a token reads like \"name 2\", \"person 1\", \"company 3\" or \"place 1\"")
        if k not in wanted:
            wanted.append(k)
    found = wiped_values(read_report(report_for(p, customer, file_id)))
    values = [v for k in wanted for v in found.get(k, [])]
    missing = [k for k in wanted if k not in found]
    if not values:
        return 0, len(intake.load_keep(p)), missing
    added, count = intake.keep_phrases(p, values)
    return added, count, missing


def import_rows(p: config.Paths, customer: str, read=None):
    """The customer's imports that wrote copies, newest first, one report at a time (awb.importcmd._imports takes
    them all; awb wipe-learn show and the owner console stop at the newest report that took a file, 2026-11-29):
    (stamp of the private report, its (file id, original in the vault) rows, file id -> relative path of a folder
    import). `read(path)` reads a report, read_report when it is not given."""
    from awb import intake
    from awb import report as _report

    folder = p.private_reports / customer
    reports = sorted((f for f in folder.glob("*.md*") if f.is_file()), reverse=True) if folder.is_dir() else []
    for report in reports:
        text = (read or read_report)(report)
        if "- mode: stopped for the review" in text:
            continue
        rows, paths, inside = [], {}, ""
        for line in text.splitlines():
            if line.startswith("## "):
                inside = line.strip()
                continue
            if not line.startswith("| F-"):
                continue
            cells = _cells(line)
            if inside == "## Files" and len(cells) >= 6 and intake.FILE_ID_RE.fullmatch(cells[0]) \
                    and cells[5] not in ("not moved", ""):
                rows.append((cells[0], Path(cells[5])))
            elif inside == _report.PATHS_SECTION and len(cells) >= 2 and intake.FILE_ID_RE.fullmatch(cells[0]):
                paths[cells[0]] = cells[1]
        if rows:
            yield (report.name.split(".", 1)[0], rows, paths)


def copy_out(p: config.Paths, original: Path, folder: Path) -> Path:
    """A plaintext copy of an original of the vault (a sealed one through the vault daemon) in `folder`, under the
    vault's own name (the file id and its suffix)."""
    name = original.name[:-4] if original.name.endswith(".gpg") else original.name
    dst = folder / name
    if original.suffix == ".gpg":
        from awb import vault

        answer = vault.admin_call("open_file", p.admin_sock, path=str(original))
        data = base64.b64decode(answer.get("data") or "", validate=True)
    else:
        data = original.read_bytes()
    fd = os.open(dst, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    with os.fdopen(fd, "wb") as fh:
        fh.write(data)
    return dst
