"""The learning loop of the wipe (the owner's yes of 2026-11-29): every import teaches the wipe which harmless words
it took for names, so that the next import of any project keeps them. `awb wipe-learn`.

After each `awb import` (`intake.run(..., learn=True)`) the values a guessing rule tokenised are read from the hits
of the run, with their rule, class, token and file ids. A value the register spelled has no rule, a learned form
of the run and the owner's own name ([owner], B-142) are left out, so a register match never comes here. Each value takes one of three ways (`classify`):

- learn: a [name] value of a rule that reads a name from its place, every word of it in the local German word list
  (awb/dewords.py), the hand lists of the wipe, rules/tech-terms.txt or another technical list of the wipe, none of
  them a first name, a common surname or a word with a surname or place part. It goes into the local file of learned
  exceptions at once (LEARNED_NAME, vault side, mode 600, never in the repository) and counts once the calibration
  pack let it through (`pack_check`).
- review: a value that could be a name (a person, company or place class, a first name or surname among its words, a
  rule of a title, a salutation, a sign-off, a mail header, a login) waits in the review queue (REVIEW_NAME) for the
  steering session. The queue holds no value: the customer code, the file id, the token, the rule, the reason and a
  keyed digest. `awb wipe-learn accept ID` reads the value from the private report again, checks the digest, runs
  the pack and puts it on the keep list (sealed like every keep phrase); `refuse ID` closes it.
- left: a word no list knows is most likely a real name and stays wiped. Only a dev ask (`awb wipe-learn ask`) puts
  such a word into review, because a project said it was over-scrubbed.

The calibration pack (calibration/redteam/wipe/, the method of presentations/wipe-learn-2026-11-28/ANALYSIS.md) is
the gate of every exception: an exception refused when it equals a planted value or a planted word no list knows,
or when a pack case whose input carries it leaks a value with the exception that it did not leak without it. An
exception is an exact phrase like a keep phrase, so a case whose input does not carry it cannot change: only those
cases run, in a child process with throw-away Workbenches. A registered form wins over any exception (`active`
leaves out a value the register spells; the matcher runs before every guessing rule).

Nothing here prints a value. The lines, the public report and the console carry codes, rules, reasons and counts.
"""
from __future__ import annotations

import datetime as _dt
import functools
import hashlib
import json
import os
import re
import secrets
import subprocess
import sys
import tempfile
from collections import Counter
from pathlib import Path

from awb import config

LEARNED_NAME = "wipe-learned.tsv"
REVIEW_NAME = "wipe-review.tsv"
SALT_NAME = "wipe-learn.salt"
MARKER = "# awb wipe-learn: learned exceptions of the wipe, local, never committed"
REVIEW_MARKER = "# awb wipe-learn: review queue of the wipe, codes only"

LEARNED, PENDING, REFUSED = "learned", "pending", "refused"
"""The states of a row of the learned file: counts, waits for the pack, refused by the pack."""
WAITING, ACCEPTED = "waiting", "accepted"
"""The states of a review row besides REFUSED."""

OUTCOMES = ("learned", "waiting", "refused")
"""The three counts of the import report, `awb compare` and the console."""

STRONG_RULES = frozenset((
    "salutation", "sign-off", "mail header", "reply line", "speaker label", "postal address",
    "title before spaced letters", "title", "vocative", "name after a greeting", "name closing a question", "initial", "initials", "calendar common name", "by-line",
    "lone first name", "login or handle", "first name in a host name or account of a code host", "login of a person",
    "names over two lines", "spaced letters", "Firma word or Russian legal form", "legal form",
    "legal form after lower-case words", "company label", "lone line before a company or role line",
    "syslog line", "inventory or users list", "name in lower case", "company in lower case",
))
"""Rules (in words, awb.wipe.RULE_LABELS) that read a name from a title, a salutation, a sign-off, a header, a legal
form or a login: a value they found is never learned by itself, it waits for the review."""

REASONS = ("person-class", "strong-rule", "first-name", "surname", "name-part", "unknown-word")
"""Why a value waits for the review, in the queue and in `awb wipe-learn list`."""

PACK_TIMEOUT = 900
_FILE_RE = re.compile(r"\bF-[A-Z0-9]{4}\b")
_WORD_RE = re.compile(r"[^\W\d_]+")


class LearnError(Exception):
    """A step that cannot be done. The message carries codes, never a value."""


# --------------------------------------------------------------------------- the files


