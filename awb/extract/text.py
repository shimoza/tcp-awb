"""Plain text, html, csv and json files.

Encoding is taken from a BOM, then tried as UTF-8, then as UTF-16 when the bytes have that shape, then
read as cp1252 (a superset of Latin-1 for the printable range) with Latin-1 as the last fallback.
Bytes with NUL in them and the UTF-16 shape are read as UTF-16 before UTF-8 is tried.
Html tags are stripped; comments go to `detect_text`, every attribute value and the text of scripts and
styles go to `scan_text`. A base64 block that decodes to text (UTF-8, UTF-16 or Latin-1) and a hex block that
decodes to text are appended to `detect_text` with a note, so that a name hidden in an encoded attachment is
still seen. Inside a line a block needs 16 or more characters, a MIME style block 40 per line. In `text` the
decoded text takes the place of the block, so the sanitised output never carries an encoded name. A base64
block that decodes to binary stays. Its printable strings are available to detection.
"""
from __future__ import annotations

import base64
import binascii
import functools
import csv
import html
import contextvars
import io
import re
from contextlib import contextmanager
from pathlib import Path

from awb.extract import Extraction

MAX_BASE64_BLOCKS = 1000
MAX_BASE64_DECODED = 10 * 1024 * 1024
MIN_INLINE_BLOCK = 16
"""Characters of a base64 or hex block inside a line (a short encoded name is still a name)."""
MIN_STRING = 4
"""Printable characters in a row that count as a string inside a binary payload."""

_BASE64_LINE_RE = re.compile(r"^[A-Za-z0-9+/_-]+={0,2}$")
_HEX_GROUP = r"(?:0[xX])?(?:[0-9A-Fa-f]{2}){1,4}"
_HEX_DUMP_RE = re.compile(r"(?<![0-9A-Za-z])%s(?:(?:,[ \t]*|[ \t]+|:|(?=0[xX]))%s){2,}(?![0-9A-Za-z])"
                          % (_HEX_GROUP, _HEX_GROUP))
"""A hex dump: groups of one to four bytes with a space, a colon, a comma or a 0x prefix between them (xxd, od,
xxd -i, a C array, a wire capture), three groups or more, and only when the bytes read as text."""
_HEX_NOISE_RE = re.compile(r"0[xX]|[ \t,:]")
_PREFIX_CHARS = 12
"""How far into a base64 block a glued prefix (sha256- of an SRI value, a short word) is looked for."""
_QUOTE_PREFIX_RE = re.compile(r"^[ \t]*(?:>[ \t]?)+")
MIN_LINE_BLOCK = 24
"""Characters per line of a MIME style block (MIME wraps at 76, PEM at 64, other tools at 40 or 32)."""
_BASE64_INLINE_RE = re.compile(
    r"(?<![A-Za-z0-9+/_-])[A-Za-z0-9+/_-]{%d,}={0,2}(?![A-Za-z0-9+/_-])" % MIN_INLINE_BLOCK
)
_HEX_RE = re.compile(r"[0-9a-fA-F]+")
_ID_RE = re.compile(r"[0-9a-fA-F]{16}|[0-9a-fA-F]{32}|[0-9a-fA-F]{40}|[0-9a-fA-F]{64}"
                    r"|[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}")
"""The shape of an id (task T7): a request id (x-obs-request-id, X-Request-Id, request_id), a resource or user id
of 16, 32, 40 or 64 hex digits, a uuid. One that decodes to binary is an id and hides nothing: it does not count
towards MAX_BASE64_BLOCKS and its bytes give no strings (a request id whose bytes read ".id" was a web address)."""


_KEBAB_RE = re.compile(r"[A-Za-z]+(?:[-_][A-Za-z]+)+")
"""A word of letters joined by dashes or underscores (x-obs-request-id, request_id): a name, not an encoding."""


_ID_PIECE_RE = re.compile(r"[A-Z]{2,}(?![a-z])|[A-Z]?[a-z]+|[A-Z]|[0-9]+")
"""The pieces of an identifier between its separators: an acronym, a word in camel case, a letter, a number."""


def identifier_shaped(block: str) -> bool:
    """True when `block` reads as an identifier or a path of words, not as encoded bytes (ask 2026-12-10-8: long
    names of source code, `getUserGroupsForDomain`, `identity_provider_mapping_rules_v3`, or the path of a web
    address, counted as base64 blocks). Split at - _ / . and at camel case: 60 per cent of its characters or more
    are words of the dictionary lists (awb/patterns.py `_dictionary`, a plural with s too) and 90 per cent or more
    are words, acronyms of two to four capitals, numbers of up to four digits or single letters. A + or a = is base64
    only. Random bytes in base64 met it in none of 400000 tries; a key or a token (sk_live_..., ghp_...) does not."""
    if "+" in block or "=" in block:
        return False
    words = [w for part in re.split(r"[-_/.]+", block) for w in _ID_PIECE_RE.findall(part)]
    if len(words) < 2:
        return False
    from awb.patterns import _dictionary

    known_words = _dictionary()

    def known(w: str) -> bool:
        low = w.casefold()
        return len(low) >= 3 and (low in known_words or (low.endswith("s") and low[:-1] in known_words))

    total = sum(len(w) for w in words)
    found = sum(len(w) for w in words if known(w))
    plain = sum(len(w) for w in words if known(w) or (w.isupper() and 2 <= len(w) <= 4)
                or (w.isdigit() and len(w) <= 4) or (len(w) == 1 and w.isalpha()))
    return found >= 0.6 * total and plain >= 0.9 * total


def is_id(block: str) -> bool:
    """True when `block` has the shape of an id (see _ID_RE), of a field name of letters and dashes or of an
    identifier of words (`identifier_shaped`): such a block that decodes to binary hides no text."""
    return bool(_ID_RE.fullmatch(block) or _KEBAB_RE.fullmatch(block) or identifier_shaped(block))
_LATIN_STRING_RE = re.compile(r"[\x20-\x7e\xa0-\xff]{%d,}" % MIN_STRING)

# --------------------------------------------------------------------------- decoding


