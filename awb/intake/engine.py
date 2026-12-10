"""The engine of the intake: detection, tokens and replacement for one run (`_Engine`), the candidates the rest of
the Workbench asks for (`short_text_candidates`, `unknown_candidates`) and the final check over the body of an
output (`_body_hits`). One part of the intake package (F1 step 8); the run and the package text are awb/intake.py,
the candidate rules awb/intake/wipe/. Nothing in this module writes a matched value or a form into an exception or
a log line.
"""
from __future__ import annotations

import hashlib
import re
import secrets
from collections import Counter

from awb import codes, normalize, patterns, register
from awb import report as _report
from awb.extract.text import encoded_texts, expand_encoded
from awb.intake import wipe
from awb.matcher import Matcher, Span

FILE_ID_RE = re.compile(r"F-[A-Z2-7]{4}")
"""The shape of a file id. A member or attachment adds .1, .2 ... to the id of its file."""

MAX_PASSES = 4
"""How often the sanitiser normalises and replaces before it gives up and leaves the rest to the final check."""
SECOND_CLASS = "possible-name"
"""The class of a hit of the second check: a registered form found by its letters across word boundaries."""
_SKELETON_WORD_RE = wipe._SKELETON_WORD_RE
_SKELETON_MIN = 3
_SKELETON_CASE_FREE = 6
"""A single word shorter than this counts only when it does not stand in lower case: short forms that are also
ordinary words stay with the case rules of the matcher."""


_fold = wipe._fold
skeleton = wipe.skeleton

class IntakeError(Exception):
    """The intake cannot run. The message carries codes, counts and positions, never a name or a value."""



# --------------------------------------------------------------------------- candidates

# the candidate rules live in awb/intake/wipe/; these names are the interface the rest of the Workbench uses
STRONG_RULES = wipe.STRONG_RULES
"""The rules that rarely fire on ordinary words: a short text such as a project goal is checked with these."""
SHORT_TEXT_RULES = STRONG_RULES + (wipe._first_name_pair_candidates,)
"""The rules of a commit message and a ledger line (TM0): the strong rules and a run that opens with a listed first
name. A technical term they take for a name goes into the section intake-seed of rules/allowed-terms.txt."""
_RULE_CLASS = {wipe._company_candidates: "company", wipe._label_candidates: "unknown",
               wipe._spaced_candidates: "unknown"}
keep_key = wipe.keep_key
WipeSpan = wipe.WipeSpan


def _collect(text: str, known: list[Span], state: wipe.WipeState | None = None) -> list[WipeSpan]:
    """The candidates of `text` that `known` does not cover: spans with their class (person, company, place,
    unknown) and the rule that found them (DESIGN.md section 2 of presentations/names)."""
    return wipe.collect(text, known, state)


def unknown_candidates(text: str, known: list[Span], rules=wipe._ALL_RULES, keep=()) -> list[str]:
    """The strings of `text` the rules of the first release take for names (wipe._ALL_RULES, or `rules`: the goal
    check of `awb spawn` passes STRONG_RULES), ordered by position, without duplicates; a phrase of `keep` (the keep
    list of the vault) is never one of them. The rules of wipe mode are `_collect`; `rules=None` gives its values.
    Private: the values go to the private report only."""
    if rules is None:
        return wipe.wipe_values(text, known, keep)
    return wipe.unknown_candidates(text, known, rules, keep)


_SHORT_ALLOWED = wipe._list("allowed-terms.txt", section="intake-seed")
"""The way out of SHORT_TEXT_RULES: a term of the section intake-seed of rules/allowed-terms.txt, case folded."""


def _allowed_candidate(value: str) -> bool:
    """A candidate that is a phrase of the allowed terms, or whose every word is one."""
    key = " ".join(re.findall(r"\w+", value.casefold()))
    return bool(key) and (key in _SHORT_ALLOWED or all(w in _SHORT_ALLOWED for w in key.split()))


