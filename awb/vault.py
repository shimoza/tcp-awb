"""The vault: encryption at rest, the vault daemon and its clients.

Encryption. gpg symmetric AES256 through subprocess, always with --batch --pinentry-mode loopback
--no-symkey-cache and a private homedir (`<vault>/.gnupg`, mode 700). The passphrase goes through its own pipe
(--passphrase-fd with pass_fds), the data through standard input and output. No plaintext temporary file is
ever written. An explicit s2k count keeps gpg from starting an agent of its own.

The daemon (`awb vault serve`, run as the owner) listens on two unix sockets, one JSON object per line and one
answer per request:

    admin socket  <vault>/admin.sock, mode 600, peer uid must be the daemon's own uid
                  ping, unlock, lock, status, register_load, register_save, seal_file, open_file, reload
    check socket  /run/awb/check.sock, mode 660, the group of the daemon process
                  ping, check, pin, revision (an opaque register mark, so a caller keeps verdicts per mark),
                  handles (start, length and token of each registered bucket name, awb/handles.py)

`reload` (T2, `awb vault reload`, what `awb deploy` runs after a code update) hands the daemon to a new process of
the installed code without a lock: the daemon starts `awb vault serve --takeover FD` itself, passes it the two
listening sockets and an anonymous socket pair, and sends the state, the lock time and the passphrase as one line
on that pair. The new process unlocks in memory, answers ok, starts accepting on `go`, and the old one tells
systemd the new main pid and leaves without removing the socket files. During the hand-over the writing admin ops
answer `busy`; ping, status, check, register_load and open_file keep answering. Anything that fails leaves the old
daemon serving, unlocked. A stop, a crash and a reboot still lock the vault.

States: `plain` (no register.tsv.gpg: the plaintext register is used without unlock), `locked` (the encrypted
register exists and no passphrase is in memory) and `unlocked`. The daemon remembers since when it is locked (UTC,
SINCE_FORMAT) and says so in the `locked` answer of a check (`since`), in `ping` and in `status`; an unlock clears
it. A check answers start, length and class per hit and nothing else; the check socket never sees a code, a form or
a count of forms. Every check request is logged to `<vault>/log/checks-YYYY-MM.tsv` with time, peer uid
(SO_PEERCRED), text length, hit count and result, never the text. Requests on the check socket are limited per peer
uid; a connection that gets the answer "rate" is closed. Each socket has its own cap of open connections (the check
socket also per peer uid) and every connection has a maximum lifetime, so that no load on the check socket can lock
the owner out of the admin socket. A text larger than one request is checked in overlapping chunks (`check_remote`).

`vault_lock` holds the vault for one intake or one encryption, so that no intake writes a plaintext original
while `awb vault encrypt` runs.

Nothing here puts a passphrase, a form, a code or a path of the vault into a message, a log line or an answer
of the check socket. No file, argument, log line or environment ever carries the passphrase: it lives in the
daemon's memory, reaches gpg on a pipe of its own and a successor on the socket pair the daemon made itself.

The client of both sockets is awb/vault_client.py; the sockets of a daemon and the hand-over, which the key service
shares, are awb/handover.py (F1 step 7). Every name of theirs is still reached through this module (awb/parts.py).
"""
from __future__ import annotations

import base64
import fcntl
import getpass
import hashlib
import hmac
import json
import os
import re
import secrets
import signal
import socket
import stat
import subprocess
import sys
import threading
import time
from collections import deque
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path

from awb import check, codes, config, fplearn, parts, register, safefile
from awb.handover import (HANDOVER_DEADLINE, RELOAD_CLIENT_TIMEOUT, _adopt, _bind, _inherited, _Pair, _peer_uid,
                          end_conn, hand_over, no_dump, release_path, sd_notify)
from awb.matcher import Matcher
from awb.vault_client import (MAX_REQUEST, SINCE_FORMAT, VaultError, VaultUnavailable, admin_call, locked_line,
                              since_or_none)
from awb import jsonlimit

GPG = "gpg"
S2K_COUNT = 65011712
"""Iterations of the passphrase hash. 65536 or more: below that gpg asks an agent to calibrate it."""
GPG_TIMEOUT = 300

READ_TIMEOUT = 10.0
"""Seconds the daemon waits for one complete request on a connection."""
MAX_CONNECTION_SECONDS = 120.0
"""Seconds a connection may stay open at all, however often it sends a request."""
RATE_LIMIT = 600
RATE_WINDOW = 60.0
RATE_BYTES = 16 * 1024 * 1024
"""Bytes of requests one uid may send per window: a request that packs a dictionary into one line spends its
share by size, not only one token (the review of 2026-09-27)."""
MAX_CHECK_CHARS = 700_000
"""Characters one check may carry; the client sends a long text in pieces below that."""
MAX_CONCURRENT_SCANS = 2
"""Scans of the check socket that run at once; the rest wait, so that the admin socket is never starved."""
SCAN_WAIT = 5.0
"""At most RATE_LIMIT requests per RATE_WINDOW seconds per peer uid on the check socket. A connection that gets
the answer "rate" is closed."""
MAX_CONNECTIONS = 64
"""Open connections of the check socket. The admin socket counts its own (MAX_ADMIN_CONNECTIONS), so that load
on the check socket never locks the owner out."""
MAX_CONNECTIONS_PER_UID = 32
"""Open connections of the check socket per peer uid."""
MAX_ADMIN_CONNECTIONS = 16
LOCK_WAIT = 60.0
"""Seconds `vault_lock` waits for an intake or an encryption that holds the vault."""

MAX_PASSPHRASE = 1024
MIN_NEW_PASSPHRASE = 12
RELOAD_LOCK_WAIT = 20.0
"""Seconds a reload waits for an intake or an encryption that holds the vault."""

CHECK_LOG_HEADER = "time\tuid\tlength\thits\tresult\n"


# --------------------------------------------------------------------------- encryption


def _homedir(homedir: Path) -> Path:
    homedir = Path(homedir)
    with _directory(homedir, create=True) as fd:
        os.fchmod(fd, 0o700)
    return homedir


def _gpg_env() -> dict[str, str]:
    env = {k: v for k, v in os.environ.items() if not k.startswith("GNUPG") and k != "GPG_AGENT_INFO"}
    env["LC_ALL"] = "C"
    return env


def _check_passphrase(passphrase) -> str:
    if not isinstance(passphrase, str) or not passphrase:
        raise VaultError("the passphrase is empty")
    if len(passphrase) > MAX_PASSPHRASE:
        raise VaultError("the passphrase is longer than %d characters" % MAX_PASSPHRASE)
    if any(c in passphrase for c in "\r\n\x00"):
        raise VaultError("the passphrase must be one line")
    try:
        passphrase.encode("utf-8")
    except UnicodeError:
        raise VaultError("the passphrase must be valid UTF-8") from None
    return passphrase


def _gpg(args: list[str], data: bytes, passphrase: str, homedir: Path) -> subprocess.CompletedProcess:
    """Run gpg with the passphrase on its own pipe and the data on standard input."""
    passphrase = _check_passphrase(passphrase)
    home = _homedir(homedir)
    r, w = os.pipe()
    try:
        os.write(w, passphrase.encode("utf-8") + b"\n")
        os.close(w)
        w = -1
        cmd = [GPG, "--batch", "--no-tty", "--quiet", "--no-autostart", "--pinentry-mode", "loopback",
               "--no-symkey-cache", "--homedir", str(home), "--passphrase-fd", str(r), "--status-fd", "2", *args]
        return subprocess.run(cmd, input=data, capture_output=True, pass_fds=(r,), env=_gpg_env(),
                              timeout=GPG_TIMEOUT, check=False)
    except subprocess.TimeoutExpired:
        raise VaultError("gpg timed out") from None
    except OSError as err:
        raise VaultError("gpg cannot be run (%s)" % type(err).__name__) from None
    finally:
        if w >= 0:
            os.close(w)
        os.close(r)


