"""`awb anon crosscheck`: a second model reads the anonymised copies of recent imports and points at personal data
the name finder left in them (docs/pii-crosscheck.md).

    awb anon crosscheck [--since DATE] [--all] [--model MODEL] [--max-tokens N] [--max-usd X]
    awb anon crosscheck log [--all]
    awb anon crosscheck confirm XC-0001 [--as person|company|place] [...]
    awb anon crosscheck refuse XC-0001 [...]
    awb anon crosscheck status

Every model has blind spots it repeats, so the filter is checked by another reader than the one that built it. The
run reads only the copies of the outbox (`<shared>/outbox/<CUST-XXXX or tcp-xxxx>/<file id>.md` and the paste
copies), never an original, never the vault, never a report. A folder or a file that is a link, a file whose name is
not a file id or a paste name and everything outside the outbox is left out (`copies`, `read_copy`).

A copy goes to the model in numbered lines. The model answers with one JSON object per finding: the line, the kind
and the words. The words are used once, in memory, to find the columns on that line, and are dropped: the log
(`<shared>/crosscheck/findings.tsv`) holds an id, the day, the customer or project code, the file, the line, the
columns, the kind, the model and a state, never a value. A finding is a candidate miss until the owner decides.

The model is the one of the task class mechanical of the model budget (`awb budget model mechanical`), the cheapest
class, from its pot: the client of the user who runs the command for the pot login (one answer, no tool, as `awb
write translate` starts it), the Ask path for the pot key (its key, its daily token budget, half of which stays for
the Ask page). The other pot is never taken in its place. `--model` names another model of the same pot.

The cost cap of one run: `--max-tokens` (CAP_TOKENS) is checked before every call with the size of the call (its
characters / 3 plus the answer limit), so a call that would pass the cap is never made; `--max-usd` (CAP_USD) stops
the run once the cost the client reports reaches it. A run that stops on a cap ends with exit 3 and leaves the rest
for the next night: a copy counts as checked only when every part of it was read (`checked.tsv`, by its sha256).

In lean mode (`lean = on` in the host file, awb/contextlean.py) the runs of one ISO week on the pot login share a
token cap (`lean_cap_crosscheck`, 400000 without the line): a run takes what the week has left as its token cap,
and with less than LEAN_MIN_TOKENS left it does not start, says so and ends with exit 3. The model is not changed:
the copies wait for the next week or for a run of the owner by hand, and `awb owner status` shows the job at its cap.

`confirm` is the owner's (never the work user, never inside an assistant session): it reads the words at the
logged columns from the copy, which must be unchanged since the finding, and registers them as a form through the
review path of the intake (`candidates.apply`, the same write as a marked line of `awb register review`): a person
or a place under the customer, a company as a code of its own. The matcher finds a registered form before every
guessing rule, so the next import and `awb import CODE --redo` wipe it. A finding of another kind (mail, phone,
address, id, other) is confirmed as `pattern`: no form exists for it, development adds a case to the calibration
pack (calibration/redteam/wipe/) with invented values of the same shape. `refuse` closes a false alarm and makes
its words a standing exception (`exceptions.tsv`: a digest of the words, the day and the id, never the words), so the
next run drops them wherever the model points at them again. The owner console does both by clicks
(awb/tcp/web/crosscheck_review.py); the decisions of the owner and the nightly run of the work user meet under one
lock (`.lock`) and a run never writes an older state over a decision.

A copy counts as read only when every answer on it has the asked form: the word NONE or one finding object per
line (`answer_read`). Any other answer leaves the copy out of `checked.tsv`, the run line counts it as not read and
the run ends as failed. The nightly run sends two control lines with an invented name first (CANARY): a model path
that finds nothing on them ends the run as failed.

Nothing here prints or stores a value. Exit codes: 0 done, 1 a refused decision, 2 usage or read problem, no model
path, a failed call or a copy that was not read, 3 a cap stopped the run.
"""
from __future__ import annotations

import contextlib
import datetime as _dt
import fcntl
import hashlib
import json
import os
import re
import subprocess
import sys
import time
from dataclasses import dataclass
from pathlib import Path

from awb import codes, config, safefile

EXIT_OK, EXIT_REFUSED, EXIT_ERROR, EXIT_STOPPED = 0, 1, 2, 3

FOLDER = "crosscheck"
FINDINGS_NAME = "findings.tsv"
CHECKED_NAME = "checked.tsv"
RUNS_NAME = "runs.tsv"
EXCEPTIONS_NAME = "exceptions.tsv"
LOCK_NAME = ".lock"
FINDINGS_HEAD = ("id", "found", "code", "file", "line", "start", "end", "kind", "model", "state", "sha", "decided")
CHECKED_HEAD = ("code", "file", "sha", "checked", "model")
RUNS_HEAD = ("at", "model", "pot", "files", "parts", "findings", "tokens", "usd", "end")
EXCEPTIONS_HEAD = ("digest", "added", "from")
EXCEPTION_SALT = "awb-crosscheck-exception"
REFUSED_EXCEPTION = "refused: a false alarm, its words are a standing exception from now on"
REFUSED_PLAIN = "refused: a false alarm; no exception, the copy changed since the finding"

