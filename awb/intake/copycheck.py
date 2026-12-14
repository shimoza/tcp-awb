"""The property checks of a wiped copy: the rules every copy keeps, whatever rule of the wipe touched it.

Each defect a project session reported on a copy was one case of a rule that had no check of its own (the asks of
2026-11-27 to 2026-11-30). The rules, and what `faults` reports when a copy breaks one:

1. A code file still parses after the wipe. A Python copy must pass `ast.parse` whenever the original did, a JSON
   copy `json.loads` (tcp-7c7b: a regex call, a password read and the start of a variable name replaced; HTML in a
   string read as a page).
2. A code file keeps its lines and their indentation. For the kinds no parser of the standard library reads (shell,
   PowerShell, batch, Terraform, YAML, SQL) the number of lines and the white space before each line stay.
3. Every token is written once and whole: no code coded a second time (BIC-BIC-...), no token inside a token, no
   token twice in a row for one value (tcp-s5i3).
4. No registered form and no plain form of the owner's blocklist stands in a heading (`heading_hits`): a Markdown
   heading, an underlined title, a bold line or a lone short line between blank lines. It is read more widely than
   the wipe reads a body: the letters and digits of the line, folded and joined, and a form found wherever a word
   of the line starts with it, in capitals, glued to a product word, a hyphen or a digit, spread out (dev ask of
   2026-11-29: a company name stayed in the headings of five copies of one import). This one is a check of names:
   the final check withholds the copy (class `heading`), so a miss shows as withheld in a dry run, never silently.
   `heading_tokens` counts the names the wipe took out of the headings of a copy, the class `heading` of the dry
   run.

Rules 1 to 3 are faults. A fault is a sentence for the notes of the copy and of both intake reports. It carries the
kind of the fault, a count and a line number, never a value. The copy is still written: the note says that it must
not be run or parsed as it is, and the dev ask it belongs in. The other checks of names (the final check of
awb/intake.py) are not here: they delete a copy, these describe one; rule 4 is the one the final check calls here.
"""
from __future__ import annotations

import ast
import json
import re
import unicodedata

from awb import codes
from awb import jsonlimit

PREFIX = "copy check: "
MAX_PARSE = 4_000_000
"""A source text longer than this is not parsed (the parser's memory is the intake's)."""

LAYOUT_PROFILES = frozenset(("sh", "ps", "bat", "tf", "yaml", "sql"))
"""The code kinds checked by their lines alone."""

_TWICE_CODE_RE = re.compile(r"(?<![\w-])([A-Z]{2,6})-\1-(?=[A-Z2-7]{4}(?![\w]))")
_NESTED_TOKEN_RE = re.compile(r"\[[a-z ]{0,20}\[(?:person|company|place|name|secret|withheld|owner)\b")
_TWICE_TOKEN_RE = re.compile(r"(\[(?:person|company|place|name) \d+\]|\[owner\])[ \t]+\1")


def _python_error(text: str) -> int | None:
    """None when `text` parses as Python, else the line the parser stopped at (0 when it gave none)."""
    try:
        ast.parse(text)
    except SyntaxError as err:
        return err.lineno or 0
    except (ValueError, RecursionError, MemoryError):
        return 0
    return None


def _json_error(text: str) -> int | None:
    try:
        jsonlimit.loads(text)
    except json.JSONDecodeError as err:
        return err.lineno
    except (ValueError, RecursionError, MemoryError):
        return 0
    return None


_PARSERS = {"py": ("Python", _python_error), "json": ("JSON", _json_error)}


def parse_fault(profile: str, original: str, copy: str) -> str | None:
    """Rule 1: the copy of a file that parsed no longer parses."""
    if profile not in _PARSERS or max(len(original), len(copy)) > MAX_PARSE:
        return None
    name, error = _PARSERS[profile]
    if error(original) is not None:
        return None   # the original was no valid file of its kind: nothing to keep
    line = error(copy)
    if line is None:
        return None
    return "%sthe original parses as %s, this copy does not (line %d): do not run it, report it with awb dev ask" % (
        PREFIX, name, line)


def _indent(line: str) -> str:
    return line[:len(line) - len(line.lstrip(" \t"))]


def layout_fault(profile: str, original: str, copy: str) -> str | None:
    """Rule 2: the copy of a code file lost or gained lines, or the white space before a line changed."""
    if profile not in LAYOUT_PROFILES:
        return None
    before = original.replace("\r\n", "\n").strip("\n").split("\n")
    after = copy.replace("\r\n", "\n").strip("\n").split("\n")
    if len(before) != len(after):
        return "%sthe code has %d lines, this copy %d: its layout changed, do not run it" % (
            PREFIX, len(before), len(after))
    moved = sum(1 for x, y in zip(before, after) if _indent(x) != _indent(y) and y.strip())
    if moved:
        return "%sthe indentation of %d line(s) of the code changed in this copy" % (PREFIX, moved)
    return None


