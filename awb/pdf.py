"""One PDF writer for every project, standard library only: a Markdown or HTML deliverable as an A4 PDF.

    awb pdf FILE [--out PDF] [--title T] [--unicode] [--replace] [--h1-page]

The host has no office suite, so this is the one route from a text deliverable to a PDF; no project writes its own.
The writer uses the four standard fonts every reader carries (Helvetica, Helvetica-Bold, Helvetica-Oblique, Courier)
in WinAnsi, so it needs no font file and the text stays selectable: pdftotext gives back every heading, list item and
code line. It knows headings h1 to h3, paragraphs with bold, italic and inline code, bullet and numbered lists, code
blocks in Courier that keep their lines and indents (a block whose longest line is wider than the page gets a smaller
font, down to 6 pt, until that line fits, so a copied command stays one line; only a line too long even at 6 pt wraps
onto the next line with a drawn arrow at the break, which is not text, so the pieces joined are the line as it was
written), Markdown pipe tables as a
ruled grid (a bold header row repeated on every page the table runs onto, column widths fitted to the page from the
content, text wrapped inside its cell, left, centre or right as the separator row says), HTML tables as aligned
Courier text, links as their text with the URL after it and a link annotation, a page number on every page and the title and
author in the document info. A line `<!-- toc -->` (a comment, so other readers of the Markdown show nothing; the
same comment in HTML) puts a contents table there: each h1 and h2 after it with a dot leader and its page number,
found in two passes (the pages are laid out again with the page map of the first pass until the numbers settle).
--h1-page starts a new page before each level-1 heading, except one at the top of a page; without it the headings
run on as before.

Input: the Markdown the Workbench writes (headings, paragraphs, lists, fenced code, pipe tables, `code`, **bold**,
*italic*, [text](url)) or HTML such as `awb howto render` writes (h1 to h6, p, ul, ol, li, pre, code, a, table,
strong, em, br; any other element as its text).

Figures of a Markdown file (tcp-bj3o ask 2026-11-27-5): an image `![alt](file)` in a paragraph is a figure of a PNG,
JPEG or SVG file, its path relative to the .md, with the alt text as the caption below it. The file must lie inside the
same project folder (or session scratch folder) as the .md; an absolute path, a path that leaves that folder, a URL,
another kind of file or a missing file refuses the document with the path named and nothing is written (refused
rather than left out, so no deliverable goes out with a picture silently missing). An image inside a heading, a
list item or a table stays its alt text.

Figures of an HTML page (tcp-ui5o ask 2026-11-24-2; awb/pdffig.py): an img of a PNG, JPEG or SVG file (its src relative
to the page, inside the project or scratch folder, no linked path component and no special file; a missing, linked,
outside or interlaced image refuses) or of a `data:image/png` or `data:image/jpeg` URI is embedded as an image object,
an alpha channel as a soft mask, a palette or 16-bit PNG converted; an inline svg is drawn as vector paths with its
text as text in the same fonts (shapes, paths with arcs, text and tspan, groups, transforms, fill, stroke, opacity,
markers such as arrow heads, viewBox, simple CSS rules). A figure keeps its own size (1 px = 0.75 pt, the width and
height attributes count), never wider than the text and never across a page break, centred; the alt text (or the
figcaption of its figure element) is an italic caption line below it. What a figure cannot show (an image from the
web or of another kind, a foreignObject, a filter) is left out and counted in one stderr line, never printed as
loose text. A colour of h1 to h6 (a style attribute or a simple rule of a style element, hex, rgb() or a name) is
used for that heading. A link `href="#id"` is a link to the page of the element with that id (a GoTo with its
place), without the "#id" after its text; one to an id the page lacks stays text.

The PDF goes next to FILE unless --out names another file; either way it must lie inside the project folder of the
current folder (its SCOPE.md) or the session scratch folder (/tmp/claude-UID), as must the input. Linked path components and special files are refused. Output files are
group-readable (0664) inside a project folder, so the owner's awb xchg put can read them, and private
(0600) in the session scratch folder, published atomically; concurrent conversions may replace each other with complete PDFs.
No content check: a name or a secret shaped value in the source is written as it stands. Input lines and joined
Markdown paragraphs are limited to 16384 characters, tables to 100000 rectangular cells and output to 1000 pages.
A document whose text is all WinAnsi keeps the standard fonts. One with a character outside WinAnsi (Cyrillic for
example) embeds a TrueType font of the host instead, by default since the owner's yes of 2026-11-20 (Liberation Sans
and Mono, the metrics of the standard fonts, else DejaVu; awb/pdffont.py), only the glyphs the document uses, with a
ToUnicode map: Russian, German umlauts and Latin in one document, the text selectable and read back by pdftotext as
it was written. --unicode is still taken and changes nothing on its own. A character no font can show is never
dropped silently: the command refuses with the first line that holds one and the count. --replace writes "?" for
each such character and says how many; --replace alone keeps the standard fonts (every character outside WinAnsi
becomes "?"), --replace with --unicode embeds the font and replaces only what it lacks. Exit codes: 0 written,
1 refused for such characters, 2 usage or error (2 also when the text needs a font and the host has no font file).

Used by `awb howto render --pdf` and by `awb dataset build` for its HOW-TO.pdf (`render`).
"""
from __future__ import annotations

import base64
import binascii
import contextvars
import html
import io
import math
import os
import re
import secrets
import stat
import sys
from dataclasses import dataclass, field
from functools import lru_cache
from html.parser import HTMLParser
from pathlib import Path
from urllib.parse import quote, unquote

from awb import pdffig, pdffont
from awb.labclient import SCRATCH

AUTHOR = None
"""The author of the document info when the caller names none: the owner's display name (awb/doctrace.py
owner_name), never the name of a tool (B-137). The info names no Producer and no Creator."""


def default_author() -> str:
    from awb import doctrace

    return doctrace.owner_name()
PAGE_W, PAGE_H, MARGIN = 595, 842, 56          # A4 in points
TEXT_W = PAGE_W - 2 * MARGIN
MAX_INPUT = 16 * 1024 * 1024
MAX_IMAGES = 64 * 1024 * 1024                    # the bytes of all image files of one document
MAX_LINE = 16384
SUFFIXES = {".md": "md", ".markdown": "md", ".html": "html", ".htm": "html"}
FONTS = {"r": ("F1", "Helvetica"), "b": ("F2", "Helvetica-Bold"), "i": ("F3", "Helvetica-Oblique"),
         "c": ("F4", "Courier")}
# kind: (size, leading, space before in leadings)
STYLES = {"h1": (17, 24, 0.5), "h2": (12, 17, 1.0), "h3": (11, 15, 0.6), "p": (10, 14, 0.0), "li": (10, 14, 0.0),
          "code": (9, 12, 0.2), "table": (9, 12, 0.2), "grid": (9, 11, 0.4), "toc": (10, 15, 0.3),
          "caption": (9, 12, 0.0)}
FIGURE_GAP = 6
GRID_PAD_X, GRID_PAD_Y, GRID_RULE, GRID_SHADE = 4, 3, 0.5, 0.9
LIST_INDENT = 16
CODE_FLOOR = 6.0                                # the smallest code font before a code line wraps
TAB = 8

# Advance widths in 1/1000 em of the standard fonts (Adobe AFM) for the characters 32 to 126; Oblique is Helvetica.
_HELVETICA = ([278, 278, 355, 556, 556, 889, 667, 191, 333, 333, 389, 584, 278, 333, 278, 278] + [556] * 10
              + [278, 278, 584, 584, 584, 556, 1015, 667, 667, 722, 722, 667, 611, 778, 722, 278, 500, 667, 556, 833,
                 722, 778, 667, 778, 722, 667, 611, 722, 667, 944, 667, 667, 611, 278, 278, 278, 469, 556, 333, 556,
                 556, 500, 556, 556, 278, 556, 556, 222, 222, 500, 222, 833, 556, 556, 556, 556, 333, 500, 278, 556,
                 500, 722, 500, 500, 500, 334, 260, 334, 584])
_BOLD = ([278, 333, 474, 556, 556, 889, 722, 238, 333, 333, 389, 584, 278, 333, 278, 278] + [556] * 10
         + [333, 333, 584, 584, 584, 611, 975, 722, 722, 722, 722, 667, 611, 778, 722, 278, 556, 722, 611, 833, 722,
            778, 667, 778, 722, 667, 611, 722, 667, 944, 667, 667, 611, 333, 278, 333, 584, 556, 333, 556, 611, 556,
            611, 556, 333, 611, 611, 278, 278, 556, 278, 889, 611, 611, 611, 611, 389, 556, 333, 611, 556, 778, 556,
            556, 500, 389, 280, 389, 584])
# above 126 an upper bound, so a line wraps early rather than runs over the margin
_WIDE = {0x85: 1000, 0x89: 1000, 0x8C: 1000, 0x97: 1000, 0x99: 1000, 0xC6: 1000, 0xA0: 278}


# the embedded fonts of the document being rendered, None for the standard fonts
_EMBEDDED: contextvars.ContextVar = contextvars.ContextVar("awb_pdf_embedded", default=None)


def unicode_fonts() -> "pdffont.FontSet":
    """The embedded font set of the host, or PdfError when a style has no font file."""
    files = pdffont.find()
    if files is None:
        raise PdfError("no Liberation or DejaVu font file on this host for the characters outside WinAnsi; "
                       "give --replace to write ? for them")
    try:
        return pdffont.FontSet(files)
    except (OSError, pdffont.FontError):
        raise PdfError("a font file of the host cannot be read; give --replace to write ? for the characters "
                       "outside WinAnsi") from None


class PdfError(Exception):
    """A file that cannot become a PDF: the one line of the refusal."""


class PdfRefused(PdfError):
    """Characters the fonts cannot show, without --replace."""


@dataclass
class Block:
    """One block of the document. `runs` are (text, font, url) with font r, b, i or c; `lines` are the lines of a
    code block or the rows (lists of cells) of a table or grid; `marker` is the bullet or number of a list item;
    `align` the l, c or r of each grid column; `figure` the Picture or pdffig.Svg of a figure block; `color` the
    (r, g, b) of a heading; `level` of a heading its level in the source (1 to 6, the PDF draws 4 to 6 as h3);
    `anchors` the ids of the page (href="#id") that point at this block; `svg_root` the tree of an SVG figure
    (awb docx writes it as the SVG file)."""
    kind: str
    runs: list = field(default_factory=list)
    lines: list = field(default_factory=list)
    marker: str = ""
    level: int = 0
    align: list = field(default_factory=list)
    figure: object = None
    color: tuple | None = None
    anchors: list = field(default_factory=list)
    svg_root: object = None


