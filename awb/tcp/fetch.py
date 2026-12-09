"""`awb fetch CODE`: what a project put for the owner, in one folder, with the names back (owner side, P12 of F3).

    awb fetch CODE [--again] [--all] [--into DIR] [--no-archive]

A session puts a result with `awb xchg put` into `<YYYY-MM>/<code>/<name>` (older puts: `<code>/from-session/...`) of the lab
bucket (`<date>/put-<hex>` before task BK1) and the owner gets one mail per file. A file is written under the name
of its key, so a readable key gives a readable file name. This command lists what the project put since his last
fetch, downloads each file through the key service (the op `obs` LIST and GET a session's `awb xchg list` uses),
marks it fetched in INDEX.md (the op `obs` FETCHED, the owner's processes only), puts the real names back into every
text with the code of `awb reveal` and prints the folder. A file that is not a text is kept as it came.

- The folder is `~/awb-fetch/<code>/` (or DIR), mode 700, files mode 600. It is refused inside a git tree and in a
  place a working session reads (the shared side, the knowledge base, a registered project), as `awb reveal` is.
- A file counts as fetched once it was downloaded (its key, kept in `bucket-pulled.tsv` of the vault beside the
  files of `awb bucket pull`) and its INDEX.md row says so. A row that says fetched "no" is fetched again whatever
  the local record says: a put deleted and put again under the same key, or a put whose fetched mark failed (one
  extra download, never a missed new version). `--again` takes every file again; a file of the same name gets a
  number.
- It takes the top of the folder, what he sends or opens; `src/` (Markdown, Russian copies, evidence, 2026-12-09)
  only with `--all`. `_archive/` never.
- The objects stay in the bucket: `awb xchg clean` in the session deletes them, as before.
- After the download every put whose INDEX.md row says fetched ARCHIVE_DAYS (30) or more days before today moves to
  `<YYYY-MM>/<code>/_archive/<name>` of the lab bucket, the HTML page beside a
  Markdown put with it (task BK4, D-B1; the op `obs` ARCHIVE, the owner's processes only). The key service copies,
  compares the size and the md5 as `awb files tidy` does, then deletes the source; INDEX.md drops the row of a moved
  put. A failed move leaves the source and its row, is counted in the one line "archived N put(s) fetched 30 days or
  more ago" and never stops the fetch. `--no-archive` skips it.

Owner side only: refused for the work user and inside an assistant session. Output carries the project code, the
object ids, counts and the folder, never a name.
"""
from __future__ import annotations

import os
import shutil
import sys
import tempfile
from pathlib import Path

from awb import codes, config

FETCH_DIR = "awb-fetch"
"""The folder under the owner's home that holds one folder per project code."""
MARK = "fetched"
"""The second column of a fetch row in bucket-pulled.tsv (an etag column there): the lab bucket gives none."""

class FetchError(Exception):
    """The fetch cannot run. The message carries codes and counts, never a name."""


def default_folder(code: str) -> Path:
    return Path.home() / FETCH_DIR / code


def _in_git(folder: Path) -> bool:
    return any((d / ".git").exists() for d in (folder, *folder.parents))


def _owner_side(code: str) -> None:
    from awb import reveal, vault

    if config.is_work_user() or vault.in_assistant_session():
        raise FetchError("awb fetch runs on the owner side, in your own terminal")
    try:
        reveal.owner_side()
    except reveal.RevealError as err:
        raise FetchError(str(err)) from None
    if not codes.is_project_code(code or ""):
        raise FetchError("a project code reads tcp-xxxx")


def prepare(p: config.Paths, folder: Path) -> Path:
    """The target folder, made with mode 700. Refused inside a git tree and where a working session reads."""
    from awb import reveal

    folder = Path(os.path.realpath(folder))
    if _in_git(folder):
        raise FetchError("the folder lies inside a git tree: give --into a folder outside every repository")
    for place in reveal.session_places(p):
        if folder == place or reveal._inside(folder, place):
            raise FetchError("the named texts must not go where a working session reads them")
    folder.mkdir(parents=True, exist_ok=True, mode=0o700)
    os.chmod(folder, 0o700)
    return folder


