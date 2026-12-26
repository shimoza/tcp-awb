"""The names of the resources that exist or existed on the tenants (F1 of the leak analysis of 2026-12-22).

A real server name reached the public facts because a fact quoted it as its example and no register knew it. This
module needs no register: it keeps every name the lab client saw and finds one of them in a text.

    awb lab names collect [CODE ...]      the names of the lab run logs and of RESOURCES.md that are there already

The set lies in `<shared>/tenants/resource-names.jsonl`, one JSON object per line: name, tenant (the alias), project
(the code) and first (the day it was seen first). The lab client adds the names of each call it logs (`note_call`) and of
the end of a run (`note`); `collect` reads the older logs once. Rows are only added.

What is no resource name is left out: an answer of a catalogue of the platform (CATALOGUES: flavors, public images,
roles, policy definitions), and what rules/platform-names.txt lists. A single plain word of the word lists (`server`)
is left out too, since a fact cannot do without it.

`Names.count(text)` counts the places. A name matches as a whole, in any case, with `-`, `_` and `.` read alike. A
name with a part no word list knows (an abbreviation, a brand) is also found inside a longer token and written with
blanks; a name of known words only counts as its own token, because `deny all` is prose.

Who asks: `kb add` and `amend` for a fact of the scope tcp, the exit of the facts (`kb.exit_screen`), the changelog of
the dataset and the check of the Status: and Next: lines of STATE.md. Every message names the kind and the field and
never the value. No list yet reads as an empty set, and the dataset build says so; a list that cannot be read is
LabNamesError, and the callers fail closed. The dataset build of the owner keeps a copy of the rows in the vault
folder (`load_kept`): a list that lost names since the last build stops the build once and gets them back.
Standard library only.
"""
from __future__ import annotations

import argparse
import datetime
import fcntl
import fnmatch
import functools
import json
import os
import re
import stat
import sys
import unicodedata
from pathlib import Path
from typing import Iterable, Iterator

from awb import codes, config, rulesdir

FILE = Path("tenants") / "resource-names.jsonl"
PLATFORM_FILE = rulesdir.RULES_DIR / "platform-names.txt"
SHAPE = "write its shape (`NAME-WITH-HYPHENS`, `ecs-example`)"
"""What a refusal tells the session to write in place of the name."""
MIN_LENGTH, MAX_LENGTH = 4, 128
MAX_BYTES = 64 * 1024 * 1024
WORD_LISTS = ("common-words.txt", "known-words.txt", "known-words-de.txt", "tech-terms.txt", "stop-words.txt",
              "talk-words.txt")

NAME_KEYS = ("name", "bucket", "hostname", "server_name", "cluster_name", "key_name", "key_alias")
CATALOGUES = frozenset("""
    flavors resize_flavors cloudimages images roles policy-definitions available-zones availability-zones
    os-availability-zone types instance-types system-security-policies datastores storage-type addontemplates tokens
    metrics traces versions services endpoints catalog regions domains permissions quotas os-quota-sets limits
    extensions specifications engine products tags outputs
""".split())
"""A GET whose path holds one of these lists what the platform offers, not what a tenant made. A private image in a
list of images still counts."""
SETTING_LISTS = frozenset(("configuration_parameters",))
"""A list of an answer whose rows are the settings of an engine (`clr enabled`) and no resources."""

_PART_RE = re.compile(r"[^\W_]+")
_HEAD_RE = re.compile(r"^## \S+ (GET|POST|PUT|PATCH|DELETE|HEAD) (\S+) (\S+)")
_OPENED_RE = re.compile(r"^# lab run \S+ of \S+ on (\S+), opened (\d{4}-\d{2}-\d{2})")
_END_ROW_RE = re.compile(r"^(?:removed|changed) [^:]* ([^\s:]+): ")
_XML_NAME_RE = re.compile(r"<Name>([^<]{1,128})</Name>")
_CELL_RE = re.compile(r"(?<![\w./:<-])[A-Za-z][A-Za-z0-9]*(?:[-_][A-Za-z0-9]+)+(?![\w/:>-])")


class LabNamesError(Exception):
    """The names cannot be read or the rules file is not understood. The message never carries a name."""


# --------------------------------------------------------------------------- what is no resource name


