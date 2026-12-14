"""What `awb clean` needs to run on Windows with Windows Python as well as on Linux (B-138, the owner's word of
2026-12-11: the corporate VPN blocks every packet from WSL, so the laptop edition runs natively on Windows 11).

The module imports the standard library only and never fails to import on either system:

- `windows()` is the one switch of the code that branches by system (tests patch `sys.platform`);
- `NOFOLLOW`, `DIRECTORY`, `NONBLOCK` and `BINARY` are the flags of `os.open`, 0 where the system has none. Windows
  opens a descriptor in text mode unless `O_BINARY` is given, which turns every LF into CRLF on write, so every
  `os.open` of a file in the clean path adds `BINARY`;
- `dir_fd_ok()` says whether `os.open` takes `dir_fd` (never on Windows: the callers fall back to plain paths);
- `lock(fd)` and `try_lock(fd)` take an exclusive lock of an open descriptor: `fcntl.flock` on Linux,
  `msvcrt.locking` of the first byte on Windows (a lock file, never a folder: Windows cannot open one);
- `chmod`/`fchmod` set a mode where the system has modes. On Windows only the read-only flag exists; the folders
  of the laptop live under %USERPROFILE%, which the ACL of the user profile keeps to the user (`awb clean doctor`
  says so), and the call changes nothing;
- `user_name()` is the login name (`getpass.getuser()`, no pwd module on Windows);
- `poppler(name)` is the path of a poppler tool: AWB_POPPLER (a folder) first, then PATH; `POPPLER_HINT` names
  what to install where it is missing;
- `utf8_console()` makes stdout and stderr write UTF-8 with errors=replace, so a cp1252 console never crashes on a
  name it cannot show.
"""
from __future__ import annotations

import getpass
import os
import shutil
import sys
from pathlib import Path

POPPLER_ENV = "AWB_POPPLER"
POPPLER_TOOLS = ("pdftotext", "pdfinfo", "pdftoppm")
POPPLER_URL = "https://github.com/oschwartz10612/poppler-windows/releases"
POPPLER_HINT_WINDOWS = ("poppler is missing: download the release zip of poppler-windows (%s), unpack it, for "
                        "example to C:\\Tools\\poppler, and set AWB_POPPLER to its Library\\bin folder (setx "
                        "AWB_POPPLER C:\\Tools\\poppler\\Library\\bin, then open a new terminal)" % POPPLER_URL)
POPPLER_HINT_MAC = "poppler is missing: install it with Homebrew (brew install poppler)"
POPPLER_HINT_LINUX = "poppler is missing: install poppler-utils (sudo apt install poppler-utils)"

NOFOLLOW = getattr(os, "O_NOFOLLOW", 0)
DIRECTORY = getattr(os, "O_DIRECTORY", 0)
NONBLOCK = getattr(os, "O_NONBLOCK", 0)
BINARY = getattr(os, "O_BINARY", 0)


def windows() -> bool:
    return sys.platform == "win32"


def mac() -> bool:
    return sys.platform == "darwin"


def system_path(path: Path) -> Path:
    """The path without the links macOS itself puts at its root: /tmp, /var and /etc are links to /private/... in a
    folder only the system writes, so they are no link of a user. Every other path, and every other system, as it is."""
    if mac() and path.is_absolute() and len(path.parts) > 1 and path.parts[1] in ("tmp", "var", "etc"):
        return Path("/private", *path.parts[1:])
    return path


def dir_fd_ok() -> bool:
    return os.open in os.supports_dir_fd and bool(DIRECTORY)


def lock(fd: int) -> None:
    """An exclusive lock of the open descriptor, waiting for it. Released when the descriptor is closed."""
    _lock(fd, wait=True)


def try_lock(fd: int) -> bool:
    """An exclusive lock without waiting: False when another process holds it."""
    return _lock(fd, wait=False)


def _lock(fd: int, wait: bool) -> bool:
    if windows():
        import msvcrt

        os.lseek(fd, 0, os.SEEK_SET)
        while True:
            try:
                # one byte at offset 0; LK_LOCK retries for 10 s and then fails, so it is looped while waiting
                msvcrt.locking(fd, msvcrt.LK_LOCK if wait else msvcrt.LK_NBLCK, 1)
                return True
            except OSError:
                if not wait:
                    return False
    import fcntl

    try:
        fcntl.flock(fd, fcntl.LOCK_EX if wait else fcntl.LOCK_EX | fcntl.LOCK_NB)
    except BlockingIOError:
        return False
    return True


def chmod(path, mode: int) -> None:
    """The mode where the system has modes; on Windows nothing (the profile ACL keeps the folder to the user)."""
    if not windows():
        os.chmod(path, mode)


def fchmod(fd: int, mode: int) -> None:
    if not windows() and hasattr(os, "fchmod"):
        os.fchmod(fd, mode)


def user_name() -> str:
    """The login name: the password database by uid where there is one (Linux), else getpass (Windows)."""
    try:
        import pwd
    except ImportError:
        return getpass.getuser()
    return pwd.getpwuid(os.getuid()).pw_name


def is_root() -> bool:
    return hasattr(os, "geteuid") and os.geteuid() == 0


def poppler(name: str) -> str | None:
    """The path of the poppler tool `name` (pdftotext, pdfinfo, pdftoppm, pdfdetach): in the folder of AWB_POPPLER
    first, then on PATH. None when it is in neither."""
    folder = os.environ.get(POPPLER_ENV, "").strip().strip('"')
    if folder:
        for candidate in ((name + ".exe", name) if windows() else (name,)):
            path = Path(folder) / candidate
            if path.is_file():
                return str(path)
    return shutil.which(name)


def poppler_hint() -> str:
    if mac():
        return POPPLER_HINT_MAC
    return POPPLER_HINT_WINDOWS if windows() else POPPLER_HINT_LINUX


def utf8_console() -> None:
    """stdout and stderr write UTF-8 and replace what cannot be written (a cp1252 console of Windows)."""
    if not windows():
        return
    for stream in (sys.stdout, sys.stderr):
        reconfigure = getattr(stream, "reconfigure", None)
        if reconfigure is None:
            continue
        try:
            reconfigure(encoding="utf-8", errors="replace")
        except (ValueError, OSError):
            pass


def user_install() -> bool:
    """awb lies in the user site of this Python (pip install --user). Here and not in awb/cleanupdate.py, so that
    awb/laptop.py does not pull the laptop edition into the units of the host (the deploy table)."""
    import site
    from pathlib import Path

    try:
        return Path(__file__).resolve().is_relative_to(Path(site.getusersitepackages()).resolve())
    except (OSError, ValueError, AttributeError):
        return False