def _status(res: subprocess.CompletedProcess) -> set[str]:
    return {line.split()[1] for line in res.stderr.decode("utf-8", "replace").splitlines()
            if line.startswith("[GNUPG:] ") and len(line.split()) > 1}


def encrypt_bytes(data: bytes, passphrase: str, homedir: Path) -> bytes:
    """`data` encrypted with gpg symmetric AES256 under `passphrase`."""
    if not isinstance(data, (bytes, bytearray)):
        raise TypeError("data must be bytes")
    res = _gpg(["--symmetric", "--cipher-algo", "AES256", "--s2k-mode", "3", "--s2k-digest-algo", "SHA512",
                "--s2k-count", str(S2K_COUNT), "--output", "-"], bytes(data), passphrase, homedir)
    if res.returncode != 0 or "END_ENCRYPTION" not in _status(res) or not res.stdout:
        raise VaultError("encryption failed")
    return res.stdout


def decrypt_bytes(data: bytes, passphrase: str, homedir: Path) -> bytes:
    """The plaintext of `data`. Raises VaultError("wrong passphrase or damaged file") on any failure, also for
    data that is not encrypted at all."""
    if not isinstance(data, (bytes, bytearray)):
        raise TypeError("data must be bytes")
    res = _gpg(["--decrypt", "--output", "-"], bytes(data), passphrase, homedir)
    status = _status(res)
    if res.returncode != 0 or "DECRYPTION_OKAY" not in status or "DECRYPTION_FAILED" in status:
        raise VaultError("wrong passphrase or damaged file")
    return res.stdout


# --------------------------------------------------------------------------- files


@contextmanager
def _directory(path: Path, *, create: bool = False):
    """Open each component without links and retain the directory used by an operation."""
    path = Path(path).absolute()
    if ".." in path.parts:
        raise VaultError("a vault path must not contain parent traversal")
    fd = os.open(path.anchor, os.O_RDONLY | os.O_DIRECTORY)
    try:
        for name in path.parts[1:]:
            if create:
                try:
                    os.mkdir(name, 0o700, dir_fd=fd)
                except FileExistsError:
                    pass
            child = os.open(name, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW, dir_fd=fd)
            os.close(fd)
            fd = child
        yield fd
    finally:
        os.close(fd)


@contextmanager
def _regular_at(folder: int, name: str, flags: int = os.O_RDONLY):
    fd = safefile.open_regular(name, dir_fd=folder, flags=flags, single_link=True,
                               refuse=lambda: VaultError("only a regular vault file with one link is allowed"))
    try:
        yield fd
    finally:
        os.close(fd)


def _read_fd(fd: int) -> bytes:
    with os.fdopen(os.dup(fd), "rb") as fh:
        return fh.read()


def _write_all(fd: int, data: bytes) -> None:
    remaining = memoryview(data)
    while remaining:
        count = os.write(fd, remaining)
        if count <= 0:
            raise OSError("a vault write made no progress")
        remaining = remaining[count:]


def _read_file(path: Path) -> bytes:
    with _directory(path.parent) as folder, _regular_at(folder, path.name) as fd:
        return _read_fd(fd)


def _revision(st) -> tuple:
    return st.st_dev, st.st_ino, st.st_mtime_ns, st.st_ctime_ns, st.st_size, st.st_nlink


def _write_at(folder: int, name: str, data: bytes, mode: int) -> None:
    safefile.write_atomic(name, data, dir_fd=folder, mode=mode, chmod=True, fsync_dir=True,
                          temp=lambda _name: ".awb-%s.tmp" % secrets.token_hex(16))


def _write_atomic(path: Path, data: bytes, mode: int = 0o600) -> None:
    path = Path(path)
    with _directory(path.parent) as folder:
        _write_at(folder, path.name, data, mode)


def _shred(path: Path) -> None:
    """Overwrite a plaintext file with zeros, then unlink it."""
    with _directory(path.parent) as folder, _regular_at(folder, path.name, os.O_WRONLY) as fd:
        _shred_fd(fd)
        os.unlink(path.name, dir_fd=folder)


def _shred_fd(fd: int) -> None:
    size = os.fstat(fd).st_size
    os.lseek(fd, 0, os.SEEK_SET)
    block = b"\x00" * 65536
    done = 0
    while done < size:
        n = os.write(fd, block[:min(len(block), size - done)])
        if n <= 0:
            raise VaultError("the plaintext could not be removed")
        done += n
    os.fsync(fd)


def _is_regular(path: Path) -> bool:
    try:
        return stat.S_ISREG(os.lstat(path).st_mode)
    except OSError:
        return False


def _gpg_path(path: Path) -> Path:
    return path.with_name(path.name + ".gpg")


def seal_path(path: Path, passphrase: str, homedir: Path) -> Path:
    """Encrypt a plaintext file to `<path>.gpg`, prove that it decrypts, then overwrite and remove the plaintext."""
    path = Path(path)
    target = _gpg_path(path)
    with _directory(path.parent) as folder, _regular_at(folder, path.name, os.O_RDWR) as fd:
        try:
            fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            raise VaultError("another encryption holds the file") from None
        before = _revision(os.fstat(fd))
        data = _read_fd(fd)
        try:
            with _regular_at(folder, target.name) as sealed:
                enc = _read_fd(sealed)
        except FileNotFoundError:
            enc = encrypt_bytes(data, passphrase, homedir)
        if decrypt_bytes(enc, passphrase, homedir) != data:
            raise VaultError("the encrypted copy does not decrypt to the original, the plaintext is kept")
        def unchanged():
            if (before != _revision(os.fstat(fd)) or
                    before != _revision(os.stat(path.name, dir_fd=folder, follow_symlinks=False))):
                raise VaultError("the plaintext changed during encryption, it is kept")
            # a same-size rewrite within one timestamp tick leaves the metadata equal, so compare the content too
            os.lseek(fd, 0, os.SEEK_SET)
            if _read_fd(fd) != data:
                raise VaultError("the plaintext changed during encryption, it is kept")
        unchanged()
        _write_at(folder, target.name, enc, 0o600)
        unchanged()
        _shred_fd(fd)
        if os.stat(path.name, dir_fd=folder, follow_symlinks=False).st_ino != os.fstat(fd).st_ino:
            raise VaultError("the plaintext changed during encryption, it is kept")
        os.unlink(path.name, dir_fd=folder)
        os.fsync(folder)
    return target


def _vault_homedir(p: config.Paths) -> Path:
    return p.vault / ".gnupg"


def plaintext_files(p: config.Paths) -> list[Path]:
    """What `awb vault encrypt` seals: keep.tsv, every regular file under originals/ and reports/ that is not
    a .gpg yet. The register comes last, so that a failed run can be repeated."""
    out = _inventory(p, encrypted=False)
    out.append(p.register)
    return out


def _inventory(p: config.Paths, *, encrypted: bool) -> list[Path]:
    out = []

    def walk(folder: int, path: Path):
        for name in sorted(os.listdir(folder)):
            st = os.stat(name, dir_fd=folder, follow_symlinks=False)
            if stat.S_ISDIR(st.st_mode):
                child = os.open(name, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW, dir_fd=folder)
                try:
                    walk(child, path / name)
                finally:
                    os.close(child)
            elif not stat.S_ISREG(st.st_mode) or st.st_nlink != 1:
                raise VaultError("the vault contains an unsafe file")
            elif name.endswith(".gpg") == encrypted:
                out.append(path / name)

    keep = _gpg_path(p.keep_list) if encrypted else p.keep_list
    try:
        with _directory(keep.parent) as folder, _regular_at(folder, keep.name):
            out.append(keep)
    except FileNotFoundError:
        pass
    for path in (p.originals, p.private_reports):
        try:
            with _directory(path) as folder:
                walk(folder, path)
        except FileNotFoundError:
            # Only an absent optional root is harmless. Disappearing children are errors.
            if path.exists() or path.is_symlink():
                raise
    return out


