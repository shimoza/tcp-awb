"""The redo of a copy after an intake fix, by itself (decision U1, the owner's yes of 2026-12-21).

The UX review of 2026-12-21 found the owner as the test loop of every intake fix: a name-finder fix was live 19
minutes after its ask, but the copy kept the name for 8.5 hours, because the dry run of the file and the redo of its
import ran only in his own terminal. Now the owner's timer awb-import-auto does both, after the deploy's own dry run
(awb/importauto.py):

1. It finds the development asks (awb/devask.py) that a deploy closed in the last WINDOW_DAYS days (state closed with
   the release that made them live) and whose text names a file id of an intake copy, F-XXXX. Each ask and release
   is handled once: the vault file STATE_NAME remembers it.
2. For the file ids of one ask it runs the dry run of the release now live (`awb import CODE --dry-failed --file F`,
   awb/dryfailed.py), which writes the dry report into the outbox as the owner's run does.
3. A file is redone only when its row of that report reads `ok` with no class of the final check and no class
   replaced then is replaced less now (a drop can be a name the wipe misses now); a file that had a copy needs the
   counts of its import, a file that had none (failed, withheld) has nothing to compare.
   Then the redo of exactly that import stamp runs for exactly these file ids (`awb import CODE --redo STAMP`, the
   other files of the import stay as they are). Otherwise the copy is left as it is and the reason is recorded.
4. Each file gets one line in the log of the timer, one row in STATE_NAME (the console field import_redone, the notes
   of `awb owner status` and of the 08:00 mail for NOTE_HOURS hours) and, when its copy was rebuilt, one note from
   development in the project (awb/devnote.py) that the copy was rebuilt and is taken into input/ again.

No model is in it and no session runs it: the dry run and the redo refuse the work user and an assistant session,
and the originals stay in the vault. Lines and rows carry codes, file ids, stamps, counts and fixed words only.
"""
from __future__ import annotations

import contextlib
import io
import os
import re
import subprocess
from datetime import datetime, timedelta
from pathlib import Path

from awb import config
from awb.redolog import (FILE_ID_RE, LEFT, REDONE, _RELEASE_RE, _WORD_RE, _iso, _now, _write_state, line,
                         read_state)

WINDOW_DAYS = 3
"""An ask closed longer ago than this is not tried: the first run after this change touches no old copy."""
RUN = subprocess.run
"""The runner of the note as the work user; a test replaces it."""
NOTE_TITLE = "copy %s rebuilt after release %s"
NOTE_TEXT = ("The intake fix of release %s (your development ask %s) held in the dry run of %s: the counts of its "
             "import stayed and the final check found nothing, so the owner's import unit rebuilt its copy from the "
             "original in the vault (import %s). The new copy is in the outbox and the notice new input says so: "
             "`awb inbox take --outbox` takes it into input/. Check it before you use it again.")


# --------------------------------------------------------------------------- the asks a deploy closed


def released_asks(p: config.Paths, now: datetime | None = None) -> list[dict]:
    """The development asks a deploy closed in the last WINDOW_DAYS days whose text names file ids: {handle,
    project, release, files}, oldest first. Read as the owner; an unreadable ask is left out."""
    from awb import devask

    now = _now(now)
    out = []
    try:
        with devask._notices_directory(p) as directory:
            names = sorted(os.listdir(directory))
            for name in names:
                if not devask.FILE_RE.fullmatch(name):
                    continue
                try:
                    content = devask._bytes(Path(name), dir_fd=directory)
                    data = devask.read(p.shared / devask.FOLDER / name, text=content)
                except (devask.AskError, OSError, UnicodeError):
                    continue
                release = data.get("release")
                if data["state"] != "closed" or not isinstance(release, str) or not _RELEASE_RE.fullmatch(release):
                    continue
                try:
                    answered = datetime.fromisoformat(str(data.get("answered")))
                except ValueError:
                    continue
                if answered.utcoffset() is None or now - answered > timedelta(days=WINDOW_DAYS):
                    continue
                files = sorted(set(FILE_ID_RE.findall(content.partition("\n")[2])))
                if files:
                    out.append({"handle": name[:-3], "project": data["project"], "release": release,
                                "files": files, "answered": answered})
    except (OSError, devask.AskError):
        return out
    return sorted(out, key=lambda a: (a["answered"], a["handle"]))


