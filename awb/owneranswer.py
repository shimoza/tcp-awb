"""`awb owner answer`: his answer to owner items, from one place (item 1 of the UX review of 2026-11-28).

Every owner item of a project's OPEN.md has a short handle: the four signs of the project code and three digits
taken from the hash of the item text, `q7m4-417`. `awb owner status` prints it after the code. The handle belongs to
the text, not to the place of the item (U-1 of the review of 2026-11-28: a number by position moved when an item
before it was settled, and the next answer stamped his word on another item): it stays while the item stays as
written, and a settled or rewritten item has no handle any more. Two items of one project whose three digits meet
get five. The desk runs, as the work user and on his dictated word,

    awb owner answer HANDLE... --default          take the Default: of each item
    awb owner answer HANDLE --word "TEXT"         his words for one item

Each answer is a note in the project (the mechanics of `awb projects note --owner-word`: notes/from-dev/, shown at
the next prompt of its sessions) with the item as written, the answer and the stamp of his words, which the project
rules take as his decision. The note names the item by its text and the answer line prints the start of it, so he
and the desk see which item was answered. An answered item is remembered by the hash of its text in
`<shared>/sessions/answered-<code>.json`; his list leaves it out until the project settles it in OPEN.md and a
second answer to it is refused.
"""
from __future__ import annotations

import datetime as dt
import hashlib
import json
import os
import re
from pathlib import Path

from awb import codes, config

HANDLE_RE = re.compile(r"([a-z0-9]{4})-([1-9][0-9]{2}|[1-9][0-9]{4})")
SHOWN = 60
"""Characters of the item the answer line prints."""
TITLE = "owner answer %s"
DEFAULT_WORD = "default"
ANSWERED_MAX = 200


class AnswerError(Exception):
    """A refusal with one line."""


def item_hash(item: str) -> str:
    return hashlib.sha256(" ".join(item.split()).encode("utf-8")).hexdigest()[:16]


def handles(code: str, items: list[str]) -> list[str]:
    """The handle of each owner item of project CODE, in the order given: the four signs of the code and three
    digits from the hash of the item text (100 to 999), five digits (10000 to 99999) for the items whose three
    digits meet those of another text. The same text has the same handle wherever it stands in the file."""
    tail = code.rsplit("-", 1)[-1]
    numbers = [int(item_hash(item), 16) for item in items]
    short = [100 + n % 900 for n in numbers]
    texts: dict[int, set[int]] = {}
    for n, s in zip(numbers, short):
        texts.setdefault(s, set()).add(n)
    return ["%s-%d" % (tail, s if len(texts[s]) == 1 else 10000 + n % 90000) for n, s in zip(numbers, short)]


def handle(code: str, item: str, items: list[str] | None = None) -> str:
    """The handle of one item among the owner ITEMS of its project (alone when none are given)."""
    items = items if items is not None else [item]
    return handles(code, items)[items.index(item)]


def default_of(item: str) -> str | None:
    """The text after `Default:` of an item, None without one (the split of ownerwait.open_items)."""
    parts = re.split(r"\bDefault:\s*", item.replace("**", "").replace("`", ""), maxsplit=1, flags=re.I)
    return parts[1].strip() if len(parts) == 2 and parts[1].strip() else None


def resolve(p: config.Paths, text: str) -> tuple[str, str, str]:
    """(project code, handle, item text) of a handle; AnswerError with one line for a handle that names no item:
    a handle of no active project, of no open owner item as it is written now (settled or rewritten since his
    list) or of two items with the same text."""
    from awb import projects

    m = HANDLE_RE.fullmatch((text or "").strip().lower())
    if not m:
        raise AnswerError("a handle reads like q7m4-417: the four signs of the project code and the digits "
                          "awb owner status prints after it")
    found = [r for r in projects.load(p) if r.state == "active" and codes.is_project_code(r.code)
             and r.code.rsplit("-", 1)[-1] == m.group(1)]
    if len(found) != 1:
        raise AnswerError("%s: %s" % (m.group(0), "no active project has this code" if not found
                                      else "more than one active project ends with these signs"))
    code, wanted = found[0].code, m.group(0)
    try:
        items = projects._owner_items((Path(found[0].path) / "OPEN.md").read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError):
        raise AnswerError("%s: OPEN.md of %s cannot be read" % (m.group(0), code)) from None
    hits = sorted({item for item, h in zip(items, handles(code, items)) if h == wanted})
    if not hits:
        raise AnswerError("%s: no open owner item of %s has this handle; the item was settled or rewritten since "
                          "the list (awb owner status prints the handles of now)" % (wanted, code))
    if len(hits) > 1:
        raise AnswerError("%s: two owner items of %s share this handle; answer them in the project session"
                          % (wanted, code))
    return code, wanted, hits[0]


