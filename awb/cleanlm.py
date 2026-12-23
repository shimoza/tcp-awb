"""The second pass of `awb clean` by a local model, the owner's local corrections and the measure (task B-051).

    awb clean FILE... --llm [URL]
    awb clean teach keep WORD
    awb clean teach wipe WORD [--kind person|company|place]
    awb clean teach list
    awb clean measure [--llm [URL]] [--only MODULE ...]

The rules run first and unchanged. With `--llm` the cleaned text of a docs run then goes in pieces (about 2,000
characters, cut at a sentence) to a local model behind an OpenAI-compatible API (GPT4All serves one on
http://localhost:4891/v1/chat/completions; AWB_CLEAN_LLM_URL and AWB_CLEAN_LLM_MODEL name another URL and model,
AWB_CLEAN_LLM_TIMEOUT another deadline than 120 s per piece). A fixed prompt asks for a JSON list of spans
{text, kind: person|company|place} that are still real names. A span is taken only when it stands literally in its
piece and is no entry of the lists of public words, technical terms or allowed terms (rules/*.txt) and no keep word
of the owner; it becomes a token by the rules of wipe mode and goes into the map of the run. The model never
rewrites the text: it only points at spans.

The URL must be loopback (127.0.0.1, ::1 or localhost; localhost must resolve to loopback only): any other host
is refused with one line before anything is sent. The call never goes through a proxy (HTTPS_PROXY and the like are
ignored). A model that does not answer, times out or answers no valid JSON costs nothing but the piece: the run goes
on with the rules alone and the report counts the missed pieces. No model is trained or fine-tuned here: the model is
used as it ships; what improves is the rules, the word lists and the local corrections below.

The local corrections live in ~/awb-laptop/vault/teach.tsv (600) and every run on the laptop reads them: a keep word
is never a candidate (the keep list of wipe mode, compared with the whole value as the run wiped it), a wipe word is
matched like a registered form of no customer and becomes a token of its kind. Nothing of teach.tsv goes to the
bucket, a report or an update; `awb clean teach list` prints counts per kind.

`awb clean measure` runs the wipe pack (calibration/redteam/wipe/, invented cases only, through clean_compare.py of
the pack) with the rules alone and with `--llm` also with the model pass. It prints leaks, losses and errors per case
module for both. A case run that ended in an error, a pack without a case and a model that answered no piece make
the measure invalid: it says so, names the class of the first error and ends with exit code 1. Nothing here prints,
logs or raises with a value.
"""
from __future__ import annotations

import http.client
import ipaddress
import json
import os
import re
import shutil
import socket
import sys
import tempfile
import urllib.error
import urllib.parse
import urllib.request
from collections import Counter
from pathlib import Path

from awb import laptop, portable, words

DEFAULT_URL = "http://localhost:4891/v1/chat/completions"
URL_ENV = "AWB_CLEAN_LLM_URL"
MODEL_ENV = "AWB_CLEAN_LLM_MODEL"
TIMEOUT_ENV = "AWB_CLEAN_LLM_TIMEOUT"
DEFAULT_MODEL = "Llama 3 8B Instruct"
DEFAULT_TIMEOUT = 120.0
PIECE = 2000
MIN_SPLIT = 200
"""A piece of this many characters or more that got no valid answer is asked once more in halves."""
MAX_TOKENS = 300
"""Room for some 15 names in a piece. A small model that starts to repeat itself (Herr, Frau, Herr ...) goes on to the
limit: with 1024 a piece took two minutes on eight cores; the whole objects of a cut answer count (`parse_spans`)."""
MAX_ANSWER = 1024 * 1024
KINDS = ("person", "company", "place")
LOOPBACK_NAMES = ("localhost",)
REFUSED = "--llm takes a loopback URL only (127.0.0.1, ::1 or localhost): nothing was sent"
PUBLIC_LISTS = ("common-words.txt", "tech-terms.txt", "allowed-terms.txt", "vendor-names.txt", "standards.txt",
                "source-platforms.txt")
"""The lists whose entries a proposed span may not be: public words, technical terms and allowed terms."""

PROMPT = (
    "You check a text from which names were already replaced. Find the names of real persons, companies and places "
    "that are still in it. Tokens in square brackets such as [person 1], [company 2], [place 1], [name 1], "
    "[owner] or [secret] and codes such as CUST-Q7M4 are replaced already: never return them. Products, services, technical "
    "terms, teams, roles and job titles are no names. Copy each name exactly as it stands in the text. Answer with a "
    "JSON list and nothing else, one object per name: [{\"text\": \"...\", \"kind\": \"person\"}], the kind is person, "
    "company or place. Name each one once. A title such as Herr, Frau or Mr alone is no name. When there is no name, "
    "answer [].")


