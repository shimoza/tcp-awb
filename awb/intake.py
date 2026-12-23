"""The intake: the only way customer material enters the Workbench.

`run` takes files from the vault inbox (or anywhere), reads each one with `awb.extract`, finds registered
forms and structured data in everything detection can see and writes one sanitised Markdown copy per file to
`<shared>/outbox/<CUST>/<file id>.md` (`<shared>/outbox/<tcp-xxxx>/` for a project without a customer): the
registered forms become their codes, structured data (a mail, bank data, a phone number) its tokens and every
string the candidate rules of `awb.wipe` recognise as a name a token of its class ([person 1], [company 1], [place 1], [name 1]), numbered per run (the owner of the host is always [owner]); the forms of every wiped person and company are learned and wiped wherever
they stand again in the run (wipe mode, T4). Nothing stops for a name: `run(..., review=True)` is the one stop, for
the rare case where a name must stay distinguishable by a code. Every output is checked once more before it
counts. Originals move to
`<vault>/originals/<CUST>/` under their file id, only after that check passed. The public report goes next to
the outputs and carries codes, classes and counts. The private report goes to the vault and carries the rest.

When the vault is encrypted (register.tsv.gpg), the register is read through the vault daemon and every
original and private report of the run is sealed right after it is written (`seal_file` of the daemon writes
`<file>.gpg` and removes the plaintext). A file that cannot be sealed because no vault daemon answers stays in
plaintext inside the vault and is counted in `IntakeResult.unsealed`. When the daemon answers and refuses the seal
(locked, busy with a reload, refused), the run is undone: its originals go back where they came from, its outputs,
pictures and reports are removed and the run fails, so nothing of it stays in the vault in plaintext (D-T2h).

The entry keeps registered names and real secrets only (DMZ 1, 2026-11-25): an IP address, a host name and a web address
(`patterns.ENTRY_KEPT`), a hash, a UUID and a tenant or project number stay as written, no finding and no token; the
engine of the run is `_Engine(entries, entry=True)`. The laptop clean builds its engine without it.

The original file name is treated as text: it is scanned and never used for an output. Nothing in this
module writes a matched value, a form or an original name into an exception, a log line or the public side.

`run_text` takes one text in the same way, the door of `awb import --paste` (awb/pastein.py): the door shapes the
text (a signature, a speaker, a table column) on the engine the run gives it; the self-test, the lock, the customer,
the final check, the reports and the undo are the run's.

The intake is a package (F1 step 8). This module holds the run and is the door to its parts in awb/intake/:
`engine` (detection, tokens and replacement, the candidates and the final check of an output), `keep` (the keep
list) and `wipe` (the candidate rules by family, also reached as `awb.wipe`). Every name of a part is reached here
(awb/parts.py).
"""
from __future__ import annotations

import base64
import os
import re
import shutil
import stat
import tempfile
from contextlib import contextmanager, nullcontext
from functools import wraps
import time
from collections import Counter
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path

from awb import cleanlogs, codes, config, gate, parts, register
from awb import extract as _extract
from awb.extract import text as _extract_text
from awb import images as _images
from awb import report as _report

__path__ = [os.path.join(os.path.dirname(__file__), "intake")]
"""The parts of the intake live in awb/intake/: with this path this module is their package (F1 step 8) and stays
the one door every caller imports."""

from awb.intake import wipe  # noqa: E402
from awb.intake import copycheck  # noqa: E402
from awb.intake import fastpath as _fastpath  # noqa: E402
from awb import putbase as _putbase  # noqa: E402
from awb.intake.engine import FILE_ID_RE, IntakeError, _Engine, _body_hits  # noqa: E402
from awb.intake.keep import load_keep  # noqa: E402
from awb.matcher import Span  # noqa: E402

NEW = "new"


def _registered(engine: _Engine):
    """value -> True when the register spells it or one of its words (a registered form wins over a learned
    exception of the wipe)."""
    def spelled(value: str) -> bool:
        return any(s in engine._skeletons for s in [wipe.skeleton(value)] + [wipe.skeleton(w) for w in value.split()])
    return spelled


def prior_codes(p: config.Paths, cust: str) -> dict[tuple[str, str], str]:
    """(class, canonical value) -> code of every structured value the earlier imports of `cust` replaced (section
    Replacements of its private reports, the newest import winning): the same server, address or bank code keeps its
    code on a redo and in a later import (tcp-s5i3, tcp-7c7b 2026-11-29). A report that cannot be read adds nothing.
    Owner side only: the map never leaves the run."""
    from awb import candidates
    from awb.intake.engine import _canon

    folder = p.private_reports / cust
    out: dict[tuple[str, str], str] = {}
    if not folder.is_dir():
        return out
    for path in sorted(f for f in folder.glob("*.md*") if f.is_file()):
        try:
            text = candidates.read_report(path)
        except Exception:
            continue
        inside = False
        for line in text.splitlines():
            if line.startswith("## "):
                inside = line.strip() == "## Replacements"
                continue
            if not inside or not line.startswith("| ") or line.startswith(("| token", "| ---")):
                continue
            cells = candidates._cells(line)
            if len(cells) < 3:
                continue
            token, cls, value = cells[:3]
            if cls.upper() in codes.DATA_KINDS and token.startswith(cls.upper() + "-") and codes.is_code(token):
                out[(cls, _canon(cls, value))] = token
    return out


def customer_code_key(p: config.Paths, cust: str) -> bytes:
    """The key of the new codes of `cust`: derived from the random salt of the vault (awb/wipelearn.py), so a value
    gets the same code in every run and nobody without the vault can tell a value from its code."""
    import hashlib

    from awb.wipelearn import _salt

    return hashlib.blake2b(("codes\0" + cust).encode("utf-8"), key=_salt(p)[:64]).digest()


def _learned_keep(engine: _Engine, p: config.Paths) -> tuple[str, ...]:
    """The learned exceptions of the wipe (awb/wipelearn.py) that count, kept like keep phrases."""
    from awb.wipelearn import active

    return active(p, registered=_registered(engine))


@dataclass
class IntakeResult:
    customer: str
    outputs: list[Path]
    public_report: Path
    private_report: Path
    states: dict[str, str]    # file id -> state
    unsealed: int = 0         # vault files of this run left in plaintext because sealing failed (encrypted vault)
    wiped: Counter = field(default_factory=Counter)   # token class (person, owner, company, place, name) -> replacements
    held: list[str] = field(default_factory=list)     # file ids the final check withheld; their originals stay
    pictures: int = 0         # pictures held on the vault side, released only by awb images release (package members too)
    reviewed: int = 0         # candidates handed to the review of --review
    candidates: int = 0       # distinct values the candidate rules found in detection (all of them wiped)
    gate_left: dict[str, list[str]] = field(default_factory=dict)   # output name -> gate classes still in the copy
    kept: Counter = field(default_factory=Counter)    # reason -> candidates and numbers the checks kept as written
    learn: Counter = field(default_factory=Counter)   # the learning loop (awb/wipelearn.py): learned, waiting, refused
    stamp: str = ""           # the stamp of the private report: what `awb import CODE --redo STAMP` takes
    failed: list[str] = field(default_factory=list)   # file ids with no copy whose original is in the vault (importfail)
    picture_files: list[str] = field(default_factory=list)  # file ids of a PNG, JPEG or WEBP of its own, held
    lab_input: dict = field(default_factory=dict)     # the copies put into input/ of the lab bucket (awb/inputcopy.py)
    trees: dict = field(default_factory=dict)         # file id -> its folder of member copies in the outbox (packages)
    members: Counter = field(default_factory=Counter)  # member copies: copied, withheld
    returned: dict = field(default_factory=dict)      # file id -> the return path of a put (awb/putbase.py, B-133)

    @property
    def blocked(self) -> bool:
        """Always False: wipe mode never blocks (the callers and tests of the first release still ask)."""
        return False



# --------------------------------------------------------------------------- the run


def safe_new_code(entries: list[register.Entry], kind: str, taken: set[str] | frozenset[str] = frozenset()) -> str:
    """A fresh top-level code (register.next_code) that carries no register form and no structured shape."""
    engine = _Engine(entries)
    engine.used |= set(taken)
    for _ in range(1000):
        code = register.next_code(list(entries), kind)
        if code not in engine.used and engine.safe(code):
            return code
    raise IntakeError("could not find a free %s code" % kind)


def project_customer_code(code: str) -> str:
    """CUST- and the four characters of the project code (tcp-q7m4 -> CUST-Q7M4)."""
    return "CUST-" + code.split("-", 1)[1].upper()


def pair_is_free(p: config.Paths, entries, engine, cust: str) -> bool:
    """The customer code is in no register entry, no issued folder and no row of the project list, and is safe."""
    from awb import projects

    taken = issued_codes(p) | set(register.codes(entries)) | {r.customer for r in projects.load(p)}
    return codes.is_code(cust) and cust not in taken and engine.safe(cust)


def new_pair(p: config.Paths) -> tuple[str, str]:
    """A fresh pair (project code, customer code) of the same four characters: tcp-xxxx and CUST-XXXX. A pair of
    which either code is taken is drawn again, never one code without the other."""
    from awb import projects

    entries = register.load(p.register)
    engine = _Engine(entries)
    taken = {r.code for r in projects.load(p)}
    for _ in range(1000):
        code = codes.new_project_code("tcp", taken)
        cust = project_customer_code(code)
        if pair_is_free(p, entries, engine, cust):
            return code, cust
        taken.add(code)
    raise IntakeError("could not find a free pair of project and customer code")


def issued_codes(p: config.Paths) -> set[str]:
    """Customer codes that earlier intakes used: the folders on both sides."""
    out: set[str] = set()
    for base in (p.private_reports, p.originals, p.outbox):
        try:
            out.update(d.name for d in base.iterdir() if d.is_dir() and codes.is_code(d.name))
        except OSError:
            pass
    return out


def _resolve_customer(customer: str, entries: list[register.Entry], p: config.Paths) -> tuple[str, bool]:
    if isinstance(customer, str) and codes.is_project_code(customer):
        # a project without a customer: its copies go out under the project code and nothing becomes a customer
        # code; registered forms of any customer still become their codes
        return customer, False
    if customer == NEW:
        return safe_new_code(entries, "CUST", issued_codes(p)), True
    if (not isinstance(customer, str) or not codes.is_code(customer) or customer.count("-") != 1
            or codes.kind_of(customer) != "CUST"):
        raise IntakeError("customer must be a top-level CUST code or new")
    states = {e.status for e in entries if e.code == customer}
    if states and "active" not in states:
        raise IntakeError("customer %s is retired in the register" % customer)
    if not states and customer not in issued_codes(p):
        raise IntakeError("customer %s is not in the register and no earlier intake issued it" % customer)
    return customer, False


def _taken_ids(p: config.Paths, customer: str) -> set[str]:
    out: set[str] = set()
    for base in (p.originals / customer, p.outbox / customer):
        try:
            for f in base.iterdir():
                m = FILE_ID_RE.match(f.name)
                if m:
                    out.add(m.group(0))
        except OSError:
            pass
    return out


def _meta_text(meta: dict) -> str:
    lines = []
    for key, value in meta.items():
        if isinstance(value, (list, tuple)):
            value = " ".join(str(v) for v in value)
        if isinstance(value, dict):
            value = " ".join("%s %s" % kv for kv in value.items())
        if isinstance(value, str) and value.strip():
            lines.append("%s: %s" % (key, value))
    return "\n".join(lines)


def _label_of(ex) -> str:
    return str(ex.meta.get("member") or ex.meta.get("attachment") or "")


def _walk(ex, part_id: str):
    """(part id, extraction) for an extraction and all its children, parent first."""
    yield part_id, ex
    for i, child in enumerate(ex.children or [], start=1):
        yield from _walk(child, "%s.%d" % (part_id, i))


def _member_rel(name: str) -> str:
    """The path of an archive member as a relative path of the tree (`_relative_path`): backslashes as slashes, a
    leading ./ dropped. An absolute path or one with a dot-dot piece is no path ("") and its copy stays in the
    Markdown copy: no member is ever written outside the folder of its file."""
    if not isinstance(name, str):
        return ""
    value = name.replace("\\", "/")
    while value.startswith("./"):
        value = value[2:]
    return _relative_path(value.rstrip("/")) if not value.startswith("/") else ""