@contextmanager
def vault_lock(p: config.Paths, wait: float | None = None):
    """Hold the vault for one intake or one encryption: an exclusive lock on the vault folder itself (no lock
    file). Waits up to `wait` seconds (LOCK_WAIT by default), then raises VaultError. The daemon takes it for a
    reload only, and never while it holds its own lock, so an intake that holds it can still have its files
    sealed."""
    wait = LOCK_WAIT if wait is None else wait
    with _directory(p.vault) as fd:
        deadline = time.monotonic() + wait
        while True:
            try:
                fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
                break
            except BlockingIOError:
                if time.monotonic() >= deadline:
                    raise VaultError("an intake or an encryption holds the vault, try again when it is done") \
                        from None
                time.sleep(0.1)
        yield


def _sealed_files(p: config.Paths) -> list[Path]:
    """The .gpg files an earlier run of `awb vault encrypt` left: keep list, originals and reports."""
    return _inventory(p, encrypted=True)


def encrypt_vault(p: config.Paths, passphrase: str) -> int:
    """The one-time encryption of a plain vault. Returns the number of files sealed.

    It holds the vault lock, so that no intake writes a plaintext original while it runs. A run that failed half
    way can be repeated, but only with the same passphrase: when files of the earlier run are sealed already, the
    new passphrase must open all of them, else nothing is done (the daemon could never open both kinds)."""
    _check_passphrase(passphrase)
    if len(passphrase) < MIN_NEW_PASSPHRASE:
        raise VaultError("a new passphrase needs at least %d characters" % MIN_NEW_PASSPHRASE)
    with vault_lock(p):
        if os.path.lexists(p.register_encrypted):
            raise VaultError("the vault is already encrypted")
        if not _is_regular(p.register):
            raise VaultError("there is no register to encrypt; run awb init first")
        register.parse(_read_file(p.register))
        home = _homedir(_vault_homedir(p))
        earlier = _sealed_files(p)
        for sealed in earlier:
            try:
                decrypt_bytes(_read_file(sealed), passphrase, home)
            except VaultError:
                raise VaultError("files of an earlier run are sealed with another passphrase; run it again with "
                                 "the passphrase of that run, nothing was changed") from None
        files = plaintext_files(p)
        for f in files:
            seal_path(f, passphrase, home)
        return len(files)


# --------------------------------------------------------------------------- daemon


class _Refused(Exception):
    """An error answer: a fixed word and an optional value-free detail."""

    def __init__(self, word: str, detail: str | None = None):
        super().__init__(word)
        self.word = word
        self.detail = detail


def _error(word: str, detail: str | None = None, since: str | None = None) -> dict:
    out = {"ok": False, "error": word}
    if detail:
        out["detail"] = detail
    if word == "locked" and since:
        out["since"] = since
    return out


def _now_since() -> str:
    return datetime.now(timezone.utc).strftime(SINCE_FORMAT)


def _register_detail(err: Exception) -> str:
    """Keep the parser's useful line number, never its unchecked diagnostic text."""
    match = re.match(r"register line ([0-9]{1,9}):", str(err))
    return "register line %s: invalid fields" % match[1] if match else "register invalid"


def _takeover_command(fd: int) -> list[str]:
    """The new daemon of a reload: the installed code in a fresh, isolated interpreter, so `-m awb` resolves through
    the live release. The tests replace this function with a stand-in child; no option names another program."""
    return [sys.executable, "-I", "-m", "awb", "vault", "serve", "--takeover", str(fd)]


