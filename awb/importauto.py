"""`awb import --auto`: the owner-side job that takes the new files of in/ of every active project (task
lc-laptop-clean, his yes of 2026-10-22). seal/setup.sh runs it as the owner every 2 minutes
(awb-import-auto.timer).

For each active project whose import is not running (a lock per project, which `awb import` takes as well), the new
files of `<YYYY-MM>/<code>/in/` and `<YYYY-MM>/<code>/emails/` (the correspondence, the owner's word of 2026-12-11)
come down into the vault inbox. The clean copies of `awb clean` (a name that ends in
`.clean.md`, `.clean.log` ...) are imported with `--trusted`: no name is guessed, the registered forms, the secret
check, mail addresses and phones still apply. Any other file is imported in plain wipe mode, as `awb import` does.
The original of each file the intake took moves into the vault (the intake does that) and is then deleted from
in/ through the key service (`bucket_drop_in`, with the etag of the bytes the vault holds: a file put under the same
name since the fetch is a new file, stays in in/ and is taken by the next run); a file the final check withheld stays in in/ and in the vault inbox.
Each import leaves the "new input" notice for the sessions of the project (rulesync). A project whose customer has no
form yet is left for `awb import CODE` in his own terminal (it asks the forms).

One line per run goes to standard output (the journal of the unit) and to `<vault>/import-auto.log`: projects, files,
drops, skips and errors as counts and codes, never a file name. A file whose extraction failed is counted apart
("N failed, originals in the vault (tcp-xxxx)"), never as imported: its original is in the vault, its row in the
intake log of the outbox and `awb import CODE --redo STAMP` runs it again (awb/importfail.py). A file whose content
the project has already (awb/importdupes.py) is dropped from in/ without an import and counted apart: already in the
project, twice in one upload, or of a failed file that runs again from the vault.

After the dry run a deploy wished, the run rebuilds by itself the copies a released intake fix repairs
(awb/redoauto.py, decision U1 of 2026-12-21): for each development ask a deploy closed that names a file id F-XXXX,
the dry run of that file on the new release, and the redo of exactly its import stamp only when the dry report shows
it ok with no class of the final check and no count that went down. One line per file goes into the same log, the
console and the notes of `awb owner status`; a rebuilt copy leaves a note from development in the project.
"""
from __future__ import annotations

import contextlib
import fcntl
import io
import os
import sys
from datetime import datetime
from pathlib import Path

from awb import config

LOG_NAME = "import-auto.log"
_HELD: set[str] = set()


@contextlib.contextmanager
def project_lock(p: config.Paths, code: str):
    """The import lock of one project (`<vault>/locks/import-<code>.lock`, flock): yields True when this process
    holds it, False when another import of the project runs. Re-entrant inside one process."""
    if code in _HELD:
        yield True
        return
    folder = Path(p.vault) / "locks"
    folder.mkdir(parents=True, exist_ok=True)
    os.chmod(folder, 0o700)
    fd = os.open(folder / ("import-%s.lock" % code), os.O_WRONLY | os.O_CREAT, 0o600)
    try:
        try:
            fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            yield False
            return
        _HELD.add(code)
        try:
            yield True
        finally:
            _HELD.discard(code)
            fcntl.flock(fd, fcntl.LOCK_UN)
    finally:
        os.close(fd)


def running(p: config.Paths) -> list[str]:
    """The project codes whose import lock another process holds now, sorted; [] when the locks cannot be read."""
    out = []
    try:
        names = sorted(os.listdir(Path(p.vault) / "locks"))
    except OSError:
        return []
    for name in names:
        code = name[len("import-"):-len(".lock")]
        if not (name.startswith("import-") and name.endswith(".lock")) or code in _HELD:
            continue
        try:
            fd = os.open(Path(p.vault) / "locks" / name, os.O_WRONLY | os.O_NOFOLLOW)
        except OSError:
            continue
        try:
            fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
            fcntl.flock(fd, fcntl.LOCK_UN)
        except BlockingIOError:
            out.append(code)
        finally:
            os.close(fd)
    return out


def _failure(code: str, step: str, err: BaseException) -> str:
    """One error of a run as `CODE step ErrorClass`. The message is left out: a bucket error can carry a file name."""
    return "%s %s %s" % (code, step, type(err).__name__)


def _log(p: config.Paths, line: str) -> None:
    print(line, flush=True)
    try:
        fd = os.open(Path(p.vault) / LOG_NAME, os.O_WRONLY | os.O_CREAT | os.O_APPEND, 0o600)
        with os.fdopen(fd, "a", encoding="utf-8") as fh:
            fh.write(line + "\n")
    except OSError:
        pass


