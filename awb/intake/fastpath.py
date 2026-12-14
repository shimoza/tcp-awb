"""The trusted fast path of the intake (`awb import --trusted`, B-123, the owner's word of 2026-12-10).

With --trusted the owner vouches that the material holds no unknown name to guess, so no rule guesses one: no
detection, no candidate rule, no learned form, no heading rule and no prose view of code. What is known is still
wiped from every member, text and code alike:

- every registered form of the vault register (each active entry) and every plain form of the owner's blocklists:
  exact, in any case, standing as a word of its own (no letter or digit next to it; an underscore, a dot or a hyphen
  is a boundary). All of them are ONE compiled search per run, a trie of the forms as one regular expression, never
  one search per form; a registered form becomes its code, a blocklist form [withheld];
- mail addresses and phone numbers (`patterns.find_kinds`), as their tokens;
- secrets as in wipe mode (cleanlogs.wipe_secrets first, the lines the gate still finds a secret in after the rest);
  a reference (${VAR}, $(cmd), {{ .Values.x }}, lookup(...), var.x, an IAM action name, a key name alone) is none;
  a value under a key word with the shape of a name (kms_master_key_name) is the heuristic tier of B-122: it stays,
  is counted as `secret-shape` and the copy gets a note, never a silent [secret];
- the persons the rules of COMMENT_PERSON_RULES find in the comment text of a code member, never in its code (dev
  ask 2026-12-10-tcp-bqxi-26): one cheap step, as comments are small;
- home paths and the blocklist lines that are patterns (gate.wipe_gate_classes).

The final check of a copy reads the registered forms and the plain blocklist forms the way the matcher finds them
(also glued into an identifier, spread out or with an accent dropped) and the secret classes of the gate. A hit
withholds that copy alone. A copy that is the text the secret scan of the wipe already read gets that answer again:
the same characters give the same answer.

The steps that read a text alone and know nothing of the run (the secret wipe, the search of mail addresses and phone
numbers, the secret scan of the gate) run in worker processes, one per CPU, when the file holds PARALLEL_FROM
characters of text or more; the codes, the tokens and the record stay in this process. Where no worker process can
start, they run here.

Nothing in this module writes a form or a matched value into an exception or a log line.
"""
from __future__ import annotations

import hashlib
import multiprocessing
import os
import re
from collections import Counter
from concurrent.futures import FIRST_COMPLETED, ProcessPoolExecutor, wait
from concurrent.futures.process import BrokenProcessPool

from awb import cleanlogs, gate, patterns, register
from awb.matcher import Span

KINDS = ("MAIL", "PHONE")
"""The structured classes the fast path wipes."""
PARALLEL_FROM = 2_000_000
"""Characters of text of one file from which the steps of a text alone run in worker processes."""
BATCH = 200_000
"""Characters of text handed to a worker at once (a larger member alone)."""
MAX_WORKERS = 8


def _key(form: str) -> str:
    return " ".join(form.split()).lower()


def _trie_pattern(keys: list[str]) -> str:
    """One regular expression of every key, as a trie: the search tries the letters that can follow at each step,
    never the forms one after the other. A space of a key is any run of white space. Longer keys are preferred."""
    trie: dict = {}
    for key in keys:
        node = trie
        for c in key:
            node = node.setdefault(c, {})
        node[""] = {}

    def emit(node: dict) -> str:
        branches = [(r"\s+" if c == " " else re.escape(c)) + emit(child)
                    for c, child in sorted(node.items()) if c]
        if not branches:
            return ""
        body = branches[0] if len(branches) == 1 else "(?:%s)" % "|".join(branches)
        return "(?:%s)?" % body if "" in node else body
    return emit(trie)


# --------------------------------------------------------------------------- the steps of a text alone


