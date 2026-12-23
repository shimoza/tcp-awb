"""The names and versions of a project's deliverables (the owner's word of 2026-12-15, project tcp-bqxi).

    awb deliverable list                              every deliverable: name, version, file name, last change
    awb deliverable set NAME VERSION                  record NAME at VERSION (his own name and version win)
    awb deliverable bump NAME [--minor|--major]       raise the version of NAME: 1.3 to 1.4 or to 2.0

A deliverable has a fixed name in lowercase words joined by hyphens (`lz-guide-de`, `entra-id-sign-in-guide-en`) and
a version MAJOR.MINOR (`1.3`). Its file is NAME-VERSION.EXT (`lz-guide-de-1.3.pdf`) and the version line of the
document carries the same version. The register is DELIVERABLES.md in the root of the project folder: one table
row per deliverable with its name, its version, the day of the last change and the short content hash of each
file put at that version (`.pdf 0123456789ab`). `awb xchg put` reads it: a file NAME-VERSION.EXT of a registered
NAME must carry the registered version and a file whose content changed since its put at that version is refused
until the version is raised; an unregistered NAME-VERSION.EXT is registered at its version by its first put. A put
of a registered deliverable replaces the earlier object of the same name in the bucket, never a stamped second copy.
Standard library only; it never reads the content of a file beyond its hash.
"""
from __future__ import annotations

import datetime
import hashlib
import os
import re
import sys
import zipfile
from pathlib import Path

FILE = "DELIVERABLES.md"
NAME_RE = re.compile(r"[a-z0-9]+(?:-[a-z0-9]+)*")
NAME_MAX = 60
VERSION_RE = re.compile(r"(0|[1-9][0-9]{0,2})\.(0|[1-9][0-9]{0,2})")
"""MAJOR.MINOR, each 0 to 999 without a leading zero."""
FILE_RE = re.compile(r"^(?P<name>[a-z0-9]+(?:-[a-z0-9]+)*)-(?P<version>[0-9]{1,3}\.[0-9]{1,3})"
                     r"(?P<ext>\.[a-z0-9]{1,5})?$")
"""A file name NAME-VERSION.EXT of the scheme."""
HASH_LEN = 12
_ROW_RE = re.compile(r"^\| ([a-z0-9-]+) \| ([0-9.]+) \| (\d{4}-\d{2}-\d{2}) \| ([^|]*)\|\s*$")
_PUT_RE = re.compile(r"(\.[a-z0-9]{1,5}|none) ([0-9a-f]{%d})" % HASH_LEN)
HEAD = ("# Deliverables\n\n"
        "The name and the current version of every deliverable of this project, written by `awb deliverable` and "
        "`awb xchg put`. The file is NAME-VERSION.EXT and the version line of the document carries the same version. "
        "Raise the version (`awb deliverable bump NAME`) before a changed file goes out; the owner's own name and "
        "version win (`awb deliverable set NAME VERSION`).\n\n"
        "| name | version | changed | puts |\n|---|---|---|---|\n")
OFFICE_SUFFIXES = (".docx", ".xlsx", ".pptx", ".odt", ".ods", ".odp")
"""Zip files whose document properties carry the time they were written: their hash leaves docProps/ and meta.xml
out, so a file made again from the same text is the same content."""


class DeliverableError(Exception):
    """A refusal of the register; the message names the deliverable by its name and version alone."""


def valid_name(name) -> bool:
    return isinstance(name, str) and len(name) <= NAME_MAX and bool(NAME_RE.fullmatch(name))


def parse_version(text) -> tuple[int, int]:
    m = VERSION_RE.fullmatch(text.strip()) if isinstance(text, str) else None
    if not m:
        raise DeliverableError("a version is MAJOR.MINOR, for example 1.3")
    return int(m.group(1)), int(m.group(2))


def bumped(version: str, major: bool = False) -> str:
    """1.3 gives 1.4, with `major` 2.0."""
    a, b = parse_version(version)
    new = "%d.0" % (a + 1) if major else "%d.%d" % (a, b + 1)
    if not VERSION_RE.fullmatch(new):
        # 1.999 gave 1.1000, which the list does not read back: the row of the deliverable was gone after the bump
        raise DeliverableError("the version %s is at the end of its numbers (999): %s" % (
            version, "set a version by hand with awb deliverable set NAME VERSION" if major
            else "awb deliverable bump NAME --major starts the next one"))
    return new


def split_file(name) -> tuple[str, str, str] | None:
    """(NAME, VERSION, EXT) of a file name NAME-VERSION.EXT, None for any other name. EXT may be empty."""
    m = FILE_RE.match(name) if isinstance(name, str) else None
    if not (m and VERSION_RE.fullmatch(m.group("version")) and len(m.group("name")) <= NAME_MAX):
        return None
    return m.group("name"), m.group("version"), m.group("ext") or ""