@dataclass
class Picture:
    """An image of a figure block: the image object and its size in points before it is fitted to the page; `data`
    the bytes of the PNG or JPEG file as read (awb docx embeds them as they are)."""
    image: pdffig.Image
    width: float
    height: float
    texts: list = field(default_factory=list)
    data: bytes = b""


def plain(kind: str, text: str) -> Block:
    """A block of one plain text: a code block keeps its lines."""
    if kind in ("code", "table"):
        return Block(kind, lines=text.split("\n"))
    return Block(kind, runs=[(text, "r", None)])


# --------------------------------------------------------------------------- characters

def _showable(ch: str, fonts=None) -> bool:
    if ch in "\t\n\r":
        return True
    if ord(ch) < 32 or ord(ch) == 127:
        return False
    fonts = fonts or _EMBEDDED.get()
    if fonts is not None:
        return fonts.showable(ch)
    try:
        ch.encode("cp1252")
    except UnicodeEncodeError:
        return False
    return True


def unshowable(text: str, fonts=None) -> list[tuple[int, int]]:
    """[(line number, count)] of the lines that hold characters the fonts lack: outside WinAnsi for the standard
    fonts, outside the character map of every embedded font with `fonts`."""
    out = []
    for n, line in enumerate(text.split("\n"), start=1):
        bad = sum(1 for ch in line if not _showable(ch, fonts))
        if bad:
            out.append((n, bad))
    return out


def _encode(text: str) -> bytes:
    return "".join(ch if _showable(ch) else "?" for ch in text).encode("cp1252", "replace")


def _shown(text: str) -> str:
    return "".join(ch if _showable(ch) else "?" for ch in text)


@lru_cache(maxsize=65536)
def _units(fonts, font: str, text: str):
    """The advance of `text` in 1/1000 em, in the embedded `fonts` or, without them, a proportional standard font.
    The layout measures the same words again and again; `render` empties the cache, so no text outlives its PDF."""
    if fonts is not None:
        return fonts.width(font, _shown(text))
    table = _BOLD if font == "b" else _HELVETICA
    total = 0
    for b in _encode(text):
        total += table[b - 32] if 32 <= b <= 126 else _WIDE.get(b, 667)
    return total


def _width(text: str, font: str, size: float) -> float:
    fonts = _EMBEDDED.get()
    if fonts is None and font == "c":
        return 0.6 * size * len(text)
    return _units(fonts, font, text) * size / 1000.0


def _string(data: bytes) -> bytes:
    return b"(" + data.replace(b"\\", b"\\\\").replace(b"(", b"\\(").replace(b")", b"\\)") + b")"


def _show(font: str, text: str) -> bytes:
    """The string operand of Tj: WinAnsi bytes for the standard fonts, glyph numbers for embedded ones."""
    fonts = _EMBEDDED.get()
    if fonts is not None:
        return fonts.show(font, _shown(text))
    return _string(_encode(text))


def _info_string(text: str) -> bytes:
    if all(32 <= ord(ch) < 127 for ch in text):
        return _string(text.encode("ascii"))
    return b"<FEFF" + text.encode("utf-16-be").hex().upper().encode("ascii") + b">"


# --------------------------------------------------------------------------- layout

class _Pages:
    def __init__(self) -> None:
        self.ops: list[list[bytes]] = [[]]
        self.annots: list[list[bytes]] = [[]]
        self.y = PAGE_H - MARGIN
        self.heads: dict[int, int] = {}      # block index of each h1 and h2: the page it starts on
        self.marks: dict[str, tuple[int, float]] = {}    # id of the page: (page index, y) of its block
        self.images: list[pdffig.Image] = []             # image XObjects, Im1 first
        self.states: dict[tuple[float, float], str] = {}  # (fill alpha, stroke alpha): ExtGState name

    def new_page(self) -> None:
        if len(self.ops) >= 1000:
            raise PdfError("too many PDF pages")
        self.ops.append([])
        self.annots.append([])
        self.y = PAGE_H - MARGIN

    def need(self, height: float) -> None:
        if self.y - height < MARGIN and self.ops[-1]:
            self.new_page()

    def line(self, lead: float) -> float:
        """The baseline of the next line, on a new page when this one is full."""
        if self.y - lead < MARGIN:
            self.new_page()
        self.y -= lead
        return self.y

    def text(self, x: float, y: float, font: str, size: float, text: str) -> None:
        self.ops[-1].append(b"BT /%s %g Tf %.2f %.2f Td %s Tj ET" % (FONTS[font][0].encode(), size, x, y,
                                                                     _show(font, text)))

    def link(self, x1: float, y1: float, x2: float, y2: float, url: str) -> None:
        uri = quote(url, safe=":/?#[]@!$&'()*+,;=%~-._")
        self.annots[-1].append(b"<< /Type /Annot /Subtype /Link /Rect [%.2f %.2f %.2f %.2f] /Border [0 0 0] "
                               b"/A << /S /URI /URI %s >> >>" % (x1, y1, x2, y2, _string(uri.encode("ascii"))))

    def goto(self, x1: float, y1: float, x2: float, y2: float, name: str) -> None:
        """A link to the block with the id `name`, resolved when the pages are written."""
        self.annots[-1].append(("goto", name, (x1, y1, x2, y2)))

    def image(self, img: pdffig.Image) -> bytes:
        self.images.append(img)
        return b"Im%d" % len(self.images)

    def state(self, fill: float, stroke: float) -> bytes:
        key = (round(fill, 3), round(stroke, 3))
        if key not in self.states:
            self.states[key] = "GS%d" % (len(self.states) + 1)
        return self.states[key].encode()

    def wrap_mark(self, x: float, y: float, size: float) -> None:
        """A drawn hooked arrow after a code line that goes on below: seen, never copied."""
        h = size * 0.7
        self.ops[-1].append(b"q 0.6 w 0.4 G %.2f %.2f m %.2f %.2f l %.2f %.2f l S %.2f %.2f m %.2f %.2f l %.2f %.2f l "
                            b"S Q" % (x + 1, y + h, x + 5, y + h, x + 5, y + 1, x + 2.5, y + 3.5, x + 5, y + 1,
                                      x + 7.5, y + 3.5))


_LINK_SCHEMES = ("http://", "https://", "mailto:")


def _groups(runs: list) -> list[tuple[bool, list]]:
    """The runs as word groups: (space before, [(text, font, url)]); a group never breaks unless it is wider than
    the line. A run "\\n" is a forced break, as (False, None)."""
    out: list[tuple[bool, list | None]] = []
    space, current = False, None
    for text, font, url in runs:
        if text == "\n":
            if current:
                out.append((space, current))
            out.append((False, None))
            space, current = False, None
            continue
        for part in re.split(r"(\s+)", text):
            if not part:
                continue
            if part.isspace():
                if current:
                    out.append((space, current))
                    current = None
                space = True
            else:
                if current is None:
                    current = []
                current.append((part, font, url))
    if current:
        out.append((space, current))
    return out


def _lines(runs: list, width: float, size: float, heading: bool) -> list[list[tuple[float, str, str, str | None]]]:
    """Word-wrapped lines of placed pieces (x, text, font, url)."""
    lines: list[list] = [[]]
    x = 0.0
    for space, group in _groups(runs):
        if group is None:
            lines.append([])
            x = 0.0
            continue
        group = [(t, "b" if heading and f in "ri" else f, u) for t, f, u in group]
        gap = _width(" ", group[0][1], size) if space and lines[-1] else 0.0
        gw = sum(_width(t, f, size) for t, f, _ in group)
        if lines[-1] and x + gap + gw > width:
            lines.append([])
            x, gap = 0.0, 0.0
        x += gap
        for text, font, url in group:
            remaining = _width(text, font, size)
            while len(text) > 1 and x + remaining > width:   # wider than a line: split, never cut
                n, used = 0, x
                for ch in text:
                    used += _width(ch, font, size)
                    if used > width:
                        break
                    n += 1
                if n == 0 and x > 0:
                    lines.append([])
                    x = 0.0
                    continue
                n = max(n, 1)
                remaining -= _width(text[:n], font, size)
                lines[-1].append((x, text[:n], font, url))
                lines.append([])
                x, text = 0.0, text[n:]
            lines[-1].append((x, text, font, url))
            x += _width(text, font, size)
    return lines


def _merge(pieces: list, size: float) -> list[list]:
    """Pieces of one font and link next to each other as one string, with the space between them."""
    merged: list[list] = []
    for x, text, font, url in pieces:
        if merged and merged[-1][2] == font and merged[-1][3] == url:
            end = merged[-1][0] + _width(merged[-1][1], font, size)
            spaces = round((x - end) / _width(" ", font, size)) if x > end else 0
            merged[-1][1] += " " * spaces + text
        else:
            merged.append([x, text, font, url])
    return merged


def _draw_runs(pages: _Pages, block: Block, x0: float, width: float) -> int:
    """Draw the block; the number of the page its first line is on."""
    size, lead, before = STYLES[block.kind]
    heading = block.kind in ("h1", "h2", "h3")
    runs = block.runs
    if block.kind == "caption":
        runs = [(t, "i" if f == "r" else f, u) for t, f, u in runs]
    lines = _lines(runs, width, size, heading)
    if heading:
        pages.need(lead * (1 + before) + 3 * STYLES["p"][1])      # a heading stays with what follows it
    if before and pages.ops[-1]:
        pages.y -= lead * before
    first = 0
    for i, pieces in enumerate(lines):
        y = pages.line(lead)
        first = first or len(pages.ops)
        if i == 0 and block.marker:
            mw = _width(block.marker, "r", size)
            pages.text(x0 - mw - 4, y, "r", size, block.marker)
        if block.color is not None and pieces:
            pages.ops[-1].append(b"%.3f %.3f %.3f rg" % block.color)
        shift = 0.0
        if block.kind == "caption" and pieces:          # a caption stands centred under its figure
            shift = max(0.0, (width - max(x + _width(t, f, size) for x, t, f, _ in pieces)) / 2)
        for x, text, font, url in _merge(pieces, size):
            x += shift
            pages.text(x0 + x, y, font, size, text)
            if url and url.startswith(_LINK_SCHEMES):
                pages.link(x0 + x, y - 2, x0 + x + _width(text, font, size), y + size, url)
            elif url and url.startswith("#") and len(url) > 1:
                pages.goto(x0 + x, y - 2, x0 + x + _width(text, font, size), y + size, unquote(url[1:]))
        if block.color is not None and pieces:
            pages.ops[-1].append(b"0 g")
    pages.y -= lead * (0.5 if block.kind in ("p", "h1", "h2", "h3") else 0.15)
    return first or len(pages.ops)


