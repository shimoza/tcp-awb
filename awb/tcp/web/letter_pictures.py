"""The pictures of a finished text on the console (awb/tcp/web/texts.py): `![what it shows](img/switch.png)` in a
letter or report shows the PNG or JPEG beside the text, so that the owner copies it into a mail or saves the mail as a
file with its pictures.

Only a file below the folder of the text is read, no folder or file is opened through a link, a picture goes out without
its metadata and one whose metadata still carries a registered name stays out. What cannot be shown is named in its
place, never dropped without a word."""
from __future__ import annotations

import base64
import html
import os
import stat
import urllib.parse
from pathlib import Path

from awb import images

ONE_MAX = 5 * 1024 * 1024
ALL_MAX = 7 * 1024 * 1024
"""All pictures of one text: as base64 inside JSON they fit the 12 MiB answer the gateway passes on."""
WIDTH_MAX = 700
"""The width a mail shows a picture at most: a screenshot of a wide screen would run out of the window."""
TYPES = {"png": "image/png", "jpg": "image/jpeg"}


class NoPicture(Exception):
    """Why a picture is not shown, in words for the page."""


def size(data: bytes) -> tuple[int, int] | None:
    """(width, height) of a PNG or JPEG."""
    if images.picture_format(data) == "png":
        return int.from_bytes(data[16:20], "big"), int.from_bytes(data[20:24], "big")
    pos = 2
    while pos + 9 <= len(data) and data[pos] == 0xFF:
        marker = data[pos + 1]
        if 0xC0 <= marker <= 0xCF and marker not in (0xC4, 0xC8, 0xCC):
            return int.from_bytes(data[pos + 7:pos + 9], "big"), int.from_bytes(data[pos + 5:pos + 7], "big")
        pos += 2 + int.from_bytes(data[pos + 2:pos + 4], "big")
    return None


def _read(folder: Path, pieces: list[str]) -> bytes:
    flags = os.O_RDONLY | os.O_NOFOLLOW | os.O_CLOEXEC | os.O_NONBLOCK
    here = os.open(folder, flags | os.O_DIRECTORY)
    try:
        for piece in pieces[:-1]:
            below = os.open(piece, flags | os.O_DIRECTORY, dir_fd=here)
            os.close(here)
            here = below
        with os.fdopen(os.open(pieces[-1], flags, dir_fd=here), "rb") as f:
            if not stat.S_ISREG(os.fstat(f.fileno()).st_mode):
                raise NoPicture("not a file")
            data = f.read(ONE_MAX + 1)
    except PermissionError:
        raise NoPicture("the file is not readable for the console") from None
    except OSError:
        raise NoPicture("no such file beside the text") from None
    finally:
        os.close(here)
    if len(data) > ONE_MAX:
        raise NoPicture("larger than %d MB" % (ONE_MAX // 1048576))
    return data


class Pictures:
    """The pictures of one text; `html_of` is the callback of mdhtml.md_body. With `cid` a picture is named by its
    content id for a mail file, else it stands in the page itself."""

    def __init__(self, p, folder: Path, cid: bool = False):
        self.p, self.folder, self.cid = p, folder, cid
        self.shown: list[tuple[str, bytes]] = []        # (png or jpg, bytes) in the order of the text
        self.missing: list[str] = []
        self.total = 0

    def _data(self, link: str) -> tuple[str, bytes]:
        rel = urllib.parse.unquote(link)
        rel = rel[2:] if rel.startswith("./") else rel
        pieces = rel.split("/")
        if ":" in pieces[0] or any(x in ("", ".", "..") or "\\" in x or "\0" in x for x in pieces):
            raise NoPicture("only a file beside the text is shown")
        if pieces[-1].lower().endswith(".svg"):
            pieces[-1] = pieces[-1][:-4] + ".png"       # no mail program shows a drawing: its PNG stands beside it
            try:
                raw = _read(self.folder, pieces)
            except NoPicture:
                raise NoPicture("a mail needs a PNG of this drawing beside it") from None
        else:
            raw = _read(self.folder, pieces)
        fmt = images.picture_format(raw)
        if fmt not in TYPES or not images.shows_pixels(raw):
            raise NoPicture("a mail needs a PNG or JPEG")
        raw = images.scrubbed(fmt, raw)
        if any(not f["weak"] for f in images.name_findings(self.p, fmt, raw)):
            raise NoPicture("its metadata carries a name")
        if self.total + len(raw) > ALL_MAX:
            raise NoPicture("the pictures of this text are larger than %d MB together" % (ALL_MAX // 1048576))
        self.total += len(raw)
        return fmt, raw

    def html_of(self, alt: str, link: str) -> str:
        try:
            fmt, raw = self._data(link)
        except NoPicture as why:
            name = link.rsplit("/", 1)[-1]
            self.missing.append("%s: %s" % (name, why))
            return "<em>[Picture not shown: %s]</em>" % html.escape(alt or name, quote=False)
        self.shown.append((fmt, raw))
        src = ("cid:%s" % content_id(len(self.shown)) if self.cid else
               "data:%s;base64,%s" % (TYPES[fmt], base64.b64encode(raw).decode("ascii")))
        wide = size(raw)
        return '<img src="%s" alt="%s"%s>' % (src, html.escape(alt, quote=True),
                                              ' width="%d"' % min(wide[0], WIDTH_MAX) if wide else "")


def content_id(n: int) -> str:
    return "picture-%d@console" % n


def alt_only(alt: str, link: str) -> str:
    """A picture for a reader of the shared reports: its words alone."""
    return "<em>[Picture: %s]</em>" % html.escape(alt or link.rsplit("/", 1)[-1], quote=False)
