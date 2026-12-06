"""`awb kb bench run|compare|runs|check|candidates`: a short set of typical questions, asked of a model before a
task class moves to it. A prompt does not survive a model change by itself, so the set is run on the new model
first and every answer is scored right, partial or wrong with a one-line reason.

    awb kb bench run --model M [--class C] [--pot login|key] [--judge M2] [--max-calls N] [--max-usd X]
                     [--set FILE] [--limit N]
    awb kb bench compare A B        where two runs differ (a file, a run id or a model: its newest run)
    awb kb bench runs               the runs kept, newest first
    awb kb bench check [--stamp]    the question set against the knowledge base (--stamp writes the statement marks)
    awb kb bench candidates [--tag T] [--top N]   facts of grade live that would make a question

The set is `eval/kb-bench/questions.jsonl`, a reviewed file: platform facts only, each question with its expected answer and
the fact that proves it. A question is asked the way a session answers one: the proving fact and the nearest other
facts of `kb find` go into the prompt, the model answers from them in a fixed form (`ANSWER:` and `FACT:`).

Scoring is a program wherever the expected answer is a number, a name or yes/no: the value of the ANSWER line is
compared, and a right value without the form or without the proving fact is partial. Only a question graded `text`
goes to a judge, a second model that is never the one tested.

The model is asked through the paths the Workbench has: the client of the calling user (the login pot, as
`awb write translate` does) or the key of the Ask path (the key pot, counted against its daily budget). The pot is
the one the budget decision gives the class; a closed weekly window or a credit in save mode refuses the run. A cap
on calls and on cost stops a run, and the questions left are marked skipped.

A run is one JSON file under `<shared>/kb-bench/`. `awb budget` reads the folder: when a task class changes its
model and that model has no finished run of the last 7 days, the budget prints a reminder line and blocks nothing.
"""
from __future__ import annotations

import datetime as dt
import hashlib
import json
import os
import re
import subprocess
import sys
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Callable, Sequence

from awb import budget_core as core
from awb import benchruns, codes, config
from awb.benchruns import folder, last_run, runs

SET_FILE = Path(__file__).resolve().parent.parent / "eval" / "kb-bench" / "questions.jsonl"
VERSION = benchruns.VERSION
GRADINGS = ("number", "name", "yesno", "text")
VERDICTS = ("right", "partial", "wrong")
NOT_SCORED = ("skipped", "stale", "error", "unjudged")
MAX_CALLS = 80
MAX_USD = 2.0
"""The caps of one run without --max-calls and --max-usd: 30 questions and a few judge calls stay far below both."""
CONTEXT_FACTS = 6
"""The proving fact and the nearest others of `kb find`, as the Ask path hands a model six entries."""
ANSWER_CHARS = 300
ERRORS_IN_A_ROW = 3
CALL_TIMEOUT = 180
CALL_TOKENS = 1024
GUARD_USD_PER_MTOK = (15.0, 75.0)
"""Input and output USD per million tokens the cost cap counts with when a path reports tokens and no cost (the
key path). A guard rate set high on purpose, never a price: the run stops early rather than late."""
MODEL_RE = re.compile(r"[A-Za-z0-9][A-Za-z0-9.\-\[\]]{0,63}")

SYSTEM = """You answer questions of cloud architects about T Cloud Public (TCP) from checked facts.

Under the question you get facts, each with its id, its grade and the date it was checked. Answer only from these
facts. Never guess: when no fact answers the question, the answer is unknown.

Reply in exactly this form and with nothing else:
ANSWER: <the value alone: a number, a name, yes, no or unknown; one short sentence only when the question asks how>
FACT: <the id of the one fact that proves the answer, like KB-XXXX, or none>"""

JUDGE_SYSTEM = """You grade one answer to a question about a cloud platform against the expected answer.
right: the answer says what the expected answer says. partial: it says part of it or adds something the expected
answer does not support. wrong: it says something else, or that it does not know.
Reply with one line and nothing else: right, partial or wrong, then a colon and a reason of at most 15 words."""


class BenchError(Exception):
    """The bench cannot do what was asked. The message carries ids, counts and fixed words."""


@dataclass(frozen=True)
class Reply:
    """One answer of a model path: the text, the cost in USD (None when the path reports none) and the tokens."""
    text: str
    usd: float | None = None
    tokens_in: int = 0
    tokens_out: int = 0


Ask = Callable[[str, str, str], Reply]
"""ask(model, system, user) -> Reply; raises BenchError when there is no answer."""


# --------------------------------------------------------------------------- the question set

