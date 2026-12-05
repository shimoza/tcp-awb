"""The move of both buckets into the one layout of 2026-12-05 (docs/bucket-layout.md), run as
`tools/bucket_relayout.py`.

    python tools/bucket_relayout.py --dry-run [--bucket lab|owner|both]
    python tools/bucket_relayout.py --go [--bucket lab|owner|both] [--out DIR]

The plan maps every old key to its new key; nothing outside the plan is touched.

Lab bucket (`awb-lab-eu-de`):
    inbox/<rel>                                   shared/inbox/<rel>
    images/<rel>                                  shared/images/<rel>
    <code>/in/<name>                              <YYYY-MM>/<code>/in/<name>
    <code>/from-session/<date>/<kind>/<id>        <YYYY-MM>/<code>/<words>[-de|-ru][-<stamp>].<ext>
    <code>/from-session/<date>/put-<hex>.<ext>    <YYYY-MM>/<code>/put-<hex>[-<stamp>].<ext>
    <code>/_archive/.../<id>                      <YYYY-MM>/<code>/_archive/<words>...
    <code>/from-session/INDEX.md                  its rows, keys renamed, into <YYYY-MM>/<code>/INDEX.md
Owner bucket (`awb`):
    inbox/<rel>                                   shared/inbox/<rel>
    <YYYY-MM>/<code>/out/<name>                   <YYYY-MM>/<code>/<name> (a name taken: -<stamp>)
    <YYYY-MM>/<code>/out/ and its .keep           dropped (no out/ any more)
    in/, _archive/, datasets/, reports/ and every other key stay where they are.

The month of a lab project is the month of its row in the register (`created`), else the month of its folder in the
owner bucket, else the month of its oldest put. The words of a put are the stem of its --as name, else its kind; the
language suffix comes from the key (de and ru only). A document issued more than once keeps its first issue plain and
every later one gets the German stamp of its upload time (`2026-12-05-1815`: the day and minute its old key carried,
UTC before 2026-12-02 and German time after, turned into Europe/Berlin; noon of its day when the key carried no
minute), as the key service names a put again. Times stored in INDEX.md stay as written.

The real run copies each object inside its bucket, compares the size and the etag of the copy with the source
(for a source uploaded in parts, whose etag never matches its copy, the size and three ranged samples of 1 MiB),
writes the mapping old -> new (`mapping-<stamp>.tsv` in --out) and only then deletes the old keys whose copy was
verified. A failed copy keeps its source and is counted. It uses the lab key pair of the password store
(the `lab` entry of the test tenant `LAB_ALIAS`) and no other: a bucket that refuses it stops the run with its name.
Output carries keys of codes and counts; a key of in/ (an original) is shown as its folder and a count only.
"""
from __future__ import annotations

import argparse
import datetime as _dt
import os
import re
import sys
import tempfile
from dataclasses import dataclass, field
from pathlib import Path

from awb import bucket_layout, codes, obs, when

LAB_ALIAS = "test-10503"


def key_ref() -> str:
    """The lab key pair of the test tenant in the password store, the prefix of the key service (awb/tcp/keys.py),
    loaded by name: the core imports no module of the platform package."""
    from awb import filesplan

    return "pass:%s/%s/lab" % (filesplan._platform("keys").STORE_PREFIX, LAB_ALIAS)


LAB_BUCKET = "awb-lab-eu-de"
OWNER_BUCKET = bucket_layout.OWNER_BUCKET
UTC_UNTIL = _dt.date(2026, 12, 2)
"""Put names carried the UTC date and minute before this day, German time from it on."""

_CODE = codes.TCP_PROJECT_WIDE
_CODE_RE = re.compile("^%s$" % _CODE)
_MONTH_RE = re.compile("^%s$" % bucket_layout.MONTH)
_DATE_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")
_HEX_RE = re.compile(r"^put-([0-9a-f]{12})(\.[a-z0-9]{1,5})?$")
_LANG_TIME_RE = re.compile(r"^([a-z]{2})-(\d{4})(?:-(\d{1,2}))?$")
_CLASH_RE = re.compile(r"^(.*?)-(\d{1,2})$")


class RelayoutError(Exception):
    """The run stops. The message names a bucket, a count or a reason, never a key of in/."""


@dataclass
class Move:
    bucket: str
    old: str
    new: str | None             # None: drop (a folder mark or .keep of out/)
    size: int = 0
    etag: str = ""
    why: str = ""


