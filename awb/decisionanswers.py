"""His answers to the open decisions of the build diary (build/OPEN.md), given on the owner console.

The console service (awb/tcp/web/open_decisions.py, the owner user) may not write into the repository, so an answer
is one line of `decision-answers.jsonl` in its own state folder (mode 600, appended and never rewritten, so it is the
log of the answers too):

    {"digest": "<owneranswer.item_hash of the entry>", "handle": "open-417", "word": "owner's word: \\"default\\", TIME"}

The digest names the entry as he read it: an entry rewritten later has another one and asks him again. The steering
session applies an answer, copies the word line into the entry and settles it.
"""
from __future__ import annotations

import fcntl
import json
import os
import re
import stat
from pathlib import Path

from awb import jsonlimit, ownerword

FILE = Path("/var/lib/awb-materials/decision-answers.jsonl")   # StateDirectory= of awb-materials.service, the owner's
ENV = "AWB_DECISION_ANSWERS"                                    # another file for the tests
MAX_BYTES = 1024 * 1024
DIGEST_RE = re.compile(r"[0-9a-f]{16}")
HANDLE_RE = re.compile(r"open-[1-9][0-9]{2,4}")


class AnswersError(Exception):
    """The file cannot be read or trusted; no path and no content in the message."""


def path() -> Path:
    return Path(os.environ.get(ENV) or FILE)


def _rows(raw: bytes) -> dict[str, dict]:
    if len(raw) > MAX_BYTES:
        raise AnswersError("the answers are too large")
    out: dict[str, dict] = {}
    try:
        for line in raw.decode("utf-8").splitlines():
            row = jsonlimit.loads(line)
            if (set(row) != {"digest", "handle", "word"} or not DIGEST_RE.fullmatch(row["digest"])
                    or not HANDLE_RE.fullmatch(row["handle"]) or not ownerword.LINE_RE.fullmatch(row["word"])):
                raise ValueError("shape")
            out.setdefault(row["digest"], row)
    except (ValueError, TypeError, AttributeError, KeyError, RecursionError):
        raise AnswersError("the answers have an unexpected shape") from None
    return out


def _read(fd: int) -> bytes:
    if not stat.S_ISREG(os.fstat(fd).st_mode):
        raise AnswersError("the answers are no regular file")
    os.lseek(fd, 0, os.SEEK_SET)
    raw = b""
    while len(raw) <= MAX_BYTES:
        chunk = os.read(fd, 1 << 16)
        if not chunk:
            break
        raw += chunk
    return raw


def load(file: Path | None = None) -> dict[str, dict]:
    """{digest: row} of every answer; {} while there is no file. AnswersError when it cannot be read or trusted."""
    try:
        fd = os.open(file or path(), os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK | os.O_CLOEXEC)
    except FileNotFoundError:
        return {}
    except OSError:
        raise AnswersError("the answers cannot be read") from None
    try:
        return _rows(_read(fd))
    except OSError:
        raise AnswersError("the answers cannot be read") from None
    finally:
        os.close(fd)


def record(digest: str, handle: str, words: str, file: Path | None = None, now=None) -> tuple[dict, bool]:
    """(the row, True when it is new): append his WORDS for the entry with DIGEST once, across threads and
    processes. An entry answered before keeps its first answer."""
    row = {"digest": digest, "handle": handle, "word": ownerword.stamp(words, now)}
    try:
        fd = os.open(file or path(), os.O_RDWR | os.O_APPEND | os.O_CREAT | os.O_NOFOLLOW | os.O_NONBLOCK
                     | os.O_CLOEXEC, 0o600)
    except OSError:
        raise AnswersError("the answers cannot be written") from None
    try:
        fcntl.flock(fd, fcntl.LOCK_EX)
        known = _rows(_read(fd))
        if digest in known:
            return known[digest], False
        line = (json.dumps(row, sort_keys=True) + "\n").encode("utf-8")
        _rows(line)
        end = os.fstat(fd).st_size
        if os.write(fd, line) != len(line):
            os.ftruncate(fd, end)
            raise AnswersError("the answer could not be written")
        os.fsync(fd)
        return row, True
    except OSError:
        raise AnswersError("the answer could not be written") from None
    finally:
        os.close(fd)