def utf16_shape(data: bytes) -> str | None:
    """utf-16-le or utf-16-be when one byte of nearly every pair is NUL, else None."""
    head = data[:4096]
    if len(head) < 4:
        return None
    even = head[0::2]
    odd = head[1::2]
    n = min(len(even), len(odd))
    even_nul = even[:n].count(0) / n
    odd_nul = odd[:n].count(0) / n
    if odd_nul > 0.6 and even_nul < 0.1:
        return "utf-16-le"
    if even_nul > 0.6 and odd_nul < 0.1:
        return "utf-16-be"
    return None


def decode_bytes(data: bytes) -> tuple[str, str]:
    """Decode file bytes to text. Returns (text, encoding name)."""
    if data.startswith(b"\xef\xbb\xbf"):
        return data[3:].decode("utf-8", errors="replace"), "utf-8-sig"
    if data.startswith(b"\xff\xfe\x00\x00"):
        return data[4:].decode("utf-32-le", errors="replace"), "utf-32-le"
    if data.startswith(b"\x00\x00\xfe\xff"):
        return data[4:].decode("utf-32-be", errors="replace"), "utf-32-be"
    if data.startswith(b"\xff\xfe"):
        return data[2:].decode("utf-16-le", errors="replace"), "utf-16-le"
    if data.startswith(b"\xfe\xff"):
        return data[2:].decode("utf-16-be", errors="replace"), "utf-16-be"
    # plain ASCII in UTF-16 without a BOM is valid UTF-8 full of NUL characters, so the shape wins then
    shape = utf16_shape(data) if b"\x00" in data[:4096] else None
    if shape is None:
        try:
            return data.decode("utf-8"), "utf-8"
        except UnicodeDecodeError:
            shape = utf16_shape(data)
    if shape:
        return data[: len(data) - len(data) % 2].decode(shape, errors="replace"), shape
    try:
        return data.decode("cp1252"), "cp1252"
    except UnicodeDecodeError:
        return data.decode("latin-1"), "latin-1"


# --------------------------------------------------------------------------- html

_BLOCK_TAGS = (
    "p", "div", "br", "li", "ul", "ol", "tr", "td", "th", "table", "h1", "h2", "h3", "h4", "h5", "h6",
    "section", "article", "header", "footer", "blockquote", "pre", "hr", "title", "dt", "dd", "address",
    "form", "fieldset", "nav", "aside", "main", "figure", "figcaption", "option", "tbody", "thead",
)
_DROP_RE = re.compile(r"<(script|style|template)\b.*?</\1\s*>", re.IGNORECASE | re.DOTALL)
_COMMENT_RE = re.compile(r"<!--.*?-->", re.DOTALL)
_ATTRS = r"""(?:(?>"[^"<]*")|(?>'[^'<]*')|[^<>])"""
"""One character of a tag's attribute part: a quoted value is read whole, so a > inside it does not end the
tag (the way a browser reads it); atomic, so a stray quote costs no backtracking."""
_BLOCK_RE = re.compile(r"</?(%s)\b%s*+>" % ("|".join(_BLOCK_TAGS), _ATTRS), re.IGNORECASE)
_TAG_RE = re.compile(r"<%s++>" % _ATTRS)
_ATTR_RE = re.compile(
    r"""\b(href|src|alt|title|content|value|placeholder|data-[\w-]+)\s*=\s*("([^"]*)"|'([^']*)')""",
    re.IGNORECASE,
)
# a plain text file counts as html only with a real opening tag AND a closing tag, so that "a < b" and
# a stray "<p" in prose do not switch on tag stripping
_HTML_OPEN_RE = re.compile(r"<(html|body|p|div|table|span|a|br)(\s[^<>]*)?/?>", re.IGNORECASE)
_HTML_CLOSE_RE = re.compile(r"</(html|body|p|div|table|span|a)\s*>", re.IGNORECASE)


def looks_html(sample: str) -> bool:
    return bool(_HTML_OPEN_RE.search(sample) and _HTML_CLOSE_RE.search(sample))


def strip_html(source: str) -> str:
    """Visible text of an html document. Block tags become line breaks, other tags vanish."""
    s = _DROP_RE.sub(" ", source)
    s = _COMMENT_RE.sub(" ", s)
    s = _BLOCK_RE.sub("\n", s)
    s = _TAG_RE.sub("", s)
    s = html.unescape(s)
    lines = [re.sub(r"[ \t\r\f\v]+", " ", line).strip() for line in s.split("\n")]
    out: list[str] = []
    for line in lines:
        if line:
            out.append(line)
        elif out and out[-1] != "":
            out.append("")
    return "\n".join(out).strip()


_ANY_ATTR_RE = re.compile(r"""[\w:.-]+\s*=\s*("([^"]*)"|'([^']*)'|([^\s"'=<>`]+))""")
_ANY_TAG_RE = re.compile(r"<[A-Za-z][^<>]*>")


def html_hidden_parts(source: str) -> tuple[list[str], list[str]]:
    """What an html page carries that the stripped text does not show: (comments, other). `other` holds every
    attribute value of every tag and the text of scripts and styles."""
    comments = [html.unescape(m.group(0)[4:-3]).strip() for m in _COMMENT_RE.finditer(source)]
    other = [html.unescape(re.sub(r"<[^>]*>", " ", m.group(0))).strip() for m in _DROP_RE.finditer(source)]
    for tag in _ANY_TAG_RE.finditer(_COMMENT_RE.sub(" ", source)):
        for m in _ANY_ATTR_RE.finditer(tag.group(0)):
            v = next((g for g in m.groups()[1:] if g is not None), "")
            v = html.unescape(v).strip()
            if v:
                other.append(v)
    return [c for c in comments if c], [o for o in other if o]


def html_attribute_values(source: str) -> list[str]:
    """Values of href, src, alt, title, content and similar attributes, for detection."""
    values = []
    for m in _ATTR_RE.finditer(source):
        v = m.group(3) if m.group(3) is not None else m.group(4)
        v = html.unescape(v or "").strip()
        # data: URIs are left out, their base64 payload is decoded by the base64 pass over the raw file
        if v and not v.startswith("#") and not v[:5].lower() == "data:":
            values.append(v)
    return values


# --------------------------------------------------------------------------- base64


def _printable(text: str) -> bool:
    return bool(text) and sum(1 for ch in text if ch.isprintable() or ch in "\n\r\t") >= 0.95 * len(text)


