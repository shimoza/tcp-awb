"""The one-off backfill of input/ of the lab bucket (the owner's yes of 2026-12-09, docs/bucket-layout.md "input/"),
run as `tools/bucket_input_backfill.py`.

    python tools/bucket_input_backfill.py --dry-run [--project CODE] [--lines N]
    python tools/bucket_input_backfill.py --go [--project CODE]

Every intake since the change puts its sanitised copies into `<YYYY-MM>/<code>/input/` itself (awb/inputcopy.py);
this puts the copies of the intakes before it. For each live project (active or parked, the key service's own
rule) it takes the file ids of the copies of the project: the `F-XXXX.md` files of the project's `input/` folder and
the rows of the intake log of its outbox folder (`~/tcp-shared/outbox/<CUST or code>/intake-log.md`) that name the
project and say a copy was written. A file id whose newest row says withheld is left out; a file id INDEX.md lists
in its table of input copies already is left out, so a second run finds nothing. The copy is read from the outbox,
else from the project's input/, and goes up through `keys_exchange.put_input_copy`, the same code as an intake: the
German date of the import (the time of the copy file), the words of its content, a clash with the German minute, a
row in INDEX.md. Nothing is moved or deleted, the owner bucket and in/ are not touched. It uses the lab key pair of
the password store (the `lab` entry of the test tenant, relayout.LAB_ALIAS) and no other. Output carries codes,
keys of codes and counts.
"""
from __future__ import annotations

import argparse
import datetime as _dt
import sys
from dataclasses import dataclass
from pathlib import Path

from awb import bucket_layout, codes, config, importfail, obs, projects, relayout, when
from awb.intake.engine import FILE_ID_RE

LAB_BUCKET = relayout.LAB_BUCKET


def _kx():
    """The key service's rules of the lab bucket (awb/tcp/keys_exchange.py), loaded by name: the core imports none of
    the platform package (deploy.DYNAMIC), as awb/srcmove.py does."""
    import importlib

    return importlib.import_module("awb.tcp.keys_exchange")


@dataclass
class Copy:
    project: str
    customer: str
    fid: str
    source: Path
    at: _dt.datetime
    name: str


def outbox_folder(pr: projects.Project) -> str:
    """The outbox folder of a project: its customer code, the project code without one."""
    return pr.code if pr.customer in (projects.NO_CUSTOMER, "", None) else pr.customer


def file_ids(p: config.Paths, pr: projects.Project) -> list[str]:
    """The file ids of the copies of `pr`: the F-XXXX.md of its input/ and the intake log rows that name it with a
    copy; a file id whose newest row says withheld is none."""
    found: dict[str, None] = {}
    try:
        for f in sorted((Path(pr.path) / "input").iterdir()):
            if f.suffix == ".md" and FILE_ID_RE.fullmatch(f.stem) and f.is_file() and not f.is_symlink():
                found[f.stem] = None
    except OSError:
        pass
    newest: dict[str, dict] = {}
    for r in importfail.read(p, outbox_folder(pr)):
        if r["project"] == pr.code:
            newest[r["file"]] = r
            if r["copy"] in ("yes", "replaced"):
                found[r["file"]] = None
    return [f for f in found if newest.get(f, {}).get("copy") != "withheld"]


def source_of(p: config.Paths, pr: projects.Project, fid: str) -> Path | None:
    """The copy to put: the outbox one, else the one in the project's input/; never a link."""
    for f in (p.outbox / outbox_folder(pr) / (fid + ".md"), Path(pr.path) / "input" / (fid + ".md")):
        try:
            if f.is_file() and not f.is_symlink():
                return f
        except OSError:
            continue
    return None


def plan(p: config.Paths, c, ctx, only: str | None = None) -> tuple[list[Copy], dict[str, int]]:
    """The copies to put and the counts (projects, listed, done before, no copy). Reads the bucket, writes nothing."""
    kx = _kx()

    out: list[Copy] = []
    n = {"projects": 0, "listed": 0, "done": 0, "missing": 0}
    for pr in projects.load(p):
        if pr.state not in projects.LIVE_STATES or (only and pr.code != only):
            continue
        n["projects"] += 1
        index = kx._index_text(ctx, c, kx.index_keys(ctx, pr.code)[0]) or ""
        done = {r["fid"] for r in kx.input_rows(index, pr.code)}
        for fid in file_ids(p, pr):
            n["listed"] += 1
            if fid in done:
                n["done"] += 1
                continue
            src = source_of(p, pr, fid)
            if src is None:
                n["missing"] += 1
                continue
            at = _dt.datetime.fromtimestamp(src.stat().st_mtime, _dt.timezone.utc)
            name = bucket_layout.input_name(when.local(at).date().isoformat(),
                                            src.read_text(encoding="utf-8", errors="replace"))
            out.append(Copy(pr.code, outbox_folder(pr), fid, src, at, name))
    return out, n