# --------------------------------------------------------------------------- the verdict on a dry report row


def _plain(cell: str) -> dict[str, int]:
    out: dict[str, int] = {}
    for part in (cell or "").split(", "):
        word, _, n = part.strip().rpartition(" ")
        if word and n.isdigit():
            out[word] = out.get(word, 0) + int(n)
    return out


def verdict(row: dict | None) -> str | None:
    """None when the dry run of a file allows its redo; else the reason in fixed words and counts."""
    if row is None:
        return "not in the dry run (no original in the vault or another project)"
    if row["would"] != "ok":
        return "dry run says %s" % row["would"]
    if row["check"] not in ("-", ""):
        return "final check finds %s" % row["check"]
    if row["before"] in ("-", ""):
        if row["was"] == "imported":
            return "counts of its import unknown"
        return None                       # no copy before (failed, withheld): nothing a redo could take away
    then, now = _plain(row["before"]), _plain(row["replaced"])
    down = sorted(cls for cls, n in then.items() if now.get(cls, 0) < n)
    if down:
        return "replaced less now (%s)" % ", ".join("%s %d to %d" % (c, then[c], now.get(c, 0)) for c in down)
    return None


# --------------------------------------------------------------------------- one run of the timer


def _clean_word(text: str) -> str:
    text = re.sub(r"[^a-z0-9 ,._()-]", "", str(text).lower())[:100].strip()
    return text if _WORD_RE.fullmatch(text) else "unknown"


def run(p: config.Paths, now: datetime | None = None, log=print) -> int:
    """The owner timer's part: every new released ask with file ids, dry run first, the redo only on a clean dry
    row. `log(line)` gets one line per file. Returns the number of copies rebuilt. Refused on the work side."""
    from awb import vault

    if config.is_work_user() or vault.in_assistant_session():
        return 0
    now = _now(now)
    asks = released_asks(p, now)
    if not asks:
        return 0
    state = read_state(p)
    done = set(state["done"])
    redone = 0
    for ask in asks:
        key = "%s@%s" % (ask["handle"], ask["release"])
        if key in done:
            continue
        rows = _one_ask(p, ask, now, log)
        redone += sum(1 for r in rows if r["result"] == REDONE)
        state["rows"].extend(rows)
        state["done"].append(key)
        done.add(key)
        try:
            _write_state(p, state, now)
        except OSError as err:
            log("redo after ask %s: state not written (%s)" % (ask["handle"], type(err).__name__))
    return redone


def _one_ask(p: config.Paths, ask: dict, now: datetime, log) -> list[dict]:
    from awb import dryfailed

    code, release, short = ask["project"], ask["release"], ask["release"][:7]

    def row(fid, stamp, result, why):
        return {"project": code, "stamp": stamp, "file": fid, "at": _iso(now), "result": result,
                "why": _clean_word(why), "ask": ask["handle"], "release": release}

    lines: list[str] = []
    try:
        written = dryfailed.run(p, code, files=list(ask["files"]), release=release,
                                now=now.astimezone().replace(tzinfo=None), say=lines.append)
    except Exception as err:  # noqa: BLE001  a dry run that cannot run leaves every copy as it is
        out = [row(fid, "-", LEFT, "dry run did not run (%s)" % type(err).__name__.lower()) for fid in ask["files"]]
        for r in out:
            _say(log, r)
        return out
    found: dict[str, dict] = {}
    for folder, path in written.items():
        try:
            _head, got = dryfailed.parse(dryfailed._read(path))
        except OSError:
            continue
        for r in got:
            if r["project"] in (code, "-"):
                found[r["file"]] = dict(r, folder=folder)
    out: list[dict] = []
    todo: dict[str, list[str]] = {}
    for fid in ask["files"]:
        r = found.get(fid)
        why = verdict(r)
        if why:
            out.append(row(fid, r["stamp"] if r else "-", LEFT, why))
        else:
            todo.setdefault((r["folder"], r["stamp"]), []).append(fid)
    for (folder, stamp), fids in sorted(todo.items()):
        out.extend(_redo(p, code, folder, stamp, fids, short, row))
    for r in out:
        _say(log, r)
        if r["result"] == REDONE:
            _note(p, code, r, short, log)
    return out


