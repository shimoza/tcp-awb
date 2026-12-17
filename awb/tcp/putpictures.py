"""Released pictures in a put of a page (ask 2026-12-17-tcp-bqxi-4, the owner's word of 2026-12-17).

His own console screenshots enter as pictures of the intake (awb/images.py): held on the vault side, released after his
look into `input/<file id>-img/` of the project. A project shows such a picture in a deliverable by its path under
`input/<file id>-img/` (a link relative to the page or the same bytes embedded as a data URI). A put of an HTML or
Markdown page whose every image is a released picture of the same project passes the picture rule of the put without
--internal-image; any other image keeps the rule of today (only the owner's --internal-image).

A picture counts as released by its content: the sha256 of its bytes (the file the link names or the bytes of the
data URI) is one the release recorded for that project. The session side reads the release record beside the folder,
`input/.<file id>-img.json`. The key service reads its own record (the rows of the manifests on the vault side,
`released_sha256` and `project`) and the files in the project folder itself, so a record or a picture a session
changed does not pass there. A picture changed after its release has another hash and needs --internal-image again. Whatever
the check cannot read (a page that is no UTF-8, an image form it does not know, a link outside input/<file id>-img/, a
link through a symbolic link, a file it cannot open) is no released picture: the rule of today holds.
"""
from __future__ import annotations

import base64
import binascii
import hashlib
import html
import os
import posixpath
import re
import urllib.parse
from dataclasses import dataclass, field
from pathlib import Path

from awb import images, safefile

PAGE_SUFFIXES = (".html", ".htm", ".md", ".markdown")
PAGE_MAX = 64 * 1024 * 1024
"""A page larger than this is not read for released pictures: the rule of today holds."""
DIR_MAX = 1024

_IMG_TAG_RE = re.compile(r"""<img(?=[\s/>])(?:"[^"]*"|'[^']*'|[^'">])*>""", re.I)
_ATTR_RE = re.compile(r"""([a-zA-Z_:][-a-zA-Z0-9_:.]*)\s*=\s*("[^"]*"|'[^']*'|[^\s"'=<>`]+)""")
_MD_IMAGE_RE = re.compile(r"""!\[[^\]]*\]\s*\(\s*(?:<([^<>\n]*)>|([^\s()<>]+))"""
                          r"""(?:\s+(?:"[^"\n]*"|'[^'\n]*'|\([^()\n]*\)))?\s*\)""")
_DATA_RE = re.compile(r"^data:image/(?:png|jpeg|jpg|webp)(?:;[a-z0-9.+=-]+)*;base64,([A-Za-z0-9+/=\s]+)$", re.I)
_SCHEME_RE = re.compile(r"^[a-zA-Z][a-zA-Z0-9+.-]*:")
_INPUT_IMG_RE = re.compile(r"^input/([A-Za-z0-9][A-Za-z0-9-]{0,40})-img/(.+)$")


@dataclass
class Verdict:
    """What the check found in a page: how many images, the released ones (their path below input/) and why the
    others are none. `ok` only when there is at least one image and every one is released."""

    images: int = 0
    released: list[str] = field(default_factory=list)
    others: list[str] = field(default_factory=list)

    @property
    def ok(self) -> bool:
        return self.images > 0 and not self.others and len(self.released) == self.images


def page_kind(name) -> bool:
    """True for a file the picture rule of a page applies to (HTML or Markdown)."""
    return os.path.splitext(str(name or ""))[1].lower() in PAGE_SUFFIXES


def clean_dir(rel_dir) -> str | None:
    """The folder of the page below the project folder as a plain relative POSIX path ("" for the top), None for
    anything else (absolute, above the project, a control character, too long)."""
    if not isinstance(rel_dir, str) or len(rel_dir) > DIR_MAX or "\\" in rel_dir:
        return None
    if any(ord(c) < 32 or ord(c) == 127 for c in rel_dir) or rel_dir.startswith("/"):
        return None
    norm = posixpath.normpath(rel_dir) if rel_dir else "."
    if norm == ".":
        return ""
    if norm == ".." or norm.startswith("../"):
        return None
    return norm


def sources(text: str) -> tuple[list[str | None], str]:
    """(the source of each image of the page, None where it has none or more than one way to name it; the page with
    every image it read taken out). The rest is what `xchg.embeds_picture_bytes` judges: an image form left in it is
    one this check does not read."""
    found: list[str | None] = []

    def tag(m: re.Match) -> str:
        attrs: dict[str, str] = {}
        for name, value in _ATTR_RE.findall(m.group(0)[4:]):
            attrs.setdefault(name.lower(), value[1:-1] if value[:1] in "\"'" else value)
        src = attrs.get("src")
        # a srcset names other pictures beside src: not read, so the page keeps the rule of today
        found.append(html.unescape(src) if isinstance(src, str) and "srcset" not in attrs else None)
        return " "

    def markdown(m: re.Match) -> str:
        found.append(m.group(1) if m.group(1) is not None else m.group(2))
        return " "

    rest = _IMG_TAG_RE.sub(tag, text)
    rest = _MD_IMAGE_RE.sub(markdown, rest)
    return found, rest