def _draw_contents(pages: _Pages, entries: list[tuple[str, str, int | None]]) -> None:
    """The contents table: one entry per heading (h1 bold, h2 indented), a dot leader and the page number at the
    right margin; a long title wraps and its number stands on its last line."""
    size, lead, before = STYLES["toc"]
    if pages.ops[-1]:
        pages.y -= lead * before
    dot = _width(".", "r", size)
    for kind, text, page in entries:
        indent, font = (0, "b") if kind == "h1" else (LIST_INDENT, "r")
        num = str(page) if page else ""
        numw = _width(num, "r", size)
        lines = _lines([(text, font, None)], TEXT_W - indent - numw - 3 * dot - 8, size, False)
        if pages.y - lead * len(lines) < MARGIN:
            pages.new_page()
        for i, pieces in enumerate(lines):
            y = pages.line(lead)
            end = 0.0
            for x, piece, f, _ in _merge(pieces, size):
                pages.text(MARGIN + indent + x, y, f, size, piece)
                end = x + _width(piece, f, size)
            if i == len(lines) - 1 and num:
                start = MARGIN + indent + end + 4
                count = int((MARGIN + TEXT_W - numw - 4 - start) / dot)
                if count > 0:
                    pages.text(start, y, "r", size, "." * count)
                pages.text(MARGIN + TEXT_W - numw, y, "r", size, num)
    pages.y -= lead * 0.5


