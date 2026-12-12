"""Windows as far as Linux can show it, for the tests of the Windows laptop edition (B-138, 2026-12-11).

Run as a script: `python tests/winsim.py ARG...` installs the simulation and runs `awb ARG...`. What it does to this
process before awb is imported:

- sys.platform is "win32"; fcntl, pwd, grp, resource, termios and pty cannot be imported; a module msvcrt with
  `locking` (on top of the real lockf) is there;
- os has no O_NOFOLLOW, O_DIRECTORY, O_NONBLOCK, O_CLOEXEC, fchmod, fchown, getuid, geteuid and the like;
  os.supports_dir_fd is empty and every call with dir_fd raises NotImplementedError, as on Windows; os.open of a
  folder raises PermissionError; os.listdir and os.scandir of a descriptor raise TypeError;
- os.O_BINARY exists. An os.open of a file without it is a descriptor in text mode on Windows (every LF written
  becomes CRLF): it is recorded;
- a text file opened for writing without `newline` gets CRLF line ends, as Python on Windows writes them.

Every recorded finding goes, one per line, into the file named by WINSIM_LOG at exit.
"""
from __future__ import annotations

import atexit
import builtins
import io
import os
import signal
import sys
import sysconfig
import types

FAKE_BINARY = 0x8000
FOUND: list[str] = []
REMOVED_OS = ("O_NOFOLLOW", "O_DIRECTORY", "O_NONBLOCK", "O_CLOEXEC", "O_NOCTTY", "O_SYNC", "O_DSYNC", "O_ACCMODE",
              "O_PATH", "O_TMPFILE", "fchmod", "fchown", "lchown", "chown", "getuid", "geteuid", "getgid", "getegid",
              "getpgid", "killpg", "setsid", "statvfs", "sync", "mkfifo", "getgroups", "lchmod")
REMOVED_SIGNALS = ("SIGKILL", "SIGXFSZ", "SIGHUP", "SIGQUIT", "SIGALRM", "SIGUSR1", "SIGUSR2", "SIGCHLD")
BLOCKED = ("fcntl", "pwd", "grp", "resource", "termios", "pty", "tty")
PRELOAD = ("subprocess", "selectors", "socket", "socketserver", "http.server", "http.client", "urllib.request",
           "urllib.parse", "mimetypes", "getpass", "uuid", "platform", "locale", "zipfile", "email.utils", "webbrowser",
           "concurrent.futures", "concurrent.futures.process", "multiprocessing", "multiprocessing.connection",
           "multiprocessing.pool", "asyncio", "ctypes", "zlib", "hashlib", "secrets", "sqlite3",
           "xml.etree.ElementTree", "html.parser", "gzip", "tarfile", "shlex", "threading", "queue", "signal")
DIR_FD_FUNCS = ("open", "stat", "lstat", "unlink", "remove", "rmdir", "mkdir", "replace", "rename", "link", "chmod",
                "utime", "readlink", "symlink", "access")


def _note(what: str) -> None:
    """The finding and the first frame of awb that led to it (module and line), never a value."""
    frame = sys._getframe(1)
    while frame is not None and "/awb/" not in frame.f_code.co_filename.replace("\\", "/"):
        frame = frame.f_back
    where = ("%s:%d" % (frame.f_code.co_filename.replace("\\", "/").rsplit("/awb/", 1)[1], frame.f_lineno)
             if frame is not None else "?")
    FOUND.append("%s at %s" % (what, where))


def _fake_msvcrt(real_fcntl):
    mod = types.ModuleType("msvcrt")
    mod.LK_UNLCK, mod.LK_LOCK, mod.LK_NBLCK, mod.LK_RLCK, mod.LK_NBRLCK = 0, 1, 2, 3, 4

    def locking(fd, mode, nbytes):
        if mode == mod.LK_UNLCK:
            real_fcntl.lockf(fd, real_fcntl.LOCK_UN, nbytes, 0)
            return
        flags = real_fcntl.LOCK_EX | (real_fcntl.LOCK_NB if mode == mod.LK_NBLCK else 0)
        try:
            real_fcntl.lockf(fd, flags, nbytes, 0)
        except OSError as err:
            raise PermissionError(13, "Permission denied") from err

    mod.locking = locking
    return mod