def bytes_to_text(raw: bytes) -> str | None:
    """Decoded bytes when they are text: UTF-8, UTF-16 (with a BOM or with its shape) or Latin-1 prose. None
    for binary. Latin-1 needs printable bytes only and mostly letters, so that random bytes stay binary."""
    if not raw:
        return None
    if raw.startswith((b"\xff\xfe", b"\xfe\xff")) or (b"\x00" in raw and utf16_shape(raw)):
        text, _ = decode_bytes(raw)
        return text if _printable(text) else None
    try:
        text = raw.decode("utf-8")
    except UnicodeDecodeError:
        if any(b < 0x20 and b not in (9, 10, 13) or 0x7F <= b < 0xA0 for b in raw):
            return None
        text = raw.decode("latin-1")
        letters = sum(1 for ch in text if ch.isalpha() or ch == " ")
        ascii_ = sum(1 for ch in text if ch.isascii())
        if letters < 0.8 * len(text) or ascii_ < 0.7 * len(text):
            return None
    return text if _printable(text) else None


def binary_strings(raw: bytes) -> list[str]:
    """Printable strings of MIN_STRING or more characters in a binary payload, read as Latin-1 and as
    UTF-16 in both byte orders (what the strings tool would show)."""
    out = [m.group(0) for m in _LATIN_STRING_RE.finditer(raw.decode("latin-1"))]
    for start in (0, 1):
        for enc in ("utf-16-le", "utf-16-be"):
            chunk = raw[start: len(raw) - (len(raw) - start) % 2]
            text = chunk.decode(enc, errors="replace")
            out.extend(m.group(0) for m in re.finditer(r"[^\x00-\x1f\ufffd\ud800-\udfff]{%d,}" % MIN_STRING, text)
                       if any(c.isalpha() for c in m.group(0)) and m.group(0).isprintable())
    return out


def _base64_bytes(block: str) -> bytes | None:
    block = block.strip()
    alphabet = "-_" if ("-" in block or "_" in block) else "+/"
    padded = block + "=" * (-len(block) % 4)
    try:
        if alphabet == "-_":
            raw = base64.b64decode(padded.translate(str.maketrans("-_", "+/")))   # mixed alphabets too
        else:
            raw = base64.b64decode(padded, validate=True)
    except (binascii.Error, ValueError):
        return None
    return raw or None


def _unprefixed(block: str) -> list[str]:
    """The block without a glued prefix: after a dash or an underscore among its first characters (sha256- of an
    SRI value, which also switched the alphabet) and from the offsets 1 to 3 (a short word in front)."""
    starts = sorted({i + 1 for i, ch in enumerate(block[:_PREFIX_CHARS]) if ch in "-_"} | {1, 2, 3})
    return [block[i:] for i in starts if len(block) - i >= MIN_INLINE_BLOCK]


def _decode_block(block: str) -> str | None:
    """Decode one base64 block to text. None when it is not base64 or not text. A block that does not decode
    is tried again without a glued prefix."""
    block = block.strip()
    if len(block) < MIN_INLINE_BLOCK:
        return None
    for candidate in [block, *_unprefixed(block)]:
        raw = _base64_bytes(candidate)
        text = bytes_to_text(raw) if raw else None
        if text is not None:
            return text
    return None


def _decode_hex(block: str) -> str | None:
    """Decode one hex block (an even number of hex digits, not only digits, five bytes or more) to text. None
    when not text. Inline blocks arrive with MIN_INLINE_BLOCK digits at least; a spaced dump may be shorter."""
    if len(block) < 10 or len(block) % 2 or block.isdigit():
        return None
    try:
        raw = bytes.fromhex(block)
    except ValueError:
        return None
    text = bytes_to_text(raw)
    if text is None or not any(ch.isalnum() for ch in text):
        return None
    # letters, digits and spaces make text; a phone number or an IBAN in hex is mostly digits
    if sum(1 for ch in text if ch.isalnum() or ch.isspace()) < 0.8 * len(text):
        return None
    return text


_URL_RE = re.compile(r"(?i)\bhttps?://([A-Za-z0-9.-]+)[^\s<>\"'()\[\]{}]*")


def _docs_urls(line: str) -> list[tuple[int, int]]:
    """(start, end) of every web address in `line` whose host is a public documentation or platform host
    (awb/patterns.py `_allowed_host`: rules/allow-domains.txt and the hosts of T Cloud Public). Its path is words of
    the docs and never an encoded block; its query and fragment, and an address of any other host, are read as
before."""
    if "://" not in line:
        return []
    from awb.patterns import _allowed_host

    out = []
    for m in _URL_RE.finditer(line):
        if _allowed_host(m.group(1)):
            cut = min((i for i in (m.group(0).find("?"), m.group(0).find("#")) if i >= 0), default=len(m.group(0)))
            out.append((m.start(), m.start() + cut))      # the query and the fragment are read as before
    return out


def _base64_candidates(text: str) -> list[tuple[int, int, str, bool]]:
    """(start, end, block, multiline) for every base64-looking stretch of `text`.

    A run of lines that are all base64 (MIME style, each line 24 or more characters, the last one may
    be shorter, a mail quote prefix in front of each line allowed) is one block. Inside other lines, a run of
    16 or more base64 characters is a block.
    """
    out: list[tuple[int, int, str, bool]] = []
    run: list[str] = []
    run_start = run_end = 0
    pos = 0

    def close() -> None:
        if run:
            out.append((run_start, run_end, "".join(run), len(run) > 1))
            run.clear()

    for line in text.splitlines(keepends=True):
        body = line.rstrip("\r\n")
        stripped = _QUOTE_PREFIX_RE.sub("", body).strip()
        lead = body.find(stripped) if stripped else 0
        # a line of 0x bytes glued together is a hex dump, not a base64 line
        is_b64 = bool(stripped) and bool(_BASE64_LINE_RE.match(stripped)) and not _HEX_DUMP_RE.fullmatch(stripped)
        if run and run[-1].endswith("="):
            close()
        if is_b64 and len(stripped) >= MIN_LINE_BLOCK:
            if not run:
                run_start = pos + lead
            run.append(stripped)
            run_end = pos + lead + len(stripped)
        elif is_b64 and run and len(stripped) <= len(run[0]):
            # the shorter last line of a MIME block
            run.append(stripped)
            run_end = pos + lead + len(stripped)
            close()
        else:
            close()
            docs = _docs_urls(body)
            for m in _BASE64_INLINE_RE.finditer(body):
                if any(a < m.end() and m.start() < b for a, b in docs):
                    continue        # a web address of a known docs host stays whole (ask 2026-12-10-8)
                out.append((pos + m.start(), pos + m.end(), m.group(0), False))
            for m in _HEX_DUMP_RE.finditer(body):
                out.append((pos + m.start(), pos + m.end(), _HEX_NOISE_RE.sub("", m.group(0)), False))
        pos += len(line)
    close()
    return sorted(out)