def _bytes_of(src: str, rel_dir: str, read) -> tuple[str | None, bytes | None, str]:
    """(the path below the project folder or None for a data URI, the bytes, why not) of one image source."""
    src = src.strip()
    m = _DATA_RE.match(src)
    if m:
        try:
            return None, base64.b64decode(re.sub(r"\s+", "", m.group(1)), validate=True), ""
        except (binascii.Error, ValueError):
            return None, None, "an embedded picture that cannot be decoded"
    if not src or _SCHEME_RE.match(src) or src.startswith(("/", "\\")) or any(c in src for c in "?#\\"):
        return None, None, "no picture of the project folder"
    rel = urllib.parse.unquote(src)
    if any(ord(c) < 32 or ord(c) == 127 for c in rel) or "\\" in rel:
        return None, None, "no picture of the project folder"
    joined = posixpath.normpath(posixpath.join(rel_dir, rel))
    m = _INPUT_IMG_RE.match(joined)
    if not m or not (images._PLAIN_NAME_RE.match(m.group(2)) or images.safe_tree_path(m.group(2))):
        return None, None, "no picture of input/FILEID-img/"
    try:
        return joined, read(joined), ""
    except (OSError, ValueError):
        return joined, None, "a picture that cannot be read"


def judge(data: bytes, rel_dir: str, read, released: dict[str, dict[str, str]]) -> Verdict:
    """The verdict on the bytes of a page in the folder `rel_dir` of the project: `read(path)` gives the bytes of a
    file below the project folder, `released` is file id -> {sha256 -> path below input/<file id>-img/} of the
    release record the caller trusts."""
    v = Verdict()
    try:
        text = data.decode("utf-8")
    except UnicodeError:
        v.others.append("the page is no UTF-8 text")
        return v
    found, rest = sources(text)
    v.images = len(found)
    from awb.tcp import xchg

    if xchg.embeds_picture_bytes(rest.encode("utf-8")):
        v.images += 1
        v.others.append("an image form the check does not read (a reference image, a srcset, a picture in a style)")
    every = {sha: (fid, path) for fid, rows in released.items() for sha, path in rows.items()}
    for n, src in enumerate(found, start=1):
        if src is None:
            v.others.append("image %d: no single source" % n)
            continue
        joined, body, why = _bytes_of(src, rel_dir, read)
        if body is None:
            v.others.append("image %d: %s" % (n, why))
            continue
        sha = hashlib.sha256(body).hexdigest()
        if joined is None:
            hit = every.get(sha)
            if hit is None:
                v.others.append("image %d: an embedded picture that is no released picture of this project" % n)
            else:
                v.released.append("input/%s-img/%s (embedded)" % hit)
            continue
        fid, inner = _INPUT_IMG_RE.match(joined).groups()
        rows = released.get(fid, {})
        if sha in rows:
            v.released.append(joined)
        elif inner in rows.values():
            v.others.append("image %d: %s changed since its release (other bytes)" % (n, joined))
        else:
            v.others.append("image %d: %s is no released picture of this project" % (n, joined))
    return v


def _read_below(root: Path, rel: str) -> bytes:
    """The bytes of the regular file `rel` below `root`, every folder opened without following a link."""
    pieces = rel.split("/")
    fds = [os.open(root, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)]
    try:
        for piece in pieces[:-1]:
            fds.append(os.open(piece, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW, dir_fd=fds[-1]))
        return safefile.read_regular(pieces[-1], dir_fd=fds[-1], cap=images.MAX_IMAGE_BYTES)
    finally:
        for fd in fds:
            os.close(fd)


def _page_bytes(page: Path) -> bytes | None:
    try:
        if page.stat().st_size > PAGE_MAX:
            return None
        return page.read_bytes()
    except OSError:
        return None


def session_check(root: Path, page: Path, rel_dir: str) -> Verdict:
    """The session side of a put (awb/tcp/xchg.py `put`): the page (its private snapshot) in the folder `rel_dir` of
    the project at `root`, judged against the release records in input/ of the project."""
    rel = clean_dir(rel_dir)
    data = _page_bytes(page)
    if rel is None or data is None:
        return Verdict(images=1, others=["the page cannot be read for released pictures"])
    return judge(data, rel, lambda path: _read_below(root, path), images.release_records(Path(root) / "input"))


def service_check(p, project, code: str, page: Path, rel_dir) -> Verdict:
    """The key service's own check of a put (awb/tcp/keys_exchange.py `put_problems`): the received bytes of the page,
    the pictures read from the folder of the active project `project` (its row) and the release record of the vault
    side for `code`. Raises nothing it can avoid; a verdict that is not ok keeps the rule of today."""
    rel = clean_dir(rel_dir)
    folder = getattr(project, "path", None)
    data = _page_bytes(page)
    if rel is None or not folder or data is None:
        return Verdict(images=1, others=["the page cannot be read for released pictures"])
    return judge(data, rel, lambda path: _read_below(Path(folder), path), images.released_on_vault_side(p, code))


def put_line(v: Verdict) -> str:
    """The line of a put that says which pictures came from a release."""
    return "put: %d picture(s) of the page came from a release of the owner: %s" % (
        len(v.released), ", ".join(v.released))
