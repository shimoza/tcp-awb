"""The open decisions of the Workbench itself (build/OPEN.md) on the owner console.

`awb owner status` lists them as `decision open-417` (awb/ownerwait.py decision_items); this module shows the same
ones on the console, taken apart into the question, its effect and its default. Served by the materials service (awb/tcp/web/materials_api.py:
the owner user, the repository read only) behind the gateway's owner host:

    GET  /api/owner/open-decisions               {"readable", "rows"}: handle, digest, waits (hours or null), topic,
                                                 question, effect, default, answered (the word line or null),
                                                 aged (default, parked or null) and since (awb/ownerage.py)
    POST /api/owner/open-decisions/take-default  {"handle", "digest"}: his word "default" for the entry that has both

The gateway holds the session, the exact origin, the same-origin fetch and the token of the page, as for every owner
POST. No text of the request is stored: the word is always "default". The answer goes into awb/decisionanswers.py;
the steering session applies it and settles the entry. A second click writes nothing.
"""
from __future__ import annotations

import re
from pathlib import Path

from awb import decisionanswers, owneranswer, ownerwait, ownerwaits

ROWS = "/api/owner/open-decisions"
TAKE = ROWS + "/take-default"
PATHS = (ROWS, TAKE)
BODY_MAX = 1024
CHANGED = "The list changed. Nothing was sent. The decision was settled or rewritten since you read it."
INVALID = "Invalid take-default request."
DOWN = "The answer could not be written. Nothing was sent."

_LEAD = re.compile(r"^([^:?]{1,200}?):\s+(.+)$")
_DATE = re.compile(r"\b[0-9]{4}-[0-9]{2}-[0-9]{2}\b")
_PATH_NOTE = re.compile(r"\s*\((?:[\w.-]+/)[^()\s]*\)")
_SENTENCE = re.compile(r"(?<=[.?!])\s+(?=[A-Z\"(])")


class Refused(Exception):
    def __init__(self, status: int, message: str):
        super().__init__(message)
        self.status = status


def _to_him(text: str) -> str:
    """The diary speaks of him, the page speaks to him: "until his yes" reads "until your yes"."""
    text = re.sub(r"\b(?:his|the owner's) (yes|word|go|ok)\b", r"your \1", text)
    return re.sub(r"\buntil he says\b", "until you say", text)


def _upper(text: str) -> str:
    return text[:1].upper() + text[1:]


def split(question: str) -> tuple[str, str, str]:
    """(topic, question, effect) of the text before the Default: the topic is the dated head up to its colon, the
    question the first sentence that asks (the first sentence when none does), the effect every other sentence."""
    body, topic = question.strip(), ""
    m = _LEAD.match(body)
    if m and (_DATE.search(m[1]) or body.startswith("Q-")):
        topic, body = m[1], m[2]
    else:
        body = re.sub(r"^%s[\s,:]*" % _DATE.pattern, "", body) or body
    topic = _DATE.sub("", _PATH_NOTE.sub("", topic)).replace("()", "")
    topic = re.sub(r"\s+([,;])", r"\1", " ".join(topic.split())).strip(" ,;")
    parts = [s for s in _SENTENCE.split(_PATH_NOTE.sub("", body)) if s]
    at = next((i for i, s in enumerate(parts) if s.endswith("?")), 0)
    return _upper(topic), _upper(_to_him(parts[at])), _to_him(" ".join(parts[:at] + parts[at + 1:]))


class Decisions:
    def __init__(self, answers: Path | None = None, diary: Path | None = None):
        self.answers, self.diary = answers, diary

    def _open(self) -> list:
        """The items of his list. A diary that cannot be read is no empty list."""
        path = self.diary or ownerwait.build_open_file()
        try:
            ownerwait._read_text(path)
        except (OSError, ValueError):
            raise Refused(503, "The decisions cannot be read.") from None
        items = [it for it in ownerwait.decision_items(path) if it.kind == "decision"]
        ownerwait.classify(items, ownerwaits.load(), None)
        return items

    def rows(self) -> dict:
        items = self._open()
        try:
            answered = decisionanswers.load(self.answers)
        except decisionanswers.AnswersError:
            raise Refused(503, "The answers cannot be read.") from None
        out = []
        for it in items:
            question, default = ownerwait.decision_parts(it.source)
            topic, asks, effect = split(question)
            digest = owneranswer.item_hash(it.source)
            out.append({"handle": it.handle, "digest": digest, "waits": None if it.waited is None else int(it.waited),
                        "topic": topic, "question": asks, "effect": effect, "default": _upper(_to_him(default)),
                        "answered": answered[digest]["word"] if digest in answered else None,
                        "aged": it.aged or None, "since": it.since.isoformat() if it.since else None})
        return {"readable": True, "rows": out}

    def take_default(self, data) -> dict:
        if (not isinstance(data, dict) or set(data) != {"handle", "digest"}
                or not all(isinstance(v, str) for v in data.values())
                or not decisionanswers.HANDLE_RE.fullmatch(data["handle"])
                or not decisionanswers.DIGEST_RE.fullmatch(data["digest"])):
            raise Refused(400, INVALID)
        if not any(it.handle == data["handle"] and owneranswer.item_hash(it.source) == data["digest"]
                   for it in self._open()):
            raise Refused(409, CHANGED)
        try:
            row, new = decisionanswers.record(data["digest"], data["handle"], owneranswer.DEFAULT_WORD, self.answers)
        except decisionanswers.AnswersError:
            raise Refused(503, DOWN) from None
        return {"handle": data["handle"], "word": row["word"], "taken": new}