def _decoded_blocks(text: str, kinds: tuple[str, ...] = ("base64",), more: list | None = None):
    """Yield (start, end, decoded text or None, multiline, kind, block) per candidate, None for a binary
    block; `block` is the encoded text with line breaks and quote prefixes taken out.

    A hex string is decoded as hex when "hex" is in `kinds`; a 0x or \\x prefix in front of it is not part of
    it. A hex block that decodes to binary (an embedded object written as hex) is yielded as binary, so that
    its printable strings reach detection. Stops after MAX_BASE64_BLOCKS blocks or MAX_BASE64_DECODED
    characters of decoded text and then appends to `more`, when given, so that the caller knows the text was
    not read in full. A block with the shape of an id (`is_id`) that decodes to binary does not count.
    """
    count = 0
    total = 0
    for start, end, block, multiline in _base64_candidates(text):
        if count >= MAX_BASE64_BLOCKS or total >= MAX_BASE64_DECODED:
            if more is not None:
                more.append(True)
            break
        if block[:2].lower() == "0x" and _HEX_RE.fullmatch(block[2:]):
            start, block = start + 2, block[2:]
        elif block[:1] in "xX" and _HEX_RE.fullmatch(block[1:]):
            start, block = start + 1, block[1:]
        if _HEX_RE.fullmatch(block):
            if "hex" not in kinds or len(block) % 2 or block.isdigit():
                continue
            result = _decode_hex(block)
            if result is not None or not is_id(block):
                count += 1
            if result is not None:
                total += len(result)
            yield start, end, result, multiline, "hex", block
            continue
        result = _decode_block(block)
        if result is None:
            # count as binary only what really has the shape of base64: the alphabet and a decodable length
            # once the padding is completed (a pasted block may have lost a pad character)
            if re.search(r"[0-9+/_-]", block) and _base64_bytes(block) is not None:
                if not is_id(block):
                    count += 1
                yield start, end, None, multiline, "base64", block
            continue
        count += 1
        total += len(result)
        yield start, end, result, multiline, "base64", block


def find_base64_blocks(text: str) -> tuple[list[str], int]:
    """Decoded texts of the base64 blocks in `text` and the count of blocks that were binary."""
    decoded: list[str] = []
    binary = 0
    for _, _, result, _, kind, _ in _decoded_blocks(text, ("base64", "hex")):
        if kind != "base64":
            continue
        if result is None:
            binary += 1
        else:
            decoded.append(result)
    return decoded, binary


def find_hex_blocks(text: str) -> list[str]:
    """Decoded texts of the hex blocks in `text` that give text, also of a spaced hex dump."""
    return [r for _, _, r, _, kind, _ in _decoded_blocks(text, ("base64", "hex")) if kind == "hex" and r]


def encoded_blocks(text: str, depth: int = 3, more: list | None = None) -> list[tuple[int, str]]:
    """(offset of the block in `text`, what detection must see behind it) for every base64 and hex block:
    the decoded text, the printable strings of a block that decodes to binary and the same again inside what
    was decoded (a block inside a block, at the offset of the outer block), up to `depth` levels. `more` gets
    an entry when a limit left blocks undecoded (see `_decoded_blocks`)."""
    out: list[tuple[int, str]] = []
    for start, end, result, _, kind, block in _decoded_blocks(text, ("base64", "hex"), more):
        if result is None:
            if is_id(block):
                continue        # an id that decodes to binary hides no text (T7)
            try:
                raw = bytes.fromhex(block) if kind == "hex" else _base64_bytes(block)
            except ValueError:
                raw = None
            if raw:
                from awb.extract.media import carried_strings

                strings, _ = carried_strings(raw)       # a picture by its metadata blocks only (B-122)
                if strings:
                    out.append((start, "\n".join(strings)))
            continue
        out.append((start, result))
        if depth > 1:
            out.extend((start, inner) for _, inner in encoded_blocks(result, depth - 1, more))
    return out


def encoded_texts(text: str, depth: int = 3, more: list | None = None) -> list[str]:
    """Everything detection must see behind encodings in `text` (see `encoded_blocks`), texts only."""
    return [decoded for _, decoded in encoded_blocks(text, depth, more)]


BINARY_PLACEHOLDER = "[base64 binary block, %d bytes, not copied]"
MIN_BINARY_PLACEHOLDER = 96
"""Decoded bytes from which an inline base64 block that decodes to binary is not copied (a MIME style block of two
lines or more always is): an embedded picture or font carries random printable strings that the final check read as
unknown words (2026-12-08, six files of tcp-7c7b). A shorter run (a key, a hash, a token) stays as it is."""


def _binary_placeholder(multiline: bool, kind: str, block: str) -> str | None:
    """The placeholder of a binary base64 block that is not copied, None for a block that stays."""
    if kind != "base64" or is_id(block):
        return None
    raw = _base64_bytes(block)
    if not raw or (not multiline and len(raw) < MIN_BINARY_PLACEHOLDER):
        return None
    return BINARY_PLACEHOLDER % len(raw)


def expand_encoded(text: str, placeholders: bool = True, keep=None) -> tuple[str, int, int]:
    """`text` with every base64 or hex block that decodes to text replaced by the decoded text and every larger
    base64 block that decodes to binary replaced by a placeholder (`BINARY_PLACEHOLDER`); the numbers of both.

    The output must never carry an encoded name that detection cannot see, so the decoded text takes the place of
    the block and is sanitised like any other text. The sanitiser of the intake (awb/intake/engine.py) runs it on
    every text it writes, so a binary block never reaches the copy; the printable strings of it still reach
    detection through `encoded_texts` of the source. `keep(decoded)`, when given, keeps a block that decodes to text
    as written when it says so (a data literal of code whose decoded text holds nothing to wipe)."""
    pieces: list[str] = []
    last = 0
    n = 0
    binary = 0
    for start, end, result, multiline, kind, block in _decoded_blocks(text, ("base64", "hex")):
        if result is None:
            replacement = _binary_placeholder(multiline, kind, block) if placeholders else None
            if replacement is None:
                continue
            binary += 1
        else:
            if keep is not None and keep(result):
                continue
            n += 1
            if multiline:
                replacement = "[decoded %s block %d]\n%s\n[end of block %d]" % (kind, n, result.strip("\n"), n)
            else:
                replacement = "[decoded %s: %s]" % (kind, re.sub(r"\s+", " ", result).strip())
        pieces.append(text[last:start])
        pieces.append(replacement)
        last = end
    if not n and not binary:
        return text, 0, 0
    pieces.append(text[last:])
    return "".join(pieces), n, binary