def _member_paths(ex, fid: str) -> dict[str, str]:
    """part id -> path in the archive tree of every member of an archive (zip, tar) that is no archive itself; a member
    of an archive nested in it lies below the nested archive's own path. Empty for any other file and for a single
    compressed file (report.txt.gz)."""
    out: dict[str, str] = {}
    if ex.kind not in _extract.ARCHIVE_KINDS or ex.meta.get("compressed_single_file"):
        return out

    def walk(node, pid: str, prefix: str) -> None:
        for i, child in enumerate(node.children or [], start=1):
            cid = "%s.%d" % (pid, i)
            rel = _member_rel(str(child.meta.get("member") or ""))
            if not rel:
                continue
            if child.kind in _extract.ARCHIVE_KINDS and not child.meta.get("compressed_single_file"):
                walk(child, cid, prefix + rel + "/")
            else:
                out[cid] = prefix + rel
    walk(ex, fid, "")
    return out


TREE_KINDS = ("text", "json")
"""The member kinds of a package that get a copy of their own in the tree: source, configuration and plain text (a
csv, an html page or a document keeps its text in the Markdown copy of the file)."""
TREE_WITHHELD = "_paths-withheld"
"""The folder of the tree for a member whose wiped path the final check withheld: its copy is named by its part id."""
PATH_BATCH = 200
"""Wiped member paths checked together in one text (the check of a longer text costs more than its share)."""
PROGRESS_EVERY = 1.0
"""Seconds between two progress lines of one file (dev ask of 2026-12-10)."""


class _Ticker:
    """The progress of one file on the owner's terminal: stage and members done of the total, at most one line per
    PROGRESS_EVERY seconds. Carries the file id and counts, never a name."""

    def __init__(self, progress):
        self.progress = progress
        self.last = time.monotonic()

    def __call__(self, stage: str, done: int, total: int) -> None:
        if not self.progress:
            return
        now = time.monotonic()
        if now - self.last < PROGRESS_EVERY:
            return
        self.last = now
        self.progress("%s: %d of %d members" % (stage, done, total) if total else "%s: %d members" % (stage, done))


def _suffix(name: str, engine: _Engine) -> str:
    """The original suffix when it is a plain short suffix that carries nothing, else none."""
    suffix = Path(name).suffix
    if re.fullmatch(r"\.[A-Za-z0-9]{1,8}", suffix) and not engine.final_hits(suffix[1:], candidates=False):
        return suffix.lower()
    return ""


def _output_text(record: _report.FileRecord, bodies: dict[str, str]) -> str:
    lines: list[str] = []
    rows: list[str] = []
    for i, part in enumerate(record.parts):
        state = record.tree_state.get(part.part_id)
        if i and state:
            # a member with a copy of its own in the tree: its body is not repeated here, the listing above names it;
            # a row only for a member withheld or one whose path was withheld
            copy = "%s/%s" % (record.file_id, record.tree_public[part.part_id]) if state == "copied" else state
            if state != "copied" or copy.startswith("%s/%s/" % (record.file_id, TREE_WITHHELD)):
                rows.append("| %s | %s | %s | %s |" % (part.part_id, _report._cell(copy), part.kind,
                                                       _report._cell("; ".join(part.public_notes) or "none")))
            continue
        if i == 0:
            lines += ["# %s" % part.part_id, ""]
        else:
            lines += ["", "## %s" % part.part_id, ""]
        lines.append("- file id: %s" % part.part_id)
        lines.append("- kind: %s" % part.kind)
        if i == 0 and record.public_path:
            lines.append("- path: %s" % record.public_path)
        lines.append("- state: %s" % part.state)
        lines.append("- notes: %s" % ("; ".join(part.public_notes) or "none"))
        body = bodies.get(part.part_id, "")
        if body.strip():
            lines += ["", body.strip("\n")]
    if record.tree_state:
        copied = sum(1 for v in record.tree_state.values() if v == "copied")
        lines += ["", "## Member copies", "",
                  "%d member(s) of this package have a wiped copy of their own in the folder %s/ next to this file "
                  "(input/%s/ of the project), with the folder tree of the package; the names in each are wiped like "
                  "this text. %d withheld." % (copied, record.file_id, record.file_id, len(record.tree_state) - copied)]
        if rows:
            lines += ["", "| member | copy | kind | notes |", "| --- | --- | --- | --- |"] + rows
    return "\n".join(lines) + "\n"


PATH_WITHHELD = "withheld, see the private report"


def _relative_path(value) -> str:
    """A relative path of a folder import as the copy carries it: forward slashes, no empty, dot or dot-dot piece,
    no control character; anything else is no path ("")."""
    if not isinstance(value, str) or not value or any(ord(c) < 32 or ord(c) == 127 for c in value):
        return ""
    pieces = value.replace("\\", "/").split("/")
    if any(x in ("", ".", "..") for x in pieces):
        return ""
    return "/".join(pieces)


_PATH_KEPT_RE = re.compile(r"\[[a-z]+(?: [a-z]+)*(?: \d+)?\]|(?<![^\W_])[A-Z]{1,6}-[A-Z2-7]{4}(?:-[A-Z]+-\d+)*(?![^\W_])")
"""What a wiped piece of a path already carries and the word pass leaves alone: a token and a code."""
_PATH_RUN_RE = re.compile(r"[^\W\d_]+")
_PATH_ACRONYM_MAX = 5


def _path_words(piece: str) -> list[tuple[int, int]]:
    """The words of one piece of a path: its runs of letters, cut again at a change of case (NameBackup: Name,
    Backup; XMLExport: XML, Export). Underscores, hyphens, dots, digits and spaces stand between them."""
    out = []
    for m in _PATH_RUN_RE.finditer(piece):
        run, start = m.group(0), m.start()
        last = 0
        for i in range(1, len(run)):
            if run[i].isupper() and (run[i - 1].islower() or run[i + 1:i + 2].islower()):
                out.append((start + last, start + i))
                last = i
        out.append((start + last, start + len(run)))
    return out


def _wipe_path_words(engine: _Engine, piece: str, where: str) -> str:
    """A piece of a path wiped word by word (G6). A piece is one word with no sentence around it: the candidate
    rules have nothing to read and a learned form glued to its neighbours is not found (Angebot-NAME-2026.docx,
    NAMEBackup). So every word of the piece that is a learned form of the run becomes its token, with no
    neighbour rule, and a capitalised word that no list knows becomes a name token: a file name carries names far
    more often than terms, and the copy is found by its file id. `awb import --trusted` guesses nothing, here too.
    Tokens, codes, lower-case words and short acronyms stay."""
    from awb.intake.wipe.lexicon import _dictionary_word, _known_word, _letters
    state = engine.wipe
    kept = [m.span() for m in _PATH_KEPT_RE.finditer(piece)]
    keep_words = {w.casefold() for k in engine.keep for w in k.split()}
    out, last = [], 0
    for a, b in _path_words(piece):
        if any(x < b and a < y for x, y in kept):
            continue
        word = piece[a:b]
        # in a path of a code file a word in lower case names a module, a script or a host, never a learned name
        # (tcp-7c7b 2026-12-09: a portal module became wiped_person_1 in every import of the code)
        lower_code = state.code and not word[:1].isupper()
        key = None if state.trusted or lower_code else state.learned.key_of_word(word)
        if key is not None:
            span = Span(a, b, key[0], "L:%s:%s" % key)
        elif (not state.trusted and word[:1].isupper() and _letters(word) >= 3 and word.casefold() not in keep_words
              and not (word.isupper() and len(word) <= _PATH_ACRONYM_MAX)
              and not _known_word(word) and not _dictionary_word(word)):
            span = Span(a, b, "unknown", None, "path word")
        else:
            continue
        token = engine.token_for(span, word)
        engine.record(where, span, word, token)
        out += [piece[last:a], token]
        last = b
    return "".join(out) + piece[last:]


def _public_path(engine: _Engine, path: str, where: str) -> str:
    """The relative path with every piece wiped like the content (registered forms, structured data, candidates
    and learned forms of the run, secrets, the gate classes) and then word by word (`_wipe_path_words`). A path in
    which the final check still finds something is withheld: the copy says so and the private report keeps the
    path."""
    code = _code_path(path)
    with code_prose(engine, code):
        return _public_path_of(engine, path, where, code)


def _public_path_of(engine: _Engine, path: str, where: str, code: bool) -> str:
    """`_public_path` with the code flag of the engine set for a path of a code file."""
    out = []
    for piece in path.split("/"):
        clean = _path_piece(engine, piece, where, code)
        if not clean:
            return PATH_WITHHELD
        out.append(clean)
    masked = "/".join(out)
    return masked if _path_line_clean(engine, masked) else PATH_WITHHELD


def _path_piece(engine: _Engine, piece: str, where: str, code: bool) -> str:
    """One piece of a path wiped (`_public_path`); "" when it cannot stand as a piece of a path."""
    counts: Counter = Counter()
    if engine.fast is not None:
        clean, _ = engine.fast.wipe(cleanlogs.wipe_secrets(piece, counts), where)
    else:
        clean, _ = engine.sanitize(cleanlogs.wipe_secrets(piece, counts), where)
        clean = _wipe_path_words(engine, clean, where)
    clean = gate.wipe_gate_classes(clean)[0]
    if code:
        # the path of a code file names a module or a script: every token in the form the code carries
        clean = code_safe_tokens(engine, clean, always=True, original=piece)
    if not clean or "/" in clean or "\n" in clean:
        return ""
    return clean


def _path_line_clean(engine: _Engine, masked: str) -> bool:
    """The final check of wiped paths (one per line): the lines as the copy carries them and their pieces apart, as the
    candidate rules read a line of prose. On the trusted fast path its final check (awb/intake/fastpath.py)."""
    if engine.fast is not None:
        return not engine.fast.final_hits(masked)
    line = "".join("- path: %s\n" % m for m in masked.split("\n"))
    return not (engine.leaks(line, candidates=False) or _body_hits(engine, line)
                or _body_hits(engine, masked.replace("/", " / ")) or not _public_safe(engine, masked))


def _path_names(engine: _Engine, files) -> dict[str, str]:
    """value -> safe form of every name the run wiped in the path of a code file (`_public_path`): the code of every
    copy that names the module or script by that word gets the same form, so the path and the import agree."""
    wanted = {"%s path" % fr.file_id for fr in files if fr.relative_path and _code_path(fr.relative_path)
              and fr.public_path and fr.public_path != PATH_WITHHELD}
    wanted |= {"%s path" % pid for fr in files for pid, rel in fr.tree.items()
               if _code_path(rel) and fr.tree_public.get(pid) not in (None, "", PATH_WITHHELD)}
    out: dict[str, str] = {}
    for hit in engine.hits.values():
        if wanted.intersection(hit.where) and _SAFE_TOKEN_RE.fullmatch(hit.token) and len(hit.value) >= 2:
            out[hit.value] = _safe_form(hit.token)
    return out


def apply_path_names(text: str, names: dict[str, str]) -> str:
    """`text` of a code copy with every word of `names` (`_path_names`) that stands apart from other letters and
    digits in its safe form: radar/wiped_person_2_lists.py and `from radar import wiped_person_2_lists`."""
    if not names:
        return text
    rx = re.compile(r"(?<![^\W_])(?:%s)(?![^\W_])" % "|".join(re.escape(v) for v in sorted(names, key=len, reverse=True)))
    # glued by a hyphen (an id of [a-z0-9-], a host, setup-NAME.sh) the hyphen form, as the path piece carries it
    return rx.sub(lambda m: names[m.group(0)].replace("_", "-") if _kebab(text, m.start(), m.end())
                  else names[m.group(0)], text)


def _code_path(path: str) -> bool:
    """A relative path of a file of source code (awb.extract.SOURCE_SUFFIXES and the code profiles)."""
    suffix = Path(path).suffix.lower()
    return suffix in _extract.SOURCE_SUFFIXES or suffix in _extract_text.CODE_PROFILES


_SAFE_TOKEN_RE = re.compile(r"\[(?:(person|company|place|name) (\d+)|(withheld|path|secret|private key|owner))\]")
"""A token of the wipe, the gate or the secret wipe as prose carries it: [person 2], [owner], [withheld], [path],
[secret]."""
_GLUE_LEFT = re.compile(r"[\w./-]")
_GLUE_RIGHT = re.compile(r"[\w/-]|\.\w")
_CODE_GLUED_RE = re.compile(codes.PLACEHOLDER_RE.pattern.replace(r"\b", ""))
"""A code with no word boundary asked for: a code glued into an identifier (CUST-Q7M4_lists)."""


