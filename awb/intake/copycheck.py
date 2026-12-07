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

A fault is a sentence for the notes of the copy and of both intake reports. It carries the kind of the fault, a
count and a line number, never a value. The copy is still written: the note says that it must not be run or parsed
as it is, and the dev ask it belongs in. The checks of names (the final check of awb/intake.py) are not here:
they delete a copy, these describe one.
"""
from __future__ import annotations

import ast
import json
import re

from awb import codes
from awb import jsonlimit

PREFIX = "copy check: "
MAX_PARSE = 4_000_000
"""A source text longer than this is not parsed (the parser's memory is the intake's)."""

LAYOUT_PROFILES = frozenset(("sh", "ps", "bat", "tf", "yaml", "sql"))
"""The code kinds checked by their lines alone."""

_TWICE_CODE_RE = re.compile(r"(?<![\w-])([A-Z]{2,6})-\1-(?=[A-Z2-7]{4}(?![\w]))")
_NESTED_TOKEN_RE = re.compile(r"\[[a-z ]{0,20}\[(?:person|company|place|name|secret|withheld)\b")
_TWICE_TOKEN_RE = re.compile(r"(\[(?:person|company|place|name) \d+\])[ \t]+\1")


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
