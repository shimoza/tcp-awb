"""The vocabulary, one run (WipeState, its tokens and `bind`) and the interface of the intake (`collect`,
`candidate_spans`, `wipe_spans`, `merge_customer_code`, `keep_key`). One family of the wipe rules (F1 step 8); the
package text is awb/intake/wipe/__init__.py.
"""
from __future__ import annotations

import functools
import hashlib
import re
from collections import Counter
from dataclasses import dataclass

from awb import codes, normalize
from awb import words as _word_lists
from awb.intake.wipe.basic import _COMPANY_RE, _Mask, _SPACED_RE, _TITLES, _mail_candidates, _spaced_words, _stop_spans
from awb.intake.wipe.lexicon import (_CODE_KIND_WORDS, _EXTRA_KNOWN, _FIRST_NAMES, _GENERIC_COMPANY_WORDS, _GERMAN_ADJ,
                                     _GERMAN_FUNCTION, _GERMAN_KNOWN, _PARTICLE_WORDS, _PRODUCT_LABEL_RE,
                                     _generic_local, _generic_word, _german_noun_run, _known_word, _letters,
                                     _ORG_OPENERS)
from awb.intake.wipe.lexicon import _dictionary_word, _known_word, _trim_product_words
from awb.intake.wipe.lexicon import _TECH_FORMS, _TECH_MULTI, _code_spans, _plain_value, _tech_spans, _technical_value
from awb.intake.wipe.lexicon import _NAME_WORDS, _noun_value, _platform_part
from awb.intake.wipe import talk
from awb.intake.wipe.proposed import (PROPOSED_RULES, numbered_label_spans, _DC_RE, _blank_marks, _name_shaped, _plausible, _run_rule_exempt,
                                      _token_spans, _trim_run, _value_words)
from awb.intake.wipe.learned import _Learned, _TITLES_EXTRA, _domain_label, _host_labels, _opening_position
from awb.intake.wipe.learned import _CYRILLIC_RE, _LATIN_ENDINGS, _WORD_AFTER, _WORD_BEFORE
from awb.intake.wipe.lexicon import _QUANTITY_FIRSTS, _TITLE_WORDS, _quantity_abbreviation
from awb.intake.wipe.proposed import _text_lows, _unlisted_word, surname_cue_links
from awb.matcher import Span


# --------------------------------------------------------------------------- the vocabulary

_CORPUS = frozenset(_word_lists.load(_word_lists.WORDS_FILE))
"""The capitalised words of the public corpus (rules/known-words.txt from two files on)."""
_PHRASES = frozenset(_word_lists.load(_word_lists.PHRASES_FILE)) | _TECH_MULTI
_VOCAB = _CORPUS | _GERMAN_KNOWN | _GERMAN_FUNCTION | _EXTRA_KNOWN | _GERMAN_ADJ | _TECH_FORMS
_RUN_EXEMPT: set = set()
"""Casefolded words of the values under product labels (Hersteller: Kemp, Tools: Gitea, Zammad) of the run that is
bound now (`bind`)."""
_TITLES_WIPE = _TITLES | _TITLES_EXTRA


# --------------------------------------------------------------------------- one run

WIPE_CLASSES = ("person", "company", "place", "unknown", "owner")
TOKEN_TEXT = {"person": "person", "company": "company", "place": "place", "unknown": "name", "owner": "owner"}
TOKEN_RE = re.compile(r"\[(?:(person|company|place|name)(?: \d+)?|owner)\]")
OWNER = "owner"
OWNER_TOKEN = "[owner]"
"""The one fixed token of the owner of the host (B-142): every mention of his display name, never a number."""
OWNER_RULE = "the owner's name"
OWNER_SHARED_RULE = "the owner's first name that another person carries"
LEARNED = "learned form"
LONE_LABEL = "word no list knows or login after its cue"
RULE_LABELS = {
    "_firma_candidates": "Firma word or Russian legal form",
    "_company_candidates": "legal form",
    "_lower_company_candidates": "legal form after lower-case words",
    "_label_candidates": "company label",
    "_label_value_candidates": "label",
    "_table_candidates": "table column",
    "_fixed_table_candidates": "fixed-width table column",
    "_header_candidates": "mail header",
    "_reply_candidates": "reply line",
    "_salutation_candidates": "salutation",
    "_signoff_candidates": "sign-off",
    "_speaker_candidates": "speaker label",
    "_address_candidates": "postal address",
    "_spaced_after_title_candidates": "title before spaced letters",
    "_title_candidates_cut": "title",
    "_particle_candidates_known": "particle",
    "_von_unknown_candidates": "known noun von unknown word",
    "_vocative_candidates": "vocative",
    "_greeted_name_candidates": "name after a greeting",
    "_asked_name_candidates": "name closing a question",
    "_initial_candidates_known": "initial",
    "_initials_candidates": "initials",
    "_cn_candidates": "calendar common name",
    "_byline_candidates": "by-line",
    "_subject_candidates": "subject or heading",
    "_run_candidates": "run of capitalised words",
    "_inverted_candidates": "Last, First",
    "_spaced_candidates": "spaced letters",
    "_identifier_run_candidates": "identifier",
    "_two_line_name_candidates": "names over two lines",
    "_syslog_candidates": "syslog line",
    "_inventory_candidates": "inventory or users list",
    "_hyphen_break_candidates": "hyphen at a line end",
    "_lone_line_candidates": "lone line before a company or role line",
    "_lone_first_name_candidates": "lone first name",
    "_spoken_name_candidates": "name before a person's verb or after a request to ask",
    "_heading_name_candidates": "unknown word in a heading",
    "_first_name_in_sentence_candidates": "first name next to a word of the sentence",
    "_person_context_candidates": "name by the words of a sentence about a person",
    "_spelled_mail_candidates": "mail address said in words",
    "_company_context_candidates": "company before IT",
    "_company_cue_candidates": "company after its cue",
    "_site_name_candidates": "place of a site or name of a hotel",
    "_internal_domain_candidates": "domain of an internal host name",
    "_login_candidates": "login or handle",
    "_host_name_candidates": "first name in a host name or account of a code host",
    "_login_shape_candidates": "login of a person",
    "_lower_company_word_candidates": "company in lower case",
    "_lower_name_candidates": "name in lower case",
    "_talk_candidates": "name in a talk",
    "_lone_candidates": LONE_LABEL,
    "_talk_sure_candidates": "title, speaker or spelled address in a talk",
    "_introduction_candidates": "introduction of a speaker",
    "_surname_cue_candidates": "surname after its cue",
    "_herr_frau_phrase_candidates": "words after Herr or Frau",
    "_addressed_word_candidates": "word in the place of an addressed person",
}
"""The rule of each span in words, for the reports: the private one lists every wiped value with it, the public one
counts per class how often each rule fired."""