class Daemon:
    """The vault daemon. `start()` binds both sockets and serves them in threads, `stop()` ends every thread,
    removes the sockets and drops the passphrase. `serve_forever()` runs until `stopping` is set."""

    def __init__(self, p: config.Paths | None = None, *, admin_sock: Path | None = None,
                 check_sock: Path | None = None, rate_limit: int = RATE_LIMIT, rate_window: float = RATE_WINDOW):
        self.p = p if p is not None else config.paths()
        self.admin_path = Path(admin_sock) if admin_sock is not None else self.p.admin_sock
        self.check_path = Path(check_sock) if check_sock is not None else self.p.check_socket
        self.rate_limit = rate_limit
        self.rate_window = rate_window
        self.stopping = threading.Event()
        self._lock = threading.RLock()
        self._log_lock = threading.Lock()
        self._rate_lock = threading.Lock()
        self._scan_slots = threading.BoundedSemaphore(MAX_CONCURRENT_SCANS)
        self._conn_lock = threading.Lock()
        self._passphrase: str | None = None
        self._locked_since: str | None = None
        self._entries: list[register.Entry] | None = None
        self._matcher: Matcher | None = None
        self._plain: tuple | None = None
        self._encrypted_seen = False
        self._encrypted_revision: tuple | None = None
        self._handles: tuple | None = None
        """(revision of the handles file, Table): the bucket handles of awb/handles.py, read again when it changes"""
        self._revision_key = secrets.token_bytes(32)
        """Keys the register revision of `_op_revision`: a new daemon (a deploy, a reload) gives every revision anew."""
        self._rate: dict[int, deque] = {}
        self._servers: list[tuple[socket.socket, Path, tuple[int, int]]] = []
        self._threads: list[threading.Thread] = []
        self._conns: dict[socket.socket, threading.Thread] = {}
        self._conn_info: dict[socket.socket, tuple[bool, int]] = {}   # (admin, peer uid)
        self._log_warned = False
        self._started = False
        self.handing_over = threading.Event()
        """Set by a reload from the request to the end: the writing admin ops answer busy."""
        self.handed_over = threading.Event()
        """Set once the successor serves: every exit is the hand-over exit, never stop()."""
        self._paused = threading.Event()
        self._idle = {True: threading.Event(), False: threading.Event()}
        self._reload_lock = threading.Lock()
        self._conn_busy: set[socket.socket] = set()
        self.accepts = {"admin": 0, "check": 0}
        """Calls of accept() per socket, for the tests: none before go, a few per idle second."""

    # ----------------------------------------------------------------- life cycle

    @property
    def homedir(self) -> Path:
        return _vault_homedir(self.p)

    def start(self, inherited: dict | None = None, accept: bool = True) -> None:
        """Bind both sockets and serve. `inherited` ({True: admin, False: check} listening sockets of the daemon
        before) skips the bind; `accept=False` waits for accept_now() (the go of a hand-over)."""
        if self._started:
            return
        self.stopping.clear()
        try:
            for path, mode, folder_mode, admin in ((self.admin_path, 0o600, None, True),
                                                   (self.check_path, 0o660, 0o750, False)):
                if inherited is None:
                    srv, ident = _bind(path, mode, folder_mode)
                else:
                    srv = inherited[admin]
                    ident = _adopt(srv, path)
                self._servers.append((srv, path, ident))
                t = threading.Thread(target=self._accept_loop, args=(srv, admin), daemon=True,
                                     name="awb-vault-%s" % ("admin" if admin else "check"))
                self._threads.append(t)
            self.state()      # an encrypted register starts locked; fail before starting any thread
        except BaseException:
            self._close_servers(unlink=inherited is None)
            self._threads = []
            raise
        self._started = True
        if accept:
            self.accept_now()

    def accept_now(self) -> None:
        for t in self._threads:
            if t.ident is None:
                t.start()

    def serve_forever(self) -> None:
        self.start()
        try:
            while not self.stopping.wait(0.5):
                pass
        finally:
            if self.handed_over.is_set():
                self.leave()
            else:
                self.stop()

    def stop(self) -> None:
        if self.handed_over.is_set():
            self.leave()
            return
        self.stopping.set()
        for t in self._threads:
            if t.ident is not None:
                t.join(timeout=5)
        self._threads = []
        self._close_servers()
        with self._conn_lock:
            conns = list(self._conns.items())
        for conn, _ in conns:
            try:
                conn.shutdown(socket.SHUT_RDWR)
            except OSError:
                pass
        for _, t in conns:
            t.join(timeout=5)
        with self._lock:
            self._forget()
        self._started = False

    def leave(self) -> None:
        """The hand-over exit: the successor serves on the same socket files, so they stay. The open connections
        finish the request they are in (bounded by READ_TIMEOUT), the idle ones are closed for reading, then the
        passphrase is forgotten."""
        self.handed_over.set()
        self.stopping.set()
        for t in self._threads:
            if t.ident is not None:
                t.join(timeout=5)
        self._threads = []
        self._close_servers(unlink=False)
        end = time.monotonic() + READ_TIMEOUT
        while time.monotonic() < end:
            with self._conn_lock:
                conns = list(self._conns)
                busy = set(self._conn_busy)
            if not conns:
                break
            for conn in conns:
                if conn not in busy:
                    try:
                        conn.shutdown(socket.SHUT_RD)
                    except OSError:
                        pass
            time.sleep(0.05)
        with self._conn_lock:
            conns = list(self._conns.items())
        for conn, _ in conns:
            try:
                conn.shutdown(socket.SHUT_RDWR)
            except OSError:
                pass
        for _, t in conns:
            t.join(timeout=2)
        with self._lock:
            self._forget()
        self._started = False

    def _pause(self, wait: float = 2.0) -> bool:
        """Stop accepting until _resume(): True once no accept loop is inside accept()."""
        for e in self._idle.values():
            e.clear()
        self._paused.set()
        end = time.monotonic() + wait
        return all(e.wait(max(0.0, end - time.monotonic())) for e in self._idle.values())

    def _resume(self) -> None:
        self._paused.clear()

    def _close_servers(self, unlink: bool = True) -> None:
        unlink = unlink and not self.handed_over.is_set()
        for srv, path, ident in self._servers:
            srv.close()
            if not unlink:
                continue
            try:
                st = os.lstat(path)
                if (st.st_dev, st.st_ino) == ident:
                    os.unlink(path)
            except OSError:
                pass
        self._servers = []

    # ----------------------------------------------------------------- connections

    def _accept_loop(self, srv: socket.socket, admin: bool) -> None:
        key = "admin" if admin else "check"
        while not self.stopping.is_set():
            if self._paused.is_set():
                self._idle[admin].set()
                time.sleep(0.02)
                continue
            self.accepts[key] += 1
            try:
                conn, _ = srv.accept()
            except TimeoutError:
                continue
            except OSError:
                if self.stopping.is_set():
                    break
                time.sleep(0.05)
                continue
            try:
                uid = _peer_uid(conn)
            except OSError:
                conn.close()
                continue
            with self._conn_lock:
                if self.stopping.is_set() or not self._room(admin, uid):
                    conn.close()
                    continue
                t = threading.Thread(target=self._serve_conn, args=(conn, admin), daemon=True,
                                     name="awb-vault-conn")
                self._conns[conn] = t
                self._conn_info[conn] = (admin, uid)
            t.start()

    def _room(self, admin: bool, uid: int) -> bool:
        """Room for one more connection: each socket counts its own, the check socket also per peer uid. Called
        with the connection lock held."""
        same = [u for a, u in self._conn_info.values() if a == admin]
        if admin:
            return len(same) < MAX_ADMIN_CONNECTIONS
        return len(same) < MAX_CONNECTIONS and same.count(uid) < MAX_CONNECTIONS_PER_UID

    def _serve_conn(self, conn: socket.socket, admin: bool) -> None:
        # True when the connection ends on an answer to a request that was not read to its end: `end_conn` then
        # lets the peer finish its write and read the answer
        unread = False
        try:
            uid = _peer_uid(conn)
            if admin and uid != os.getuid():
                unread = True
                conn.sendall(json.dumps(_error("refused")).encode() + b"\n")
                return
            buf = bytearray()
            end_of_life = time.monotonic() + MAX_CONNECTION_SECONDS
            deadline = min(time.monotonic() + READ_TIMEOUT, end_of_life)
            while True:
                if time.monotonic() >= end_of_life:
                    return
                nl = buf.find(b"\n")
                if nl < 0:
                    if not buf and self.stopping.is_set():
                        return     # between requests only: a request in flight is answered (the hand-over exit)
                    if len(buf) > MAX_REQUEST:
                        unread = True
                        conn.sendall(json.dumps(_error("too large")).encode() + b"\n")
                        return
                    left = deadline - time.monotonic()
                    if left <= 0:
                        return
                    conn.settimeout(left)
                    chunk = conn.recv(1 << 16)
                    if not chunk:
                        return
                    buf += chunk
                    self._mark(conn, True)
                    continue
                line = bytes(buf[:nl])
                del buf[:nl + 1]
                if len(line) > MAX_REQUEST:
                    unread = True
                    conn.sendall(json.dumps(_error("too large")).encode() + b"\n")
                    return
                answer = self._answer(line, admin, uid)
                conn.settimeout(READ_TIMEOUT)
                conn.sendall(json.dumps(answer, ensure_ascii=False).encode("utf-8") + b"\n")
                if not buf:
                    self._mark(conn, False)
                if answer.get("error") == "rate":
                    unread = True
                    return   # a client over its budget gets its answer and loses the connection
                deadline = min(time.monotonic() + READ_TIMEOUT, end_of_life)
        except OSError:
            pass
        finally:
            if unread and not self.stopping.is_set():
                end_conn(conn)
            try:
                conn.close()
            except OSError:
                pass
            with self._conn_lock:
                self._conns.pop(conn, None)
                self._conn_info.pop(conn, None)
                self._conn_busy.discard(conn)

    def _mark(self, conn: socket.socket, busy: bool) -> None:
        """A connection is busy from its first byte of a request to its answer: the hand-over exit lets it finish."""
        with self._conn_lock:
            if busy:
                self._conn_busy.add(conn)
            else:
                self._conn_busy.discard(conn)

    def _answer(self, line: bytes, admin: bool, uid: int) -> dict:
        allowed = admin or self._allow(uid, len(line))
        try:
            req = jsonlimit.loads(line.decode("utf-8"))
        except (ValueError, RecursionError):
            req = None
        if not isinstance(req, dict) or not isinstance(req.get("op"), str):
            return _error("bad request" if allowed else "rate")
        op = req["op"]
        if not allowed:
            if op == "check":
                text = req.get("text")
                self._log(uid, len(text) if isinstance(text, str) else None, None, "rate")
            return _error("rate")
        handler = (self._ADMIN_OPS if admin else self._CHECK_OPS).get(op)
        if handler is None:
            return _error("unknown op")
        try:
            return handler(self, req, uid)
        except _Refused as r:
            return _error(r.word, r.detail, self._since() if r.word == "locked" else None)
        except VaultError:
            return _error("failed")
        except OSError as err:
            return _error("failed", "%s (operating system error)" % type(err).__name__)
        except Exception as err:   # never a traceback with a value; the daemon keeps serving
            return _error("failed", "%s (internal error)" % type(err).__name__)

    def _allow(self, uid: int, size: int = 0) -> bool:
        """One request of `size` bytes: within the count per window and within the bytes per window."""
        now = time.monotonic()
        with self._rate_lock:
            q = self._rate.setdefault(uid, deque())
            while q and q[0][0] <= now - self.rate_window:
                q.popleft()
            if len(q) >= self.rate_limit or sum(n for _, n in q) + size > RATE_BYTES:
                return False
            q.append((now, size))
            return True

    def _log(self, uid: int, length: int | None, hits: int | None, result: str) -> None:
        now = datetime.now(timezone.utc)
        f = self.p.check_log / ("checks-%s.tsv" % now.strftime("%Y-%m"))
        line = "%s\t%d\t%s\t%s\t%s\n" % (now.strftime("%Y-%m-%dT%H:%M:%SZ"), uid,
                                         "-" if length is None else str(length),
                                         "-" if hits is None else str(hits), result)
        with self._log_lock:
            try:
                with _directory(self.p.check_log, create=True) as folder, _regular_at(
                        folder, f.name, os.O_WRONLY | os.O_APPEND | os.O_CREAT) as fd:
                    fcntl.flock(fd, fcntl.LOCK_EX)
                    os.fchmod(fd, 0o600)
                    if os.fstat(fd).st_size == 0:
                        _write_all(fd, CHECK_LOG_HEADER.encode("ascii"))
                    _write_all(fd, line.encode("ascii"))
            except (OSError, VaultError) as err:
                if not self._log_warned:
                    self._log_warned = True
                    print("awb vault: the check log cannot be written (%s)" % type(err).__name__, file=sys.stderr)

    # ----------------------------------------------------------------- register state

    def _forget(self) -> None:
        """Drop the passphrase and every copy of the register: the decrypted one and the cached plain one."""
        self._passphrase = None
        self._entries = None
        self._matcher = None
        self._plain = None
        self._handles = None

    def state(self) -> str:
        with self._lock:
            return self._state()

    def _state(self) -> str:
        try:
            # a vault folder that does not exist yet holds no encrypted register: the state is plain
            with _directory(self.p.vault) as folder:
                marker = os.stat(self.p.register_encrypted.name, dir_fd=folder, follow_symlinks=False)
        except FileNotFoundError:
            marker = None
        if marker is not None or self._encrypted_seen:
            self._encrypted_seen = True
            if (marker is None or not stat.S_ISREG(marker.st_mode) or marker.st_nlink != 1 or
                    self._passphrase is not None and _revision(marker) != self._encrypted_revision):
                self._forget()
            # the vault is encrypted: a copy of the plain register from before must not outlive it
            self._plain = None
            if self._passphrase is not None:
                self._locked_since = None
                return "unlocked"
            if self._locked_since is None:
                self._locked_since = _now_since()
            return "locked"
        if self._passphrase is not None:
            self._forget()
        self._locked_since = None
        return "plain"

    def _since(self) -> str | None:
        """The lock time while locked, else None."""
        with self._lock:
            return self._locked_since if self._state() == "locked" else None

    def _plain_register(self) -> tuple[list[register.Entry], Matcher]:
        path = self.p.register
        try:
            with _directory(path.parent) as folder, _regular_at(folder, path.name) as fd:
                key = _revision(os.fstat(fd))
                if self._plain is not None and self._plain[0] == key:
                    return self._plain[1], self._plain[2]
                data = _read_fd(fd)
                if key != _revision(os.fstat(fd)):
                    raise _Refused("register invalid")
        except FileNotFoundError:
            raise _Refused("no register") from None
        try:
            entries = register.parse(data)
        except register.RegisterError:
            raise _Refused("register invalid") from None
        m = Matcher(register.forms_for_matching(entries))
        self._plain = (key, entries, m)
        return entries, m

    def _current(self) -> tuple[str, list[register.Entry] | None, Matcher | None]:
        with self._lock:
            state = self._state()
            if state == "unlocked":
                return state, self._entries, self._matcher
            if state == "locked":
                return state, None, None
            entries, m = self._plain_register()
            return state, entries, m

    def _not_handing_over(self) -> None:
        """The first statement of every writing admin op inside its own `with self._lock`: a reload sets the flag
        before it takes the lock for its copy, so a write either ran before the copy or is refused."""
        if self.handing_over.is_set():
            raise _Refused("busy")

    def _need_unlocked(self) -> str:
        state = self._state()
        if state == "locked":
            raise _Refused("locked")
        if state == "plain":
            raise _Refused("not encrypted")
        return self._passphrase

    def _vault_file(self, raw, *, encrypted: bool) -> Path:
        if not isinstance(raw, str) or not raw or "\x00" in raw:
            raise _Refused("bad request")
        given = Path(raw)
        if not given.is_absolute():
            raise _Refused("bad request", "the path must be absolute")
        vault = self.p.vault.resolve()
        try:
            real = given.resolve(strict=True)
        except (OSError, RuntimeError):
            raise _Refused("no such file") from None
        if vault not in real.parents or real != Path(os.path.abspath(given)) or not _is_regular(real):
            raise _Refused("not allowed", "only a regular file inside the vault, no link")
        if real.name.endswith(".gpg") != encrypted:
            raise _Refused("not allowed", "open_file takes a .gpg file, seal_file a plaintext file")
        if real in (self.p.register.resolve(), self.p.register_encrypted.resolve()):
            raise _Refused("not allowed", "the register goes through register_load and register_save only")
        if self.homedir.resolve() in real.parents:
            raise _Refused("not allowed", "only a regular file inside the vault, no link")
        return real

    # ----------------------------------------------------------------- check socket ops

    def _op_ping(self, req: dict, uid: int) -> dict:
        with self._lock:
            out = {"ok": True, "state": self._state()}
            if out["state"] == "locked" and self._locked_since:
                out["since"] = self._locked_since
            return out

    def _op_revision(self, req: dict, uid: int) -> dict:
        """Q-0011: an opaque mark of what a check here answers from: the register (the revision of the encrypted file
        while unlocked, of the plain file else), the learned allow list and this daemon. It changes when any of them
        changes and tells nothing about the register's content, so a caller can keep a verdict per mark (awb queue)
        and ask one request per run instead of one check per field."""
        with self._lock:
            state = self._state()
            if state == "locked":
                return _error("locked", since=self._since())
            if state == "unlocked":
                source = ("unlocked", self._encrypted_revision)
            else:
                self._plain_register()
                source = ("plain", self._plain[0])
        try:
            st = os.stat(fplearn.folder(self.p.vault) / "allow.tsv")
            allow = (st.st_dev, st.st_ino, st.st_mtime_ns, st.st_ctime_ns, st.st_size)
        except OSError:
            allow = None
        mark = hmac.new(self._revision_key, repr((source, allow)).encode("ascii"), hashlib.sha256).hexdigest()
        return {"ok": True, "revision": mark}

    def _op_check(self, req: dict, uid: int) -> dict:
        text = req.get("text")
        if not isinstance(text, str):
            self._log(uid, None, None, "bad request")
            return _error("bad request")
        try:
            state, _, matcher = self._current()
        except _Refused as r:
            self._log(uid, len(text), None, r.word.replace(" ", "-"))
            raise
        if state == "locked":
            self._log(uid, len(text), None, "locked")
            # the time travels in this answer: a hook never pings, a second request would spend the rate budget
            return _error("locked", since=self._since())
        if len(text) > MAX_CHECK_CHARS:
            self._log(uid, len(text), None, "too-long")
            return _error("bad request", "the text is longer than one check takes, send it in pieces")
        if not self._scan_slots.acquire(timeout=SCAN_WAIT):
            self._log(uid, len(text), None, "busy")
            return _error("rate")
        try:
            allow = fplearn.load_allow(self.p.vault)
            hits = check._scan(text, matcher, allow) if allow else check._scan(text, matcher)
        finally:
            self._scan_slots.release()
        self._log(uid, len(text), len(hits), "ok")
        source = req.get("record")
        if source in fplearn.SOURCES:
            # a block of a door of the work user: the strings are written here, on the owner's side, from this scan
            # and never from what the client says (awb/fplearn.py)
            with self._log_lock:
                try:
                    fplearn.write_items(self.p.vault, source,
                                        fplearn.items_of(text, hits, fplearn.valid_extra(req.get("extra"))))
                except OSError:
                    pass
        return {"ok": True, "hits": [{"start": h["start"], "length": h["length"], "cls": h["cls"]} for h in hits]}

    def _handle_table(self):
        """The bucket handles (awb/handles.py): the sealed file while unlocked, the plain file of a plain vault, none
        while locked. Kept in memory per revision of the file."""
        from awb import handles

        sealed, plain = self.p.vault / handles.SEALED, self.p.vault / handles.FILE
        with self._lock:
            state = self._state()
            if state == "locked":
                return handles.Table()
            path = sealed if _is_regular(sealed) else plain
            try:
                st = os.stat(path, follow_symlinks=False)
            except FileNotFoundError:
                return handles.Table()
            key = (str(path), _revision(st))
            if self._handles is not None and self._handles[0] == key:
                return self._handles[1]
            data = _read_file(path)
            if path == sealed:
                if self._passphrase is None:
                    return handles.Table()
                data = decrypt_bytes(data, self._passphrase, self.homedir)
            try:
                table = handles.Table(handles.parse(data.decode("utf-8")))
            except (handles.HandleError, UnicodeDecodeError):
                raise _Refused("invalid", "the handles file is not valid") from None
            self._handles = (key, table)
            return table

    def _op_handles(self, req: dict, uid: int) -> dict:
        """The bucket handles in a text (awb/handles.py, the owner's word of 2026-11-30): start, length and token of
        every registered bucket name, never a form. A token names a customer code; that is what a session writes."""
        text = req.get("text")
        if not isinstance(text, str) or len(text) > MAX_CHECK_CHARS:
            return _error("bad request")
        table = self._handle_table()
        return {"ok": True, "spans": [{"start": a, "length": n, "token": t} for a, n, t in table.spans(text)]}

    def _op_pin(self, req: dict, uid: int) -> dict:
        """K16: pin the shared fingerprint of a closed project. The daemon reads and hashes the file itself and never
        takes a hash from the client; the first pin of a code wins (awb/fppin.py)."""
        code = req.get("code")
        if not isinstance(code, str) or not codes.is_project_code(code):
            return _error("bad request")
        from awb import fppin

        return {"ok": True, "pin": fppin.pin_shared(self.p, code)}

    # ----------------------------------------------------------------- admin socket ops

    def _op_ping_admin(self, req: dict, uid: int) -> dict:
        """Ping on the admin socket also names the admin ops and the release, for the plan of `awb deploy`."""
        return dict(self._op_ping(req, uid), ops=sorted(self._ADMIN_OPS), release=release_path())

    def _unlock(self, pw: str) -> None:
        """Decrypt the register with `pw` and keep both in memory. Called with the daemon lock held."""
        if not _is_regular(self.p.register_encrypted):
            raise _Refused("not encrypted")
        try:
            with _directory(self.p.vault) as folder, _regular_at(folder, self.p.register_encrypted.name) as fd:
                revision = _revision(os.fstat(fd))
                data = decrypt_bytes(_read_fd(fd), pw, self.homedir)
                if revision != _revision(os.fstat(fd)):
                    raise VaultError("the encrypted register changed")
        except VaultError:
            raise _Refused("wrong passphrase") from None
        try:
            entries = register.parse(data)
        except register.RegisterError as err:
            raise _Refused("invalid", _register_detail(err)) from None
        matcher = Matcher(register.forms_for_matching(entries))
        self._passphrase = pw
        self._encrypted_seen = True
        self._encrypted_revision = revision
        self._locked_since = None
        self._entries = entries
        self._matcher = matcher

    def _op_unlock(self, req: dict, uid: int) -> dict:
        pw = req.get("passphrase")
        try:
            pw = _check_passphrase(pw)
        except VaultError:
            raise _Refused("bad request", "the passphrase must be one non-empty line") from None
        with self._lock:
            self._not_handing_over()
            self._unlock(pw)
            return {"ok": True, "state": "unlocked"}

    def _op_lock(self, req: dict, uid: int) -> dict:
        with self._lock:
            self._not_handing_over()
            if self._passphrase is not None:
                self._locked_since = _now_since()     # locked from now; a lock of a locked vault keeps its time
            self._forget()
            out = {"ok": True, "state": self._state()}
            if out["state"] == "locked":
                out["since"] = self._locked_since
            return out

    def _op_status(self, req: dict, uid: int) -> dict:
        with self._lock:
            state = self._state()
            out = {"ok": True, "state": state, "ops": sorted(self._ADMIN_OPS), "release": release_path(),
                   "pid": os.getpid()}
            if state == "locked" and self._locked_since:
                out["since"] = self._locked_since
            entries = None
            if state == "unlocked":
                entries = self._entries
            elif state == "plain":
                try:
                    entries = self._plain_register()[0]
                except _Refused as r:
                    out["register"] = r.word
            if entries is not None:
                out["codes"] = len(register.codes(entries))
                out["forms"] = len(entries)
            if state != "plain":
                out["plaintext_register"] = self.p.register.exists()
            return out

    def _op_register_load(self, req: dict, uid: int) -> dict:
        state, entries, _ = self._current()
        if state == "locked":
            raise _Refused("locked")
        return {"ok": True, "text": register.render(entries)}

    def _op_register_save(self, req: dict, uid: int) -> dict:
        text = req.get("text")
        if not isinstance(text, str):
            raise _Refused("bad request")
        try:
            entries = register.parse(text)
            canonical = register.render(entries)
        except register.RegisterError as err:
            raise _Refused("invalid", _register_detail(err)) from None
        with self._lock:
            self._not_handing_over()
            state = self._state()
            if state == "locked":
                raise _Refused("locked")
            if state == "unlocked":
                current = self._entries or []
            else:
                try:
                    current = self._plain_register()[0]
                except _Refused as r:
                    if r.word != "no register":
                        raise
                    current = []
            dropped = {(e.code, e.form) for e in current} - {(e.code, e.form) for e in entries}
            if dropped:
                raise _Refused("invalid", "the new register drops %d forms of the current one; forms are retired, "
                                          "never removed" % len(dropped))
            if state == "unlocked":
                data = canonical.encode("utf-8")
                matcher = Matcher(register.forms_for_matching(entries))
                enc = encrypt_bytes(data, self._passphrase, self.homedir)
                if decrypt_bytes(enc, self._passphrase, self.homedir) != data:
                    raise _Refused("failed", "the encrypted register does not decrypt, nothing was written")
                _write_atomic(self.p.register_encrypted, enc)
                self._encrypted_revision = _revision(self.p.register_encrypted.stat())
                self._entries = entries
                self._matcher = matcher
            else:
                self._save_plain(canonical.encode("utf-8"))
                self._plain = None
            return {"ok": True, "codes": len(register.codes(entries)), "forms": len(entries)}

    def _save_plain(self, data: bytes) -> None:
        """Share the source inode lock with encryption without taking an intake's directory lock."""
        with _directory(self.p.vault) as folder:
            try:
                source = os.open(self.p.register.name, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK,
                                 dir_fd=folder)
            except FileNotFoundError:
                source = None
            try:
                if source is not None:
                    try:
                        fcntl.flock(source, fcntl.LOCK_EX | fcntl.LOCK_NB)
                    except BlockingIOError:
                        raise _Refused("busy") from None
                    current = os.stat(self.p.register.name, dir_fd=folder, follow_symlinks=False)
                    if (not stat.S_ISREG(current.st_mode) or current.st_nlink != 1 or
                            _revision(current) != _revision(os.fstat(source)) or
                            self._plain is not None and self._plain[0] != _revision(current)):
                        raise _Refused("busy")
                if self._state() != "plain":
                    raise _Refused("locked")
                _write_at(folder, self.p.register.name, data, 0o600)
            finally:
                if source is not None:
                    os.close(source)

    def _op_seal_file(self, req: dict, uid: int) -> dict:
        with self._lock:
            self._not_handing_over()
            pw = self._need_unlocked()
            path = self._vault_file(req.get("path"), encrypted=False)
            seal_path(path, pw, self.homedir)
            return {"ok": True}

    def _op_open_file(self, req: dict, uid: int) -> dict:
        with self._lock:
            pw = self._need_unlocked()
            path = self._vault_file(req.get("path"), encrypted=True)
            try:
                data = decrypt_bytes(_read_file(path), pw, self.homedir)
            except VaultError:
                raise _Refused("failed", "the file does not decrypt with the passphrase in memory") from None
            return {"ok": True, "data": base64.b64encode(data).decode("ascii")}

    def _op_reload(self, req: dict, uid: int) -> dict:
        """Hand the daemon to a new process of the installed code (design 8.2): the deadline runs from here; an
        intake in flight delays the reload, one started during it waits in its own lock."""
        deadline = time.monotonic() + HANDOVER_DEADLINE
        if not self._reload_lock.acquire(blocking=False):
            raise _Refused("busy")
        try:
            held = vault_lock(self.p, wait=max(0.0, min(RELOAD_LOCK_WAIT, deadline - time.monotonic() - 5.0)))
            try:
                held.__enter__()
            except VaultError:
                raise _Refused("failed", "an intake holds the vault, reload later") from None
            try:
                return self._reload_held(deadline)
            finally:
                held.__exit__(None, None, None)
        finally:
            self._reload_lock.release()

    def _reload_held(self, deadline: float) -> dict:
        self.handing_over.set()
        try:
            with self._lock:      # held for the copy only: checks and pings never wait on the hand-over
                state = self._state()
                line = {"state": state, "since": self._locked_since if state == "locked" else None}
                if state == "unlocked":
                    line["passphrase"] = self._passphrase
            servers = {admin: (srv, path) for (srv, path, _), admin in zip(self._servers, (True, False))}
            line.update(admin_fd=servers[True][0].fileno(), check_fd=servers[False][0].fileno(),
                        admin_path=str(servers[True][1]), check_path=str(servers[False][1]))
            reply, word = hand_over(self, _takeover_command, (line["admin_fd"], line["check_fd"]), line, deadline)
            line = None
            if reply is None:
                raise _Refused("failed", "the new daemon did not come up (%s)" % word)
            self.handed_over.set()
            self.stopping.set()       # serve_forever leaves through leave() once this answer is out
            return {"ok": True, "state": state, "pid": reply["pid"], "release": reply["release"]}
        finally:
            if not self.handed_over.is_set():
                self.handing_over.clear()

    _CHECK_OPS = {"ping": _op_ping, "check": _op_check, "pin": _op_pin, "revision": _op_revision,
                  "handles": _op_handles}
    _ADMIN_OPS = {"ping": _op_ping_admin, "unlock": _op_unlock, "lock": _op_lock, "status": _op_status,
                  "register_load": _op_register_load, "register_save": _op_register_save,
                  "seal_file": _op_seal_file, "open_file": _op_open_file, "reload": _op_reload}