def _chunks(line: str, cols: int) -> list[str]:
    """A fixed-width line in pieces of at most `cols` characters, broken before a space in the second half of the
    piece when there is one, else at `cols`. Joined, the pieces are the line: a piece after a break at a space starts
    with it, so no reader trims it away."""
    out = []
    while len(line) > cols:
        cut = line.rfind(" ", cols // 2, cols + 1)
        cut = cut if cut > 0 else cols
        out.append(line[:cut])
        line = line[cut:]
    return out + [line]


def _fixed_size(widths: list[float], size: float) -> float:
    """The font size of a fixed-width block whose lines are `widths` wide at `size`: that size when every line fits
    the text width, else smaller until the longest line fits, never below CODE_FLOOR. A line too long even at the
    floor does not count, as no size saves it: it wraps at the size the other lines need."""
    limit = TEXT_W * size / CODE_FLOOR
    longest = max((w for w in widths if w <= limit), default=0.0)
    if longest <= TEXT_W:
        return size
    return max(CODE_FLOOR, int(size * TEXT_W / longest * 10) / 10.0)


def _draw_fixed(pages: _Pages, lines: list[str], kind: str) -> None:
    base, lead, before = STYLES[kind]
    lines = [line.expandtabs(TAB).rstrip() for line in lines]
    widths = [_width(line, "c", base) for line in lines]
    size = _fixed_size(widths, base)
    lead = lead * size / base
    cols = max(int(TEXT_W / (0.6 * size)) - 2, 10)       # room for the wrap mark
    rows = [[line] if width * size / base <= TEXT_W else _chunks(line, cols) for line, width in zip(lines, widths)]
    room = PAGE_H - 2 * MARGIN                           # the height of a page for text
    if pages.ops[-1]:
        pages.y -= lead * before
        # a block that fits a page goes on one page: it moves to the next one when it does not fit here (tcp-bytg)
        height = lead * sum(len(chunks) for chunks in rows)
        if height <= room and pages.y - height < MARGIN:
            pages.new_page()
    for chunks in rows:
        # a block longer than a page breaks between its lines, never inside a wrapped line
        if lead * len(chunks) <= room and pages.y - lead * len(chunks) < MARGIN:
            pages.new_page()
        for n, chunk in enumerate(chunks):
            y = pages.line(lead)
            if chunk:
                pages.text(MARGIN, y, "c", size, chunk)
            if n < len(chunks) - 1:
                pages.wrap_mark(MARGIN + 0.6 * size * len(chunk) + 1, y, size)
    pages.y -= lead * 0.6


def _table_lines(rows: list[list[str]]) -> list[str]:
    rows = [[" ".join(c.split()) for c in r] for r in rows if r]
    if not rows:
        return []
    n = max(len(r) for r in rows)
    if n * len(rows) > 100000:
        raise PdfError("table is too large")
    rows = [r + [""] * (n - len(r)) for r in rows]
    widths = [max(len(r[i]) for r in rows) for i in range(n)]
    out = [" | ".join(c.ljust(w) for c, w in zip(r, widths)).rstrip() for r in rows]
    out.insert(1, "-+-".join("-" * w for w in widths))
    return out


def _grid_widths(rows: list[list[str]], size: float) -> list[float]:
    """Column widths that fit the text width: each column as wide as its longest cell when all fit, else at least
    its longest word and the rest of the room shared by what each column lacks of its full width."""
    n = len(rows[0])
    pad = 2 * GRID_PAD_X
    full, least = [0.0] * n, [0.0] * n
    for r, row in enumerate(rows):
        font = "b" if r == 0 else "r"
        for i, cell in enumerate(row):
            full[i] = max(full[i], _width(cell, font, size) + pad)
            least[i] = max([least[i], pad + 1] + [_width(w, font, size) + pad for w in cell.split()])
    if sum(full) <= TEXT_W:
        return full
    if sum(least) >= TEXT_W:
        return [w * TEXT_W / sum(least) for w in least]
    # a column narrower than its fair share keeps its full width; the others share the rest by their full width
    keep: set[int] = set()
    while True:
        rest = [i for i in range(n) if i not in keep]
        room = TEXT_W - sum(full[i] for i in keep)
        more = {i for i in rest if full[i] <= room / len(rest)}
        if not more or len(more) == len(rest):
            break
        keep |= more
    room = TEXT_W - sum(full[i] for i in keep)
    share = {i: room * full[i] / sum(full[j] for j in rest) for i in rest}
    if all(share[i] >= least[i] for i in rest):
        return [full[i] if i in keep else share[i] for i in range(n)]
    room, lack = TEXT_W - sum(least), [f - m for f, m in zip(full, least)]
    return [m + room * k / sum(lack) for m, k in zip(least, lack)]


def _draw_grid(pages: _Pages, block: Block) -> None:
    """A table as ruled cells: the header row bold on a light shade and drawn again at the top of every page the
    table runs onto, each cell's text wrapped inside its column, a row split between pages only when it is taller
    than a page."""
    size, lead, before = STYLES["grid"]
    rows = [[" ".join(c.split()) for c in r] for r in block.lines]
    if not rows:
        return
    n = max(len(r) for r in rows)
    if n * len(rows) > 100000:
        raise PdfError("table is too large")
    rows = [r + [""] * (n - len(r)) for r in rows]
    align = (list(block.align) + ["l"] * n)[:n]
    widths = _grid_widths(rows, size)
    if any(w < 2 * GRID_PAD_X for w in widths):
        raise PdfError("table columns are too narrow")
    xs = [MARGIN + sum(widths[:i]) for i in range(n)]
    cells = [[_lines([(c, "b" if r == 0 else "r", None)], w - 2 * GRID_PAD_X, size, False)
              for c, w in zip(row, widths)] for r, row in enumerate(rows)]
    head, body = cells[0], cells[1:]

    def height(k: int) -> float:
        return k * lead + 2 * GRID_PAD_Y

    def draw(row: list, start: int, k: int, header: bool) -> None:
        top = pages.y
        h = height(k)
        ops = pages.ops[-1]
        if header:
            ops.append(b"q %g g %.2f %.2f %.2f %.2f re f Q" % (GRID_SHADE, MARGIN, top - h, sum(widths), h))
        for x, w, lines, a in zip(xs, widths, row, align):
            ops.append(b"q %g w 0.3 G %.2f %.2f %.2f %.2f re S Q" % (GRID_RULE, x, top - h, w, h))
            for j, pieces in enumerate(lines[start:start + k]):
                y = top - GRID_PAD_Y - (j + 1) * lead + (lead - size) / 2 + size * 0.22
                end = max((px + _width(t, f, size) for px, t, f, _ in pieces), default=0.0)
                room = w - 2 * GRID_PAD_X - end
                shift = room if a == "r" else room / 2 if a == "c" else 0.0
                for px, text, font, _ in _merge(pieces, size):
                    pages.text(x + GRID_PAD_X + max(shift, 0.0) + px, y, font, size, text)
        pages.y = top - h

    head_k = max(len(c) for c in head)
    if height(head_k) + height(1) > PAGE_H - 2 * MARGIN:
        raise PdfError("table header is too tall for a page")
    fresh = int((PAGE_H - 2 * MARGIN - height(head_k) - 2 * GRID_PAD_Y) // lead)

    def page_with_header() -> None:
        pages.new_page()
        draw(head, 0, head_k, True)

    if pages.ops[-1]:
        pages.y -= lead * before
    first = max((len(c) for c in body[0]), default=0) if body else 0
    if pages.ops[-1] and pages.y - height(head_k) - height(min(max(first, 1), 3)) < MARGIN:
        pages.new_page()
    draw(head, 0, head_k, True)
    for row in body:
        total, start, turned = max(len(c) for c in row), 0, False
        while start < total:
            left = total - start
            avail = int((pages.y - MARGIN - 2 * GRID_PAD_Y) // lead)
            if turned:
                avail = max(avail, 1)       # a header that fills the page still leaves one line per page
            if left <= avail:
                draw(row, start, left, False)
                break
            if not turned and ((start == 0 and left <= fresh) or avail < 1):
                page_with_header()
                turned = True
                continue
            draw(row, start, avail, False)
            start += avail
            page_with_header()
            turned = True
    pages.y -= lead * 0.8


def _f(v: float) -> bytes:
    """A number of a content stream: three decimals at most, no trailing zeros."""
    if not math.isfinite(v):
        v = 0.0
    out = ("%.3f" % v).rstrip("0").rstrip(".")
    return (out if out not in ("-0", "") else "0").encode()


def _path_ops(segs: list) -> list[bytes]:
    ops = []
    for seg in segs:
        op = seg[0]
        if op == "M":
            ops.append(b"%s %s m" % (_f(seg[1]), _f(seg[2])))
        elif op == "L":
            ops.append(b"%s %s l" % (_f(seg[1]), _f(seg[2])))
        elif op == "C":
            ops.append(b" ".join(_f(v) for v in seg[1:]) + b" c")
        elif op == "Z":
            ops.append(b"h")
    return ops


def _svg_path(pages: _Pages, segs: list, paint: pdffig.Paint) -> None:
    fill = paint.fill
    stroke = paint.stroke if paint.width > 0 else None
    if fill is None and stroke is None:
        return
    ops = [b"q"]
    if paint.fill_alpha < 1 or paint.stroke_alpha < 1:
        ops.append(b"/%s gs" % pages.state(paint.fill_alpha, paint.stroke_alpha))
    if fill is not None:
        ops.append(b"%.3f %.3f %.3f rg" % fill)
    if stroke is not None:
        ops.append(b"%.3f %.3f %.3f RG %s w %d J %d j" % (stroke + (_f(paint.width), paint.cap, paint.join)))
        if paint.dash:
            ops.append(b"[%s] 0 d" % b" ".join(_f(d) for d in paint.dash))
    ops += _path_ops(segs)
    star = b"*" if paint.evenodd else b""
    ops.append((b"B" + star) if fill is not None and stroke is not None else (b"f" + star) if fill is not None
               else b"S")
    ops.append(b"Q")
    pages.ops[-1].append(b"\n".join(ops))


def _svg_text(pages: _Pages, chunks: list) -> None:
    cur = 0.0
    for chunk in chunks:
        placed = []
        start = None
        for x, dx, y, text, font, size, col, alpha, anchor in chunk:
            if x is not None:
                cur = x
            cur += dx
            start = cur if start is None else start
            w = _width(text, font, size) if size > 0 else 0.0
            placed.append((cur, y, text, font, size, col, alpha))
            cur += w
        anchor = chunk[0][8]
        shift = -(cur - start) / 2 if anchor == "middle" else -(cur - start) if anchor == "end" else 0.0
        for x, y, text, font, size, col, alpha in placed:
            if col is None or size <= 0 or not text.strip():
                continue
            gs = b"/%s gs " % pages.state(alpha, 1.0) if alpha < 1 else b""
            pages.ops[-1].append(b"q %s%.3f %.3f %.3f rg BT /%s %s Tf 1 0 0 -1 %s %s Tm %s Tj ET Q"
                                 % ((gs,) + col + (FONTS[font][0].encode(), _f(size), _f(x + shift), _f(y),
                                                   _show(font, text))))
        cur += shift


def _draw_figure(pages: _Pages, block: Block) -> None:
    """An image or SVG at its own size, never wider than the text or taller than a page, centred, kept on one page
    with room for a caption line below it."""
    fig = block.figure
    w, h = fig.width, fig.height
    if w <= 0 or h <= 0:
        return
    room = PAGE_H - 2 * MARGIN - 2 * FIGURE_GAP - STYLES["caption"][1]
    s = min(1.0, TEXT_W / w, room / h)
    w, h = w * s, h * s
    pages.need(h + 2 * FIGURE_GAP + STYLES["caption"][1])
    top = pages.y - (FIGURE_GAP if pages.ops[-1] else 0)
    x, y = MARGIN + (TEXT_W - w) / 2, top - h
    if isinstance(fig, Picture):
        name = pages.image(fig.image)
        pages.ops[-1].append(b"q %s 0 0 %s %s %s cm /%s Do Q" % (_f(w), _f(h), _f(x), _f(y), name))
    else:
        bx, by, bw, bh = fig.box
        sx, sy = w / bw, h / bh
        ox, oy = x, top
        if fig.keep_ratio:
            sx = sy = min(sx, sy)
            ox, oy = x + (w - bw * sx) / 2, top - (h - bh * sy) / 2
        ops = pages.ops[-1]
        ops.append(b"q %s %s %s %s re W n" % (_f(x), _f(y), _f(w), _f(h)))
        ops.append(b"%s 0 0 %s %s %s cm" % (_f(sx), _f(-sy), _f(ox - bx * sx), _f(oy + by * sy)))
        depth = 0
        for item in fig.items:
            kind = item[0]
            if kind == "q":
                depth += 1
                pages.ops[-1].append(b"q")
            elif kind == "Q":
                depth -= 1
                pages.ops[-1].append(b"Q")
            elif kind == "cm":
                pages.ops[-1].append(b" ".join(_f(v) for v in item[1]) + b" cm")
            elif kind == "path":
                _svg_path(pages, item[1], item[2])
            elif kind == "text":
                _svg_text(pages, item[1])
        pages.ops[-1].append(b" ".join([b"Q"] * (max(depth, 0) + 1)))
    pages.y = y - FIGURE_GAP


def layout(blocks: list[Block], h1_page: bool = False) -> _Pages:
    """The pages of the blocks; with `h1_page` each level-1 heading starts a new page (not one at the top of a page
    already). A contents block (kind toc) takes the page of each heading after it: the blocks are laid out again
    with the page map of the last pass until it settles, two passes as a rule."""
    if not any(b.kind == "toc" for b in blocks):
        return _layout(blocks, h1_page, None)
    found = None
    for _ in range(4):
        pages = _layout(blocks, h1_page, found)
        if pages.heads == found:
            return pages
        found = pages.heads
    raise PdfError("the page numbers of the contents table do not settle")


def _contents(blocks: list[Block], at: int, heads: dict | None) -> list[tuple[str, str, int | None]]:
    """The entries of the contents block at `at`: each h1 and h2 after it with its page (None before a pass)."""
    out = []
    for j in range(at + 1, len(blocks)):
        b = blocks[j]
        text = " ".join(_plain_text(b.runs).split())
        if b.kind in ("h1", "h2") and text:
            out.append((b.kind, text, (heads or {}).get(j)))
    return out


def _layout(blocks: list[Block], h1_page: bool, heads: dict | None) -> _Pages:
    pages = _Pages()
    for i, b in enumerate(blocks):
        before = (len(pages.ops) - 1, len(pages.ops[-1]), pages.y)
        _block(pages, blocks, i, b, h1_page, heads)
        if b.anchors:
            page = before[0]
            if len(pages.ops[page]) == before[1] and page + 1 < len(pages.ops):
                page += 1
            y = before[2] if page == before[0] else PAGE_H - MARGIN
            for name in b.anchors:
                pages.marks.setdefault(name, (page, y))
    return pages


def _block(pages: _Pages, blocks: list[Block], i: int, b: Block, h1_page: bool, heads: dict | None) -> None:
    """Draw one block."""
    if b.kind == "code":
        _draw_fixed(pages, b.lines, "code")
    elif b.kind == "table":
        _draw_fixed(pages, _table_lines(b.lines), "table")
    elif b.kind == "grid":
        _draw_grid(pages, b)
    elif b.kind == "figure":
        _draw_figure(pages, b)
    elif b.kind == "toc":
        _draw_contents(pages, _contents(blocks, i, heads))
    elif b.kind == "li":
        if not 0 <= b.level <= 20:
            raise PdfError("list nesting is too deep")
        indent = LIST_INDENT * (b.level + 1)
        _draw_runs(pages, b, MARGIN + indent, TEXT_W - indent)
    elif b.kind in STYLES:
        if any(t.strip() for t, _, _ in b.runs):
            if b.kind == "h1" and h1_page and pages.ops[-1]:
                pages.new_page()
            page = _draw_runs(pages, b, MARGIN, TEXT_W)
            if b.kind in ("h1", "h2"):
                pages.heads[i] = page
    else:
        raise PdfError("unknown block kind")


def render(blocks: list[Block], title: str, author: str | None = AUTHOR, unicode: bool = False, fonts=None,
           h1_page: bool = False) -> bytes:
    """The PDF of the blocks: A4, the standard fonts (or with `unicode` or a given font set `fonts` the embedded
    fonts of the host), a page number on every page, title and author in the info; with `h1_page` a new page before
    each level-1 heading."""
    token = _EMBEDDED.set(fonts if fonts is not None else unicode_fonts() if unicode else None)
    try:
        return _render(blocks, title, default_author() if author is None else author, h1_page)
    finally:
        _EMBEDDED.reset(token)
        _units.cache_clear()


def _image_object(add, img: pdffig.Image, extra: bytes) -> int:
    return add(b"<< /Type /XObject /Subtype /Image /Width %d /Height %d %s%s /Length %d >>\nstream\n"
               % (img.width, img.height, img.entries, extra, len(img.data)) + img.data + b"\nendstream")


def _goto(annot: tuple, page_ids: list[int], marks: dict) -> bytes:
    _, name, rect = annot
    page, y = marks[name]
    return (b"<< /Type /Annot /Subtype /Link /Rect [%.2f %.2f %.2f %.2f] /Border [0 0 0] "
            b"/A << /S /GoTo /D [%d 0 R /XYZ null %.2f null] >> >>" % (rect + (page_ids[page], y)))


def _render(blocks: list[Block], title: str, author: str, h1_page: bool = False) -> bytes:
    # Check the encoding after parsing too: an entity can give a lone surrogate.
    values = [title, author]
    for block in blocks:
        values.extend([_plain_text(block.runs), block.marker])
        values.extend(url for _, _, url in block.runs if url)
        values.extend(" ".join(row) if isinstance(row, list) else row for row in block.lines)
        values.extend(getattr(block.figure, "texts", None) or [])
        values.extend(block.anchors)
    _screen("\n".join(values))
    pages = layout(blocks, h1_page)
    total = len(pages.ops)
    for n, ops in enumerate(pages.ops, start=1):
        label = "%d / %d" % (n, total)
        ops.append(b"BT /F1 8 Tf %.2f %d Td %s Tj ET" % ((PAGE_W - _width(label, "r", 8)) / 2, MARGIN // 2,
                                                         _show("r", label)))
    objs: list[bytes] = []

    def add(body: bytes) -> int:
        objs.append(body)
        return len(objs)

    embedded = _EMBEDDED.get()
    if embedded is not None:
        ids = embedded.objects(add)
        font_ids = {FONTS[key][0]: ids[key] for key in FONTS}
    else:
        font_ids = {key: add(b"<< /Type /Font /Subtype /Type1 /BaseFont /%s /Encoding /WinAnsiEncoding >>"
                             % name.encode()) for key, name in FONTS.values()}
    res = b"<< /Font << " + b" ".join(b"/%s %d 0 R" % (k.encode(), v) for k, v in font_ids.items()) + b" >>"
    if pages.images:
        image_ids = []
        for img in pages.images:
            mask = b""
            if img.smask is not None:
                mask = b" /SMask %d 0 R" % _image_object(add, img.smask, b"")
            image_ids.append(_image_object(add, img, mask))
        res += b" /XObject << " + b" ".join(b"/Im%d %d 0 R" % (n, i) for n, i in enumerate(image_ids, 1)) + b" >>"
    if pages.states:
        res += b" /ExtGState << " + b" ".join(b"/%s << /ca %s /CA %s >>" % (name.encode(), _f(k[0]), _f(k[1]))
                                              for k, name in pages.states.items()) + b" >>"
    res += b" >>"
    # a link to an id of the page that names no block is left out (its text stays)
    annots_of = [[a for a in annots if not isinstance(a, tuple) or a[1] in pages.marks] for annots in pages.annots]
    page_ids = []
    nxt = len(objs) + 1
    for annots in annots_of:
        nxt += 1 + len(annots)
        page_ids.append(nxt)
        nxt += 1
    pages_id = nxt
    for n, (ops, annots) in enumerate(zip(pages.ops, annots_of)):
        stream = b"\n".join(ops)
        cid = add(b"<< /Length %d >>\nstream\n" % len(stream) + stream + b"\nendstream")
        annot_ids = [add(_goto(a, page_ids, pages.marks) if isinstance(a, tuple) else a) for a in annots]
        extra = b" /Annots [%s]" % b" ".join(b"%d 0 R" % i for i in annot_ids) if annot_ids else b""
        if add(b"<< /Type /Page /Parent %d 0 R /MediaBox [0 0 %d %d] /Resources %s /Contents %d 0 R%s >>"
               % (pages_id, PAGE_W, PAGE_H, res, cid, extra)) != page_ids[n]:
            raise PdfError("page objects out of order")
    assert add(b"<< /Type /Pages /Kids [" + b" ".join(b"%d 0 R" % i for i in page_ids) + b"] /Count %d >>"
               % len(page_ids)) == pages_id
    catalog = add(b"<< /Type /Catalog /Pages %d 0 R >>" % pages_id)
    # title and author only: no Producer or Creator names the writer (B-137), no author when no name is known
    info = add(b"<< /Title %s%s >>" % (_info_string(title),
                                      b" /Author " + _info_string(author) if author else b""))
    out = io.BytesIO()
    out.write(b"%PDF-1.4\n%\xe2\xe3\xcf\xd3\n")
    offsets = []
    for i, body in enumerate(objs, 1):
        offsets.append(out.tell())
        out.write(b"%d 0 obj\n" % i + body + b"\nendobj\n")
    xref = out.tell()
    out.write(b"xref\n0 %d\n0000000000 65535 f \n" % (len(objs) + 1))
    for o in offsets:
        out.write(b"%010d 00000 n \n" % o)
    out.write(b"trailer\n<< /Size %d /Root %d 0 R /Info %d 0 R >>\nstartxref\n%d\n%%%%EOF\n"
              % (len(objs) + 1, catalog, info, xref))
    return out.getvalue()


# --------------------------------------------------------------------------- Markdown

_INLINE_RE = re.compile(
    r"\\(?P<esc>[!-/:-@\[-`{-~])"
    r"|!\[(?P<alt>[^\]]*)\]\((?P<dest>(?:[^()\n]|\([^()\n]*\))*)\)"
    r"|\[(?P<ltext>[^\]]+)\]\((?P<lurl>[^)\s]+)(?:\s+\"[^\"]*\")?\)"
    r"|<(?P<auto>(?:https?://|mailto:)[^>\s]+)>"
    r"|(?P<tick>`+)(?P<code>.+?)(?P=tick)"
    r"|\*\*(?P<bold>.+?)\*\*|(?<!\w)__(?P<bold2>.+?)__(?!\w)"
    r"|(?<![\w*])\*(?P<em>[^*\s](?:[^*]*[^*\s])?)\*(?![\w*])|(?<!\w)_(?P<em2>[^_\s](?:[^_]*[^_\s])?)_(?!\w)"
    r"|(?P<bare>https?://[^\s<>()]*[^\s<>().,;:!?'\"])")


def _runs(text: str, font: str = "r", url: str | None = None) -> list:
    if len(text) > MAX_LINE or re.search(r"[`*_]{256}", text):
        raise PdfError("inline text is too complex")
    out: list = []
    pos = 0
    for m in _INLINE_RE.finditer(text):
        if m.start() > pos:
            out.append((text[pos:m.start()], font, url))
        pos = m.end()
        g = m.groupdict()
        if g["esc"] is not None:
            out.append((g["esc"], font, url))
        elif g["alt"] is not None:
            if g["alt"]:
                out.append((g["alt"], font, url))
        elif g["ltext"] is not None:
            out += _runs(g["ltext"], font, g["lurl"])
            if g["ltext"].strip() != g["lurl"]:
                out.append((" (%s)" % g["lurl"], font, g["lurl"]))
        elif g["auto"] is not None or g["bare"] is not None:
            link = g["auto"] or g["bare"]
            out.append((link, font, link))
        elif g["code"] is not None:
            out.append((g["code"].strip() if g["code"].strip() else g["code"], "c", url))
        elif g["bold"] is not None or g["bold2"] is not None:
            out += _runs(g["bold"] or g["bold2"], "b" if font != "c" else font, url)
        else:
            out += _runs(g["em"] or g["em2"], "i" if font == "r" else font, url)
    if pos < len(text):
        out.append((text[pos:], font, url))
    return out


def _images_in(text: str) -> int:
    """C-31: the Markdown images of an inline text, also inside bold, italic and link text, never inside code."""
    n = 0
    for m in _INLINE_RE.finditer(text):
        g = m.groupdict()
        if g["alt"] is not None:
            n += 1
        elif g["ltext"] is not None:
            n += _images_in(g["ltext"])
        elif any(g[k] is not None for k in ("bold", "bold2", "em", "em2")):
            n += _images_in(g["bold"] or g["bold2"] or g["em"] or g["em2"])
    return n


def _image_source(target: str) -> str:
    """C-31: the file of an image destination: `<path>`, or the text before an optional title ("t", 't' or (t)) with
    blanks and balanced parentheses kept, `img/my flow.png` and `img/flow (1).png` whole."""
    target = target.strip()
    if target.startswith("<"):
        return target[1:].split(">", 1)[0]
    m = re.match(r"^(.*?)\s+(?:\"[^\"]*\"|'[^']*'|\([^()]*\))$", target)
    return (m.group(1) if m else target).strip()


def _plain_text(runs: list) -> str:
    return "".join(t for t, _, _ in runs).strip()


_TOC_RE = re.compile(r"^\s{0,3}<!--\s*toc\s*-->\s*$", re.I)      # the contents table goes here
_FENCE_RE = re.compile(r"^(\s*)(`{3,}|~{3,})(.*)$")
_HEAD_RE = re.compile(r"^\s{0,3}(#{1,6})\s+(.*?)(?:\s+#+)?\s*$")
_ITEM_RE = re.compile(r"^(\s*)([-*+]|\d{1,9}[.)])\s+(.*)$")
_RULE_RE = re.compile(r"^\s{0,3}([-*_])(\s*\1){2,}\s*$")
_TABLE_SEP_RE = re.compile(r"^\s*\|?\s*:?-{2,}:?\s*(\|\s*:?-{2,}:?\s*)*\|?\s*$")


def _cells(line: str) -> list[str]:
    line = line.strip()
    if line.startswith("|"):
        line = line[1:]
    if line.endswith("|") and not line.endswith("\\|"):
        line = line[:-1]
    cells = re.split(r"(?<!\\)\|", line)
    return [_plain_text(_runs(c.strip())) for c in cells]


def _align(sep: str) -> str:
    """l, c or r of a cell of the separator row: :-- left, :-: centre, --: right."""
    sep = sep.strip()
    if sep.startswith(":") and sep.endswith(":"):
        return "c"
    return "r" if sep.endswith(":") else "l"


def _picture(img: "pdffig.Image", data: bytes, aw: float = 0.0, ah: float = 0.0) -> Block:
    """The figure block of an image at its own size (1 px = 0.75 pt), or at a given width or height in points."""
    w = img.width * pdffig.PX
    h = img.height * pdffig.PX
    if aw > 0 and ah > 0:
        w, h = aw, ah
    elif aw > 0:
        w, h = aw, aw * img.height / img.width
    elif ah > 0:
        w, h = ah * img.width / img.height, ah
    return Block("figure", figure=Picture(img, w, h, data=data))


def _root_of(path: Path, start: Path | None = None) -> Path | None:
    """The project folder (or the session scratch folder) that holds `path`, as `allowed` finds them."""
    from awb import config

    project = config.scope_root(Path(os.path.abspath(start or Path.cwd())), strict=True)
    roots = [Path(os.path.abspath(SCRATCH % os.getuid()))]
    if project is not None and not (project / "SCOPE.md").is_symlink():
        roots.append(project)
    path = Path(os.path.abspath(path))
    inside = [r for r in roots if path != r and path.is_relative_to(r)]
    return max(inside, key=lambda r: len(r.parts)) if inside else None


IMAGE_FILES = (".png", ".jpg", ".jpeg", ".svg")


def _svg_figure(data: bytes) -> Block:
    """The figure block of an SVG file, drawn as an inline svg is, with the rules of its own style element."""
    try:
        text = data.decode("utf-8-sig")
    except UnicodeDecodeError:
        raise pdffig.FigureError("an SVG file that is not UTF-8") from None
    blocks = _parse_html(text).blocks
    if len(blocks) != 1 or blocks[0].svg_root is None:
        raise pdffig.FigureError("not an SVG file with one svg element")
    return blocks[0]


def _sized(block: Block, aw: float, ah: float) -> Block:
    """The SVG figure at the width or the height an img gives, in points; its own size without them."""
    fig = block.figure
    w, h = fig.width, fig.height
    if w > 0 and h > 0 and (aw > 0 or ah > 0):
        fig.width = aw if aw > 0 else ah * w / h
        fig.height = ah if ah > 0 else aw * h / w
    return block


class _MdImages:
    """The image files of one Markdown document (bj3o ask 2026-11-27-5): `![alt](file)` is a figure of a PNG,
    JPEG or SVG file, its path relative to the folder of the .md and inside the same project folder (or session scratch
    folder) as the .md. An absolute path, a path that leaves that folder, a URL, another kind of file or a missing
    file refuses the whole document (nothing written), so a deliverable never goes out with a picture silently
    missing and nothing outside the project is ever read."""

    def __init__(self, base: Path, start: Path | None = None) -> None:
        self.base = Path(os.path.abspath(base))
        self.root = _root_of(self.base / "x", start)
        self.bytes = 0
        self.skipped: dict[str, int] = {}    # what an SVG file holds that a figure cannot show

    def figure(self, target: str) -> Block:
        src = _image_source(target)
        if not src:
            raise PdfError("refused: an image without a file")
        if re.match(r"^[a-z][a-z0-9+.-]*:", src, re.I) or src.startswith("//"):
            raise PdfError("refused: the image %s is a URL; only a file inside the project folder is taken" % src)
        rel = unquote(src.split("#")[0].split("?")[0])
        if rel.startswith(("/", "\\")) or os.path.isabs(rel):
            raise PdfError("refused: the image %s is an absolute path; give it relative to the .md" % src)
        path = Path(os.path.abspath(self.base / rel))
        if self.root is None or path == self.root or not path.is_relative_to(self.root):
            raise PdfError("refused: the image %s lies outside the project folder of the .md" % src)
        if not rel.lower().endswith(IMAGE_FILES):
            raise PdfError("refused: the image %s is not a PNG or JPEG file and no SVG file (.png, .jpg, .jpeg, .svg)" % src)
        try:
            data = _read_bytes(path, "image")
        except FileNotFoundError:
            raise PdfError("the image %s does not exist (looked for %s)" % (src, path)) from None
        except OSError:
            raise PdfError("the image %s cannot be read: a link, a folder or no access" % src) from None
        self.bytes += len(data)
        if self.bytes > MAX_IMAGES:
            raise PdfError("the images are larger than %d bytes in all" % MAX_IMAGES)
        try:
            if rel.lower().endswith(".svg"):
                block = _svg_figure(data)
                for what, n in block.figure.skipped.items():
                    self.skipped[what] = self.skipped.get(what, 0) + n
                return block
            img = pdffig.image(data)
        except pdffig.FigureError as err:
            raise PdfError("image %s: %s" % (src[:60], err)) from None
        return _picture(img, data)


def from_markdown(text: str, base: Path | None = None, start: Path | None = None,
                  skipped: dict | None = None) -> tuple[list[Block], str]:
    """(blocks, the text of the first h1 or "") of the Markdown the Workbench writes. With `base`, the folder of
    the .md, an image `![alt](file)` in a paragraph is a figure with its alt text as the caption (see _MdImages);
    without it, and inside a heading, list item, table or bold or italic text, the image stays its alt text. C-31:
    with `base` and `skipped`, the images left as alt text are counted there under IMAGES_AS_TEXT, for the one stderr
    line of what the figures left out."""
    seen = {"images": 0, "figures": 0}
    blocks, title = _from_markdown(text, base, start, seen)
    left = seen["images"] - seen["figures"]
    for what, n in seen.get("skipped", {}).items():
        if skipped is not None:
            skipped[what] = skipped.get(what, 0) + n
    if base is not None and skipped is not None and left > 0:
        skipped[IMAGES_AS_TEXT] = skipped.get(IMAGES_AS_TEXT, 0) + left
    return blocks, title


IMAGES_AS_TEXT = "Markdown image(s) kept as their alt text (in a heading, list item, table or bold text)"


def _from_markdown(text: str, base: Path | None, start: Path | None, seen: dict) -> tuple[list[Block], str]:
    lines = text.split("\n")
    blocks: list[Block] = []
    para: list[str] = []
    indents: list[int] = []          # the indents of the open list levels
    in_list = False
    images = _MdImages(base, start) if base is not None else None

    def flush() -> None:
        if para:
            blocks.append(Block("p", runs=_runs(" ".join(para))))
            para.clear()

    def paragraph(line: str) -> None:
        """A paragraph line; each image in it at the top level ends the paragraph and stands as a figure."""
        seen["images"] += _images_in(line) if "![" in line else 0
        if images is None or "![" not in line:
            para.append(line)
            return
        pos = 0
        for m in _INLINE_RE.finditer(line):
            if m.group("alt") is None:
                continue
            before = line[pos:m.start()].strip()
            if before:
                para.append(before)
            flush()
            blocks.append(images.figure(m.group("dest")))
            seen["skipped"] = images.skipped
            seen["figures"] += 1
            alt = " ".join(_plain_text(_runs(m.group("alt"))).split())
            if alt:
                blocks.append(Block("caption", runs=[(alt, "r", None)]))
            pos = m.end()
        rest = line[pos:].strip()
        if rest:
            para.append(rest)

    i = 0
    while i < len(lines):
        line = lines[i].rstrip("\r")
        fence = _FENCE_RE.match(line)
        if fence:
            flush()
            mark, cut = fence.group(2), len(fence.group(1))
            body = []
            i += 1
            while i < len(lines) and not re.match(r"^\s*%s%s*\s*$" % (re.escape(mark[0]), re.escape(mark)),
                                                  lines[i]):
                raw = lines[i].rstrip("\r")
                strip = len(raw) - len(raw.lstrip(" "))
                body.append(raw[min(cut, strip):])
                i += 1
            blocks.append(Block("code", lines=body))
            i += 1
            continue
        if _TOC_RE.match(line):
            flush()
            in_list = False
            blocks.append(Block("toc"))
            i += 1
            continue
        if line.lstrip().startswith("<!--"):
            flush()
            while i < len(lines) and "-->" not in lines[i]:
                i += 1
            i += 1
            continue
        head = _HEAD_RE.match(line)
        item = _ITEM_RE.match(line)
        if (head or item) and "![" in line:
            seen["images"] += _images_in(line)
        if head:
            flush()
            in_list = False
            blocks.append(Block("h%d" % min(len(head.group(1)), 3), runs=_runs(head.group(2)),
                                level=len(head.group(1))))
        elif line.lstrip().startswith("|") and i + 1 < len(lines) and _TABLE_SEP_RE.match(lines[i + 1]):
            flush()
            in_list = False
            rows = [_cells(line)]
            align = [_align(c) for c in _cells(lines[i + 1])]
            i += 2
            while i < len(lines) and lines[i].strip().startswith("|"):
                rows.append(_cells(lines[i]))
                seen["images"] += _images_in(lines[i]) if "![" in lines[i] else 0
                i += 1
            blocks.append(Block("grid", lines=rows, align=align))
            continue
        elif _RULE_RE.match(line):
            flush()
            in_list = False
        elif item:
            flush()
            indent = len(item.group(1).expandtabs(4))
            if not in_list:
                indents = []
            while indents and indent < indents[-1]:
                indents.pop()
            if not indents or indent > indents[-1]:
                indents.append(indent)
            in_list = True
            marker = item.group(2)
            marker = "\u2022" if marker in "-*+" else marker.rstrip(")").rstrip(".") + "."
            blocks.append(Block("li", runs=_runs(item.group(3)), marker=marker, level=len(indents) - 1))
        elif not line.strip():
            flush()
        elif in_list and line[:1] in " \t" and blocks and blocks[-1].kind == "li":
            seen["images"] += _images_in(line) if "![" in line else 0
            blocks[-1].runs += [("\n", "r", None)] + _runs(line.strip())        # a line that belongs to the item
        else:
            in_list = False
            stripped = line.strip()
            paragraph(stripped[1:].strip() if stripped.startswith(">") else stripped)
        i += 1
    flush()
    title = next((_plain_text(b.runs) for b in blocks if b.kind == "h1"), "")
    return blocks, title


# --------------------------------------------------------------------------- HTML

class _Html(HTMLParser):
    SKIP = {"script", "style", "head"}
    HEADINGS = {"h1": "h1", "h2": "h2", "h3": "h3", "h4": "h3", "h5": "h3", "h6": "h3"}

    def __init__(self, base: Path | None = None, start: Path | None = None) -> None:
        super().__init__(convert_charrefs=True)
        self.blocks: list[Block] = []
        self.current: Block | None = None
        self.lists: list[list] = []          # [kind, next number]
        self.fonts: list[str] = []
        self.url: str | None = None
        self.link_text = ""
        self.skip: list[str] = []
        self.title: str | None = None
        self.in_title = False
        self.pre: list[str] | None = None
        self.rows: list[list[str]] | None = None
        self.cell: list[str] | None = None
        self.base, self.start = base, start
        self.css: list = []                  # the simple rules of the style elements of the page
        self.css_text: list[str] = []
        self.pending: list[str] = []         # ids that wait for the next block
        self.svg: list[pdffig.Node] | None = None
        self.figures: list[dict] = []        # open figure elements: their alt text and whether a figcaption came
        self.skipped: dict[str, int] = {}
        self.image_bytes = 0

    def font(self) -> str:
        return self.fonts[-1] if self.fonts else "r"

    def push(self, block: Block) -> None:
        block.anchors += self.pending
        self.pending = []
        self.blocks.append(block)

    def count(self, what: str, n: int = 1) -> None:
        self.skipped[what] = self.skipped.get(what, 0) + n

    def end_block(self) -> None:
        if self.current is not None and _plain_text(self.current.runs):
            self.push(self.current)
        self.current = None

    def block(self) -> Block:
        if self.current is None:
            if self.lists:
                self.current = Block("li", level=len(self.lists) - 1)
            else:
                self.current = Block("p")
        return self.current

    def caption(self, text: str) -> None:
        text = " ".join(text.split())
        if text:
            self.push(Block("caption", runs=[(text, "r", None)]))

    CELL_BREAKS = ("br", "p", "div", "li")

    def handle_starttag(self, tag: str, attrs: list) -> None:
        a = {k: (v if v is not None else "") for k, v in attrs}
        if self.svg is not None:
            node = pdffig.Node(tag, a)
            self.svg[-1].children.append(node)
            self.svg.append(node)
            return
        if tag in self.SKIP:
            self.skip.append(tag)
            return
        if self.skip and not (self.skip == ["head"] and tag == "title"):
            return
        if self.cell is not None and tag in self.CELL_BREAKS:
            # a break inside a table cell parts its words: "10<br>20" read "1020" in the PDF and the DOCX
            self.cell.append(" ")
            if tag == "br":
                return
        figure = None
        if tag == "title":
            self.in_title, self.title = True, ""
        elif tag in self.HEADINGS:
            self.end_block()
            self.current = Block(self.HEADINGS[tag], level=int(tag[1]))
            decls = pdffig.matched(self.css, tag, a)
            decls.update(pdffig.declarations(a.get("style") or ""))
            self.current.color = pdffig.color(decls.get("color"))
        elif tag == "svg":
            self.end_block()
            self.svg = [pdffig.Node(tag, a)]
        elif tag == "img":
            self.end_block()
            figure = self.image(a)
        elif tag == "figure":
            self.end_block()
            self.figures.append({"alt": "", "caption": False})
        elif tag == "figcaption":
            self.end_block()
            self.current = Block("caption")
            if self.figures:
                self.figures[-1]["caption"] = True
        elif tag in ("p", "div"):
            if self.current is not None and self.current.kind == "li":
                if _plain_text(self.current.runs):
                    self.current.runs.append(("\n", "r", None))
            else:
                self.end_block()
        elif tag == "br":
            if self.pre is not None:
                self.pre.append("\n")
            elif self.current is not None:
                self.current.runs.append(("\n", "r", None))
        elif tag in ("ul", "ol"):
            self.end_block()
            start = a.get("start") or "1"
            self.lists.append([tag, int(start) if re.fullmatch(r"[0-9]{1,9}", start) else 1])
        elif tag == "li":
            self.end_block()
            if not self.lists:
                self.lists.append(["ul", 1])
            kind = self.lists[-1]
            marker = "\u2022"
            if kind[0] == "ol":
                marker = "%d." % kind[1]
                kind[1] += 1
            self.current = Block("li", marker=marker, level=len(self.lists) - 1)
        elif tag == "pre":
            self.end_block()
            self.pre = []
        elif tag == "code" and self.pre is None:
            self.fonts.append("c")
        elif tag in ("strong", "b"):
            self.fonts.append("c" if self.font() == "c" else "b")
        elif tag in ("em", "i"):
            self.fonts.append(self.font() if self.font() in "bc" else "i")
        elif tag == "a":
            self.url, self.link_text = a.get("href") or None, ""
        elif tag == "table":
            self.end_block()
            self.rows = []
        elif tag == "tr" and self.rows is not None:
            self.rows.append([])
        elif tag in ("td", "th") and self.rows is not None:
            if not self.rows:
                self.rows.append([])
            self.cell = []
        # an id (or the name of an a) belongs to the next block: the one this element starts or is part of
        for key in ("id", "name") if tag == "a" else ("id",):
            if a.get(key):
                self.pending.append(a[key])
        if figure is not None:
            alt = a.get("alt") or ""
            if figure is not False:
                self.push(figure)
            if self.figures:
                self.figures[-1]["alt"] = self.figures[-1]["alt"] or alt
            else:
                self.caption(alt)

    def image(self, a: dict):
        """The figure block of an img, False when it is left out (counted)."""
        src = (a.get("src") or "").strip()
        block = None
        try:
            if src[:5].lower() == "data:":
                m = re.match(r"data:image/(png|jpeg|jpg);base64,(.*)$", src, re.I | re.S)
                if not m:
                    self.count("image of another kind")
                    return False
                try:
                    data = base64.b64decode(re.sub(r"\s+", "", m.group(2)), validate=True)
                except (binascii.Error, ValueError):
                    raise PdfError("an image data URI that is not valid base64") from None
            elif re.match(r"^[a-z][a-z0-9+.-]*:", src, re.I) or src.startswith("//"):
                self.count("image from the web")
                return False
            elif not src:
                self.count("image without a source")
                return False
            else:
                rel = unquote(src.split("#")[0].split("?")[0])
                if self.base is None:
                    self.count("image file")
                    return False
                if not rel.lower().endswith(IMAGE_FILES):
                    self.count("image of another kind")
                    return False
                path = Path(os.path.abspath(self.base / rel))
                if not allowed(path, self.start):
                    raise PdfError("refused: the image %s is not inside the project folder or the session scratch "
                                   "folder" % src)
                try:
                    data = _read_bytes(path, "image")
                except FileNotFoundError:
                    raise PdfError("the image %s does not exist" % src) from None
                except OSError:
                    raise PdfError("the image %s cannot be read: a link, a folder or no access" % src) from None
            self.image_bytes += len(data)
            if self.image_bytes > MAX_IMAGES:
                raise PdfError("the images are larger than %d bytes in all" % MAX_IMAGES)
            if src[:5].lower() != "data:" and rel.lower().endswith(".svg"):
                block = _svg_figure(data)
                for what, n in block.figure.skipped.items():
                    self.count(what, n)
            else:
                img = pdffig.image(data)
        except pdffig.FigureError as err:
            raise PdfError("image %s: %s" % (src[:60] if not src.startswith("data:") else "data URI", err)) from None
        aw = pdffig.length(a.get("width"), 0.0, TEXT_W / pdffig.PX) * pdffig.PX if a.get("width") else 0.0
        ah = pdffig.length(a.get("height"), 0.0) * pdffig.PX if a.get("height") and "%" not in a["height"] else 0.0
        return _sized(block, aw, ah) if block is not None else _picture(img, data, aw, ah)

    def end_svg(self) -> None:
        root = self.svg[0]
        self.svg = None
        fig = pdffig.svg(root, self.css, TEXT_W)
        for what, n in fig.skipped.items():
            self.count(what, n)
        self.push(Block("figure", figure=fig, svg_root=root))

    def handle_endtag(self, tag: str) -> None:
        if self.cell is not None and self.svg is None and not self.skip and tag in self.CELL_BREAKS:
            self.cell.append(" ")
        if self.svg is not None:
            for k in range(len(self.svg) - 1, -1, -1):
                if self.svg[k].tag == tag:
                    if k == 0:
                        self.end_svg()
                    else:
                        del self.svg[k:]
                    break
            return
        if self.skip:
            if tag == self.skip[-1]:
                self.skip.pop()
                if tag == "style":
                    self.css += pdffig.rules("".join(self.css_text))
                    self.css_text = []
            elif self.skip == ["head"] and tag == "title":
                self.in_title = False
            return
        if tag == "title":
            self.in_title = False
        elif tag in self.HEADINGS or tag == "li" or tag == "figcaption":
            self.end_block()
        elif tag == "figure":
            self.end_block()
            if self.figures:
                f = self.figures.pop()
                if f["alt"] and not f["caption"]:
                    self.caption(f["alt"])
        elif tag == "p" and (self.current is None or self.current.kind != "li"):
            self.end_block()
        elif tag in ("ul", "ol"):
            self.end_block()
            if self.lists:
                self.lists.pop()
        elif tag == "pre" and self.pre is not None:
            body = "".join(self.pre)
            body = body[1:] if body.startswith("\n") else body
            self.push(Block("code", lines=body.rstrip("\n").split("\n")))
            self.pre = None
        elif tag == "code" and self.pre is None and self.fonts:
            self.fonts.pop()
        elif tag in ("strong", "b", "em", "i") and self.fonts:
            self.fonts.pop()
        elif tag == "a" and self.url:
            if (self.cell is None and self.pre is None and self.link_text.strip() != self.url
                    and not self.url.startswith("#")):
                self.block().runs.append((" (%s)" % self.url, self.font(), self.url))
            self.url = None
        elif tag in ("td", "th") and self.cell is not None and self.rows is not None:
            if not self.rows:
                self.rows.append([])
            self.rows[-1].append(" ".join("".join(self.cell).split()))
            self.cell = None
        elif tag == "table" and self.rows is not None:
            self.push(Block("table", lines=[r for r in self.rows if r]))
            self.rows = None

    def handle_comment(self, data: str) -> None:
        if (data.strip().lower() == "toc" and not self.skip and self.pre is None and self.rows is None
                and self.svg is None):
            self.end_block()
            self.push(Block("toc"))

    def handle_data(self, data: str) -> None:
        if self.svg is not None:
            self.svg[-1].children.append(data)
            return
        if self.skip and self.skip[-1] == "style":
            self.css_text.append(data)
            return
        if self.skip and not (self.skip == ["head"] and self.in_title):
            return
        if self.in_title:
            self.title = (self.title or "") + data
            return
        if self.pre is not None:
            self.pre.append(data)
            return
        if self.url:
            self.link_text += data
        if self.cell is not None:
            self.cell.append(data)
            return
        if self.rows is not None:
            return
        if self.current is None and not data.strip():
            return
        self.block().runs.append((data, self.font(), self.url))


def _parse_html(text: str, base: Path | None = None, start: Path | None = None) -> _Html:
    p = _Html(base, start)
    try:
        p.feed(text)
        p.close()
    except (AssertionError, ValueError, RecursionError):
        raise PdfError("malformed HTML") from None
    if p.svg is not None:
        p.end_svg()
    if p.pre is not None:
        p.handle_endtag("pre")
    if p.cell is not None:
        p.handle_endtag("td")
    if p.rows is not None:
        p.handle_endtag("table")
    p.end_block()
    if p.pending and p.blocks:
        p.blocks[-1].anchors += p.pending
    return p


def from_html(text: str, base: Path | None = None, start: Path | None = None) -> tuple[list[Block], str]:
    """(blocks, the <title> or the first h1 or "") of an HTML page such as `awb howto render` writes; `base` the
    folder an img src is relative to (without it an image file is left out, a data URI is still embedded)."""
    p = _parse_html(text, base, start)
    title = " ".join((p.title or "").split()) or next((_plain_text(b.runs) for b in p.blocks if b.kind == "h1"), "")
    return p.blocks, title


# --------------------------------------------------------------------------- the file and the command

def _screen(text: str) -> None:
    """Refuse a text that is not UTF-8 (a lone surrogate). No content check: a name, a secret or an address is
    written as it stands (B-089)."""
    try:
        text.encode("utf-8")
    except UnicodeEncodeError:
        raise PdfError("the text is not valid UTF-8") from None


def _directory(path: Path) -> int:
    """Pin a directory without following any link, including a link in an ancestor."""
    absolute = Path(os.path.abspath(path))
    fd = os.open(absolute.anchor, os.O_RDONLY | os.O_DIRECTORY)
    try:
        for part in absolute.parts[1:]:
            child = os.open(part, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW, dir_fd=fd)
            os.close(fd)
            fd = child
        return fd
    except BaseException:
        os.close(fd)
        raise


def allowed(target: Path, start: Path | None = None) -> bool:
    """True for a lexical child of this project or scratch; access also rejects linked parents."""
    from awb import config

    project = config.scope_root(Path(os.path.abspath(start or Path.cwd())), strict=True)
    roots = [Path(os.path.abspath(SCRATCH % os.getuid()))]
    if project is not None:
        if (project / "SCOPE.md").is_symlink():
            return False
        roots.append(project)
    target = Path(os.path.abspath(target))
    return any(target != root and target.is_relative_to(root) for root in roots)


def _read(path: Path) -> str:
    data = _read_bytes(path)
    try:
        return data.decode("utf-8").replace("\r\n", "\n").replace("\r", "\n")
    except UnicodeDecodeError:
        raise PdfError("the file is not UTF-8") from None


def _read_bytes(path: Path, what: str = "input file") -> bytes:
    """The bytes of a regular file whose path holds no link, at most MAX_INPUT."""
    parent = _directory(path.parent)
    try:
        fd = os.open(path.name, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK, dir_fd=parent)
        with os.fdopen(fd, "rb") as stream:
            before = os.fstat(stream.fileno())
            if not stat.S_ISREG(before.st_mode):
                raise PdfError("not a regular %s" % what)
            if before.st_size > MAX_INPUT:
                raise PdfError("larger than %d bytes" % MAX_INPUT)
            data = stream.read(MAX_INPUT + 1)
            after = os.fstat(stream.fileno())
            if len(data) > MAX_INPUT:
                raise PdfError("larger than %d bytes" % MAX_INPUT)
            if (before.st_size, before.st_mtime_ns, before.st_ctime_ns) != (
                    after.st_size, after.st_mtime_ns, after.st_ctime_ns):
                raise PdfError("input changed while reading")
    finally:
        os.close(parent)
    return data


def _target_regular(parent: int, name: str) -> None:
    try:
        info = os.stat(name, dir_fd=parent, follow_symlinks=False)
    except FileNotFoundError:
        return
    if not stat.S_ISREG(info.st_mode):
        raise PdfError("a link, folder or special file stands where the PDF should be")


def _in_scratch(target: Path) -> bool:
    try:
        Path(os.path.abspath(target)).relative_to(os.path.abspath(SCRATCH % os.getuid()))
        return True
    except ValueError:
        return False


def _publish(target: Path, data: bytes) -> None:
    parent = _directory(target.parent)
    tmp = None
    try:
        _target_regular(parent, target.name)
        # Exclusive creation and descriptor-relative publication make concurrent writers atomic.
        # Private mode avoids changing the process-wide umask in a threaded caller.
        for _ in range(10):
            candidate = ".awb-pdf-" + secrets.token_hex(16)
            try:
                fd = os.open(candidate, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW,
                             0o600, dir_fd=parent)
                tmp = candidate
                break
            except FileExistsError:
                continue
        else:
            raise PdfError("cannot create PDF temporary file")
        with os.fdopen(fd, "wb") as stream:
            stream.write(data)
            # inside a project folder the file is group-readable, so the owner's awb xchg put can read it (owner's
            # word 2026-11-24); in the session scratch folder it stays private
            if not _in_scratch(target):
                os.fchmod(stream.fileno(), 0o664)
            written = os.fstat(stream.fileno())
        # Refuse a moved/replaced parent before publication; cleanup uses the pinned fd.
        current = _directory(target.parent)
        try:
            if (os.fstat(parent).st_dev, os.fstat(parent).st_ino) != (
                    os.fstat(current).st_dev, os.fstat(current).st_ino):
                raise PdfError("output folder changed")
        finally:
            os.close(current)
        _target_regular(parent, target.name)
        staged = os.stat(tmp, dir_fd=parent, follow_symlinks=False)
        if not stat.S_ISREG(staged.st_mode) or (staged.st_dev, staged.st_ino) != (
                written.st_dev, written.st_ino):
            raise PdfError("PDF temporary file changed")
        os.replace(tmp, target.name, src_dir_fd=parent, dst_dir_fd=parent)
        tmp = None
    finally:
        try:
            if tmp is not None:
                os.unlink(tmp, dir_fd=parent)
        finally:
            os.close(parent)


def convert(path: Path, out: Path | None = None, title: str | None = None, replace: bool = False,
            start: Path | None = None, author: str | None = AUTHOR, unicode: bool = False,
            h1_page: bool = False) -> tuple[Path, int, int]:
    """Write a PDF atomically (0664 in a project, 0600 in the scratch folder); (PDF, pages, replaced character count). Text outside WinAnsi
    embeds the fonts of the host, unless `replace` alone asks for the standard fonts with ? (`unicode` and
    `replace` together embed and replace only what the embedded fonts lack)."""
    try:
        path = Path(path)
        kind = SUFFIXES.get(path.suffix.lower())
        if kind is None:
            raise PdfError("awb pdf takes a Markdown or HTML file (.md, .markdown, .html, .htm)")
        target = Path(out) if out else path.with_suffix(".pdf")
        if target.suffix.lower() != ".pdf":
            raise PdfError("the output is a .pdf file")
        if not allowed(target, start) or not allowed(path, start):
            raise PdfError("refused: the PDF goes inside the project folder or the session scratch folder; "
                           "the input must also be inside one of them")
        _screen(str(path) + "\n" + str(target))
        if any(ord(c) < 32 or ord(c) == 127 for c in str(path) + str(target)):
            raise PdfError("control character in a file path")
        text = _read(path)
        if any(len(line) > MAX_LINE for line in text.split("\n")):
            raise PdfError("input line is too long")
        _screen(text)
        shown = html.unescape(text) if kind == "html" else text
        fonts = None
        bad = unshowable(shown)
        if bad and (unicode or not replace):
            fonts = unicode_fonts()
            bad = unshowable(shown, fonts)
        count = sum(n for _, n in bad)
        if bad and not replace:
            raise PdfRefused("line %d: %d character(s) the embedded fonts cannot show, %d in %d line(s) in all; "
                             "nothing written; give --replace to write ? for them" % (bad[0][0], bad[0][1],
                                                                                     count, len(bad)))
        skipped: dict[str, int] = {}
        if kind == "html":
            parsed = _parse_html(text, Path(os.path.abspath(path)).parent, start)
            blocks = parsed.blocks
            found = " ".join((parsed.title or "").split()) or next(
                (_plain_text(b.runs) for b in blocks if b.kind == "h1"), "")
            skipped = parsed.skipped
        else:
            blocks, found = from_markdown(text, Path(os.path.abspath(path)).parent, start, skipped)
        data = render(blocks, title or found or path.stem, author, fonts=fonts, h1_page=h1_page)
        _publish(target, data)
        if skipped:
            print("awb pdf: left out of the figures: %s" % ", ".join(
                "%d %s" % (n, what) for what, n in sorted(skipped.items())), file=sys.stderr)
        return target, len(re.findall(rb"(?m)^<< /Type /Page /Parent \d+ 0 R /MediaBox", data)), count
    except (OSError, ValueError, RecursionError):
        raise PdfError("cannot read, render or write the file") from None


def main(argv: list[str] | None = None) -> int:
    from awb.cli import SafeParser

    ap = SafeParser(prog="awb pdf", description="A PDF of a Markdown or HTML deliverable, next to it, with "
                                                "selectable text: the standard fonts, or an embedded font of the "
                                                "host when the text is outside WinAnsi (Cyrillic).")
    ap.add_argument("file", help="the Markdown (.md) or HTML (.html) file")
    ap.add_argument("--out", default=None, metavar="PDF", help="the PDF (default: FILE with .pdf, next to it); inside the project "
                                                "folder or the session scratch folder")
    ap.add_argument("--title", default=None, metavar="T", help="the title in the document info (default: the first heading)")
    ap.add_argument("--unicode", action="store_true",
                    help="taken for older calls, the default now: text outside WinAnsi (Cyrillic) embeds a TrueType "
                         "font of the host (Liberation, else DejaVu) as selectable text; with --replace it keeps "
                         "the embedded font")
    ap.add_argument("--replace", action="store_true",
                    help="write ? for a character the fonts cannot show (default: refuse); alone it keeps the "
                         "standard fonts, so every character outside WinAnsi becomes ?")
    ap.add_argument("--h1-page", action="store_true",
                    help="start a new page before each level-1 heading (# in Markdown, h1 in HTML), not before one "
                         "at the top of a page")
    try:
        args = ap.parse_args(argv)
    except SystemExit as exc:
        return 0 if exc.code == 0 else 2
    try:
        out, pages, replaced = convert(Path(args.file), Path(args.out) if args.out else None, args.title,
                                       args.replace, unicode=args.unicode, h1_page=args.h1_page)
    except PdfRefused as err:
        print("awb pdf: %s" % err, file=sys.stderr)
        return 1
    except PdfError as err:
        print("awb pdf: %s" % err, file=sys.stderr)
        return 2
    except (OSError, ValueError, RecursionError):
        print("awb pdf: cannot read, render or write the file", file=sys.stderr)
        return 2
    print("pdf: %s, %d page(s)" % (out, pages))
    if replaced:
        print("pdf: %d character(s) the %s fonts cannot show written as ?"
              % (replaced, "embedded" if args.unicode else "standard"))
    return 0