_NOUN_RULES = frozenset((
    "_label_candidates", "_label_value_candidates", "_table_candidates", "_fixed_table_candidates",
    "_speaker_candidates", "_byline_candidates", "_subject_candidates", "_run_candidates", "_inverted_candidates",
    "_two_line_name_candidates", "_hyphen_break_candidates", "_lone_line_candidates",
))
"""The rules that read a name from its place or its capitals alone: a value of German nouns they find (`_noun_value`:
Kundenportal under Name:, Leitstand, Schichtführung around a comma, ## Schutzbedarf) is no name. A title, a
salutation, a sign-off, a mail header, a legal form, an initial, a login and a host name are stronger than the
shape of a word and are not judged."""
SPARED_NOUN = "german-noun"
SPARED_TECHNICAL = "technical-word"
SPARED_PLAIN = "plain-word"
SPARED_KEEP = "keep-list"
SPARED_REASONS = (SPARED_NOUN, SPARED_TECHNICAL, SPARED_PLAIN, SPARED_KEEP)
"""Why a candidate of a rule stayed as written, for the reports (`WipeState.spared`)."""
_SPEECH_RULES = frozenset(("_lower_company_word_candidates", "_lower_name_candidates", "_spoken_first_name_candidates",
                           "_talk_candidates", "_talk_sure_candidates"))
"""The rules of names a speech recognition wrote in lower case: never run on the prose of a code file, where a
lower-case word before `solutions` or `systems` is a command and its subcommand (the sweep of 2026-12-05: the name of
a command line tool was learned as a company from a docstring and replaced in 48 of 52 files of a code tree)."""
_TITLE_RULES = frozenset(("_title_candidates_cut", "_spaced_after_title_candidates", "_internal_domain_candidates",
                          "_talk_sure_candidates"))
_PLACE_RULES = frozenset(("_login_candidates", "_login_shape_candidates", "_host_name_candidates"))
_PLACE_OF_NAME_RULES = frozenset(("_herr_frau_phrase_candidates", "_addressed_word_candidates"))
"""The rules that read a name from its place alone, whose words are words of the language (Frau kalt wasser, thanks,
pebble): no everyday word is trimmed off their value (B-143)."""
_UNKNOWN_PART_MIN = 4


def _strong_name(rule: str, value: str) -> bool:
    """A value a rule reads from its place, not from its shape, which the filter of technical words (an acronym, a
    hyphen compound) does not override (C-18): a word after a title (Frau ZRBL) always; a login (ssh NAME-ops@host)
    and the account of a code host (github.com/NAME-dev) when one of its pieces of four letters or more is a word
    no list knows. A service login of known words (backup-agent, svc-backup, ec2-user) and a public organisation of
    the tech terms with a known suffix (opentelekomcloud-docs, argoproj-labs: R-3) stay; an unknown account stays a
    name with any suffix."""
    if rule in _TITLE_RULES:
        return True   # also the domain of an internal host name (fs01.QVX.local): its place names it, capitals or not
    if rule not in _PLACE_RULES:
        return False
    pieces = re.findall(r"[^\W\d_]+", value)
    return any(len(p) >= _UNKNOWN_PART_MIN and not _known_word(p) and not _dictionary_word(p)
               for p in pieces)


@dataclass(frozen=True)
class WipeSpan:
    """One candidate of a text: positions in the text, its class and the rule that found it."""

    start: int
    end: int
    cls: str
    rule: str


class WipeState:
    """What one import run knows beyond the register: the tokens it issued, the forms it learned, the words of its
    product labels and the keep list. One per engine; `bind` makes it the one the rules read."""

    def __init__(self, keep: tuple[str, ...] = (), trusted: bool = False, owner: str | None = None):
        self.trusted = trusted   # `awb import --trusted`: no guessed name is wiped, of any class
        self.entry = False       # the engine of the entry (DMZ 1): the host of a web address teaches no form
        self.code = False        # the text read now is the prose of a code file: the rules of speech in lower case
        # are off there (a comment is no transcript; `intake.code_prose` sets it around a code file)
        self.tokens: dict[tuple[str, str], str] = {}
        self.numbers: Counter = Counter()
        self.learned = _Learned()
        self.run_exempt: set[str] = set()
        self.span_cache: dict = {}   # candidate_spans, see there
        self.keep: tuple[str, ...] = tuple(keep)
        self.sources: dict[str, str] = {}   # learned word (case folded) -> the value it came from, private report
        self.spared: dict[tuple, tuple[str, str]] = {}
        """A candidate a rule found and a later check kept as written: (digest of the value, rule) -> (reason of
        SPARED_REASONS, rule in words). The value itself is not stored."""
        name = owner_name() if owner is None else owner
        self.owner: _Owner | None = _Owner(name) if name else None
        """The forms of the owner's display name (B-142): every mention becomes [owner]; None without a name."""


def bind(state: WipeState) -> None:
    """The rules read the product-label words of this run (`_known_word`)."""
    global _RUN_EXEMPT
    _RUN_EXEMPT = state.run_exempt


def _canon(value: str) -> str:
    return re.sub(r"\s+", " ", value).strip().casefold()


@functools.lru_cache(maxsize=4096)
def _distinct_words(canon: str) -> frozenset[str]:
    """The words of a company value that tell it from another company: four letters or more, no known word, no
    word of the dictionary lists, no legal form."""
    return frozenset(w for w in re.split(r"[\s'’.&/+-]+", canon)
                     if _letters(w) >= 4 and not _known_word(w) and not _dictionary_word(w))


_RU_ENDING_RE = re.compile(r"(?<=[а-яё]{3})(?:ого|ому|ыми|ым|ом|ем|ой|ей|[аеиоуыюяйь])$")


