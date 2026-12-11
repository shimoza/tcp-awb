"""`awb clean fetch tcp-xxxx [--to DIR] [--save]` (task ux2-laptop-fetch, UX review of 2026-10-24, change 2): a
finished deliverable reaches the owner's laptop.

On the host `awb bucket put CODE FILE --reveal` puts the file with the real names back into `<YYYY-MM>/tcp-xxxx/`
of the bucket (the results lie flat there, docs/bucket-layout.md; `out/` of the old layout is read until the move). On
the laptop this command lists the top of that folder with his own key (AWB_OBS_AK and AWB_OBS_SK) by one level, so
`in/` is never opened, downloads the results that are not fetched yet into a folder and prints one line per file. It
never lists, reads or writes the inside of `in/`, and it goes through HTTPS_PROXY like `--put`.

The folder is `--to DIR`; else, once a layout root is set with `awb clean layout` (task R6), `out/` of the project in
the layout, `<root>/YYYY-MM/tcp-xxxx/out/` (the folder found there, else the month of the project's bucket folder);
else the one saved before with `--to DIR --save` (the file `fetch-dir` of the laptop folder), for example a Windows
folder under /mnt/c/Users/<him>/... What was fetched is remembered in `vault/fetched.tsv` of the
laptop (key, etag, day, mode 600): a file counts as fetched while its etag is the same, a file put again with
`--replace` has a new etag and comes again, next to the first under a name with (2). `--again NAME` (task FA,
2026-10-30) fetches the result NAME again although it is recorded; a local file of that name stays: the new
one gets the (2) name beside it. Nothing here prints a customer
name: the lines carry file names and counts. A Markdown deliverable is in the folder as md and HTML (task DN): both come,
and the line of the HTML names its Windows path (D:\\Deliveries\\...) to open it, select all and paste into a mail. A
Windows `--to` (D:\\Deliveries\\offers) is read as /mnt/d/Deliveries/offers (`clean.windows_path`). A `--to` in the
report folder of `awb clean report` is refused (rules/report-workbook.txt).
"""
from __future__ import annotations

import os
from datetime import date
from pathlib import Path

from awb import laptop, portable

FETCHED = "fetched.tsv"
DIR_FILE = "fetch-dir"


class FetchError(Exception):
    pass


def _fetched_file() -> Path:
    return laptop.vault() / FETCHED


def fetched() -> set[tuple[str, str]]:
    try:
        text = _fetched_file().read_text(encoding="utf-8")
    except OSError:
        return set()
    return {tuple(line.split("\t")[:2]) for line in text.splitlines() if line.count("\t") >= 2}


def _remember(key: str, etag: str) -> None:
    laptop.init()
    fd = os.open(_fetched_file(), os.O_WRONLY | os.O_CREAT | os.O_APPEND | portable.BINARY, 0o600)
    with os.fdopen(fd, "a", encoding="utf-8", newline="\n") as out:
        out.write("%s\t%s\t%s\n" % (key, etag, date.today().isoformat()))


def saved_dir() -> Path | None:
    try:
        text = (laptop.home() / DIR_FILE).read_text(encoding="utf-8").strip()
    except OSError:
        return None
    return Path(text).expanduser() if text else None


def save_dir(folder: Path) -> None:
    laptop.init()
    fd = os.open(laptop.home() / DIR_FILE, os.O_WRONLY | os.O_CREAT | os.O_TRUNC | portable.BINARY, 0o600)
    with os.fdopen(fd, "w", encoding="utf-8", newline="\n") as fh:
        fh.write(str(folder) + "\n")


def windows_of(path: Path) -> str:
    """The path as Windows names it: /mnt/d/Deliveries/a.html is D:\\Deliveries\\a.html. A path outside /mnt/<drive>/
    stays as it is (task DN, 2026-10-27: he opens the HTML from Windows)."""
    parts = Path(path).parts
    if len(parts) >= 3 and parts[:2] == ("/", "mnt") and len(parts[2]) == 1 and parts[2].isalpha():
        return parts[2].upper() + ":\\" + "\\".join(parts[3:])
    return str(path)


def fetch(project: str, to: Path | None, *, client=None, save: bool = False, again=(), say=print) -> int:
    """The new results of `project` into the folder, also the files named in `again` (their name in the folder) even
    when they were fetched before. Returns the number of files that failed or that `again` names and the folder lacks."""
    from awb import bucket, bucket_layout, clean, obs

    from awb import cleanreport

    laptop.customer_of(project)                       # a project code reads tcp-xxxx
    root = laptop.layout_root()
    folder = to if to is not None else (None if root is not None else saved_dir())
    if folder is None and root is None:
        raise FetchError("give the folder with --to DIR (add --save to keep it for the next time)")
    if folder is not None:
        folder = Path(os.path.abspath(folder.expanduser()))
        if cleanreport.in_report_folder(folder):
            raise FetchError("the report folder takes projects.csv of awb clean report only: give another --to")
    c = client or clean._client("fetch")
    try:
        base = bucket.find_folder(c, project)
        if base is None:
            raise FetchError("%s has no folder in the bucket yet" % project)
        if folder is None:                                      # out/ of the project in the layout (R6)
            found = laptop.layout_project(project)
            folder = Path(os.path.abspath((found if found is not None else root / base.rstrip("/")) / "out"))
            if cleanreport.in_report_folder(folder):
                raise FetchError("the layout root lies in the report folder: set another with awb clean layout")
        # the top of the folder by one level (in/ is never opened) and out/ of the old layout
        objects = [(k, s, e) for k, s, e in c.list(base, "/").objects + c.list(base + bucket_layout.OUT).objects
                   if bucket_layout.is_result(base, k)]
        objects = list({k: (k, s, e) for k, s, e in objects}.values())
        folder.mkdir(parents=True, exist_ok=True)
        if save:
            save_dir(folder)
        again = set(again)
        labels = {k.rsplit("/", 1)[-1] for k, _, _ in objects}
        missing = sorted(again - labels)
        for name in missing:
            say("%s: not in the project folder, nothing fetched again" % name)
        if not objects:
            say("%s: the project folder holds no result yet" % project)
            return len(missing)
        known, failed = fetched(), len(missing)
        for key, size, etag in sorted(objects):
            label = key.rsplit("/", 1)[-1]
            if (key, etag) in known and label not in again:
                say("%s: already fetched" % label)
                continue
            name = bucket._local_name(label, folder)
            part = folder / (".%s.part" % name)
            try:
                c.get(key, part, if_match=etag)
                try:
                    portable.chmod(part, 0o600)
                except OSError:
                    pass                                         # a Windows folder keeps no mode
                os.replace(part, folder / name)
            except (obs.OBSError, OSError) as err:
                failed += 1
                part.unlink(missing_ok=True)
                say("%s: failed (%s)" % (label, err if isinstance(err, obs.OBSError) else type(err).__name__))
                continue
            _remember(key, etag)
            say("%s: fetched, %d bytes%s" % (label, size, "" if name == label else " as " + name))
            if name.lower().endswith(".html"):
                say("open in the browser, select all, paste into the mail: %s" % windows_of(folder / name))
        return failed
    except (obs.OBSError, bucket.BucketError) as err:
        raise FetchError("the bucket: %s" % err) from None
