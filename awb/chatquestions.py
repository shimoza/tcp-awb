"""The questions to the owner that a project session asked in the chat alone (his word of 2026-12-23: "a project states
an important decision only in the chat text, which scrolls away"). No model is called anywhere here.

- The stop hook (`due`): a turn that ends with a question to him which is no item of OPEN.md is held once, so that the
  session writes the item with its default and repeats the question as the last line. Once per question (a mark per
  project, `<shared>/sessions/questions-CODE.json`, digests only). It says nothing when it cannot decide: OPEN.md cannot
  be read, the turn wrote OPEN.md itself, the question has too few words to compare or the mark cannot be kept.
- `awb owner questions [--days N]`, the owner's side, read only: per project the questions of the final messages of the
  last days that are no item and that no message of his followed. The transcripts are the work user's (700), so the
  owner's command asks for them as that user (`--read`, JSON lines); the list shows the project, the time and the
  sentence of the question, never another word of the chat.

A question that was asked in the question dialog (AskUserQuestion) of the same turn and not skipped is asked.

A question counts as an item when an owner item of OPEN.md shares half of its words, a name with a digit (`ecs-3`, a
fact id) or when the reply names the handle of an item. The chat is often Russian and OPEN.md English: then the names
decide and an item written in the same turn.
"""
from __future__ import annotations

import datetime as dt
import hashlib
import json
import os
import re
import subprocess
import sys
from pathlib import Path

DAYS = 7
SHOWN_MAX = 240
TAIL_BYTES = 8 * 1024 * 1024
"""What is read of a transcript, from its end: a question of the last days with no message of his after it is there."""
TOLD_MAX = 300
DIALOG = "AskUserQuestion"
"""The question dialog of the client: a question asked there is asked (V23), unless he skipped it (an error result)."""
AWB_BIN = "/usr/local/bin/awb"
LINE = ("your question to the owner at the end of this reply is no item of OPEN.md: add it under the owner items as "
        "\"- %s owner: QUESTION Default: X.\" and repeat the question as the last line")
_SENTENCE = re.compile(r"(?<=[.!?…])\s+")
_WORD = re.compile(r"[^\W_]{4,}")
_NAME = re.compile(r"[A-Za-z][A-Za-z0-9]*(?:[-_.][A-Za-z0-9]+)*")
_HANDLE = re.compile(r"(?<![\w-])(?:[a-z0-9]{4}|open)-[1-9][0-9]{2,4}(?![\w-])")
_COMMON = frozenset("""this that with from have will what which when then them they there should would could your
    owner default want need please dass eine einen soll sollen kann oder wenn noch jetzt hier wird этот этого если
    чтобы тебе тебя можно нужно надо сейчас будет""".split())


def _pieces(text: str) -> list[str]:
    """The sentences of a reply that are a question, without code blocks, quotes and the marks of Markdown."""
    from awb import questions

    text = questions._NOTE_RE.sub("", questions._FENCE_RE.sub("", text or ""))
    text = "\n".join(ln for ln in text.splitlines() if not ln.lstrip().startswith(">"))
    out = []
    for block in re.split(r"\n\s*\n|\n(?=\s*(?:[-*|]|[0-9]+[.)])\s)", text):
        said = " ".join(re.sub(r"[*_`#|]+", " ", block).split())
        out += [s.strip() for s in _SENTENCE.split(said) if s.rstrip(questions._TRAIL).endswith(("?", "？"))]
    return out


def question_of(reply: str) -> str:
    """The question a reply ends with, one line without the marks of Markdown; "" when it does not end with one. The
    closing line "Your steps: ..." is no end of its own: the paragraph before it counts too."""
    from awb import hooks, questions

    for text in (reply or "", "\n\n".join(hooks._paragraphs(reply or ""))):
        if questions.ends_with_question(text):
            return (_pieces(text) or [""])[-1]
    return ""


def closing(reply: str) -> list[str]:
    """The questions of the closing words of a final message: its last paragraph (and a closing "Your steps: ..." line)
    when it is no list. A question further up belongs to what the message shows, such as the open points of an
    answer to a customer, and is no question to the owner."""
    from awb import hooks, questions

    out = [q for q in [question_of(reply)] if q]
    text = questions._NOTE_RE.sub("", questions._FENCE_RE.sub("", reply or ""))
    steps = [ln for ln in text.splitlines() if hooks._HIS_STEPS_LINE_RE.match(ln)]
    for block in hooks._paragraphs(text)[-1:] + steps[-1:]:
        if not re.search(r"(?m)^\s*(?:[-*|]|[0-9]+[.)])\s", block):
            out += [q for q in _pieces(block) if q not in out]
    return out


def words(text: str) -> set[str]:
    return {w.casefold() for w in _WORD.findall(text)} - _COMMON