@functools.lru_cache(maxsize=4096)
def _person_words(canon: str) -> frozenset[str]:
    """The words of a person value that tell it from another person: four letters or more. A Russian word counts
    without its case, so Сергеем and Сергею are one person."""
    from awb.intake.wipe import proposed

    out = set()
    for w in re.split(r"[\s'’.-]+", canon):
        name = proposed._russian_first_names().get(w)
        if name is not None:
            out.add(name)
        elif _letters(w) >= 4:
            out.add(_RU_ENDING_RE.sub("", w))
    return frozenset(out)


def _same_word(w: str, words: frozenset[str]) -> bool:
    """A word of a person is in `words` as written or with or without a German genitive s (Qwendt, Qwendts)."""
    return w in words or w + "s" in words or (w.endswith("s") and w[:-1] in words)


def _first_word(canon: str) -> str:
    words = _person_words(canon.split()[0]) if canon.split() else frozenset()
    return next(iter(words)) if len(words) == 1 else ""


def same_person(canon: str, other: str) -> bool:
    """Two person values name one person (B-143): they share a word of four letters or more, in any letter case and
    with or without a German genitive s, and one holds every word of the other (Anna, Anna Zrbl; Zrbl, Zrbls) or
    the shared word is more than the first name both open with. Two persons who only share a first name (Anna Zrbl,
    Anna Brinkhove: a speaker label line before the turns of another speaker) are two."""
    mine, theirs = _person_words(canon), _person_words(other)
    shared = {w for w in mine if _same_word(w, theirs)}
    if not shared:
        return False
    if all(_same_word(w, theirs) for w in mine) or all(_same_word(w, mine) for w in theirs):
        return True
    first = _first_word(canon)
    return not (first and first == _first_word(other) and shared == {first})


def token_for_key(state: WipeState, key: tuple[str, str]) -> str:
    """The token of one value: one number per value and class in the run; a person value that is the same person as
    an earlier one (`same_person`) gets that person's number, and so does a word of no class that is a word of an
    earlier person (Qwendts beside Qwendt)."""
    tok = state.tokens.get(key)
    if tok is None and key[0] == OWNER:
        tok = state.tokens[key] = OWNER_TOKEN
    if tok is None:
        cls, canon = key
        if cls == "person" or (cls == "unknown" and len(canon.split()) == 1 and _letters(canon) >= 4):
            for (k_cls, k_canon), k_tok in state.tokens.items():
                if k_cls == "person" and (same_person(canon, k_canon) if cls == "person"
                                          else _same_word(canon, _person_words(k_canon))):
                    if cls == "person" and any(c == "person" and t == k_tok and " " in k and not same_person(canon, k)
                                               for (c, k), t in state.tokens.items()):
                        continue   # Anna alone holds the token of Anna Zrbl: Anna Brinkhove is another person
                    tok = k_tok
                    break
        if cls == "company":
            # one company, one token: the full name, the name without its legal form and the name in a heading share
            # the word no list knows (every token stays consistent across one import)
            words = _distinct_words(canon)
            for (k_cls, k_canon), k_tok in state.tokens.items():
                if words and k_cls == "company" and words & _distinct_words(k_canon):
                    tok = k_tok
                    break
        if tok is None:
            state.numbers[cls] += 1
            tok = "[%s %d]" % (TOKEN_TEXT.get(cls, "name"), state.numbers[cls])
        state.tokens[key] = tok
    return tok


def token_for(state: WipeState, span: Span, value: str) -> str:
    """The token of a candidate span or a learned form (whose code carries the key of its source)."""
    if span.code and span.code.startswith(("L:", "R:")):
        _, cls, canon = span.code.split(":", 2)
        return token_for_key(state, (cls, canon))
    return token_for_key(state, (span.cls, _canon(value)))


def _form_of_learned(state: WipeState, low: str) -> bool:
    """`low` shares its stem with a person or a company the run has learned (у NAMEа, with NAMEом): the rules of
    the case forms give it the token of that name."""
    if len(low) < 5:
        return False
    import os.path

    for w, (_, key) in state.learned.words.items():
        if w == low or key[0] == "unknown":
            continue
        same = len(os.path.commonprefix((w, low)))
        if same >= 4 and len(w) - same <= 3 and len(low) - same <= 3:
            return True
    return False


def _rest_place(text: str, x: int, y: int, found: list) -> bool:
    """The one word between the comma after a person and the end of the clause: `name_rest_spans` gives it the
    token of that person."""
    before = re.search(r"(?:(\[person \d+\])|\S)[ \t]*,[ \t]*$", text[max(0, x - 20):x])
    if not before or not re.match(r"[ \t]*(?:[,.;:!?]|$)", text[y:y + 3], re.M):
        return False
    if before.group(1):
        return True
    end = x - len(before.group(0)) + 1
    return any(c == "person" and b == end for _, a, b, c in found)


def candidate_spans(state: WipeState, text: str, known: list[Span]) -> list[Span]:
    """The candidate spans of `text` with their classes and rules (in `form`), without overlaps, keep phrases dropped,
    codes, tokens and product-label values never inside.
    The same text comes back many times in one import (detection, learning, sanitising, both final checks). The
    answer depends on the text, the known spans and what the run has learned so far (the version of its learned
    forms, its product-label words and its keep list), so it is remembered under those and handed out as copies."""
    if not text:
        return []
    key = (text, tuple((k.start, k.end, k.cls, k.code, k.form) for k in known), state.learned.version,
           len(state.run_exempt), state.keep, state.code)
    cache = state.span_cache
    hit = cache.get(key)
    if hit is None:
        if len(cache) >= _SPAN_CACHE_MAX:
            cache.clear()
        hit = cache[key] = tuple((s.start, s.end, s.cls, s.code, s.form) for s in _candidate_spans(state, text, known))
    return [Span(a, b, cls, code, form) for a, b, cls, code, form in hit]


_SPAN_CACHE_MAX = 256