def short_text_candidates(text: str) -> list[tuple[str, int]]:
    """(class, line) of each name-shaped candidate of a short text by SHORT_TEXT_RULES, the class person, company
    or unknown, the line counted from 1; a candidate of the allowed terms is none. A fact id or a file id of the
    Workbench (codes.OWN_ID_RE: KB-Q7M4, F-Q7M4.1) is read as the word "code", never as a name (Q-0010). The caller
    runs the register check first. Never a value."""
    out: list[tuple[str, int]] = []
    for n, line in enumerate(text.splitlines(), start=1):
        norm = codes.OWN_ID_RE.sub("code", normalize.normalize(line).text)
        for rule in SHORT_TEXT_RULES:
            if any(not _allowed_candidate(v) for v in wipe.unknown_candidates(norm, [], (rule,))):
                found = (_RULE_CLASS.get(rule, "person"), n)
                if found not in out:
                    out.append(found)
    return out


REWORD_HINT = ("reword it: a role or a code in place of the name; a technical term the rule takes for a name goes "
               "into the section intake-seed of rules/allowed-terms.txt (the word, or the phrase as written)")


# --------------------------------------------------------------------------- detection and replacement


def _resolve(names: list[Span], structured: list[Span]) -> list[Span]:
    """One list without overlaps. A structured hit that holds name hits wins over them (a mail address at a
    registered domain becomes one MAIL token) and a structured hit inside a name hit is dropped. Spans that
    still overlap (a partial overlap or a chain of them) are merged into one span over all of them, with the
    structured class when one of them is structured."""
    kept: dict[int, Span] = {id(s): s for s in names}
    extra: list[Span] = []
    for s in structured:
        over = [a for a in kept.values() if a.start < s.end and s.start < a.end]
        if over and any(a.start <= s.start and s.end <= a.end for a in over):
            continue
        for a in over:
            kept.pop(id(a), None)
        start = min([s.start] + [a.start for a in over])
        end = max([s.end] + [a.end for a in over])
        extra.append(Span(start, end, s.cls) if (start, end) != (s.start, s.end) else s)
    merged: list[Span] = []
    for s in sorted(list(kept.values()) + extra, key=lambda s: (s.start, s.end)):
        if merged and s.start < merged[-1].end:
            last = merged[-1]
            if last.cls == "name" and s.cls == "name":
                cls, code = "name", last.code
            else:
                cls, code = (last.cls if last.cls != "name" else s.cls), None
            merged[-1] = Span(last.start, max(last.end, s.end), cls, code)
        else:
            merged.append(s)
    return merged


def _canon(cls: str, value: str) -> str:
    """The key under which one structured value gets one token."""
    v = re.sub(r"\s+", "", value).casefold()
    if cls == "phone":
        v = ("+" if v.startswith("+") else "") + re.sub(r"\D", "", v)
    return v


_DATA_PERSON_RE = re.compile(r"(?<![^\W_])([A-Z][^\W\d_A-Z]+)_([A-Z][^\W\d_A-Z]+)(?![^\W\d_A-Z])")
"""First_Last inside an identifier of a data literal: two capitalised words joined by one underscore."""


_DATA_REASONS = {
    "mail": "mail address pattern", "phone": "phone pattern with a phone word or without a number label",
    "iban": "IBAN pattern with a valid checksum", "bic": "BIC pattern", "vat": "VAT id pattern",
    "hrb": "commercial register pattern", "tax": "tax number pattern", "ip": "IP address pattern",
    "url": "web address or host pattern", "mac": "MAC address pattern",
}


def _reason(cls: str, rule: str) -> str:
    """Why a value was replaced, in words that carry no value: the rule of a guessed name, a form of the register,
    the pattern of structured data."""
    if cls in wipe.WIPE_CLASSES:
        return "rule: %s" % (rule or "candidate")
    if cls == "name":
        return "form of the register"
    return _DATA_REASONS.get(cls, "%s pattern" % cls)