@functools.lru_cache(maxsize=4)
def _platform(path: str, stamp: tuple[int, int]) -> tuple[frozenset[str], tuple[re.Pattern, ...]]:
    parts: set[str] = set()
    rules: list[re.Pattern] = []
    for n, line in enumerate(Path(path).read_text(encoding="utf-8").splitlines(), start=1):
        line = line.strip()
        if not line or line.startswith("#"):
            continue
        kind, _, value = line.partition(" ")
        value = value.strip()
        try:
            if kind == "part" and value:
                parts.add(value.casefold())
            elif kind == "name" and value:
                rules.append(re.compile(fnmatch.translate(value), re.I))
            elif kind == "regex" and value:
                rules.append(re.compile(r"(?:%s)\Z" % value, re.I))
            else:
                raise ValueError
        except (ValueError, re.error):
            raise LabNamesError("line %d of rules/%s is no name, regex or part line" % (n, Path(path).name)) from None
    if not rules:
        raise LabNamesError("rules/%s names nothing" % Path(path).name)
    return frozenset(parts), tuple(rules)


def platform_rules(path: Path | None = None) -> tuple[frozenset[str], tuple[re.Pattern, ...]]:
    """(known parts, patterns of names that are no resource name) of rules/platform-names.txt."""
    f = Path(path) if path is not None else PLATFORM_FILE
    try:
        st = f.stat()
        return _platform(str(f), (st.st_mtime_ns, st.st_size))
    except (OSError, UnicodeDecodeError):
        raise LabNamesError("rules/%s cannot be read" % f.name) from None


@functools.lru_cache(maxsize=1)
def _list_words() -> frozenset[str]:
    out: set[str] = set()
    for name in WORD_LISTS + ("services.tsv",):
        try:
            text = (rulesdir.RULES_DIR / name).read_text(encoding="utf-8")
        except OSError:
            raise LabNamesError("rules/%s cannot be read" % name) from None
        for line in text.splitlines():
            if line.startswith("#"):
                continue
            words = line if name == "services.tsv" else line.split("\t")[0]
            out.update(w.casefold() for w in _PART_RE.findall(words))
    return frozenset(out)


def _known(part: str) -> bool:
    return part in _list_words() or part in platform_rules()[0]


def parts_of(name: str) -> tuple[str, ...]:
    return tuple(_PART_RE.findall(unicodedata.normalize("NFKC", name).casefold()))


_STEM_RE = re.compile(r"([^\W\d_]+)\d+")
_DASHES = dict.fromkeys(map(ord, "\u2010\u2011\u2012\u2013\u2014\u2015\u2212"), "-")
STEM_MIN = 4
"""A letter stem this long that no word list knows is found in front of any number (the host beside a recorded one)."""
SERIES_MIN = 5
"""An unknown part this long makes the first parts of its name, up to itself, a series of names."""


def _stem(part: str) -> str:
    """The unknown letters in front of the digits of a part of letters and digits, "" when there are none."""
    m = _STEM_RE.fullmatch(part)
    return m.group(1) if m and len(m.group(1)) >= 3 and not _known(m.group(1)) else ""


def _unknown_part(parts: Iterable[str]) -> bool:
    return any((p.isalpha() and len(p) >= 2 and not _known(p)) or _stem(p) for p in parts)


def _numberless(part: str) -> str:
    return part.rstrip("0123456789")


def is_resource_name(name) -> bool:
    """False for what the platform names itself (rules/platform-names.txt), an id, a code and a plain word."""
    if not isinstance(name, str):
        return False
    name = name.strip()
    parts = parts_of(name)
    if not MIN_LENGTH <= len(name) <= MAX_LENGTH or not parts or not re.search(r"[^\W\d_]{2}", name):
        return False
    if any(rx.match(name) for rx in platform_rules()[1]):
        return False
    return len(parts) > 1 or not _known(parts[0])


# --------------------------------------------------------------------------- the set and the search