def _wrap_dir_fd(name: str) -> None:
    real = getattr(os, name)

    def wrapped(*args, **kw):
        if any(kw.get(k) is not None for k in ("dir_fd", "src_dir_fd", "dst_dir_fd")):
            _note("dir_fd: os.%s" % name)
            raise NotImplementedError("dir_fd unavailable on this platform")
        if name in ("chmod", "link") and "follow_symlinks" in kw:
            _note("follow_symlinks: os.%s" % name)
            raise NotImplementedError("%s: follow_symlinks unavailable on this platform" % name)
        return real(*args, **kw)

    wrapped.__name__ = name
    setattr(os, name, wrapped)


def install() -> None:
    import fcntl as real_fcntl
    import importlib
    import shutil
    import ssl
    import tempfile

    # the standard modules that choose their system at import are imported as Linux ones, before the switch
    for name in PRELOAD:
        try:
            importlib.import_module(name)
        except ImportError:
            pass

    real_open = os.open
    for name in DIR_FD_FUNCS:
        if hasattr(os, name):
            _wrap_dir_fd(name)
    wrapped_open = os.open

    def os_open(path, flags, mode=0o777, *, dir_fd=None):
        if dir_fd is None and not isinstance(path, int) and os.path.isdir(path):
            _note("os.open of a folder")
            raise PermissionError(13, "Permission denied")
        if not flags & FAKE_BINARY and dir_fd is None:
            _note("text-mode descriptor: os.open without O_BINARY")
        return wrapped_open(path, flags & ~FAKE_BINARY, mode, dir_fd=dir_fd)

    os.open = os_open
    del real_open
    for name in ("listdir", "scandir"):
        real = getattr(os, name)

        def by_path(path=".", _real=real, _name=name):
            if isinstance(path, int):
                _note("%s of a descriptor" % _name)
                raise TypeError("%s: path should be string, bytes or os.PathLike, not int" % _name)
            return _real(path)

        setattr(os, name, by_path)
    for name in REMOVED_OS:
        if hasattr(os, name):
            delattr(os, name)
    for name in REMOVED_SIGNALS:
        if hasattr(signal, name):
            delattr(signal, name)
    os.O_BINARY = FAKE_BINARY
    os.O_NOINHERIT = 0
    os.supports_dir_fd = set()
    os.supports_fd = set()
    os.supports_follow_symlinks = {os.stat}
    shutil._use_fd_functions = False

    def which(cmd, mode=os.F_OK | os.X_OK, path=None):
        """PATH as Windows reads it for a program: NAME.exe (PATHEXT), never a file without the suffix."""
        names = [cmd] if cmd.lower().endswith(".exe") else [cmd + ".exe"]
        for folder in (os.environ.get("PATH", "") if path is None else path).split(os.pathsep):
            for name in names:
                candidate = os.path.join(folder, name)
                if folder and os.path.isfile(candidate):
                    return candidate
        return None

    shutil.which = which
    tempfile.TemporaryFile = tempfile.NamedTemporaryFile         # as on Windows (no O_TMPFILE there)
    tempfile._bin_openflags |= FAKE_BINARY
    tempfile._text_openflags |= FAKE_BINARY
    for name in BLOCKED:
        sys.modules[name] = None
    sys.modules["msvcrt"] = _fake_msvcrt(real_fcntl)
    # the Windows certificate store is not on Linux: the default context reads the files of the system instead
    ssl.SSLContext._load_windows_store_certs = lambda self, storename, purpose: self.set_default_verify_paths()
    # Python 3.14 reads the build data of the interpreter on first use, by a name made of sys.platform: read it now
    sysconfig.get_config_vars()
    sys.platform = "win32"

    real_io_open = io.open

    def text_open(file, mode="r", buffering=-1, encoding=None, errors=None, newline=None, closefd=True,
                  opener=None):
        if "b" not in mode and any(c in mode for c in "wax+") and newline is None:
            newline = "\r\n"
        return real_io_open(file, mode, buffering, encoding, errors, newline, closefd, opener)

    io.open = text_open
    builtins.open = text_open

    def dump() -> None:
        log = os.environ.get("WINSIM_LOG")
        if log:
            with real_io_open(log, "a", encoding="utf-8", newline="\n") as fh:
                for line in FOUND:
                    fh.write(line + "\n")

    atexit.register(dump)


def main(argv: list[str]) -> int:
    install()
    from awb import cli

    return cli.main(argv)


if __name__ == "__main__":
    sys.path[0:1] = []                    # never the tests folder as a place of modules
    sys.exit(main(sys.argv[1:]))