def _safe_form(token: str, kebab: bool = False) -> str:
    """The form of a token or a code that is a valid identifier and file name: wiped_person_2, wiped_withheld,
    CUST_Q7M4. One form for the path and for the code that names it. With `kebab` (a word glued by a hyphen and by no
    underscore: an id of [a-z0-9-], a host, a script name) the hyphen form wiped-person-2, and a code stays as it is."""
    m = _SAFE_TOKEN_RE.fullmatch(token)
    if m:
        form = "wiped_" + ("%s_%s" % (m.group(1), m.group(2)) if m.group(1) else m.group(3).replace(" ", "_"))
        return form.replace("_", "-") if kebab else form
    return token if kebab else token.replace("-", "_")


def _kebab(text: str, a: int, b: int) -> bool:
    """Whether text[a:b] is glued by a hyphen and by no underscore: a piece of a kebab-case id, host or file name."""
    around = text[a - 1:a] + text[b:b + 1]
    return "-" in around and "_" not in around


def code_safe_tokens(engine: _Engine, text: str, profile: str = "", always: bool = False, original: str = "") -> str:
    """`text` of a code copy (`profile`) or a piece of a code path (`always`) with the tokens the run placed in a form
    that glues into no identifier, call or file name (tcp-7c7b 2026-11-29: [withheld] at the start of a variable name,
    radar/[person 2]_lists.py). A token ([person 2], [withheld]) in a path, in the code between the literals or glued
    to a word, a dot, a slash or a hyphen becomes wiped_person_2; a code glued to a word on either side (CUST-Q7M4_lists)
    becomes CUST_Q7M4, in the path and in the code alike, so an import still finds its module. A text the `original`
    already held (d[secret] of the code itself) is no token and stays."""
    given = engine.used | set(engine.tokens.values())
    found = [(m, True) for m in _SAFE_TOKEN_RE.finditer(text) if m.group(0) not in original]
    found += [(m, False) for m in _CODE_GLUED_RE.finditer(text) if m.group(0) in given and m.group(0) not in original]
    if not found:
        return text
    pieces = [] if always or not profile else _extract_text.literal_pieces(text, profile)

    def in_code(a: int) -> bool:
        return any(x <= a < y and kind == "code" for x, y, kind in pieces)

    out, last = [], 0
    for m, token in sorted(found, key=lambda f: f[0].start()):
        a, b = m.span()
        if a < last:
            continue
        before, after = text[a - 1:a], text[b:b + 1]
        if token:
            change = (always or in_code(a) or bool(_GLUE_LEFT.match(before or " "))
                      or bool(_GLUE_RIGHT.match(text, b)))
        else:
            change = bool(re.match(r"\w", before or " ")) or bool(re.match(r"\w", after or " "))
        if change:
            out += [text[last:a], _safe_form(m.group(0), _kebab(text, a, b))]
            last = b
    return "".join(out) + text[last:]


def code_only_secret_lines(text: str, profile: str) -> set[int]:
    """The lines (numbers from 1) of a code copy whose every secret hit of the gate stands in the code between the
    literals, for a profile whose values stand in quotes (py, tf, json): a subscript of a lookup table as the value reads a
    variable and holds no secret, so the line stays (tcp-7c7b 2026-11-29). For every profile: a line whose hits are
    all the value of a message about a secret inside a string or a comment ("has no credential: store/%s/key") or a
    word of the code in a comment or a docstring (cleanlogs.code_prose_value: token: str)."""
    from awb import hooks

    hits = sorted({o for cls in hooks.SECRET_CLASSES for o in gate.DETECTORS[cls](text)})
    if not hits:
        return set()
    pieces = _extract_text.literal_pieces(text, profile)
    messages = cleanlogs.message_value_starts(text) | cleanlogs.code_prose_starts(text, code_secret_guard(profile))
    code_lines: dict[int, bool] = {}
    for o in hits:
        line = text.count("\n", 0, o) + 1
        in_code = profile in _QUOTED_PROFILES and any(x <= o < y and kind == "code" for x, y, kind in pieces)
        # a message about a secret inside a string or a comment holds none (cleanlogs._message_value)
        message = o in messages and any(x <= o < y and kind != "code" for x, y, kind in pieces)
        code_lines[line] = code_lines.get(line, True) and (in_code or message)
    return {n for n, only in code_lines.items() if only}


_LINE_COMMENT = {"py": "#", "sh": "#", "ps": "#", "tf": "#", "yaml": "#", "bat": "REM", "sql": "--"}
"""The line comment of each code profile: a secret line of a code copy becomes one (cleanlogs.drop_secret_lines)."""
_QUOTED_PROFILES = frozenset(("py", "tf", "json"))
"""The code profiles whose literal values always stand in quotes: a secret outside a string or a comment is code."""


def code_secret_guard(profile: str):
    """The guard of the secret wipe for a code copy (cleanlogs.wipe_secrets): a value is replaced inside one string
    or comment; in the code between them only for a profile whose values stand bare (sh, ps, bat, yaml, sql) and
    only a value that is no call, no subscript and no block (tcp-7c7b 2026-11-29: a regex call and a password read
    became [secret])."""
    seen: dict[str, list[tuple[int, int, str]]] = {}

    def guard(text: str, a: int, b: int) -> bool:
        pieces = seen.get(text)
        if pieces is None:
            seen.clear()
            pieces = seen[text] = _extract_text.literal_pieces(text, profile)
        piece = next((p for p in pieces if p[0] <= a and b <= p[1]), None)
        if piece is None:
            return False
        if piece[2] != "code":
            return True
        if profile in _QUOTED_PROFILES:
            return False
        return not re.search(r"[()\[\]{}]", text[a:b]) and text[b:b + 1] not in ("(", ".", "[")

    def prose(text: str, a: int, b: int) -> bool:
        """`text[a:b]` stands in a comment or a docstring: a run of literal pieces without code between them that
        holds a prose piece (an identifier inside a comment is a data piece of that run). A string literal of its
        own is no such run (ask 2026-12-10-8)."""
        guard(text, a, b)
        pieces = seen.get(text) or []
        i = next((n for n, p in enumerate(pieces) if p[0] <= a and b <= p[1]), None)
        if i is None or pieces[i][2] == "code":
            return False
        lo = hi = i
        while lo > 0 and pieces[lo - 1][2] != "code":
            lo -= 1
        while hi < len(pieces) - 1 and pieces[hi + 1][2] != "code":
            hi += 1
        return any(p[2] == "prose" for p in pieces[lo:hi + 1])

    guard.prose = prose
    return guard


def vault_encrypted(p: config.Paths) -> bool:
    """True when the vault is encrypted: the register exists as register.tsv.gpg only."""
    try:
        return p.register_encrypted.is_file()
    except OSError:
        return False


def seal(p: config.Paths, path: Path) -> str | None:
    """Seal a plaintext file of the vault through the vault daemon (`seal_file`): it writes `<path>.gpg` and
    removes the plaintext. None when that worked, else a short reason without a value; the plaintext then stays
    where it is, inside the vault."""
    from awb import vault

    try:
        vault.admin_call("seal_file", p.admin_sock, path=str(path))
    except vault.VaultLocked:
        return "vault locked"
    except vault.VaultUnavailable:
        return "no vault daemon"
    except vault.VaultBusy:
        return BUSY_SEAL
    except vault.VaultError:
        return "refused by the vault daemon"
    return None


BUSY_SEAL = "the vault daemon is reloading, try again"
UNDO_SEALS = ("vault locked", BUSY_SEAL, "refused by the vault daemon")
"""Seal failures that undo the run: the daemon answered and would not seal. Without a daemon the plaintext stays
inside the vault and the run names it."""
UNDONE = ("the vault daemon is busy or refused the seal, nothing of this run stays in the vault in plaintext, run "
          "the intake again")


STUCK = ("%s belongs to another user in a folder with the sticky bit, so this run could not replace it; nothing of "
         "this run was written or moved. Rename it as its owner (sudo -u %s mv %s %s.old) and run the import again")
REPORT_FAILED = ("the report %s could not be written (%s); the run was taken back, the originals are where they were, "
                 "run the import again")


def _stuck(path: Path) -> str | None:
    """The owner name when `path` exists, is not ours and sits in a sticky folder that is not ours either: a replace
    of it would fail with PermissionError after the originals moved (tcp-s5i3, 2026-11-11)."""
    import pwd
    import stat

    try:
        st, folder = os.lstat(path), os.stat(path.parent)
    except OSError:
        return None
    me = os.geteuid()
    if st.st_uid == me or folder.st_uid == me or not folder.st_mode & stat.S_ISVTX or me == 0:
        return None
    try:
        return pwd.getpwuid(st.st_uid).pw_name
    except KeyError:
        return str(st.st_uid)


def _undo(p: config.Paths, cust: str, moved: list[tuple[Path, Path, str]], outputs: list[Path],
          extra: list[Path]) -> None:
    """Take a run back after a refused or busy seal: every original of the run goes back to where it came from (a
    sealed one through open_file; one that cannot be opened stays sealed, never in plaintext), the outputs, the
    pictures and the reports of the run are removed."""
    from awb import vault

    for src, dst, fid in moved:
        try:
            if _is_file(dst):
                _move_original(dst, src)
            elif _is_file(_sealed(dst)):
                answer = vault.admin_call("open_file", p.admin_sock, path=str(_sealed(dst)))
                data = base64.b64decode(answer["data"], validate=True)
                with _directory(src.parent) as folder:
                    fd = os.open(src.name, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW,
                                 0o600, dir_fd=folder)
                    with os.fdopen(fd, "wb") as fh:
                        fh.write(data)
                _sealed(dst).unlink()
        except (OSError, ValueError, KeyError, TypeError, IntakeError, vault.VaultError):
            pass
        shutil.rmtree(_images.folder(p, cust, fid), ignore_errors=True)
    for f in list(outputs) + list(extra):
        for g in (f, _sealed(f)):
            try:
                g.unlink()
            except OSError:
                pass


def _is_file(path: Path) -> bool:
    try:
        return path.is_file() and not path.is_symlink()
    except OSError:
        return False


def _sealed(path: Path) -> Path:
    return path.with_name(path.name + ".gpg")


def _free_private_path(path: Path) -> Path:
    """`path` or path-2, path-3 ... when the name or its sealed copy is taken: sealing must never replace an
    older sealed report."""
    candidate, n = path, 1
    while os.path.lexists(candidate) or os.path.lexists(_sealed(candidate)):
        n += 1
        candidate = path.with_name("%s-%d%s" % (path.stem, n, path.suffix))
    return candidate


def _write_private_report(p: config.Paths, path: Path, rec, encrypted: bool) -> tuple[Path, int]:
    """Write the private report and seal it when the vault is encrypted. Returns the path of the report as it
    lies in the vault and 1 when it stayed in plaintext, else 0."""
    written = _report.write_private(_free_private_path(path) if encrypted else path, rec)
    if not encrypted:
        return written, 0
    why = seal(p, written)
    if why in UNDO_SEALS:
        written.unlink(missing_ok=True)
        raise _Undo(written)
    if why is not None:
        return written, 1
    return _sealed(written), 0


class _Undo(Exception):
    """A private report whose seal was refused or busy: it is removed and the run is taken back."""

    def __init__(self, path: Path):
        super().__init__("undo")
        self.path = path


@contextmanager
def _directory(path: Path, *, create: bool = False):
    """Keep each directory open while descending, without following links."""
    path = Path(os.path.abspath(path))
    fd = os.open(path.anchor, os.O_RDONLY | os.O_DIRECTORY)
    try:
        for name in path.parts[1:]:
            if create:
                try:
                    os.mkdir(name, 0o700, dir_fd=fd)
                except FileExistsError:
                    pass
            child = os.open(name, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW, dir_fd=fd)
            os.close(fd)
            fd = child
        yield fd
    finally:
        os.close(fd)


