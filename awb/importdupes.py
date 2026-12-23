"""The same file twice is harmless in `awb import` (tcp-6edq 2026-12-02: one PDF put into in/ twice became two file
ids of the same size).

A file is known by its content: the sha256 of the original, never its name. `<vault>/import-hashes.tsv` holds one row
per file an import moved into the vault: project code, sha256, file id and the stamp of its import. The file lies on
the vault side (mode 600) and only the owner-side import reads or writes it; a hash says nothing of a name.

Before the intake runs, `awb import` (a FILE, the bucket folder in/, the vault inbox and the timer alike) looks each
file up among every import of the same project:

- the content of a file whose import gave a copy: no import and no new file id; the file leaves the vault inbox (and
  in/, the timer drops it as it drops every file it took) and one line says "already in the project as F-XXXX
  (import STAMP)";
- the content of a file whose import failed: that file id runs again from the vault (`importcmd.retry_failed`);
- two files of the same content in one upload: the first is imported, the other is named as its duplicate.

A FILE of the command line is never deleted, only left out. Each duplicate leaves a row with the state `duplicate`
in the intake log of the outbox (awb/importfail.py), and the timer's journal line counts them.

The projects imported before this index existed are hashed once from their originals in the vault (`backfill`): the
rows of the intake log name the project of each file; a file of an import older than the log counts for the project
only when it is the customer's one project. Codes, file ids, stamps and hashes only: never a name or a file name.
"""
from __future__ import annotations

import base64
import fcntl
import hashlib
import os
import re
from pathlib import Path

from awb import codes, config

INDEX = "import-hashes.tsv"
DONE = "*"
"""The hash cell of the row that says a project was hashed from its originals (`backfill`)."""
_SHA_RE = re.compile(r"[0-9a-f]{64}")
_FID_RE = re.compile(r"F-[A-Z2-7]{4}")
_STAMP_RE = re.compile(r"\d{4}-\d{2}-\d{2}-\d{6}")
_CODE_RE = re.compile(codes.TCP_PROJECT_WIDE)
MAX_INDEX = 32 * 1024 * 1024


def digest(path: Path) -> str:
    """The sha256 of a file, read in chunks; raises OSError."""
    h = hashlib.sha256()
    with open(path, "rb") as fh:
        while chunk := fh.read(1 << 20):
            h.update(chunk)
    return h.hexdigest()


def _path(p: config.Paths) -> Path:
    return Path(p.vault) / INDEX


def _rows(p: config.Paths) -> list[list[str]]:
    try:
        fd = os.open(_path(p), os.O_RDONLY | os.O_NOFOLLOW)
    except OSError:
        return []
    with os.fdopen(fd, "rb") as fh:
        raw = fh.read(MAX_INDEX)
    out = []
    for line in raw.decode("utf-8", "replace").splitlines():
        cells = line.split("\t")
        if len(cells) == 4 and _CODE_RE.fullmatch(cells[0]):
            out.append(cells)
    return out


def known(p: config.Paths, code: str) -> dict[str, tuple[str, str]]:
    """sha256 -> (file id, stamp of its first import) of every file the imports of `code` moved into the vault."""
    out: dict[str, tuple[str, str]] = {}
    for proj, sha, fid, stamp in _rows(p):
        if proj == code and _SHA_RE.fullmatch(sha) and _FID_RE.fullmatch(fid) and sha not in out:
            out[sha] = (fid, stamp)
    return out


def indexed(p: config.Paths, code: str) -> bool:
    return any(r[0] == code and r[1] == DONE for r in _rows(p))


