"""Which lab logs still hold a secret (tcp-xjg4 ask 2026-12-04-10), and masking them in place.

    awb lab logs mask [--apply] [CODE ...]        (also: python3 -m awb.lablogscan [--apply] [CODE|FOLDER ...])

Without a code it reads every project folder `tcp-*` of the projects root (the work user's home). It walks
`notes/lab-runs/` of each (the full logs under `full/` too) and names each line that the masking of a lab log
(lablog.mask, labsecrets.shorten) would change today: a line written before a kind of secret was masked. The dry run
(the default) writes nothing and prints `file:line kind`, never a value, and the count per project.

`--apply` rewrites each entry of a log (a `## ` block) that holds a finding through the same lablog.mask, in place:
under the lock every writer of a lab log takes, the same file (inode, mode and owner stay, and a descriptor the key
service holds on it writes on), no backup copy (a copy would keep the secret). The summary of a full log is written
again, since its SHA-256 changed. It prints per project the count masked; a second run masks 0. The project's git
history keeps what was committed before: that is the owner's step. Run it as the work user. Standard library only.
"""
from __future__ import annotations

import argparse
import fcntl
import os
import re
import stat
import sys
from collections import Counter
from pathlib import Path

LOG_FOLDER = Path("notes") / "lab-runs"
PROJECT_GLOB = "tcp-*"
MAX_FILE = 512 << 20
_ENTRY_RE = re.compile(r"(?m)^(?=## )")
"""A lab run log is a list of entries, each opened by a `## ` line: the unit the masking sees as one text."""
_BEGIN_KEY_RE = re.compile(r"-----BEGIN (?:[A-Z0-9]+ )*PRIVATE KEY(?: BLOCK)?-----")
_KINDS = {"secret": "secret", "login": "login", "shortened": "token", "private key": "private key",
          "secret line": "secret"}


def _kind(line: str) -> str:
    """The kind of what the masking finds on `line` alone; a line found only in its context (a console password list
    after its head line, a key id beside its secret) reads as `secret in context`."""
    from awb import labsecrets

    if _BEGIN_KEY_RE.search(line):
        return "private key"
    _, counts = labsecrets.shorten(line)
    kinds = sorted({_KINDS.get(k, k) for k, n in counts.items() if n})
    if labsecrets._LOGIN_WITH_RE.search(line):
        return "console login"
    return ",".join(kinds) if kinds else "secret in context"


def _block_lines(block: str) -> list[int]:
    """The 0-based numbers of the lines of `block` the masking changes. A private key block is one finding on its
    BEGIN line (the masking writes it as one line, so it is taken out first and the line count stays)."""
    from awb import labsecrets

    found: list[int] = []
    lines = block.split("\n")
    for i, line in enumerate(lines):
        if _BEGIN_KEY_RE.search(line):
            found.append(i)

    def blank(m):               # the block as [private key] lines, one per line it had
        return "\n".join([labsecrets.PRIVATE_KEY] * (m.group(0).count("\n") + 1))

    plain = labsecrets._PRIVATE_BLOCK_RE.sub(blank, block)
    plain = labsecrets._PRIVATE_OPEN_RE.sub(blank, plain)
    masked, _ = labsecrets.shorten(plain)
    before, after = plain.split("\n"), masked.split("\n")
    if len(before) != len(after):           # never expected: then each line on its own
        return sorted(set(found) | {i for i, line in enumerate(before) if labsecrets.shorten(line)[1]})
    return sorted(set(found) | {i for i, (a, b) in enumerate(zip(before, after)) if a != b})


def scan_text(text: str) -> list[tuple[int, str]]:
    """(line number from 1, kind) of every line of `text` that still holds a secret. Never a value."""
    out: list[tuple[int, str]] = []
    line_no = 0
    for block in _ENTRY_RE.split(text):
        if not block:
            continue
        lines = block.split("\n")
        for i in _block_lines(block):
            kind = _kind(lines[i])
            if kind != "login":         # a user name alone is no secret
                out.append((line_no + i + 1, kind))
        line_no += block.count("\n")
    return out


def _files(folder: Path):
    """Every regular file under `folder`, no link followed."""
    for top, dirs, names in os.walk(folder, followlinks=False):
        dirs.sort()
        for name in sorted(names):
            path = Path(top) / name
            try:
                st = os.lstat(path)
            except OSError:
                continue
            if stat.S_ISREG(st.st_mode) and st.st_size <= MAX_FILE:
                yield path


def scan_project(root: Path) -> list[tuple[Path, int, str]]:
    found = []
    folder = Path(root) / LOG_FOLDER
    if not folder.is_dir() or folder.is_symlink():
        return found
    for path in _files(folder):
        try:
            text = path.read_text(encoding="utf-8", errors="surrogateescape")
        except OSError:
            continue
        found.extend((path, n, kind) for n, kind in scan_text(text))
    return found