def learned_file(p: config.Paths) -> Path:
    return Path(p.vault) / LEARNED_NAME


def review_file(p: config.Paths) -> Path:
    return Path(p.vault) / REVIEW_NAME


def _read_rows(path: Path, width: int) -> list[list[str]]:
    try:
        text = path.read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError):
        return []
    rows = []
    for line in text.splitlines():
        if not line or line.startswith("#"):
            continue
        cells = line.split("\t")
        if len(cells) == width:
            rows.append(cells)
    return rows


def _write_rows(path: Path, marker: str, rows: list[list[str]]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    body = marker + "\n" + "".join("\t".join(_cell(c) for c in r) + "\n" for r in rows)
    fd, tmp = tempfile.mkstemp(prefix=".%s." % path.name, dir=str(path.parent))
    try:
        os.fchmod(fd, 0o600)
        with os.fdopen(fd, "w", encoding="utf-8") as fh:
            fh.write(body)
        os.replace(tmp, path)
    except BaseException:
        try:
            os.unlink(tmp)
        except OSError:
            pass
        raise


def _cell(value: str) -> str:
    return " ".join(str(value).replace("\t", " ").split())


# learned file: state, value, rule, files, source, day, why
_LW = 7
# review file: id, state, customer, file, token, rule, why, source, day, digest
_RW = 10


def _key(value: str) -> str:
    from awb.intake.wipe import keep_key

    return keep_key(value)


_SALTS: dict[str, bytes] = {}
"""The salt of each vault once read, so that a digest of every wiped value of a report reads no file (the owner found
`show` slow on 2026-11-29)."""


def _salt(p: config.Paths) -> bytes:
    path = Path(p.vault) / SALT_NAME
    known = _SALTS.get(str(path))
    if known is not None and path.is_file():
        return known
    try:
        data = path.read_bytes()
        if len(data) >= 16:
            _SALTS[str(path)] = data
            return data
    except OSError:
        pass
    path.parent.mkdir(parents=True, exist_ok=True)
    data = secrets.token_bytes(32)
    fd = os.open(str(path), os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "wb") as fh:
        fh.write(data)
    _SALTS[str(path)] = data
    return data


def digest(p: config.Paths, value: str) -> str:
    """A keyed digest of a value (the key is a random salt of this vault): the queue finds the value in the private
    report again without holding it."""
    return hashlib.blake2b(_key(value).encode("utf-8"), key=_salt(p)[:64], digest_size=10).hexdigest()


def active(p: config.Paths, registered=None) -> tuple[str, ...]:
    """The learned exceptions that count (state learned), each once. `registered(value)` -> True drops a value the
    register spells: a registered form always wins."""
    out, seen = [], set()
    for state, value, *_ in _read_rows(learned_file(p), _LW):
        k = _key(value)
        if state != LEARNED or not k or k in seen:
            continue
        if registered is not None and registered(value):
            continue
        seen.add(k)
        out.append(value)
    return tuple(out)


def seed(p: config.Paths, values) -> None:
    """Write `values` as learned exceptions (the throw-away Workbench of a pack run, and the tests)."""
    today = _dt.date.today().isoformat()
    rows = _read_rows(learned_file(p), _LW) + [[LEARNED, v, "seed", "", "seed", today, ""] for v in values]
    _write_rows(learned_file(p), MARKER, rows)


def totals(p: config.Paths) -> dict:
    """{learned, waiting, refused} over both files: the console and `awb wipe-learn status`."""
    c: Counter = Counter()
    for state, *_ in _read_rows(learned_file(p), _LW):
        c[{LEARNED: "learned", PENDING: "waiting", REFUSED: "refused"}.get(state, "")] += 1
    for row in _read_rows(review_file(p), _RW):
        c[{ACCEPTED: "learned", WAITING: "waiting", REFUSED: "refused"}.get(row[1], "")] += 1
    return {k: c[k] for k in OUTCOMES}


# --------------------------------------------------------------------------- the classification


def _lists():
    from awb.intake.wipe import lexicon as lx
    from awb.intake.wipe import runstate as rs
    from awb import dewords

    return lx, rs, dewords


def known_word(word: str) -> bool:
    """A word of the local German list, the hand lists, the technical terms, the vendor and platform names or the
    public corpus vocabulary. Plain English words are not enough here (a common English word may be a surname)."""
    lx, rs, _ = _lists()
    low = word.casefold()
    return (low in lx._GERMAN_KNOWN or low in lx._TECH_FORMS or low in lx._VENDOR_WORDS
            or low in lx._SOURCE_PLATFORM_WORDS or low in lx._EXTRA_KNOWN or low in rs._CORPUS)


@functools.lru_cache(maxsize=1)
def _tails() -> frozenset:
    lx, _, dw = _lists()
    return dw.tail_forms(lx._NAME_TAILS)


def name_reason(word: str) -> str | None:
    """Why a word could be a name: first-name, surname, name-part (a surname or place tail or head, the leak guard
    of the local German list), else None."""
    lx, _, dw = _lists()
    low = word.casefold()
    if low in lx._FIRST_NAMES:
        return "first-name"
    if low in dw.SURNAMES:
        return "surname"
    if len(low) >= dw.MIN_LEN and dw._WORD_RE.fullmatch(low) and not dw.keep(low, frozenset(), _tails(),
                                                                              lx._NAME_HEADS):
        return "name-part"
    return None


def classify(value: str, rule: str, cls: str, ask: bool = False) -> tuple[str, str]:
    """("learn", "") | ("review", reason) | ("left", "") for one tokenised value. With `ask` (a dev ask said the
    file was over-scrubbed) a word no list knows waits for the review instead of staying wiped."""
    if cls != "unknown":
        return "review", "person-class"
    if rule in STRONG_RULES:
        return "review", "strong-rule"
    words = _WORD_RE.findall(value)
    if not words:
        return "left", ""
    for w in words:
        why = name_reason(w)
        if why:
            return "review", why
    if all(known_word(w) or known_word(w.rstrip("s")) for w in words) or known_word(value):
        return "learn", ""
    return ("review", "unknown-word") if ask else ("left", "")


# --------------------------------------------------------------------------- one run


def after_run(p: config.Paths, customer: str, hits, progress=None, registered=None, source: str | None = None,
              ask: bool = False) -> Counter:
    """Learn from the hits of one run (awb.report.Hit: value, cls, token, rule, where). Returns this run's counts
    {learned, waiting, refused}."""
    from awb.intake.wipe.runstate import LEARNED as LEARNED_RULE

    today = _dt.date.today().isoformat()
    source = source or customer
    lrows = _read_rows(learned_file(p), _LW)
    rrows = _read_rows(review_file(p), _RW)
    by_key = {_key(r[1]): r for r in lrows}
    by_digest = {r[9]: r for r in rrows}
    out: Counter = Counter()
    fresh: dict[str, list[str]] = {}
    seen: set[str] = set()
    for h in hits:
        if not h.rule or h.rule == LEARNED_RULE or h.cls == "owner" or not h.value.strip():
            continue   # the owner's own name ([owner], B-142) is no guess to learn or to review
        k = _key(h.value)
        if not k or k in seen:
            continue
        seen.add(k)
        if registered is not None and registered(h.value):
            continue
        files = sorted({m.group(0) for where in h.where for m in _FILE_RE.finditer(where)})
        way, why = classify(h.value, h.rule, h.cls, ask=ask)
        if way == "left":
            continue
        if way == "learn":
            old = by_key.get(k)
            if old is not None:
                out[{LEARNED: "learned", PENDING: "waiting", REFUSED: "refused"}[old[0]]] += 1
                continue
            row = [PENDING, h.value, h.rule, ",".join(files), source, today, ""]
            lrows.append(row)
            by_key[k] = row
            fresh[k] = row
            continue
        d = digest(p, h.value)
        old = by_digest.get(d)
        if old is not None:
            out[{ACCEPTED: "learned", WAITING: "waiting", REFUSED: "refused"}.get(old[1], "waiting")] += 1
            continue
        row = [_next_id(rrows), WAITING, customer, files[0] if files else "-", h.token, h.rule, why, source, today, d]
        rrows.append(row)
        by_digest[d] = row
        out["waiting"] += 1
    pending = [r for r in lrows if r[0] == PENDING]
    if pending:
        if progress:
            progress("learning: %d word(s) through the calibration pack" % len(pending))
        verdicts = pack_check([r[1] for r in pending])
        for r in pending:
            v = verdicts.get(r[1]) if verdicts is not None else None
            if v is None:
                continue          # the pack could not run: the row waits for `awb wipe-learn check`
            r[0], r[6] = (LEARNED, "") if v[0] else (REFUSED, v[1])
    for r in fresh.values():
        out[{LEARNED: "learned", PENDING: "waiting", REFUSED: "refused"}[r[0]]] += 1
    if lrows:
        _write_rows(learned_file(p), MARKER, lrows)
    if rrows:
        _write_rows(review_file(p), REVIEW_MARKER, rrows)
    return Counter({k: out[k] for k in OUTCOMES})


def _next_id(rows) -> str:
    n = max((int(r[0][3:]) for r in rows if re.fullmatch(r"WL-\d+", r[0])), default=0)
    return "WL-%04d" % (n + 1)


def counts_text(counts) -> str:
    return "learned %d, waiting for review %d, refused %d" % tuple(int(counts.get(k, 0)) for k in OUTCOMES)


# --------------------------------------------------------------------------- the private report


def _report_hits(text: str, file_id: str | None = None) -> list:
    """The wiped values of a private report (section Wiped) as hits; with `file_id` only those standing in it."""
    from awb import candidates
    from awb.report import Hit

    out, inside = [], False
    for line in text.splitlines():
        if line.startswith("## "):
            inside = line.strip() == "## Wiped"
            continue
        if not inside or not line.startswith("|") or line.startswith("| value") or line.startswith("| ---"):
            continue
        cells = candidates._cells(line)
        if len(cells) < 6 or not cells[0]:
            continue
        value, cls, token, rule, _, where = cells[:6]
        cls = {"name": "unknown"}.get(cls, cls)
        if file_id and file_id not in where:
            continue
        out.append(Hit(token=token, cls=cls, value=value, where={where: []}, rule=rule))
    return out


def _customer_of(p: config.Paths, code: str) -> str:
    from awb import codes, projects

    if not codes.is_project_code(code):
        raise LearnError("a project code reads tcp-xxxx")
    project = next((pr for pr in projects.load(p) if pr.code == code), None)
    if project is None:
        raise LearnError("%s is not a project of this host" % code)
    return project.customer if project.customer != projects.NO_CUSTOMER else code


def ask(p: config.Paths, code: str, file_id: str, tokens=(), ask_id: str | None = None, progress=None) -> Counter:
    """A dev ask about an over-scrubbed file: the values behind `tokens` (all wiped values of the file when none is
    named) go the way of `classify` with `ask`, read from the newest private report that took the file."""
    from awb import candidates

    if not re.fullmatch(r"F-[A-Z0-9]{4}", file_id or ""):
        raise LearnError("a file id reads F-XXXX")
    customer = _customer_of(p, code)
    try:
        text = candidates.read_report(candidates.report_for(p, customer, file_id))
    except (candidates.ReviewError, OSError) as err:
        raise LearnError("no private report of %s took %s (%s)" % (customer, file_id, type(err).__name__)) from None
    hits = _report_hits(text, file_id)
    if tokens:
        wanted = {candidates._token_key(t) for t in tokens}
        if "" in wanted:
            raise LearnError("a token reads like \"name 2\"")
        hits = [h for h in hits if h.token in wanted]
    return after_run(p, customer, hits, progress=progress, source="ask %s" % (ask_id or code), ask=True)


class Reports:
    """The private reports of one call (`show`, `accept`, a page of the owner console), each read once: a sealed
    report is opened by the vault daemon, and before 2026-11-29 every row read every report of its customer again.
    Held in memory for the call only, never written."""

    def __init__(self, p: config.Paths):
        self.p = p
        self._text: dict[Path, str] = {}
        self._for: dict[tuple[str, str | None], Path] = {}
        self._values: dict[Path, dict[str, str]] = {}

    def text(self, path: Path) -> str:
        from awb import candidates

        if path not in self._text:
            self._text[path] = candidates.read_report(path)
        return self._text[path]

    def report_for(self, customer: str, file_id: str | None) -> Path:
        """As candidates.report_for, each report read once."""
        from awb import candidates

        key = (customer, file_id)
        if key not in self._for:
            if file_id is None:
                self._for[key] = candidates.latest_report(self.p, customer)
            else:
                folder = self.p.private_reports / customer
                reports = sorted(f for f in folder.glob("*.md*") if f.is_file()) if folder.is_dir() else []
                found = next((r for r in reversed(reports) if file_id in candidates._report_files(self.text(r))),
                             None)
                if found is None:
                    raise candidates.ReviewError("no private report of %s took the file %s" % (customer, file_id))
                self._for[key] = found
        return self._for[key]

    def value(self, row: list[str]) -> str | None:
        """The value of a review row: the wiped value of its report whose digest the row holds."""
        from awb import candidates

        customer, file_id, want = row[2], row[3], row[9]
        try:
            path = self.report_for(customer, file_id if file_id != "-" else None)
            if path not in self._values:
                self._values[path] = {digest(self.p, h.value): h.value for h in reversed(_report_hits(self.text(path)))}
        except (candidates.ReviewError, OSError):
            return None
        return self._values[path].get(want)


def _review_value(p: config.Paths, row: list[str], reports: Reports | None = None) -> str | None:
    return (reports or Reports(p)).value(row)


def _show_module():
    """awb wipe-learn show is the owner's command: its module (it reads originals of the vault through the readers of
    the intake) is loaded by name, so the owner console, which imports this module, never reaches it."""
    import importlib

    return importlib.import_module("awb.wipelearn_show")


OWNER_REFUSED = "owner"
"""The reason cell of a review row the owner refused (the CLI `refuse` or a mark on the owner console)."""


def review(p: config.Paths, refuse=(), accept=(), progress=None) -> list[tuple[str, str, str]]:
    """Refuse the rows of `refuse` and accept the rows of `accept`, the accepted values through the calibration pack
    in one run (one child process, each case built once, its run without an exception once; a value runs only in
    the cases that carry it, so a new leak is laid to the value that caused it). Returns (id, kind, text) per id,
    kind one of learned, refused-pack, refused-owner, waiting (left waiting, the text says why) or none (no such
    row, or decided before). A refused row only closes in the queue: the register is never touched. The file is
    read again before it is written, so a row an import added meanwhile stays."""
    from awb import intake

    rows = _read_rows(review_file(p), _RW)
    by_id = {r[0]: r for r in rows}
    out: dict[str, tuple[str, str, str]] = {}
    change: dict[str, tuple[str, str]] = {}
    for i in list(dict.fromkeys(list(refuse) + list(accept))):
        r = by_id.get(i)
        if r is None:
            out[i] = (i, "none", "no such review row")
        elif r[1] != WAITING:
            out[i] = (i, "none", "already %s" % r[1])
    for i in dict.fromkeys(refuse):
        if i not in out:
            change[i] = (REFUSED, OWNER_REFUSED)
            out[i] = (i, "refused-owner", "refused")
    reports = Reports(p)
    values: dict[str, str] = {}
    for i in dict.fromkeys(accept):
        if i in out:
            continue
        value = reports.value(by_id[i])
        if value is None:
            out[i] = (i, "waiting", "not found in the private report, left waiting")
        else:
            values[i] = value
    if values:
        if progress:
            progress("learning: %d word(s) through the calibration pack" % len(set(values.values())))
        verdicts = pack_check(list(values.values()))
        keep = []
        for i, value in values.items():
            v = (verdicts or {}).get(value)
            if v is None:
                out[i] = (i, "waiting", "the calibration pack could not run, left waiting")
            elif not v[0]:
                change[i] = (REFUSED, v[1])
                out[i] = (i, "refused-pack", "refused by the pack: %s" % v[1])
            else:
                keep.append(value)
                change[i] = (ACCEPTED, None)
                out[i] = (i, "learned", "learned (keep list)")
        if keep:
            intake.keep_phrases(p, keep)
    if change:
        rows = _read_rows(review_file(p), _RW)
        for r in rows:
            if r[0] in change and r[1] == WAITING:
                r[1] = change[r[0]][0]
                if change[r[0]][1] is not None:
                    r[6] = change[r[0]][1]
        _write_rows(review_file(p), REVIEW_MARKER, rows)
    return [out[i] for i in dict.fromkeys(list(refuse) + list(accept))]


def decide(p: config.Paths, ids, accept: bool) -> list[tuple[str, str]]:
    """Accept or refuse review rows by id (`awb wipe-learn accept|refuse`): `review` with every id on one side, so
    an accept runs the pack once for all of them. Returns (id, outcome)."""
    got = review(p, accept=ids) if accept else review(p, refuse=ids)
    return [(i, text) for i, _, text in got]


def recheck(p: config.Paths, progress=None) -> Counter:
    """The rows that wait for the pack, once more."""
    rows = _read_rows(learned_file(p), _LW)
    pending = [r for r in rows if r[0] == PENDING]
    out: Counter = Counter()
    if not pending:
        return out
    if progress:
        progress("learning: %d word(s) through the calibration pack" % len(pending))
    verdicts = pack_check([r[1] for r in pending])
    for r in pending:
        v = verdicts.get(r[1]) if verdicts is not None else None
        if v is None:
            out["waiting"] += 1
            continue
        r[0], r[6] = (LEARNED, "") if v[0] else (REFUSED, v[1])
        out["learned" if v[0] else "refused"] += 1
    _write_rows(learned_file(p), MARKER, rows)
    return out


# --------------------------------------------------------------------------- the calibration pack


def pack_dir() -> Path:
    return Path(__file__).resolve().parents[1] / "calibration" / "redteam" / "wipe"


def pack_check(values) -> dict | None:
    """value -> (passed, why) for each value, run by the calibration pack in a child process; None when the pack is
    not on this host or the child failed. The values go through standard input, never the command line."""
    values = [v for v in dict.fromkeys(values) if v.strip()]
    if not values:
        return {}
    root = pack_dir().parents[2]
    if not (pack_dir() / "harness.py").is_file():
        return None
    env = {k: v for k, v in os.environ.items() if not k.startswith("AWB_") or k == "AWB_DE_WORDS"}
    env["AWB_REPO"] = str(root)
    env["PYTHONPATH"] = str(root)
    try:
        res = subprocess.run([sys.executable, "-c", "from awb import wipelearn; wipelearn._pack_child()"],
                             input=json.dumps(values), capture_output=True, text=True, cwd=str(root), env=env,
                             timeout=PACK_TIMEOUT)
    except (OSError, subprocess.TimeoutExpired):
        return None
    if res.returncode != 0:
        return None
    try:
        data = json.loads(res.stdout.strip().splitlines()[-1])
    except (ValueError, IndexError):
        return None
    return {v: (bool(data[v][0]), str(data[v][1])) for v in values if isinstance(data.get(v), list)}


def _load_harness():
    import importlib.util

    path = pack_dir() / "harness.py"
    spec = importlib.util.spec_from_file_location("awb_wipe_pack_harness", path)
    mod = importlib.util.module_from_spec(spec)
    assert spec.loader is not None
    spec.loader.exec_module(mod)
    return mod


def _fold(text: str) -> tuple[str, str]:
    from awb.intake.wipe import keep_key

    k = keep_key(text)
    return k, re.sub(r"[\W_]+", "", k)


def _case_text(case: dict, folder: Path) -> str | None:
    """The text of a case's input as far as it can be read without the intake; None when it cannot (then the case
    runs for every value)."""
    import shutil
    import zipfile

    path = Path(case["build"](folder))
    data = path.read_bytes()
    if zipfile.is_zipfile(path):
        parts = []
        with zipfile.ZipFile(path) as z:
            for name in z.namelist():
                raw = z.read(name).decode("utf-8", errors="ignore")
                parts += [re.sub(r"<[^<>]*>", " ", raw), re.sub(r"<[^<>]*>", "", raw)]
        return "\n".join(parts)
    if data[:4] == b"%PDF":
        if not shutil.which("pdftotext"):
            return None
        res = subprocess.run(["pdftotext", "-layout", str(path), "-"], capture_output=True, timeout=60)
        return res.stdout.decode("utf-8", errors="ignore") if res.returncode == 0 else None
    return data.decode("utf-8", errors="ignore")


def _carries(text, value: str) -> bool:
    """True when the input text of a case (or its two folds, `_fold(text)`, computed once per case) carries `value`;
    a case whose text could not be read carries every value."""
    if text is None:
        return True
    k, s = _fold(value)
    tk, ts = _fold(text) if isinstance(text, str) else text
    return bool((k and k in tk) or (s and s in ts))


def judge(values, cases, run) -> dict:
    """value -> [passed, why] by the pack: refused when it equals a planted value or a planted word no list knows,
    or when a case whose input carries it leaks more values with the exception than without. `cases` is a list of
    (case, text or None); `run(case, exceptions)` -> the set of leaked value indexes of the case. The text of each
    case is folded once for all values (before 2026-11-29 once per value and case: two thirds of a batch's time)."""
    planted, planted_words = set(), set()
    for case, _ in cases:
        for v in case.get("values") or []:
            planted.add(_fold(v)[0])
            planted_words |= {w.casefold() for w in _WORD_RE.findall(v) if not known_word(w)}
    folded = [(case, _fold(text) if text is not None else None) for case, text in cases]
    out: dict = {}
    base: dict = {}
    for value in values:
        k = _fold(value)[0]
        if k in planted or any(w.casefold() in planted_words for w in _WORD_RE.findall(value)):
            out[value] = [False, "planted value"]
            continue
        verdict = [True, ""]
        for case, text in folded:
            if not _carries(text, value):
                continue
            if case["id"] not in base:
                base[case["id"]] = run(case, ())
            if not run(case, (value,)) <= base[case["id"]]:
                verdict = [False, "new leak in pack case %s" % case["id"]]
                break
        out[value] = verdict
    return out


def _pack_child() -> None:
    values = json.loads(sys.stdin.read() or "[]")
    h = _load_harness()
    with tempfile.TemporaryDirectory(prefix="awb-wipe-pack-") as tmp:
        work = Path(tmp)
        cases = []
        for path in sorted(pack_dir().glob("cases_*.py")):
            for case in h.load_cases(path):
                folder = Path(tempfile.mkdtemp(dir=tmp))
                try:
                    text = _case_text(case, folder)
                except Exception:  # noqa: BLE001  a case that cannot be built here runs for every value
                    text = None
                cases.append((case, text))

        def run(case, exceptions):
            rec = h.run_once(case, work, exceptions=tuple(exceptions))
            import shutil
            shutil.rmtree(rec.pop("workbench"), ignore_errors=True)
            return {leak["value"] for leak in rec["leaks"]} | ({-1} if rec["error"] else set())

        print(json.dumps(judge(values, cases, run)))


# --------------------------------------------------------------------------- the command


def main(argv: list[str] | None = None) -> int:
    from awb.cli import SafeParser

    ap = SafeParser(prog="awb wipe-learn", description="The learning loop of the wipe: learned exceptions, the "
                    "review queue and the calibration pack. Codes and counts only, never a value.")
    sub = ap.add_subparsers(dest="cmd", required=True)
    sub.add_parser("status", help="learned, waiting and refused counts")
    sub.add_parser("list", help="the review rows that wait: id, customer, file, token, rule, reason")
    a = sub.add_parser("ask", help="a dev ask about an over-scrubbed file: its tokens into the loop")
    a.add_argument("code")
    a.add_argument("--file", dest="file_id", required=True)
    a.add_argument("--token", action="append", default=[])
    a.add_argument("--ask", dest="ask_id", default=None, help="the id of the dev ask (2026-11-29-tcp-j5sy-2)")
    for name in ("accept", "refuse"):
        s = sub.add_parser(name, help="%s review rows by id (WL-0001)" % name)
        s.add_argument("ids", nargs="+")
    s = sub.add_parser("show", help="owner only, to his terminal: the value of each waiting row (or of the rows "
                       "named) and the line of the original around it")
    s.add_argument("ids", nargs="*")
    sub.add_parser("check", help="the words that wait for the calibration pack, once more")
    try:
        args = ap.parse_args(argv)
    except SystemExit as exc:
        return 0 if exc.code in (0, None) else 2
    p = config.paths()

    def say(line):
        print(line, file=sys.stderr, flush=True)

    try:
        if args.cmd == "status":
            print("wipe-learn: %s" % counts_text(totals(p)))
        elif args.cmd == "list":
            rows = [r for r in _read_rows(review_file(p), _RW) if r[1] == WAITING]
            if not rows:
                print("no review row waits")
            for r in rows:
                print("%s %s %s %s rule \"%s\" reason %s, from %s, %s" % (r[0], r[2], r[3], r[4], r[5], r[6], r[7],
                                                                          r[8]))
            if rows:
                print("awb wipe-learn show to see the values (owner only)")
        elif args.cmd == "ask":
            got = ask(p, args.code, args.file_id, args.token, args.ask_id, progress=say)
            print("wipe-learn %s %s: %s" % (args.code, args.file_id, counts_text(got)))
        elif args.cmd in ("accept", "refuse"):
            for i, outcome in decide(p, args.ids, accept=args.cmd == "accept"):
                print("%s: %s" % (i, outcome))
        elif args.cmd == "show":
            for line in _show_module().show(p, args.ids):
                print(line)
        elif args.cmd == "check":
            got = recheck(p, progress=say)
            print("wipe-learn check: %s" % counts_text(got))
    except LearnError as err:
        print("awb wipe-learn: %s" % err, file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