def run(p: config.Paths, client=None, now: datetime | None = None) -> int:
    """One run over every active project, then the dry run of failed imports a deploy wished (awb/dryfailed.py).
    Returns 0, or 2 when the bucket could not be read or a project failed."""
    from awb import vault

    code = _run(p, client, now)
    if not (config.is_work_user() or vault.in_assistant_session()):
        _dry_after(p, now)
        _redo_after(p, now)
    return code


def _redo_after(p: config.Paths, now: datetime | None) -> None:
    """The redo of a copy after an intake fix, by itself (awb/redoauto.py, decision U1): one line per file of an ask
    a deploy closed; never fails the timer's run."""
    from awb import redoauto

    stamp = (now or datetime.now()).strftime("%Y-%m-%dT%H:%M:%S")
    try:
        redoauto.run(p, log=lambda line: _log(p, "%s redo after an intake fix: %s" % (stamp, line)))
    except Exception as err:  # noqa: BLE001  the imports of the run stand; the ask is tried by the next run
        _log(p, "%s redo after an intake fix: failed (%s)" % (stamp, type(err).__name__))


def _dry_after(p: config.Paths, now: datetime | None) -> None:
    """The dry run a deploy wished, once, with one line in the log; never fails the timer's run."""
    from awb import dryfailed

    stamp = (now or datetime.now()).strftime("%Y-%m-%dT%H:%M:%S")
    try:
        line = dryfailed.run_wanted(p)
    except Exception as err:  # noqa: BLE001  the imports of the run stand, the wish stays for the next run
        line = "dry run after deploy: failed (%s), the wish stays for the next run" % type(err).__name__
    if line:
        _log(p, "%s %s" % (stamp, line))