def names(text: str) -> set[str]:
    """The names with a digit in a text (ecs-3, KB-Q7M4, v3-set), without the codes of projects and customers."""
    from awb import codes

    return {n.casefold() for n in _NAME.findall(text) if re.search(r"[0-9]", n) and len(n) >= 4
            and not codes.is_project_code(n.casefold()) and not n.startswith("CUST-")}


def _same(mine: set[str], called: set[str], text: str) -> bool:
    """TEXT shares a name with a digit or half of the words of the question (`words`, `names`)."""
    shared = mine & words(text)
    return bool(called & names(text)) or (len(shared) >= 2 and 2 * len(shared) >= len(mine))


def asked(blocks: list) -> list[tuple[str, str]]:
    """(tool_use_id, question) of the questions in the calls of the question dialog among the blocks of a message."""
    out = []
    for b in blocks:
        args = b.get("input") if b.get("type") == "tool_use" and b.get("name") == DIALOG else None
        rows = args.get("questions") if isinstance(args, dict) else None
        out += [(str(b.get("id", "")), q["question"]) for q in (rows if isinstance(rows, list) else [])
                if isinstance(q, dict) and isinstance(q.get("question"), str)]
    return out


def is_item(question: str, open_text: str, code: str, reply: str = "") -> bool | None:
    """Whether the question stands in OPEN.md as an owner item; None when that cannot be said."""
    from awb import owneranswer, projects

    items = projects._owner_items(open_text)
    said = set(_HANDLE.findall(reply or question))
    if said & set(owneranswer.handles(code, items)):
        return True
    mine, called = words(question), names(question)
    for item in items:
        if _same(mine, called, item):
            return True
    return False if len(mine) >= 2 else None


def due(p, root: Path, transcript, today: dt.date | None = None) -> str | None:
    """The one line for the stop hook, None when the turn may end."""
    from awb import hooks, ownerwait

    if not isinstance(transcript, str) or not transcript:
        return None
    turn = hooks.read_turn(transcript)
    reply = next((r for r in reversed(turn.reply) if r.strip()), "")
    question = question_of(reply)
    if not question:
        return None
    if any(Path(name).name == "OPEN.md" for _, name in turn.writes) or any("OPEN.md" in cmd or "awb open" in cmd
                                                                          for _, cmd, _ in turn.shell):
        return None                                  # the session has just dealt with its items
    if any(_same(words(question), names(question), q) for tid, q in turn.asked
           if not turn.results.get(tid, (False, ""))[0]):
        return None                                  # asked in the question dialog, which he did not skip
    try:
        text = ownerwait._read_text(root / "OPEN.md")
    except (OSError, ValueError):
        return None
    if is_item(question, text, root.name, reply) is not False or not _first_time(p, root.name, question):
        return None
    return LINE % (today or dt.date.today()).isoformat()


def _first_time(p, code: str, question: str) -> bool:
    """Keep the digest of a question; False when it was told before or the mark cannot be kept."""
    digest = hashlib.sha256(" ".join(sorted(words(question))).encode("utf-8")).hexdigest()[:16]
    mark = Path(p.shared) / "sessions" / ("questions-%s.json" % code)
    try:
        if mark.is_symlink():
            return False
        told = json.loads(mark.read_text(encoding="utf-8")).get("told", []) if mark.exists() else []
        if not isinstance(told, list) or digest in told:
            return False
        mark.parent.mkdir(parents=True, exist_ok=True)
        tmp = mark.with_name(".%s.%d.tmp" % (mark.name, os.getpid()))
        tmp.write_text(json.dumps({"told": (told + [digest])[-TOLD_MAX:]}) + "\n", encoding="utf-8")
        os.replace(tmp, mark)
        return True
    except (OSError, ValueError, AttributeError):
        return False


# --------------------------------------------------------------------------- awb owner questions


def _entries(path: Path):
    with open(path, "rb") as f:
        size = f.seek(0, 2)
        f.seek(max(0, size - TAIL_BYTES))
        if size > TAIL_BYTES:
            f.readline()
        for raw in f:
            try:
                e = json.loads(raw)
            except ValueError:
                continue
            if isinstance(e, dict) and not e.get("isSidechain") and e.get("type") in ("user", "assistant"):
                yield e


def _time(entry: dict) -> dt.datetime | None:
    try:
        t = dt.datetime.fromisoformat(str(entry.get("timestamp")).replace("Z", "+00:00"))
    except ValueError:
        return None
    return t if t.tzinfo else None


