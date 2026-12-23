"""The mail drafts a reply shows, cut out of it for the stop hook (2026-12-23): `awb write check --mode mail` runs on
the draft itself, so a clean one passes at once and is not printed a second time by way of a file.

`drafts(text)` gives every draft as (first line in the text, draft) or None when one of them cannot be cut out for
sure; the hook then holds as it did before. Nothing is guessed in favour of a pass:

- every line that made the hook see a mail (`MARK_RE`: a subject line, a closing formula) lies in one of the drafts, and
  so does every greeting line;
- a draft in a code block or a quote is the whole block, with a subject line right before it, and has a greeting or a
  subject with a closing formula;
- a draft in the open text runs from its subject or greeting to its closing formula with the signature and a PS; between
  two rules (`---`) it runs to the second one;
- the block for the owner below a draft (writing.OWNER_BLOCK) is no part of it;
- two subject lines in one draft are two drafts that cannot be told apart."""
from __future__ import annotations

import re
import textwrap

from awb.hooks import _INLINE_MAIL_RE as MARK_RE
from awb.writing import OWNER_BLOCK_RE

MAX_CHARS = 60_000
"""A longer draft is not checked in the hook: it goes through a file as before."""
SIGNATURE_LINES = 6
SIGNATURE_WORDS = 6
_SUBJECT_RE = re.compile(r"(?i)^[ \t>*_]*(?:subject|betreff|тема)[ \t*_]*:")
_LABEL_RE = re.compile(r"^[ \t*_]*([^\W\d_]+)[ \t*_]*:[ \t*_]*")
_GREETING_RE = re.compile(
    r"(?i)^[ \t*_]*(?:hello|hi|hey|dear|good\s+(?:morning|afternoon|evening|day)|hallo|servus|moin|"
    r"liebe[rs]?(?!\s+gr(?:\u00fc|ue))|sehr\s+geehrte[rs]?|guten\s+(?:tag|morgen|abend)|"
    r"здравствуйте|добрый\s+(?:день|вечер)|привет|уважаем\w+)"
    r"(?!\w)[^.!?,:\n]{0,80}(?:[,!]|$)")
_CLOSE_RE = re.compile(
    r"(?i)^[ \t*_]*(?:(?:thanks|thank\s+you|many\s+thanks|regards|best|cheers|sincerely|danke|"
    r"vielen\s+dank)[ \t*_]*[,.!]?"
    r"[ \t*_]*$|(?:mit\s+)?(?:\w+\s+)?gr(?:ü|ue)(?:ß|ss)en?[ \t*_]*[,.!]?[ \t*_]*$|с\s+уважением\b)")
_PS_RE = re.compile(r"(?i)^[ \t*_]*(?:p\.?\s?){1,3}s\b\.?")
_FENCE_RE = re.compile(r"^[ \t]*(`{3,}|~{3,})([^\n]*)$")
_QUOTE_RE = re.compile(r"^ {0,3}> ?")
_RULE_RE = re.compile(r"^ {0,3}([-*_])(?:[ \t]*\1){2,}[ \t]*$")


def _closes(line: str) -> bool:
    return bool(_CLOSE_RE.match(line) or (MARK_RE.match(line) and not _SUBJECT_RE.match(line)))


def _boxes(lines: list[str]) -> list[tuple[int, int, list[str]]]:
    """(first line, line after the last, content) of every code block and quote."""
    out, i = [], 0
    while i < len(lines):
        m = _FENCE_RE.match(lines[i])
        if m and not (m.group(1)[0] == "`" and "`" in m.group(2)):
            close = re.compile(r"^[ \t]*%s{%d,}[ \t]*$" % (re.escape(m.group(1)[0]), len(m.group(1))))
            end = next((k for k in range(i + 1, len(lines)) if close.match(lines[k])), len(lines))
            out.append((i, min(end + 1, len(lines)), textwrap.dedent("\n".join(lines[i + 1:end])).split("\n")))
            i = end + 1
        elif _QUOTE_RE.match(lines[i]):
            end = i
            for k in range(i, len(lines)):
                if _QUOTE_RE.match(lines[k]):
                    end = k + 1
                elif lines[k].strip():
                    break
            out.append((i, end, [_QUOTE_RE.sub("", ln) for ln in lines[i:end]]))
            i = end
        else:
            i += 1
    return out