class Names:
    """A set of resource names to look for in a text."""

    def __init__(self, names: Iterable[str]):
        self._by_parts: dict[tuple[str, ...], bool] = {}
        for name in names:
            if is_resource_name(name):
                parts = parts_of(name)
                self._by_parts[parts] = _unknown_part(parts)
        self._lengths = sorted({len(p) for p in self._by_parts}, reverse=True)
        # the other ways to write a name that holds a part no word list knows (counted on the knowledge base first,
        # security review of 2026-12-22, I6): its parts written together, the same name with another number at its
        # end, a host beside a recorded one and the first parts of a name up to a long unknown part
        self._glued: set[str] = set()
        self._stems: set[str] = set()
        self._numbered: dict[tuple[tuple[str, ...], str], set[str]] = {}
        self._series: set[tuple[str, ...]] = set()
        for parts, wide in self._by_parts.items():
            if not wide:
                continue
            for part in parts:
                stem = part if part.isalpha() and not _known(part) else _stem(part)
                if len(stem) >= STEM_MIN:
                    self._stems.add(stem)
            if len(parts) < 2:
                continue
            self._glued.add("".join(parts))
            self._numbered.setdefault((parts[:-1], _numberless(parts[-1])), set()).add(parts[-1])
            for i, part in enumerate(parts[:-1]):
                if part.isalpha() and not _known(part):
                    if len(part) >= SERIES_MIN:
                        self._series.add(parts[:max(2, i + 1)])
                    break
        self._series_lengths = sorted({len(p) for p in self._series}, reverse=True)

    def __len__(self) -> int:
        return len(self._by_parts)

    def count(self, text: str) -> int:
        """The places of `text` that hold one of the names or another way to write one."""
        if not self._by_parts or not text:
            return 0
        text = "".join(c for c in unicodedata.normalize("NFKC", text) if unicodedata.category(c) != "Cf")
        text = text.translate(_DASHES)
        found = [(m.start(), m.end(), m.group().casefold()) for m in _PART_RE.finditer(text)]
        n = i = 0
        while i < len(found):
            size = self._whole(text, found, i) or self._variant(text, found, i)
            n += 1 if size else 0
            i += size or 1
        return n

    def _whole(self, text: str, found: list, i: int) -> int:
        for size in self._lengths:
            run = found[i:i + size]
            if len(run) < size:
                continue
            wide = self._by_parts.get(tuple(w for _, _, w in run))
            if wide is not None and self._stands(text, run, wide):
                return size
        return 0

    def _variant(self, text: str, found: list, i: int) -> int:
        """The number of parts from `i` on that are a recorded name written another way, 0 when they are none."""
        word = found[i][2]
        m = _STEM_RE.fullmatch(word)
        if word in self._glued or (m and (m.group(1) in self._stems or m.group(1) in self._glued)):
            return 1
        for size in self._lengths:
            run = found[i:i + size]
            if size < 2 or len(run) < size:
                continue
            words = tuple(w for _, _, w in run)
            last = self._numbered.get((words[:-1], _numberless(words[-1])))
            # the same name with another number at its end, or with or without one
            if last and words[-1] not in last and (words[-1][-1:].isdigit() or any(w[-1:].isdigit() for w in last)) \
                    and self._stands(text, run, True):
                return size
        for size in self._series_lengths:
            run = found[i:i + size]
            if len(run) == size and tuple(w for _, _, w in run) in self._series and self._stands(text, run, True):
                return size
        return 0

    @staticmethod
    def _stands(text: str, run: list, wide: bool) -> bool:
        gaps = [text[a[1]:b[0]] for a, b in zip(run, run[1:])]
        joined = r"[-_.\s]{1,3}" if wide else r"[-_.]"
        if any(not re.fullmatch(joined, g) for g in gaps):
            return False
        if wide:
            return True
        return not (re.search(r"[\w][-_.]$|[-_]$", text[max(0, run[0][0] - 2):run[0][0]])
                    or re.match(r"[-_]|\.\w", text[run[-1][1]:run[-1][1] + 2]))


def path_of(p: config.Paths | None = None) -> Path:
    return (p or config.paths()).shared / FILE


def _read(path: Path) -> list[dict]:
    try:
        fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
    except FileNotFoundError:
        return []
    except OSError:
        raise LabNamesError("the list of resource names cannot be read") from None
    with os.fdopen(fd, "rb") as stream:
        st = os.fstat(stream.fileno())
        if not stat.S_ISREG(st.st_mode) or st.st_size > MAX_BYTES:
            raise LabNamesError("the list of resource names is no plain file or too large")
        return _rows(stream.read())