def _redo(p: config.Paths, code: str, folder: str, stamp: str, fids: list[str], short: str, row) -> list[dict]:
    """The redo of import `stamp` for `fids` alone. A file counts as rebuilt only when the newest row of its intake
    log is a new one with a copy."""
    from awb import importcmd, importfail

    before = len(importfail.read(p, folder))
    quiet_out, quiet_err = io.StringIO(), io.StringIO()
    try:
        with contextlib.redirect_stdout(quiet_out), contextlib.redirect_stderr(quiet_err):
            rc = importcmd.run(p, code, [], redo=stamp, tty=False, auto=True, only=fids)
    except Exception as err:  # noqa: BLE001  a refused redo leaves the copies as they are
        return [row(fid, stamp, LEFT, "redo refused (%s)" % type(err).__name__.lower()) for fid in fids]
    failed = set(importcmd.LAST_FAILED)
    newest = {r["file"]: r for r in importfail.read(p, folder)[before:]}
    out = []
    for fid in fids:
        if fid in failed:
            out.append(row(fid, stamp, LEFT, "redo failed"))
        elif rc != importcmd.EXIT_OK or newest.get(fid, {}).get("copy") != "yes":
            out.append(row(fid, stamp, LEFT, "redo wrote no copy (exit %d)" % rc))
        else:
            out.append(row(fid, stamp, REDONE, "dry run ok on release %s" % short))
    return out


def _say(log, r: dict) -> None:
    log(line(r))


def _note(p: config.Paths, code: str, r: dict, short: str, log) -> None:
    """The note from development into the project (awb/devnote.py). The owner may not write into a project folder of
    the sealed host: then the note goes through `awb projects note` as the work user, as the deploy closes an ask."""
    from awb import devnote

    title, text = NOTE_TITLE % (r["file"], short), NOTE_TEXT % (short, r["ask"], r["file"], r["stamp"])

    def lost(why: str) -> None:
        # neither the note nor the work user's way: the sessions are told by a notice of codes in the shared side,
        # which the unit of the sealed host can write (its note never arrived: the project folders are read-only
        # for it and it gains no privilege)
        try:
            devnote.post_redo(p, code, r["file"], short, r["ask"], r["stamp"])
            log("%s %s: the sessions are told by a notice, the note is not in the project (%s)"
                % (code, r["file"], why))
        except Exception:  # noqa: BLE001  the copy stands; the project sees the notice new input
            log("%s %s: note to the project not written (%s)" % (code, r["file"], why))

    try:
        devnote.write(p, code, title, text)
        return
    except devnote.NoteError as err:
        work = config.work_user()
        if not work or "work user" not in str(err):
            lost(type(err).__name__)
            return
    except Exception as err:  # noqa: BLE001  the copy stands; the project sees the notice new input
        lost(type(err).__name__)
        return
    awb_bin = "/usr/local/bin/awb" if os.path.exists("/usr/local/bin/awb") else "awb"
    try:
        res = RUN(["sudo", "-n", "-u", work, "-H", awb_bin, "projects", "note", code, "--title", title, "-"],
                  input=text, text=True, cwd="/", stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=120)
        ok = res.returncode == 0
    except (OSError, subprocess.SubprocessError):
        ok = False
    if not ok:
        lost("the work user did not take it")