class LLMError(Exception):
    """The model pass cannot start (a URL that is not loopback). The message carries no value."""


# --------------------------------------------------------------------------- the URL and the call


def check_url(url: str, resolve=socket.getaddrinfo) -> str:
    """`url` when it is http or https to a loopback host; else LLMError with the one line of REFUSED. localhost must
    resolve to loopback addresses only."""
    try:
        u = urllib.parse.urlsplit(url or "")
        host = (u.hostname or "").casefold()
        port = u.port
    except ValueError:
        raise LLMError(REFUSED) from None
    if u.scheme not in ("http", "https") or not host or u.username or u.password:
        raise LLMError(REFUSED)
    if host in LOOPBACK_NAMES:
        try:
            addrs = {a[4][0] for a in resolve(host, port or 80, proto=socket.IPPROTO_TCP)}
        except OSError:
            raise LLMError(REFUSED) from None
        if not addrs or not all(_loopback(a) for a in addrs):
            raise LLMError(REFUSED)
        return url
    if host not in ("127.0.0.1", "::1"):
        raise LLMError(REFUSED)
    return url


def _loopback(addr: str) -> bool:
    try:
        return ipaddress.ip_address(addr.split("%")[0]).is_loopback
    except ValueError:
        return False


class Model:
    """The local model of one call of `awb clean`: the URL (checked), the model name and the deadline per piece.
    `sent` and `missed` count the pieces over every file."""

    def __init__(self, url: str | None = None, model: str | None = None, timeout: float | None = None):
        self.url = check_url(url or os.environ.get(URL_ENV) or DEFAULT_URL)
        self.model = model or os.environ.get(MODEL_ENV) or DEFAULT_MODEL
        if timeout is None:
            try:
                timeout = float(os.environ.get(TIMEOUT_ENV) or DEFAULT_TIMEOUT)
            except ValueError:
                timeout = DEFAULT_TIMEOUT
        self.timeout = timeout
        # no proxy for this call: an empty ProxyHandler, whatever HTTPS_PROXY and HTTP_PROXY say
        self.opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
        self.sent = 0
        self.missed = 0
        self.causes: Counter = Counter()        # why an ask gave no spans: fixed words and counts, never a text

    def ask(self, piece: str) -> list[dict] | None:
        """The spans the model proposes for one piece; None when it did not answer, timed out or gave no valid
        JSON."""
        self.sent += 1
        body = json.dumps({"model": self.model, "temperature": 0, "max_tokens": MAX_TOKENS,
                           "messages": [{"role": "system", "content": PROMPT},
                                        {"role": "user", "content": piece}]}).encode("utf-8")
        req = urllib.request.Request(self.url, data=body, method="POST",
                                     headers={"Content-Type": "application/json"})
        try:
            with self.opener.open(req, timeout=self.timeout) as resp:
                data = resp.read(MAX_ANSWER + 1)
            if len(data) > MAX_ANSWER:
                raise ValueError("answer too large")
            content = json.loads(data.decode("utf-8"))["choices"][0]["message"]["content"]
            spans = parse_spans(content)
            cause = "empty answer" if not str(content or "").strip() else "answer without JSON"
        except Exception as err:  # noqa: BLE001 - a model that fails costs the piece, never the run
            spans, cause = None, _cause(err)
        if spans is None:
            self.missed += 1
            self.causes[cause] += 1
        return spans


def _cause(err: Exception) -> str:
    """One fixed word for an ask that failed; never the text of the error."""
    if isinstance(err, urllib.error.HTTPError):
        return "HTTP %d" % err.code
    reason = getattr(err, "reason", err)
    if isinstance(reason, TimeoutError):
        return "timeout"
    if isinstance(err, (OSError, http.client.HTTPException)):
        return "no connection"
    return "answer not read"


def causes_text(model) -> str:
    """` (asks without a list: answer without JSON 30, timeout 11)` or nothing. An ask is repeated in halves, so the
    counts can be higher than the missed pieces."""
    causes = getattr(model, "causes", None)
    return " (asks without a list: %s)" % ", ".join("%s %d" % kv for kv in causes.most_common()) if causes else ""


_FENCE_RE = re.compile(r"^\s*```(?:json)?\s*|\s*```\s*$", re.I)


_OBJECT_RE = re.compile(r"\{[^{}]*\}")


