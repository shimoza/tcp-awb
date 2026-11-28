"""The exit check of WinLab (finding F5 of the review of 2026-11-26): what a session sends to a lab machine.

A lab laptop has the public internet, so a `put` plus a `run` is a way out of the host that the egress filter does
not see. The text of every `run` and `start` and every text file of a `put` get the check of a public exit before
they go: the gate's scan with the register of the vault, the classes name, secret, private key and token, the
identifier class left out (`gate.EXIT_FREE`). It is the check of `awb lab obs link` (awb/tcp/labobs.py
`_exit_check`).

The lab broker (awb/tcp/winbroker.py) runs it, because the broker is the boundary: a session holds its key token and
can speak to the socket with a client of its own. The session (awb/winlabsession.py) runs it too, for a plain
refusal before anything is opened. One module both import at the top, so a change here restarts the broker with the
deploy.

What is not read: a file the gate calls opaque (a NUL byte in the first 8 KB, the magic of a PDF, a ZIP or a gzip
file, the suffix of a document, an archive or an image) and a file over `gate.TEXT_LIMIT` (8 MiB). They pass and the
journal of the broker says so (`exit=opaque`, `exit=large`) with the size and the SHA-256 of what went. A payload
that is encoded, packed or padded is therefore not stopped here; a `get` is never checked. The refusal names the
class, never the text.

Standard library only.
"""
from __future__ import annotations

import threading
import time
from pathlib import Path

from awb.winlab import WinlabError

PART = ".awb-part"
OVERLAP = 64 * 1024
"""Bytes of the chunk before that are scanned again with a chunk: a name, a key pair or a private key block on the
border of two chunks is whole in one scan."""
MAX_PUTS = 256
"""Puts the broker remembers; the oldest goes first."""
PUT_AGE = 86400.0
CHECKED, OPAQUE, LARGE = "checked", "opaque", "large"
FOUND_LINE = "the exit check found %s in %s: nothing was sent"
FOUND_PATTERN = r"the exit check found [a-z, -]{1,80} in the (?:command|file): nothing was sent"
CANNOT_LINE = "the exit check cannot run: nothing was sent"
COMMAND, FILE = "the command", "the file"


class ExitRefused(WinlabError):
    """The exit check found something or could not run. The line names the class, never the text."""


def limit() -> int:
    from awb import gate

    return gate.TEXT_LIMIT


def opaque(label: str, data: bytes) -> bool:
    """The gate's own rule for a file that is not text; `label` is the name of the file, for its suffix."""
    from awb import gate

    return gate.is_opaque(label, data)


def label_of(winpath: str) -> str:
    """The file name of a path on the machine, without the suffix of a part."""
    name = winpath.replace("/", "\\").rsplit("\\", 1)[-1]
    return name[:-len(PART)] if name.endswith(PART) else name


def found(data: bytes, register_path: Path | None) -> list[str]:
    """The classes the exit check finds in `data`. Raises ExitRefused when the check cannot run (a broken register,
    a name check that does not answer). Without a register path (a host with no vault) only the secret classes
    run."""
    from awb import gate, labsecrets

    if not data:
        return []
    try:
        matcher = gate._load_matcher(register_path)
        hits = gate._scan_decoded("winlab", data, matcher, classes=frozenset(labsecrets.GATE_CLASSES))
    except Exception:
        raise ExitRefused(CANNOT_LINE) from None
    return sorted({f.cls for f in hits} - gate.EXIT_FREE)


def check(data: bytes, register_path: Path, what: str = COMMAND) -> None:
    """Raise ExitRefused when `data` carries a class of the exit check."""
    classes = found(data, register_path)
    if classes:
        raise ExitRefused(FOUND_LINE % (", ".join(classes), what))


def check_file(name: str, data_fn, size: int, register_path: Path) -> str:
    """The check of a whole file of `size` bytes before a put: CHECKED, OPAQUE or LARGE. `data_fn(n)` gives its
    first n bytes; a file over the limit is not read, an opaque one only for its first bytes."""
    if size > limit():
        return LARGE
    data = data_fn(size)
    if opaque(name, data):
        return OPAQUE
    check(data, register_path, FILE)
    return CHECKED


def _whole(data: bytes, cut_front: bool) -> bytes:
    """`data` without the half of a UTF-8 character at its end (it comes again with the next chunk) and, after a
    cut, at its front: a chunk border inside a character must not make the scan read the chunk twice (the gate
    scans bytes that are not UTF-8 in two decodings)."""
    start, end = 0, len(data)
    if cut_front:
        while start < min(3, end) and 0x80 <= data[start] <= 0xBF:
            start += 1
    i = end - 1
    while i >= start and end - i < 4 and 0x80 <= data[i] <= 0xBF:
        i -= 1
    if i >= start and data[i] >= 0xC0:
        need = 2 if data[i] < 0xE0 else 3 if data[i] < 0xF0 else 4
        if end - i < need:
            end = i
    return data[start:end]


class Puts:
    """What the broker knows of the puts that run: per project, machine and path the offset the next chunk has,
    whether the first chunk was opaque and the last bytes that went. `chunk` judges one chunk and gives the state
    to keep; the broker calls `keep` after the chunk is on the machine, so a chunk that is sent again is judged
    with the same state."""

    def __init__(self, clock=time.monotonic):
        self.clock = clock
        self.lock = threading.Lock()
        self.puts: dict[tuple, dict] = {}

    def chunk(self, key: tuple, winpath: str, offset: int, data: bytes, total: int | None,
              register_path: Path) -> tuple[str, dict]:
        """(CHECKED, OPAQUE or LARGE, the state to keep) for the chunk `data` at `offset` of the put `key`.
        `total` is the size of the whole file as the caller declared it, None when it did not. Raises ExitRefused."""
        label = label_of(winpath)
        with self.lock:
            state = self.puts.get(key) if offset else None
        if state is not None and state["next"] != offset:
            state = None
        is_opaque = state["opaque"] if state is not None else opaque(label, data)
        end = offset + len(data)
        tail = b""
        front = winpath.encode("utf-8", "replace") + b"\n" if offset == 0 else b""
        if is_opaque or end > limit() or (total is not None and total > limit()):
            mode = OPAQUE if is_opaque else LARGE
            check(front, register_path, FILE)
        else:
            mode = CHECKED
            before = state["tail"] if state is not None else b""
            joined = before + data
            check(front + _whole(joined, bool(offset)), register_path, FILE)
            tail = joined[-OVERLAP:]
        return mode, {"next": end, "opaque": is_opaque, "tail": tail, "at": self.clock()}

    def keep(self, key: tuple, state: dict) -> None:
        with self.lock:
            self.puts[key] = state
            now = self.clock()
            for old in [k for k, s in self.puts.items() if now - s["at"] > PUT_AGE]:
                del self.puts[old]
            while len(self.puts) > MAX_PUTS:
                del self.puts[min(self.puts, key=lambda k: self.puts[k]["at"])]

    def drop(self, key: tuple) -> None:
        with self.lock:
            self.puts.pop(key, None)

    def known(self, key: tuple) -> bool:
        with self.lock:
            return key in self.puts