def _candidate_spans(state: WipeState, text: str, known: list[Span]) -> list[Span]:
    bind(state)
    raw = text
    text = _blank_marks(text)
    extra = _token_spans(text) + [Span(m.start("v"), m.end("v"), "token") for m in _PRODUCT_LABEL_RE.finditer(text)
                                  if not _label_person(m.group("v"))]
    extra += _code_spans(text) + _tech_spans(text)   # code and vendor terms (KVM, Sapphire Rapids) give no candidates
    blocked = _Mask(len(text), known + _stop_spans(text) + extra)
    # the host rule reads inside a web address and a code span too (ask 2026-11-27-tcp-7c7b-3): only a registered form,
    # a structured value other than a host or web address and a token or code stay its ground
    blocked.inner = _Mask(len(text), [k for k in known if k.cls != "url"] + _token_spans(text))
    found: list[tuple[int, int, int, str]] = []
    for prio, rule in enumerate(PROPOSED_RULES):
        if state.code and rule.__name__ in _SPEECH_RULES:
            continue   # the usage text of a tool is no speech: `tool solutions build` named no company
        for a, b, cls in rule(text, blocked):
            pieces = [(a, b)]
            spaced = rule.__name__ == "_spaced_candidates"
            if cls == "unknown" and not spaced and re.search(r"[ \t]{3,}", text[a:b]):
                cut = []
                pos = a
                for m in re.finditer(r"[ \t]{3,}", text[a:b]):
                    cut.append((pos, a + m.start()))
                    pos = a + m.end()
                cut.append((pos, b))
                # columns of a pdftotext table: every piece keeps two words, else the gap is just wide spacing
                if all(len(_value_words(text, x, y)) >= 2 for x, y in cut):
                    pieces = cut
            for x, y in pieces:
                if spaced:
                    joined = " ".join(_spaced_words(text[x:y]))
                    if _run_rule_exempt(joined, 0, len(joined)):
                        continue
                    jw = joined.split()
                    cls2 = "person" if jw and jw[0].casefold() in _FIRST_NAMES else cls
                    found.append((prio, x, y, cls2))
                    continue
                if cls == "unknown" and rule.__name__ == "_lone_candidates":
                    word = text[x:y].casefold()
                    if state.learned._common(word) or (state.learned.key_of_word(text[x:y]) or ("unknown",))[0] != "unknown":
                        continue   # a word the run writes in lower case; a form of a person the run already knows
                    if _form_of_learned(state, word) or _rest_place(text, x, y, found):
                        continue   # a case form of a learned person; the rest of a name after its comma (B-142)
                    found.append((prio, x, y, cls))   # one word the rule has checked itself: no run to trim
                    continue
                if cls == "unknown":
                    if rule.__name__ == "_run_candidates" and _german_noun_run(text, x, y):
                        continue
                    if _run_rule_exempt(text, x, y):
                        continue
                    x, y, cls2 = _trim_run(text, x, y)
                    if x is None:
                        continue
                    found.append((prio, x, y, cls2))
                    continue
                found.append((prio, x, y, cls))
    kept: list[tuple[int, int, str, int]] = []
    labels = numbered_label_spans(text)
    for prio, a, b, cls in sorted(found):
        if not _plausible(text, a, b, cls, PROPOSED_RULES[prio].__name__):
            continue
        if any(a < lb and b > la for la, lb in labels):
            continue   # no rule wipes a numbered speaker label, a sign-off or a lone line above it included (F-IXBX)
        if a < b and all(b <= ka or a >= kb for ka, kb, _, _ in kept):
            kept.append((a, b, cls, prio))
    keep_keys = {keep_key(k) for k in state.keep}
    learned = state.learned.words
    out: list[Span] = []
    text = raw
    for a, b, cls, prio in sorted(kept):
        # a span that starts or ends on a blanked mark is trimmed to the words
        while a < b and not text[a].strip():
            a += 1
        while b > a and not text[b - 1].strip():
            b -= 1
        value = re.sub(r"\s+", " ", text[a:b]).strip()
        rule_name = PROPOSED_RULES[prio].__name__
        if not value:
            continue
        if cls != "company" and " " in value and not _strong_name(rule_name, value):
            trimmed = _trim_product_words(text, a, b)
            if trimmed is None:
                _spare(state, value, rule_name, SPARED_TECHNICAL)
                continue   # - Max EIPs: 20 is a quota, no speaker
            if trimmed != (a, b):
                a, b = trimmed
                value = re.sub(r"\s+", " ", text[a:b]).strip()
        if cls != "company" and rule_name not in _PLACE_OF_NAME_RULES:
            trimmed = talk.trim_everyday(text, a, b)
            if trimmed is None and rule_name not in _TITLE_RULES:
                _spare(state, value, rule_name, SPARED_PLAIN)
                continue   # Danke euch, Kein Problem: no word of it is a name
            if trimmed is not None and trimmed != (a, b):
                a, b = trimmed
                value = re.sub(r"\s+", " ", text[a:b]).strip()
                if cls == "unknown" and value.casefold() in _FIRST_NAMES:
                    cls = "person"   # Anna Urlaub: the first name alone is left
        if keep_key(value) in keep_keys:
            _spare(state, value, rule_name, SPARED_KEEP)
            continue
        if _platform_part(text, a, b):
            _spare(state, value, rule_name, SPARED_TECHNICAL)
            continue   # Open Telecom Cloud, T Cloud Publik: a part of a compound product name of the platform (B-143)
        if _technical_value(value) and not _strong_name(rule_name, value):
            _spare(state, value, rule_name, SPARED_TECHNICAL)
            continue   # VMs, IPs, ECSs, pre-shared-key and the words of the allowed terms: no name of any class
        if cls == "unknown" and _plain_value(value) and not (learned and value.casefold() in learned):
            _spare(state, value, rule_name, SPARED_PLAIN)
            continue   # Outcome, Worked, SCORECARD: a plain English word on its own is no name
        if (cls == "unknown" and value.isalpha() and value.casefold() in _NAME_WORDS and value[:1].isupper()
                and value.casefold() not in learned and _opening_position(text, a, b)):
            _spare(state, value, rule_name, SPARED_PLAIN)
            continue   # "Born on" as a table header: a plain word that is also a name, capitalised by its place
        if (state.code and cls in ("person", "unknown") and value.casefold() not in learned
                and _code_verb_opener(text, a, b)):
            _spare(state, value, rule_name, SPARED_PLAIN)
            continue   # "# Mark the provider as seen", "# Bill the run": a verb that opens a comment (ask 2026-12-10-8)
        if rule_name in _NOUN_RULES and _noun_value(value) and not (
                learned and any(w.casefold() in learned for w in re.findall(r"[^\W\d_]+", value))):
            _spare(state, value, rule_name, SPARED_NOUN)
            continue   # Kundenportal, Leitstand, Schichtführung: German nouns where a rule expects a name
        code = None
        if cls in ("person", "unknown") and learned and value.casefold() in learned:
            k_cls, k_canon = learned[value.casefold()][1]
            if k_cls == "person" and value.casefold() not in k_canon.split():
                cls, code = "person", "R:person:%s" % k_canon   # a surname learned with the person of its sentence
        if cls == "unknown" and learned:
            classes = {learned[w.casefold()][1][0] for w in value.split() if w.casefold() in learned}
            if "person" in classes:
                cls = "person"
            elif "company" in classes:
                cls = "company"
        if cls == "unknown":
            ws = value.split()
            if 2 <= len(ws) <= 3 and ws[0].casefold().strip(".") in _FIRST_NAMES and all(_name_shaped(w) for w in ws):
                cls = "person"
            elif 2 <= len(ws) <= 3 and any(w.casefold().endswith(("ович", "евич", "овна", "евна", "ична", "инична")) for w in ws):
                cls = "person"
            elif len(ws) >= 2 and ws[-1].casefold() in _GENERIC_COMPANY_WORDS | {"systemhaus", "software", "solutions"}:
                cls = "company"
            elif len(ws) >= 2 and ws[0].casefold() in _ORG_OPENERS:
                cls = "company"
        out.append(Span(a, b, cls, code, RULE_LABELS.get(PROPOSED_RULES[prio].__name__, "candidate")))
    return owner_spans(state, text, known, surname_cue_links(text, _person_forms(text, out)))