def listing(code: str, every: bool = False) -> list[dict]:
    """What the project put: {"key": its object key, "size": n} for each put of both layouts (`xchg.puts`: the top
    of `<YYYY-MM>/<code>/` and the old `<code>/from-session/`; INDEX.md, in/, _archive/ and any other object are left
    out). Its src/ (Markdown, Russian copies, evidence) only with `every` (--all)."""
    from awb.tcp import xchg

    return [o for o in xchg.puts(code) if xchg.put_key_ok(o["key"], code) and (every or not xchg.in_src(o["key"]))]


def archive(code: str) -> dict:
    """The archive of task BK4 through the key service (the op `obs` ARCHIVE, the owner's processes only): every put
    whose INDEX.md row says fetched ARCHIVE_DAYS or more days ago moves to `<YYYY-MM>/<code>/_archive/<name>`
    (copy, size and md5 compared, then the source deleted) and its row leaves INDEX.md. {"archived": n, "failed": m,
    "error": why the key service did not archive, or None}; a call that fails never stops the fetch."""
    from awb.tcp import keys, xchg

    try:
        a = xchg._call({"op": "obs", "method": "ARCHIVE", "project": code})
    except (keys.KeysError, OSError) as err:
        a = {"error": "no answer from the key service (%s)" % type(err).__name__}
    if not a.get("ok"):
        return {"archived": 0, "failed": 0, "error": str(a.get("error") or "refused")}
    return {"archived": int(a.get("archived") or 0), "failed": int(a.get("failed") or 0), "error": None}


def fetch(p: config.Paths, code: str, folder: Path | None = None, *, again: bool = False,
          archive_old: bool = True, every: bool = False) -> dict:
    """Download the new puts of `code` into `folder` and reveal the texts, then archive the puts fetched
    ARCHIVE_DAYS or more days ago (not with `archive_old` False). Returns the folder, the count fetched before, one
    (id, what) per file (what is the count of codes replaced or None for a file kept as it came) and the archive
    counts (None when skipped)."""
    _owner_side(code)
    from awb import projects

    project = next((r for r in projects.load(p) if r.code == code), None)
    if project is None or project.state not in projects.LIVE_STATES:
        raise FetchError("%s is not an active project" % code)
    from awb import askkind

    if askkind.refuses_material(p, code):
        raise FetchError(askkind.MATERIAL_LINE % code)
    result = download(p, code, folder, again=again, every=every)
    result["archive"] = archive(code) if archive_old else None
    return result


def download(p: config.Paths, code: str, folder: Path | None, *, again: bool, every: bool = False) -> dict:
    """The download part of `fetch`: the new puts into the folder, each marked fetched (src/ only with `every`)."""
    from awb import bucket, reveal
    from awb.tcp import xchg

    objects = listing(code, every)
    done = set() if again else {k for k, mark in bucket.pulled(p) if mark == MARK}
    keys = [o["key"] for o in objects]
    # a put fetched before keeps its mark across `awb bucket relayout`: the moved row of INDEX.md says so. A row
    # that says fetched "no" is fetched whatever the local record says (review of 2026-12-06, G2): a put deleted and
    # put again under the same key is a new file, and a put whose mark failed is fetched once more
    fresh = [(o, k) for o, k in zip(objects, keys)
             if again or (o.get("fetched", "no") == "no" and (k not in done or o.get("row")))]
    result = {"folder": None, "known": len(objects) - len(fresh), "files": [], "unmarked": 0}
    if not fresh:
        return result
    target = prepare(p, folder or default_folder(code))
    result["folder"] = target
    tmp_root = config.make_dir(p.vault / "tmp", 0o700)
    with tempfile.TemporaryDirectory(dir=tmp_root) as tmp:
        for o, key in fresh:
            ident = o["key"].rsplit("/", 1)[-1]
            got = Path(tmp) / ident
            a = xchg._ok(xchg._call({"op": "obs", "method": "GET", "key": key, "project": code}, download=got))
            if not a.get("exists") or not got.is_file():
                continue                    # deleted between the list and the get (awb xchg clean)
            out = target / bucket._local_name(ident, target)
            try:
                text = got.read_text(encoding="utf-8")
            except (UnicodeDecodeError, OSError):
                text = None
            if text is None:
                shutil.copyfile(got, out)
                os.chmod(out, 0o600)
                result["files"].append((out.name, None))
            else:
                stats = reveal.write_named(text, out, p)
                result["files"].append((out.name, stats["replaced"]))
            bucket._remember(p, key, MARK)
            # the fetched column of INDEX.md (task BK1), through the key service; a key of the old form has no row.
            # The file is here already: a mark that fails is counted, never a reason to stop
            if not xchg._call({"op": "obs", "method": "FETCHED", "key": key, "project": code}).get("ok"):
                result["unmarked"] += 1
    return result