@contextmanager
def _source(path: Path):
    with _directory(path.parent) as folder:
        fd = os.open(path.name, os.O_RDONLY | os.O_NONBLOCK | os.O_NOFOLLOW, dir_fd=folder)
        try:
            st = os.fstat(fd)
            if not stat.S_ISREG(st.st_mode) or st.st_nlink != 1:
                raise IntakeError("an input must be a regular file with one link")
            yield fd
        finally:
            os.close(fd)


def _identity(st):
    return st.st_dev, st.st_ino, st.st_size, st.st_mtime_ns, st.st_ctime_ns


def _source_state(path: Path):
    with _source(path) as fd:
        return _identity(os.fstat(fd))


def _validate_files(files):
    seen = set()
    for i, path in enumerate(files, 1):
        try:
            if path.is_symlink():
                raise IntakeError("file %d of %d is a symbolic link, give the file itself" % (i, len(files)))
            identity = _source_state(path)
        except (OSError, ValueError):
            raise IntakeError("file %d of %d is not a readable regular file" % (i, len(files))) from None
        if identity[:2] in seen:
            raise IntakeError("the same file is given more than once")
        seen.add(identity[:2])


def _ensure_layout(p):
    # Check all roots before chmod or creation, including private ancestors.
    paths = (p.shared, p.outbox, p.ledger, p.vault, p.inbox, p.originals,
             p.private_reports, p.check_log, p.vault / "tmp", p.projects_root)
    for path in paths:
        parent = path
        while not os.path.lexists(parent):
            parent = parent.parent
        with _directory(parent):
            pass
    for path in (p.shared, p.outbox, p.ledger):
        config.make_dir(path, 0o750, shared=True)
    for path in (p.vault, p.inbox, p.originals, p.private_reports, p.check_log, p.vault / "tmp"):
        with _directory(path, create=True) as fd:
            os.fchmod(fd, 0o700)
    with _directory(p.projects_root, create=True):
        pass


def _quiet_io(function):
    @wraps(function)
    def call(*args, **kwargs):
        try:
            return function(*args, **kwargs)
        except OSError as err:
            raise type(err)("intake file operation failed") from None
    return call


def _move_original(src: Path, dst: Path, expected=None) -> None:
    # Copy exclusively through pinned directories. A rename could overwrite a new arrival,
    # follow a destination directory link, or chmod another hard link to the source.
    with _source(src) as source, _directory(src.parent) as origin, _directory(dst.parent, create=True) as folder:
        before = _identity(os.fstat(source))
        if expected is not None and before != expected:
            raise OSError("the input changed during intake")
        os.fchmod(folder, 0o700)
        if os.path.lexists(_sealed(dst)):
            raise FileExistsError("an archived original already exists")
        fd = os.open(dst.name, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o600, dir_fd=folder)
        try:
            with os.fdopen(fd, "wb") as output, os.fdopen(os.dup(source), "rb") as input_file:
                shutil.copyfileobj(input_file, output)
                os.fchmod(output.fileno(), 0o600)
            after = os.stat(src.name, dir_fd=origin, follow_symlinks=False)
            if _identity(after) != before or _identity(os.fstat(source)) != before:
                raise OSError("the input changed during intake")
            os.unlink(src.name, dir_fd=origin)
        except BaseException:
            os.unlink(dst.name, dir_fd=folder)
            raise


def _validate_redo(files, redo, p, cust):
    if redo is None:
        return
    try:
        if not isinstance(redo, dict) or set(redo) != set(files):
            raise ValueError
        ids = set()
        for src in files:
            row = redo[src]
            if not isinstance(row, (tuple, list)) or len(row) != 2:
                raise ValueError
            fid, original = row
            if not isinstance(fid, str) or not FILE_ID_RE.fullmatch(fid) or fid in ids:
                raise ValueError
            ids.add(fid)
            original = Path(original)
            if original.parent != p.originals / cust or not (
                    original.name == fid or original.name.startswith(fid + ".")):
                raise ValueError
            _source_state(original)
    except (OSError, ValueError, TypeError):
        raise IntakeError("invalid redo mapping or archived original") from None


def _backups(paths):
    saved = {}
    for path in paths:
        try:
            with _source(path) as fd, os.fdopen(os.dup(fd), "rb") as stream:
                saved[path] = stream.read()
        except FileNotFoundError:
            saved[path] = None
    return saved


def _restore(saved):
    for path, data in saved.items():
        if data is None:
            path.unlink(missing_ok=True)
        else:
            _report.write_replace(path, data.decode("utf-8"), 0o640, 0o750)


def _readable(word: str, text: str) -> bool:
    return word.casefold() in text.casefold()


ENTRY_KEPT_CASES = ("gateway https://gw.qvelmar-demo.net/v1/tokens on 198.51.100.7 and 2001:db8:abcd::17",
                    "Server: srv-app01.corp.qvelmar-demo.net, the VMs and the IPs of a pre-shared key")
"""Texts the engine of the entry (DMZ 1) must return as they are: the self-test of the intake checks it."""


def selftest() -> list[str]:
    """Every case of awb.planted, run through an engine of its own with an invented register: the matcher must
    report the case's class and the second check must find the cases marked for it. After the sanitising
    neither may find anything. Then the wipe cases: each planted name must come out as a token of its class and
    nothing of it readable, every control term must come out untouched, and the self-test's customer inside a
    company shape must become the code. Returns the failures, empty when all pass (R-004, T-94)."""
    from awb import planted

    failures: list[str] = []
    engine = _Engine(planted.entries())
    for label, text, cls, second in planted.CASES:
        found = {h.cls for h in engine.final_hits(text)}
        if cls not in found:
            failures.append("%s: the matcher does not report %s" % (label, cls))
        if second and not engine.second_hits(text):
            failures.append("%s: the second check does not find it" % label)
        clean, _ = engine.sanitize(text, "selftest")
        if engine.leaks(clean):
            failures.append("%s: something is left after the sanitising" % label)
    if engine.leaks("release 1.4.2 for %s in tcp-q7m4, two app clusters, one per zone" % planted.CODE):
        failures.append("clean text: a check reports a hit")
    for label, text, words, cls in planted.WIPE_CASES:
        e = _Engine(planted.entries())
        e.detect("selftest detect", text)
        clean, _ = e.sanitize(text, "selftest")
        if any(_readable(w, clean) for w in words):
            failures.append("%s: a planted name is left after the sanitising" % label)
        if not re.search(r"\[%s \d+\]" % wipe.TOKEN_TEXT[cls if cls != "name" else "unknown"], clean):
            failures.append("%s: no %s token" % (label, cls))
        if e.leaks(clean):
            failures.append("%s: a check reports a hit after the sanitising" % label)
    for i, term in enumerate(planted.CONTROL_TERMS, start=1):
        e = _Engine(planted.entries())
        for text in ("Wir prüfen %s heute." % term, "| %s | 2 |" % term):
            e.detect("selftest detect", text)
            clean, _ = e.sanitize(text, "selftest")
            if term not in clean:
                failures.append("control term %d is wiped" % i)
                break
    e = _Engine(planted.entries(), entry=True)
    for text in ENTRY_KEPT_CASES:
        e.detect("selftest detect", text)
        if e.sanitize(text, "selftest")[0] != text:
            failures.append("entry: an address, a host name or a web address is not kept as written")
    e = _Engine(planted.entries())
    label, text = planted.CUSTOMER_CASE
    e.detect("selftest detect", text)
    clean, _ = e.sanitize(text, "selftest")
    if planted.CUSTOMER_CODE not in clean or "[" in clean or _readable(planted.CUSTOMER_SHORT, clean) \
            or _readable("Spedition", clean):
        failures.append("%s: the customer form does not become the code" % label)
    return failures


@_quiet_io
def run(files: list[Path], customer: str, p: config.Paths, *, review: bool = False, edit=None,
        confirm=None, redo: dict | None = None, trusted: bool = False, progress=None,
        paths: dict | None = None, learn: bool = False, project: str | None = None) -> IntakeResult:
    """Take `files` in for `customer` (a CUST code, "new" or the code of a project without a customer, tcp-xxxx)
    in wipe mode. See the module text for the steps.
    Nothing is read before the self-test passed. With `review` the run first stops on the candidates and hands
    them to the review of `awb register review` (its editor, marks, register and keep list; `edit` and `confirm`
    stand in for the editor and the question in the tests), then goes on in wipe mode with the register and the
    keep list of after the review: a candidate left for later is wiped like any other. `redo` maps each file to
    (file id, its original in the vault): a copy of an original taken out of the vault runs again under its file id,
    its output replaces the one in the outbox, and nothing moves into the vault (`awb import --redo`).
    `progress` is called with one line of text when the slow part starts ("checking 13 files") and after each file
    ("file 3 of 13: F-XXXX, 0.8 s"); a line carries the file id and never the name of the original.
    `paths` maps a file to its relative path below the folder it came from (`awb import CODE DIR`, and the paths of
    the last import on `--redo`): the path is wiped like the content and written into the copy (`- path:`) and the
    public report, as written into the private one.
    With `learn` (awb import) the values the guessing rules tokenised go into the learning loop of the wipe
    (awb/wipelearn.py) before the reports are written; the public report carries its counts.
    Every run appends one row per file to the intake log of the outbox and keeps its public report under its stamp
    (awb/importfail.py, `project` the code of the import): a failed file stays visible after the next import.
    With `project` the copies then go into input/ of the project's folder of the lab bucket (awb/inputcopy.py);
    `lab_input` of the result counts them."""
    try:
        files = [Path(f) for f in files]
    except (TypeError, ValueError):
        raise IntakeError("invalid input file list") from None
    if not files:
        raise IntakeError("no files given")
    failed = selftest()
    if failed:
        raise IntakeError("the intake failed its self-test and takes nothing in: %s" % "; ".join(failed))
    _validate_files(files)
    _ensure_layout(p)
    from awb import vault

    # one intake at a time and never while `awb vault encrypt` runs: an original written in plaintext after the
    # encryption passed its folder would stay in plaintext
    reviewed = 0
    try:
        if review:
            with vault.vault_lock(p):
                _validate_files(files)
                customer, report, reviewed = _review_stop(files, customer, p)
            if reviewed:
                from awb import candidates

                try:
                    candidates.review(p, customer, report, edit=edit, confirm=confirm, next_step=False)
                except candidates.ReviewError as err:
                    raise IntakeError("candidate review failed") from None
        with vault.vault_lock(p):
            _validate_files(files)
            res = _run(files, customer, p, reviewed=reviewed, redo=redo, trusted=trusted, progress=progress,
                       paths=paths, learn=learn, project=project)
    except vault.VaultError as err:
        raise IntakeError(_vault_message(err)) from None
    # every route of the intake (awb import, its timer, awb bucket pull, the take of the key service): the sanitised
    # copies into input/ of the project's folder of the lab bucket, after the vault lock; never undoes the intake
    from awb import inputcopy

    res.lab_input = inputcopy.put_copies(p, project, res.customer, res.outputs)
    return res


