#!/usr/bin/env python3
"""A folder or a file below the home of a lesser user, made by root without following a link.

seal/setup.sh runs as root and keeps a few places below the work user's home: its client folder, the folders of
the shared side that the owner's units write into, two root owned files. The work user owns the folders around
them, so a name there can be a link at any moment. This helper walks from the home by descriptor, opens every part
with O_NOFOLLOW and O_DIRECTORY and changes owner and mode on the descriptor, never on a path. A link or a file
where a folder must be ends it with exit 3 and one line.

    workpath.py dir  HOME REL MODE OWNER GROUP      make REL (and its parents) as folders, set owner and mode
    workpath.py own  HOME REL OWNER GROUP           owner and group of the folder REL
    workpath.py mode HOME REL MODE                  mode of the folder REL
    workpath.py file HOME REL MODE OWNER GROUP SRC  REL becomes a copy of SRC, written beside it and renamed

MODE is octal, `-` keeps what is there. OWNER and GROUP are names or numbers, `-` keeps what is there.
"""
import grp
import os
import pwd
import secrets
import sys

REFUSED = 3
_DIR = os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW | os.O_CLOEXEC


class Refused(Exception):
    pass


def _uid(name: str) -> int:
    return -1 if name == "-" else int(name) if name.isdigit() else pwd.getpwnam(name).pw_uid


def _gid(name: str) -> int:
    return -1 if name == "-" else int(name) if name.isdigit() else grp.getgrnam(name).gr_gid


def _parts(rel: str) -> list[str]:
    parts = [x for x in rel.split("/") if x]
    if not parts or rel.startswith("/") or any(x in (".", "..") for x in parts):
        raise Refused("the place is a plain path below the home")
    return parts


def _step(parent: int, name: str, make: bool) -> int:
    if make:
        try:
            os.mkdir(name, 0o700, dir_fd=parent)
        except FileExistsError:
            pass
    try:
        return os.open(name, _DIR, dir_fd=parent)
    except OSError:
        raise Refused("a link or a file stands where a folder of the work user must be") from None


def walk(home: str, parts: list[str], make: bool = False) -> int:
    """The descriptor of the folder HOME/parts..., every part opened without following a link."""
    try:
        here = os.open(home, _DIR)
    except OSError:
        raise Refused("the home is no folder") from None
    for name in parts:
        try:
            nxt = _step(here, name, make)
        finally:
            os.close(here)
        here = nxt
    return here


def _set(fd: int, mode: str, owner: str, group: str) -> None:
    uid, gid = _uid(owner), _gid(group)
    if uid != -1 or gid != -1:
        os.fchown(fd, uid, gid)
    if mode != "-":
        os.fchmod(fd, int(mode, 8))         # after the owner: a change of owner drops the setgid bit


def main(argv: list[str]) -> int:
    try:
        what, home, rel = argv[0], argv[1], argv[2]
        parts = _parts(rel)
        if what == "dir":
            mode, owner, group = argv[3:6]
            fd = walk(home, parts, make=True)
            try:
                _set(fd, mode, owner, group)
            finally:
                os.close(fd)
        elif what in ("own", "mode"):
            fd = walk(home, parts)
            try:
                _set(fd, *(("-", argv[3], argv[4]) if what == "own" else (argv[3], "-", "-")))
            finally:
                os.close(fd)
        elif what == "file":
            mode, owner, group, src = argv[3:7]
            with open(src, "rb") as fh:
                data = fh.read()
            parent = walk(home, parts[:-1])
            tmp = ".awb-setup.%s" % secrets.token_hex(6)
            try:
                fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW | os.O_CLOEXEC, 0o600,
                             dir_fd=parent)
                try:
                    with os.fdopen(os.dup(fd), "wb") as out:
                        out.write(data)
                    _set(fd, mode, owner, group)
                    os.rename(tmp, parts[-1], src_dir_fd=parent, dst_dir_fd=parent)
                except BaseException:
                    try:
                        os.unlink(tmp, dir_fd=parent)
                    except OSError:
                        pass
                    raise
                finally:
                    os.close(fd)
            finally:
                os.close(parent)
        else:
            raise IndexError
    except Refused as err:
        print("workpath: refused: %s" % err, file=sys.stderr)
        return REFUSED
    except (IndexError, ValueError, KeyError):
        print("workpath: usage: dir|own|mode|file HOME REL ...", file=sys.stderr)
        return 2
    except OSError as err:
        print("workpath: %s" % type(err).__name__, file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