CANDIDATE, CONFIRMED, PATTERN, REFUSED = "candidate", "confirmed", "pattern", "refused"
KINDS = ("person", "company", "place", "mail", "phone", "address", "id", "other")
FORM_KINDS = {"person": "p", "company": "o", "place": "s"}
"""The kinds a register form exists for, with the mark of the review path (awb/candidates.py MARKS)."""

CLASS = "mechanical"
"""The task class of the model budget this command runs in: the cheapest one."""
CAP_TOKENS = 200_000
LEAN_JOB = "crosscheck"
LEAN_MIN_TOKENS = 20_000
"""In lean mode a run on the login starts only while this much of the week's token cap is left (awb/contextlean.py):
less does not carry the control lines and one part of a copy."""
CAP_USD = 1.0
MAX_OUT = 2000
"""The answer limit of one call in tokens: findings are short lines."""
PART_CHARS = 24_000
"""The characters of one call: a copy longer than this goes in parts, cut at a line."""
MAX_COPY_BYTES = 4 * 1024 * 1024
SINCE_DAYS = 7
CLIENT_TIMEOUT = 300
MAX_FINDINGS_PER_PART = 50
MAX_FORM = 80
"""A form longer than this is no name: confirm refuses it."""

COPY_RE = re.compile(r"(?:%s|(?:mail|transcript|table|paste)-\d{4}-\d{2}-\d{2}-\d{1,4})\.(?:md|csv)" % codes.FILE_ID)
ID_RE = re.compile(r"XC-\d{4,}")
MODEL_RE = re.compile(r"[A-Za-z0-9][A-Za-z0-9.\-\[\]]{0,63}")

SYSTEM = """You check a text that a name filter has already cleaned. Your one task: point at personal or \
identifying data the filter missed.

The filter replaced what it found. These replacements are correct and are never a finding: codes like CUST-Q7M4, \
CUST-Q7M4-PERS-2, ORG-AB2C, MAIL-AB2C, tcp-q7m4, F-AB2C, KB-AB2C, and tokens in square brackets like [person 1], \
[company 2], [place 1], [name 3], [owner], [withheld], [secret], [path].

A finding is one of these kinds, still written out in the text:
- person: the name of a natural person (first name, surname, both, initials with a surname)
- company: the name of a customer, partner or other private organisation
- place: a street, a site or a small town that points at a customer
- mail: a mail address
- phone: a phone number
- address: a postal address
- id: a personal or company identifier (tax number, register number, account, customer number, login of a person)
- other: anything else that identifies a person

Never a finding: cloud vendors, products, services, standards, technologies, public authorities, countries, large \
cities, role words (Architect, Kunde), example hosts and documentation addresses.

Each line of the text starts with its number and a bar. Answer with one JSON object per line of your answer and \
nothing else, no prose and no code fence:
{"line": 12, "kind": "person", "text": "the exact words as written on that line"}
When you find nothing, answer with the single word NONE."""


class CrossError(Exception):
    """A problem of the cross-check. The message carries codes, ids, counts and line numbers, never a value."""


class Stopped(CrossError):
    """The run stopped on a cap or has no model path. The message says which."""


class NoPath(Stopped):
    """The run has no model path: no copy was read, so the run did not check anything."""


CANARY = ("The contact for the cutover is Xqarv Pomblet.", "Call him on +49 30 23125 417 before the window opens.")
"""Two lines with an invented name and a number of the range kept for fiction. The nightly run sends them first: a
model path that reports no finding on them is not reading: the run ends as failed before it reads a copy."""


# --------------------------------------------------------------------------- the state files (codes only)

def folder(p: config.Paths) -> Path:
    return p.shared / FOLDER


def _rows(path: Path, head: tuple[str, ...]) -> list[list[str]]:
    try:
        text = safefile.read_regular(path).decode("utf-8")
    except FileNotFoundError:
        return []
    except (OSError, ValueError) as err:
        raise CrossError("%s cannot be read (%s)" % (path.name, type(err).__name__)) from None
    out = []
    for line in text.splitlines():
        cells = line.split("\t")
        if not line or line.startswith("#") or tuple(cells) == head:
            continue
        if len(cells) == len(head):
            out.append(cells)
    return out


def _save(p: config.Paths, name: str, head: tuple[str, ...], rows: list[list[str]]) -> None:
    config.make_dir(folder(p), 0o750, shared=True)
    body = "\t".join(head) + "\n" + "".join("\t".join(r) + "\n" for r in rows)
    # chmod: the owner's service runs with umask 077 and the work user's run must still read what it wrote
    safefile.write_atomic(folder(p) / name, body.encode("utf-8"), mode=0o640, chmod=True)


