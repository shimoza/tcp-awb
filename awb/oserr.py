"""The one line a command prints for an operating system error: the class, the cause in plain words and the next
step.

Before 2026-12-23 every command printed the class alone, `awb write: FileNotFoundError (operating system error)`,
because the text of the error can carry a file name and a file name can hold a name. That kept the rule and hid the
cause: which file, of which place, and what to do. The line now says, after the same first words:

- which word of the command line the path is, when the user typed it: "the path given as word 3 of the command".
  The word itself is not repeated: no message of the Workbench repeats an argument (awb/cli.py), since a path can
  hold a name and the line may land in a log;
- else the place by its kind and its root folder, never the name below it: the vault, the shared side, the
  knowledge base, a project folder by its code, the settings of the user;
- the cause by the error number (not there, not allowed for this user, a folder where a file is expected, the
  disk is full ...) and one next step where there is an obvious one;
- a vault that is not there at all is said as that: the machine has no vault, as a laptop.

Nothing else of the error is printed: no file name below a place and none of its own text.
"""
from __future__ import annotations

import errno
import os
import sys
from pathlib import Path

LABEL = "operating system error"

_CAUSES = {
    errno.ENOENT: "is not there",
    errno.EACCES: "is closed to this user",
    errno.EPERM: "is closed to this user",
    errno.EISDIR: "is a folder where a file is expected",
    errno.ENOTDIR: "is no folder, or a part of its path is none",
    errno.EEXIST: "is there already",
    errno.ENOTEMPTY: "is a folder that is not empty",
    errno.ELOOP: "is a link where none is followed",
    errno.EROFS: "lies on a file system that is read-only for this process",
    errno.ENOSPC: "could not be written: the disk is full",
    errno.EDQUOT: "could not be written: the quota of the disk is used up",
    errno.EMFILE: "could not be opened: this process has too many open files",
    errno.ENAMETOOLONG: "has a name that is too long",
    errno.EBUSY: "is in use",
    errno.ETXTBSY: "is in use",
}
_STEPS = {
    errno.ENOENT: "check the path",
    errno.EACCES: "run the command as the user the place belongs to",
    errno.EPERM: "run the command as the user the place belongs to",
    errno.ENOSPC: "free space, then run the command again",
}


def _user() -> str:
    try:
        import pwd

        return pwd.getpwuid(os.geteuid()).pw_name
    except Exception:           # Windows, or a uid without an entry
        return os.environ.get("USERNAME") or os.environ.get("USER") or "this user"


def _same(a: str, b: str) -> bool:
    try:
        return os.path.abspath(a) == os.path.abspath(b)
    except (OSError, ValueError):
        return False


def _typed(name: str, argv) -> str | None:
    """How the line names the path `name` when it is a word of the command line: by its position, counted after
    `awb`, never by its text."""
    for n, word in enumerate(argv, 1):
        if isinstance(word, str) and word and not word.startswith("-") and _same(word, name):
            return "the path given as word %d of the command" % n
    return None


def _inside(name: str, root) -> bool:
    try:
        path, root = os.path.abspath(name), os.path.abspath(str(root))
    except (OSError, ValueError):
        return False
    return path == root or path.startswith(root.rstrip(os.sep) + os.sep)


def _place(name: str) -> tuple[str, str | None]:
    """(the place of `name` by its kind and root, a line when the root itself is missing)."""
    try:
        from awb import codes, config

        p = config.paths()
    except Exception:
        return "", None
    for root, kind, gone in (
            (p.vault, "the vault", "this machine has no vault: run the command on the owner's side of the Workbench "
                                   "host"),
            (p.kb, "the knowledge base", "this machine has no knowledge base"),
            (p.shared, "the shared side", "this machine has no shared side: no project was started here")):
        if _inside(name, root):
            missing = None if os.path.isdir(root) else "%s %s is not there (%s)" % (kind, root, gone)
            return "a file or folder of %s (%s)" % (kind, root), missing
    if _inside(name, p.projects_root):
        first = Path(os.path.relpath(os.path.abspath(name), os.path.abspath(str(p.projects_root)))).parts[:1]
        if first and codes.is_project_code(first[0]):
            return "a file or folder of the project %s" % first[0], None
    home = os.path.expanduser("~")
    for sub, kind in ((".config/awb", "the settings of this user (~/.config/awb)"),
                      (".local/state", "the state folder of this user (~/.local/state)"),
                      (".password-store", "the password store of this user")):
        if home and _inside(name, os.path.join(home, sub)):
            return "a file or folder of %s" % kind, None
    return "", None


def cause(err: BaseException, argv=None) -> str:
    """The cause and the next step of `err` in plain words, "" for an error that is no OSError or names nothing
    more than its class. `argv` is the command line (default: the one of this process)."""
    if not isinstance(err, OSError):
        return ""
    argv = sys.argv[1:] if argv is None else list(argv)
    number = err.errno
    what = _CAUSES.get(number)
    names = [n for n in (err.filename, err.filename2) if isinstance(n, (str, bytes, os.PathLike))]
    names = [os.fsdecode(n) for n in names]
    if what is None:
        # a number without a line of its own: the words of the system for the number. The text the error carries
        # itself is never printed: the code that raised it chose it, and it can be a path
        return os.strerror(number)[:120] if type(number) is int else ""
    step = _STEPS.get(number)
    for name in names:
        typed = _typed(name, argv)
        if typed is not None:
            return "%s %s%s" % (typed, what, ": %s" % step if step else "")
    for name in names:
        place, missing = _place(name)
        if missing is not None and number == errno.ENOENT:
            return missing
        if place:
            more = " (%s)" % _user() if number in (errno.EACCES, errno.EPERM) else ""
            return "%s %s%s%s" % (place, what, more, ": %s" % step if step and number != errno.ENOENT else "")
    more = " (%s)" % _user() if number in (errno.EACCES, errno.EPERM) else ""
    subject = "a file or folder the command needs" if names else "something the command needs"
    return "%s %s%s%s" % (subject, what, more, ": %s" % step if step and number != errno.ENOENT else "")


def line(err: BaseException, argv=None) -> str:
    """`CLASS (operating system error)` and, where there is one, `: CAUSE`. What a command prints after its own
    name."""
    more = cause(err, argv)
    return "%s (%s)%s" % (type(err).__name__, LABEL, ": %s" % more if more else "")