def _is_signature(block: list[str]) -> bool:
    return len(block) <= SIGNATURE_LINES and all(
        len(ln.split()) <= SIGNATURE_WORDS and not ln.rstrip(" *_").endswith((".", ":", "?", "!")) for ln in block)


def _end(lines: list[str], start: int, close: int, stop: int) -> int:
    """The line after the last one of a draft in the open text that starts at `start` and closes at `close`."""
    block = next((k for k in range(close + 1, stop) if OWNER_BLOCK_RE.match(lines[k])), None)
    stop = stop if block is None else block
    before = next((ln for ln in reversed(lines[:start]) if ln.strip()), "")
    if _RULE_RE.match(before):
        rule = next((k for k in range(close + 1, stop) if _RULE_RE.match(lines[k])), block)
        if rule is not None:
            return rule
    end = close + 1
    while end < stop and lines[end].strip():
        end += 1
    signed = False
    while True:
        a = end
        while a < stop and not lines[a].strip():
            a += 1
        b = a
        while b < stop and lines[b].strip():
            b += 1
        block = lines[a:b]
        if not block or _RULE_RE.match(block[0]) or _SUBJECT_RE.match(block[0]) or _GREETING_RE.match(block[0]):
            return end
        if not _PS_RE.match(block[0]):
            if signed or not _is_signature(block):
                return end
            signed = True
        end = b


def drafts(text: str) -> list[tuple[int, str]] | None:
    """The mail drafts of a text as (line of its first line from 1, draft), [] when it shows none, None when one of
    them cannot be cut out for sure."""
    lines = (text or "").replace("\r\n", "\n").replace("\r", "\n").split("\n")
    marks = {i for i, ln in enumerate(lines) if MARK_RE.match(ln)}
    if not marks:
        return []
    covered: set[int] = set()
    out: list[tuple[int, list[str]]] = []
    boxed: dict[int, int] = {}
    for a, b, body in _boxes(lines):
        for k in range(a, b):
            boxed[k] = b
        head = next((k for k in range(a - 1, -1, -1) if lines[k].strip()), None)
        lead = head if head is not None and head not in boxed and _SUBJECT_RE.match(lines[head]) else None
        greets = any(_GREETING_RE.match(ln) for ln in body)
        subject = lead is not None or any(_SUBJECT_RE.match(ln) for ln in body)
        if not (greets or (subject and any(_closes(ln) for ln in body))):
            continue                                    # a mark in it stays uncovered
        out.append((a if lead is None else lead, ([] if lead is None else [lines[lead], ""]) + body))
        covered.update(range(a if lead is None else lead, b))
    start = None
    i = 0
    while i < len(lines):
        if i in covered or i in boxed:
            if i in covered:
                start = None
            i += 1
            continue
        if _SUBJECT_RE.match(lines[i]) or (start is None and _GREETING_RE.match(lines[i])):
            start = i
        elif start is not None and _closes(lines[i]):
            stop = next((k for k in range(i + 1, len(lines)) if k in covered), len(lines))
            end = _end(lines, start, i, stop)
            out.append((start, lines[start:end]))
            covered.update(range(start, end))
            start, i = None, end
            continue
        i += 1
    greetings = {k for k, ln in enumerate(lines) if k not in boxed and _GREETING_RE.match(ln)}
    if (marks | greetings) - covered:
        return None
    found = []
    for first, body in sorted(out, key=lambda d: d[0]):
        subjects = [k for k, ln in enumerate(body) if _SUBJECT_RE.match(ln)]
        if len(subjects) > 1 or sum(len(ln) + 1 for ln in body) > MAX_CHARS:
            return None
        for k in subjects:                              # the bold label of the chat is no bold lead of the mail
            body[k] = _LABEL_RE.sub(lambda m: m.group(1) + ": ", body[k], count=1).rstrip(" *_")
        found.append((first + 1, "\n".join(body) + "\n"))
    return found
