"""What a picture carries as text: its metadata blocks, never its pixels (B-122, the owner's word of 2026-12-11).

`awb images release` ran the name check over the printable runs of a whole PNG; compressed pixels spelled a short
registered form by chance and held three plain diagrams (fixed in ea42fb3 for the release alone). Every place that
reads the strings of a binary (a held picture, the media of an office file, a base64 block that decodes to a
picture) reads them through `carried_strings`, which knows the formats that keep text apart from pixels:

    PNG   every chunk but IHDR and the pixel chunks (IDAT, IEND, PLTE, tRNS); zTXt and iTXt inflated
    JPEG  every segment before the scan data: APP0 to APP15 (Exif, XMP, ICC) and COM
    GIF   the comment and application extensions; the image data is skipped by its sub-blocks

`metadata_parts` names each block ("tEXt chunk 2", "APP1 segment 1", "comment extension 1"), so a refusal can say
where a hit lies without the value. Any other binary has no known text structure: its printable runs are read as
before (`binary_strings`); a hit of a short registered form there is a warning, never a block (awb/checktier.py).
Standard library only.
"""
from __future__ import annotations

import zlib

PNG_SIGNATURE = b"\x89PNG\r\n\x1a\n"
PNG_PIXEL_CHUNKS = {b"IDAT", b"IEND", b"PLTE", b"tRNS"}
MAX_INFLATE = 4 * 1024 * 1024
"""The most bytes a compressed text chunk of a PNG gives up (a planted chunk never fills the memory)."""


def kind_of(data: bytes, ext: str = "") -> str | None:
    """"png", "jpeg" or "gif" by the magic of `data` (the suffix `ext` is a hint only), else None."""
    if data.startswith(PNG_SIGNATURE):
        return "png"
    if data.startswith(b"\xff\xd8"):
        return "jpeg"
    if data.startswith((b"GIF87a", b"GIF89a")):
        return "gif"
    return None


def _inflate(body: bytes) -> bytes | None:
    try:
        d = zlib.decompressobj()
        return d.decompress(body, MAX_INFLATE)
    except zlib.error:
        return None


def _png_parts(data: bytes) -> list[tuple[str, bytes]] | None:
    out: list[tuple[str, bytes]] = []
    pos, n = len(PNG_SIGNATURE), 0
    while pos + 8 <= len(data):
        size = int.from_bytes(data[pos:pos + 4], "big")
        kind = data[pos + 4:pos + 8]
        body = data[pos + 8:pos + 8 + size]
        if len(body) < size:
            return None
        n += 1
        label = "%s chunk %d" % (kind.decode("latin-1"), n)
        if kind not in PNG_PIXEL_CHUNKS and kind != b"IHDR":
            out.append((label, body))
            if kind in (b"zTXt", b"iTXt"):
                try:
                    start = body.index(b"\0") + (2 if kind == b"zTXt" else 3)
                    if kind == b"iTXt":
                        start = body.index(b"\0", body.index(b"\0", start) + 1) + 1
                    plain = _inflate(body[start:])      # an uncompressed iTXt does not inflate: its body has it
                    if plain:
                        out.append((label, plain))
                except ValueError:
                    pass
        if kind == b"IEND":
            return out
        pos += 12 + size
    return None


def _jpeg_parts(data: bytes) -> list[tuple[str, bytes]] | None:
    out: list[tuple[str, bytes]] = []
    pos, n = 2, 0
    while pos + 4 <= len(data) and data[pos] == 0xFF:
        marker = data[pos + 1]
        if marker == 0xDA:          # start of scan: pixels follow
            return out
        size = int.from_bytes(data[pos + 2:pos + 4], "big")
        n += 1
        if 0xE0 <= marker <= 0xEF:
            out.append(("APP%d segment %d" % (marker - 0xE0, n), data[pos + 4:pos + 2 + size]))
        elif marker == 0xFE:
            out.append(("COM segment %d" % n, data[pos + 4:pos + 2 + size]))
        pos += 2 + size
    return None


def _sub_blocks(data: bytes, pos: int) -> tuple[bytes, int] | None:
    """The joined sub-blocks of a GIF block at `pos` and the position after its terminator."""
    out = bytearray()
    while pos < len(data):
        size = data[pos]
        pos += 1
        if size == 0:
            return bytes(out), pos
        if pos + size > len(data):
            return None
        out += data[pos:pos + size]
        pos += size
    return None


def _gif_parts(data: bytes) -> list[tuple[str, bytes]] | None:
    if len(data) < 13:
        return None
    flags = data[10]
    pos = 13 + (3 * 2 ** ((flags & 7) + 1) if flags & 0x80 else 0)
    out: list[tuple[str, bytes]] = []
    n = 0
    while pos < len(data):
        intro = data[pos]
        if intro == 0x3B:           # trailer
            return out
        if intro == 0x21 and pos + 1 < len(data):
            label = data[pos + 1]
            got = _sub_blocks(data, pos + 2)
            if got is None:
                return None
            body, pos = got
            n += 1
            if label == 0xFE:
                out.append(("comment extension %d" % n, body))
            elif label in (0xFF, 0x01):
                out.append(("%s extension %d" % ("application" if label == 0xFF else "text", n), body))
            continue
        if intro == 0x2C and pos + 10 <= len(data):
            local = data[pos + 9]
            pos += 10 + (3 * 2 ** ((local & 7) + 1) if local & 0x80 else 0)
            got = _sub_blocks(data, pos + 1)          # after the minimum code size: the pixels, skipped
            if got is None:
                return None
            pos = got[1]
            continue
        return None
    return out


def metadata_parts(data: bytes, ext: str = "") -> list[tuple[str, bytes]] | None:
    """(place, bytes) of every block of a PNG, JPEG or GIF that carries text or metadata, in file order; None when
    `data` is none of them or cannot be walked: the caller then reads the whole binary."""
    kind = kind_of(data, ext)
    if kind == "png":
        return _png_parts(data)
    if kind == "jpeg":
        return _jpeg_parts(data)
    if kind == "gif":
        return _gif_parts(data)
    return None


def carried_strings(data: bytes, ext: str = "") -> tuple[list[str], bool]:
    """(printable strings, binary) of a binary payload: of its metadata blocks alone when `metadata_parts` knows the
    format (binary False: these are text), else of the whole payload (binary True: a hit there may be noise)."""
    from awb.extract.text import binary_strings

    parts = metadata_parts(data, ext)
    if parts is not None:
        return [s for _, body in parts for s in binary_strings(body)], False
    return binary_strings(data), True