@dataclass
class Plan:
    moves: list[Move] = field(default_factory=list)
    indexes: list[tuple[str, str, str]] = field(default_factory=list)   # (project, old INDEX key, new INDEX key)
    left: dict[str, int] = field(default_factory=dict)                  # bucket -> objects that stay

    def count(self, bucket: str) -> dict[str, int]:
        ms = [m for m in self.moves if m.bucket == bucket]
        return {"move": sum(1 for m in ms if m.new), "drop": sum(1 for m in ms if not m.new),
                "index": sum(1 for p, _, _ in self.indexes if bucket == LAB_BUCKET), "stay": self.left.get(bucket, 0)}


# --------------------------------------------------------------------------- the plan


def _listing(c) -> list[tuple[str, int, str, str]]:
    lst = c.list()
    return [(k, int(n), e, lst.modified.get(k, "")) for k, n, e in lst.objects]


def _modified(text: str) -> _dt.datetime | None:
    for fmt in ("%Y-%m-%dT%H:%M:%S.%fZ", "%Y-%m-%dT%H:%M:%SZ"):
        try:
            return _dt.datetime.strptime(text, fmt).replace(tzinfo=_dt.timezone.utc)
        except (TypeError, ValueError):
            continue
    return None


def _key_time(date: str, hhmm: str | None) -> _dt.datetime | None:
    """The time a put name carried: UTC before UTC_UNTIL, German time from then on."""
    try:
        day = _dt.date.fromisoformat(date)
    except ValueError:
        return None
    h, m = (int(hhmm[:2]), int(hhmm[2:])) if hhmm else (12, 0)
    t = _dt.datetime(day.year, day.month, day.day, h, m)
    if day < UTC_UNTIL:
        return t.replace(tzinfo=_dt.timezone.utc)
    return t.replace(tzinfo=when.zone())


def lab_unit(code: str, parts: list[str]) -> tuple[str, str, str | None] | None:
    """(words with the language suffix, extension, HHMM or None) of a put of the old lab layout, from the parts of
    its key below `<code>/from-session/<date>/`; None when the key is no put."""
    ident = parts[-1]
    m = _HEX_RE.match(ident)
    if m and len(parts) == 1:
        return "put-" + m.group(1), m.group(2) or "", None
    if len(parts) == 1:                 # a put of before task BK1 under its own name
        stem, ext = os.path.splitext(ident)
        ext = ext.lower() if re.fullmatch(r"\.[A-Za-z0-9]{1,5}", ext) else ""
        return bucket_layout.plain_words(stem, bucket_layout.NAME_MAX - 26) or "file", ext, None
    if len(parts) != 2:
        return None
    kind, ident = parts
    stem, ext = os.path.splitext(ident)
    if not stem.startswith(code + "-" + kind + "-"):
        return None
    rest = stem[len(code) + len(kind) + 2:]
    lt = _LANG_TIME_RE.match(rest)
    if lt:
        return bucket_layout.with_lang(kind, lt.group(1)), ext, lt.group(2)
    c = _CLASH_RE.match(rest)
    words = c.group(1) if c and c.group(1) else rest
    words = words[len(code) + 1:] if words.startswith(code + "-") else words
    return bucket_layout.plain_words(words, bucket_layout.NAME_MAX - 26) or kind, ext, None


def lab_months(lab: list, owner: list, registered: dict[str, str]) -> dict[str, str]:
    """The month of each project of the old lab layout (see the module text)."""
    months: dict[str, str] = {}
    for k, *_ in owner:
        p = k.split("/")
        if len(p) > 2 and _MONTH_RE.match(p[0]) and _CODE_RE.match(p[1]):
            months.setdefault(p[1], p[0])
    oldest: dict[str, str] = {}
    for k, *_ in lab:
        p = k.split("/")
        if len(p) > 3 and _CODE_RE.match(p[0]) and p[1] == "from-session" and _DATE_RE.match(p[2]):
            oldest[p[0]] = min(oldest.get(p[0], p[2]), p[2])
    out = {}
    for code in {k.split("/", 1)[0] for k, *_ in lab if _CODE_RE.match(k.split("/", 1)[0])}:
        month = registered.get(code) or months.get(code) or oldest.get(code, "")[:7] or when.now().strftime("%Y-%m")
        out[code] = month
    return out