def main(argv: list[str] | None = None) -> int:
    """`awb fetch CODE [--again] [--all] [--into DIR] [--no-archive]`. Exit 0 done (also when nothing is new or a
    move of the archive failed), 2 refused or an error."""
    from awb import filesplan, obs, projects, register, reveal
    from awb.cli import SafeParser
    from awb.tcp import xchg

    ap = SafeParser(prog="awb fetch", description="What a project put for you, in one folder with the names back "
                                                  "(owner side).")
    ap.add_argument("code", metavar="CODE", help="the project code, tcp-xxxx")
    ap.add_argument("--again", action="store_true", help="take every file again, also those fetched before")
    ap.add_argument("--into", type=Path, default=None, metavar="DIR",
                    help="the folder (default ~/%s/CODE/), outside every git tree" % FETCH_DIR)
    ap.add_argument("--all", dest="every", action="store_true",
                    help="also src/ of the folder: the Markdown, the Russian copies and the evidence")
    ap.add_argument("--no-archive", action="store_true",
                    help="leave the puts fetched %d days or more ago where they are" % filesplan.ARCHIVE_DAYS)
    try:
        args = ap.parse_args(argv)
    except SystemExit as exc:
        return exc.code if isinstance(exc.code, int) else 2
    try:
        r = fetch(config.paths(), args.code, args.into, again=args.again, archive_old=not args.no_archive,
                  every=args.every)
    except (FetchError, xchg.XchgError, reveal.RevealError, register.RegisterError, projects.ProjectError,
            obs.OBSError) as err:
        print("awb fetch: %s" % err, file=sys.stderr)
        return 2
    except OSError as err:
        print("awb fetch: %s (the key service or the folder)" % type(err).__name__, file=sys.stderr)
        return 2
    print("%s: %d new file(s) of its puts, %d fetched before" % (args.code, len(r["files"]), r["known"]))
    for name, replaced in r["files"]:
        print("  %s  %s" % (name, "kept as it came (not a text)" if replaced is None
                            else "names put back (%d codes replaced)" % replaced))
    if r["unmarked"]:
        print("%d file(s) not marked fetched in INDEX.md: the key service refused the mark" % r["unmarked"])
    if r["archive"] is not None:
        line = "archived %d put(s) fetched %d days or more ago" % (r["archive"]["archived"], filesplan.ARCHIVE_DAYS)
        if r["archive"]["failed"]:
            line += ", %d move(s) failed: the source stays in from-session/" % r["archive"]["failed"]
        if r["archive"]["error"]:
            line += "; the key service did not archive: %s" % r["archive"]["error"]
        print(line)
    if r["folder"] is not None:
        print("folder: %s" % r["folder"])
    return 0


if __name__ == "__main__":
    sys.exit(main())
