"""The exit check of WinLab (finding F5 of the review of 2026-11-26): what a session sends to a lab machine.

A lab laptop has the public internet, so a `put` plus a `run` is a way out of the host that the egress filter does
not see. The text of every `run` and `start`, every path that goes to the machine and every text file of a `put` get
the check of a public exit before they go: the gate's scan with the register of the vault, the classes name, secret,
private key and token, the identifier class left out (`gate.EXIT_FREE`). It is the check of `awb lab obs link`
(awb/tcp/labobs.py `_exit_check`). The owner's word of 2026-11-28, "журнал и проверка": the check and the journal are
live for put and run; a get and the images stay unchecked.

The lab broker (awb/tcp/winbroker.py) runs it, because the broker is the boundary: a session holds its key token and
can speak to the socket with a client of its own. The session (awb/winlabsession.py) runs it too, for a plain
refusal before anything is opened. One module both import at the top, so a change here restarts the broker with the
deploy.

What a put is judged by (attacker review of 2026-11-28, F1): the bytes that arrive and their real offset, never a
size the caller declares and never the name of the file.
- A text in UTF-16 (a byte order mark, or a NUL in every second byte, as Windows PowerShell 5 writes a file) is
  decoded and scanned like any text.
- A put whose first chunk is opaque by its bytes (a NUL byte in the first 8 KB, the magic of a PDF, a ZIP or a gzip
  file) is not read: `exit=opaque`.
- The first `gate.TEXT_LIMIT` bytes (8 MiB) of every other put are scanned, chunk by chunk, each with the last bytes
  of the chunk before it. What lies after them is not read: `exit=large`.
- A chunk under the limit whose put the broker does not know (its state is gone, or the chunk is not the next one)
  is refused: the put starts again at offset 0. A chunk is never judged alone.
So the put check stops an accident and a plain copy. It does not stop a payload that is encoded, packed, padded
past 8 MiB or made opaque with one byte; the journal of the broker records the size and the SHA-256 of what went.
A `get` is never checked for its content. The refusal names the class, never the text.

A scan of more than INLINE bytes runs in a process of its own (F4): the broker serves every project from one
process, and a scan of 8 MiB takes about a minute. One such scan runs per project and SCANS at a time for all.

Standard library only.
"""
from __future__ import annotations

import os
import re
import subprocess
import sys
import threading
import time
from pathlib import Path

from awb.winlab import WinlabError

PART = ".awb-part"
OVERLAP = 64 * 1024
"""Bytes of the chunk before that are scanned again with a chunk: a name, a key pair or a private key block on the
border of two chunks is whole in one scan."""
MAX_PUTS = 64
"""Puts of one project the broker remembers; the oldest of that project goes first, so no project can push out the
state of another (F1)."""
PUT_AGE = 86400.0
INLINE = 64 * 1024
"""Bytes the broker scans in its own thread; more goes to a worker process (F4)."""
SCANS = 2
"""Worker scans at a time for all projects; each project runs one."""
SCAN_TIMEOUT = 900
UTF16_PROBE = 8192
CHECKED, OPAQUE, LARGE = "checked", "opaque", "large"
FOUND_LINE = "the exit check found %s in %s: nothing was sent"
FOUND_PATTERN = r"the exit check found [a-z, -]{1,80} in the (?:command|file|path): nothing was sent"
CANNOT_LINE = "the exit check cannot run: nothing was sent"
LOST_LINE = "the lab broker does not hold the state of this put: the same put again starts at its beginning"
COMMAND, FILE, PATH = "the command", "the file", "the path"
LINES = (CANNOT_LINE, LOST_LINE)
"""The fixed refusal lines of the exit check that a client hands on as they are, beside FOUND_PATTERN."""


class ExitRefused(WinlabError):
    """The exit check found something or could not run. The line names the class, never the text."""


class Lost(ExitRefused):
    """A chunk under the limit of a put whose state the broker does not hold."""