def expand_base64_blocks(text: str) -> tuple[str, int]:
    """`text` with every base64 or hex block that decodes to text replaced by the decoded text (`expand_encoded`
    without placeholders: a binary block stays for the reader); the new text and the number of blocks replaced."""
    out, n, _ = expand_encoded(text, placeholders=False)
    return out, n


# --------------------------------------------------------------------------- csv


def csv_to_markdown(source: str) -> str | None:
    """Render csv text as a Markdown table. None when it does not parse as a table."""
    sample = source[:8192]
    try:
        dialect: type[csv.Dialect] | csv.Dialect = csv.Sniffer().sniff(sample, delimiters=",;\t|")
        delimiter = dialect.delimiter
    except csv.Error:
        dialect = csv.excel
        delimiter = ";" if sample.count(";") > sample.count(",") else ","
    try:
        rows = list(csv.reader(io.StringIO(source), dialect, delimiter=delimiter))
    except csv.Error:
        return None
    rows = [r for r in rows if any(c.strip() for c in r)]
    if not rows:
        return None
    width = max(len(r) for r in rows)
    if width < 2:
        return None
    lines = []
    for i, row in enumerate(rows):
        cells = [_md_cell(c) for c in row] + [""] * (width - len(row))
        lines.append("| " + " | ".join(cells) + " |")
        if i == 0:
            lines.append("|" + " --- |" * width)
    return "\n".join(lines)


def _md_cell(value: str) -> str:
    return value.replace("\r", " ").replace("\n", " ").replace("|", "\\|").strip()


# --------------------------------------------------------------------------- entry point


_CALENDAR_RE = re.compile(r"^\s*BEGIN:(?:VCALENDAR|VEVENT|VTODO|VJOURNAL|VFREEBUSY)\b", re.IGNORECASE | re.MULTILINE)
_FOLD_RE = re.compile(r"\n[ \t]")


def is_calendar(text: str, name: str = "") -> bool:
    """A calendar file or part (RFC 5545): the .ics or .ifb suffix or a BEGIN line of a calendar component."""
    return name.lower().endswith((".ics", ".ifb", ".vcs")) or bool(_CALENDAR_RE.search(text[:4096]))


def unfold_calendar(text: str) -> str:
    """The content lines of a calendar unfolded (RFC 5545 section 3.1): a line break followed by one space or tab
    continues the line before it, so a name split by the fold reads whole again. Line breaks are newlines here."""
    return _FOLD_RE.sub("", text)


CODE_PROFILES = {
    ".ps1": "ps", ".psm1": "ps", ".psd1": "ps", ".sh": "sh", ".py": "py", ".bat": "bat", ".cmd": "bat",
    ".tf": "tf", ".tfvars": "tf", ".hcl": "tf", ".yaml": "yaml", ".yml": "yaml", ".json": "json", ".sql": "sql",
}
"""The file types the intake keeps whole: the profile of the scanner below by suffix. Names, secrets and addresses are
looked for in the string literals and comments of such a file only; the rest of the file arrives as it is."""
_HEREDOC_RE = re.compile(r"<<(-?)[ \t]*([\"']?)([A-Za-z_]\w*)\2")
_YAML_KEY_RE = re.compile(r"[ \t]*(?:-[ \t]+)*[\w.$@/-]+:(?=\s|$)")
_BAT_LINE_RE = re.compile(r"[ \t]*@?(?:(rem)(?=\s|$)|(echo)\b|(set)\b[^=\n]*=)|[ \t]*::", re.IGNORECASE)
# per profile: line comment starters, block comments, quote characters with (escape character, doubled quote)
_SCAN = {
    "ps": (("#",), (("<#", "#>"),), {"'": ("", True), '"': ("`", True)}),
    "sh": (("#",), (), {"'": ("", False), '"': ("\\", False)}),
    "py": (("#",), (), {"'": ("\\", False), '"': ("\\", False)}),
    "tf": (("#", "//"), (("/*", "*/"),), {'"': ("\\", False)}),
    "json": ((), (), {'"': ("\\", False)}),
    "sql": (("--",), (("/*", "*/"),), {"'": ("sql", True), '"': ("", True)}),
}
_OUTSIDE_ESCAPE = {"sh": "\\", "ps": "`"}
"""The escape character of a shell outside a string: the character after it is no quote (echo \\"start\\", `"),
so it never opens a literal that would flip literal and code for the rest of the file (C-01)."""


def _odd_quotes_after(text: str, j: int, q: str) -> bool:
    """An odd number of `q` from text[j] to the end of its line."""
    end = text.find("\n", j)
    return text.count(q, j, len(text) if end < 0 else end) % 2 == 1


def _quote_end(text: str, i: int, escape: str, doubled: bool) -> int:
    """The index after the quoted string that opens at text[i]; the end of the text for one that never closes."""
    q, n, j = text[i], len(text), i + 1
    while j < n:
        ch = text[j]
        if escape == "sql":
            # MySQL writes \' inside a string (C-01), T-SQL has no backslash escape ('C:\' ends its string):
            # \' is an escape only when an odd number of quotes follows it up to the line end, so the string still
            # closes there ('it\'s ok', 'x' has three; 'C:\' AND k = 'x' has two, 'D:\Backup\' + @n none: R-2)
            if ch == "\\" and text[j + 1:j + 2] == q and _odd_quotes_after(text, j + 2, q):
                j += 2
                continue
        elif escape and ch == escape and j + 1 < n:
            j += 2
            continue
        if ch == q:
            if doubled and text[j + 1:j + 2] == q:
                j += 2
                continue
            return j + 1
        j += 1
    return n


