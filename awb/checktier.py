"""Check tiers: which findings of the name and data check block, which warn and which a fingerprint silences (B-122).

The owner's decision of 2026-12-10: the check must stop turning every heuristic false positive into a development
ask (2026-12-10-tcp-bqxi-23, `terraform.tfvars.example` read as a URL). It works the way other scanners do, with
tiers, fingerprints and a baseline; the lessons of 2026-12-11 are folded in (the owner's word "integrate this
experience").

Tiers. ALWAYS classes block everywhere: the registered forms of the vault register (name; path for a file name
that carries one), the owner's blocklist, the secret classes of the gate (secret, private-key, token, homepath) and a
file the check could not read (opaque: a check never calls a file clean that it could not read). Every other class
is heuristic, a pattern without a register behind it (url, ip, mac, mail, phone, iban, bic, vat, identifier, a
candidate of the gate, unknown ...). A heuristic class only warns in an internal file of a project (`internal`:
notes/, evidence/, reviews/, calc/, terraform/, STATE.md, OPEN.md, RESOURCES.md); in deliverables/, in any other
file, in what `awb xchg put` sends out and in a mail or doc text of `awb write check` it blocks as before.

Short forms. A hit of an exact registered form of SHORT_FORM characters or fewer is the weakest hit there is (chance
matches in noise, in code, in identifiers). It keeps the class name with its own reason line (SHORT_REASON): with a
word boundary on both sides (prose) it blocks as every name does; glued into an identifier or a hash (a letter, a
digit or an underscore next to it) or in the printable runs of a binary without a known text structure it is a
warning (`weak_name`). A longer form is never weakened.

Fingerprints. `awb check ignore FILE:POS --reason TEXT` stores the sha256 of (project, file path, class, value) with
the class, the date and the reason in IGNORE_FILE of the project, never the value. A finding of a heuristic class
whose fingerprint is there is silent. The file is the work user's, so a line of an ALWAYS class in it is never
read: those classes cannot be silenced from a project at all. A held picture is accepted on the vault side by its
hash (`picture_fingerprint`, the owner with --owner-word, since its hits are registered forms).

Baseline. `awb check baseline` records the heuristic findings a project has now once as fingerprints with
BASELINE_REASON.

Nothing here prints, stores or raises with a matched value.
"""
from __future__ import annotations

import datetime
import hashlib
import os
import re
from pathlib import Path

ALWAYS = frozenset(("name", "path", "blocklist", "secret", "private-key", "token", "homepath", "opaque",
                    "local-licence", "attribution", "owner-date", "too-large"))
"""The classes that block everywhere. Everything else is heuristic."""
UNIGNORABLE = frozenset(("name", "path", "blocklist", "secret", "private-key", "token", "homepath"))
"""The register, blocklist and secret classes: `awb check ignore` refuses them."""
INTERNAL_DIRS = ("notes", "evidence", "reviews", "calc", "terraform")
INTERNAL_FILES = ("STATE.md", "OPEN.md", "RESOURCES.md")
SHORT_FORM = 4
SHORT_REASON = "short registered form (%d characters or fewer)" % SHORT_FORM
IGNORE_FILE = Path(".awb") / "check-ignore.tsv"
PICTURE_IGNORES = "check-ignore.tsv"
"""The accepted pictures of a customer, in its quarantine folder on the vault side (awb/images.py)."""
PICTURE = "picture"
BASELINE_REASON = "baseline 2026-12-10"
BASELINE_MARK = "0" * 64
"""The row a baseline without any finding writes, so that it runs once; no fingerprint is all zeros."""
MAX_REASON = 200
BLOCK, WARN, SILENT = "block", "warn", "silent"
_SHA_RE = re.compile(r"^[0-9a-f]{64}$")
_CLASS_RE = re.compile(r"^[a-z][a-z0-9-]{0,40}$")
_DATE_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")
HEADER = "# awb check ignore: sha256 of (project, file, class, value), class, date, reason; never a value\n"


class TierError(Exception):
    """An ignore cannot be stored or read. The message carries no value."""


def heuristic(cls: str) -> bool:
    return cls not in ALWAYS


def project_of(path) -> tuple[Path, str] | None:
    """(project root, file path relative to it with forward slashes) for a file in a Workbench project folder (a
    folder named by a project code with a SCOPE.md), else None."""
    from awb import codes, pathcheck

    try:
        full = Path(os.path.realpath(path))
    except (OSError, ValueError):
        return None
    for folder in full.parents:
        try:
            if codes.is_project_code(folder.name) and pathcheck.is_file(folder / "SCOPE.md"):
                return folder, full.relative_to(folder).as_posix()
        except OSError:
            return None
    return None


def internal(rel: str) -> bool:
    """True for an internal file of a project: under one of INTERNAL_DIRS or one of INTERNAL_FILES at its top."""
    parts = rel.split("/")
    return (len(parts) > 1 and parts[0] in INTERNAL_DIRS) or rel in INTERNAL_FILES


def weak_name(view: str, start: int, length: int, binary: bool = False) -> bool:
    """A name hit of `length` characters at `start` of the normalised text `view` is weak: SHORT_FORM characters or
    fewer and glued into an identifier or a hash (a letter, a digit or an underscore right before or after it), or
    found in the printable runs of a binary (`binary`)."""
    if length <= 0 or length > SHORT_FORM:
        return False
    if binary:
        return True
    end = start + length
    before = view[start - 1] if 0 < start <= len(view) else ""
    after = view[end] if 0 <= end < len(view) else ""
    return any(c.isalnum() or c == "_" for c in before + after)