def record(p: config.Paths, code: str, rows: list[tuple[str, str, str]], *, done: bool = False) -> None:
    """Append (sha256, file id, stamp) rows of `code`, and its backfill mark with `done`; never raises."""
    lines = ["%s\t%s\t%s\t%s\n" % (code, sha, fid, stamp) for sha, fid, stamp in rows
             if _SHA_RE.fullmatch(sha) and _FID_RE.fullmatch(fid) and _STAMP_RE.fullmatch(stamp)]
    if done:
        lines.append("%s\t%s\t-\t-\n" % (code, DONE))
    if not lines or not _CODE_RE.fullmatch(code or ""):
        return
    try:
        config.make_dir(Path(p.vault), 0o700)
        fd = os.open(_path(p), os.O_WRONLY | os.O_CREAT | os.O_APPEND | os.O_NOFOLLOW, 0o600)
        with os.fdopen(fd, "a", encoding="utf-8") as fh:
            fcntl.flock(fh.fileno(), fcntl.LOCK_EX)
            os.fchmod(fh.fileno(), 0o600)
            fh.write("".join(lines))
            fh.flush()
            os.fsync(fh.fileno())
    except OSError:
        pass


def _hash_original(p: config.Paths, original: Path) -> str:
    """The sha256 of an original of the vault (a sealed one through the vault daemon, as candidates.copy_out)."""
    if original.suffix == ".gpg":
        from awb import vault

        answer = vault.admin_call("open_file", p.admin_sock, path=str(original))
        return hashlib.sha256(base64.b64decode(answer.get("data") or "", validate=True)).hexdigest()
    return digest(original)


def backfill(p: config.Paths, code: str, cust: str, *, single: bool) -> int:
    """Hash once the originals of the imports of `code` made before this index existed; returns the rows added.
    `single`: `code` is the one project of `cust`, so a file of an import older than the intake log counts for it.
    A locked vault leaves the project for the next import (no mark)."""
    from awb import candidates, importfail, vault

    if indexed(p, code):
        return 0
    log_project: dict[str, str] = {}
    for row in importfail.read(p, cust):
        log_project.setdefault(row["file"], row["project"])
    first: dict[str, tuple[str, Path]] = {}
    try:
        imports = list(candidates.import_rows(p, cust))
    except (OSError, vault.VaultError):
        return 0
    for stamp, rows, _ in reversed(imports):
        for fid, original in rows:
            if fid not in first:
                first[fid] = (stamp, original)
    have = set(fid for fid, _ in known(p, code).values())
    rows = []
    for fid, (stamp, original) in first.items():
        owner = log_project.get(fid)
        if fid in have or not (owner in (code, "-") or (owner is None and single)):
            continue
        try:
            rows.append((_hash_original(p, original), fid, stamp))
        except vault.VaultError:
            return 0
        except (OSError, ValueError):
            continue
    record(p, code, rows, done=True)
    return len(rows)


def newest_rows(p: config.Paths, cust: str) -> dict[str, dict]:
    """File id -> the newest row of the intake log of `cust`."""
    from awb import importfail

    out: dict[str, dict] = {}
    for row in importfail.read(p, cust):
        out[row["file"]] = row
    return out


def failed(row: dict | None) -> bool:
    from awb import importfail

    return row is not None and importfail.is_failure(row["state"], row["copy"], row["original"])


def held_pictures(p: config.Paths, cust: str) -> set[str]:
    """The file ids of `cust` that are a picture of their own, held on the vault side (awb/images.py): no copy is
    due for them, so the row "unreadable, no copy" of such a file is no failed import. The same picture put again
    "ran again from the vault" and replaced the public report by one of that file alone, and every redo of another
    import named it as missing (2026-12-23)."""
    from awb import images

    try:
        return {r["file"] for r in images.held(p, cust) if r.get("kind") == "image" and r.get("held")}
    except (OSError, ValueError, KeyError, images.ImageError):
        return set()


def log_row(fid: str, row: dict | None) -> tuple[str, str, str, str, str]:
    """The intake log row of a duplicate of `fid`: its kind, copy and original as the newest row of `fid` says (a
    duplicate never makes a failed file look imported), the state `duplicate`."""
    if row is None:
        return fid, "unknown", "duplicate", "yes", "vault"
    return fid, row["kind"], "duplicate", row["copy"], row["original"]