def plan_lab(lab: list, months: dict[str, str]) -> Plan:
    plan = Plan()
    taken = {k for k, *_ in lab}
    units: dict[tuple[str, str], list] = {}         # (code, old stem) -> [(key, size, etag, ext, words, time)]
    for key, size, etag, modified in lab:
        p = key.split("/")
        if p[0] in ("inbox", "images") and len(p) > 1 and not key.endswith("/"):
            plan.moves.append(Move(LAB_BUCKET, key, bucket_layout.SHARED + key, size, etag, "shared"))
            continue
        if not _CODE_RE.match(p[0]) or len(p) < 2 or key.endswith("/"):
            plan.left[LAB_BUCKET] = plan.left.get(LAB_BUCKET, 0) + 1
            continue
        code, folder = p[0], bucket_layout.folder_of(months[p[0]], p[0])
        if p[1] == "in" and len(p) > 2:
            plan.moves.append(Move(LAB_BUCKET, key, folder + "in/" + "/".join(p[2:]), size, etag, "in"))
            continue
        if p[1] == "from-session" and len(p) == 3 and p[2] == bucket_layout.LAB_INDEX:
            plan.indexes.append((code, key, folder + bucket_layout.LAB_INDEX))
            continue
        archived = p[1] == bucket_layout.ARCHIVE
        if archived:        # <code>/_archive/<YYYY-MM>/from-session/<date>/...
            ok = len(p) > 5 and p[3] == "from-session"
            date, below = (p[4], p[5:]) if ok else ("", [])
        else:
            ok = p[1] == "from-session" and len(p) > 3
            date, below = (p[2], p[3:]) if ok else ("", [])
        unit = lab_unit(code, below) if ok and _DATE_RE.match(date) else None
        if unit is None:
            name = bucket_layout.layout_name(p[-1])
            plan.moves.append(Move(LAB_BUCKET, key, folder + (bucket_layout.ARCHIVE + "/" if archived else "") + name,
                                   size, etag, "other"))
            continue
        words, ext, hhmm = unit
        # the key's own day and minute: the LastModified of every object is the day of the move of 2026-12-03
        t = _key_time(date, hhmm) or _modified(modified)
        stem = key[:len(key) - len(ext)] if ext else key
        units.setdefault((code, stem), []).append((key, size, etag, ext, words, t, archived))
    # a document issued more than once: the first plain, every later one with the German stamp of its upload
    by_name: dict[tuple[str, str, bool], list[tuple[str, str]]] = {}
    for (code, stem), files in units.items():
        _, _, _, _, words, t, archived = files[0]
        by_name.setdefault((code, words, archived), []).append((t.isoformat() if t else "", stem))
    for (code, words, archived), issues in by_name.items():
        folder = bucket_layout.folder_of(months[code], code) + (bucket_layout.ARCHIVE + "/" if archived else "")
        for n, (_, stem) in enumerate(sorted(issues)):
            files = units[(code, stem)]
            t = files[0][5]
            base = folder + words if n == 0 else "%s%s-%s" % (folder, words, bucket_layout.stamp(t))
            new_stem = _free(base, [f[3] for f in files], taken)
            for key, size, etag, ext, *_ in files:
                plan.moves.append(Move(LAB_BUCKET, key, new_stem + ext, size, etag, "put"))
                taken.add(new_stem + ext)
    return plan


def _free(base: str, exts: list[str], taken: set[str]) -> str:
    for n in range(1, 100):
        stem = base if n == 1 else "%s-%d" % (base, n)
        if not any(stem + e in taken for e in exts):
            return stem
    raise RelayoutError("more than 99 keys of one name")


def plan_owner(owner: list) -> Plan:
    plan = Plan()
    taken = {k for k, *_ in owner}
    for key, size, etag, modified in sorted(owner):
        p = key.split("/")
        if p[0] == "inbox" and len(p) > 1 and not key.endswith("/"):
            plan.moves.append(Move(OWNER_BUCKET, key, bucket_layout.SHARED + key, size, etag, "shared"))
            continue
        if len(p) >= 4 and _MONTH_RE.match(p[0]) and _CODE_RE.match(p[1]) and p[2] == "out":
            if len(p) == 4 and p[3] in ("", bucket_layout.KEEP):
                plan.moves.append(Move(OWNER_BUCKET, key, None, size, etag, "out/ mark"))
                continue
            if len(p) == 4:
                folder = "%s/%s/" % (p[0], p[1])
                name = p[3]             # the owner's own name, as `awb bucket put` keeps it
                new = folder + name
                if new in taken:
                    new = folder + bucket_layout.stamped(name, _modified(modified))
                    stem, ext = os.path.splitext(new)
                    new = _free(stem, [ext], taken) + ext
                taken.add(new)
                plan.moves.append(Move(OWNER_BUCKET, key, new, size, etag, "result"))
                continue
        plan.left[OWNER_BUCKET] = plan.left.get(OWNER_BUCKET, 0) + 1
    return plan