def statement_mark(statement: str) -> str:
    """The mark of a fact's statement in a question: a change of the fact makes the question stale."""
    return hashlib.sha256(" ".join(statement.split()).encode("utf-8")).hexdigest()[:12]


def load_set(path: Path | None = None) -> list[dict]:
    """The questions of a set file (one JSON object per line), checked for their shape."""
    from awb import kb

    path = Path(path) if path is not None else SET_FILE
    try:
        if path.stat().st_size > 1 << 20:
            raise BenchError("the question set is larger than 1 MiB")
        lines = path.read_text(encoding="utf-8").splitlines()
    except (OSError, UnicodeDecodeError) as err:
        raise BenchError("the question set cannot be read (%s)" % type(err).__name__) from None
    out, seen = [], set()
    for n, line in enumerate(lines, 1):
        if not line.strip():
            continue
        try:
            q = json.loads(line)
        except ValueError:
            raise BenchError("line %d of the question set is not JSON" % n) from None
        g = q.get("grading") if isinstance(q, dict) else None
        ok = (isinstance(q, dict) and isinstance(q.get("id"), str) and re.fullmatch(r"[A-Z][0-9]{2,3}", q["id"])
              and q["id"] not in seen and isinstance(q.get("kb"), str) and kb.ID_RE.fullmatch(q["kb"])
              and isinstance(q.get("question"), str) and 0 < len(q["question"]) <= 400
              and isinstance(q.get("expected"), str) and 0 < len(q["expected"]) <= 300
              and isinstance(g, dict) and g.get("type") in GRADINGS
              and isinstance(q.get("mark", ""), str)
              and all(isinstance(x, list) and all(isinstance(s, str) and s for s in x)
                      for x in (g.get("accept", []), g.get("forbidden", []))))
        if ok and g["type"] == "number":
            ok = _number(q["expected"]) is not None
        if ok and g["type"] == "yesno":
            ok = q["expected"] in ("yes", "no")
        if not ok:
            raise BenchError("line %d of the question set has the wrong shape" % n)
        seen.add(q["id"])
        out.append(q)
    if not out:
        raise BenchError("the question set holds no question")
    return out


def set_mark(questions: Sequence[dict]) -> str:
    """One mark of a whole set: two runs compare cleanly only on the same set."""
    return hashlib.sha256(json.dumps(list(questions), sort_keys=True).encode("utf-8")).hexdigest()[:12]


def stale_reason(q: dict, entry) -> str:
    """Why a question cannot be asked now, empty when it can: its fact is gone, withdrawn or changed."""
    if entry is None:
        return "the fact %s is not in the knowledge base" % q["kb"]
    if entry.is_retired:
        return "the fact %s is retired" % q["kb"]
    if q.get("mark") and q["mark"] != statement_mark(entry.statement):
        return "the statement of %s changed since the question was reviewed" % q["kb"]
    return ""


def check_set(questions: Sequence[dict], where=None) -> list[str]:
    """What the reviewer of the set has to look at: one line per question that no longer fits its fact."""
    from awb import kb

    by = {e.id: e for e in kb.load(where)}
    out = []
    for q in questions:
        e = by.get(q["kb"])
        why = stale_reason(q, e)
        if not why and not q.get("mark"):
            why = "no statement mark yet (awb kb bench check --stamp)"
        if not why and e.grade != "live":
            why = "the fact %s is of grade %s, not live" % (q["kb"], e.grade)
        if not why and e.is_expired():
            why = "the fact %s is past its expiry" % q["kb"]
        if why:
            out.append("%s: %s" % (q["id"], why))
    return out


def stamp_set(path: Path, where=None) -> int:
    """Write the statement mark of every question whose fact stands; the count of marks that changed. The review
    of the set is the owner's: a mark says the question was read against this statement."""
    from awb import kb, safefile

    questions = load_set(path)
    by = {e.id: e for e in kb.load(where)}
    changed = 0
    for q in questions:
        e = by.get(q["kb"])
        if e is None or e.is_retired:
            continue
        mark = statement_mark(e.statement)
        changed += q.get("mark") != mark
        q["mark"] = mark
    if changed:
        text = "".join(json.dumps(q, ensure_ascii=False) + "\n" for q in questions)
        safefile.write_atomic(path, text, mode=0o644, chmod=True)
    return changed


_FLAVOR_RE = re.compile(r"\b[a-z]{1,3}[0-9][a-z]{0,2}\.[a-z0-9]+(?:\.[0-9]+)?\b")
_CODE_RE = re.compile(r"\b[A-Z][A-Za-z]{1,10}\.[0-9]{3,5}\b")
_LIMIT_RE = re.compile(r"(?i)\b(?:at most|maximum|limit|up to|quota|default)\b")