def _line_end(text: str, i: int) -> int:
    j = text.find("\n", i)
    return len(text) if j < 0 else j


def _scan_literals(text: str, profile: str) -> list[tuple[int, int]]:
    """The (start, end) of every string literal, comment and here-document of `text`, in order."""
    lines, blocks, quotes = _SCAN[profile]
    n = len(text)
    spans: list[tuple[int, int]] = []
    i = 0
    escape = _OUTSIDE_ESCAPE.get(profile)
    while i < n:
        ch = text[i]
        end = 0
        if ch == escape:
            i += 2
            continue
        block = next((b for b in blocks if text.startswith(b[0], i)), None)
        if block:
            j = text.find(block[1], i + len(block[0]))
            end = n if j < 0 else j + len(block[1])
        elif profile == "ps" and ch == "@" and text[i + 1:i + 2] in ('"', "'") \
                and re.match(r"[ \t]*\r?\n", text[i + 2:i + 40]):
            j = text.find("\n" + text[i + 1] + "@", i + 2)
            end = n if j < 0 else j + 3
        elif profile == "py" and text.startswith(("'''", '"""'), i):
            j = text.find(text[i:i + 3], i + 3)
            end = n if j < 0 else j + 3
        elif profile in ("sh", "tf") and text.startswith("<<", i) and text[i + 2:i + 3] != "<" \
                and _HEREDOC_RE.match(text, i):
            m = _HEREDOC_RE.match(text, i)
            start = _line_end(text, m.end()) + 1
            pattern = r"^[ \t]*%s[ \t]*\r?$" if m.group(1) else r"^%s\r?$"
            hit = re.compile(pattern % re.escape(m.group(3)), re.M).search(text, start)
            if start < n:
                spans.append((start, hit.start() if hit else n))
            i = hit.end() if hit else n
            continue
        elif ch in quotes:
            end = _quote_end(text, i, *quotes[ch])
        elif any(text.startswith(tok, i) for tok in lines) and (profile != "sh" or i == 0 or text[i - 1] in " \t\n;(&|"):
            end = _line_end(text, i)
        if end:
            spans.append((i, end))
            i = end
        else:
            i += 1
    return spans


def _line_literals(text: str, profile: str) -> list[tuple[int, int]]:
    """The literal parts of a file read line by line: the values of a yaml file, the comments and echoed text of a
    batch file."""
    spans: list[tuple[int, int]] = []
    pos = 0
    for line in text.splitlines(keepends=True):
        body = line.rstrip("\r\n")
        start = len(body)
        if profile == "yaml":
            m = _YAML_KEY_RE.match(body)
            start = m.end() if m else re.match(r"[ \t]*(?:-[ \t]+)*", body).end()
            if body.strip() in ("---", "..."):
                start = len(body)
        else:
            m = _BAT_LINE_RE.match(body)
            if m and not (m.group(2) or m.group(3)):
                start = 0
            elif m:
                start = m.end()
            else:
                spans.extend((pos + q.start(), pos + q.end()) for q in re.finditer(r'"[^"]*"', body))
        if start < len(body):
            spans.append((pos + start, pos + len(body)))
        pos += len(line)
    return spans


def code_segments(text: str, profile: str) -> list[tuple[int, int, bool]]:
    """`text` cut into (start, end, literal) pieces that cover it: a string literal or a comment is a literal piece,
    the rest is code."""
    spans = _line_literals(text, profile) if profile in ("yaml", "bat") else _scan_literals(text, profile)
    out: list[tuple[int, int, bool]] = []
    last = 0
    for a, b in spans:
        if a > last:
            out.append((last, a, False))
        out.append((a, b, True))
        last = b
    if last < len(text):
        out.append((last, len(text), False))
    return out


_COMMENT_STARTS = ("#", "//", "--", "/*", "<#", "::", "rem ", "REM ")
_TRIPLE = ("'" * 3, '"' * 3)
_SQL_START_RE = re.compile(r"(?is)\A[\s(]*(?:select|insert|update|delete|create|alter|drop|with|merge|exec|execute|"
                           r"grant|revoke|truncate|backup|restore|dbcc|declare|use|set)\b")
_SQL_SECOND_RE = re.compile(r"(?i)(?<![\w-])(?:from|into|set|table|where|values|database|index|view|procedure|"
                            r"function|trigger|schema|join|select|union)(?![\w-])")
"""A statement is SQL only with a second keyword after its first word (G7): "Update for Herr NAME" is a sentence."""
_SQL_MARK_RE = re.compile(r"@@?\w|;\s*\Z|\w\(|\[\w+\]|=\s*[\w'@?:%$]|\b[A-Z]{2,}_[A-Z_]+\b")
"""What a short statement without a second keyword still shows (USE [db]; EXEC dbo.sp_x @p = 1; SET NOCOUNT_ON)."""
_SQL_VALUE_RE = re.compile(r"'(?:[^'\n]|'')+'|\"[^\"\n]+\"")
"""A quoted value inside a SQL statement: text for a person, the statement around it is data (G7)."""
_REGEX_SHAPE_RE = re.compile(r"\(\?P?<|\\[dswbDSWB]|\[\^|\(\?:")
_PLACEHOLDER_RE = re.compile(r"\$\{[^{}\n]*\}?|%\(\w+\)[sd]")
"""A placeholder of a template (${name}, %(name)s) is a piece of code inside a literal: it cuts the literal and does
not make data of the sentence around it (G7)."""
_PROSE_WORDS_RE = re.compile(r"[^\W\d_][\w'’.-]*(?:[ \t]+[^\W\d_][\w'’.-]*)+")
_IDENT_PIECE_RE = re.compile(r"(?<![\w-])(?:--[A-Za-z][\w-]*|[A-Za-z]\w*_\w+|\w+_[A-Za-z]\w*|"
                             r"[A-Za-z_]\w*(?:\.[A-Za-z_]\w*)+(?=\())(?![\w-])")
_FSTRING_PREFIX_RE = re.compile(r"(?i)(?<![\w])[rbu]?f[rb]?$")