def shown(item: str) -> str:
    """The start of an item for the answer line, one line, no double quote."""
    text = " ".join(item.split()).replace('"', "'")
    return text if len(text) <= SHOWN else text[:SHOWN - 3].rstrip() + "..."


def note_text(item: str, answer: str) -> str:
    return ("The owner answered an owner item of OPEN.md.\n\nItem: %s\n\nAnswer: %s\n\n"
            "Act on it and settle the item in OPEN.md." % (item, answer))


def answered_path(p: config.Paths, code: str) -> Path:
    return p.shared / "sessions" / ("answered-%s.json" % code)


def answered(p: config.Paths, code: str) -> dict:
    """{hash of the item text: time of the answer} of project CODE; {} without a readable file."""
    path = answered_path(p, code)
    try:
        if path.is_symlink():
            return {}
        data = json.loads(path.read_text(encoding="utf-8")).get("answered", {})
    except (OSError, ValueError, AttributeError):
        return {}
    return {k: v for k, v in data.items() if isinstance(k, str) and isinstance(v, str)} if isinstance(data, dict) else {}


def _remember(p: config.Paths, code: str, item: str, now: dt.datetime) -> None:
    """Keep the hash of an answered item; an answer that cannot be remembered is still written."""
    path = answered_path(p, code)
    try:
        if path.is_symlink():
            return
        seen = answered(p, code)
        seen[item_hash(item)] = now.astimezone(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
        seen = dict(sorted(seen.items(), key=lambda kv: kv[1])[-ANSWERED_MAX:])
        path.parent.mkdir(parents=True, exist_ok=True)
        tmp = path.with_name("." + path.name + ".tmp")
        tmp.write_text(json.dumps({"answered": seen}, sort_keys=True) + "\n", encoding="utf-8")
        os.chmod(tmp, 0o664)
        os.replace(tmp, path)
    except OSError:
        return


def answer(p: config.Paths, names: list[str], word: str | None = None, default: bool = False,
           now: dt.datetime | None = None) -> list[str]:
    """Write one note per handle and return one line each. Every handle is resolved and checked before the first
    note is written, so a bad handle of a batch writes nothing."""
    from awb import devask, devnote, ownerword

    now = now or dt.datetime.now(dt.timezone.utc)
    if default == (word is not None):
        raise AnswerError("give --default or --word TEXT, one of them")
    if word is not None and len(names) != 1:
        raise AnswerError("--word answers one item; --default takes several handles")
    if not names:
        raise AnswerError("give a handle like q7m4-417")
    plan = []
    for h in dict.fromkeys(names):
        code, name, item = resolve(p, h)
        before = answered(p, code).get(item_hash(item))
        if before:
            raise AnswerError("%s \"%s\" was answered at %s; the project settles it, a second answer goes into the "
                              "project session" % (name, shown(item), before))
        if default:
            chosen = default_of(item)
            if chosen is None:
                raise AnswerError("%s names no Default: answer it with --word" % name)
            said = "take the Default: %s" % chosen
        else:
            said = word
        try:
            text = ownerword.screened(p, note_text(item, said), DEFAULT_WORD if default else word, now)
        except (ownerword.WordError, devask.AskError) as err:
            raise AnswerError(str(err)) from None
        plan.append((code, name, item, text))
    out = []
    for code, name, item, text in plan:
        try:
            path = devnote.write(p, code, TITLE % name, text)
        except devnote.NoteError as err:
            raise AnswerError(str(err).replace("awb projects note ...", "awb owner answer ...")) from None
        _remember(p, code, item, now)
        out.append("%s \"%s\": answer written to %s (%s/%s); its next session prompt shows it"
                   % (name, shown(item), code, devnote.FOLDER, path.name))
    return out