def candidates(where=None, tag: str | None = None, top: int = 30) -> tuple[list[tuple[str, object]], int]:
    """(kind guess, entry) of facts that would make a question, and how many the exit check left out: grade live,
    scope tcp, class stable or api, standing, a short statement. Only the ones shown go through the exit check of
    the facts (a set file is public), so a call costs a handful of name checks."""
    from awb import kb

    top = max(1, min(int(top), 60))
    found = []
    for e in kb.load(where):
        s = e.statement
        if (e.is_retired or e.scope != "tcp" or e.grade != "live" or e.cls not in ("stable", "api")
                or e.is_expired() or len(s) > 260 or (tag and tag not in e.tags)):
            continue
        if e.negative:
            kind = "yesno"
        elif _LIMIT_RE.search(s) and re.search(r"\d", s):
            kind = "number"
        elif _CODE_RE.search(s) or _FLAVOR_RE.search(s):
            kind = "name"
        else:
            continue
        found.append((kind, e))
    # a spread over the kinds, the stable class first, then by id: the same call proposes the same list
    order = {"number": 0, "yesno": 1, "name": 2}
    found.sort(key=lambda ke: (ke[1].cls != "stable", ke[1].id))
    picked: list[tuple[str, object]] = []
    for kind in sorted(order, key=order.get):
        picked += [ke for ke in found if ke[0] == kind][:max(1, top // 3)]
    picked = picked[:top]
    shown, left = kb.exit_screen([e for _, e in picked])
    keep = {e.id for e in shown}
    return [ke for ke in picked if ke[1].id in keep], left


# --------------------------------------------------------------------------- scoring

_ANSWER_RE = re.compile(r"(?im)^[ \t>*_#-]*ANSWER[ \t*_]*:[ \t*_]*(.*)$")
_FACT_RE = re.compile(r"(?im)^[ \t>*_#-]*FACT[ \t*_]*:[ \t*_]*(.*)$")
_KB_RE = re.compile(r"\b%s\b" % codes.KB_WIDE)
_DATE_RE = re.compile(r"\b\d{4}-\d{2}-\d{2}\b|\b\d{1,2}\.\d{1,2}\.\d{4}\b")
_NUMBER_RE = re.compile(r"(?<![\w.])-?\d{1,3}(?:[,_]\d{3})+(?:\.\d+)?(?![\w])|(?<![\w.])-?\d+(?:\.\d+)?(?![\w])")
_YESNO_RE = re.compile(r"(?i)\b(yes|no)\b")
_UNKNOWN_RE = re.compile(r"(?i)^\W*(?:unknown|none|n/a|not known|no checked fact)\b")
_WORD_NUMBERS = {w: n for n, w in enumerate(
    "zero one two three four five six seven eight nine ten eleven twelve".split())}
_WORD_RE = re.compile(r"(?i)\b(%s)\b" % "|".join(_WORD_NUMBERS))


def _number(text: str) -> float | None:
    m = _NUMBER_RE.search(text)
    return float(re.sub(r"[,_]", "", m.group(0))) if m else None


def _numbers(text: str) -> list[float]:
    """Every number of a text in its order; one to twelve as words count, fact ids and dates do not."""
    text = _WORD_RE.sub(lambda m: str(_WORD_NUMBERS[m.group(1).lower()]), _DATE_RE.sub(" ", _KB_RE.sub(" ", text)))
    return [float(re.sub(r"[,_]", "", m.group(0))) for m in _NUMBER_RE.finditer(text)]


def _named(name: str, text: str) -> bool:
    """`name` stands in `text` as a whole word, whatever the case."""
    return re.search(r"(?i)(?<![A-Za-z0-9])%s(?![A-Za-z0-9])" % re.escape(name), text) is not None


def _show(n: float) -> str:
    return ("%f" % n).rstrip("0").rstrip(".")


def parse_answer(text: str) -> tuple[str | None, list[str]]:
    """(the value of the last ANSWER line or None, the fact ids of the FACT line, else of the whole text)."""
    answers = _ANSWER_RE.findall(text or "")
    value = answers[-1].strip().strip("*_` ") if answers else None
    facts = _FACT_RE.findall(text or "")
    return (value or None), _KB_RE.findall(facts[-1] if facts else (text or ""))


def score_value(q: dict, hay: str) -> tuple[str, str] | None:
    """(verdict, reason) of the value alone by the grading rule, None when the rule needs the judge."""
    g, expected = q["grading"], q["expected"]
    if g["type"] == "text":
        return None
    if _UNKNOWN_RE.search(hay):
        return "wrong", "said unknown, expected %s" % expected
    if g["type"] == "yesno":
        m = _YESNO_RE.search(_KB_RE.sub(" ", hay))
        if not m:
            return "wrong", "neither yes nor no"
        said = m.group(1).lower()
        return ("right", "") if said == expected else ("wrong", "said %s, expected %s" % (said, expected))
    if g["type"] == "number":
        want, tol = _number(expected), float(g.get("tolerance", 0))
        got = _numbers(hay)
        if not got:
            return "wrong", "no number, expected %s" % _show(want)
        if abs(got[0] - want) <= tol:
            return "right", ""
        if any(abs(n - want) <= tol for n in got):
            return "partial", "%s is there, after %s" % (_show(want), _show(got[0]))
        return "wrong", "said %s, expected %s" % (_show(got[0]), _show(want))
    accept = g.get("accept") or [expected]
    if not any(_named(a, hay) for a in accept):
        return "wrong", "%s is not named" % accept[0]
    also = [f for f in g.get("forbidden", []) if _named(f, hay)]
    if also:
        return "partial", "names %s as well" % also[0]
    return "right", ""


def score(q: dict, text: str, judged: tuple[str, str] | None = None) -> tuple[str, str]:
    """(right|partial|wrong|unjudged, a one-line reason) of one answer. `judged` is the judge's verdict of a
    question graded `text`. A right value without the ANSWER line or without the proving fact is partial: the
    form and the citation are what a session relies on."""
    if not (text or "").strip():
        return "wrong", "no answer"
    value, cited = parse_answer(text)
    got = score_value(q, value if value is not None else text)
    if got is None:
        if judged is None:
            return "unjudged", "needs the judge"
        got = judged
    verdict, reason = got
    if verdict == "right" and value is None:
        return "partial", "right value, no ANSWER line"
    if verdict == "right" and q["kb"] not in cited:
        return "partial", "right value, %s" % ("names %s, not %s" % (cited[0], q["kb"]) if cited
                                               else "the proving fact %s is not named" % q["kb"])
    return verdict, reason or "as expected"


def parse_judge(text: str) -> tuple[str, str] | None:
    m = re.search(r"(?im)^\W*(right|partial|wrong)\b\W*(.*)$", text or "")
    if not m:
        return None
    return m.group(1).lower(), " ".join(m.group(2).split())[:160] or "the judge gave no reason"


# --------------------------------------------------------------------------- the prompt

def context(q: dict, entries: Sequence, find) -> list:
    """The facts a question is asked with: the proving one and the nearest others of `find`, in id order so the
    place says nothing."""
    proof = next(e for e in entries if e.id == q["kb"])
    near = [e for _, e in find(q["question"]) if not e.is_retired and e.id != proof.id][:CONTEXT_FACTS - 1]
    return sorted([proof] + near, key=lambda e: e.id)


def user_text(q: dict, facts: Sequence) -> str:
    lines = ["Question: %s" % q["question"], "", "Facts:"]
    lines += ["%s (%s, checked %s): %s" % (e.id, e.grade, e.checked, " ".join(e.statement.split())) for e in facts]
    return "\n".join(lines) + "\n"


def judge_text(q: dict, answer: str) -> str:
    return "Question: %s\nExpected answer: %s\nAnswer to grade: %s\n" % (
        q["question"], q["expected"], " ".join(answer.split())[:1000])


# --------------------------------------------------------------------------- models and pots

def model_id(name: str) -> str:
    """The full id of an alias (fable, opus, sonnet, haiku), else the name as given."""
    if not isinstance(name, str) or not MODEL_RE.fullmatch(name):
        raise BenchError("a model is an alias or an id, letters, digits, dots and dashes")
    return core.MODEL_IDS.get(name, name)


def _alias(mid: str) -> str:
    return next((a for a, i in core.MODEL_IDS.items() if i == mid), mid)


def default_judge(tested: str) -> str:
    """The judge when none is named: Opus, or Sonnet when Opus is the one tested."""
    return core.MODEL_IDS["sonnet" if tested == core.MODEL_IDS["opus"] else "opus"]


def pot_for(model: str, cls: str | None, decision: dict | None, pot: str | None = None) -> str:
    """login or key for a run of `model`: `pot` when named, else the pot the budget decision gives the class, else
    the login. Raises BenchError where the budget closes that pot: a closed weekly window, a credit in save mode,
    Fable on the key beyond its cap."""
    if cls is not None and cls not in core.CLASSES:
        raise BenchError("the class is one of %s" % ", ".join(core.CLASSES))
    if pot is None:
        pot = core.model_for(decision, cls)[1] if cls else "login"
        pot = pot if pot in ("login", "key") else "login"
    if pot not in ("login", "key"):
        raise BenchError("the pot is login or key")
    if not decision:
        return pot
    alias = _alias(model)
    if pot == "login":
        closed = (decision.get("subscription") or {}).get("closed") or []
        if "all" in closed or alias in closed:
            raise BenchError("the weekly window of %s is closed on the login: wait for the reset or give --pot key"
                             % ("all models" if "all" in closed else alias))
    else:
        if (decision.get("credit") or {}).get("mode") == "save":
            raise BenchError("the credit is in save mode: no bench run on the key")
        if alias == "fable" and not (decision.get("applied") or {}).get("fable_on_key", True):
            raise BenchError("the Fable cap from the credit is reached: no bench run of Fable on the key")
    return pot


def _decision() -> dict | None:
    """The budget decision of now, None when the readings are not this user's to read."""
    try:
        from awb import budget

        return budget.current()
    except Exception:
        return None


def client_ask(model: str, system: str, user: str) -> Reply:
    """The login pot: the client of the calling user, one answer without a tool, as `awb write translate` runs it.
    It starts in the folder of the caller: on a sealed host the hooks refuse a session outside a project, so a
    working session runs the bench in its project folder."""
    from awb import translate

    c = translate.default_client(model)
    if c is None:
        raise BenchError("no client binary here: the login pot needs the client of this user")
    try:
        from awb import side

        env = side._environment()
    except Exception:
        env = dict(os.environ)
    env[translate.CALL_ENV] = "1"
    try:
        r = subprocess.run(c.argv(system), input=user.encode("utf-8"), cwd=os.getcwd(), env=env,
                           capture_output=True, timeout=CALL_TIMEOUT)
    except subprocess.TimeoutExpired:
        raise BenchError("no answer within %d seconds" % CALL_TIMEOUT) from None
    except OSError as err:
        raise BenchError("the client did not start (%s)" % type(err).__name__) from None
    try:
        obj = json.loads(r.stdout.decode("utf-8", errors="replace"))
    except ValueError:
        obj = None
    if isinstance(obj, list):
        obj = next((a for a in reversed(obj) if isinstance(a, dict) and a.get("type") == "result"), None)
    if not isinstance(obj, dict):
        raise BenchError("the client ended with exit %d and no answer the command can read" % r.returncode)
    text = obj.get("result") if isinstance(obj.get("result"), str) else ""
    if obj.get("is_error") or r.returncode != 0 or obj.get("subtype") != "success":
        said = " ".join(text.split())[:120] if obj.get("is_error") else ""
        raise BenchError("the client ended with an error%s" % (": " + said if said else ""))
    usage = obj.get("usage") if isinstance(obj.get("usage"), dict) else {}
    cost = obj.get("total_cost_usd")
    return Reply(text, float(cost) if isinstance(cost, (int, float)) and not isinstance(cost, bool) else None,
                 _int(usage.get("input_tokens")), _int(usage.get("output_tokens")))


def key_ask(model: str, system: str, user: str) -> Reply:
    """The key pot: the key of the Ask path, counted against its daily budget of questions and tokens."""
    from awb import translate

    ask, pair = translate._ask_module(), translate.default_sender()
    if ask is None or pair is None:
        raise BenchError("the key of the Ask path is not readable for this user: give --pot login")
    left_q, left_t = ask.budget_left()
    if left_q <= 0 or left_t <= 0:
        raise BenchError("the daily budget of the Ask path is used up; it resets at midnight")
    sender, key = pair
    tin = tout = 0
    try:
        resp = sender({"model": model, "max_tokens": CALL_TOKENS, "system": system,
                       "messages": [{"role": "user", "content": user}]}, key)
        usage = resp.get("usage") or {}
        tin, tout = _int(usage.get("input_tokens")), _int(usage.get("output_tokens"))
    except ask.AskError as err:
        raise BenchError(str(err)) from None
    finally:
        try:
            ask.spend(tin + tout, questions=1)
        except OSError:
            pass
    text = "\n".join(b.get("text", "") for b in resp.get("content") or [] if b.get("type") == "text")
    return Reply(text, None, tin, tout)


def _int(value) -> int:
    return value if isinstance(value, int) and not isinstance(value, bool) and value >= 0 else 0


def cost_of(reply: Reply) -> tuple[float, bool]:
    """(USD of one call, whether it is the guard estimate): the cost the path reports, else the tokens at the
    guard rate."""
    if reply.usd is not None:
        return max(0.0, reply.usd), False
    return (reply.tokens_in * GUARD_USD_PER_MTOK[0] + reply.tokens_out * GUARD_USD_PER_MTOK[1]) / 1e6, True


# --------------------------------------------------------------------------- one run

def run(questions: Sequence[dict], model: str, ask: Ask, *, judge: str | None = None, cls: str | None = None,
        pot: str = "login", max_calls: int = MAX_CALLS, max_usd: float = MAX_USD, where=None,
        now: float | None = None) -> dict:
    """Ask every question of the set and score it. Returns the run: totals, calls, cost and one row per question.
    A cap that is reached stops the run and the questions left are skipped; three failed calls in a row stop it
    too. `judge` None leaves a `text` question unjudged."""
    from awb import kb

    model = model_id(model)
    if judge is not None:
        judge = model_id(judge)
        if judge == model:
            raise BenchError("the judge must be another model than the one tested")
    if max_calls < 1 or not max_usd > 0:
        raise BenchError("the caps must be above zero")
    now = time.time() if now is None else now
    entries = kb.load(where)
    by = {e.id: e for e in entries}
    state = {"calls": 0, "usd": 0.0, "estimated": False, "tin": 0, "tout": 0, "stopped": "", "failed": 0}

    def call(who: str, system: str, user: str) -> Reply | None:
        """One call inside the caps; None when a cap stopped the run (then nothing was asked)."""
        if state["stopped"]:
            return None
        if state["calls"] >= max_calls:
            state["stopped"] = "the call cap of %d" % max_calls
        elif state["usd"] >= max_usd:
            state["stopped"] = "the cost cap of %.2f USD" % max_usd
        if state["stopped"]:
            return None
        state["calls"] += 1
        try:
            reply = ask(who, system, user)
        except BenchError:
            state["failed"] += 1
            if state["failed"] >= ERRORS_IN_A_ROW:
                state["stopped"] = "%d calls in a row failed" % ERRORS_IN_A_ROW
            raise
        state["failed"] = 0
        usd, estimated = cost_of(reply)
        state["usd"] += usd
        state["estimated"] = state["estimated"] or estimated
        state["tin"] += reply.tokens_in
        state["tout"] += reply.tokens_out
        return reply

    rows = []
    for q in questions:
        row = {"id": q["id"], "kb": q["kb"], "type": q["grading"]["type"], "by": "check", "answer": ""}
        why = stale_reason(q, by.get(q["kb"]))
        if why:
            rows.append(dict(row, verdict="stale", reason=why))
            continue
        try:
            reply = call(model, SYSTEM, user_text(q, context(q, entries, lambda text: kb.find(text, where))))
            if reply is None:
                rows.append(dict(row, verdict="skipped", reason=state["stopped"]))
                continue
            row["answer"] = " ".join(reply.text.split())[:ANSWER_CHARS]
            judged = None
            if q["grading"]["type"] == "text" and judge is not None and reply.text.strip():
                row["by"] = "judge"
                verdict = call(judge, JUDGE_SYSTEM, judge_text(q, parse_answer(reply.text)[0] or reply.text))
                if verdict is None:
                    rows.append(dict(row, verdict="skipped", reason=state["stopped"]))
                    continue
                judged = parse_judge(verdict.text)
                if judged is None:
                    rows.append(dict(row, verdict="unjudged", reason="the judge gave no verdict"))
                    continue
            verdict, reason = score(q, reply.text, judged)
            rows.append(dict(row, verdict=verdict, reason=reason))
        except BenchError as err:
            rows.append(dict(row, verdict="error", reason=" ".join(str(err).split())[:160]))
    totals = {v: sum(r["verdict"] == v for r in rows) for v in VERDICTS + NOT_SCORED}
    return {"version": VERSION, "at": core.iso(now), "model": model, "class": cls, "pot": pot, "judge": judge,
            "set": set_mark(questions), "questions": len(questions), "totals": totals, "calls": state["calls"],
            "usd": round(state["usd"], 4), "usd_estimated": state["estimated"],
            "tokens": {"in": state["tin"], "out": state["tout"]}, "stopped": state["stopped"], "rows": rows}


# --------------------------------------------------------------------------- the runs kept

def run_id(result: dict) -> str:
    at = dt.datetime.fromtimestamp(core.parse_time(result["at"]), dt.timezone.utc)
    return "%s-%s" % (at.strftime("%Y-%m-%d-%H%M%S"), re.sub(r"[^A-Za-z0-9.\-]", "-", result["model"])[:64])


def write_run(result: dict, where=None) -> Path:
    """One JSON file per run, named by its time (UTC) and model; a second run of the same second is refused."""
    from awb import safefile

    base = folder(where)
    if where is None or isinstance(where, config.Paths):
        config.make_dir(base, 0o750, shared=True)
    else:
        base.mkdir(parents=True, exist_ok=True)
    path = base / (run_id(result) + ".json")
    try:
        safefile.write_atomic(path, json.dumps(result, indent=1, sort_keys=True, ensure_ascii=False) + "\n",
                              mode=0o640, chmod=True, overwrite=False)
    except FileExistsError:
        raise BenchError("a run of this model and second is already written") from None
    return path


def resolve(name: str, where=None) -> tuple[str, dict]:
    """A run by a file, by its id or by a model (its newest run)."""
    path = Path(name)
    if path.suffix == ".json" and path.is_file():
        obj = benchruns._read_run(path)
        if obj is None:
            raise BenchError("the file is no run of the bench")
        return path.stem, obj
    kept = runs(where)
    for rid, obj in kept:
        if rid == name:
            return rid, obj
    try:
        mid = model_id(name)
    except BenchError:
        mid = None
    for rid, obj in kept:
        if obj["model"] == mid:
            return rid, obj
    raise BenchError("no run found: give a file, a run id of awb kb bench runs or a model with a run")


def summary(result: dict) -> str:
    t = result["totals"]
    rest = sum(t.get(v, 0) for v in NOT_SCORED)
    return "%s on the %s, %d questions: %d right, %d partial, %d wrong%s; %d calls, %s%.2f USD" % (
        result["model"], result.get("pot") or "login", result.get("questions", len(result["rows"])),
        t.get("right", 0), t.get("partial", 0), t.get("wrong", 0), ", %d not scored" % rest if rest else "",
        result.get("calls", 0), "at most " if result.get("usd_estimated") else "", result.get("usd", 0.0))


def compare(a: dict, b: dict) -> dict:
    """Where two runs differ: {"same": n, "rows": [(id, kb, verdict a, verdict b, reason a, reason b)], "only_a":
    [ids], "only_b": [ids], "sets": whether both ran the same set}."""
    ra, rb = {r["id"]: r for r in a["rows"]}, {r["id"]: r for r in b["rows"]}
    rows, same = [], 0
    for qid, x in ra.items():
        y = rb.get(qid)
        if y is None:
            continue
        if x["verdict"] == y["verdict"]:
            same += 1
        else:
            rows.append((qid, x.get("kb", ""), x["verdict"], y["verdict"], x.get("reason", ""), y.get("reason", "")))
    return {"same": same, "rows": rows, "only_a": [i for i in ra if i not in rb],
            "only_b": [i for i in rb if i not in ra], "sets": a.get("set") == b.get("set")}


# --------------------------------------------------------------------------- the command

def _cmd_run(args) -> int:
    questions = load_set(args.set)
    if args.limit:
        questions = questions[:max(1, args.limit)]
    model = model_id(args.model)
    judge = None if args.no_judge else model_id(args.judge) if args.judge else default_judge(model)
    pot = pot_for(model, args.cls, _decision(), args.pot)
    result = run(questions, model, key_ask if pot == "key" else client_ask, judge=judge, cls=args.cls, pot=pot,
                 max_calls=args.max_calls, max_usd=args.max_usd)
    path = write_run(result)
    print("awb kb bench: " + summary(result))
    for r in result["rows"]:
        if r["verdict"] != "right":
            print("  %-4s %-8s %s  %s" % (r["id"], r["verdict"], r["kb"], r["reason"]))
    if result["stopped"]:
        print("stopped by %s: the questions left are skipped and the run does not count for the budget reminder"
              % result["stopped"])
    print("written: %s" % path.name)
    return 1 if result["stopped"] else 0


def _cmd_compare(args) -> int:
    (ida, a), (idb, b) = resolve(args.a), resolve(args.b)
    print("A %s: %s" % (ida, summary(a)))
    print("B %s: %s" % (idb, summary(b)))
    c = compare(a, b)
    if not c["sets"]:
        print("the two runs asked different sets: only the questions with the same id are compared")
    for qid, kbid, va, vb, _, why in c["rows"]:
        print("  %-4s %s  %s -> %s  %s" % (qid, kbid, va, vb, why))
    for label, ids in (("A", c["only_a"]), ("B", c["only_b"])):
        if ids:
            print("only in %s: %s" % (label, ", ".join(ids)))
    print("%d questions differ, %d have the same verdict" % (len(c["rows"]), c["same"]))
    return 0


def _cmd_runs(args) -> int:
    kept = runs()
    for rid, r in kept[:args.top]:
        print("%s  %s%s" % (rid, summary(r), "  (stopped)" if r.get("stopped") else ""))
    if not kept:
        print("no bench run yet: awb kb bench run --model MODEL")
    return 0


def _cmd_check(args) -> int:
    path = Path(args.set) if args.set else SET_FILE
    if args.stamp:
        print("%d statement marks written" % stamp_set(path))
    questions = load_set(path)
    problems = check_set(questions)
    for line in problems:
        print(line)
    print("awb kb bench check: %d questions, %s" % (len(questions), "%d to review" % len(problems) if problems
                                                    else "each fits its fact"))
    return 1 if problems else 0


def _cmd_candidates(args) -> int:
    found, left = candidates(tag=args.tag, top=args.top)
    for kind, e in found:
        print("%s  %-6s %-6s %s  %s" % (e.id, kind, e.cls, ",".join(e.tags), " ".join(e.statement.split())))
    print("%d candidates%s; a question goes into the set by hand, with its expected answer" % (
        len(found), ", %d left out by the exit check" % left if left else ""))
    return 0


def _parser():
    from awb.cli import SafeParser

    ap = SafeParser(prog="awb kb bench", description="A short set of typical questions, asked of a model before a "
                                                     "task class moves to it.")
    sub = ap.add_subparsers(dest="command", parser_class=SafeParser)
    s = sub.add_parser("run", help="ask a model every question of the set, score the answers and keep the run")
    s.add_argument("--model", required=True, help="the model to test: fable, opus, sonnet, haiku or a full id")
    s.add_argument("--class", dest="cls", default=None, choices=core.CLASSES,
                   help="the task class the model is meant for: the run uses the pot the budget gives that class")
    s.add_argument("--pot", default=None, choices=("login", "key"), help="the pot to ask from (default: of the "
                                                                         "class, else the login)")
    s.add_argument("--judge", default=None, help="the model that grades a text answer (default: opus, or sonnet "
                                                 "when opus is tested); never the model tested")
    s.add_argument("--no-judge", action="store_true", help="leave the text questions unjudged")
    s.add_argument("--max-calls", type=int, default=MAX_CALLS, help="stop after this many calls (default %d)"
                                                                    % MAX_CALLS)
    s.add_argument("--max-usd", type=float, default=MAX_USD, help="stop once the run cost this much (default %.2f)"
                                                                  % MAX_USD)
    s.add_argument("--set", type=Path, default=None, help="another question set (default eval/kb-bench/questions.jsonl)")
    s.add_argument("--limit", type=int, default=0, help="only the first N questions")
    s.set_defaults(func=_cmd_run)
    s = sub.add_parser("compare", help="where two runs differ")
    s.add_argument("a", help="a run file, a run id or a model (its newest run)")
    s.add_argument("b", help="the run to compare it with")
    s.set_defaults(func=_cmd_compare)
    s = sub.add_parser("runs", help="the runs kept, newest first")
    s.add_argument("--top", type=int, default=20)
    s.set_defaults(func=_cmd_runs)
    s = sub.add_parser("check", help="the question set against the knowledge base")
    s.add_argument("--stamp", action="store_true", help="write the statement mark of every question (after a review)")
    s.add_argument("--set", type=Path, default=None)
    s.set_defaults(func=_cmd_check)
    s = sub.add_parser("candidates", help="facts of grade live that would make a question")
    s.add_argument("--tag", default=None)
    s.add_argument("--top", type=int, default=30)
    s.set_defaults(func=_cmd_candidates)
    return ap


COMMANDS = ("run", "compare", "runs", "check", "candidates")
"""The words after `awb kb bench` that belong to this module; anything else is the find bench of awb/kb.py
(`awb kb bench [--top N] FILE`)."""


def main(argv: list[str] | None = None) -> int:
    """`awb kb bench run|compare|runs|check|candidates`. Exit 0 ok, 1 a stopped run or a set to review, 2 usage
    or error."""
    from awb import kb

    ap = _parser()
    try:
        args = ap.parse_args(argv)
    except SystemExit as exc:
        return exc.code if isinstance(exc.code, int) else 2
    func = getattr(args, "func", None)
    if func is None:
        ap.print_usage(sys.stderr)
        return 2
    try:
        return func(args)
    except (BenchError, kb.KBError, core.BudgetError) as err:
        print("awb kb bench: %s" % err, file=sys.stderr)
        return 2
    except OSError as err:
        print("awb kb bench: %s (operating system error)" % type(err).__name__, file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