def _fstring_fields(piece: str) -> list[tuple[int, int]]:
    """The replacement fields of an f-string ({r.name}, {KEY_DATE:%Y}): (start, end) inside `piece`, braces included;
    a doubled brace is text."""
    out, i, n = [], 0, len(piece)
    while i < n:
        if piece.startswith("{{", i) or piece.startswith("}}", i):
            i += 2
            continue
        if piece[i] == "{":
            depth, j = 1, i + 1
            while j < n and depth:
                depth += {"{": 1, "}": -1}.get(piece[j], 0)
                j += 1
            out.append((i, j))
            i = j
            continue
        i += 1
    return out


def _sql_statement(content: str) -> bool:
    """A SQL statement: one of its opening words and then a second keyword (FROM, INTO, SET, TABLE, WHERE, VALUES
    and the like) or, for the short ones (USE, EXEC, DECLARE, SET, DBCC), a mark only a statement carries."""
    m = _SQL_START_RE.match(content)
    if not m:
        return False
    rest = content[m.end():]
    if _SQL_SECOND_RE.search(rest) or _SQL_MARK_RE.search(rest):
        return True
    # one word after it (USE master) or all of it in capitals (SET NOCOUNT ON, DBCC CHECKDB): a statement
    return not _PROSE_WORDS_RE.search(rest.strip()) or not any(c.islower() for c in content)


def _reads_as_prose(content: str) -> bool:
    """A string literal that reads like text for a person: two words or more side by side, no SQL statement and no
    regular expression. A placeholder (${name}, %(name)s) does not count: the words around it are read."""
    return bool(_PROSE_WORDS_RE.search(_PLACEHOLDER_RE.sub("\x00", content))) and not _sql_statement(content) \
        and not _REGEX_SHAPE_RE.search(content)


def _sql_values(piece: str, quoted: bool) -> list[tuple[int, int]]:
    """The quoted values of a SQL statement in `piece` ((start, end) inside it, without their quotes); `quoted`: the
    piece is a string literal with its own quotes, which are no value."""
    inner = piece.strip()
    if quoted and len(inner) >= 2:
        lead = len(piece) - len(piece.lstrip()) + 1
        body, shift = inner[1:-1], lead
    else:
        body, shift = piece, 0
    if not _sql_statement(body):
        return []
    return [(shift + m.start() + 1, shift + m.end() - 1) for m in _SQL_VALUE_RE.finditer(body)
            if any(c.isalpha() for c in m.group(0))]


def _cut(a: int, b: int, cuts: list[tuple[int, int, str]], rest: str) -> list[tuple[int, int, str]]:
    """The piece a..b as (start, end, kind) pieces: the `cuts` (positions inside the piece) with their kinds and
    `rest` between them."""
    out, pos = [], 0
    for x, y, k in sorted(cuts):
        if x > pos:
            out.append((a + pos, a + x, rest))
        out.append((a + x, a + y, k))
        pos = y
    if a + pos < b:
        out.append((a + pos, b, rest))
    return out


def literal_pieces(text: str, profile: str) -> list[tuple[int, int, str]]:
    """`text` cut into (start, end, kind) pieces that cover it (ask 2026-11-27-tcp-7c7b, over-scrub of code): "code"
    is the code between the literals, "prose" a comment, a docstring, a here-document or a string literal that reads
    like text (`_reads_as_prose`), "data" every other literal: a key, an identifier, a column list, a SQL statement, a
    regular expression, a property name. Inside a prose literal an identifier piece (a_b, --css-name, obj.call() )
    is data and the fields of an f-string ({r.name}) and the placeholders of a template (${name}, %(name)s) are
    code. Inside a SQL statement a quoted value is prose (G7). Names are guessed in prose only; data gets the
    registered forms, the structured data and the learned forms that stand as a capitalised word of their own.
    The pieces of the last texts are remembered (B-141): the readers of one code copy (the extraction, the wipe and
    its secret guard, the secret lines, the safe tokens, the views of the final check) get them computed once."""
    return list(_literal_pieces(text, profile))


@functools.lru_cache(maxsize=16)
def _literal_pieces(text: str, profile: str) -> tuple[tuple[int, int, str], ...]:
    out: list[tuple[int, int, str]] = []
    for a, b, literal in code_segments(text, profile):
        if not literal:
            out.append((a, b, "code"))
            continue
        piece = text[a:b]
        head = piece.lstrip()
        quoted = head[:1] in ("'", '"', "`") and not head.startswith(_TRIPLE)
        if profile == "json":
            after = text[b:b + 40].lstrip(" \t")
            key = after.startswith(":")
            kind = "data" if key or not _reads_as_prose(piece[1:-1]) else "prose"
            if kind == "prose":
                out += _cut(a, b, [(m.start(), m.end(), "code") for m in _PLACEHOLDER_RE.finditer(piece)], "prose")
            else:
                out += _cut(a, b, [] if key else [(x, y, "prose") for x, y in _sql_values(piece, True)], "data")
            continue
        if not quoted:
            if head.startswith(_COMMENT_STARTS) or head.startswith(_TRIPLE) or profile not in ("yaml", "bat"):
                kind = "prose"     # a comment, a docstring, a here-document
            else:
                kind = "prose" if _reads_as_prose(piece) else "data"   # a yaml value, an echoed line
        else:
            kind = "prose" if _reads_as_prose(piece[1:-1]) else "data"
        cuts: list[tuple[int, int, str]] = []
        if profile == "py" and quoted and _FSTRING_PREFIX_RE.search(text[max(0, a - 3):a]):
            # the fields of an f-string are code in a data literal too: open({str(path)!r}, 'w') is no value to wipe
            # (tcp-7c7b 2026-12-09, an expression became a token and the test no longer parsed)
            cuts += [(x, y, "code") for x, y in _fstring_fields(piece)]
        if kind == "data":
            cuts += [(x, y, "prose") for x, y in _sql_values(piece, quoted)
                     if not any(p < y and x < q for p, q, _ in cuts)]
            out += _cut(a, b, cuts, "data")
            continue
        cuts += [(m.start(), m.end(), "code") for m in _PLACEHOLDER_RE.finditer(piece)
                 if not any(x < m.end() and m.start() < y for x, y, _ in cuts)]
        cuts += [(m.start(), m.end(), "data") for m in _IDENT_PIECE_RE.finditer(piece)
                 if not any(x < m.end() and m.start() < y for x, y, _ in cuts)]
        out += _cut(a, b, cuts, "prose")
    return tuple(out)