def _rows(data: bytes) -> list[dict]:
    rows = []
    for line in data.decode("utf-8", "replace").splitlines():
        try:
            row = json.loads(line)
        except (ValueError, RecursionError):
            continue                       # a line cut by a crash: the next collect adds the name again
        if isinstance(row, dict) and isinstance(row.get("name"), str):
            rows.append(row)
    return rows


@functools.lru_cache(maxsize=4)
def _names(path: str, stamp: tuple[int, int, int], rules: tuple[int, int]) -> Names:
    return Names(r["name"] for r in _read(Path(path)))


def load(p: config.Paths | None = None) -> Names:
    """The names recorded so far; an empty set before the first one. LabNamesError when they cannot be read."""
    path = path_of(p)
    try:
        st = os.lstat(path)
    except FileNotFoundError:
        return Names(())
    except OSError:
        raise LabNamesError("the list of resource names cannot be read") from None
    try:
        rules = PLATFORM_FILE.stat()
    except OSError:
        raise LabNamesError("rules/%s cannot be read" % PLATFORM_FILE.name) from None
    return _names(str(path), (st.st_ino, st.st_mtime_ns, st.st_size), (rules.st_mtime_ns, rules.st_size))


KEPT = "resource-names.kept.jsonl"
"""The owner's copy of the rows, beside the register in the vault folder (600), written by `load_kept`."""


def _owner_side(p: config.Paths) -> bool:
    return not config.is_work_user() and Path(p.vault).is_dir()


def load_kept(p: config.Paths | None = None) -> Names:
    """The names for an exit the owner runs (the dataset build). The list lies in the shared folder, where every
    session reads and adds, so the owner's side keeps a copy of the rows it has seen. Rows are only added: a
    list that is gone or holds fewer names than the copy did not run its check, it lost its input. The missing
    rows are put back and LabNamesError says how many, so the build stops once and the next one runs on the whole
    list. On the work side, where there is no copy to keep, this is `load`."""
    p = p or config.paths()
    if not _owner_side(p):
        return load(p)
    kept_path = Path(p.vault) / KEPT
    try:
        rows, kept = _read(path_of(p)), _read(kept_path)
    except OSError:
        raise LabNamesError("the list of resource names or the owner's copy of it cannot be read") from None
    have = {parts_of(r["name"]) for r in rows}
    lost = [r for r in kept if is_resource_name(r["name"]) and parts_of(r["name"]) not in have]
    if lost:
        try:
            add([(r["name"], str(r.get("tenant") or ""), str(r.get("project") or ""), str(r.get("first") or ""))
                 for r in lost], p)
        except OSError:
            raise LabNamesError("the list of resource names lost %d name(s) since the last build and could not be "
                                "put back from the owner's copy" % len(lost)) from None
        raise LabNamesError("the list of resource names lost %d name(s) since the last build; they were put back "
                            "from the owner's copy, run the build again" % len(lost))
    if rows == kept:
        return Names(r["name"] for r in rows)       # nothing new: the copy stays as it is
    try:
        fd = os.open(kept_path.with_name(".%s.tmp" % KEPT), os.O_WRONLY | os.O_CREAT | os.O_TRUNC | os.O_NOFOLLOW
                     | os.O_CLOEXEC, 0o600)
        with os.fdopen(fd, "w", encoding="utf-8") as out:
            for r in rows:
                out.write(json.dumps({k: r.get(k) for k in ("name", "tenant", "project", "first")},
                                     ensure_ascii=False) + "\n")
        os.replace(kept_path.with_name(".%s.tmp" % KEPT), kept_path)
    except OSError:
        raise LabNamesError("the owner's copy of the list of resource names cannot be written") from None
    return Names(r["name"] for r in rows)


def problems(fields: Iterable[tuple[str, str]], names: Names, hint: str = SHAPE) -> list[str]:
    """One message per (label, text) that holds a name: the field, the kind and the number of places, never the
    name."""
    out = []
    for label, text in fields:
        n = names.count(text or "")
        if n:
            out.append("%s holds the name of a resource of a tenant (%d place%s); %s"
                       % (label, n, "" if n == 1 else "s", hint))
    return out


# --------------------------------------------------------------------------- what a call names


def _own(value, out: set[str]) -> None:
    if isinstance(value, dict):
        out.update(value[k] for k in NAME_KEYS if isinstance(value.get(k), str))