# --------------------------------------------------------------------------- command line


def _read_secret(args, prompt: str) -> str:
    if getattr(args, "stdin", False):
        line = sys.stdin.readline()
        return line[:-1] if line.endswith("\n") else line
    return getpass.getpass(prompt)


def _cmd_serve(args, p: config.Paths) -> int:
    no_dump()
    if args.takeover is not None:
        d = _take_over(args.takeover, p)
        if d is None:
            return 1
    else:
        d = Daemon(p, admin_sock=args.admin_socket, check_sock=args.check_socket)
        d.start()
        sd_notify("READY=1")
    if threading.current_thread() is threading.main_thread():
        # serve_forever reads handed_over: after a hand-over a signal leaves the successor's files alone
        for sig in (signal.SIGTERM, signal.SIGINT, signal.SIGHUP):
            signal.signal(sig, lambda *_: d.stopping.set())
    print("awb vault: serving, state %s%s" % (d.state(), ", taken over" if args.takeover is not None else ""),
          file=sys.stderr, flush=True)
    d.serve_forever()
    print("awb vault: %s" % ("handed over" if d.handed_over.is_set() else "stopped"), file=sys.stderr, flush=True)
    return 0


def _take_over(fd: int, p: config.Paths) -> Daemon | None:
    """The child's side of a reload (design 8.2, steps 5 to 7). The daemon before passed the pair and its two
    listening sockets; nothing is accepted before go, nothing is removed on a failure. Returns the daemon serving
    on them, or None (exit 1)."""
    deadline = time.monotonic() + HANDOVER_DEADLINE
    try:
        pair = _Pair(socket.socket(fileno=fd))
    except (OSError, ValueError):
        return None
    line = pair.read(deadline)
    d: Daemon | None = None
    servers: dict = {}
    done = False
    try:
        state = line.get("state") if line else None
        pw = line.pop("passphrase", None) if line else None
        if state not in ("plain", "locked", "unlocked") or (pw is not None) != (state == "unlocked"):
            pair.send({"ok": False, "error": "failed"})
            return None
        try:
            servers = {True: _inherited(line.get("admin_fd")), False: _inherited(line.get("check_fd"))}
            paths = [Path(line.get(k)) for k in ("admin_path", "check_path")]
        except (OSError, ValueError, TypeError):
            pair.send({"ok": False, "error": "failed"})
            return None
        d = Daemon(p, admin_sock=paths[0], check_sock=paths[1])
        d._locked_since = since_or_none(line.get("since"))
        d.start(inherited=servers, accept=False)
        if pw is not None:
            with d._lock:
                try:
                    d._unlock(_check_passphrase(pw))
                except (_Refused, VaultError) as err:
                    word = "wrong passphrase" if getattr(err, "word", "") == "wrong passphrase" else "failed"
                    pair.send({"ok": False, "error": word})
                    return None
        pw = None
        if d.state() != state:
            pair.send({"ok": False, "error": "failed"})
            return None
        if not pair.send({"ok": True, "pid": os.getpid(), "release": release_path()}):
            return None
        if pair.read(deadline) != {"go": True}:
            return None
        d.accept_now()
        if not pair.send({"serving": True}):
            return None
        done = True
    finally:
        line = pw = None
        if not done:
            if d is not None:
                d.stopping.set()
                d._close_servers(unlink=False)
            else:
                for srv in servers.values():
                    srv.close()
            pair.close()
    # the daemon before sends MAINPID, then closes its end: from then on this is the main process
    pair.wait_end(deadline)
    pair.close()
    sd_notify("READY=1")
    return d