def _person_forms(text: str, spans: list[Span]) -> list[Span]:
    """A word of no class that is a word of a person span of the same text, in another letter case or with or without
    a German genitive s (Qwendts Plan beside Herr Qwendt), is that person (B-143)."""
    words: set[str] = set()
    for s in spans:
        if s.cls == "person" and not s.code:
            words |= _person_words(_canon(text[s.start:s.end]))
    if not words:
        return spans
    frozen = frozenset(words)
    out = []
    for s in spans:
        value = _canon(text[s.start:s.end])
        if s.cls == "unknown" and " " not in value and _letters(value) >= 4 and _same_word(value, frozen):
            s = Span(s.start, s.end, "person", s.code, s.form)
        out.append(s)
    return out


_OBJECT_WORDS = frozenset(("the", "a", "an", "all", "any", "each", "every", "this", "that", "these", "those", "its",
                           "their", "our", "it", "them", "both", "no", "one", "two", "three", "four", "five", "six",
                           "seven", "eight", "nine", "ten"))
"""The words after a verb that opens a comment (Mark the, Bill every, Max two): an object, never a person's verb."""


def _code_verb_opener(text: str, a: int, b: int) -> bool:
    """In the prose of a code file: a single capitalised word of the dictionary lists (a word of the public corpus or
    of the plain word lists, also when it is a first name: Mark, Bill, Max) that opens a comment, a line or a sentence
    and is followed by an object word: a verb of the code's prose, judged like any other word of code prose, not a
    person. "Sven may change this" and "Mark wrote it" keep their candidate (ask 2026-12-10-8)."""
    value = text[a:b]
    if not (value.isalpha() and value[:1].isupper() and not value.isupper()):
        return False
    low = value.casefold()
    if not (low in _CORPUS or low in _NAME_WORDS or _dictionary_word(value)):
        return False
    nxt = re.match(r"[ \t]+([a-z]+)\b", text[b:b + 40])
    return bool(nxt) and nxt.group(1) in _OBJECT_WORDS and _opening_position(text, a, b)


def _spare(state: WipeState, value: str, rule_name: str, reason: str) -> None:
    """Remember that a check kept a candidate as written: once per value and rule, without the value."""
    digest = hashlib.blake2b(value.casefold().encode("utf-8"), digest_size=8).hexdigest()
    state.spared.setdefault((digest, rule_name), (reason, RULE_LABELS.get(rule_name, "candidate")))


# --------------------------------------------------------------------------- the owner (B-142)

def owner_name() -> str:
    """The owner's display name (`owner_name` of the host file, else AWB_OWNER_NAME; awb/doctrace.py); "" without
    one: then nothing changes."""
    from awb import doctrace

    return doctrace.owner_name_set()


_OWNER_WORD_RE = re.compile(r"[^\W\d_]+(?:['’-][^\W\d_]+)*")
_OWNER_GAP_RE = re.compile(r"[ \t]+(?:[^\W\d_]+[ \t]+){0,2}|[ \t]*,[ \t]*")
"""What stands between two words of the owner's name written together: blanks (First Last, Last First), a particle
or two (First van Last) or a comma (Last, First)."""
_OWNER_SHORT_ENDINGS = ("s", "'s", "’s")
_OWNER_LEAD_RE = re.compile(r"(?<![^\W_])([^\W\d_]+)[ \t]+$")
_OWNER_TITLE_RE = re.compile(r"([^\s]+)[ \t]+$")
_OWNER_NEXT_RE = re.compile(r"[ \t]+([^\W\d_][\w'’-]*)")