def _body_names(value) -> set[str]:
    """The names of the resource or the resources a body is about: its own, those of the object or the list it wraps
    and the `metadata` of a Kubernetes object. A deeper object (the flavor of a server, a container) is not read."""
    out: set[str] = set()
    _own(value, out)
    for inner in [v for k, v in value.items() if k not in SETTING_LISTS] if isinstance(value, dict) else [value]:
        for x in inner if isinstance(inner, list) else [inner]:
            _own(x, out)
            if isinstance(x, dict):
                _own(x.get("metadata"), out)
    return out


def _private_images(value) -> set[str]:
    rows = value.get("images") if isinstance(value, dict) else None
    out: set[str] = set()
    for x in rows if isinstance(rows, list) else []:
        if isinstance(x, dict) and "private" in (x.get("__imagetype"), x.get("visibility")):
            _own(x, out)
    return out


def call_names(method: str, service: str, path: str, body=None, answer=None) -> set[str]:
    """The resource names one call shows: in its request, in its answer and the bucket of an OBS path."""
    out = _body_names(body) if isinstance(body, (dict, list)) else set()
    parts = [x for x in str(path).split("?")[0].split("/") if x]
    if service == "obs":
        if parts:
            out.add(parts[0])
        elif isinstance(answer, str):
            out.update(_XML_NAME_RE.findall(answer))
    elif isinstance(answer, (dict, list)):
        inside_cluster = parts[:1] in (["api"], ["apis"]) and "projects" not in parts
        if method == "GET" and not inside_cluster and CATALOGUES.intersection(parts[1:]):
            out |= _private_images(answer)
        elif not (inside_cluster and "kube-system" in parts):
            out |= _body_names(answer)
    return {n.strip() for n in out if is_resource_name(n)}


# --------------------------------------------------------------------------- writing


def add(rows: Iterable[tuple[str, str, str, str]], p: config.Paths | None = None) -> int:
    """Append the (name, tenant, project, day) rows whose name is new. Returns how many were added."""
    want: dict[tuple[str, ...], tuple[str, str, str, str]] = {}
    for row in rows:
        if is_resource_name(row[0]):
            want.setdefault(parts_of(row[0]), row)
    path = path_of(p)
    if not want or not path.parent.parent.is_dir():
        return 0
    path.parent.mkdir(exist_ok=True)
    fd = os.open(path, os.O_RDWR | os.O_CREAT | os.O_APPEND | os.O_NOFOLLOW | os.O_NONBLOCK | os.O_CLOEXEC, 0o660)
    with os.fdopen(fd, "r+b", buffering=0) as stream:
        fcntl.flock(fd, fcntl.LOCK_EX)
        st = os.fstat(fd)
        if not stat.S_ISREG(st.st_mode) or st.st_size > MAX_BYTES:
            raise LabNamesError("the list of resource names is no plain file or too large")
        if st.st_uid == os.geteuid() and stat.S_IMODE(st.st_mode) != 0o660:
            os.fchmod(fd, 0o660)              # the owner's build and the sessions both read and add
        data = os.pread(fd, st.st_size, 0)
        known = {parts_of(r["name"]) for r in _rows(data)}
        new = [row for key, row in want.items() if key not in known]
        if new:
            text = "".join(json.dumps(dict(zip(("name", "tenant", "project", "first"), row)), ensure_ascii=False)
                           + "\n" for row in new)
            stream.write((b"" if not data or data.endswith(b"\n") else b"\n") + text.encode("utf-8"))
    return len(new)


def note(names: Iterable[str], tenant: str, project: str, p: config.Paths | None = None) -> None:
    """Record names a lab run showed. Never fails the call that showed them."""
    try:
        day = datetime.datetime.now(datetime.timezone.utc).date().isoformat()
        add([(n, tenant, project, day) for n in names if isinstance(n, str)], p)
    except (OSError, ValueError, LabNamesError):
        pass


def note_call(tenant: str, project: str, method: str, service: str, path: str, body=None, answer=None) -> None:
    """Record the names of one logged call. Never fails the call."""
    try:
        note(call_names(method.upper(), service, path, body, answer), tenant, project)
    except (LabNamesError, RecursionError):
        pass


# --------------------------------------------------------------------------- the older logs