def _prepare(batch: list[tuple[str, str]]) -> list[tuple[str, dict, list[tuple[int, int, str]]]]:
    """(text after the secret wipe, its counts, the mail addresses and phone numbers in it) of every (source, code
    profile) of `batch`. A code copy is wiped with the guard of wipe mode (intake.code_secret_guard)."""
    from awb import intake

    out = []
    for source, profile in batch:
        wiped: Counter = Counter()
        # a name-shaped value under a key word is a heuristic finding: kept and counted, never wiped silently (B-122)
        with cleanlogs.keeping_name_shapes():
            text = cleanlogs.wipe_secrets(source, wiped, intake.code_secret_guard(profile) if profile else None)
        found = [(s.start, s.end, s.cls) for s in patterns.find_kinds(text, KINDS)]
        out.append((text, dict(wiped), found + (comment_persons(text, profile) if profile else [])))
    return out


COMMENT_PERSON_RULES = ("_first_name_pair_candidates", "_title_candidates")
"""The person rules the comments of a code copy get (dev ask 2026-12-10-tcp-bqxi-26): a run of name words that opens
with a listed first name and the name words after a title (Herr, Mr, Dr)."""


def comment_persons(text: str, profile: str) -> list[tuple[int, int, str]]:
    """(start, end, "person") of every person the rules of COMMENT_PERSON_RULES find in the comments of a code copy
    (# ..., // ..., /* ... */, -- ..., REM ...): the comment text alone, never the code, the strings or a docstring."""
    from awb.extract import text as _text
    from awb.intake import engine, wipe

    if profile == "json":
        return []           # JSON has no comments
    out = []
    for a, b, literal in _text.code_segments(text, profile):
        piece = text[a:b]
        if not literal or not piece.lstrip().startswith(_text._COMMENT_STARTS):
            continue
        blocked = wipe._Mask(len(piece), wipe._stop_spans(piece))
        for rule in COMMENT_PERSON_RULES:
            for x, y in getattr(wipe, rule)(piece, blocked):
                if not wipe._technical_value(piece[x:y]) and not engine._allowed_candidate(piece[x:y]):
                    out.append((a + x, a + y, "person"))
    return out


def _scan(batch: list[str]) -> list[frozenset[int]]:
    """The lines of every text of `batch` the gate finds a secret, a private key or a token in."""
    return [frozenset(cleanlogs.secret_lines(text)) for text in batch]


def _workers() -> int:
    try:
        cpus = len(os.sched_getaffinity(0))
    except (AttributeError, OSError):
        cpus = os.cpu_count() or 1
    # one CPU stays with this process: it gives the codes and the tokens between the steps of the workers
    return min(cpus - 1, MAX_WORKERS)


class _Pool:
    """Worker processes for the steps of a text alone, or none (the steps run here): below PARALLEL_FROM characters,
    on one CPU, and when no worker process starts. The workers start from a fresh process (forkserver): they hold
    no lock, no file and no state of the run."""

    def __init__(self, size: int):
        self.pool = None
        if size >= PARALLEL_FROM and _workers() > 1:
            try:
                self.pool = ProcessPoolExecutor(max_workers=_workers(),
                                                mp_context=multiprocessing.get_context("forkserver"))
            except (OSError, ValueError, RuntimeError):
                self.pool = None

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        if self.pool is not None:
            self.pool.shutdown(cancel_futures=True)

    def chain(self, first, items: list, middle, second, size_of, tick=None) -> list:
        """second(middle(i, first(item))) of every item of `items`, in their order: `first` and `second` take a batch
        of items and run in the workers, `middle(i, result)` runs here and gives the item of `second`. An item goes on
        to `second` as soon as its batch is through `first`, so a large text runs its steps while the small ones run
        theirs. `tick(done, total)` after each batch."""
        if self.pool is not None:
            try:
                return self._chain(first, items, middle, second, size_of, tick)
            except (BrokenProcessPool, OSError):
                self.pool.shutdown(cancel_futures=True)
                self.pool = None
        out = []
        for i, item in enumerate(items):
            out += second([middle(i, first([item])[0])])
            if tick:
                tick(i + 1, len(items))
        return out

    def _chain(self, first, items: list, middle, second, size_of, tick) -> list:
        # the largest first, so that no large text starts last; the small ones in batches of BATCH characters
        order = sorted(range(len(items)), key=lambda i: -size_of(items[i]))
        batches: list[list[int]] = []
        size = BATCH
        for i in order:
            if size >= BATCH:
                batches.append([])
                size = 0
            batches[-1].append(i)
            size += size_of(items[i])
        pending = {self.pool.submit(first, [items[i] for i in batch]): (True, batch) for batch in batches}
        out: list = [None] * len(items)
        done = 0
        while pending:
            finished, _ = wait(pending, return_when=FIRST_COMPLETED)
            for future in finished:
                is_first, batch = pending.pop(future)
                results = future.result()
                if is_first:
                    following = [middle(i, result) for i, result in zip(batch, results)]
                    pending[self.pool.submit(second, following)] = (False, batch)
                    continue
                for i, result in zip(batch, results):
                    out[i] = result
                done += len(batch)
                if tick:
                    tick(done, len(items))
        return out