def _cmd_reload(args, p: config.Paths) -> int:
    answer = admin_call("reload", p.admin_sock, timeout=RELOAD_CLIENT_TIMEOUT)
    release = answer.get("release")
    print("vault %s, pid %s, release %s" % (answer.get("state"), answer.get("pid"),
                                             os.path.basename(release) if isinstance(release, str) else "unknown"))
    return 0


def _cmd_unlock(args, p: config.Paths) -> int:
    pw = _read_secret(args, "vault passphrase: ")
    answer = admin_call("unlock", p.admin_sock, passphrase=pw)
    print("vault %s" % answer.get("state", "unlocked"))
    return 0


def _cmd_lock(args, p: config.Paths) -> int:
    answer = admin_call("lock", p.admin_sock)
    print("vault %s" % answer.get("state", "locked"))
    return 0


def _cmd_status(args, p: config.Paths) -> int:
    answer = admin_call("status", p.admin_sock)
    if answer.get("state") == "locked":
        print(locked_line(answer.get("since")))
    print("state: %s" % answer.get("state"))
    for key in ("codes", "forms"):
        if isinstance(answer.get(key), int):
            print("%s: %d" % (key, answer[key]))
    if answer.get("register"):
        print("register: %s" % answer["register"])
    if answer.get("plaintext_register"):
        print("warning: a plaintext register.tsv lies next to the encrypted register")
    return 0