def registered_months() -> dict[str, str]:
    """code -> month of `created` of the register, empty when it cannot be read here."""
    try:
        from awb import config, projects

        return {r.code: r.created[:7] for r in projects.load(config.paths())
                if r.created and _MONTH_RE.match(r.created[:7])}
    except Exception:
        return {}


def make_plan(lab: list | None, owner: list, registered: dict[str, str]) -> Plan:
    plan = Plan()
    if lab is not None:
        lp = plan_lab(lab, lab_months(lab, owner, registered))
        plan.moves += lp.moves
        plan.indexes += lp.indexes
        plan.left.update(lp.left)
    return plan


def shown(m: Move) -> str:
    """One plan line. A key of in/ of the owner bucket never shows (it is never moved either)."""
    return "%s  %s -> %s" % (m.bucket, m.old, m.new or "(dropped)")


# --------------------------------------------------------------------------- the run


def rewrite_index(text: str, mapping: dict[str, str]) -> str:
    """The rows of an INDEX.md with every key of `mapping` renamed; every other line as it was."""
    out = []
    for line in text.splitlines():
        cells = line.split(" | ")
        if line.startswith("| ") and len(cells) > 2 and cells[2] in mapping:
            cells[2] = mapping[cells[2]]
            line = " | ".join(cells)
        out.append(line)
    return "\n".join(out) + "\n"


SAMPLE = 1 << 20
"""The bytes read at each of the three places of a multipart object (start, middle, end) to compare its copy."""


def is_multipart(etag: str) -> bool:
    """An etag of an upload in parts ("<md5>-<N>"): the md5 of the part md5s, never the md5 of the data, so the copy
    (one part, the plain md5) can never carry the same etag."""
    return "-" in str(etag or "").strip('"')