def mask_text(text: str) -> tuple[str, int]:
    """`text` with every entry that holds a finding passed through lablog.mask, and the number of lines found."""
    from awb import lablog

    out, found = [], 0
    for block in _ENTRY_RE.split(text):
        lines = _block_lines(block) if block else []
        lines = [i for i in lines if _kind(block.split("\n")[i]) != "login"]
        if lines:
            found += len(lines)
            block = lablog.mask(block)
        out.append(block)
    return "".join(out), found


def _summary_again(root: Path, path: Path) -> None:
    """A full log (`full/<run>.log`) changed: its summary beside the log place carries its SHA-256, so it is written
    again (lablog.refresh)."""
    from awb import lablog

    if path.parent.name == lablog.FULL:
        try:
            lablog.refresh(root, path.parent.parent / path.name)
        except (OSError, lablog.LabLogError):
            pass


def apply_file(root: Path, path: Path) -> int:
    """Mask the findings of one log in place; the number of lines masked. The file is opened without following a
    link, must be a regular file with one link, and is rewritten under the lock of its writers (lablog)."""
    fd = os.open(path, os.O_RDWR | os.O_NOFOLLOW | os.O_CLOEXEC)
    try:
        st = os.fstat(fd)
        if not stat.S_ISREG(st.st_mode) or st.st_nlink != 1 or st.st_size > MAX_FILE:
            return 0
        fcntl.flock(fd, fcntl.LOCK_EX)
        try:
            with os.fdopen(os.dup(fd), "rb") as fh:
                text = fh.read().decode("utf-8", "surrogateescape")
            new, found = mask_text(text)
            if not found or new == text:
                return 0
            data = new.encode("utf-8", "surrogateescape")
            os.lseek(fd, 0, os.SEEK_SET)
            view = memoryview(data)
            while view:
                view = view[os.write(fd, view):]
            os.ftruncate(fd, len(data))
            os.fsync(fd)
        finally:
            fcntl.flock(fd, fcntl.LOCK_UN)
    finally:
        os.close(fd)
    _summary_again(root, path)
    return found


def apply_project(root: Path) -> list[tuple[Path, int]]:
    """(file, lines masked) of every log of the project that held a finding."""
    out = []
    folder = Path(root) / LOG_FOLDER
    if not folder.is_dir() or folder.is_symlink():
        return out
    for path in _files(folder):
        try:
            n = apply_file(root, path)
        except OSError:
            continue
        if n:
            out.append((path, n))
    return out


def _roots(items: list[str]) -> list[Path]:
    from awb import codes, config

    if not items:
        base = config.paths().projects_root
        return sorted(p for p in base.glob(PROJECT_GLOB) if p.is_dir() and not p.is_symlink())
    out = []
    for item in items:
        if "/" in item:
            out.append(Path(item))
        elif re.fullmatch(codes.TCP_PROJECT_WIDE, item):
            out.append(config.paths().projects_root / item)
        else:
            raise ValueError("a project reads like tcp-ab2c or as a folder path")
    return out


def main(argv: list[str] | None = None, prog: str = "awb lab logs mask") -> int:
    argv = sys.argv[1:] if argv is None else list(argv)
    ap = argparse.ArgumentParser(prog=prog, description=(
        "the lab run logs of the projects (notes/lab-runs, full/ too) that still hold a secret: the dry run prints "
        "file:line kind, never a value, and the count per project; --apply masks each finding in place through the "
        "masking of every lab log writer, keeps the file, its mode and owner, writes no backup and writes the summary "
        "of a full log again. Exit 0 nothing left, 1 findings left, 2 refused"))
    ap.add_argument("projects", nargs="*", metavar="CODE", help="default: every tcp-* folder of the projects root")
    ap.add_argument("--apply", action="store_true", help="mask in place (default: a dry run that writes nothing)")
    try:
        args = ap.parse_args(argv)
    except SystemExit as exc:
        return exc.code if isinstance(exc.code, int) else 2
    try:
        roots = _roots(args.projects)
    except ValueError as err:
        print("%s: %s" % (prog, err), file=sys.stderr)
        return 2
    total = 0
    for root in roots:
        if args.apply:
            done = apply_project(root)
            for path, n in done:
                print("%s: %d line(s) masked" % (path, n))
            count = sum(n for _, n in done)
            print("%s: %d line(s) masked in %d file(s)" % (root.name, count, len(done)))
            total += len(scan_project(root))
            continue
        found = scan_project(root)
        for path, n, kind in found:
            print("%s:%d %s" % (path, n, kind))
        kinds = Counter(kind for _, _, kind in found)
        print("%s: %d line(s)%s" % (root.name, len(found),
                                    " (%s)" % ", ".join("%d %s" % (c, k) for k, c in sorted(kinds.items()))
                                    if found else ""))
        total += len(found)
    print("total: %d line(s) %s in %d project(s)" % (total, "left" if args.apply else "found", len(roots)))
    return 1 if total else 0


if __name__ == "__main__":
    raise SystemExit(main(prog="python3 -m awb.lablogscan"))