def parse_spans(content) -> list[dict] | None:
    """The spans of an answer: a JSON list of {text, kind} (also inside a code fence or under "spans" or "names" of
    an object); None when the answer is no such JSON. Items of another shape or kind are left out."""
    if not isinstance(content, str):
        return None
    text = _FENCE_RE.sub("", content.strip())
    try:
        value = json.loads(text)
    except ValueError:
        a, b = text.find("["), text.rfind("]")
        try:
            value = json.loads(text[a:b + 1]) if 0 <= a < b else None
        except ValueError:
            value = None
        if value is None:
            # a small model cuts its list off, adds a word after it or leaves the brackets out: its whole objects count
            value = []
            for m in _OBJECT_RE.finditer(text):
                try:
                    value.append(json.loads(m.group(0)))
                except ValueError:
                    continue
            if not value:
                return None
    if isinstance(value, dict):
        value = [value] if "text" in value else value.get("spans", value.get("names"))
    if not isinstance(value, list):
        return None
    out = []
    for item in value:
        if not isinstance(item, dict):
            continue
        t, kind = item.get("text"), str(item.get("kind") or "").casefold()
        if isinstance(t, str) and t.strip() and kind in KINDS:
            out.append({"text": t.strip(), "kind": kind})
    return out


# --------------------------------------------------------------------------- the pass over one text

_CUT_RE = re.compile(r"[.!?…](?=\s)|\n")