class _Engine:
    """Detection, tokens and replacement for one run. Holds the only map from values to tokens: the codes of
    registered forms, the tokens of structured data and, in `wipe`, the tokens of the candidates and the forms the
    run learned."""

    def __init__(self, entries: list[register.Entry], entry: bool = False):
        self.entry = entry
        """The engine of the entry (DMZ 1): an address, a host name and a web address (`patterns.ENTRY_KEPT`) are kept as
        written, no finding and no token, and no form is learned from them. The laptop clean builds its engine without it."""
        self.matcher = Matcher(register.forms_for_matching(entries))
        self.forms = len({(e.code, e.form) for e in entries if e.status == "active"})
        # short active forms: a fresh code must not carry one, not even inside the random part
        self._short = sorted({re.sub(r"[\W_]", "", e.form).casefold() for e in entries if e.status == "active"}
                             - {""}, key=len)
        self._short = [f for f in self._short if 3 <= len(f) <= 6]
        self.used: set[str] = set(register.codes(entries))
        self.tokens: dict[tuple[str, str], str] = {}
        self.prior: dict[tuple[str, str], str] = {}
        """(class, canonical value) -> the code an earlier import of the customer gave that value (`use_prior`): a
        redo and a later import keep it (tcp-s5i3, tcp-7c7b 2026-11-29)."""
        self.code_key: bytes | None = None
        """The secret key of the customer's codes (`use_prior`): a value no earlier import coded gets a code derived
        from it, the same in every later run. Without it a code is random."""
        self.hits: dict[tuple[str, str], _report.Hit] = {}
        self.wipe = wipe.WipeState()
        self.wipe.entry = entry
        self.fast = None
        """The wipe and final check of the trusted fast path (awb/intake/fastpath.py) when the run is trusted."""
        self.numbers_kept = 0
        """Phone-shaped numbers of the sanitised texts kept as written after the label of another kind of number."""
        # the second check (T-13): every registered variant as a skeleton, compared over whole words
        self._skeletons = {s for s in (skeleton(v) for v, _ in register.forms_for_matching(entries))
                           if len(s) >= _SKELETON_MIN}
        self._skeleton_max = max((len(s) for s in self._skeletons), default=0)

    @property
    def keep(self) -> tuple[str, ...]:
        """The phrases of the keep list: never a candidate, never a learned form."""
        return self.wipe.keep

    @keep.setter
    def keep(self, phrases) -> None:
        self.wipe.keep = tuple(phrases)

    # tokens

    def safe(self, code: str) -> bool:
        """A code that no check would ever report: no register form in it and no structured shape."""
        low = code.casefold()
        if any(f in low for f in self._short):
            return False
        return not self.matcher.find(code) and not patterns.find_structured(code)

    def use_prior(self, prior: dict[tuple[str, str], str], key: bytes | None) -> None:
        """The codes of the earlier imports of the customer and the key of its new codes. A prior code is reserved,
        so that no other value gets it."""
        self.prior = {k: v for k, v in prior.items() if codes.is_code(v)}
        self.used.update(self.prior.values())
        self.code_key = key

    def _derived(self, kind: str, key: tuple[str, str]) -> str | None:
        """The code of a value derived from the customer key: the first free and safe one of a fixed sequence."""
        if not self.code_key:
            return None
        for n in range(1000):
            raw = hashlib.blake2b(("%d\0%s\0%s" % (n, key[0], key[1])).encode("utf-8"), key=self.code_key[:64],
                                  digest_size=4).digest()
            bits = int.from_bytes(raw, "big")
            code = "%s-%s" % (kind, "".join(codes.ALPHABET[(bits >> (5 * i)) & 31] for i in range(4)))
            if code not in self.used and self.safe(code):
                self.used.add(code)
                return code
        return None

    def fresh(self, kind: str, key: tuple[str, str] | None = None) -> str:
        """A new code of `kind`: for the value `key` the code of an earlier import, else the one the customer key
        derives, else a random one."""
        if key is not None:
            code = self.prior.get(key)
            if code and code.startswith(kind + "-") and self.safe(code):
                return code
            code = self._derived(kind, key)
            if code:
                return code
        for _ in range(1000):
            code = codes.new_code(kind, self.used)
            if self.safe(code):
                self.used.add(code)
                return code
        raise IntakeError("could not find a free %s code" % kind)

    def fresh_file_id(self, taken: set[str]) -> str:
        for _ in range(1000):
            fid = "F-" + "".join(secrets.choice(codes.ALPHABET) for _ in range(4))
            if fid not in taken and self.safe(fid):
                taken.add(fid)
                return fid
        raise IntakeError("could not find a free file id")

    def token_for(self, span: Span, value: str) -> str:
        if span.cls in wipe.WIPE_CLASSES:
            return wipe.token_for(self.wipe, span, value)
        if span.cls == "name" and span.code:
            return span.code
        key = (span.cls, _canon(span.cls, value))
        token = self.tokens.get(key)
        if token is None:
            token = self.fresh(span.cls.upper(), key)
            self.tokens[key] = token
        return token

    def record(self, where: str, span: Span, value: str, token: str) -> None:
        key = (token, value.casefold())
        hit = self.hits.get(key)
        if hit is None:
            rule = ""
            if span.cls in wipe.WIPE_CLASSES:
                rule = wipe.LEARNED if (span.code or "").startswith("L:") else (span.form or "candidate")
            hit = self.hits[key] = _report.Hit(token=token, cls=span.cls, value=value, rule=rule,
                                               reason=_reason(span.cls, rule))
        hit.count += 1
        hit.where.setdefault(where, []).append(span.start)

    def spared_counts(self) -> Counter:
        """(reason, rule in words) -> candidates the checks of the rules kept as written in this run."""
        return Counter(self.wipe.spared.values())

    def learned_forms(self) -> list[tuple[str, str, str]]:
        """(form, class, the value it came from) of every form the run learned, for the private report."""
        out = []
        for low, (word, key) in sorted(self.wipe.learned.words.items()):
            out.append((word, key[0], self.wipe.sources.get(low, "")))
        for short, key in sorted(self.wipe.learned.short.items()):
            out.append((short, key[0], "abbreviation of %s" % key[1]))
        return out

    # spans

    def placed(self, text: str) -> list[tuple[int, int]]:
        """Where `text` holds a code of the register or one this run gave: no rule may match it again (tcp-s5i3
        2026-11-29: a BIC label rule read BIC-ABCD and the words after it as a new bank code, BIC-BIC-...)."""
        given = self.used | set(self.tokens.values())
        return [m.span() for m in codes.PLACEHOLDER_RE.finditer(text) if m.group(0) in given]

    def raw_spans(self, text: str) -> tuple[list[Span], list[Span]]:
        """Registered forms and structured data; none that touches a placed code."""
        names, structured = self.matcher.find(text), patterns.find_structured(text)
        taken = self.placed(text) if (names or structured) else []
        if taken:
            names = [s for s in names if not any(a < s.end and s.start < b for a, b in taken)]
            structured = [s for s in structured if not any(a < s.end and s.start < b for a, b in taken)]
        return names, structured

    def data(self, spans: list[Span]) -> list[Span]:
        """The structured spans the run reports: all of them, at the entry without the kept classes. The candidate rules
        still read every span as ground they do not guess on (a word of an address is no name)."""
        return patterns.entry_view(spans) if self.entry else spans

    def spans(self, text: str, candidates: bool = True) -> tuple[list[Span], list[Span]]:
        """Registered forms, and structured data with the candidates and the learned forms of the run (wipe mode)."""
        names, every = self.raw_spans(text)
        structured = self.data(every)
        if not candidates:
            return names, structured
        return names, structured + wipe.wipe_spans(self.wipe, text, names, every)

    def detect(self, where: str, text: str, names_only: bool = False) -> list[str]:
        """Record every registered form and piece of structured data of `text` with its token, learn the forms of
        its candidates and return their values (for `--review`). Positions are recorded in `text` as given. With
        `names_only` only registered forms are looked for and nothing is learned (for raw parts that no reader
        renders). A file name is scanned but teaches nothing (a file named like a closing is no signer)."""
        if not text:
            return []
        n = normalize.normalize(text)
        names = self.matcher.find(n.text)
        structured = [] if names_only else patterns.find_structured(n.text)
        for s in _resolve(names, self.data(structured)):
            value = n.text[s.start:s.end]
            first = normalize.original_span(n, s.start, s.end)[0]
            self.record(where, Span(first, first + len(value), s.cls, s.code), value, self.token_for(s, value))
        if names_only or where.endswith("file name"):
            return []
        spans = wipe.learn(self.wipe, n.text, names, structured)
        out: list[str] = []
        seen: set[str] = set()
        for s in spans:
            value = re.sub(r"\s+", " ", n.text[s.start:s.end]).strip()
            if value and value.casefold() not in seen:
                seen.add(value.casefold())
                out.append(value)
        return out

    def data_spans(self, text: str) -> tuple[list[Span], list[Span]]:
        """The spans of a data literal of a code file (a key, an identifier, a SQL statement: awb/extract/text.py
        literal_pieces): registered forms, structured data and the learned forms of the run that stand as a capitalised
        word of their own; no candidate rule guesses there (ask 2026-11-27-tcp-7c7b)."""
        names, every = self.raw_spans(text)
        structured = self.data(every)
        taken_spans = names + every

        def taken(a: int, b: int) -> bool:
            return any(a < s.end and s.start < b for s in taken_spans)

        learned = []
        for s in self.wipe.learned.find(text, taken, keep=self.wipe.keep):
            left = text[s.start - 1] if s.start > 0 else " "
            right = text[s.end] if s.end < len(text) else " "
            # glued by a hyphen or a slash the word is a piece of an identifier, a key or a path (tok-Name, a/Name):
            # it stays, as the code that reads it expects it (tcp-7c7b 2026-12-09, a test token value)
            if text[s.start:s.start + 1].isupper() and left not in "_.$@{[-/" and right not in "_.(-/":
                learned.append(s)
        # a first name of the list and a capitalised word no list knows, joined by an underscore, are a person also
        # in an identifier (Max_Qwertzung_export); Max_Connections and max_cu stay
        for m in _DATA_PERSON_RE.finditer(text):
            first, last = m.group(1), m.group(2)
            if (first.casefold() in wipe.lexicon._FIRST_NAMES and wipe.lexicon._letters(last) >= 4
                    and not wipe.lexicon._person_known(last) and not wipe.lexicon._dictionary_word(last)
                    and not taken(m.start(), m.end())
                    and not any(m.start() < s.end and s.start < m.end() for s in learned)):
                learned.append(Span(m.start(), m.end(), "person", None, "identifier"))
        return names, structured + learned

    def sanitize(self, text: str, where: str, data: bool = False) -> tuple[str, Counter]:
        """`text` with every hit replaced by its token, normalised: the registered forms by their codes, structured
        data, candidates and learned forms by their tokens; a [company] token right after the customer code merges
        into the code. Counts per class of what was replaced."""
        counts: Counter = Counter()
        if not text:
            return text, counts
        # an encoded block that decodes to text is replaced by that text first, so nothing encoded slips past;
        # bidi overrides and tag characters go, whether or not a hit follows: a viewer would render a reversed
        # or hidden text that no check saw; a larger block that decodes to binary (an embedded picture or font) is a
        # placeholder, its random printable strings would read as unknown words in the final check; a data literal of
        # code (`data`) keeps it as written: the placeholder reads as words, the copy would hold a prose literal and
        # the final check would run the candidate rules on what was wiped as data (tcp-7c7b 2026-12-08, six files
        # failed with "unknown 1"); the candidate rules never read a data literal, and the file still runs
        # a block of a data literal that decodes to text stays as written unless its text holds something to wipe: the
        # code reads the value as it is (tcp-7c7b 2026-12-09, a file name in a URL of a test fixture)
        text, _, _ = expand_encoded(text, placeholders=not data,
                                    keep=(lambda d: not any(self.data_spans(normalize.normalize(d).text)))
                                    if data else None)
        text = normalize.strip_invisible(text)
        for nth in range(MAX_PASSES):
            n = normalize.normalize(text)
            if nth == 0:
                self.numbers_kept += patterns.labelled_numbers(n.text)
            spans = _resolve(*(self.data_spans(n.text) if data else self.spans(n.text)))
            if not spans:
                break

            def token(s: Span, _t=n.text) -> str:
                value = _t[s.start:s.end]
                tok = self.token_for(s, value)
                self.record(where, s, value, tok)
                counts[s.cls] += 1
                # a token never opens a Markdown link: "[person 1](...)" would read as one
                return tok + " " if tok.startswith("[") and _t[s.end:s.end + 1] == "(" else tok

            text = self.matcher.replace(n.text, spans, token)
        return wipe.merge_customer_code(text), counts

    def final_hits(self, text: str, candidates: bool = True) -> list[Span]:
        """Every hit the name check would report in `text`, including inside decoded base64 and hex blocks
        and the printable strings of base64 blocks that decode to binary; with `candidates` also the candidates
        and the learned forms of the run."""
        n = normalize.normalize(text)
        names, structured = self.spans(n.text, candidates)
        hits = names + structured
        for block in encoded_texts(text):
            nb = normalize.normalize(block)
            a, b = self.spans(nb.text, candidates)
            hits.extend(a + b)
        return hits

    def second_hits(self, text: str, learned: bool = True) -> list[Span]:
        """The second check (T-13), by another method than the matcher: the words of the normalised text are
        folded to their letters and joined one after the other; a run of whole words that spells a registered
        variant (with `learned` also a form the run learned) is a hit, whatever stood between the words. A phrase
        of the keep list is left out. Also run over decoded base64 and hex blocks."""
        skeletons = self._skeletons
        if learned:
            skeletons = skeletons | wipe.learned_skeletons(self.wipe)
        if not skeletons:
            return []
        longest = max(len(s) for s in skeletons)
        keep_res = [re.compile(r"\s+".join(re.escape(w) for w in keep_key(k).split()), re.IGNORECASE)
                    for k in self.keep if keep_key(k)]
        hits: list[Span] = []
        for piece in [text] + list(encoded_texts(text)):
            n = normalize.normalize(piece).text
            kept = [(m.start(), m.end()) for r in keep_res for m in r.finditer(n)]
            words = [(m.start(), m.end(), _fold(m.group(0))) for m in _SKELETON_WORD_RE.finditer(n)]
            for i in range(len(words)):
                joined = ""
                for j in range(i, len(words)):
                    joined += words[j][2]
                    if len(joined) > longest:
                        break
                    if joined not in skeletons:
                        continue
                    start, end = words[i][0], words[j][1]
                    single = i == j
                    if single and len(joined) < _SKELETON_CASE_FREE and n[start:end].islower():
                        continue
                    if any(a <= start and end <= b for a, b in kept):
                        continue
                    hits.append(Span(start, end, SECOND_CLASS))
                    break
        return hits

    def leaks(self, text: str, candidates: bool = True) -> list[Span]:
        """What neither the matcher nor the second check may find in a written output; with `candidates` the
        candidate rules and the learned forms may find nothing either."""
        if candidates:
            return self.final_hits(text) + self.second_hits(text)
        return self.final_hits(text, candidates=False) + self.second_hits(text, learned=False)