def _detect_all(files: list[Path], customer: str, p: config.Paths, redo: dict | None = None, trusted: bool = False,
                paths: dict | None = None, progress=None, project: str | None = None):
    """Steps 2 to 4: the customer, file ids, extraction, detection and the forms the run learns. No stop. With
    `project` a text file that comes back from a put of the project (awb/putbase.py, B-133) is detected on the lines
    the owner changed or added alone."""
    entries = register.load(p.register)
    cust, is_new = _resolve_customer(customer, entries, p)
    _validate_redo(files, redo, p, cust)
    engine = _Engine(entries, entry=True)
    engine.keep = tuple(load_keep(p)) + _learned_keep(engine, p)
    engine.wipe.trusted = trusted
    if trusted:
        # the owner vouches for the files: the trusted fast path wipes what is known and guesses nothing (B-123)
        engine.fast = _fastpath.FastWipe(engine, entries, code_only_secret_lines)
    engine.use_prior(prior_codes(p, cust), customer_code_key(p, cust))
    now = datetime.now()
    rec = _report.Run(date=now.date().isoformat(), time=now.strftime("%H:%M:%S"), customer=cust,
                      new_customer=is_new, register_forms=engine.forms, trusted=trusted)
    taken = _taken_ids(p, cust)
    sources = {}
    extractions: dict[str, list[tuple[str, object]]] = {}
    for src in files:
        if redo is not None:
            fid = redo[src][0]
            if not FILE_ID_RE.fullmatch(fid):
                raise IntakeError("a file of the redo has no file id")
        else:
            fid = engine.fresh_file_id(taken)
        with _extract.temp_root(p.vault / "tmp"), _source(src) as fd:
            before = _identity(os.fstat(fd))
            with tempfile.TemporaryDirectory(prefix="intake-", dir=p.vault / "tmp") as folder:
                snapshot = Path(folder) / src.name
                with os.fdopen(os.dup(fd), "rb") as stream, snapshot.open("xb") as output:
                    os.fchmod(output.fileno(), 0o600)
                    shutil.copyfileobj(stream, output)
                data = snapshot.read_bytes() if project and snapshot.stat().st_size <= _putbase.MAX_BYTES else b""
                from awb.extract import archive as _archive

                tick = _Ticker(progress)
                with _archive.walk_progress(lambda done, total: tick("%s reading" % fid, done, total)), \
                        (_extract_text.without_detect_views() if trusted else nullcontext()):
                    ex = _extract.extract(snapshot)
            if _source_state(src) != before or _identity(os.fstat(fd)) != before:
                raise IntakeError("an input changed during intake, nothing was archived")
            sources[src] = before
        fr = _report.FileRecord(file_id=fid, original_name=src.name, kind=ex.kind, state=ex.state,
                                relative_path=_relative_path((paths or {}).get(src)))
        name_text = re.sub(r"_+", " ", src.name)
        if not trusted:
            engine.detect("%s file name" % fid, name_text)
        if fr.relative_path and not trusted:
            # every piece of the path is read like the file name: scanned, teaching nothing
            engine.detect("%s path file name" % fid, "\n".join(re.sub(r"_+", " ", x)
                                                                 for x in fr.relative_path.split("/")))
        parts = list(_walk(ex, fid))
        extractions[fid] = parts
        fr.tree = _member_paths(ex, fid)
        if data and len(parts) == 1 and parts[0][1].kind == "text" and not parts[0][1].code:
            # the return path of a review round: a text the project put and the owner sent back
            fr.base = _putbase.find(p, project, src.name, data)
        tick = _Ticker(progress)
        for number, (part_id, pex) in enumerate(parts):
            tick("%s checking" % fid, number, len(parts))
            label = src.name if part_id == fid else _label_of(pex)
            fr.parts.append(_report.Part(part_id=part_id, label=label, kind=pex.kind, state=pex.state,
                                         notes=list(pex.notes), meta=dict(pex.meta)))
            if trusted:
                continue
            if fr.base is not None:
                # only the owner's lines are customer side; the project's own lines teach and find nothing
                with code_prose(engine, pex.code):
                    found = engine.detect("%s detect" % part_id, _owner_text(fr.base, _source_text(pex)))
                rec.candidates += [(part_id, c) for c in found]
                continue
            pieces = [pex.detect_text or ""]
            if pex.text and not pex.code and pex.text not in pieces[0]:
                pieces.append(pex.text)
            pieces.append(_meta_text(pex.meta))
            pieces.extend(pex.notes)
            with code_prose(engine, pex.code):
                found = engine.detect("%s detect" % part_id, "\n".join(t for t in pieces if t))
            for c in found:
                rec.candidates.append((part_id, c))
            raw_parts = (getattr(pex, "scan_text", ""), getattr(pex, "scan_binary", ""))
            engine.detect("%s raw parts" % part_id, "\n".join(t for t in raw_parts if t), names_only=True)
        rec.files.append(fr)
    seen: set[str] = set()
    unique: list[tuple[str, str]] = []
    for pid, c in rec.candidates:
        if c.casefold() not in seen:
            seen.add(c.casefold())
            unique.append((pid, c))
    rec.candidates = unique
    return cust, engine, rec, extractions, now, sources


def _review_stop(files: list[Path], customer: str, p: config.Paths) -> tuple[str, Path, int]:
    """The stop of `--review`: detection only, the candidates into a private report for the review; nothing is
    written to the outbox and no original moves. Returns the customer code, the report and the number of
    candidates."""
    encrypted = vault_encrypted(p)
    cust, engine, rec, _, now, _ = _detect_all(files, customer, p)
    rec.stopped = True
    rec.hits = list(engine.hits.values())
    rec.spared, rec.numbers_kept = engine.spared_counts(), engine.numbers_kept
    path = p.private_reports / cust / ("%s.md" % now.strftime("%Y-%m-%d-%H%M%S"))
    try:
        written, _ = _write_private_report(p, path, rec, encrypted)
    except _Undo:
        raise IntakeError(UNDONE) from None
    return cust, written, len(rec.candidates)


def free_stamp(p: config.Paths, cust: str, now: datetime) -> str:
    """The stamp of an import that begins at `now`: its second, or the next second no report of the customer has
    yet. Two imports of one second (the two groups of `awb import --auto`) got STAMP.md and STAMP-2.md, and the log,
    the kept report and `--redo` knew the plain STAMP only: one stamp now names one import everywhere."""
    from datetime import timedelta

    folder = p.private_reports / cust
    for step in range(3600):
        stamp = (now + timedelta(seconds=step)).strftime("%Y-%m-%d-%H%M%S")
        try:
            taken = any(folder.glob(stamp + "*"))
        except OSError:
            taken = False
        if not taken:
            return stamp
    return now.strftime("%Y-%m-%d-%H%M%S")


def _run(files: list[Path], customer: str, p: config.Paths, *, reviewed: int = 0,
         redo: dict | None = None, trusted: bool = False, progress=None, paths: dict | None = None,
         learn: bool = False, project: str | None = None) -> IntakeResult:
    # an encrypted register is read through the vault daemon; originals and private reports are then sealed
    encrypted = vault_encrypted(p)
    if progress:
        progress("checking %d file%s" % (len(files), "" if len(files) == 1 else "s"))
    cust, engine, rec, extractions, now, sources = _detect_all(files, customer, p, redo, trusted, paths, progress,
                                                               project=project)
    rec.reviewed = reviewed
    stamp = free_stamp(p, cust, now)
    private_path = p.private_reports / cust / ("%s.md" % stamp)
    public_path = p.outbox / cust / _report.PUBLIC_NAME
    owner = _stuck(public_path)
    if owner:
        raise IntakeError("the public report belongs to another user in a folder with the sticky bit; "
                          "nothing of this run was written or moved. Ask its owner to rename it and try again")

    for base in (p.originals / cust, p.private_reports / cust):
        with _directory(base, create=True):
            pass
    saved = _backups([public_path] + ([p.outbox / cust / (fr.file_id + ".md") for fr in rec.files]
                                     if redo is not None else []))
    # steps 6 and 7: sanitise, write, check each output once more
    outdir = config.make_dir(p.outbox / cust, 0o750, shared=True)
    outputs: list[Path] = []
    check_failed: set[str] = set()
    moved: list[tuple[Path, Path, str]] = []
    trees: list[tuple[Path, Path]] = []      # (staging folder, folder of the member copies) of each package
    placed: list[Path] = []
    try:
        _write_outputs(rec, extractions, engine, outdir, outputs, check_failed, replace=redo is not None,
                       progress=progress, trees=trees)
        for src in files:
            if _source_state(src) != sources[src]:
                raise IntakeError("an input changed during intake, nothing was archived")
        # step 8: move the originals of every file that passed the final check; seal them in an encrypted vault
        unsealed = 0
        pictures_total = 0
        member_pictures = 0
        for src, fr in zip(files, rec.files):
            if redo is not None:
                # the original has lain in the vault since its first import, its pictures are held
                fr.original = redo[src][1]
                if _images.standalone(src, fr.kind) and _held_count(p, cust, fr.file_id):
                    fr.picture = _held_count(p, cust, fr.file_id)
                if fr.file_id in check_failed:
                    fr.reasons.append("the redo of this file failed the final check, no copy in the outbox")
                continue
            if fr.file_id in check_failed:
                fr.reasons.append("original left in the inbox because the final check failed")
                continue
            dst = p.originals / cust / ("%s%s" % (fr.file_id, _suffix(src.name, engine)))
            try:
                pictures = _images.hold(p, cust, fr.file_id, src, fr.kind, encrypted=encrypted,
                                        tree=_picture_tree(engine, fr.file_id))
            except (_images.ImageError, OSError) as err:
                pictures = 0
                fr.reasons.append("pictures not held (%s)" % type(err).__name__)
            if pictures:
                pictures_total += pictures
                if fr.kind in _images.PACKAGE_KINDS:
                    # the PNG and JPEG members of a package follow the rule of every picture (dev ask
                    # 2026-12-11-tcp-bqxi-1): held, also when --trusted, released at their path in the tree
                    member_pictures += pictures
                    fr.parts[0].public_notes.append(
                        "%d picture member(s) of the package held on the vault side, released only by awb images "
                        "release after a look, then into input/%s-img/ of the project at their path in the tree"
                        % (pictures, fr.file_id))
                elif _images.standalone(src, fr.kind):
                    # a PNG, JPEG or WEBP of its own, his console screenshot (ask 2026-12-17-tcp-bqxi-4): a picture
                    # of the intake like a picture member of a package, never a failed text
                    fr.picture = pictures
                    fr.parts[0].public_notes.append(
                        "a picture of its own, held on the vault side; nothing reads text out of it, the owner's look "
                        "is its name check: awb images release %s %s --all puts it into input/%s-img/ of the project"
                        % (cust, fr.file_id, fr.file_id))
                else:
                    fr.parts[0].public_notes.append("%d picture(s) held on the vault side, released only by awb "
                                                    "images release after a look, then into input/%s-img/ of the "
                                                    "project" % (pictures, fr.file_id))
            try:
                _move_original(src, dst, sources[src])
                fr.original = dst
            except OSError as err:
                fr.reasons.append("original not moved (%s)" % type(err).__name__)
                continue
            moved.append((src, dst, fr.file_id))
            if encrypted:
                why = seal(p, dst)
                if why is None:
                    fr.original = _sealed(dst)
                elif why in UNDO_SEALS:
                    raise IntakeError(UNDONE)
                else:
                    unsealed += 1
                    fr.reasons.append("original not sealed (%s), it lies in plaintext in the vault" % why)

        # step 9: reports
        rec.hits = list(engine.hits.values())
        rec.spared, rec.numbers_kept = engine.spared_counts(), engine.numbers_kept
        rec.learned = engine.learned_forms()
        if learn and not trusted:
            from awb.wipelearn import after_run

            try:
                rec.learn = after_run(p, cust, rec.hits, progress=progress,
                                                registered=_registered(engine))
            except Exception as err:  # noqa: BLE001  the loop never undoes an import
                if progress:
                    progress("learning skipped (%s)" % type(err).__name__)
        public_text = _public_text(rec, engine)
        try:
            public_written = _report.write_public(public_path, public_text)
        except OSError as err:
            raise IntakeError(REPORT_FAILED % ("public", type(err).__name__)) from None
        try:
            private_written, report_unsealed = _write_private_report(p, private_path, rec, encrypted)
        except _Undo as undo:
            raise IntakeError(UNDONE) from None
        for staging, final in trees:
            _place_tree(staging, final)
            placed.append(final)
    except BaseException:
        _undo(p, cust, moved, outputs, [])
        _restore(saved)
        for staging, final in trees:
            shutil.rmtree(staging, ignore_errors=True)
        for final in placed:
            shutil.rmtree(final, ignore_errors=True)
        raise
    from awb import importfail, intake_counts
    intake_counts.record_intake(p, cust, len(rec.candidates), extractor=_report.extractor_word(rec))
    run_stamp = private_written.name.split(".", 1)[0][:17]
    log_rows = importfail.rows_of(rec.files, check_failed)
    try:
        importfail.append(p, cust, run_stamp, project, log_rows)
    except OSError as err:
        if progress:
            progress("the intake log could not be written (%s)" % type(err).__name__)
    importfail.keep_report(p, cust, run_stamp, public_text)
    wiped: Counter = Counter()
    for f in rec.files:
        for part in f.parts:
            for cls, n in part.counts.items():
                if cls in wipe.WIPE_CLASSES:
                    wiped[wipe.TOKEN_TEXT[cls]] += n
    # the files that are one picture of their own, held (ask 2026-12-17-tcp-bqxi-4): no copy is due, so they are no
    # failure; the public report, the intake log and the review of the original still show their state
    picture_files = [f.file_id for f in rec.files if f.picture and f.output is None and f.file_id not in check_failed]
    members: Counter = Counter()
    for f in rec.files:
        members.update(v for k, v in f.tree_state.items() if f.output is not None or v == "withheld")
    if member_pictures:
        members["pictures"] = member_pictures
    gate_left = {}
    for out in outputs:
        try:
            left = gate.classes_left(out.read_text(encoding="utf-8"))
        except OSError:
            continue
        if left:
            gate_left[out.name] = left
    return IntakeResult(customer=cust, outputs=outputs, public_report=public_written,
                        private_report=private_written, states={f.file_id: f.state for f in rec.files},
                        gate_left=gate_left,
                        unsealed=unsealed + report_unsealed, wiped=wiped, held=sorted(check_failed),
                        pictures=pictures_total, reviewed=reviewed, candidates=len(rec.candidates),
                        kept=kept_counts(rec), learn=Counter(rec.learn), stamp=run_stamp,
                        failed=[r[0] for r in log_rows if importfail.is_failure(r[2], r[3], r[4])
                                and r[0] not in picture_files],
                        picture_files=picture_files,
                        trees={final.name: final for final in placed}, members=members,
                        returned={f.file_id: dict(f.returned) for f in rec.files if f.returned})