# --------------------------------------------------------------------------- the run


class FastWipe:
    """The wipe and the final check of the trusted fast path for one run. `engine` (awb/intake/engine.py) gives the
    codes of the register, the tokens of mail addresses and phone numbers and the record of the private report;
    `exempt(body, profile)` the lines of a code copy whose secret hits stand in the code itself
    (intake.code_only_secret_lines)."""

    def __init__(self, engine, entries: list[register.Entry], exempt=None):
        self.engine = engine
        self.exempt = exempt
        table: dict[str, str] = {}
        for form, code in register.forms_for_matching(entries):
            key = _key(form)
            if key and any(c.isalnum() for c in key):
                table.setdefault(key, code)
        for form in gate.blocklist_forms():
            key = _key(form)
            if key:
                table.setdefault(key, gate.WITHHELD_TOKEN)
        self.table = table
        self.rx = re.compile(r"(?<![^\W_])%s(?![^\W_])" % _trie_pattern(sorted(table)), re.IGNORECASE) \
            if table else None
        self._scanned: dict[bytes, frozenset[int]] = {}
        """The digest of every text the secret scan read -> its lines: the body of the wipe is read again as the copy by
        the final check, after every other member was wiped."""

    # the wipe

    def spans(self, text: str, found: list[Span] | None = None) -> list[Span]:
        """The registered and blocklist forms and the mail addresses and phone numbers of `text` (`found` when they
        were searched before), without overlaps: the one that starts first wins, of two that start together the
        longer (a mail address over the registered domain in it)."""
        spans: list[Span] = []
        if self.rx is not None:
            for m in self.rx.finditer(text):
                code = self.table.get(_key(m.group(0)), gate.WITHHELD_TOKEN)
                cls = "blocklist" if code == gate.WITHHELD_TOKEN else "name"
                spans.append(Span(m.start(), m.end(), cls, code if cls == "name" else None))
        known = list(spans)
        if self.engine.wipe.owner is not None:
            from awb.intake import wipe
            # the owner's own name is no guess: [owner] here too, where no registered or blocklist form stands (B-142)
            mine = [s for s in wipe.owner_spans(self.engine.wipe, text, known, []) if s.cls == wipe.OWNER]
            spans += mine
            known += mine
        for s in patterns.find_kinds(text, KINDS) if found is None else found:
            # a person of a comment gives way to a registered or blocklist form it touches: that keeps its code
            if s.cls != "person" or not any(k.start < s.end and s.start < k.end for k in known):
                spans.append(s)
        spans.sort(key=lambda s: (s.start, -(s.end - s.start)))
        out: list[Span] = []
        for s in spans:
            if not out or s.start >= out[-1].end:
                out.append(s)
        return out

    def wipe(self, text: str, where: str, found: list[Span] | None = None) -> tuple[str, Counter]:
        """`text` with every span of `spans` replaced; the counts per class."""
        counts: Counter = Counter()
        spans = self.spans(text, found)
        if not spans:
            return text, counts
        pieces: list[str] = []
        last = 0
        for s in spans:
            value = text[s.start:s.end]
            if s.cls == "blocklist":
                token = gate.WITHHELD_TOKEN
            else:
                token = self.engine.token_for(s, value)
                self.engine.record(where, s, value, token)
            counts[s.cls] += 1
            pieces += [text[last:s.start], token]
            last = s.end
        pieces.append(text[last:])
        return "".join(pieces), counts

    def bodies(self, parts: list[tuple[str, str, str, str]], finish=None, tick=None) -> list[tuple[str, Counter]]:
        """(body, counts per class) of every (source, code profile, where, line comment) of `parts`: the secret wipe,
        the registered and blocklist forms, mail addresses and phone numbers, home paths and the blocklist patterns,
        `finish(body, profile, source)` on a code copy (its tokens in the form its code carries), then the lines the
        gate still finds a secret in, removed (a comment line of a code copy). `tick(done, total)` reports progress."""
        size = sum(len(source) for source, _, _, _ in parts)
        mids: list[tuple[str, Counter]] = [("", Counter())] * len(parts)

        def middle(n: int, prepared) -> str:
            source, profile, where, _ = parts[n]
            text, wiped, found = prepared
            body, counts = self.wipe(text, where, [Span(a, b, cls) for a, b, cls in found])
            body, gate_counts = gate.wipe_gate_classes(body)
            if finish is not None and profile:
                body = finish(body, profile, source)
            counts.update(wiped)
            counts.update(gate_counts)
            mids[n] = (body, counts)
            return body

        with _Pool(size) as pool:
            lines = pool.chain(_prepare, [(source, profile) for source, profile, _, _ in parts], middle, _scan,
                               lambda item: len(item[0]), tick)
        for (body, _), found in zip(mids, lines):
            self._scanned[_digest(body)] = found
        out = []
        for (body, counts), (_, profile, _, comment) in zip(mids, parts):
            out.append((cleanlogs.drop_lines(body, self.secret_lines(body, profile), counts, comment), counts))
        return out

    def secret_lines(self, text: str, profile: str = "") -> set[int]:
        """The lines of `text` the gate finds a secret, a private key or a token in, without the lines of a code copy
        (`profile`) whose hits stand in the code itself. A text read before gets its answer again."""
        key = _digest(text)
        found = self._scanned.get(key)
        if found is None:
            found = self._scanned[key] = _scan([text])[0]
        out = set(found)
        if out and profile and self.exempt is not None:
            out -= self.exempt(text, profile)
        return out

    # the final check

    def final_hits(self, text: str, code_parts=()) -> list[Span]:
        """The registered forms (class name), the plain blocklist forms (class blocklist) and the secret classes
        (class secret) left in `text`. `code_parts` are (body, profile) of the code copies the text holds: each is
        read for secrets on its own, with the lines of its code exempt as in the wipe."""
        hits = self.engine.matcher.find(text)
        if hits:
            placed = self.engine.placed(text)
            hits = [s for s in hits if not any(a < s.end and s.start < b for a, b in placed)]
        hits += [Span(a, b, "blocklist") for a, b in gate.blocklist_form_spans(text)]
        rest = text
        for body, profile in code_parts:
            # a copy stands in a text without its blank lines at the start and the end; the body is read as wiped
            piece = body.strip("\n")
            if piece and piece in rest:
                rest = rest.replace(piece, "", 1)
                hits += [Span(0, 0, "secret") for _ in self.secret_lines(body, profile)]
        hits += [Span(0, 0, "secret") for _ in self.secret_lines(rest)]
        return hits


def _digest(text: str) -> bytes:
    return hashlib.blake2b(text.encode("utf-8", "surrogatepass")).digest()
