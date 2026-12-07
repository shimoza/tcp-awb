"""Path.exists(), is_dir() and is_file() as they answered up to Python 3.13 (Q-0034, the move to Ubuntu 26.04).

Up to 3.13 the three answered False only when the path is not there (ENOENT, ENOTDIR, EBADF, ELOOP) and raised every
other OSError, a folder this user cannot search (EACCES) among them. From 3.14 on they answer False for any OSError,
like os.path.isdir. The places that turn an unreadable folder into a refusal (`except OSError: ...`) use these, so
an unreadable folder stays an error on every version and never reads as "not there".

Standard library only.
"""

from __future__ import annotations

import errno
import os
import stat

_ABSENT = (errno.ENOENT, errno.ENOTDIR, errno.EBADF, errno.ELOOP)


def _mode(path) -> int | None:
    try:
        return os.stat(path).st_mode
    except OSError as e:
        if e.errno in _ABSENT:
            return None
        raise
    except ValueError:      # a NUL byte in the path: False, as pathlib answers
        return None


def exists(path) -> bool:
    return _mode(path) is not None


def is_dir(path) -> bool:
    mode = _mode(path)
    return mode is not None and stat.S_ISDIR(mode)


def is_file(path) -> bool:
    mode = _mode(path)
    return mode is not None and stat.S_ISREG(mode)