@_quiet_io
def run_text(text: str, customer: str, p: config.Paths, shape, write, *, label: str, kind: str, screen=None,
             held=None) -> IntakeResult:
    """Take one text in for `customer` (a CUST code, "new" or the code of a project without a customer), the door
    of `awb import --paste` (awb/pastein.py). The steps of `run` for one file that has no original:
    the self-test; `screen(text)`, the door's own refusals (it raises, or returns what `shape` takes; without it the
    text); the vault lock; the customer and an engine with the register and the keep list; `shape(engine,
    screened)` -> (body, reader, counts, notes, size): the sanitised copy, the text a reader sees of it when that is
    another one (None: the copy itself), the replacements per class, the notes of the reports and the size they
    name; the final check over the copy and the reader's text, which writes nothing when it finds something and
    raises `held(classes)` (without `held` an IntakeError); `write(outdir, body)` -> the path of the copy; the public
    and the private report as for a file. A failure of the reports removes the copy again; nothing moves into the
    vault."""
    failed = selftest()
    if failed:
        raise IntakeError("the intake failed its self-test and takes nothing in: %s" % "; ".join(failed))
    screened = screen(text) if screen is not None else text
    _ensure_layout(p)
    from awb import vault

    try:
        with vault.vault_lock(p):
            return _run_text(customer, p, screened, shape, write, label, kind, held)
    except vault.VaultError as err:
        raise IntakeError(_vault_message(err)) from None


_VAULT_OWN = ("an intake or an encryption holds the vault, try again when it is done",)
"""The vault errors whose words are ours and are passed on as they are; any other vault error may carry a value of
a dependency and becomes a plain line."""


def _vault_message(err: Exception) -> str:
    text = str(err)
    return text if text in _VAULT_OWN else "the vault is unavailable for intake, try again when it is ready"


def _run_text(customer: str, p: config.Paths, screened, shape, write, label: str, kind: str, held) -> IntakeResult:
    encrypted = vault_encrypted(p)
    entries = register.load(p.register)
    cust, is_new = _resolve_customer(customer, entries, p)
    engine = _Engine(entries, entry=True)
    engine.keep = tuple(load_keep(p)) + _learned_keep(engine, p)
    now = datetime.now()
    body, reader, counts, notes, size = shape(engine, screened)
    hits = engine.leaks(body, candidates=False)
    if reader is not None:
        hits += engine.leaks(reader, candidates=False)
    hits += _body_hits(engine, body if reader is None else reader)
    if not _public_safe(engine, body) or (reader is not None and not _public_safe(engine, reader)):
        hits.append(_report.Hit("", "secret", ""))
    if hits:
        found = _report.counts_text(Counter(h.cls for h in hits), raw=True)
        if held is not None:
            raise held(found)
        raise IntakeError("the final check withheld the text (%s left in it): nothing was written" % found)

    public_path = p.outbox / cust / _report.PUBLIC_NAME
    saved = _backups([public_path])
    out = Path(write(p.outbox / cust, body))
    if out.parent == p.outbox / cust and out.name == _report.PUBLIC_NAME:
        raise IntakeError("the text writer returned the public file of the output folder")
    # a writer may keep its text in a folder of its own (the voice learn of awb/writing.py writes a temporary
    # file); what it wrote is read back and checked again below wherever it is, and only a file in the output
    # folder is removed here on a failure: the writer removes its own
    own = out.parent == p.outbox / cust
    with _source(out) as fd, os.fdopen(os.dup(fd), "r", encoding="utf-8") as stream:
        written_text = stream.read()
    if written_text != body or not _public_safe(engine, written_text):
        if own:
            out.unlink(missing_ok=True)
        raise IntakeError("the final check withheld the written text")
    stem = out.name
    rec = _report.Run(date=now.date().isoformat(), time=now.strftime("%H:%M:%S"), customer=cust, new_customer=is_new,
                      register_forms=engine.forms)
    fr = _report.FileRecord(file_id=stem, original_name=label, kind=kind, state="ok")
    part = _report.Part(part_id=stem, label=fr.original_name, kind=fr.kind, state="ok", notes=list(notes),
                        public_notes=[_clean_note(engine, n, "text note") for n in notes], meta={"size": size})
    part.counts.update(counts)
    fr.parts.append(part)
    fr.output = out
    rec.files.append(fr)
    rec.hits = list(engine.hits.values())
    rec.spared, rec.numbers_kept = engine.spared_counts(), engine.numbers_kept
    rec.learned = engine.learned_forms()
    try:
        public_written = _report.write_public(p.outbox / cust / _report.PUBLIC_NAME, _public_text(rec, engine))
        private_path = p.private_reports / cust / ("%s.md" % now.strftime("%Y-%m-%d-%H%M%S"))
        private_written, unsealed = _write_private_report(p, private_path, rec, encrypted)
    except _Undo:
        if own:
            out.unlink(missing_ok=True)
        _restore(saved)
        raise IntakeError(UNDONE) from None
    except BaseException:
        if own:
            out.unlink(missing_ok=True)
        _restore(saved)
        raise
    wiped = Counter({wipe.TOKEN_TEXT[cls]: n for cls, n in counts.items() if cls in wipe.WIPE_CLASSES and n})
    return IntakeResult(customer=cust, outputs=[out], public_report=public_written,
                        private_report=private_written, states={stem: "ok"}, unsealed=unsealed, wiped=wiped,
                        kept=kept_counts(rec))


def _public_safe(engine, text):
    counts = Counter()
    scrubbed = cleanlogs.drop_secret_lines(cleanlogs.wipe_secrets(text, counts), counts)
    return scrubbed == text and not engine.leaks(text, candidates=False)


def _clean_note(engine, note, where):
    counts = Counter()
    if engine.fast is not None:
        clean, _ = engine.fast.wipe(cleanlogs.wipe_secrets(note, counts), where)
    else:
        clean, _ = engine.sanitize(cleanlogs.wipe_secrets(note, counts), where)
    clean = cleanlogs.drop_secret_lines(clean, counts)
    return gate.wipe_gate_classes(clean)[0]


def _public_text(rec: _report.Run, engine: _Engine) -> str:
    """The public report, checked like an output against the registered forms and the structured patterns only:
    it carries no customer text, and a learned word its own template carries (Candidates, Files) must not
    withhold it (decision 22). Notes that carry a hit are withheld; when the report still carries one, only the
    counts go out."""
    text = _report.render_public(rec)
    if _public_safe(engine, text):
        return text
    for fr in rec.files:
        for part in fr.parts:
            part.public_notes = ["notes withheld, see the private report"] if part.notes else []
    text = _report.render_public(rec)
    if _public_safe(engine, text):
        return text
    text = _report.render_minimal(rec)
    if not _public_safe(engine, text):
        raise IntakeError("the public report of %s does not pass the final check" % rec.customer)
    return text


def _write_outputs(rec, extractions, engine: _Engine, outdir: Path, outputs: list[Path],
                   check_failed: set[str], replace: bool = False, progress=None, trees: list | None = None) -> None:
    """Steps 6 and 7: sanitise every file, write its output and check it before and after writing: the
    registered forms, the structured data and the second check over the whole text, the candidate rules and the
    learned forms over the body."""
    # the paths first: the code of every copy names a module or a script in the form its path carries
    for fr in rec.files:
        if fr.relative_path:
            fr.public_path = _public_path(engine, fr.relative_path, "%s path" % fr.file_id)
        fr.tree_public = _tree_public(engine, fr, dict(extractions[fr.file_id]), progress)
    names = _path_names(engine, rec.files)
    for number, fr in enumerate(rec.files, start=1):
        started = time.monotonic()
        _write_one(rec, extractions, engine, outdir, outputs, check_failed, replace, fr, names, progress, trees)
        if progress:
            progress("file %d of %d: %s, %.1f s" % (number, len(rec.files), fr.file_id, time.monotonic() - started))


def _source_text(pex) -> str:
    """The text a copy is wiped from: the text of the extraction and its appendix."""
    return "\n\n".join(t for t in (pex.text, pex.appendix) if t)


LEFT_IN_DATA = "left in data: %d guessed name(s) in the data literals of the code, not wiped"
"""The note of the private report on a code file whose keys, identifiers or statements still read like a name."""
LEFT_IN_DATA_MAX = 100_000
"""The largest code copy (characters) whose data literals the rules read again for the count of LEFT_IN_DATA (B-141):
the count is a statistic of the private report alone and costs a second run of every candidate rule, so a larger
member of a source package goes without it and its note says so (LEFT_IN_DATA_SKIPPED)."""
LEFT_IN_DATA_SKIPPED = "left in data: not counted, the copy has more than %d characters"


@contextmanager
def code_prose(engine: _Engine, on):
    """While the engine reads the prose of a code file (`on`): the rules of speech in lower case are off
    (awb/intake/wipe/runstate.py `_SPEECH_RULES`)."""
    before = engine.wipe.code
    engine.wipe.code = bool(on)
    try:
        yield
    finally:
        engine.wipe.code = before


def _sanitize_code(engine: _Engine, text: str, profile: str, where: str) -> tuple[str, Counter]:
    """A code file with its string literals and comments sanitised; the code between them stays byte for byte. A
    comment, a docstring and a literal that reads like text are sanitised like prose; a key, an identifier, a SQL
    statement or a regular expression (a data literal, awb/extract/text.py literal_pieces) gets the registered
    forms, the structured data and the learned forms standing as a word of their own only, so the file still runs
    (ask 2026-11-27-tcp-7c7b)."""
    counts: Counter = Counter()
    out: list[str] = []
    for a, b, kind in _extract_text.literal_pieces(text, profile):
        piece = text[a:b]
        literal = kind != "code"
        if literal and piece.strip():
            # the line ends of a CRLF file stay CRLF: the sanitiser reads a lone CR as a line break of its own and
            # a comment of a Windows script would gain an empty line (C-12)
            tail = "\r" if piece.endswith("\r") else ""
            crlf = "\r\n" in piece and "\n" not in piece.replace("\r\n", "")
            body = piece[:len(piece) - len(tail)].replace("\r\n", "\n")
            body, found = engine.sanitize(body, where, data=kind == "data")
            piece = (body.replace("\n", "\r\n") if crlf else body) + tail
            counts.update(found)
        elif not literal:
            # an encoded run of the code is read like one of a string: decoded, checked and replaced as before
            def word(m):
                if not _extract_text.encoded_word(m.group(0)):
                    return m.group(0)
                sane, found = engine.sanitize(m.group(0), where)
                counts.update(found)
                return sane
            piece = re.sub(r"\S+", word, piece)
        out.append(piece)
    return _registered_everywhere(engine, "".join(out), where, counts), counts


def _registered_everywhere(engine: _Engine, text: str, where: str, counts: Counter) -> str:
    """`text` with every registered form replaced by its code, in the code between the literals too (C-01): a bare
    word of a shell line (echo Angebot fuer NAME), a share path of a batch file or a literal the scanner missed is
    no literal, and a registered form is a name wherever it stands. Only the guessing rules read the masked view."""
    spans = engine.matcher.find(text)
    if not spans:
        return text

    def token(s: Span) -> str:
        value = text[s.start:s.end]
        tok = engine.token_for(s, value)
        engine.record(where, s, value, tok)
        counts[s.cls] += 1
        return tok
    return engine.matcher.replace(text, spans, token)