def unanswered(path: Path) -> list[tuple[dt.datetime, str, str]]:
    """(time, question, reply) of every question that closes a final message (`closing`) of a transcript and that no message of his followed. A notification of the client ends a turn and answers nothing; text before a tool call is no final
    message."""
    from awb import hooks

    found: list[tuple[dt.datetime, str, str]] = []
    last = None
    dialog: dict[str, list[str]] = {}

    def end():
        if last is not None:
            for question in closing(last[1]):
                if any(_same(words(question), names(question), q) for qs in dialog.values() for q in qs):
                    continue
                if question not in [q for _, q, _ in found]:
                    found.append((last[0], question, last[1]))

    for e in _entries(path):
        blocks = [b for b in hooks._blocks(e) if isinstance(b, dict)]
        if e["type"] == "assistant":
            for tid, q in asked(blocks):
                dialog.setdefault(tid, []).append(q)
            text = "\n".join(str(b.get("text", "")) for b in blocks if b.get("type") == "text")
            if any(b.get("type") == "tool_use" for b in blocks):
                last = None
            elif text.strip() and _time(e) is not None:
                last = (_time(e), text)
            continue
        if any(b.get("type") == "tool_result" for b in blocks):
            for b in blocks:
                if b.get("is_error"):
                    dialog.pop(str(b.get("tool_use_id", "")), None)      # he skipped it
            continue
        end()
        last = None
        dialog.clear()
        text = "\n".join(str(b.get("text", "")) for b in blocks if b.get("type") == "text")
        if hooks._is_prompt(e) and not e.get("isCompactSummary") and not hooks.is_notification(text):
            found.clear()
    end()
    return found


def scan(p, home: Path, days: int = DAYS, now: dt.datetime | None = None) -> list[dict]:
    """The rows {"project", "time", "question"} of the active projects, by project and time. Raises PermissionError
    when the transcripts cannot be read here. A side session has a folder of its own and is left out."""
    from awb import codes, lessons, ownerwait, projects

    since = (now or dt.datetime.now(dt.timezone.utc)) - dt.timedelta(days=days)
    base = Path(home) / ".claude" / "projects"
    os.listdir(base)
    out = []
    for r in projects.load(p):
        if r.state != "active" or not codes.is_project_code(r.code):
            continue
        try:
            text = ownerwait._read_text(Path(r.path) / "OPEN.md")
        except (OSError, ValueError):
            text = ""
        for f in sorted((base / lessons.encoded(Path(r.path))).glob("*.jsonl")):
            try:
                if f.is_symlink() or f.stat().st_mtime < since.timestamp():
                    continue
                rows = unanswered(f)
            except OSError:
                continue
            for at, question, reply in rows:
                if at >= since and not is_item(question, text, r.code, reply):
                    out.append({"project": r.code, "time": at.astimezone(dt.timezone.utc).strftime(
                        "%Y-%m-%dT%H:%M:%SZ"), "question": question[:SHOWN_MAX]})
    return sorted(out, key=lambda row: (row["project"], row["time"], row["question"]))


def fetch(p, days: int, run=subprocess.run) -> list[dict]:
    """The rows on the owner's side: read as the work user where the host has one, else from the own home. Raises
    OSError with one line when they cannot be read: never an empty list for one that was not read."""
    from awb import config

    work = config.work_user()
    if not work:
        return scan(p, Path.home(), days)
    try:
        res = run(["sudo", "-n", "-u", work, "-H", AWB_BIN, "owner", "questions", "--read", "--days", str(days)],
                  capture_output=True, text=True, timeout=300, stdin=subprocess.DEVNULL)
        if res.returncode != 0:
            raise OSError("the work user could not read the sessions")
        rows = [json.loads(line) for line in res.stdout.splitlines() if line.strip()]
    except (subprocess.SubprocessError, ValueError):
        raise OSError("the work user could not read the sessions") from None
    return [row for row in rows if _valid(row)]


def _valid(row) -> bool:
    from awb import codes

    return (isinstance(row, dict) and set(row) == {"project", "time", "question"}
            and all(isinstance(v, str) for v in row.values()) and codes.is_project_code(row["project"])
            and re.fullmatch(r"[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9:]{8}Z", row["time"]) is not None)


def lines(rows: list[dict], days: int) -> list[str]:
    from awb import projects, when

    if not rows:
        return ["no question of the last %d days stands in a chat alone" % days]
    out = ["%d question%s of the last %d days in a chat alone: no item of OPEN.md, no answer after it" % (
        len(rows), "" if len(rows) == 1 else "s", days)]
    for row in rows:
        at = dt.datetime.strptime(row["time"], "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=dt.timezone.utc)
        out.append("%s  %s  %s" % (row["project"], when.full(at), projects._plain(row["question"])[:SHOWN_MAX]))
    return out


def main(days: int, read: bool) -> int:
    """`awb owner questions`. READ is the half of the work user: his own transcripts as JSON lines."""
    from awb import config

    p = config.paths()
    try:
        if read:
            for row in scan(p, Path.home(), days):
                print(json.dumps(row, ensure_ascii=False))
            return 0
        if config.is_work_user():
            print("awb owner: the work user has no owner status", file=sys.stderr)
            return 2
        print("\n".join(lines(fetch(p, days), days)))
        return 0
    except OSError as err:
        print("awb owner questions: %s" % (err if not err.errno else "the sessions cannot be read"), file=sys.stderr)
        return 1