class _Projects:
    """The live rows for the Context of the backfill (the key service's `_project_row`)."""

    def __init__(self, p: config.Paths):
        self.rows = {r.code: r for r in projects.load(p) if r.state in projects.LIVE_STATES}

    def __call__(self, code):
        return self.rows.get(code)


def context(p: config.Paths, c):
    """A Context of the key service around the one lab client `c`."""
    kx = _kx()

    return kx.Context({"bucket_tenant": "lab", "lab_bucket": LAB_BUCKET, "owner_bucket": relayout.OWNER_BUCKET},
                      lambda alias: object(), lambda bucket, keys: c, lambda: p, _Projects(p),
                      lambda subject, message: False)


def run(ctx, copies: list[Copy], say=print) -> dict[str, int]:
    """Put each copy (`keys_exchange.put_input_copy`); one that fails is counted and never stops the others."""
    kx = _kx()

    r = {"put": 0, "failed": 0}
    for cp in copies:
        try:
            a = kx.put_input_copy(ctx, cp.project, cp.customer, cp.fid, at=cp.at, source=cp.source)
        except (obs.OBSError, kx.XchgError, OSError) as err:
            r["failed"] += 1
            say("not put (%s): %s %s" % (type(err).__name__, cp.project, cp.fid))
            continue
        if a.get("state") == "put":
            r["put"] += 1
            say("put   %s %s -> %s" % (cp.project, cp.fid, a["key"]))
        else:
            r["failed"] += 1
            say("not put (no copy): %s %s" % (cp.project, cp.fid))
    return r


def main(argv: list[str] | None = None, client: obs.Client | None = None, paths: config.Paths | None = None) -> int:
    ap = argparse.ArgumentParser(prog="bucket_input_backfill",
                                 description="Put the sanitised copies of earlier intakes into input/ of the lab "
                                             "bucket.")
    how = ap.add_mutually_exclusive_group(required=True)
    how.add_argument("--dry-run", action="store_true", help="print the plan and the counts, change nothing")
    how.add_argument("--go", action="store_true", help="put each copy and its INDEX.md row")
    ap.add_argument("--project", default=None, metavar="CODE", help="only this project")
    ap.add_argument("--lines", type=int, default=0, help="print only the first N plan lines (0: all)")
    args = ap.parse_args(argv)
    if args.project is not None and not codes.is_project_code(args.project):
        print("--project takes a project code, tcp-xxxx", file=sys.stderr)
        return 2
    p = paths or config.paths()
    c = client or obs.Client(LAB_BUCKET, obs.keys_from_reference(relayout.key_ref()))
    ctx = context(p, c)
    try:
        copies, n = plan(p, c, ctx, args.project)
    except obs.OBSError as err:
        print("the bucket %s refuses the lab key pair (%s %s): stopped, no other key is used"
              % (LAB_BUCKET, err.status, err.code), file=sys.stderr)
        return 2
    kx = _kx()

    lines = ["input %s %s -> %s%s" % (cp.project, cp.fid, kx.lab_folder(ctx, cp.project) + bucket_layout.INPUT,
                                       cp.name) for cp in copies]
    for line in lines[:args.lines] if args.lines else lines:
        print(line)
    print("%s: %d project(s), %d copies listed, %d to put, %d in input/ before, %d with no copy to read"
          % (LAB_BUCKET, n["projects"], n["listed"], len(copies), n["done"], n["missing"]))
    if args.dry_run:
        print("dry run: nothing changed (a name taken in input/ gets the German minute at --go)")
        return 0
    r = run(ctx, copies)
    print("put %d, failed %d" % (r["put"], r["failed"]))
    return 0 if r["failed"] == 0 else 1


if __name__ == "__main__":
    raise SystemExit(main())