def _registered_hits(engine: _Engine, text: str) -> list[Span]:
    """The registered forms of a whole output, the code of its code files included (C-01): the final check reads the
    masked view for every other class."""
    return engine.matcher.find(text)


def _without_code(text: str, views: list[tuple[str, str, str, list[str]]]) -> str:
    """An output without the body of each code file: what the headings of a copy are read in (a comment line of a
    script is no heading; the code is read for registered forms on its own)."""
    for body, _, _, _ in views:
        if body and body in text:
            text = text.replace(body, "", 1)
    return text


def _name_check_hits(engine: _Engine, text: str, views: list[tuple[str, str, str, list[str]]]) -> list[Span]:
    """The check of names in headings that the engine does not make: a registered form or a plain form of the
    owner's blocklist that starts a word of a heading, in any case or shape (`copycheck.heading_hits`, class
    heading). A hit withholds the copy: what the wipe missed in a heading shows as withheld in the reports and in a
    dry run, never silently (dev ask of 2026-11-29: a company name stayed in the headings of five copies)."""
    n = copycheck.heading_hits(_without_code(text, views), engine._skeletons | gate.blocklist_skeletons())
    return [Span(0, 0, "heading") for _ in range(n)]


def _code_view(text: str, views: list[tuple[str, str, str, list[str]]], prose: bool = False) -> str:
    """An output with the body of each code file as the checks read it (awb/extract/text.py mask_code): the words
    of the code are no names, no addresses and no bank codes. With `prose` the data literals are blanked too."""
    for body, seen, seen_prose, _ in views:
        if body:
            text = text.replace(body, seen_prose if prose else seen, 1)
    return text


def _prose_hits(engine: _Engine, text: str, views: list[tuple[str, str, str, list[str]]]) -> list[Span]:
    """`_body_hits` of an output as the wipe read it: the text outside the code bodies as one text, and each comment,
    docstring and prose literal of a code file on its own (`_sanitize_code` wipes them one by one). Read as one text,
    the prose of a code file is a document: its comment lines read as Markdown headings and the rules of a document's
    length take a word the wipe of the single comment kept (tcp-7c7b 2026-12-08, six files "unknown 1": a vendor word
    in a comment line read as an unknown word in a heading)."""
    pieces: list[str] = []
    for body, _, _, prose in views:
        if body and body in text:
            text = text.replace(body, "", 1)
            pieces += prose
    hits = _body_hits(engine, text)
    for piece in pieces:
        hits += _body_hits(engine, piece)
    return hits


def _write_one(rec, extractions, engine: _Engine, outdir: Path, outputs: list[Path], check_failed: set[str],
               replace: bool, fr, names: dict[str, str] | None = None, progress=None,
               trees: list | None = None) -> None:
    """Steps 6 and 7 for one file. `names` are the words of the code paths in their safe form (`_path_names`). A
    member of a package (`fr.tree`, kinds TREE_KINDS) is checked on its own and gets a copy of its own in a staging
    folder that `_run` puts in place as `<file id>/` when the run succeeds (`trees`); its body is not repeated in the
    Markdown copy, which lists it. A member the final check finds something in is withheld alone."""
    if fr.base is not None:
        _write_returned(engine, by_id_of(extractions, fr), outdir, outputs, check_failed, replace, fr)
        return
    bodies: dict[str, str] = {}
    # (body, as the checks read it, its prose alone, its prose pieces) of every code file
    views_of: dict[str, tuple[str, str, str, list[str]]] = {}
    by_id = dict(extractions[fr.file_id])
    tick = _Ticker(progress)
    fast = None
    if engine.fast is not None:
        # the trusted fast path (awb/intake/fastpath.py): every body at once, the steps of a text alone in workers
        fast = engine.fast.bodies(
            [(_source_text(by_id[part.part_id]), by_id[part.part_id].code, "%s output" % part.part_id,
              _LINE_COMMENT.get(by_id[part.part_id].code, "")) for part in fr.parts],
            finish=lambda body, profile, source: apply_path_names(code_safe_tokens(engine, body, profile,
                                                                                   original=source), names or {}),
            tick=lambda done, total: tick("%s wiping" % fr.file_id, done, total))
    for number, part in enumerate(fr.parts):
        tick("%s wiping" % fr.file_id, number, len(fr.parts))
        pex = by_id[part.part_id]
        # the secret wipe of awb clean (awb/cleanlogs.py) first: a key, a token, a password field and a password
        # in prose become [secret]; the lines the gate still finds a secret in go after the sanitising
        wiped: Counter = Counter()
        source = _source_text(pex)
        if fast is not None:
            body, counts = fast[number]
            if pex.code:
                views_of[part.part_id] = (body, pex.code)
            bodies[part.part_id] = body
            part.counts.update(counts)
            if counts.get("secret-shape"):
                part.public_notes.append("%d value(s) under a secret key word kept: the shape of a name, no secret "
                                         "(a warning of the heuristic tier)" % counts["secret-shape"])
            for note in part.notes:
                part.public_notes.append(_clean_note(engine, note, "%s note" % part.part_id))
            for fault in copycheck.faults(pex.code, source, body):
                part.public_notes.append(fault)
                part.notes.append(fault)
            continue
        if pex.code:
            with code_prose(engine, True):
                body, counts = _sanitize_code(engine, cleanlogs.wipe_secrets(source, wiped,
                                                                             code_secret_guard(pex.code)),
                                              pex.code, "%s output" % part.part_id)
        else:
            body, counts = engine.sanitize(cleanlogs.wipe_secrets(source, wiped), "%s output" % part.part_id)
        if pex.code:
            body = cleanlogs.drop_secret_lines(body, wiped, _LINE_COMMENT.get(pex.code, ""),
                                               code_only_secret_lines(body, pex.code))
        else:
            body = cleanlogs.drop_secret_lines(body, wiped)
        body, gate_counts = gate.wipe_gate_classes(body)     # a home path and a blocklist word, also when trusted
        if pex.code:
            body = apply_path_names(code_safe_tokens(engine, body, pex.code, original=source), names or {})
            # the literal pieces of the copy once for its views and the count of left in data (B-141)
            pieces = _extract_text.literal_pieces(body, pex.code)
            views_of[part.part_id] = (body.strip("\n"),
                                      _extract_text.mask_code(body, pex.code, pieces=pieces).strip("\n"),
                                      _extract_text.mask_code(body, pex.code, prose=True, pieces=pieces).strip("\n"),
                                      [body[a:b] for a, b, kind in pieces if kind == "prose" and body[a:b].strip()])
        counts.update(wiped)
        counts.update(gate_counts)
        bodies[part.part_id] = body
        if not pex.code:
            # the names the wipe took out of the headings (class heading of a dry run): what proves a heading fix
            # without anyone reading a copy
            fr.headings += max(0, copycheck.heading_tokens(body) - copycheck.heading_tokens(source))
        part.counts.update(counts)
        for note in part.notes:
            part.public_notes.append(_clean_note(engine, note, "%s note" % part.part_id))
        # the rules every copy keeps (awb/intake/copycheck.py): a code file still parses and keeps its lines, a
        # token is written once and whole; a copy that breaks one is written with the fault in its notes and in
        # both reports, never silently
        for fault in copycheck.faults(pex.code, source, body):
            part.public_notes.append(fault)
            part.notes.append(fault)
        if pex.code:
            # the trade of the code wipe, measured (G7): what the candidate rules and the learned forms would still
            # take in the data literals, which stay as written so that the file runs; the private report alone
            if len(body) > LEFT_IN_DATA_MAX:
                part.notes.append(LEFT_IN_DATA_SKIPPED % LEFT_IN_DATA_MAX)
            else:
                with code_prose(engine, True):
                    left = len(_body_hits(engine, _extract_text.data_literals(body, pex.code, pieces)))
                if left:
                    part.notes.append(LEFT_IN_DATA % left)
    if not any(b.strip() for b in bodies.values()):
        fr.reasons.append("no text to write, no output")
        fr.public_path = ""
        return
    copies = _member_copies(engine, fr, by_id, bodies, views_of, tick)
    views = [v for pid, v in views_of.items() if pid not in fr.tree_state]
    if fr.relative_path and not fr.public_path:
        fr.public_path = _public_path(engine, fr.relative_path, "%s path" % fr.file_id)
    out = outdir / ("%s.md" % fr.file_id)
    text = _output_text(fr, {k: v for k, v in bodies.items() if k not in fr.tree_state})
    hits = _final_hits(engine, text, views)
    if not hits:
        existed = os.path.lexists(out)
        try:
            if replace:
                written = _report.write_replace(out, text, 0o640, 0o750)
            else:
                written = _report.write_new(out, text, 0o640, 0o750)
        except BaseException:
            if not existed:
                out.unlink(missing_ok=True)
            raise
        if written != out:  # the file id was taken meanwhile: never write under another name
            written.unlink(missing_ok=True)
            raise IntakeError("output %s already exists" % fr.file_id)
        outputs.append(out)   # from here on a failure of the run removes it again
        # read back as written: a CRLF script read with universal newlines no longer holds the body its masked view
        # replaces, and the second check would read the code itself (C-12)
        with open(out, encoding="utf-8", newline="") as fh:
            written_text = fh.read()
        # the same characters give the same answer: only a copy that reads back otherwise is checked again (a large
        # package paid the whole check twice, dev ask of 2026-12-10)
        hits = [] if written_text == text else _final_hits(engine, written_text, views)
        if hits:
            out.unlink(missing_ok=True)
            outputs.remove(out)
    if not hits and copies and trees is not None:
        trees.append((_write_tree(outdir, fr.file_id, copies), outdir / fr.file_id))
    if hits:
        check_failed.add(fr.file_id)
        fr.state = "failed"
        fr.check_classes = Counter(h.cls for h in hits)
        classes = _report.counts_text(fr.check_classes, raw=True)
        fr.reasons.append("final check found %s, output deleted" % classes)
        # classes and counts only (the public report carries codes, classes and counts): what the wipe missed can be
        # fixed without the private report (2026-12-06, six withheld files of tcp-7c7b named no class)
        fr.parts[0].public_notes.append("final check failed (%s), output deleted" % classes)
        return
    fr.output = out


def by_id_of(extractions, fr):
    """The extraction of the one part of a returned file."""
    return dict(extractions[fr.file_id])[fr.file_id]


def _owner_text(base, source: str) -> str:
    """The lines of `source` the owner changed or added against the put `base`, one text."""
    lines = source.split("\n")
    return "\n".join(line for j1, j2, _, _ in _putbase.owner_blocks(base.text, source) for line in lines[j1:j2])


def _wipe_lines(engine: _Engine, lines: list[str], where: str) -> list[tuple[str, Counter]]:
    """Each line of the owner wiped on its own, as the body of a copy is wiped (the trusted fast path or wipe mode):
    the secret wipe, the registered forms and the guessing of wipe mode, the gate classes, a line the gate still
    finds a secret in removed. One line in, one line out, so that every wipe has its line."""
    if engine.fast is not None:
        out = engine.fast.bodies([(line, "", where, "") for line in lines])
    else:
        out = []
        for line in lines:
            wiped: Counter = Counter()
            body, counts = engine.sanitize(cleanlogs.wipe_secrets(line, wiped), where)
            body = cleanlogs.drop_secret_lines(body, wiped)
            body, gate_counts = gate.wipe_gate_classes(body)
            counts.update(wiped)
            counts.update(gate_counts)
            out.append((body, counts))
    return [(body.replace("\n", " "), counts) for body, counts in out]


