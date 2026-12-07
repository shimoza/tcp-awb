"""json.loads and json.load with the nesting limit the Workbench relied on before Python 3.14.

Up to Python 3.13 the C decoder of json raised RecursionError a few thousand levels deep (3.12: past 5000, before
10000), and every reader of untrusted JSON here refuses that error (`except (..., RecursionError)`). From 3.14 on the
decoder guards the C stack instead and parses about 100000 levels, so a deep document passed the reader and failed
later, outside its handler, in code that walks it (Q-0034, the move of the host to Ubuntu 26.04). loads() and load()
raise RecursionError before the decoder runs, on every version, when the nesting passes MAX_DEPTH. Below it they are
json.loads and json.load with the same arguments.

Standard library only. The two standalone files (awb/tcp/tcp_facts_mcp.py, awb/mergedriver.py) do not import it:
the first is published on its own, the second has its own iterative depth limit.
"""

from __future__ import annotations

import itertools
import json
import re

MAX_DEPTH = 5000
"""The deepest nesting a reader accepts: 3.12 parsed 5000 levels, so nothing that passed there is refused now."""

_STRING = re.compile(r'"(?:[^"\\]+|\\.)*"', re.S)
_NOT_BRACKET = re.compile(r"[^\[\]{}]+")
_STEP = {"[": 1, "{": 1, "]": -1, "}": -1}


def depth(text: str) -> int:
    """The deepest nesting of arrays and objects in `text`, strings left out. A text that is not JSON gets a number
    all the same; the decoder refuses it afterwards."""
    brackets = _NOT_BRACKET.sub("", _STRING.sub("", text))
    return max(itertools.accumulate(map(_STEP.__getitem__, brackets)), default=0)


def too_deep(text: str) -> bool:
    """True when `text` nests deeper than MAX_DEPTH. A text with no more openings than that is never counted."""
    return text.count("[") + text.count("{") > MAX_DEPTH and depth(text) > MAX_DEPTH


def _text(s) -> str | None:
    if isinstance(s, str):
        return s
    if isinstance(s, (bytes, bytearray)):
        try:
            return bytes(s).decode(json.detect_encoding(s), "surrogatepass")
        except (UnicodeDecodeError, LookupError):
            return None     # json.loads raises its own error for these bytes
    return None


def loads(s, **kwargs):
    """json.loads(s, **kwargs), refused with RecursionError when the nesting passes MAX_DEPTH."""
    text = _text(s)
    if text is not None and too_deep(text):
        raise RecursionError("JSON nested deeper than %d levels" % MAX_DEPTH)
    return json.loads(s, **kwargs)


def load(fp, **kwargs):
    """json.load(fp, **kwargs) with the limit of loads()."""
    return loads(fp.read(), **kwargs)