def _cmd_encrypt(args, p: config.Paths) -> int:
    first = _read_secret(args, "new vault passphrase: ")
    second = _read_secret(args, "the same passphrase again: ")
    if first != second:
        raise VaultError("the two passphrases differ, nothing was encrypted")
    n = encrypt_vault(p, first)
    print("encrypted %d files, the plaintext is removed" % n)
    try:
        admin_call("unlock", p.admin_sock, passphrase=first)
    except VaultUnavailable:
        print("no vault daemon answers; run awb vault unlock once it runs")
        return 0
    print("vault unlocked")
    return 0


def in_assistant_session() -> bool:
    """True inside a Claude Code session (its shell carries CLAUDECODE or CLAUDE_CODE_ENTRYPOINT)."""
    return bool(os.environ.get("CLAUDECODE") or os.environ.get("CLAUDE_CODE_ENTRYPOINT"))


def _cmd_show(args, p: config.Paths) -> int:
    """A sealed file of the vault (a private intake report) on the owner's own terminal. Refused inside an
    assistant session, to a pipe or a file and as the work user: what it prints carries names."""
    if config.is_work_user():
        print("awb vault: show is for the owner", file=sys.stderr)
        return 2
    if in_assistant_session():
        print("awb vault: show never runs inside an assistant session; run it in your own terminal", file=sys.stderr)
        return 2
    if not sys.stdout.isatty():
        print("awb vault: show prints to a terminal only, never to a pipe or a file", file=sys.stderr)
        return 2
    if args.file:
        path = Path(args.file).expanduser().absolute()
    else:
        path = newest_report(p, args.customer)
        if path.suffix != ".gpg":
            text = _read_file(path).decode("utf-8")
            sys.stdout.write(text if text.endswith("\n") else text + "\n")
            return 0
    answer = admin_call("open_file", path=str(path))
    try:
        text = base64.b64decode(answer.get("data") or "", validate=True).decode("utf-8")
    except (ValueError, UnicodeDecodeError):
        raise VaultError("the vault daemon answered in an unexpected form") from None
    sys.stdout.write(text if text.endswith("\n") else text + "\n")
    return 0