class _Owner:
    """The forms of the owner's display name: every word of it alone, with the endings, the umlaut spellings and the
    Russian cases the learned forms of a person know, in any letter case; a word of a list (Klein, Max) only
    capitalised and, at the start of a sentence or a line, only next to another word of his name or after a title.
    His first name alone is his only while no other person of the text carries it (`find`)."""

    def __init__(self, name: str):
        from awb import register

        skip = _TITLE_WORDS | _TITLES_WIPE | _PARTICLE_WORDS
        words = [w for w in _OWNER_WORD_RE.findall(name) if _letters(w) >= 2 and w.casefold() not in skip]
        self.lows = frozenset(w.casefold() for w in words)
        self.particles = frozenset(w.casefold() for w in _OWNER_WORD_RE.findall(name)
                                   if w.casefold() in _PARTICLE_WORDS)
        self.first = words[0].casefold() if words else ""
        self.guarded: dict[str, bool] = {}
        self.res: list[tuple[re.Pattern, str]] = []
        for w in words:
            low = w.casefold()
            if low in self.guarded:
                continue
            self.guarded[low] = _known_word(w) or _dictionary_word(w) or low in _NAME_WORDS
            forms = {w} | register._variants(w)
            endings = _LATIN_ENDINGS if _letters(w) >= 5 else _OWNER_SHORT_ENDINGS
            if not _CYRILLIC_RE.match(w):
                forms |= {w + e for e in endings}
            alt = "|".join(re.escape(f) for f in sorted(forms, key=len, reverse=True))
            self.res.append((re.compile(_WORD_BEFORE + "(?:%s)" % alt + _WORD_AFTER, re.IGNORECASE), low))

    def _words(self, text: str, free) -> list[tuple[int, int, str]]:
        out = []
        for rx, low in self.res:
            for m in rx.finditer(text):
                a, b = m.span()
                matched = m.group(0)
                if matched.casefold() != low and _dictionary_word(matched):
                    continue   # an ending that makes a word of the lists is that word
                if self.guarded[low] and not matched[:1].isupper():
                    continue   # klein the adjective stays, Klein the surname goes
                if free(a, b):
                    out.append((a, b, low))
        out.sort()
        kept: list[tuple[int, int, str]] = []
        for w in out:
            if not kept or w[0] >= kept[-1][1]:
                kept.append(w)
        return kept

    def shared_first(self, text: str, others: list[Span]) -> bool:
        """Another person of `text` carries the owner's first name: a name span of the register or of a rule that
        holds it next to a word that is not his or the first name before a capitalised word in the shape of a name
        that is not his and no word of a list."""
        if not self.first or len(self.lows) < 2:
            return False
        for s in others:
            words = {w.casefold() for w in _OWNER_WORD_RE.findall(text[s.start:s.end])}
            if self.first in words and any(w not in self.lows and not _generic_word(w) and _letters(w) >= 2
                                           for w in words):
                return True
        for rx, low in self.res:
            if low != self.first:
                continue
            for m in rx.finditer(text):
                nxt = _OWNER_NEXT_RE.match(text, m.end())
                if not nxt:
                    continue
                w = nxt.group(1)
                if (w[:1].isupper() and not w.isupper() and w.casefold() not in self.lows and _name_shaped(w)
                        and not _generic_word(w) and not _known_word(w)):
                    return True
        return False

    def find(self, text: str, free, others: list[Span]) -> list[Span]:
        """The spans of the owner in `text` that `free` allows: the words of his name next to each other as one
        span, a word of a list where it stands as a name, the first name alone unless another person carries it."""
        groups: list[list[tuple[int, int, str]]] = []
        for w in self._words(text, free):
            gap = text[groups[-1][-1][1]:w[0]] if groups else ""
            if (groups and w[2] not in {x[2] for x in groups[-1]} and _OWNER_GAP_RE.fullmatch(gap)
                    and all(p.casefold() in _PARTICLE_WORDS for p in _OWNER_WORD_RE.findall(gap))):
                groups[-1].append(w)
            else:
                groups.append([w])
        shared = None
        out: list[Span] = []
        for g in groups:
            a, b, low = g[0][0], g[-1][1], g[0][2]
            while self.particles:
                lead = _OWNER_LEAD_RE.search(text[max(0, a - 30):a])
                if not lead or lead.group(1).casefold() not in self.particles:
                    break
                a -= len(lead.group(0))   # Herr van Dijk: the particle of his name goes with it
            if len(g) == 1:
                title = _OWNER_TITLE_RE.search(text[max(0, a - 40):a])
                titled = bool(title) and title.group(1).casefold().strip(".,:;") in _TITLE_WORDS | _TITLES_WIPE
                if self.guarded[low] and _opening_position(text, a, b) and not titled and low not in _FIRST_NAMES:
                    continue   # Klein at the start of a sentence is the word
                if low in _QUANTITY_FIRSTS and _quantity_abbreviation(text, a, b):
                    continue   # Max size: a maximum
                if low == self.first and len(self.lows) >= 2:
                    if shared is None:
                        shared = self.shared_first(text, others)
                    if shared:
                        # a second person of the text has his first name: the first name alone is a numbered person
                        out.append(Span(a, b, "person", None, OWNER_SHARED_RULE))
                        continue
            out.append(Span(a, b, OWNER, None, OWNER_RULE))
        return out


def owner_spans(state: WipeState, text: str, known: list[Span], spans: list[Span]) -> list[Span]:
    """`spans` (the candidates of `text`) with the owner's spans in: every mention of the owner's name that no
    registered form, piece of structured data, token or company or place candidate covers, a phrase of the keep list
    aside. A person or name candidate that holds a mention gives it up and keeps its other name words (Herr
    [owner], [owner] und [person 1])."""
    owner = state.owner
    if owner is None or not text:
        return spans
    ground = known + _token_spans(text) + [s for s in spans if s.cls in ("company", "place")]
    keep_keys = {keep_key(k) for k in state.keep} if state.keep else set()

    def free(a: int, b: int) -> bool:
        return not any(a < s.end and s.start < b for s in ground)

    others = [s for s in known if s.cls == "name"] + [s for s in spans if s.cls in ("person", "unknown")]
    found = [s for s in owner.find(text, free, others) if keep_key(text[s.start:s.end]) not in keep_keys]
    # his first name inside the span of the other person who carries it stays a piece of that span
    found = [s for s in found if s.cls == OWNER or not any(s.start < x.end and x.start < s.end for x in spans)]
    if not found:
        return spans
    out = list(found)
    found = [s for s in found if s.cls == OWNER]
    for s in spans:
        hits = sorted((o for o in found if o.start < s.end and s.start < o.end), key=lambda o: o.start)
        if not hits:
            out.append(s)
            continue
        pieces, pos = [], s.start
        for o in hits:
            if o.start > pos:
                pieces.append((pos, o.start))
            pos = max(pos, o.end)
        if pos < s.end:
            pieces.append((pos, s.end))
        for x, y in pieces:
            words = [(x + m.start(), x + m.end()) for m in _OWNER_WORD_RE.finditer(text[x:y])
                     if _letters(m.group(0)) >= 2 and not _generic_word(m.group(0))
                     and m.group(0).casefold().strip(".") not in _TITLES_WIPE]
            if words:
                out.append(Span(words[0][0], words[-1][1], s.cls, s.code, s.form))
    return sorted(out, key=lambda s: (s.start, s.end))


REST_RULE = "rest of a name after a comma"
_REST_RE = re.compile(r"[ \t]*,[ \t]*(?P<v>[^\W\d_][\w'’-]*)(?=[ \t]*(?:[,.;:!?]|$))", re.M)
_PERSON_TOKEN_RE = re.compile(r"\[person \d+\]")


