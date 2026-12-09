"""The one-off move of the lab bucket into the front, src/ and _archive/ of 2026-12-09 (docs/bucket-layout.md), run
as `tools/bucket_src_archive.py`.

    python tools/bucket_src_archive.py --dry-run [--project CODE] [--lines N]
    python tools/bucket_src_archive.py --go [--project CODE] [--out DIR]

New puts are filed by the key service (`bucket_layout.place_of`, `keys_exchange.archive_issues`); this moves the keys
put before. In each project folder `<YYYY-MM>/<code>/` of the lab bucket `awb-lab-eu-de`:

    <YYYY-MM>/<code>/<name>          src/<name>        a Markdown file, a Russian file, text evidence, a script, a file
                                                       without a suffix (place_of)
    <YYYY-MM>/<code>/put-<hex>...    _archive/<name>   an old put under its hex name, with its HTML page
    an older issue of a name         _archive/<name>   when a newer issue of the name is ISSUE_DAYS old (issue_moves,
                                                       the same rule as a put), a Markdown with its page
    INDEX.md                         rewritten: the rows of keys moved to src/ renamed, those moved to _archive/
                                     dropped and recorded in its table "Moved to _archive/"

What he sends or opens (HTML, pdf, docx, xlsx, pptx, pictures) stays at the top. Nothing outside the top of a project
folder is moved: in/, _archive/, src/, shared/, datasets/ and reports/ stay as they are, and the owner bucket is
not touched (its results keep the owner's own names, `awb bucket put`).

The real run copies each object inside the bucket, compares the size and the etag of the copy with the source (for a
source uploaded in parts the size and three ranged samples, awb/relayout.py), writes the mapping old -> new
(`src-archive-<stamp>.tsv` in --out), rewrites INDEX.md and only then deletes the old keys whose copy was verified. A
failed copy keeps its source and its row and its differing copy is deleted. A second run finds nothing left to
move. It uses the lab key pair of the
password store (the `lab` entry of the test tenant, relayout.LAB_ALIAS) and no other. Output carries codes, keys of
codes and counts.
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

from awb import bucket_layout, codes, obs, relayout, when

LAB_BUCKET = relayout.LAB_BUCKET
_FOLDER_RE = re.compile(r"^(%s)/(%s)/" % (bucket_layout.MONTH, codes.TCP_PROJECT_WIDE))
_HEX_RE = re.compile(r"^put-[0-9a-f]{12}(?:-|\.|$)")


def _kx():
    """The key service's rules of the lab bucket (awb/tcp/keys_exchange.py), loaded by name: the core imports none of
    the platform package (deploy.DYNAMIC), as filesplan._platform does."""
    import importlib

    return importlib.import_module("awb.tcp.keys_exchange")


class MoveError(Exception):
    """The run stops. The message names the bucket, a count or a reason."""


@dataclass
class Move:
    project: str
    old: str
    new: str
    why: str                    # src, hex, issue
    size: int = 0
    etag: str = ""


@dataclass
class Plan:
    moves: list[Move] = field(default_factory=list)
    indexes: dict[str, str] = field(default_factory=dict)     # project -> its INDEX.md key
    stay: int = 0

    def count(self) -> dict[str, int]:
        return {w: sum(1 for m in self.moves if m.why == w) for w in ("src", "hex", "issue")}


def _projects(listing: list) -> dict[str, str]:
    """code -> its folder `<YYYY-MM>/<code>/` for every project folder of the listing (one per code: the move of
    2026-12-05 left one month per project; a code under two months is taken under each, as the keys lie)."""
    out: dict[str, str] = {}
    for key, *_ in listing:
        m = _FOLDER_RE.match(key)
        if m:
            out.setdefault(m.group(0), m.group(2))
    return out


def _free(target: str, taken: set[str], now: _dt.datetime) -> str:
    """`target`, or with the German stamp of `now` (and -2, -3 ...) when an object or a planned target has it."""
    if target not in taken:
        return target
    stem, ext = os.path.splitext(target)
    base = "%s-%s" % (stem, bucket_layout.stamp(now))
    for n in range(1, 100):
        cand = (base if n == 1 else "%s-%d" % (base, n)) + ext
        if cand not in taken:
            return cand
    raise MoveError("more than 99 keys of one name")


def plan_lab(listing: list, rows_of: dict[str, list[dict]], now: _dt.datetime,
             only: str | None = None) -> Plan:
    """The plan for the lab bucket from its listing [(key, size, etag, modified)] and the INDEX.md rows of each
    project (`rows_of`, code -> rows as keys_exchange.index_rows reads them). Pure: no call."""
    kx = _kx()

    plan = Plan()
    taken = {k for k, *_ in listing}
    info = {k: (int(n), e) for k, n, e, *_ in listing}
    for folder, code in sorted(_projects(listing).items()):
        if only and code != only:
            continue
        index = folder + bucket_layout.LAB_INDEX
        top, src = [], []
        for k, *_ in listing:
            if not k.startswith(folder) or k == index:
                continue
            rest = k[len(folder):]
            if "/" not in rest and rest and kx.put_form(k, code) == "flat":
                top.append(k)
            elif rest.startswith(bucket_layout.SRC) and kx.put_form(k, code) == "flat":
                src.append(k)
        rows = rows_of.get(code, [])
        where: dict[str, str] = {}              # old key -> the key it has after the src/ step (itself or src/)
        archive: dict[str, str] = {}            # old key -> why it goes to _archive/
        for k in top:
            name = k[len(folder):]
            if _HEX_RE.match(name):
                archive[k] = "hex"
            elif bucket_layout.place_of(name) == bucket_layout.SOURCE:
                where[k] = folder + bucket_layout.SRC + name
            else:
                where[k] = k
        for k in src:
            where[k] = k
        # the older issues, on the keys as they will lie, with the rows renamed alike
        back = {v: k for k, v in where.items()}
        virtual_rows = [dict(r, key=where.get(r["key"], r["key"])) for r in rows]
        for group in kx.issue_moves(sorted(back), virtual_rows, now, code):
            for v in group:
                archive.setdefault(back[v], "issue")
        for k in sorted(archive):
            target = _free(folder + bucket_layout.ARCHIVE + "/" + k.rsplit("/", 1)[-1], taken, now)
            taken.add(target)
            plan.moves.append(Move(code, k, target, archive[k], *info[k]))
        for k in sorted(where):
            if k in archive or where[k] == k:
                continue
            target = where[k]
            if target in taken:
                target = _free(target, taken, now)
            taken.add(target)
            plan.moves.append(Move(code, k, target, "src", *info[k]))
        if index in info and any(m.project == code for m in plan.moves):
            plan.indexes[code] = index
        plan.stay += len(src) + sum(1 for k in top if k not in archive and where.get(k) == k)
    return plan


def new_index(text: str, code: str, done: dict[str, Move], now: _dt.datetime) -> str:
    """INDEX.md of `code` after the move: the rows of keys moved to src/ renamed, the rows of keys moved to _archive/
    dropped and recorded in its table "Moved to _archive/", every other row as it was."""
    kx = _kx()

    t = when.local(now)
    rows, moved = [], kx.moved_rows(text, code)
    for r in kx.index_rows(text, code):
        m = done.get(r["key"])
        if m is None:
            rows.append(r)
        elif m.why == "src":
            rows.append(dict(r, key=m.new))
    have = {r["key"] for r in moved}
    for m in done.values():
        if m.why != "src" and m.old not in have:
            moved.append({"date": t.date().isoformat(), "time": t.strftime("%H:%M"), "key": m.old, "target": m.new})
    return kx.index_text(code, rows, moved, kx.input_rows(text, code))


def run(c: obs.Client, plan: Plan, out_dir: Path, now: _dt.datetime, say=print) -> dict[str, int]:
    """Copy, verify (the size, and the etag or for a multipart source three ranged samples), write the mapping,
    rewrite INDEX.md, then delete each verified old key. Returns the counts."""
    done: list[Move] = []
    failed = 0
    for m in plan.moves:
        copied = False
        try:
            if c.head(m.new) is not None:
                raise MoveError("the target is there already")
            c.copy(m.old, m.new)
            copied = True
            h = c.head(m.new) or {}
            size = int(h.get("Content-Length", -1) or -1)
            etag = str(h.get("ETag", "")).strip('"')
            if size != m.size:
                raise MoveError("the copy differs in size")
            if relayout.is_multipart(m.etag):
                relayout.same_samples(c, m.old, m.new, size)
            elif m.etag and etag != m.etag.strip('"'):
                raise MoveError("the copy differs in etag")
            done.append(m)
        except (obs.OBSError, MoveError, relayout.RelayoutError, ValueError) as err:
            failed += 1
            say("not moved (%s): %s" % (type(err).__name__, m.old))
            if copied:
                try:
                    c.delete(m.new)         # the copy that differs goes, so the next run finds its target free
                except obs.OBSError:
                    say("the differing copy stays: %s" % m.new)
    out_dir.mkdir(parents=True, exist_ok=True)
    path = out_dir / ("src-archive-%s.tsv" % when.local(now).strftime("%Y-%m-%d-%H%M"))
    with open(path, "x", encoding="utf-8") as fh:
        fh.write("bucket\told\tnew\twhy\n")
        for m in done:
            fh.write("%s\t%s\t%s\t%s\n" % (LAB_BUCKET, m.old, m.new, m.why))
        fh.flush()
        os.fsync(fh.fileno())
    indexes = 0
    for code, key in sorted(plan.indexes.items()):
        mine = {m.old: m for m in done if m.project == code}
        if not mine:
            continue
        try:
            with tempfile.TemporaryDirectory() as tmp:
                got = Path(tmp) / "index"
                c.get(key, got)
                text = new_index(got.read_text(encoding="utf-8"), code, mine, now)
            c.put_bytes(key, text.encode("utf-8"), "text/markdown")
            indexes += 1
        except (obs.OBSError, OSError, UnicodeDecodeError) as err:
            failed += 1
            say("INDEX.md of %s not rewritten (%s); its rows name the old keys" % (code, type(err).__name__))
    deleted = 0
    for m in done:
        try:
            c.delete(m.old)
            deleted += 1
        except obs.OBSError as err:
            failed += 1
            say("old key kept (%s): %s" % (type(err).__name__, m.old))
    say("mapping: %s" % path)
    return {"moved": len(done), "indexes": indexes, "deleted": deleted, "failed": failed}


def _rows_of(c: obs.Client, listing: list, only: str | None) -> dict[str, list[dict]]:
    kx = _kx()

    out = {}
    for folder, code in _projects(listing).items():
        key = folder + bucket_layout.LAB_INDEX
        if (only and code != only) or not any(k == key for k, *_ in listing):
            continue
        with tempfile.TemporaryDirectory() as tmp:
            got = Path(tmp) / "index"
            c.get(key, got)
            out[code] = kx.index_rows(got.read_text(encoding="utf-8", errors="replace"), code)
    return out


def main(argv: list[str] | None = None, client: obs.Client | None = None, now: _dt.datetime | None = None) -> int:
    ap = argparse.ArgumentParser(prog="bucket_src_archive",
                                 description="Move the lab bucket into the front, src/ and _archive/ of 2026-12-09.")
    how = ap.add_mutually_exclusive_group(required=True)
    how.add_argument("--dry-run", action="store_true", help="print the plan and the counts, change nothing")
    how.add_argument("--go", action="store_true", help="copy, verify, write the mapping and INDEX.md, then delete")
    ap.add_argument("--project", default=None, metavar="CODE", help="only this project folder")
    ap.add_argument("--out", type=Path, default=Path.home() / "tcp-awb" / "presentations" / "bucket-layout",
                    help="where the mapping file goes (git-excluded)")
    ap.add_argument("--lines", type=int, default=0, help="print only the first N plan lines (0: all)")
    args = ap.parse_args(argv)
    if args.project is not None and not codes.is_project_code(args.project):
        print("--project takes a project code, tcp-xxxx", file=sys.stderr)
        return 2
    c = client or obs.Client(LAB_BUCKET, obs.keys_from_reference(relayout.key_ref()))
    now = now or _dt.datetime.now(_dt.timezone.utc)
    try:
        listing = relayout._listing(c)
        rows_of = _rows_of(c, listing, args.project)
    except obs.OBSError as err:
        print("the bucket %s refuses the lab key pair (%s %s): stopped, no other key is used"
              % (LAB_BUCKET, err.status, err.code), file=sys.stderr)
        return 2
    plan = plan_lab(listing, rows_of, now, args.project)
    lines = ["%-5s %s -> %s" % (m.why, m.old, m.new) for m in plan.moves]
    lines += ["index %s (rows renamed, moves recorded)" % k for k in sorted(plan.indexes.values())]
    for line in lines[:args.lines] if args.lines else lines:
        print(line)
    n = plan.count()
    print("%s: %d objects, %d to src/, %d hex names and %d older issues to _archive/, %d INDEX.md to rewrite, "
          "%d put(s) stay in place" % (LAB_BUCKET, len(listing), n["src"], n["hex"], n["issue"], len(plan.indexes),
                                       plan.stay))
    if args.dry_run:
        print("dry run: nothing changed")
        return 0
    r = run(c, plan, args.out, now)
    print("moved %d, INDEX.md %d, old keys deleted %d, failed %d" % (r["moved"], r["indexes"], r["deleted"],
                                                                     r["failed"]))
    return 0 if r["failed"] == 0 else 1


if __name__ == "__main__":
    raise SystemExit(main())