def file_name(name: str, version: str, ext: str = "") -> str:
    return "%s-%s%s" % (name, version, ext)


def content_hash(path: Path) -> str:
    """The short sha256 of a file's content. An office file is hashed over its members without the document
    properties (docProps/, meta.xml), which change each time the file is written."""
    path = Path(path)
    h = hashlib.sha256()
    if path.suffix.lower() in OFFICE_SUFFIXES:
        try:
            with zipfile.ZipFile(path) as z:
                for info in sorted(z.infolist(), key=lambda i: i.filename):
                    if info.filename.startswith("docProps/") or info.filename == "meta.xml":
                        continue
                    h.update(info.filename.encode("utf-8") + b"\0")
                    h.update(z.read(info))
            return h.hexdigest()[:HASH_LEN]
        except (zipfile.BadZipFile, OSError, RuntimeError, ValueError):
            h = hashlib.sha256()
    with open(path, "rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()[:HASH_LEN]


def register_path(root: Path) -> Path:
    return Path(root) / FILE


def load(root: Path) -> dict[str, dict]:
    """The rows of the register by name: {"version", "changed", "puts": {ext: hash}}. No file gives no row."""
    try:
        text = register_path(root).read_text(encoding="utf-8")
    except FileNotFoundError:
        return {}
    except (OSError, UnicodeDecodeError):
        raise DeliverableError("%s cannot be read" % FILE) from None
    rows: dict[str, dict] = {}
    for line in text.splitlines():
        m = _ROW_RE.match(line)
        if not (m and valid_name(m.group(1)) and VERSION_RE.fullmatch(m.group(2))):
            continue
        puts = {("" if e == "none" else e): h for e, h in _PUT_RE.findall(m.group(4))}
        rows[m.group(1)] = {"version": m.group(2), "changed": m.group(3), "puts": puts}
    return rows


def save(root: Path, rows: dict[str, dict]) -> None:
    lines = []
    for name in sorted(rows):
        r = rows[name]
        puts = ", ".join("%s %s" % (e or "none", h) for e, h in sorted(r.get("puts", {}).items())) or "-"
        lines.append("| %s | %s | %s | %s |\n" % (name, r["version"], r["changed"], puts))
    target = register_path(root)
    text = HEAD + "".join(lines)
    tmp = target.with_name("." + FILE + ".tmp")
    try:
        tmp.write_text(text, encoding="utf-8")
    except PermissionError:
        # ask 2026-12-17-tcp-bqxi-5: the owner's put runs as ubuntu, a member of the project's group; the file is
        # group-writable, its folder is not, so the register is rewritten in place
        if not target.is_file() or target.is_symlink():
            raise
        with open(target, "r+", encoding="utf-8") as f:
            f.write(text)
            f.truncate()
        return
    os.replace(tmp, target)


def _today() -> str:
    return datetime.date.today().isoformat()


def set_version(root: Path, name: str, version: str, again: str | None = None) -> str:
    """Record `name` at `version`. With `again` (his word, quoted) the puts already made at the same version are
    forgotten, so the next `awb xchg put` at that version replaces the earlier object (ask 2026-12-16-tcp-bqxi-3)."""
    if again is not None and not again.strip():
        raise DeliverableError("--again needs his word: --owner-word \"...\"")
    if not valid_name(name):
        raise DeliverableError("a deliverable name is lowercase words joined by hyphens (lz-guide-de), at most %d "
                               "characters, without its version" % NAME_MAX)
    parse_version(version)
    version = version.strip()
    rows = load(root)
    old = rows.get(name)
    if old and old["version"] == version:
        if again is None:
            return "%s stays at %s (%s)" % (name, version, file_name(name, version, ".EXT"))
        rows[name] = {"version": version, "changed": _today(), "puts": {}}
        save(root, rows)
        return ("%s stays at %s on his word (%s): the next put of %s replaces the earlier one"
                % (name, version, again.strip(), file_name(name, version, ".EXT")))
    if again is not None:
        raise DeliverableError("--again puts %s again at the version it has (%s), not at %s"
                               % (name, old["version"] if old else "none", version))
    rows[name] = {"version": version, "changed": _today(), "puts": {}}
    save(root, rows)
    was = " (was %s)" % old["version"] if old else ""
    return "%s is at %s%s: the file is %s" % (name, version, was, file_name(name, version, ".EXT"))


def bump(root: Path, name: str, major: bool = False) -> str:
    rows = load(root)
    if name not in rows:
        raise DeliverableError("%s is no deliverable of this project yet: awb deliverable set %s VERSION"
                               % (name if valid_name(name) else "the name", name if valid_name(name) else "NAME"))
    new = bumped(rows[name]["version"], major)
    old = rows[name]["version"]
    rows[name] = {"version": new, "changed": _today(), "puts": {}}
    save(root, rows)
    return "%s raised from %s to %s: the file is %s and the version line of the document says %s" % (
        name, old, new, file_name(name, new, ".EXT"), new)


def list_lines(root: Path) -> list[str]:
    rows = load(root)
    return ["%s %s  %s  changed %s" % (n, r["version"], file_name(n, r["version"], ".EXT"), r["changed"])
            for n, r in sorted(rows.items())]


# --------------------------------------------------------------------------- the put of awb xchg

def check_put(root: Path, name: str, path: Path) -> dict | None:
    """What `awb xchg put` does with the file `path` going out as `name`: None when `name` is no NAME-VERSION.EXT
    of the scheme and no registered NAME (the put keeps its old behaviour), else {"name", "version", "ext", "hash",
    "new"} and the put replaces the object of the same name. Raises DeliverableError when the version is not the
    registered one or the content changed since the put at that version."""
    parts = split_file(name)
    rows = load(root)
    if parts is None:
        stem, ext = os.path.splitext(name or "")
        if stem in rows:
            v = rows[stem]["version"]
            raise DeliverableError("%s is a deliverable at version %s: put it as %s" % (stem, v,
                                                                                       file_name(stem, v, ext)))
        return None
    dname, version, ext = parts
    digest = content_hash(path)
    row = rows.get(dname)
    if row is None:
        return {"name": dname, "version": version, "ext": ext, "hash": digest, "new": True}
    if row["version"] != version:
        raise DeliverableError(
            "%s is at version %s in %s, the file says %s: put it as %s or record the new version first "
            "(awb deliverable bump %s or awb deliverable set %s %s when he chose it)"
            % (dname, row["version"], FILE, version, file_name(dname, row["version"], ext), dname, dname, version))
    known = row["puts"].get(ext)
    if known is not None and known != digest:
        raise DeliverableError(
            "%s changed since its put at version %s: raise the version first (awb deliverable bump %s gives %s), "
            "put it as %s and write the new version into the version line of the document; on his word to keep "
            "%s: awb deliverable set %s %s --again --owner-word \"...\""
            % (file_name(dname, version, ext), version, dname, bumped(version), file_name(dname, bumped(version),
                                                                                         ext),
               version, dname, version))
    return {"name": dname, "version": version, "ext": ext, "hash": digest, "new": False}


def record_put(root: Path, put: dict) -> None:
    """The hash of a file put at its version; a first put of an unregistered NAME-VERSION.EXT registers it."""
    rows = load(root)
    row = rows.get(put["name"])
    if row is None or row["version"] != put["version"]:
        row = {"version": put["version"], "changed": _today(), "puts": {}}
    row["puts"][put["ext"]] = put["hash"]
    rows[put["name"]] = row
    save(root, rows)


# --------------------------------------------------------------------------- command line

def _root() -> Path:
    from awb import config

    root = config.scope_root(Path(os.path.abspath(Path.cwd())))
    if root is None:
        raise DeliverableError("not inside a project (no SCOPE.md)")
    return root


def main(argv: list[str] | None = None) -> int:
    from awb.cli import SafeParser

    ap = SafeParser(prog="awb deliverable",
                    description="The names and versions of this project's deliverables (DELIVERABLES.md): the file "
                                "is NAME-VERSION.EXT.")
    sub = ap.add_subparsers(dest="command")
    sub.add_parser("list", help="every deliverable: name, version, file name, last change")
    st = sub.add_parser("set", help="record NAME at VERSION (his own name and version win)")
    st.add_argument("name", help="lowercase words joined by hyphens, without the version (lz-guide-de)")
    st.add_argument("version", help="MAJOR.MINOR (1.3)")
    st.add_argument("--again", action="store_true",
                    help="put a changed file once more at the same version, on his word: the next awb xchg put "
                         "replaces the earlier object")
    st.add_argument("--owner-word", default=None, help="his word for --again, quoted with its date")
    bp = sub.add_parser("bump", help="raise the version of NAME before a changed file goes out")
    bp.add_argument("name")
    step = bp.add_mutually_exclusive_group()
    step.add_argument("--minor", action="store_true", help="1.3 to 1.4 (the default)")
    step.add_argument("--major", action="store_true", help="1.3 to 2.0")
    try:
        args = ap.parse_args(argv)
    except SystemExit as exc:
        return 0 if exc.code == 0 else 2
    if not args.command:
        ap.print_help()
        return 2
    try:
        root = _root()
        if args.command == "list":
            for line in list_lines(root) or ["no deliverable recorded yet (%s)" % FILE]:
                print(line)
        elif args.command == "set":
            if args.again and not (args.owner_word or "").strip():
                raise DeliverableError("--again needs his word: --owner-word \"...\"")
            print(set_version(root, args.name, args.version, args.owner_word if args.again else None))
        else:
            print(bump(root, args.name, major=args.major))
        return 0
    except DeliverableError as err:
        print("awb deliverable: %s" % err, file=sys.stderr)
        return 1
    except OSError:
        print("awb deliverable: %s cannot be written" % FILE, file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