def name_rest_spans(state: WipeState, text: str, found: list[Span], taken: list[Span]) -> list[Span]:
    """The rest of a name a speech to text cut in two (B-142, dev ask 2026-12-14-tcp-bqxi-2): a person (a candidate,
    a learned form or a [person N] token of the run already in the text) followed by a comma and one capitalised word
    in no word list, then a comma, a full stop or the end of the clause (mit [person 4], Xxxxxx, dass). The word is
    the same person and gets its token. A word of a list (Kunde, Terraform), a first name of the list and a word
    that another span covers stay as they are."""
    anchors: list[tuple[int, str]] = []
    for s in found:
        if s.cls != "person":
            continue
        if s.code and s.code.startswith(("L:", "R:")):
            cls, canon = s.code.split(":", 2)[1:]
            if cls != "person":
                continue
        else:
            canon = _canon(text[s.start:s.end])
        anchors.append((s.end, canon))
    if state.tokens and "[person " in text:
        back: dict[str, str] = {}
        for (cls, canon), tok in state.tokens.items():
            if cls == "person":
                back.setdefault(tok, canon)
        anchors += [(m.end(), back[m.group(0)]) for m in _PERSON_TOKEN_RE.finditer(text) if m.group(0) in back]
    out: list[Span] = []
    lows = None
    for end, canon in sorted(anchors):
        m = _REST_RE.match(text, end)
        if not m:
            continue
        a, b = m.span("v")
        if any(a < s.end and s.start < b for s in taken) or any(a < s.end and s.start < b for s in out):
            continue
        if lows is None:
            lows = _text_lows(text)
        if _unlisted_word(m.group("v"), lows):
            out.append(Span(a, b, "person", "R:person:%s" % canon, REST_RULE))
    return out


def wipe_spans(state: WipeState, text: str, names: list[Span], structured: list[Span]) -> list[Span]:
    """The candidates of `text` and the learned forms of the run that stand in it, none over a registered form or a
    piece of structured data."""
    # the owner vouches for the files (--trusted): no guessed name, so the rules do not even run; register forms and
    # structured data stay
    if state.trusted:
        # his own name is no guess; his first name that another person carries is and stays
        spans = [s for s in owner_spans(state, text, names + structured, []) if s.cls == OWNER]
    else:
        spans = candidate_spans(state, text, names + structured)
    taken_spans = names + structured + spans

    def taken(a: int, b: int) -> bool:
        return any(a < s.end and s.start < b for s in taken_spans)

    learned = state.learned.find(text, taken, keep=state.keep)
    if state.code:
        # in the prose of a code file a learned form counts only capitalised as a name is written: a word in lower
        # case there is a word of the code (a column, a host, a module, a user of a service), never the name the run
        # learned in a document (tcp-7c7b 2026-12-09: a column name, a portal id and a service user became tokens)
        learned = [s for s in learned if text[s.start:s.start + 1].isupper()]
    found = spans + learned
    if state.trusted:
        return found
    return found + name_rest_spans(state, text, found, taken_spans + learned)


def _person_like_run(value: str) -> bool:
    words = [w for w in value.split() if w.casefold() not in _PARTICLE_WORDS]
    if not 2 <= len(words) <= 3 or not all(_name_shaped(w) for w in words):
        return False
    if any(w.isupper() and len(w) <= 3 or codes.is_code(w) or w.casefold() in _CODE_KIND_WORDS for w in words):
        return False   # CUST FILEID: codes and their kinds are no person; XQARV POMBLET in capitals is
    if words[0].casefold().strip(".") in _FIRST_NAMES and not words[0].isupper():
        return True
    return all(not _known_word(w, suffix=False) and not _generic_word(w) for w in words)


_WEAK_RULES = frozenset(("label", "Last, First", "speaker label", "lone line before a company or role line"))
"""The rules that read a value by its place alone (after a label, before a comma, before a colon, on a line of its
own): a known word they find is no name, so it teaches no learned form (B-117)."""


def _weak_seed(span: Span, value: str) -> bool:
    """A value of a weak rule of one word, or of known words only (Lizenzen, Bestimmungen): its known words are
    not learned. A value with a first name or an unknown word next to a known one (Thomas Lang) is a name."""
    if span.form not in _WEAK_RULES:
        return False
    words = [w for w in re.split(r"[\s,]+", value) if w]
    return len(words) == 1 or all(_known_word(w) and w.casefold() not in _FIRST_NAMES for w in words)


def _learn(state: WipeState, cls: str, value: str, key: tuple[str, str], unknown_only: bool = False,
           weak: bool = False, strong: bool = False) -> None:
    before = set(state.learned.words)
    state.learned.learn(cls, value, key, unknown_only=unknown_only, weak=weak, strong=strong)
    for w in set(state.learned.words) - before:
        state.sources[w] = value


_PERSON_VALUE_RE = re.compile(r"(?<![\w-])(?:(?P<t>Herr|Herrn|Frau|Mr|Mrs|Ms|Dr|Prof)\.?|(?P<f>[A-ZÄÖÜ][a-zäöüß]{2,}))"
                              r"[ \t]+(?P<l>[A-ZÄÖÜ][\w'’-]{2,})")


def _label_person(value: str) -> bool:
    """The value of a product label that names a person (Firewall: FIRST LAST, Monitoring: Herr LAST): a title or
    a first name of the list, then a capitalised word that no list knows. Such a value is a name candidate like
    any other text and its words never become terms of the run (security review 2026-12-22, P1)."""
    from awb.intake.wipe.lexicon import _FIRST_NAMES, _dictionary_word, _known_word

    for m in _PERSON_VALUE_RE.finditer(value):
        last = m.group("l")
        if _known_word(last) or _dictionary_word(last.casefold()):
            continue
        first = m.group("f")
        if m.group("t") or (first.casefold() in _FIRST_NAMES and not _dictionary_word(first.casefold())):
            return True
    return False