def token_faults(copy: str) -> list[str]:
    """Rule 3: a code coded twice, a token inside a token, one token twice in a row."""
    out = []
    twice = [m for m in _TWICE_CODE_RE.finditer(copy)
             if codes.PLACEHOLDER_RE.match(copy, m.start() + len(m.group(1)) + 1)]
    if twice:
        out.append("%s%d code(s) coded a second time (a code inside a code)" % (PREFIX, len(twice)))
    nested = len(_NESTED_TOKEN_RE.findall(copy))
    if nested:
        out.append("%s%d token(s) inside another token" % (PREFIX, nested))
    doubled = len(_TWICE_TOKEN_RE.findall(copy))
    if doubled:
        out.append("%s%d token(s) written twice in a row for one value" % (PREFIX, doubled))
    return out


def faults(profile: str, original: str, copy: str) -> list[str]:
    """Every fault of one copy (`copy`, the body as it is written) against the text the reader gave (`original`),
    for the code kind `profile` ("" for prose): sentences without a value."""
    out = [f for f in (parse_fault(profile, original, copy), layout_fault(profile, original, copy)) if f]
    return out + token_faults(copy)


# --------------------------------------------------------------------------- 4: names in headings

HEADING_MIN = 4
"""A form of fewer letters and digits is no part of the heading check (an acronym of three letters is a syllable);
one of exactly this many must also end a word of the heading."""

_HEAD_RE = re.compile(r"(?m)^[ \t]{0,3}(?:#{1,6}[ \t]+(?P<h>[^\n]+?)[ \t#]*$"
                      r"|[*_]{2}(?P<b>[^*_\n]{2,120})[*_]{2}[ \t]*:?[ \t]*$"
                      r"|(?P<s>[^\n|]{2,120})\n[ \t]*(?:={3,}|-{3,})[ \t]*$)"
                      r"|(?:(?<=\n\n)|\A)[ \t]*(?P<l>[^\n|]{2,60})[ \t]*(?=\n[ \t]*\n|\Z)")
_OWN_HEAD_RE = re.compile(r"^#{1,2} F-[A-Z2-7]{4}(?:\.\d+)*$")
_LONE_WORDS = 6
_NAME_TOKEN_RE = re.compile(r"\[(?:person|company|place|name) \d+\]|\[withheld\]|\[owner\]")


def heading_lines(text: str) -> list[str]:
    """The text of every heading of `text`: a Markdown heading (also of a docx heading style), a bold line, an
    underlined title and a lone line of up to six words between blank lines that ends in no mark of a sentence. The
    heading of a copy the intake writes itself (# F-XXXX) is none."""
    out = []
    for m in _HEAD_RE.finditer(text):
        group = next(g for g in "hbsl" if m.group(g) is not None)
        line = m.group(group)
        if group == "l" and (len(line.split()) > _LONE_WORDS or line.rstrip()[-1:] in ".,;:!?"):
            continue   # a short sentence of its own is no heading
        if _OWN_HEAD_RE.match(m.group(0).strip()):
            continue
        out.append(line)
    return out


def _folded(c: str) -> str:
    return "".join(x for x in unicodedata.normalize("NFKD", c) if not unicodedata.combining(x)).casefold()


def _skeleton_starts(line: str) -> tuple[str, set[int]]:
    """The letters and digits of `line` folded and joined, and the positions in it where a word starts: after a
    character that is no letter or digit, at a change from a small to a capital letter and between a letter and a
    digit."""
    out: list[str] = []
    size = 0
    starts: set[int] = set()
    prev = ""
    for c in line:
        if not c.isalnum():
            prev = ""
            continue
        if not prev or (prev.islower() and c.isupper()) or prev.isalpha() != c.isalpha():
            starts.add(size)
        f = _folded(c)
        out.append(f)
        size += len(f)
        prev = c
    return "".join(out), starts


def heading_hits(text: str, skeletons) -> int:
    """Rule 4: how many times a form (`skeletons`: the folded letters and digits of the registered forms and of the
    plain blocklist forms) starts a word of a heading of `text`. A number, never a value."""
    keys = [k for k in set(skeletons) if len(k) >= HEADING_MIN]
    if not keys:
        return 0
    n = 0
    for line in heading_lines(text):
        skel, starts = _skeleton_starts(line)
        if not skel:
            continue
        ends = starts | {len(skel)}
        for key in keys:
            i = skel.find(key)
            while i >= 0:
                # a short form (four characters) must also end a word: an acronym is no syllable of another word
                if i in starts and (len(key) > HEADING_MIN or i + len(key) in ends):
                    n += 1
                i = skel.find(key, i + 1)
    return n


def heading_tokens(text: str) -> int:
    """The names in the headings of a copy: every token of a wiped name ([company 1], [name 2], [withheld]) and every
    code of a registered form (CUST-Q7M4) that stands in a heading."""
    n = 0
    for line in heading_lines(text):
        n += len(_NAME_TOKEN_RE.findall(line))
        n += sum(1 for m in codes.PLACEHOLDER_RE.finditer(line) if m.group(0).split("-", 1)[0] in codes.ENTITY_KINDS)
    return n