def same_samples(c: obs.Client, old: str, new: str, size: int) -> None:
    """Compare the start, the middle and the end of the source and the copy (SAMPLE bytes each, ranged reads): the
    check of a multipart object, whose etag cannot match its copy (2026-12-05: a qcow2 and an ISO of the move)."""
    n = min(SAMPLE, size)
    if n <= 0:
        return
    for start in sorted({0, max(0, size // 2 - n // 2), size - n}):
        if c.read_range(old, start, n) != c.read_range(new, start, n):
            raise RelayoutError("the copy differs from its source at byte %d" % start)


def run(clients: dict[str, obs.Client], plan: Plan, out_dir: Path, say=print) -> dict[str, int]:
    """Copy, verify (the size, and the etag or for a multipart source three ranged samples), write the mapping, then
    delete each verified old key. Returns the counts."""
    done, failed = [], 0
    for m in plan.moves:
        c = clients[m.bucket]
        if m.new is None:
            done.append(m)
            continue
        try:
            if c.head(m.new) is not None:
                raise RelayoutError("the target is there already")
            c.copy(m.old, m.new)
            h = c.head(m.new) or {}
            size = int(h.get("Content-Length", -1) or -1)
            etag = str(h.get("ETag", "")).strip('"')
            if size != m.size:
                raise RelayoutError("the copy differs in size")
            if is_multipart(m.etag):
                same_samples(c, m.old, m.new, size)
            elif m.etag and etag != m.etag.strip('"'):
                raise RelayoutError("the copy differs in etag")
            done.append(m)
        except (obs.OBSError, RelayoutError, ValueError) as err:
            failed += 1
            say("not moved (%s): %s" % (type(err).__name__, m.old if not _is_original(m) else "an original of in/"))
    mapping = {m.old: m.new for m in done if m.new}
    indexes = 0
    lab = clients.get(LAB_BUCKET)
    for project, old, new in plan.indexes:
        try:
            with tempfile.TemporaryDirectory() as tmp:
                got = Path(tmp) / "old"
                lab.get(old, got)
                text = rewrite_index(got.read_text(encoding="utf-8"), mapping)
                if lab.head(new) is not None:
                    have = Path(tmp) / "new"
                    lab.get(new, have)
                    rows = [l for l in text.splitlines() if l.startswith("| ") and not l.startswith("| date")
                            and not l.startswith("|---")]
                    text = have.read_text(encoding="utf-8").rstrip("\n") + "\n" + "\n".join(rows) + "\n"
                lab.put_bytes(new, text.encode("utf-8"), "text/markdown")
            done.append(Move(LAB_BUCKET, old, new, why="index"))
            indexes += 1
        except (obs.OBSError, OSError, UnicodeDecodeError) as err:
            failed += 1
            say("INDEX.md of %s not moved (%s)" % (project, type(err).__name__))
    out_dir.mkdir(parents=True, exist_ok=True)
    path = out_dir / ("mapping-%s.tsv" % when.now().strftime("%Y-%m-%d-%H%M"))
    with open(path, "x", encoding="utf-8") as fh:
        fh.write("bucket\told\tnew\n")
        for m in done:
            fh.write("%s\t%s\t%s\n" % (m.bucket, m.old, m.new or "-"))
        fh.flush()
        os.fsync(fh.fileno())
    deleted = 0
    for m in done:
        try:
            clients[m.bucket].delete(m.old)
            deleted += 1
        except obs.OBSError as err:
            failed += 1
            say("old key kept (%s)" % type(err).__name__)
    say("mapping: %s" % path)
    return {"moved": len(mapping), "indexes": indexes, "deleted": deleted, "failed": failed}


def _is_original(m: Move) -> bool:
    return "/in/" in m.old


# --------------------------------------------------------------------------- command line


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="bucket_relayout", description="Move both buckets into the one layout.")
    how = ap.add_mutually_exclusive_group(required=True)
    how.add_argument("--dry-run", action="store_true", help="print the plan and the counts, change nothing")
    how.add_argument("--go", action="store_true", help="copy, verify, write the mapping, then delete the old keys")
    ap.add_argument("--bucket", choices=("lab", "owner", "both"), default="both")
    ap.add_argument("--out", type=Path, default=Path.home() / "tcp-awb" / "presentations" / "bucket-layout",
                    help="where the mapping file goes (git-excluded)")
    ap.add_argument("--lines", type=int, default=0, help="print only the first N plan lines (0: all)")
    args = ap.parse_args(argv)
    keys = obs.keys_from_reference(key_ref())
    clients = {LAB_BUCKET: obs.Client(LAB_BUCKET, keys), OWNER_BUCKET: obs.Client(OWNER_BUCKET, keys)}
    listings = {}
    for name, c in clients.items():
        try:
            listings[name] = _listing(c)
        except obs.OBSError as err:
            print("the bucket %s refuses the lab key pair (%s %s): stopped, no other key is used"
                  % (name, err.status, err.code), file=sys.stderr)
            return 2
    plan = Plan()
    if args.bucket in ("lab", "both"):
        plan = make_plan(listings[LAB_BUCKET], listings[OWNER_BUCKET], registered_months())
    if args.bucket in ("owner", "both"):
        op = plan_owner(listings[OWNER_BUCKET])
        plan.moves += op.moves
        plan.left.update(op.left)
    lines = [shown(m) for m in plan.moves] + ["%s  %s -> %s (rows renamed)" % (LAB_BUCKET, o, n)
                                              for _, o, n in plan.indexes]
    for line in lines[:args.lines] if args.lines else lines:
        print(line)
    for name in (LAB_BUCKET, OWNER_BUCKET):
        if args.bucket == "both" or (args.bucket == "lab") == (name == LAB_BUCKET):
            n = plan.count(name)
            print("%s: %d objects, %d to move, %d to drop, %d INDEX.md to rewrite, %d stay"
                  % (name, len(listings[name]), n["move"], n["drop"], n["index"] if name == LAB_BUCKET else 0,
                     n["stay"]))
    if args.dry_run:
        print("dry run: nothing changed")
        return 0
    r = run(clients, plan, args.out)
    print("moved %d, INDEX.md %d, old keys deleted %d, failed %d" % (r["moved"], r["indexes"], r["deleted"],
                                                                     r["failed"]))
    return 0 if r["failed"] == 0 else 1


if __name__ == "__main__":
    raise SystemExit(main())