def learn(state: WipeState, text: str, names: list[Span], structured: list[Span]) -> list[Span]:
    """Detection of one text (normalised): the words of its product labels become terms of the run, the values of
    its person and company candidates, its person-like runs, the parts of person-like mail local parts and the
    labels of its mail and URL hosts become learned forms. Returns the candidate spans."""
    bind(state)
    state.learned.texts.append(text)
    if state.trusted:
        # `awb import --trusted` (and the clean copies of `awb clean`): no guessed name, so nothing is learned from
        # a guess either; a learned form would wipe that guess wherever it stands again
        return []
    for m in _PRODUCT_LABEL_RE.finditer(text):
        if _label_person(m.group("v")):
            continue   # Firewall: FIRST LAST: the value is a person, never a term of the run
        state.run_exempt.update(w.casefold() for w in re.findall(r"[^\W\d_][\w'’-]{2,}", m.group("v"))
                                if not codes.is_code(w))
    spans = [s for s in candidate_spans(state, text, names + structured) if s.cls != OWNER]
    for s in sorted(spans, key=lambda s: s.form == LONE_LABEL):   # the lone words last: they yield to a learned name
        value = text[s.start:s.end]
        if _SPACED_RE.fullmatch(value):
            value = " ".join(_spaced_words(value))   # a letter spaced stretch teaches its joined words
            if _COMPANY_RE.search(value):
                _learn(state, "company", value, ("company", _canon(value)))
                continue
            if s.cls == "unknown" and 2 <= len(value.split()) <= 3 and all(_name_shaped(w) for w in value.split()):
                _learn(state, "unknown", value, ("unknown", _canon(value)))
                continue
        if s.cls in ("person", "company"):
            key = (s.cls, _canon(value))
            if s.code and s.code.startswith("R:person:"):
                key = ("person", s.code.split(":", 2)[2])   # a surname after its cue: the person of its sentence
            _learn(state, s.cls, value, key, weak=_weak_seed(s, value))
            if s.cls == "company":
                state.learned.learn_short(value, ("company", _canon(value)), text[s.end:s.end + 40])
        elif s.cls == "unknown" and s.form == LONE_LABEL and not re.search(r"\s", value):
            # a lone word no list knows: learned like a strong form, so it goes in capitals and inside a host, zone
            # or rule name too (CL-NAME-PROD, fw-name-01)
            if not _form_of_learned(state, value.casefold()):
                _learn(state, "unknown", value, ("unknown", _canon(value)), unknown_only=True, strong=True)
        elif s.cls == "unknown" and _person_like_run(value):
            # a run that looks like a person (a first name first, or unknown words only): its words are learned
            # with the run's token, so the surname of a full name is wiped where it stands alone later
            _learn(state, "unknown", value, ("unknown", _canon(value)), unknown_only=True)
    # the person-like local parts of mail addresses name the people of a mail chain
    for a, b in _mail_candidates(text, _Mask(len(text), names)):
        local = text[a:b]
        _learn(state, "person", " ".join(p for p in re.split(r"[._-]", local) if p), ("person", _canon(local)))
    # the distinctive label of a mail host names the company behind it; the other labels of a mail or URL host
    for s in structured:
        if state.entry and s.cls in ("url", "ip"):
            continue
        value = text[s.start:s.end]
        # a mail address, a URL with a scheme or a bare host of three labels or more names a host; a bare
        # "intake.run" of two labels may be code or a file and teaches nothing
        bare_labels = len([l for l in re.sub(r"^[a-z]+://", "", value, flags=re.I).split("/")[0].split("@")[-1]
                           .strip(".").split(".") if l])
        if s.cls == "mail" or (s.cls == "url" and (re.match(r"(?i)[a-z]+://|www\.", value) or bare_labels >= 3)):
            label = _domain_label(value) if s.cls == "mail" and not _generic_local(value) else None
            if label:
                _learn(state, "company", label, ("company", label.casefold()))
            for other in _host_labels(value):
                _learn(state, "unknown", other, ("unknown", other))
    for dc in _DC_RE.finditer(text):
        host = ".".join(x.strip() for x in re.findall(r"(?i)DC=([^,\n]+)", dc.group(0)))
        label = _domain_label("x@" + host) if host.count(".") >= 1 else None
        if label:
            _learn(state, "company", label, ("company", label.casefold()))
    return spans


_CODE_MERGE_RE = re.compile(r"(?<![\w-])(" + codes.CUST + r")[ \t]+\[company(?: \d+)?\]")


_TWICE_RE = re.compile(r"(\[(?:person|company|place|name) \d+\]|\[owner\])(?:[ \t]+\1)+")
"""One token written twice in a row with only blanks between: the two words of one value, each replaced on its own."""


def merge_customer_code(text: str) -> str:
    """A [company] token right after the customer code is a longer form of the customer: one code. A [name] after
    the code is not merged ("CUST-Q7M4 Technische Zielarchitektur" keeps its heading). One token twice in a row is
    one value ([company 1] [company 1] for a name of two words): written once."""
    return _CODE_MERGE_RE.sub(r"\1", _TWICE_RE.sub(r"\1", text))


def learned_skeletons(state: WipeState) -> set[str]:
    """The learned forms for the second check: the letters of every learned word of five letters or more."""
    return state.learned.skeletons()


# --------------------------------------------------------------------------- the interface of the intake

def collect(text: str, known: list[Span], state: WipeState | None = None) -> list[WipeSpan]:
    """The candidates of `text` (positions in `text`) that `known` does not cover, with their class and rule. With
    a `state` its learned forms are found too and the keep list of the state applies."""
    if not text:
        return []
    state = state if state is not None else WipeState()
    names = [s for s in known if s.cls == "name"]
    structured = [s for s in known if s.cls != "name"]
    spans = wipe_spans(state, text, names, structured)
    return sorted((WipeSpan(s.start, s.end, s.cls, s.form or LEARNED) for s in spans), key=lambda w: (w.start, w.end))


def wipe_values(text: str, known: list[Span], keep=()) -> list[str]:
    """The values of `collect`, ordered by position, without duplicates (case aside)."""
    out: list[str] = []
    seen: set[str] = set()
    for w in collect(text, known, WipeState(tuple(keep))):
        value = re.sub(r"\s+", " ", text[w.start:w.end]).strip()
        if value and value.casefold() not in seen:
            seen.add(value.casefold())
            out.append(value)
    return out


def keep_key(phrase: str) -> str:
    """The form under which a phrase and a candidate are compared: normalised, whitespace runs as one space,
    case folded."""
    return " ".join(normalize.normalize(phrase).text.split()).casefold()