@contextlib.contextmanager
def locked(p: config.Paths):
    """One writer of the state files at a time: the nightly run of the work user and a decision of the owner."""
    config.make_dir(folder(p), 0o750, shared=True)
    try:
        fd = os.open(folder(p) / LOCK_NAME, os.O_RDONLY | os.O_CREAT | os.O_NOFOLLOW | os.O_CLOEXEC, 0o640)
    except OSError as err:
        raise CrossError("the lock of the cross-check cannot be opened (%s)" % type(err).__name__) from None
    try:
        try:
            os.fchmod(fd, 0o640)        # the other user must open it too; refused when it is not ours, fine then
        except OSError:
            pass
        fcntl.flock(fd, fcntl.LOCK_EX)
        yield
    finally:
        os.close(fd)


def _merged(disk: list[list[str]], mine: list[list[str]]) -> list[list[str]]:
    """The rows of a run with every decision made on disk meanwhile: a decided row of the file wins."""
    decided = {r[0]: r for r in disk if r[9] != CANDIDATE}
    out = [decided.get(r[0], r) for r in mine]
    ids = {r[0] for r in out}
    return out + [r for r in disk if r[0] not in ids]


def digest(words: str) -> str:
    """The key of a standing exception: a digest of the words as the model would point at them again (white
    space folded, case folded). The words themselves are never stored."""
    norm = " ".join(words.split()).casefold()
    return hashlib.sha256((EXCEPTION_SALT + "\0" + norm).encode("utf-8")).hexdigest()[:32]


def exceptions(p: config.Paths) -> set[str]:
    return {r[0] for r in _rows(folder(p) / EXCEPTIONS_NAME, EXCEPTIONS_HEAD)}


def findings(p: config.Paths) -> list[list[str]]:
    return _rows(folder(p) / FINDINGS_NAME, FINDINGS_HEAD)


def _today() -> str:
    return _dt.date.today().isoformat()


# --------------------------------------------------------------------------- the anonymised tree

@dataclass(frozen=True)
class Copy:
    code: str
    name: str
    mtime: float


def _is_folder_code(name: str) -> bool:
    return bool(codes.CUST_RE.fullmatch(name)) or codes.is_project_code(name)


def copies(p: config.Paths, since: float | None = None) -> list[Copy]:
    """The copies of the outbox, oldest first: regular files with the name of a file id or a paste, in a folder
    named by a customer or project code. A link is never followed, a report or a log is not a copy."""
    out: list[Copy] = []
    try:
        with os.scandir(p.outbox) as top:
            dirs = sorted((d for d in top if _is_folder_code(d.name) and d.is_dir(follow_symlinks=False)),
                          key=lambda d: d.name)
    except OSError:
        return out
    for d in dirs:
        try:
            with os.scandir(d.path) as inner:
                for f in inner:
                    if not COPY_RE.fullmatch(f.name) or not f.is_file(follow_symlinks=False):
                        continue
                    m = f.stat(follow_symlinks=False).st_mtime
                    if since is None or m >= since:
                        out.append(Copy(d.name, f.name, m))
        except OSError:
            continue
    return sorted(out, key=lambda c: (c.mtime, c.code, c.name))


def read_copy(p: config.Paths, code: str, name: str) -> bytes:
    """The bytes of one copy, opened below the outbox step by step without following a link. Raises CrossError
    for anything that is not a copy of the anonymised tree."""
    if not _is_folder_code(code) or not COPY_RE.fullmatch(name):
        raise CrossError("not a copy of the outbox")
    flags = os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW | os.O_CLOEXEC
    try:
        top = os.open(os.path.realpath(p.outbox), os.O_RDONLY | os.O_DIRECTORY | os.O_CLOEXEC)
        try:
            sub = os.open(code, flags, dir_fd=top)
            try:
                return safefile.read_regular(name, dir_fd=sub, cap=MAX_COPY_BYTES)
            finally:
                os.close(sub)
        finally:
            os.close(top)
    except (OSError, ValueError) as err:
        raise CrossError("%s/%s cannot be read (%s)" % (code, name, type(err).__name__)) from None