def _json(lines: list[str]):
    text = "\n".join(lines).strip()
    if text[:1] not in ("{", "["):
        return text
    try:
        return json.loads(text)
    except (ValueError, RecursionError):
        return None


def log_names(lines: Iterable[str]) -> Iterator[tuple[str, str, str]]:
    """(name, tenant, day) of a lab run log, read line by line."""
    tenant, day = "-", ""
    call: tuple[str, str, str] | None = None
    blocks: dict[str, list[str]] = {}
    block: list[str] | None = None

    def done():
        if call is None:
            return set()
        return call_names(*call, _json(blocks.get("request body:", [])), _json(blocks.get("answer body:", [])))

    for line in lines:
        line = line.rstrip("\n")
        if line.startswith(("## ", "# lab run ")):
            yield from ((n, tenant, day) for n in done())
            call, blocks, block = None, {}, None
            m = _OPENED_RE.match(line)
            if m:
                tenant, day = m.group(1), m.group(2)
            m = _HEAD_RE.match(line)
            if m:
                call = m.groups()
        elif line in ("request body:", "answer body:"):
            block = blocks.setdefault(line, [])
        elif block is not None and not re.match(r"[A-Za-z]", line):
            block.append(line)
        else:
            block = None
            m = _END_ROW_RE.match(line)
            if m and is_resource_name(m.group(1)):
                yield m.group(1), tenant, day
    yield from ((n, tenant, day) for n in done())


def table_names(text: str) -> Iterator[str]:
    """The names in the id and type cells of RESOURCES.md. The cells hold prose too (`first-boot script`), so a token
    counts only with a part no word list knows."""
    for line in text.splitlines():
        cells = [c.strip().strip("`") for c in line.strip().strip("|").split("|")] if line.startswith("|") else []
        if len(cells) < 6 or cells[0] == "handle" or set(cells[0]) <= set("-: "):
            continue
        for token in _CELL_RE.findall(" ".join(cells[1:3])):
            if token != cells[0] and is_resource_name(token) and _unknown_part(parts_of(token)):
                yield token


def collect_project(root: Path) -> list[tuple[str, str, str, str]]:
    """The (name, tenant, project, day) rows of one project folder: its run logs and RESOURCES.md."""
    from awb import lablogscan

    rows: list[tuple[str, str, str, str]] = []
    folder = root / lablogscan.LOG_FOLDER
    if folder.is_dir() and not folder.is_symlink():
        for path in lablogscan._files(folder):
            if path.suffix == ".log":
                with open(path, encoding="utf-8", errors="replace") as stream:
                    rows += [(n, tenant, root.name, day) for n, tenant, day in log_names(stream)]
    table = root / "RESOURCES.md"
    if table.is_file() and not table.is_symlink():
        day = datetime.date.fromtimestamp(table.stat().st_mtime).isoformat()
        rows += [(n, "-", root.name, day) for n in table_names(table.read_text(encoding="utf-8", errors="replace"))]
    return rows


def main(argv: list[str] | None = None, prog: str = "awb lab names collect") -> int:
    from awb import lablogscan

    ap = argparse.ArgumentParser(prog=prog, description=(
        "the names of the resources in the lab run logs (notes/lab-runs, full/ too) and in RESOURCES.md of the "
        "projects, added to the list that awb kb add, the exit of the facts and the check of STATE.md read; run it "
        "once as the work user, the lab client adds every later name by itself. It prints counts, never a name"))
    ap.add_argument("projects", nargs="*", metavar="CODE", help="default: every tcp-* folder of the projects root")
    try:
        args = ap.parse_args(sys.argv[1:] if argv is None else list(argv))
    except SystemExit as exc:
        return exc.code if isinstance(exc.code, int) else 2
    failed = added = 0
    try:
        for root in lablogscan._roots(args.projects):
            try:
                if not root.is_dir():
                    raise FileNotFoundError
                n = add(sorted(collect_project(root), key=lambda r: r[3]))
            except OSError as err:
                failed += 1
                print("%s: not read (%s)" % (root.name, type(err).__name__), file=sys.stderr)
                continue
            added += n
            print("%s: %d new name(s)" % (root.name, n))
        print("total: %d new name(s), %d in the list" % (added, len(load())))
    except (ValueError, LabNamesError) as err:
        print("%s: %s" % (prog, err), file=sys.stderr)
        return 2
    return 1 if failed else 0