_WORD_RE = re.compile(r"\S+")


def encoded_word(word: str) -> bool:
    """Whether a word of the code is a base64 or hex run that decodes to text: detection reads that one."""
    return len(word) >= 16 and any(r is not None for _, _, r, *_ in _decoded_blocks(word, ("base64", "hex")))


def mask_code(text: str, profile: str, prose: bool = False, pieces=None) -> str:
    """`text` as the checks read a code file: string literals and comments as they are, the words of the code
    blanked (same length, line breaks kept), an encoded run of the code kept so that it is still decoded. With
    `prose` the data literals are blanked too (`literal_pieces`): the text detection learns from and the candidate
    rules read. `pieces`: the literal pieces of `text` when the caller has them."""
    out = []
    for a, b, kind in literal_pieces(text, profile) if pieces is None else pieces:
        piece = text[a:b]
        keep = kind == "prose" or (kind == "data" and not prose)
        out.append(piece if keep else _WORD_RE.sub(
            lambda m: m.group(0) if encoded_word(m.group(0)) else " " * len(m.group(0)), piece))
    return "".join(out)


def data_literals(text: str, profile: str, pieces=None) -> str:
    """The data literals of a code file alone, everything else blanked (same length, line breaks kept): what the
    final check reads to count the guessed names the wipe left in data (G7). `pieces` as in `mask_code`."""
    return "".join(text[a:b] if kind == "data" else _WORD_RE.sub(lambda m: " " * len(m.group(0)), text[a:b])
                   for a, b, kind in (literal_pieces(text, profile) if pieces is None else pieces))


def _source_suffix(path: Path) -> bool:
    """A file of source code by its suffix (awb.extract.SOURCE_SUFFIXES): its text is never read as html."""
    from awb.extract import SOURCE_SUFFIXES

    return path.suffix.lower() in SOURCE_SUFFIXES


_READ_VIEWS = contextvars.ContextVar("read_views", default=True)


@contextmanager
def without_detect_views():
    """Read text files without the views only detection reads: the masked prose of a code file and the encoded blocks
    of the raw file in `detect_text` and `scan_text`. The trusted fast path of the intake runs no detection
    (awb/intake/fastpath.py); the text of the copy is the same."""
    token = _READ_VIEWS.set(False)
    try:
        yield
    finally:
        _READ_VIEWS.reset(token)


def extract_text(path: Path, kind: str = "text") -> Extraction:
    """Read a text-like file. `kind` is one of text, html, csv, json."""
    path = Path(path)
    ex = Extraction(path, kind, "ok")
    data = path.read_bytes()
    raw, encoding = decode_bytes(data)
    profile = CODE_PROFILES.get(path.suffix.lower(), "") if kind in ("text", "json") else ""
    if not profile:
        raw = raw.replace("\r\n", "\n").replace("\r", "\n")
    if kind == "text" and not profile and is_calendar(raw, path.name):
        raw = unfold_calendar(raw)
    ex.meta["encoding"] = encoding
    detect_extra: list[str] = []

    scan_extra: list[str] = []
    if kind in ("html", "svg") or (kind == "text" and not profile and not _source_suffix(path)
                                   and looks_html(raw[:4096])):
        ex.kind = kind if kind == "svg" else "html"
        ex.text = strip_html(raw)
        detect_extra.extend(html_attribute_values(raw))
        comments, hidden = html_hidden_parts(raw)
        if comments:
            detect_extra.append("html comments:\n" + "\n".join(comments))
            ex.notes.append("%d html comment(s) dropped from the output" % len(comments))
        scan_extra.extend(hidden)
        title = re.search(r"<title[^>]*>(.*?)</title>", raw, re.IGNORECASE | re.DOTALL)
        if title:
            ex.meta["title"] = html.unescape(title.group(1)).strip()
        for m in re.finditer(r"<meta\b[^>]*>", raw, re.IGNORECASE):
            tag = m.group(0)
            name = re.search(r"""\bname\s*=\s*["']([^"']+)["']""", tag, re.IGNORECASE)
            content = re.search(r"""\bcontent\s*=\s*["']([^"']*)["']""", tag, re.IGNORECASE)
            if name and content and name.group(1).lower() in ("author", "description", "keywords", "generator"):
                ex.meta[name.group(1).lower()] = html.unescape(content.group(1)).strip()
    elif kind == "csv":
        table = csv_to_markdown(raw)
        ex.text = table if table is not None else raw
        if table is None:
            ex.notes.append("csv did not parse as a table, kept as text")
    else:
        ex.text = raw
    ex.code = profile

    # detection sees every decoded block of the raw file (also those inside html attributes); the
    # output text carries the decoded text in place of the block, so nothing encoded slips through
    views = _READ_VIEWS.get()
    decoded, binary = find_base64_blocks(raw) if views else ([], 0)
    hexed = find_hex_blocks(raw) if views else []
    ex.text, expanded = (ex.text, 0) if profile else expand_base64_blocks(ex.text)
    if decoded:
        ex.meta["base64_decoded"] = len(decoded)
        ex.notes.append("%d base64 block(s) decoded into detect text" % len(decoded))
    if hexed:
        ex.notes.append("%d hex block(s) decoded into detect text" % len(hexed))
    if expanded:
        ex.notes.append("%d base64 block(s) replaced by their decoded text in the output" % expanded)
    if binary:
        ex.notes.append("%d base64 block(s) decode to binary, not expanded" % binary)
    if kind == "svg":
        ex.notes.append("svg picture, its text nodes are the output, the picture is held on the vault side")

    parts = [mask_code(ex.text, profile, prose=True) if profile and views else ex.text]
    parts.extend(detect_extra)
    for key in ("title", "author", "description", "keywords"):
        if ex.meta.get(key):
            parts.append("%s: %s" % (key, ex.meta[key]))
    for block in decoded:
        parts.append("[decoded base64]\n" + block)
    for block in hexed:
        parts.append("[decoded hex]\n" + block)
    ex.detect_text = "\n".join(p for p in parts if p)
    if views:
        scan_extra.extend(t for t in encoded_texts(raw) if t not in decoded and t not in hexed)
    ex.scan_text = "\n".join(scan_extra)
    if not ex.text.strip() and not decoded:
        ex.state = "unreadable"
        ex.notes.append("no extractable text")
    return ex