def limit() -> int:
    from awb import gate

    return gate.TEXT_LIMIT


def opaque(data: bytes) -> bool:
    """The gate's rule for bytes that are not text: a NUL byte in the first 8 KB or the magic of a PDF, a ZIP or a
    gzip file. The name of the file is not asked: the sender chooses it."""
    from awb import gate

    return gate.is_opaque("", data)


def utf16(data: bytes) -> str | None:
    """"le" or "be" when `data` is the start of a UTF-16 text (its byte order mark, or a NUL in nearly every second
    byte and nearly none between them), else None."""
    if data[:2] == b"\xff\xfe":
        return "le"
    if data[:2] == b"\xfe\xff":
        return "be"
    probe = data[:UTF16_PROBE]
    half = len(probe) // 2
    if half < 2:
        return None
    even = probe[0:half * 2:2].count(0)
    odd = probe[1:half * 2:2].count(0)
    if odd * 10 >= half * 8 and even * 10 <= half * 2:
        return "le"
    if even * 10 >= half * 8 and odd * 10 <= half * 2:
        return "be"
    return None


def as_text(data: bytes, kind: str | None, first: int = 0, cut: bool = False) -> bytes:
    """The bytes to scan of `data`, which starts at byte `first` of its file: a UTF-16 text (`kind`) as UTF-8, from
    its next whole unit; other bytes without the half of a UTF-8 character at their end and, after a `cut`, at
    their front."""
    if kind:
        return data[first % 2:].decode("utf-16-" + kind, "replace").encode("utf-8")
    return _whole(data, cut)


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


def found_in_process(data: bytes, register_path: Path | None) -> list[str]:
    """`found` in a process of its own, so a long scan does not hold the threads of the broker (F4). The bytes go
    on its standard input after one line with the register path; it prints the classes. Raises ExitRefused when it
    cannot run or does not end in SCAN_TIMEOUT seconds."""
    import awb

    head = (str(register_path) if register_path is not None else "").encode("utf-8") + b"\n"
    env = {"PATH": "/usr/bin:/bin", "LANG": "C.UTF-8", "PYTHONPATH": str(Path(awb.__file__).resolve().parent.parent)}
    for key in ("AWB_CONF", "AWB_CHECK_SOCKET", "AWB_VAULT", "AWB_SHARED", "AWB_PROJECTS", "AWB_KB"):
        if key in os.environ:
            env[key] = os.environ[key]
    try:
        code = "from awb import winlabexit; raise SystemExit(winlabexit._worker())"
        r = subprocess.run([sys.executable, "-c", code], input=head + data, capture_output=True,
                           timeout=SCAN_TIMEOUT, check=False, env=env)
    except (OSError, subprocess.TimeoutExpired):
        raise ExitRefused(CANNOT_LINE) from None
    lines = r.stdout.decode("ascii", "replace").split()
    good = bool(lines) and lines[-1] == "done" and all(re.fullmatch(r"[a-z-]{1,20}", x) for x in lines)
    if r.returncode != 0 or not good:
        raise ExitRefused(CANNOT_LINE)
    return sorted(lines[:-1])


def _worker() -> int:
    """The other side of `found_in_process`."""
    raw = sys.stdin.buffer.read()
    head, _, data = raw.partition(b"\n")
    try:
        classes = found(data, Path(head.decode("utf-8")) if head else None)
    except ExitRefused:
        return 3
    sys.stdout.write("".join(c + "\n" for c in classes) + "done\n")
    return 0