REPORT_NAME_RE = re.compile(r"\d{4}-\d\d-\d\d-\d{6}(?:-\d+)?\.md(?:\.gpg)?")


def newest_report(p: config.Paths, customer: str | None = None, now: float | None = None) -> Path:
    """The newest private intake report of `customer`, or of the only customer with a report of the last day."""
    from awb import codes

    def reports(folder: Path) -> list[Path]:
        try:
            with _directory(folder) as fd:
                return sorted(folder / n for n in os.listdir(fd) if REPORT_NAME_RE.fullmatch(n)
                              and stat.S_ISREG(os.stat(n, dir_fd=fd, follow_symlinks=False).st_mode)
                              and os.stat(n, dir_fd=fd, follow_symlinks=False).st_nlink == 1)
        except OSError:
            return []

    if customer:
        if not (codes.is_code(customer) and codes.kind_of(customer) == "CUST" and customer.count("-") == 1
                or codes.is_project_code(customer)):
            raise VaultError("a customer code reads CUST-XXXX (tcp-xxxx for a project without a customer)")
        found = reports(p.private_reports / customer)
        if not found:
            raise VaultError("%s has no private report" % customer)
        return found[-1]
    limit = (time.time() if now is None else now) - 24 * 3600
    recent = []
    try:
        with _directory(p.private_reports) as fd:
            folders = [p.private_reports / n for n in os.listdir(fd)
                       if stat.S_ISDIR(os.stat(n, dir_fd=fd, follow_symlinks=False).st_mode)
                       and (codes.is_code(n) or codes.is_project_code(n))]
    except OSError:
        folders = []
    for d in folders:
        found = [f for f in reports(d) if f.stat().st_mtime >= limit]
        if found:
            recent.append(found[-1])
    if len(recent) != 1:
        raise VaultError("%s: name the customer with --customer CUST-XXXX" % (
            "no customer has a report of the last day" if not recent
            else "%d customers have a report of the last day" % len(recent)))
    return recent[0]


def main(argv: list[str] | None = None) -> int:
    """`awb vault serve|unlock|lock|status|reload|encrypt|show`. Exit 0 ok, 2 on an error."""
    import argparse

    from awb.cli import SafeParser

    ap = SafeParser(prog="awb vault", description="The vault: encryption at rest and the vault daemon.")
    sub = ap.add_subparsers(dest="command", parser_class=SafeParser)
    s = sub.add_parser("serve", help="run the vault daemon (the owner, under systemd)")
    s.add_argument("--admin-socket", type=Path, default=None)
    s.add_argument("--check-socket", type=Path, default=None)
    s.add_argument("--takeover", type=int, default=None, metavar="FD", help=argparse.SUPPRESS)
    s.set_defaults(func=_cmd_serve)
    s = sub.add_parser("reload", help="hand the daemon to a new process of the installed code, without a lock")
    s.set_defaults(func=_cmd_reload)
    s = sub.add_parser("unlock", help="give the passphrase to the daemon")
    s.add_argument("--stdin", action="store_true", help="read the passphrase from standard input")
    s.set_defaults(func=_cmd_unlock)
    s = sub.add_parser("lock", help="drop the passphrase and the register from the daemon's memory")
    s.set_defaults(func=_cmd_lock)
    s = sub.add_parser("status", help="state, count of codes and forms")
    s.set_defaults(func=_cmd_status)
    s = sub.add_parser("show", help="a sealed file of the vault, such as a private intake report, on your terminal; "
                                     "without FILE the newest private report of --customer or of the last day")
    s.add_argument("file", nargs="?", default=None)
    s.add_argument("--customer", default=None, metavar="CUST-XXXX")
    s.set_defaults(func=_cmd_show)
    s = sub.add_parser("encrypt", help="encrypt a plain vault once, then unlock the daemon")
    s.add_argument("--stdin", action="store_true", help="read the new passphrase twice from standard input")
    s.set_defaults(func=_cmd_encrypt)
    try:
        args = ap.parse_args(argv)
    except SystemExit as exc:
        return exc.code if isinstance(exc.code, int) else 2
    func = getattr(args, "func", None)
    if func is None:
        ap.print_usage(sys.stderr)
        return 2
    try:
        return func(args, config.paths())
    except register.RegisterError as err:
        print("awb vault: %s" % _register_detail(err), file=sys.stderr)
        return 2
    except VaultError as err:
        print("awb vault: %s" % err, file=sys.stderr)
        return 2
    except OSError as err:
        print("awb vault: %s (operating system error)" % type(err).__name__, file=sys.stderr)
        return 2
    except (ValueError, RuntimeError) as err:
        print("awb vault: %s (invalid data)" % type(err).__name__, file=sys.stderr)
        return 2


parts.join(__name__, "awb.vault_client", "awb.handover")


if __name__ == "__main__":
    sys.exit(main())