def _run(p: config.Paths, client=None, now: datetime | None = None) -> int:
    from awb import askkind, bucket, clean, importcmd, intake, obs, projects, register, vault

    stamp = (now or datetime.now()).strftime("%Y-%m-%dT%H:%M:%S")
    if config.is_work_user() or vault.in_assistant_session():
        print("awb import --auto: the owner's job, run by its timer or in his own terminal", file=sys.stderr)
        return importcmd.EXIT_ERROR
    try:
        c = client or bucket.client()
        active = [pr for pr in projects.load(p) if pr.state in projects.LIVE_STATES]
    except (bucket.BucketError, projects.ProjectError) as err:
        _log(p, "%s import --auto: nothing done (%s)" % (stamp, err))
        return importcmd.EXIT_ERROR
    looked = taken = trusted = dropped = left = skipped = errors = nocopy = redone = bad_again = changed = kept_again = 0
    dup = {"known": 0, "again": 0, "batch": 0}
    into: list[str] = []
    broke: list[str] = []
    failed: list[str] = []
    for pr in active:
        with project_lock(p, pr.code) as got:
            if not got:
                skipped += 1
                continue
            looked += 1
            if askkind.refuses_material(p, pr.code):
                continue                                        # an ask project takes no material (tcp-s2z5, 2026-11-30)
            try:
                if bucket.find_folder(c, pr.code) is None:
                    continue
                got_files = bucket.fetch(p, c, pr.code)
            except (bucket.BucketError, obs.OBSError, OSError) as err:
                errors += 1
                failed.append(_failure(pr.code, "fetch", err))
                continue
            files, keys = got_files["files"], got_files.get("keys") or []
            etags = got_files.get("etags") or [None] * len(keys)
            again = got_files.get("retry") or []
            if got_files.get("get_errors"):
                errors += 1
                failed.append("%s fetch %d file(s) not downloaded" % (pr.code, got_files["get_errors"]))
            if not files and not again:
                continue
            bad = 0
            dups: dict = {}
            stay: set = set()
            origins = {f: (k, e) for f, k, e in zip(files, keys, etags) if e}
            groups = ([f for f in files if clean.is_clean_name(f.name)], True), \
                     ([f for f in files if not clean.is_clean_name(f.name)], False)
            for group, trust in groups:
                if not group:
                    continue
                quiet_out, quiet_err = io.StringIO(), io.StringIO()
                try:
                    with contextlib.redirect_stdout(quiet_out), contextlib.redirect_stderr(quiet_err):
                        importcmd.run(p, pr.code, group, tty=False, trusted=trust, auto=True, origins=origins,
                                      paths={f: rel for f, rel in (got_files.get("paths") or {}).items()
                                             if f in group} or None)
                    rerun = {fid for _, kind, fid in importcmd.DUPLICATES if kind == "again"}
                    bad += len([fid for fid in importcmd.LAST_FAILED if fid not in rerun])
                    bad_again += len([fid for fid in importcmd.LAST_FAILED if fid in rerun])
                    redone += len([fid for fid in rerun if fid not in importcmd.LAST_FAILED])
                    if rerun & set(importcmd.LAST_FAILED) and pr.code not in broke:
                        broke.append(pr.code)
                    if rerun - set(importcmd.LAST_FAILED) and pr.code not in into:
                        into.append(pr.code)
                    dups.update((f, kind) for f, kind, _ in importcmd.DUPLICATES)
                    # a file put again whose retry found nothing to run: its object stays in in/
                    stay.update(f for f, kind, fid in importcmd.DUPLICATES
                                if kind == "again" and fid in importcmd.NOT_FOUND)
                except (importcmd.ImportRefused, intake.IntakeError, register.RegisterError, projects.ProjectError,
                        vault.VaultError, OSError) as err:
                    errors += 1
                    failed.append(_failure(pr.code, "import", err))
            if again:
                # the same file put into in/ again after its import failed: its file id runs again from the
                # vault, once; the object leaves in/ whatever the outcome (the original is in the vault)
                quiet_out, quiet_err = io.StringIO(), io.StringIO()
                try:
                    with contextlib.redirect_stdout(quiet_out), contextlib.redirect_stderr(quiet_err):
                        importcmd.run(p, pr.code, [], tty=False, auto=True, retry=[fid for _, _, fid in again])
                    still = len(importcmd.LAST_FAILED)
                    # a retry that found no row for a file ran nothing: its object stays in in/ for the next run
                    lost = set(importcmd.NOT_FOUND)
                    again = [row for row in again if row[2] not in lost]
                    bad_again += still
                    redone += len(again) - still
                    if still:
                        broke.append(pr.code)
                    if len(again) - still:
                        into.append(pr.code)
                except (importcmd.ImportRefused, intake.IntakeError, register.RegisterError, projects.ProjectError,
                        vault.VaultError, OSError) as err:
                    errors += 1
                    failed.append(_failure(pr.code, "redo", err))
                    again = []
            done = 0
            for f, key, etag in list(zip(files, keys, etags)) + [(None, k, e) for k, e, _ in again]:
                if f is not None and f.exists():
                    left += 1
                    continue
                if f in stay:
                    kept_again += 1
                    continue
                if f in dups:
                    dup[dups[f]] += 1
                elif f is not None:
                    done += 1
                    if clean.is_clean_name(f.name):
                        trusted += 1
                try:
                    if (c.drop_in(key, etag) if etag else c.drop_in(key)) is not False:
                        dropped += 1
                    else:
                        changed += 1
                except (bucket.BucketError, obs.OBSError, OSError) as err:
                    errors += 1
                    failed.append(_failure(pr.code, "drop", err))
            bad = min(bad, done)
            taken += done - bad
            nocopy += bad
            if bad and pr.code not in broke:
                broke.append(pr.code)
            if done - bad and pr.code not in into:
                into.append(pr.code)
    _log(p, "%s import --auto: %d project(s) looked at, %d file(s) imported (%d clean copies with --trusted)%s, "
            "%d dropped from in/, %d failed, originals in the vault%s, %d left in the vault inbox, %d project(s) "
            "skipped while their import runs, %d error(s)"
            % (stamp, looked, taken + redone, trusted, " into " + ", ".join(into) if into else "", dropped,
               nocopy + bad_again, " (%s: awb import CODE --redo-list)" % ", ".join(broke) if broke else "", left,
               skipped, errors)
            + (", %d put again after a failed import and run again from the vault" % (redone + bad_again)
               if redone + bad_again else "")
            + (", %d changed in in/ since the fetch and kept for the next run" % changed if changed else "")
            + (", %d kept in in/: the import to run again for it holds no such file (awb import CODE --redo-list)"
               % kept_again if kept_again else "")
            + (", %d duplicate(s) by content not imported again (%d already in the project, %d twice in one "
               "upload, %d of a failed file run again from the vault)"
               % (sum(dup.values()), dup["known"], dup["batch"], dup["again"]) if sum(dup.values()) else "")
            + ("; errors: " + ", ".join(failed) if failed else ""))
    return importcmd.EXIT_ERROR if errors else importcmd.EXIT_OK