class Scans:
    """The scans of one broker: a small text in the calling thread, a larger one in a worker process, one at a time
    per project and SCANS at a time for all, so a session that sends megabytes of text slows its own calls."""

    def __init__(self, inline=None, worker=None):
        self.inline = inline or (lambda data, register: found(data, register))
        self.worker = worker or (lambda data, register: found_in_process(data, register))
        self.all = threading.BoundedSemaphore(SCANS)
        self.lock = threading.Lock()
        self.projects: dict[str, threading.Lock] = {}

    def found(self, project: str, data: bytes, register_path: Path | None) -> list[str]:
        if len(data) <= INLINE:
            return self.inline(data, register_path)
        with self.lock:
            own = self.projects.setdefault(project, threading.Lock())
        with own, self.all:
            return self.worker(data, register_path)

    def check(self, project: str, data: bytes, register_path: Path | None, what: str) -> None:
        refuse(self.found(project, data, register_path), what)


def refuse(classes: list[str], what: str) -> None:
    if classes:
        raise ExitRefused(FOUND_LINE % (", ".join(classes), what))


def check(data: bytes, register_path: Path | None, what: str = COMMAND) -> None:
    """Raise ExitRefused when `data` carries a class of the exit check."""
    refuse(found(data, register_path), what)


def whole_file(data_fn, size: int, register_path: Path | None) -> str:
    """The check of a whole file of `size` bytes before a put, by the rules of the broker: CHECKED, OPAQUE or LARGE
    (its first 8 MiB were scanned, the rest not). `data_fn(n)` gives its first n bytes."""
    head = data_fn(min(size, limit()))
    kind = utf16(head)
    if kind is None and opaque(head):
        return OPAQUE
    check(as_text(head, kind), register_path, FILE)
    return LARGE if size > limit() else CHECKED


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
    """What the broker knows of the puts that run: per project, machine and path the offset the next chunk has, how
    its first chunk read (opaque, UTF-16) and the last bytes that went. `chunk` judges one chunk and gives the
    state to keep; the broker calls `keep` after the chunk is on the machine, so a chunk that is sent again is
    judged with the same state. The key starts with the project code."""

    def __init__(self, clock=time.monotonic):
        self.clock = clock
        self.lock = threading.Lock()
        self.puts: dict[tuple, dict] = {}

    def chunk(self, key: tuple, offset: int, data: bytes, scan) -> tuple[str, dict]:
        """(CHECKED, OPAQUE or LARGE, the state to keep) for the chunk `data` at `offset` of the put `key`.
        `scan(bytes)` gives the classes found. Raises ExitRefused: a class found, or a chunk under the limit of a
        put whose state is not here."""
        top = limit()
        end = offset + len(data)
        with self.lock:
            state = self.puts.get(key) if offset else None
        if state is not None and state["next"] != offset:
            state = None
        if offset and state is None:
            if offset < top:
                raise Lost(LOST_LINE)
            return LARGE, {"next": end, "opaque": False, "utf16": None, "tail": b"", "at": self.clock()}
        if offset:
            is_opaque, kind = state["opaque"], state["utf16"]
        else:
            kind = utf16(data)
            is_opaque = kind is None and opaque(data)
        tail = b""
        if is_opaque:
            mode = OPAQUE
        elif offset >= top:
            mode = LARGE
        else:
            mode = CHECKED
            before = state["tail"] if state is not None else b""
            joined = before + data[:top - offset]
            refuse(scan(as_text(joined, kind, offset - len(before), bool(offset))), FILE)
            tail = joined[-OVERLAP:]
        return mode, {"next": end, "opaque": is_opaque, "utf16": kind, "tail": tail, "at": self.clock()}

    def keep(self, key: tuple, state: dict) -> None:
        with self.lock:
            self.puts[key] = state
            now = self.clock()
            for old in [k for k, s in self.puts.items() if now - s["at"] > PUT_AGE]:
                del self.puts[old]
            own = [k for k in self.puts if k[0] == key[0]]
            while len(own) > MAX_PUTS:
                oldest = min(own, key=lambda k: self.puts[k]["at"])
                own.remove(oldest)
                del self.puts[oldest]

    def drop(self, key: tuple) -> None:
        with self.lock:
            self.puts.pop(key, None)

    def known(self, key: tuple) -> bool:
        with self.lock:
            return key in self.puts