def tier(cls: str, rel: str | None, weak: bool = False, ignored: bool = False) -> str:
    """BLOCK, WARN or SILENT for a finding of `cls` in the project file `rel` (None: outside a project or a text
    that leaves, which reads every heuristic class as blocking)."""
    if cls in ALWAYS:
        return WARN if weak and cls == "name" else BLOCK
    if ignored and rel is not None:
        return SILENT
    return WARN if rel is not None and internal(rel) else BLOCK


# --------------------------------------------------------------------------- fingerprints

def fingerprint(project: str, rel: str, cls: str, value: str) -> str:
    """The sha256 of (project, file path, class, value), each part closed by a NUL."""
    h = hashlib.sha256()
    for part in (project, rel, cls, value):
        h.update(part.encode("utf-8", "surrogatepass") + b"\0")
    return h.hexdigest()


def picture_fingerprint(customer: str, file_id: str, n: int, sha256: str) -> str:
    """The fingerprint of a held picture: its customer, file id and number and the hash of its bytes."""
    return fingerprint(customer, "%s/%d" % (file_id, n), PICTURE, sha256)


def clean_reason(reason) -> str:
    """The reason as one line; TierError when it is empty, too long or carries a tab or a control character."""
    if not isinstance(reason, str):
        raise TierError("give a reason")
    if any(ord(c) < 32 or ord(c) == 127 for c in reason):
        raise TierError("the reason carries a tab or a control character")
    reason = " ".join(reason.split())
    if not reason:
        raise TierError("give a reason")
    if len(reason) > MAX_REASON:
        raise TierError("the reason is longer than %d characters" % MAX_REASON)
    return reason


def read_rows(path: Path) -> list[dict]:
    """The rows of an ignore file as {sha, cls, date, reason, word}; a line of another shape is left out. A missing
    file has none; one that is no regular file or cannot be read raises TierError."""
    import stat

    try:
        fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
    except FileNotFoundError:
        return []
    except OSError:
        raise TierError("the ignore file cannot be read") from None
    try:
        if not stat.S_ISREG(os.fstat(fd).st_mode):
            raise TierError("the ignore file is no regular file")
        with os.fdopen(os.dup(fd), "rb") as fh:
            data = fh.read(4 * 1024 * 1024)
    finally:
        os.close(fd)
    rows = []
    for line in data.decode("utf-8", "replace").splitlines():
        if not line or line.startswith("#"):
            continue
        cells = line.split("\t")
        if len(cells) not in (4, 5) or not _SHA_RE.match(cells[0]) or not _CLASS_RE.match(cells[1]) \
                or not _DATE_RE.match(cells[2]):
            continue
        rows.append({"sha": cells[0], "cls": cells[1], "date": cells[2], "reason": cells[3],
                     "word": cells[4] if len(cells) == 5 else ""})
    return rows


def ignores(root: Path) -> frozenset[str]:
    """The fingerprints of the heuristic classes a project silences. A row of an UNIGNORABLE or ALWAYS class is
    never read: the file is the work user's and those classes are not his to silence."""
    try:
        rows = read_rows(Path(root) / IGNORE_FILE)
    except TierError:
        return frozenset()
    return frozenset(r["sha"] for r in rows if heuristic(r["cls"]))


def count(root: Path) -> int:
    """How many fingerprints a project holds (the owner status); 0 when it has no ignore file."""
    try:
        return sum(1 for r in read_rows(Path(root) / IGNORE_FILE) if r["sha"] != BASELINE_MARK)
    except TierError:
        return 0


def append_rows(path: Path, rows: list[tuple[str, str, str, str]], word: str = "") -> int:
    """Append (sha, class, date, reason) rows not there yet; the folder is made when it is missing. Returns how many
    were new."""
    path = Path(path)
    have = {r["sha"] for r in read_rows(path)}
    new = []
    for sha, cls, date, reason in rows:
        if sha in have:
            continue
        have.add(sha)
        new.append("\t".join((sha, cls, date, reason) + ((word,) if word else ())) + "\n")
    if not new:
        return 0
    path.parent.mkdir(mode=0o770, exist_ok=True)
    fd = os.open(path, os.O_WRONLY | os.O_APPEND | os.O_CREAT | os.O_NOFOLLOW, 0o660)
    try:
        if os.fstat(fd).st_size == 0:
            os.write(fd, HEADER.encode("utf-8"))
        os.write(fd, "".join(new).encode("utf-8"))
    finally:
        os.close(fd)
    return len(new)


def today() -> str:
    return datetime.date.today().isoformat()


def project_counts(p) -> dict[str, int]:
    """Project code -> its count of fingerprints, for every live project that has any (the owner status)."""
    from awb import codes, projects

    try:
        rows = projects.load(p)
    except Exception:
        return {}
    out: dict[str, int] = {}
    for r in rows:
        if r.state not in projects.LIVE_STATES or not codes.is_project_code(r.code):
            continue
        n = count(Path(r.path))
        if n:
            out[r.code] = n
    return out


def status_line(p) -> str:
    """"check ignores: tcp-q7m4 3, tcp-x7k2 12" or "" when no live project holds one."""
    counts = project_counts(p)
    if not counts:
        return ""
    return "check ignores: %s (awb check ignore --list in the project)" % ", ".join(
        "%s %d" % kv for kv in sorted(counts.items()))