def pieces(text: str, size: int = PIECE) -> list[str]:
    """`text` in pieces of about `size` characters, cut after a sentence or a line where one ends in reach, else at
    a space; every piece a stretch of `text`. Pieces of white space only are left out."""
    out: list[str] = []
    start, n = 0, len(text)
    while start < n:
        if n - start <= size:
            end = n
        else:
            end = 0
            for m in _CUT_RE.finditer(text, start, start + size):
                end = m.end()
            if end <= start + size // 4:
                space = text.rfind(" ", start + size // 4, start + size)
                end = space + 1 if space > start else start + size
        piece = text[start:end]
        if piece.strip():
            out.append(piece)
        start = end
    return out


def public_terms() -> frozenset[str]:
    """The entries of the lists of public words, technical terms and allowed terms, of every section, case folded
    with white space runs as one space. A missing list gives no entry."""
    from awb import patterns

    terms: set[str] = set()
    for name in PUBLIC_LISTS:
        try:
            lines = (patterns.RULES_DIR / name).read_text(encoding="utf-8").splitlines()
        except OSError:
            continue
        terms.update(_key(line) for line in lines if line.strip() and not line.lstrip().startswith("#"))
    return frozenset(terms)


SPOKEN = words.talk_words()
"""Everyday words of a spoken text in German, English and Russian that the lists of the intake do not hold. A small
model proposes "Hallo zusammen" or "schickt das Sizing" as a name (the owner's measure of 2026-12-14, 6 of 85)."""


def is_term(value: str) -> bool:
    """Every word of a proposed span is a word the rules of the intake know (the public corpus, the German, English and
    Russian lists, a product, an acronym, a number), and none is a first name: a term and no name. A small model
    proposes many of them (the measure of 2026-12-14: 22 of 85 transcripts lost a term)."""
    from awb.intake.wipe import lexicon

    words = [w for w in re.split(r"[\s/&+,;:()]+", value) if any(c.isalnum() for c in w)]
    if not words or any(w.casefold().strip(".") in lexicon._FIRST_NAMES for w in words):
        return False
    return all(lexicon._known_word(w) or lexicon._dictionary_word(w) or lexicon._common_word(w)
               or lexicon._technical_word(w) or w.casefold().strip(".!?\"'") in SPOKEN for w in words)


NAME_WORDS = {"person": 4, "place": 4, "company": 7}
"""A proposed span with more words than this is looked at as a sentence."""


def names_in(value: str, kind: str) -> list[str]:
    """What of a proposed span is a name: the span itself, or, when the model returned a whole sentence (more words
    than NAME_WORDS, at least half of them known words), the capitalised runs of it that are no term (every such
    run in a text typed without capitals). A small model
    copies a line into its list (the measure of 2026-12-14: one call lost 50 of its words to four such spans)."""
    parts = [w for w in re.split(r"\s+", value) if any(c.isalnum() for c in w)]
    known = sum(1 for w in parts if is_term(w))
    if len(parts) <= NAME_WORDS.get(kind, 4) or known * 2 < len(parts):
        return [value]
    runs: list[str] = []
    for part in re.split(r"[,;:.!?\u2026\"()]+(?:\s+|$)", value):
        run: list[str] = []
        for w in part.split() + [""]:
            if w and (w[:1].isupper() or value.islower()) and not is_term(w):
                run.append(w)
            elif run:
                runs.append(" ".join(run))
                run = []
    return runs


def _speaks(value: str, text: str) -> bool:
    """The value stands as the label of a speaker at the start of a line ("TB: yes", "TB 00:12"): initials that are a
    unit or an acronym elsewhere are a person there. A longer label (Speaker 1, Note, Action) is a plain word."""
    if not re.fullmatch(r"(?:[A-ZÄÖÜА-ЯЁ]\.?){2,3}", value):
        return False
    return re.search(r"(?m)^[ \t>*_\[]*%s[\]*_]*[ \t]*(?::|[(\[]?\d{1,2}:\d{2})" % re.escape(value), text) is not None


_BRACKET_RE = re.compile(r"\[[^\[\]\n]{1,40}\]")


def _protected(text: str) -> list[tuple[int, int]]:
    """Tokens, codes and bracket marks of the cleaned text: no span of the model reaches into them."""
    from awb.intake import wipe

    spans = [(s.start, s.end) for s in wipe._token_spans(text)]
    return spans + [(m.start(), m.end()) for m in _BRACKET_RE.finditer(text)]


def _key(value: str) -> str:
    return " ".join(value.split()).casefold()


def _occurrences(text: str, value: str, protected) -> list[tuple[int, int]]:
    rx = re.compile(r"(?<![\w@.-])%s(?![\w@-])" % re.escape(value))
    return [(m.start(), m.end()) for m in rx.finditer(text)
            if not any(a < m.end() and m.start() < b for a, b in protected)]


def model_pass(engine, body: str, where: str, model: Model, taken: dict[str, str], *, public=None,
               keep=()) -> tuple[str, Counter, Counter]:
    """The second pass over the cleaned `body` of one file: its pieces to the model, the spans it proposes checked,
    the ones taken (and those taken from earlier files of the run, in `taken`: value -> kind) replaced by the token
    of their kind in wipe mode and recorded in the engine (the map of the run). Returns the body, the counts per
    class of what was replaced and the counts of the pass (sent, missed, proposed/taken/public/absent per kind)."""
    from awb.intake.wipe import runstate
    from awb.matcher import Span

    public = public_terms() if public is None else public
    kept = {_key(k) for k in keep}
    stats: Counter = Counter()
    queue = [(piece, True) for piece in pieces(body)]
    while queue:
        piece, again = queue.pop(0)
        proposed = model.ask(piece)
        stats["sent"] += 1
        if proposed is None and again and len(piece) >= MIN_SPLIT:
            # no valid answer: once more in halves, a small model often manages the shorter text
            model.missed -= 1
            queue[:0] = [(half, False) for half in pieces(piece, len(piece) // 2 + 1)]
            continue
        if proposed is None:
            stats["missed"] += 1
            continue
        seen: set[tuple[str, str]] = set()
        guard = _protected(piece)
        for value, kind in [(v, i["kind"]) for i in proposed for v in names_in(i["text"], i["kind"])]:
            if (value, kind) in seen:
                continue
            seen.add((value, kind))
            stats["proposed " + kind] += 1
            key = _key(value)
            speaker = kind == "person" and _speaks(value, body)
            if key in kept or (key in public or is_term(value)) and not speaker:
                stats["public " + kind] += 1
                continue
            if not re.search(r"[^\W\d_]{2}", value) or not _occurrences(piece, value, guard):
                stats["absent " + kind] += 1
                continue
            stats["taken " + kind] += 1
            taken.setdefault(value, kind)
    counts: Counter = Counter()
    for value in sorted(taken, key=lambda v: (-len(v), v)):
        kind = taken[value]
        hits = _occurrences(body, value, _protected(body))
        if not hits:
            continue
        token = runstate.token_for_key(engine.wipe, (kind, runstate._canon(value)))
        for a, b in hits:
            engine.record(where, Span(a, b, kind), value, token)
        parts, pos = [], 0
        for a, b in hits:
            parts += [body[pos:a], token]
            pos = b
        body = "".join(parts) + body[pos:]
        counts[kind] += len(hits)
    return body, counts, stats


def stats_line(stats: Counter) -> str:
    """The cell of the report for one file: counts only, never a value."""
    if not stats:
        return "-"

    def kinds(what: str) -> str:
        return ", ".join("%s %d" % (k, stats[what + " " + k]) for k in KINDS if stats[what + " " + k]) or "0"

    return "pieces sent %d, missed %d; proposed %s; taken %s; dropped as public words %s; not in the piece %s" % (
        stats["sent"], stats["missed"], kinds("proposed"), kinds("taken"), kinds("public"), kinds("absent"))


# --------------------------------------------------------------------------- the local corrections


def teach_path() -> Path:
    return laptop.vault() / "teach.tsv"


def _valid_word(word: str) -> str:
    word = " ".join((word or "").split())
    if not word or len(word) > 100 or not re.search(r"[^\W\d_]{2}", word):
        raise LLMError("a word to teach has two letters or more and at most 100 characters")
    return word


def teach_entries() -> list[tuple[str, str, str]]:
    """(keep|wipe, kind or -, word) of teach.tsv; an empty list without the file. Lines of another shape are left
    out."""
    try:
        text = teach_path().read_text(encoding="utf-8")
    except OSError:
        return []
    out = []
    for line in text.splitlines():
        cells = line.split("\t")
        if len(cells) != 3 or not cells[2].strip():
            continue
        if cells[0] == "keep" or (cells[0] == "wipe" and cells[1] in KINDS):
            out.append((cells[0], cells[1], cells[2]))
    return out


def teach(action: str, word: str, kind: str | None = None) -> None:
    """One correction into teach.tsv (600): `keep` a word the wipe replaced, `wipe` a name that got through (kind
    person by default). A newer entry of the same word replaces the older one."""
    if action not in ("keep", "wipe"):
        raise LLMError("teach takes keep, wipe or list")
    word = _valid_word(word)
    if action == "keep":
        kind = "-"
    elif (kind or "person") not in KINDS:
        raise LLMError("--kind is person, company or place")
    else:
        kind = kind or "person"
    entries = [e for e in teach_entries() if _key(e[2]) != _key(word)] + [(action, kind, word)]
    laptop.init()
    path = teach_path()
    tmp = path.with_name(".teach.tsv.tmp")
    if tmp.exists():
        tmp.unlink()
    fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_EXCL | portable.BINARY, 0o600)
    with os.fdopen(fd, "w", encoding="utf-8", newline="\n") as fh:
        fh.write("".join("%s\t%s\t%s\n" % e for e in entries))
    os.replace(tmp, path)
    portable.chmod(path, 0o600)


def teach_counts() -> Counter:
    c: Counter = Counter()
    for action, kind, _ in teach_entries():
        c["keep" if action == "keep" else "wipe " + kind] += 1
    return c


def teach_lines() -> list[str]:
    c = teach_counts()
    parts = ["keep %d" % c["keep"]] + ["wipe %s %d" % (k, c["wipe " + k]) for k in KINDS]
    return ["teach: %s (%s, this laptop only)" % (", ".join(parts), "~/awb-laptop/vault/teach.tsv")]


def keep_words() -> tuple[str, ...]:
    return tuple(w for a, _, w in teach_entries() if a == "keep")


def wipe_words() -> list[tuple[str, str]]:
    return [(w, k) for a, k, w in teach_entries() if a == "wipe"]


def engine(entries, wipe=()):
    """The engine of a run: that of the intake; with taught wipe words also a matcher of them whose hits are spans
    of their kind (code L:kind:value, so the wipe mode gives them their token)."""
    from awb import register
    from awb.intake.engine import _Engine
    from awb.intake.wipe import runstate
    from awb.matcher import Matcher, Span

    if not wipe:
        return _Engine(entries)
    pairs = sorted({(v, "L:%s:%s" % (kind, runstate._canon(word))) for word, kind in wipe
                    for v in register._variants(word)}, key=lambda p: (-len(p[0]), p[0], p[1]))
    taught = Matcher(pairs)

    class _Taught(_Engine):
        def raw_spans(self, text):
            names, structured = super().raw_spans(text)
            known = names + structured
            extra = [Span(s.start, s.end, s.code.split(":", 2)[1], s.code) for s in taught.find(text)
                     if not any(s.start < k.end and k.start < s.end for k in known)]
            return names + extra, structured

    return _Taught(entries)


# --------------------------------------------------------------------------- awb clean measure


REPO_ENV = "AWB_REPO"
"""An unpacked copy of the repository (the zip of the public main) for `awb clean measure` on an install by pip, which
carries no calibration/ and no tests/fixtures.py (2026-12-11, the laptop on Windows)."""


def pack_dir() -> Path:
    from awb import patterns

    repo = os.environ.get(REPO_ENV)
    if repo:
        return Path(repo) / "calibration" / "redteam" / "wipe"
    return Path(patterns.RULES_DIR).parent / "calibration" / "redteam" / "wipe"


MISSING_PACK = ("the wipe pack is not in this install: unpack the zip of the public main "
                "(https://github.com/shimoza/tcp-awb/archive/refs/heads/main.zip) and set %s to its folder" % REPO_ENV)


def pack_state() -> tuple[str, int]:
    """How the wipe pack of `awb clean measure` stands, and a count for "stale":

    - "clone": no AWB_REPO, the pack lies beside the rules (a git clone);
    - "unset": no AWB_REPO and no pack beside the rules (an install by pip);
    - "missing": AWB_REPO names no folder; "no-pack": the folder holds no pack (not the unpacked zip, or its parent);
    - "stale": the awb of that folder is not the awb that runs (the count of its .py files that differ or are gone):
      `awb clean update` installed a newer awb and the unpacked zip stayed, so the pack is of another commit;
    - "ok": the copy in AWB_REPO is of the commit of the awb that runs."""
    repo = os.environ.get(REPO_ENV)
    if not repo:
        return ("clone" if (pack_dir() / "clean_compare.py").is_file() else "unset"), 0
    root = Path(repo.strip().strip('"'))
    if not root.is_dir():
        return "missing", 0
    if not (root / "calibration" / "redteam" / "wipe" / "clean_compare.py").is_file() or not (root / "awb").is_dir():
        return "no-pack", 0
    own = Path(__file__).resolve().parent
    differ = 0
    for path in sorted(own.rglob("*.py")):
        rel = path.relative_to(own)
        if "__pycache__" in rel.parts:
            continue
        try:
            same = (root / "awb" / rel).read_bytes().replace(b"\r\n", b"\n") == path.read_bytes().replace(b"\r\n",
                                                                                                         b"\n")
        except OSError:
            same = False
        differ += not same
    return ("stale" if differ else "ok"), differ


STALE_PACK = ("the copy of the repository in %s is not the commit of the awb that runs (%%d files of awb differ): "
              "download and unpack the zip of the public main again" % REPO_ENV)


def pack_line() -> str:
    """The line of `awb clean doctor` about the wipe pack of `awb clean measure`."""
    state, n = pack_state()
    if state == "clone":
        return "wipe pack: in this clone (awb clean measure runs it)"
    if state == "unset":
        return "wipe pack: %s is not set, awb clean measure cannot run; %s" % (REPO_ENV, MISSING_PACK)
    if state == "missing":
        return ("wipe pack: %s names a folder that is not there (a new terminal after setx?); %s"
                % (REPO_ENV, MISSING_PACK))
    if state == "no-pack":
        return ("wipe pack: the folder of %s holds no calibration/redteam/wipe (it must be the folder with awb/, "
                "rules/ and calibration/ in it, for example C:\\Tools\\tcp-awb-main); %s" % (REPO_ENV, MISSING_PACK))
    if state == "stale":
        return "wipe pack: STALE, " + STALE_PACK % n
    return "wipe pack: %s holds the pack of the awb that runs" % REPO_ENV


def _modules(pack: Path, only) -> list[tuple[str, Path]]:
    found = {p.stem[len("cases_"):]: p for p in sorted(pack.glob("cases_*.py"))}
    if only:
        missing = [m for m in only if m not in found]
        if missing:
            raise LLMError("no case module %s in the pack" % ", ".join(missing))
        return [(m, found[m]) for m in only]
    return sorted(found.items())


def measure(url: str | None = None, *, use_model: bool = False, only=None, pack: Path | None = None,
            say=print, model: Model | None = None) -> dict:
    """`awb clean measure`: every case of the wipe pack through `awb clean` (docs) in a throw-away laptop with the
    invented register, with the rules alone and, with `use_model`, with the model pass. Prints a line per case
    module with leaks, losses and errors (cases) for both and returns the counts.

    A measure is valid only when every case ran (the owner's measure of 2026-12-22 on Windows: every case ended in
    an error within half a second and the table showed zeros): `result["problems"]` names what makes it invalid (a
    case run that ended in an error, with the class of the first one; no case at all; a model that answered no
    piece) and is empty for a valid one. A column in which no case ran shows `-`, never 0."""
    if use_model and model is None:
        model = Model(url)
    root = pack_dir().parents[2]
    pack = Path(pack) if pack is not None else pack_dir()
    if not (pack_dir() / "clean_compare.py").is_file():
        raise LLMError(MISSING_PACK)
    if str(root) not in sys.path:
        sys.path.insert(0, str(root))
    try:
        from calibration.redteam.wipe import clean_compare as cc
        from calibration.redteam.wipe import harness as wh
    except ImportError:
        raise LLMError(MISSING_PACK) from None
    modules = _modules(pack, only)
    # read the word lists before the laptop home is a throw-away one: the German ones at the import, the Russian
    # dictionary on its first use (the laptop's measure of 2026-12-23 ran without it and showed a leak of its own)
    from awb.intake.wipe import lexicon, talk  # noqa: F401
    talk._russian_words()
    saved = os.environ.get(laptop.HOME_ENV)
    work = Path(tempfile.mkdtemp(prefix="awb-measure-"))
    say("measure: the wipe pack through awb clean (docs), invented cases only; leaks, losses and errors count cases")
    if pack_state()[0] == "stale":
        say("warning: " + STALE_PACK % pack_state()[1])
    say("%-14s %5s | %-11s | %-11s | %s" % ("module", "cases", "rules", "with model" if model else "model",
                                            "errors (empty: none)"))
    say("%-14s %5s | %5s %5s | %5s %5s | %s" % ("", "", "leak", "loss", "leak", "loss",
                                                "rules model" if model else "rules"))
    named: list[str] = []                               # the ids of the invented cases that leak or lose
    result: dict = {"modules": {}, "rules": Counter(), "model": Counter() if model else None, "cases": 0,
                    "errors": 0, "first_error": None, "problems": []}
    try:
        for name, path in modules:
            cases = wh.load_cases(path)
            row = {"cases": len(cases), "rules": Counter(), "model": Counter() if model else None}
            for case in cases:
                for col, llm in (("rules", None), ("model", model)):
                    if col == "model" and model is None:
                        continue
                    rec = cc.clean_once(case, work, "docs", llm=llm)
                    # a file that was skipped and gave no copy was not read (a pdf on a laptop without poppler):
                    # nothing of it can leak, so it would count as clean; no case of the pack skips on the host
                    error = rec["error"] or (NOT_READ if rec["skipped"] and not rec["outputs"] else None)
                    if error:                           # a case that could not run says nothing about the cleaning
                        row[col]["error"] += 1
                        if result["first_error"] is None:
                            # the class of the exception, the module and the id of the invented case: never a text
                            result["first_error"] = (_class_name(error), name, str(case["id"]))
                        continue
                    row[col]["ran"] += 1
                    row[col]["leak"] += bool(rec["leaks"])
                    row[col]["loss"] += bool(rec["losses"])
                    if col == "model" or model is None:
                        found = [w for w, k in (("leak", "leaks"), ("loss", "losses")) if rec[k]]
                        if found:
                            named.append("%s %s: %s" % (name, case["id"], " and ".join(found)))
            result["modules"][name] = row
            result["cases"] += row["cases"]
            result["rules"].update(row["rules"])
            if model:
                result["model"].update(row["model"])
            say(_measure_line(name, row))
        say(_measure_line("all", {"cases": result["cases"], "rules": result["rules"], "model": result["model"]}))
        if model:
            say("model: %d pieces sent, %d missed%s" % (model.sent, model.missed, causes_text(model)))
        for line in named:
            say("  " + line)
        result["errors"] = result["rules"]["error"] + (result["model"]["error"] if model else 0)
        result["problems"] = _measure_problems(result, model)
        for line in result["problems"]:
            say(line)
        if result["problems"]:
            say("measure: NOT VALID, the numbers above say nothing about the cleaning")
    finally:
        shutil.rmtree(work, ignore_errors=True)
        if saved is None:
            os.environ.pop(laptop.HOME_ENV, None)
        else:
            os.environ[laptop.HOME_ENV] = saved
    return result


def _class_name(text) -> str:
    """The name of an exception class as a line may carry it: an identifier, cut."""
    return re.sub(r"[^A-Za-z0-9_.]", "", str(text))[:60] or "Exception"


MISSING_MODULE_ERRORS = ("ModuleNotFoundError", "ImportError")
NOT_READ = "FileNotRead"                                # no exception: awb clean skipped the file of the case


def _measure_problems(result: dict, model) -> list[str]:
    """What makes a measure invalid, one line each; empty for a valid one."""
    out = []
    if not result["cases"]:
        out.append("no case ran: the pack has no case in the modules asked for")
    if result["errors"]:
        cls, module, case_id = result["first_error"]
        runs = result["rules"]["ran"] + result["rules"]["error"] + (
            result["model"]["ran"] + result["model"]["error"] if model else 0)
        hint = ("a case that builds a docx, pptx, xlsx or pdf needs python-docx, python-pptx, openpyxl or reportlab "
                "on this laptop: py -m pip install --user python-docx python-pptx openpyxl reportlab, or name the "
                "modules with --only" if cls in MISSING_MODULE_ERRORS
                else "awb clean skipped the file of the case and made no copy, as it does for a pdf when the poppler "
                     "tools are missing: awb clean doctor names them" if cls == NOT_READ
                else "awb clean doctor checks the install; send this line to the Workbench")
        out.append("%d of %d case runs ended in an error; the first one: %s in %s %s (%s)"
                   % (result["errors"], runs, cls, module, case_id, hint))
    if model is not None and result["model"]["ran"] and (not model.sent or model.missed >= model.sent):
        out.append("the local model answered no piece (%d sent, %d missed): the model column is the rules alone; "
                   "awb clean doctor names the models of the local server" % (model.sent, model.missed))
    return out


def _measure_cells(c) -> str:
    if c is None or (c["error"] and not c["ran"]):      # no case of this column ran: no number, never a zero
        return "%5s %5s" % ("-", "-")
    return "%5d %5d" % (c["leak"], c["loss"])


def _measure_line(name: str, row: dict) -> str:
    """One line of the table. The last column counts the case runs that ended in an error (rules, then model); it is
    empty for a row without one, so a line with a number there is never a clean line."""
    r, m = row["rules"], row["model"]
    errors = ""
    if r["error"] or (m is not None and m["error"]):
        errors = " | %5d" % r["error"] + (" %5d" % m["error"] if m is not None else "") + "  <- ERROR"
    return "%-14s %5d | %s | %s%s" % (name, row["cases"], _measure_cells(r), _measure_cells(m), errors)


# --------------------------------------------------------------------------- the commands


def teach_main(argv: list[str]) -> int:
    from awb.cli import SafeParser

    ap = SafeParser(prog="awb clean teach", description="Local corrections of this laptop in "
                    "~/awb-laptop/vault/teach.tsv (600), read by every later run: keep WORD (a word the wipe "
                    "replaced that must stay), wipe WORD [--kind] (a name that got through), list (counts per kind). "
                    "Nothing of it is ever sent.")
    ap.add_argument("action", choices=("keep", "wipe", "list"))
    ap.add_argument("word", nargs="?", default=None, metavar="WORD", help="the word or the phrase as it stood")
    ap.add_argument("--kind", default=None, choices=KINDS, help="the kind of a wipe word (default person)")
    try:
        args = ap.parse_args(argv)
    except SystemExit as exc:
        return 0 if exc.code in (0, None) else 2
    try:
        if args.action == "list":
            if args.word or args.kind:
                raise LLMError("teach list takes no word")
        else:
            if not args.word:
                raise LLMError("teach %s takes a WORD" % args.action)
            if args.action == "keep" and args.kind:
                raise LLMError("--kind goes with teach wipe")
            teach(args.action, args.word, args.kind)
    except LLMError as err:
        print("awb clean teach: %s" % err, file=sys.stderr)
        return 2
    except OSError as err:
        print("awb clean teach: %s (operating system error)" % type(err).__name__, file=sys.stderr)
        return 2
    print("\n".join(teach_lines()))
    return 0


def measure_main(argv: list[str]) -> int:
    from awb.cli import SafeParser

    ap = SafeParser(prog="awb clean measure", description="The wipe pack (invented cases only) through awb clean "
                    "with the rules alone and, with --llm, with the pass of the local model: leaks and losses per "
                    "case module for both.")
    ap.add_argument("--llm", nargs="?", const="", default=None, metavar="URL", help="also with the local model "
                    "(default %s, else AWB_CLEAN_LLM_URL); loopback only" % DEFAULT_URL)
    ap.add_argument("--only", nargs="+", default=None, metavar="MODULE", help="these case modules only "
                    "(transcripts, meetings ...)")
    try:
        args = ap.parse_args(argv)
    except SystemExit as exc:
        return 0 if exc.code in (0, None) else 2
    try:
        result = measure(args.llm or None, use_model=args.llm is not None, only=args.only)
    except LLMError as err:
        print("awb clean measure: %s" % err, file=sys.stderr)
        return 2
    except Exception as err:  # noqa: BLE001 - the class alone: a text of an exception may carry a path or a value
        print("awb clean measure: stopped by %s before the table was complete; nothing was measured"
              % _class_name(type(err).__name__), file=sys.stderr)
        return 2
    return 1 if result["problems"] else 0