def _sha(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()[:32]


def parts(text: str, size: int = PART_CHARS) -> list[tuple[int, list[str]]]:
    """The lines of a copy in parts of at most `size` characters: (number of the first line, lines)."""
    out: list[tuple[int, list[str]]] = []
    first, block, used = 1, [], 0
    for n, line in enumerate(text.split("\n"), start=1):
        if block and used + len(line) + 1 > size:
            out.append((first, block))
            first, block, used = n, [], 0
        block.append(line)
        used += len(line) + 1
    if block and any(l.strip() for l in block):
        out.append((first, block))
    return out


def numbered(first: int, lines: list[str]) -> str:
    return "\n".join("%d| %s" % (first + i, l) for i, l in enumerate(lines))


# --------------------------------------------------------------------------- the model

@dataclass
class Answer:
    text: str
    tokens: int = 0
    usd: float | None = None


def estimate(system: str, user: str) -> int:
    """The tokens one call can cost at most, on the safe side: three characters a token and the full answer."""
    return (len(system) + len(user)) // 3 + MAX_OUT


def model_of(override: str | None = None) -> tuple[str, str]:
    """(model id, pot) of the class mechanical from the budget decision of now, the table of normal mode when no
    decision can be read. `override` names another model of the same pot."""
    from awb import budget_core as core

    decision = None
    try:
        from awb import budget

        decision = budget.current()
    except Exception:       # no state folder for this user, no rules file: the table of normal mode
        decision = None
    try:
        mid, pot = core.model_for(decision, CLASS)
    except Exception:
        mid, pot = core.model_for(None, CLASS)
    if override:
        if not MODEL_RE.fullmatch(override):
            raise CrossError("--model is the name of a model")
        mid = override
    return mid, pot


def _client_cwd(p: config.Paths, code: str) -> Path:
    """The folder the client is started in: the hooks of a sealed host refuse a call outside a project. The folder of
    a project of this code; for a copy whose code has no project folder (a customer registered before its first
    project, a project that was deleted) the folder of the first active project of the register, since the folder
    only admits the call and the copy is the same text wherever it is sent from. The shared side only when the
    register holds no project folder at all."""
    spare = None
    try:
        from awb import projects

        for pr in sorted(projects.load(p), key=lambda r: r.code):
            if not (pr.path and Path(pr.path).is_dir()):
                continue
            if code in (pr.code, pr.customer):
                return Path(pr.path)
            if spare is None and pr.state == "active":
                spare = Path(pr.path)
    except Exception:
        pass
    return spare or p.shared


class Client:
    """The pot login: the client of the user who runs the command, one answer per call, no tool."""

    def __init__(self, binary: str, model: str):
        from awb import translate

        self._t = translate
        self.cm = translate.ClientModel(binary, model, CLIENT_TIMEOUT)

    def __call__(self, system: str, user: str, cwd: Path) -> Answer:
        env = dict(os.environ)
        try:
            from awb import side

            env = side._environment()
        except Exception:
            pass
        env[self._t.CALL_ENV] = "1"
        try:
            r = subprocess.run(self.cm.argv(system), input=user.encode("utf-8"), cwd=str(cwd), env=env,
                               capture_output=True, timeout=self.cm.timeout)
        except subprocess.TimeoutExpired:
            raise CrossError("the client gave no answer within %d seconds" % self.cm.timeout) from None
        except OSError as err:
            raise CrossError("the client did not start (%s)" % type(err).__name__) from None
        try:
            answer = json.loads(r.stdout.decode("utf-8", errors="replace"))
        except ValueError:
            answer = None
        if isinstance(answer, list):
            answer = next((a for a in reversed(answer) if isinstance(a, dict) and a.get("type") == "result"), None)
        if not isinstance(answer, dict) or answer.get("is_error") or r.returncode != 0 \
                or answer.get("subtype") != "success":
            raise CrossError("the client ended with exit %d and no finished answer" % r.returncode)
        usage = answer.get("usage") if isinstance(answer.get("usage"), dict) else {}
        tokens = sum(int(usage.get(k) or 0) for k in ("input_tokens", "output_tokens",
                                                      "cache_creation_input_tokens", "cache_read_input_tokens"))
        cost = answer.get("total_cost_usd")
        text = answer.get("result")
        return Answer(text if isinstance(text, str) else "", tokens,
                      float(cost) if isinstance(cost, (int, float)) else None)


class AskPath:
    """The pot key: the Ask path of the platform with its key and its daily token budget. Half of the day's tokens
    stay for the Ask page; a call counts no question of the page."""

    def __init__(self, ask, key: str, model: str):
        self.ask, self.key, self.model = ask, key, model

    def __call__(self, system: str, user: str, cwd: Path) -> Answer:
        ask = self.ask
        left = ask.budget_left()[1]
        if left - estimate(system, user) < ask.DAILY_TOKENS // 2:
            raise Stopped("the daily token budget of the Ask path is half used: the rest stays for the Ask page")
        tokens = 0
        try:
            resp = ask.post({"model": self.model, "max_tokens": MAX_OUT, "system": system,
                             "messages": [{"role": "user", "content": user}]}, self.key)
            usage = resp.get("usage") or {}
            tokens = int(usage.get("input_tokens", 0)) + int(usage.get("output_tokens", 0))
            if resp.get("stop_reason") not in (None, "end_turn", "stop_sequence"):
                raise CrossError("the answer of the model did not end by itself: it is not read")
        except ask.AskError as err:
            raise CrossError(str(err)) from None
        finally:
            try:
                ask.spend(tokens, questions=0)
            except OSError:
                pass
        text = "\n".join(b.get("text", "") for b in resp.get("content") or [] if b.get("type") == "text")
        return Answer(text, tokens, None)


def default_sender(model: str, pot: str):
    """The model path of the pot, or None when it is not there for this user. Tests replace it."""
    from awb import translate

    if pot == "login":
        c = translate.default_client(model)
        return Client(c.client, model) if c else None
    ask = translate._ask_module()
    if ask is None:
        return None
    try:
        return AskPath(ask, ask.read_key(), model)
    except Exception:
        return None


# --------------------------------------------------------------------------- the answer of the model

def _spans(line: str, words: str) -> tuple[int, int] | None:
    """The columns of `words` on `line` (1-based start, end inclusive), also with other white space between the
    words; None when the line does not carry them."""
    words = " ".join(words.split())
    if not words:
        return None
    m = re.search(r"\s+".join(re.escape(w) for w in words.split(" ")), line, flags=re.I)
    return (m.start() + 1, m.end()) if m else None


def _is_replacement(words: str) -> bool:
    w = words.strip()
    return bool(codes.PLACEHOLDER_RE.fullmatch(w) or codes.is_project_code(w)
                or re.fullmatch(r"\[[a-z]+(?: \d+)?\]", w) or codes.OWN_ID_RE.fullmatch(w))


def read_answer(text: str, first: int, lines: list[str]) -> tuple[list[tuple[int, int, int, str]], int]:
    """The findings of one answer as (line, start, end, kind) and the count of answer lines that could not be laid
    to the text (no such line, words that are not there, a replacement of the filter). The words never leave this
    function."""
    found: list[tuple[int, int, int, str]] = []
    lost = 0
    for raw in text.splitlines():
        raw = raw.strip().rstrip(",")
        if not raw.startswith("{"):
            continue
        try:
            item = json.loads(raw)
        except ValueError:
            lost += 1
            continue
        n, kind, words = item.get("line"), item.get("kind"), item.get("text")
        if not isinstance(n, int) or isinstance(n, bool) or not isinstance(words, str):
            lost += 1
            continue
        kind = kind if kind in KINDS else "other"
        if _is_replacement(words):
            lost += 1
            continue
        span = None
        for near in (n, n - 1, n + 1):          # a model is off by one line now and then
            if first <= near < first + len(lines):
                span = _spans(lines[near - first], words)
                if span:
                    n = near
                    break
        if span is None:
            lost += 1
            continue
        found.append((n, span[0], span[1], kind))
        if len(found) >= MAX_FINDINGS_PER_PART:
            break
    return sorted(set(found)), lost


def answer_read(text: str) -> bool:
    """True when the answer has the form the prompt asks for: the single word NONE or one finding object on every
    line that is not empty. An empty answer, prose, a list or a line that is cut is not a reading of the part."""
    body = text.strip()
    if body == "NONE":
        return True
    rows = [ln.strip().rstrip(",") for ln in body.splitlines() if ln.strip()]
    if not rows:
        return False
    for raw in rows:
        if not raw.startswith("{"):
            return False
        try:
            item = json.loads(raw)
        except ValueError:
            return False
        if (not isinstance(item, dict) or not isinstance(item.get("line"), int) or isinstance(item.get("line"), bool)
                or not isinstance(item.get("text"), str)):
            return False
    return True


# --------------------------------------------------------------------------- the run

@dataclass
class Run:
    model: str = ""
    pot: str = ""
    files: int = 0
    skipped: int = 0
    parts: int = 0
    new: int = 0
    excepted: int = 0
    lost: int = 0
    tokens: int = 0
    usd: float = 0.0
    end: str = "done"
    unread: int = 0
    """The copies with an answer that was not in the asked form: not marked as checked, read again next run."""
    cause: str = ""
    """Why the run did not end `done`: cap, no-path, unread or failed. `cap` alone is the exit a timer may see."""


def _next_id(rows: list[list[str]]) -> int:
    return max([int(r[0][3:]) for r in rows if ID_RE.fullmatch(r[0])] or [0]) + 1


def run(p: config.Paths, since: float | None = None, model: str | None = None, max_tokens: int = CAP_TOKENS,
        max_usd: float = CAP_USD, sender=None, progress=None, canary: bool = False) -> Run:
    """One run over the copies changed since `since`. Returns the counts; `Run.end` says why it ended. A copy counts
    as read only when every answer on it has the asked form (answer_read); one that does not stays out of
    checked.tsv and the run ends as failed. `canary`: the lines of CANARY go first, once, before the first copy that
    is sent. A path that finds nothing on them ends the run as failed."""
    say = progress or (lambda line: None)
    res = Run()
    res.model, res.pot = model_of(model)
    todo = copies(p, since)
    checked = _rows(folder(p) / CHECKED_NAME, CHECKED_HEAD)
    seen = {(r[0], r[1], r[2]) for r in checked}
    rows = findings(p)
    known = {(r[2], r[3], r[4], r[5], r[6], r[7]) for r in rows}
    standing = exceptions(p)
    send = sender
    try:
        for c in todo:
            try:
                data = read_copy(p, c.code, c.name)
            except CrossError:
                res.skipped += 1
                continue
            sha = _sha(data)
            if (c.code, c.name, sha) in seen:
                res.skipped += 1
                continue
            text = data.decode("utf-8", errors="replace")
            got: list[tuple[int, int, int, str]] = []
            whole = True
            for first, lines in parts(text):
                user = numbered(first, lines)
                cost = estimate(SYSTEM, user)
                if res.tokens + cost > max_tokens:
                    raise Stopped("the token cap of the run (%d) would be passed" % max_tokens)
                if res.usd >= max_usd:
                    raise Stopped("the cost cap of the run (%.2f USD) is reached" % max_usd)
                if send is None:
                    send = default_sender(res.model, res.pot)
                    if send is None:
                        raise NoPath("no model path for the pot %s here" % res.pot)
                if canary:
                    canary = False
                    probe = send(SYSTEM, numbered(1, list(CANARY)), _client_cwd(p, c.code))
                    res.tokens += probe.tokens or estimate(SYSTEM, numbered(1, list(CANARY)))
                    res.usd += probe.usd or 0.0
                    if not answer_read(probe.text) or not read_answer(probe.text, 1, list(CANARY))[0]:
                        raise CrossError("the model path reported no finding on the control lines")
                answer = send(SYSTEM, user, _client_cwd(p, c.code))
                res.parts += 1
                # a path that reports no usage counts with the estimate, so the cap always bites
                res.tokens += answer.tokens or cost
                res.usd += answer.usd or 0.0
                found, lost = read_answer(answer.text, first, lines)
                whole = whole and answer_read(answer.text)
                for f in found:
                    # a standing exception of the owner: words he refused before are never logged again
                    if digest(lines[f[0] - first][f[1] - 1:f[2]]) in standing:
                        res.excepted += 1
                    else:
                        got.append(f)
                res.lost += lost
            day = _today()
            n = _next_id(rows)
            for line, start, end, kind in got:
                key = (c.code, c.name, str(line), str(start), str(end), kind)
                if key in known:
                    continue
                known.add(key)
                rows.append(["XC-%04d" % n, day, c.code, c.name, str(line), str(start), str(end), kind, res.model,
                             CANDIDATE, sha, ""])
                n += 1
                res.new += 1
            if whole:
                checked = [r for r in checked if (r[0], r[1]) != (c.code, c.name)]
                checked.append([c.code, c.name, sha, day, res.model])
                seen.add((c.code, c.name, sha))
                res.files += 1
            else:
                res.unread += 1         # what it found is kept, the copy is sent again at the next run
            # written after every copy: a run that is cut keeps what it paid for; a decision of the owner made
            # since the run began stays
            with locked(p):
                rows = _merged(findings(p), rows)
                _save(p, FINDINGS_NAME, FINDINGS_HEAD, rows)
                _save(p, CHECKED_NAME, CHECKED_HEAD, checked)
            say("%s %s: %d parts, %d findings%s" % (c.code, c.name, len(parts(text)), len(got),
                                                    "" if whole else ", not read: an answer was not in the asked form"))
    except NoPath as err:
        res.end, res.cause = "stopped: %s" % err, "no-path"
    except Stopped as err:
        res.end, res.cause = "stopped: %s" % err, "cap"
    except CrossError as err:
        res.end, res.cause = "failed: %s" % err, "failed"
    if res.unread:
        word = "failed: %d copies not read, an answer was not in the asked form" % res.unread
        res.end, res.cause = word if res.end == "done" else "%s; %s" % (word, res.end), "unread"
    runs = _rows(folder(p) / RUNS_NAME, RUNS_HEAD)
    runs.append([_dt.datetime.now(_dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"), res.model, res.pot,
                 str(res.files), str(res.parts), str(res.new), str(res.tokens), "%.4f" % res.usd, res.end])
    _save(p, RUNS_NAME, RUNS_HEAD, runs[-400:])
    return res


def run_line(res: Run) -> str:
    return ("crosscheck: %d copies read, %d not read, %d unchanged or unreadable, %d new findings, %d dropped as a "
            "standing exception, %d answer lines not laid to the text, %d tokens, %.2f USD, model %s (%s), %s"
            % (res.files, res.unread, res.skipped, res.new, res.excepted, res.lost, res.tokens, res.usd, res.model,
               res.pot, res.end))


# --------------------------------------------------------------------------- the owner's decision

def log_lines(p: config.Paths, every: bool = False) -> list[str]:
    out = []
    for r in findings(p):
        if every or r[9] == CANDIDATE:
            out.append("%s %s %s %s/%s:%s columns %s-%s (%s, found %s)" % (r[0], r[9], r[7], r[2], r[3], r[4], r[5],
                                                                          r[6], r[8], r[1]))
    return out


def status_line(p: config.Paths) -> str:
    rows = findings(p)
    count = {s: sum(1 for r in rows if r[9] == s) for s in (CANDIDATE, CONFIRMED, PATTERN, REFUSED)}
    runs = _rows(folder(p) / RUNS_NAME, RUNS_HEAD)
    last = "last run %s, %s" % (runs[-1][0], runs[-1][8]) if runs else "no run yet"
    return ("crosscheck: %d candidates, %d confirmed as a form, %d confirmed as a pattern, %d refused, %d standing "
            "exceptions; %s" % (count[CANDIDATE], count[CONFIRMED], count[PATTERN], count[REFUSED],
                                len(exceptions(p)), last))


def counts(p: config.Paths) -> dict:
    """The counts by state and of the standing exceptions: numbers only."""
    rows = findings(p)
    out = {s: sum(1 for r in rows if r[9] == s) for s in (CANDIDATE, CONFIRMED, PATTERN, REFUSED)}
    out["exceptions"] = len(exceptions(p))
    return out


def owner_may_confirm() -> bool:
    """confirm writes the register: never the work user, never inside an assistant session."""
    from awb import vault

    return not (config.is_work_user() or vault.in_assistant_session())


def line_of(p: config.Paths, r: list[str]) -> tuple[str, int, int]:
    """(the line of a finding, start, end) read from its copy. Raises CrossError when the copy changed or the
    columns are gone. The caller never prints, logs or stores it."""
    data = read_copy(p, r[2], r[3])
    if _sha(data) != r[10]:
        raise CrossError("the copy changed since the finding (a redo or a new import): the next run finds it again "
                         "if it is still there")
    lines = data.decode("utf-8", errors="replace").split("\n")
    line, start, end = int(r[4]), int(r[5]), int(r[6])
    if not (1 <= line <= len(lines)) or not (1 <= start <= end <= len(lines[line - 1])):
        raise CrossError("the columns are not on that line")
    return lines[line - 1], start, end


def _value(p: config.Paths, r: list[str]) -> str:
    """The words of a finding, read from its copy (line_of). The caller never prints it."""
    text, start, end = line_of(p, r)
    return " ".join(text[start - 1:end].split())


def decide(p: config.Paths, ids: list[str], accept: bool, as_kind: str | None = None) -> list[tuple[str, str]]:
    """Confirm or refuse findings by id. A confirmed person, company or place is registered as a form through the
    review path of the intake; another kind becomes a pattern for the calibration pack. Returns (id, outcome)."""
    if as_kind is not None and as_kind not in FORM_KINDS:
        raise CrossError("--as is person, company or place")
    with locked(p):
        return _decide(p, ids, accept, as_kind)


def _decide(p: config.Paths, ids: list[str], accept: bool, as_kind: str | None) -> list[tuple[str, str]]:
    rows = findings(p)
    excepted = _rows(folder(p) / EXCEPTIONS_NAME, EXCEPTIONS_HEAD)
    standing = {e[0] for e in excepted}
    by_id = {r[0]: r for r in rows}
    out: list[tuple[str, str]] = []
    for i in ids:
        r = by_id.get(i)
        if r is None:
            out.append((i, "no such finding"))
            continue
        if r[9] != CANDIDATE:
            out.append((i, "already %s" % r[9]))
            continue
        if not accept:
            r[9], r[11] = REFUSED, _today()
            try:
                key = digest(_value(p, r))
            except CrossError:
                out.append((i, REFUSED_PLAIN))
                continue
            if key not in standing:
                standing.add(key)
                excepted.append([key, _today(), i])
            out.append((i, REFUSED_EXCEPTION))
            continue
        kind = as_kind or r[7]
        if kind not in FORM_KINDS:
            r[9], r[11] = PATTERN, _today()
            out.append((i, "confirmed as a pattern (%s): no register form exists for this kind, development adds a "
                           "case of this shape to the calibration pack" % kind))
            continue
        if not codes.CUST_RE.fullmatch(r[2]):
            out.append((i, "held: %s has no customer code, so a form has no code to go under (awb import %s "
                           "--customer new issues one)" % (r[2], r[2])))
            continue
        try:
            value = _value(p, r)
            if len(value) > MAX_FORM or len(value) < 2:
                raise CrossError("the words at the columns are no name by their length")
            from awb import candidates

            candidates.apply(p, r[2], candidates.Decisions(names=[(FORM_KINDS[kind], [value])]))
        except CrossError as err:
            out.append((i, "held: %s" % err))
            continue
        except Exception as err:        # a register or vault error: its class, never its text
            out.append((i, "held: the register took no form (%s)" % type(err).__name__))
            continue
        r[7], r[9], r[11] = kind, CONFIRMED, _today()
        out.append((i, "confirmed (%s): registered as a form under %s; awb import CODE --redo writes the copies "
                       "again" % (kind, r[2])))
    _save(p, EXCEPTIONS_NAME, EXCEPTIONS_HEAD, excepted)
    _save(p, FINDINGS_NAME, FINDINGS_HEAD, rows)
    return out


# --------------------------------------------------------------------------- the command

def _since(text: str | None, every: bool) -> float | None:
    if every:
        return None
    if text is None:
        return time.time() - SINCE_DAYS * 86400
    try:
        day = _dt.date.fromisoformat(text)
    except ValueError:
        raise CrossError("--since is a day like 2026-12-01") from None
    return _dt.datetime.combine(day, _dt.time()).timestamp()


def _parser():
    from awb.cli import SafeParser

    ap = SafeParser(prog="awb anon", description="The anonymisation checked from outside: a second model reads the "
                    "anonymised copies. Codes, kinds, lines and counts only, never a value.")
    top = ap.add_subparsers(dest="group", required=True)
    cc = top.add_parser("crosscheck", help="a second model reads the anonymised copies of recent imports and logs "
                        "what looks like personal data the name finder missed: kind and file:line, never the value")
    cc.add_argument("--since", default=None, help="copies changed since this day (2026-12-01); the last %d days "
                    "without it" % SINCE_DAYS)
    cc.add_argument("--all", action="store_true", help="every copy of the outbox, whatever its age")
    cc.add_argument("--model", default=None, help="another model of the same pot (the model of the class "
                    "mechanical of awb budget without it)")
    cc.add_argument("--max-tokens", type=int, default=CAP_TOKENS, help="the token cap of the run, checked before "
                    "every call (%d)" % CAP_TOKENS)
    cc.add_argument("--max-usd", type=float, default=CAP_USD, help="the cost cap of the run in USD, by the cost the "
                    "client reports (%.2f)" % CAP_USD)
    sub = cc.add_subparsers(dest="cmd")
    s = sub.add_parser("log", help="the findings that wait: id, kind, code/file:line, columns")
    s.add_argument("--all", dest="every", action="store_true", help="the decided ones too")
    sub.add_parser("status", help="the counts by state and the last run")
    s = sub.add_parser("confirm", help="the owner's: a finding is a real miss; a person, company or place becomes "
                       "a register form, another kind a pattern for the calibration pack")
    s.add_argument("ids", nargs="+")
    s.add_argument("--as", dest="as_kind", default=None, choices=sorted(FORM_KINDS),
                   help="the kind to register it as when the model named another")
    s = sub.add_parser("refuse", help="a finding is a false alarm: its words become a standing exception the next "
                       "run drops (a digest, never the words)")
    s.add_argument("ids", nargs="+")
    return ap


def main(argv: list[str] | None = None) -> int:
    try:
        args = _parser().parse_args(argv)
    except SystemExit as exc:
        return 0 if exc.code in (0, None) else EXIT_ERROR
    p = config.paths()
    try:
        if args.cmd == "log":
            lines = log_lines(p, args.every)
            print("\n".join(lines) if lines else "no finding waits")
            return EXIT_OK
        if args.cmd == "status":
            print(status_line(p))
            return EXIT_OK
        if args.cmd in ("confirm", "refuse"):
            if args.cmd == "confirm" and not owner_may_confirm():
                print("held: run awb anon crosscheck confirm %s as the owner in your own terminal"
                      % " ".join(i for i in args.ids if ID_RE.fullmatch(i)), file=sys.stderr)
                return EXIT_REFUSED
            got = decide(p, args.ids, args.cmd == "confirm", getattr(args, "as_kind", None))
            for i, outcome in got:
                print("%s: %s" % (i if ID_RE.fullmatch(i) else "id", outcome))
            return EXIT_OK if all(o.startswith(("confirmed", "refused")) for _, o in got) else EXIT_REFUSED
        if args.max_tokens <= 0 or args.max_usd <= 0:
            raise CrossError("a cap is a number above zero")
        from awb import contextlean

        # lean mode (awb/contextlean.py): the runs of one week on the login share a token cap; the model stays
        lean_left = contextlean.room(LEAN_JOB) if model_of(args.model)[1] == "login" else None
        if lean_left is not None:
            if lean_left < LEAN_MIN_TOKENS:
                print("awb anon crosscheck: %s" % contextlean.check(LEAN_JOB, LEAN_MIN_TOKENS), file=sys.stderr)
                return EXIT_STOPPED
            args.max_tokens = min(args.max_tokens, lean_left)
        res = run(p, _since(args.since, args.all), args.model, args.max_tokens, args.max_usd,
                  progress=lambda line: print(line, file=sys.stderr, flush=True), canary=True)
        if lean_left is not None:
            contextlean.spend(LEAN_JOB, res.tokens, res.model)
        print(run_line(res))
        if res.new:
            print("awb anon crosscheck log shows them; the owner confirms or refuses each")
        if res.end == "done":
            return EXIT_OK
        # a cap is the one planned stop (the unit counts exit 3 as a success): no model path, a failed call and a
        # copy that was not read end with the error exit
        return EXIT_STOPPED if res.cause == "cap" else EXIT_ERROR
    except CrossError as err:
        print("awb anon crosscheck: %s" % err, file=sys.stderr)
        return EXIT_ERROR


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