def _write_returned(engine: _Engine, pex, outdir: Path, outputs: list[Path], check_failed: set[str], replace: bool,
                    fr) -> None:
    """The copy of a file that comes back from a put of the project (B-133): the document itself, no head; the lines
    the owner changed or added wiped and checked, every other line as the project wrote it. `fr.returned` records the
    put, the counts and every line the wipe changed with its place against the put (the public report lists them)."""
    part = fr.parts[0]
    source = _source_text(pex)
    lines = source.split("\n")
    blocks = _putbase.owner_blocks(fr.base.text, source)
    where = "%s output" % part.part_id
    at = [(j, block) for block in blocks for j in range(block[0], block[1])]
    done = _wipe_lines(engine, [lines[j] for j, _ in at], where)
    wipes, owner = [], []
    for (j, block), (body, counts) in zip(at, done):
        part.counts.update(counts)
        owner.append(body)
        if body != lines[j]:
            wipes.append({"line": j + 1, "against": _putbase.against_base(j, block),
                          "replaced": _report.counts_text(counts) if counts else "changed"})
            lines[j] = body
    text = "\n".join(lines)
    fr.returned = {"key": fr.base.key.rsplit("/", 1)[-1], "date": fr.base.date[:10], "same": fr.base.same,
                   "kept": max(0, len(source.rstrip("\n").split("\n")) - len(at)), "checked": len(at), "wipes": wipes}
    part.public_notes.append("returned from the put %s: %d line(s) as the project wrote them, %d owner line(s) "
                             "checked, %d wiped" % (fr.returned["key"], fr.returned["kept"], len(at), len(wipes)))
    for note in part.notes:
        part.public_notes.append(_clean_note(engine, note, "%s note" % part.part_id))
    if not text.strip():
        fr.reasons.append("no text to write, no output")
        return
    # the final check reads what the owner wrote, as wiped: the project's own lines carry nothing of the customer
    hits = _final_hits(engine, "\n".join(owner), []) if owner else []
    out = outdir / ("%s.md" % fr.file_id)
    if not hits:
        existed = os.path.lexists(out)
        try:
            written = (_report.write_replace if replace else _report.write_new)(out, text, 0o640, 0o750)
        except BaseException:
            if not existed:
                out.unlink(missing_ok=True)
            raise
        if written != out:
            written.unlink(missing_ok=True)
            raise IntakeError("output %s already exists" % fr.file_id)
        outputs.append(out)
        with open(out, encoding="utf-8", newline="") as fh:
            if fh.read() != text:
                out.unlink(missing_ok=True)
                outputs.remove(out)
                hits = [Span(0, 0, "readback")]
    if hits:
        check_failed.add(fr.file_id)
        fr.state = "failed"
        fr.check_classes = Counter(h.cls for h in hits)
        classes = _report.counts_text(fr.check_classes, raw=True)
        fr.reasons.append("final check found %s in the owner's lines, output deleted" % classes)
        part.public_notes.append("final check failed in the owner's lines (%s), output deleted" % classes)
        return
    fr.output = out


def _final_hits(engine: _Engine, text: str, views: list[tuple[str, str, str, list[str]]]) -> list[Span]:
    """The final check of one text that is to be written: the registered forms, the structured data and the second
    check over the code view, the candidate rules and the learned forms over the prose, the registered forms over the
    code of a code file and the names in headings. On the trusted fast path the registered forms, the blocklist and
    the secret classes alone (`views` are then (body, profile) of the code copies, awb/intake/fastpath.py)."""
    if engine.fast is not None:
        return engine.fast.final_hits(text, views)
    seen = _code_view(text, views)
    with code_prose(engine, views):
        hits = engine.leaks(seen, candidates=False) + _prose_hits(engine, text, views)
    if views:
        hits += _registered_hits(engine, text)
    return hits + _name_check_hits(engine, text, views)


def _tree_public(engine: _Engine, fr, by_id: dict, progress=None) -> dict[str, str]:
    """part id -> the wiped path of every member of a package that may get a copy of its own (`_public_path`)."""
    out: dict[str, str] = {}
    tick = _Ticker(progress)
    wanted = [(pid, rel) for pid, rel in fr.tree.items() if by_id[pid].kind in TREE_KINDS]
    # a folder or a file name repeats in a package (modules/x/main.tf): each piece is wiped once per form of path
    pieces: dict[tuple[str, bool], str] = {}
    for number, (pid, rel) in enumerate(wanted):
        tick("%s paths" % fr.file_id, number, len(wanted))
        code = _code_path(rel)
        clean = []
        with code_prose(engine, code):
            for piece in rel.split("/"):
                if (piece, code) not in pieces:
                    pieces[(piece, code)] = _path_piece(engine, piece, "%s path" % pid, code)
                clean.append(pieces[(piece, code)])
        out[pid] = "/".join(clean) if all(clean) else PATH_WITHHELD
    # the lines of code paths and of other paths checked together, each in the mode `_public_path` reads them in; only
    # when that finds something each path of the group is checked on its own
    for code in (True, False):
        group = [pid for pid, rel in wanted if _code_path(rel) == code and out[pid] != PATH_WITHHELD]
        with code_prose(engine, code):
            for n in range(0, len(group), PATH_BATCH):
                batch = group[n:n + PATH_BATCH]
                if not _path_line_clean(engine, "\n".join(out[pid] for pid in batch)):
                    for pid in batch:
                        if not _path_line_clean(engine, out[pid]):
                            out[pid] = PATH_WITHHELD
    return out


def _held_count(p: config.Paths, cust: str, fid: str) -> int:
    """How many pictures of file `fid` the vault side holds or released (its manifest); 0 when it has none."""
    try:
        return len(_images.load_manifest(_images.folder(p, cust, fid))["images"])
    except _images.ImageError:
        return 0


def _picture_tree(engine: _Engine, fid: str):
    """member name -> the wiped path in the tree of a picture member of a package (awb/images.py `hold`), wiped
    piece by piece and checked like the paths of the member copies (`_tree_public`); None when it is withheld or its
    wiped name lost the picture suffix."""
    pieces: dict[str, str] = {}

    def tree(member: str) -> str | None:
        rel = _member_rel(member)
        if not rel:
            return None
        clean = []
        for piece in rel.split("/"):
            if piece not in pieces:
                pieces[piece] = _path_piece(engine, piece, "%s path" % fid, False)
            clean.append(pieces[piece])
        if not all(clean):
            return None
        path = "/".join(clean)
        if Path(path).suffix.lower() != Path(rel).suffix.lower() or not _path_line_clean(engine, path):
            return None
        return path
    return tree


def _member_copies(engine: _Engine, fr, by_id: dict, bodies: dict[str, str],
                   views_of: dict, tick) -> list[tuple[str, str]]:
    """(path in the tree, text) of every member of a package that gets a copy of its own: a member of TREE_KINDS
    with text. Each is checked on its own (`_final_hits`); one with a hit is withheld alone, its notes say so.
    Sets `fr.tree_state`."""
    out: list[tuple[str, str]] = []
    taken: set[str] = set()
    wanted = [pid for pid in fr.tree if by_id[pid].kind in TREE_KINDS and bodies.get(pid, "").strip()]
    for number, pid in enumerate(wanted):
        tick("%s checking copies" % fr.file_id, number, len(wanted))
        part = next(x for x in fr.parts if x.part_id == pid)
        body = bodies[pid]
        hits = _final_hits(engine, body, [views_of[pid]] if pid in views_of else [])
        if hits:
            classes = _report.counts_text(Counter(h.cls for h in hits), raw=True)
            part.notes.append("final check found %s, member copy withheld" % classes)
            part.public_notes.append("final check failed (%s), member copy withheld" % classes)
            fr.tree_state[pid] = "withheld"
            continue
        path = fr.tree_public.get(pid) or PATH_WITHHELD
        if path == PATH_WITHHELD:
            path = "%s/%s%s" % (TREE_WITHHELD, pid, _suffix(fr.tree[pid], engine))
        if path in taken:
            stem, dot, suffix = path.rpartition(".")
            path = "%s-%s.%s" % (stem, pid, suffix) if dot and "/" not in suffix else "%s-%s" % (path, pid)
        taken.add(path)
        fr.tree_public[pid] = path
        fr.tree_state[pid] = "copied"
        out.append((pid, path, body))
    # a file where another member needs a folder of that name (a and a/b): the file goes to the withheld folder
    folders = {"/".join(path.split("/")[:k]) for _, path, _ in out for k in range(1, path.count("/") + 1)}
    for n, (pid, path, body) in enumerate(out):
        if path in folders:
            fr.tree_public[pid] = path = "%s/%s%s" % (TREE_WITHHELD, pid, _suffix(fr.tree[pid], engine))
            out[n] = (pid, path, body)
    return [(path, body) for _, path, body in out]


def _write_tree(outdir: Path, fid: str, copies: list[tuple[str, str]]) -> Path:
    """The member copies of a package into a new staging folder of the outbox (folders with the mode of the outbox
    folder, files 640); `_place_tree` renames it to `<file id>/` once the run succeeded. Every piece of every path is checked
    again: no empty, dot or dot-dot piece, no slash, no control character, so nothing lands outside the folder."""
    staging = Path(tempfile.mkdtemp(prefix=".%s.tree-" % fid, dir=outdir))
    # the folders get the mode of the outbox folder (2770 on a sealed host): the work user's take moves the copies out
    mode = os.stat(outdir).st_mode & 0o7777 or 0o750
    try:
        os.chmod(staging, mode)
        made: set[Path] = set()
        for rel, text in copies:
            pieces = rel.split("/")
            if (not pieces or any(x in ("", ".", "..") or len(x.encode("utf-8")) > 255
                                  or any(ord(c) < 32 or ord(c) == 127 for c in x) for x in pieces)):
                raise IntakeError("a member path of %s is no plain relative path" % fid)
            folder = staging
            for piece in pieces[:-1]:
                folder = folder / piece
                if folder not in made:
                    try:
                        os.mkdir(folder, 0o700)
                    except FileExistsError:
                        if folder.is_symlink() or not folder.is_dir():
                            raise IntakeError("a member path of %s runs through a file" % fid) from None
                    os.chmod(folder, mode)
                    made.add(folder)
            fd = os.open(folder / pieces[-1], os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o640)
            with os.fdopen(fd, "w", encoding="utf-8", newline="") as fh:
                fh.write(text)
                os.fchmod(fh.fileno(), 0o640)
    except BaseException:
        shutil.rmtree(staging, ignore_errors=True)
        raise
    return staging


def _place_tree(staging: Path, final: Path) -> None:
    """The staging folder of a package as `<file id>/` of the outbox; an earlier one (a redo) is replaced."""
    if os.path.islink(final) or os.path.isfile(final):
        os.unlink(final)
    elif os.path.isdir(final):
        shutil.rmtree(final)
    os.rename(staging, final)


def wipe_text(text: str, p: config.Paths) -> str:
    """One text through wipe mode without an import (the task description of a lab project, decision 16): an
    engine of its own with the register and the keep list, the forms its candidates teach, then the sanitising.
    The caller has checked the text against the register before; the self-test runs first."""
    failed = selftest()
    if failed:
        raise IntakeError("the intake failed its self-test: %s" % "; ".join(failed))
    engine = _Engine(register.load(p.register), entry=True)
    engine.keep = tuple(load_keep(p)) + _learned_keep(engine, p)
    engine.detect("text detect", text)
    clean, _ = engine.sanitize(text, "text output")
    if _body_hits(engine, clean) or engine.leaks(clean, candidates=False):
        raise IntakeError("the final check found something left in the text")
    return clean


def kept_counts(rec: _report.Run) -> Counter:
    """reason -> candidates and numbers the checks kept as written in the run (the section Kept as written)."""
    out: Counter = Counter()
    for reason, _, n in _report.kept_rows(rec):
        out[reason] += n
    return out


def kept_text(counts: Counter) -> str:
    """The candidates kept as written per reason in one line: "german-noun 3, number-label 2" or "nothing"."""
    return ", ".join("%s %d" % kv for kv in sorted(counts.items(), key=lambda kv: (-kv[1], kv[0])) if kv[1]) or "nothing"


def wiped_text(counts: Counter) -> str:
    """The wiped values per token class in one line: "person 3, owner 2, company 1, name 2" or "nothing"."""
    items = [(word, counts.get(word, 0)) for word in ("person", "owner", "company", "place", "name")]
    return ", ".join("%s %d" % kv for kv in items if kv[1]) or "nothing"


def inbox_files(p: config.Paths) -> list[Path]:
    """Every regular, not hidden file directly in the vault inbox, sorted."""
    try:
        return sorted(f for f in p.inbox.iterdir() if f.is_file() and not f.name.startswith("."))
    except OSError:
        return []



# --------------------------------------------------------------------------- the parts (F1 step 8)

parts.join(__name__, "awb.intake.engine", "awb.intake.keep", classes=True)