# --------------------------------------------------------------------------- the final check of an output

_HEADER_LINE_RE = re.compile(r"(?m)^(?:#{1,2} F-[A-Z2-7]{4}(?:\.\d+)*|- (?:file id|kind|state): [^\n]*)$")
_NOTES_LINE_RE = re.compile(r"(?m)^- notes: ")
_READER_MARKS_RE = re.compile(r"[*`|]|</?[A-Za-z][^<>\n]{0,80}>")


def _body_view(text: str) -> str:
    """An output without the header lines the intake writes itself (`# F-ABCD`, `- file id:` ...); the notes stay
    as text. The candidate rules never read those lines: a header is no speaker label."""
    return _NOTES_LINE_RE.sub("", _HEADER_LINE_RE.sub("", text))


_PART_HEADING_RE = re.compile(r"(?m)^## F-[A-Z2-7]{4}(?:\.\d+)+$")
"""The heading of a part of an output (a mail body, an attachment): the wipe read each part on its own."""


def _body_hits(engine: _Engine, text: str) -> list[Span]:
    """The candidates and learned forms left in the body of an output, and the learned forms in the body as a reader
    reads it (marks and table borders as spaces, so that cells join). Candidates of the joined view do not count:
    two cells side by side are no run of a sentence, and the column rules have read the table. Each part of the
    output is read on its own, as the wipe read it: the language of a German mail body is decided on that body, not
    on the body with its longer English attachment (C-17)."""
    cuts = [m.start() for m in _PART_HEADING_RE.finditer(text)]
    if not cuts:
        return _part_hits(engine, text)
    hits: list[Span] = []
    for a, b in zip([0] + cuts, cuts + [len(text)]):
        hits += [Span(s.start + a, s.end + a, s.cls, s.code, s.form) for s in _part_hits(engine, text[a:b])]
    return hits


def _part_hits(engine: _Engine, text: str) -> list[Span]:
    """`_body_hits` of one part."""
    body = _body_view(text)
    n = normalize.normalize(body).text
    names, structured = engine.raw_spans(n)
    hits = wipe.wipe_spans(engine.wipe, n, names, structured)
    reader = _READER_MARKS_RE.sub(lambda m: " " * len(m.group(0)), n)
    if reader != n:
        names, structured = engine.raw_spans(reader)
        hits += [s for s in wipe.wipe_spans(engine.wipe, reader, names, structured)
                 if (s.code or "").startswith("L:")]
    return hits
