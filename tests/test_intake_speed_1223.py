"""The speed parts of the wipe rules (dev ask of 2026-12-10): a list of words is tried only where one of them can
start, the label rule never reads the line before a label, and a cache of short texts never pushes out a long one.
Every part gives exactly what the plain pattern, the search over the line and the function without a cache give.

Every name is an invented fixture name (tests/fixtures.py).
"""
from __future__ import annotations

import json
import random
import re
import sys
import time

import pytest

from awb import patterns
from awb.intake.wipe import basic, lexicon, proposed
from tests import fixtures as fx

LABELS = sorted(proposed._PERSON_LABELS + proposed._COMPANY_LABELS + proposed._PLACE_LABELS, key=len, reverse=True)
PLAIN_TECH = re.compile(r"(?<![\w-])(?:%s)(?![\w-])" % "|".join(
    re.escape(t).replace(r"\ ", "[ \\t-]") for t in lexicon._TECH_MARKED), re.I)
PLAIN_LABEL = re.compile(
    r"(?im)(?<![A-Za-zÀ-ÿА-Яа-я-])_*(?P<label>%s)_*[\"']?[ \t]*[:=][ \t]*(?P<q>[\"']?)(?P<v>[^\n|\"]{1,160})"
    % "|".join(re.escape(x) for x in LABELS))
"""The two patterns as `re` alone reads them."""


class _Open:
    def hit(self, a, b):
        return False


def _found(rx, text):
    return [(m.span(), m.groupdict()) for m in rx.finditer(text)]


def _same(text: str) -> int:
    tech, label = _found(PLAIN_TECH, text), _found(PLAIN_LABEL, text)
    assert _found(lexicon._TECH_RE, text) == tech, text
    assert _found(proposed._LABEL_VALUE_RE, text) == label, text
    for plain, fast in ((PLAIN_TECH, lexicon._TECH_RE), (PLAIN_LABEL, proposed._LABEL_VALUE_RE)):
        x, y = plain.search(text, 1), fast.search(text, 1)
        assert (x and x.span()) == (y and y.span()), text
    return len(tech) + len(label)


# --------------------------------------------------------------------------- the word lists


def test_every_term_and_every_label_is_found_as_the_plain_pattern_finds_it():
    for t in lexicon._TECH_MARKED:
        assert _same("x %s, %s-y (%s)\n%s" % (t, t, t.upper(), t.replace(" ", "\t"))), t
    for x in LABELS:
        assert _same("%s: a b\n__%s__ = 'c'\nmy%s: d | \"%s\":\"e\"" % (x, x.upper(), x, x)), x


def test_a_random_mix_of_terms_labels_and_signs_gives_the_matches_of_the_plain_patterns():
    rnd = random.Random(1223)
    words = lexicon._TECH_MARKED + LABELS * 3
    signs = ["x", "-", "_", "__", "=", ":", '"', "'", "|", "\n", " ", "\t", "a-", "é", "я", "9", ".",
             fx.SECOND_PERSON, fx.CYRILLIC_PERSON]
    hits = 0
    for _ in range(1500):
        text = "".join(rnd.choice((rnd.choice(words), rnd.choice(signs))) + rnd.choice(
            ("", " ", ": ", "=", "_: ", "-")) for _ in range(20))
        hits += _same(text) + _same(text.upper())
    assert hits > 5000, "the mix holds matches"


def test_a_letter_that_only_the_folding_of_re_joins_to_a_term_is_no_gap():
    # the long s, the dotless i, the dotted I and the Kelvin sign: re.I reads them as s, i, i and k
    swaps = {"s": "\u017f", "i": "\u0131", "I": "\u0130", "k": "\u212a", "K": "\u212a", "S": "\u017f"}
    hits = 0
    for w in lexicon._TECH_MARKED + LABELS:
        for a, b in swaps.items():
            if a in w:
                hits += _same("x %s: y" % w.replace(a, b))
    assert hits > 100


def test_every_first_character_reaches_its_own_words_or_the_whole_list():
    every = "".join(chr(i) for i in range(sys.maxunicode + 1) if not 0xD800 <= i < 0xE000)
    for rx in (lexicon._TECH_RE, proposed._LABEL_VALUE_RE):
        assert rx._sub
        for key in rx._sub:
            for c in re.findall(re.escape(key), every, re.I):
                assert c.lower() not in rx._sub or c.lower() == key, (key, hex(ord(c)))


def test_the_first_word_of_the_list_wins_and_an_empty_list_finds_nothing():
    both = lexicon.WordAlternation(["ab", "abc", "b"], r"(?<!\w)", "", "(%s)", "")
    assert [m.group(1) for m in both.finditer("abc b xab")] == ["ab", "b"]
    none = lexicon.WordAlternation([], "", "", "(?:%s)", "")
    assert none.search("abc") is None and list(none.finditer("abc")) == []


# --------------------------------------------------------------------------- the label rule


def test_the_look_back_of_the_label_rule_is_the_search_over_the_line():
    rnd = random.Random(1224)
    for _ in range(20000):
        text = "".join(rnd.choice(" \t\n\r_-9aÄя:\"\u00a0") for _ in range(rnd.randint(0, 12)))
        i = rnd.randint(0, len(text))
        line = text[text.rfind("\n", 0, i) + 1:i]
        assert proposed._after_word(text, i) == (re.search(r"[^\W\d_][ \t]+$", line) is not None), (text, i)


def _minified(rows: int) -> str:
    rnd = random.Random(2)
    return json.dumps({"r": [{"id": "%032x" % rnd.getrandbits(128), "name": "app-%d" % i,
                              "desc": "server of the platform"} for i in range(rows)]}, separators=(",", ":"))


def test_a_name_after_a_label_on_a_long_minified_line_is_found():
    text = _minified(300)[:-2] + ',{"ansprechpartner":"%s"}]}' % fx.SECOND_PERSON
    assert "\n" not in text and len(text) > 20_000
    found = {text[a:b] for a, b, _ in proposed._label_value_candidates(text, _Open())}
    assert fx.SECOND_PERSON in found


@pytest.mark.wallclock
def test_the_label_rule_and_the_term_list_read_a_minified_line_of_200_kb_in_seconds():
    text = _minified(2200)
    assert 190_000 < len(text) < 220_000
    started = time.monotonic()
    proposed._label_value_candidates(text, _Open())
    assert list(lexicon._TECH_RE.finditer(text)) == []
    took = time.monotonic() - started
    assert took < 3, "the label rule and the term list took %.1f s" % took


# --------------------------------------------------------------------------- the cache of texts


def test_short_texts_never_push_a_long_one_out_of_the_cache():
    calls = []

    @patterns.text_cache(small=2, large=2, cut=10)
    def size(text):
        calls.append(text)
        return len(text)
    whole = "x" * 11
    assert size(whole) == 11
    for i in range(50):
        assert size("s%d" % i) == len("s%d" % i)
    assert size(whole) == 11 and calls.count(whole) == 1
    assert size("s0") == 2 and calls.count("s0") == 2, "the short texts have a bound of their own"
    size.cache_clear()
    assert size(whole) == 11 and calls.count(whole) == 2


def test_the_scans_of_a_text_keep_the_whole_text_beside_its_pieces(monkeypatch):
    scans = (patterns._find_structured_cached, basic._stop_ranges, basic._runs_cached, lexicon._code_ranges,
             lexicon._tech_ranges, lexicon._platform_ranges, lexicon._german_text)
    whole = "The gateway of %s runs KVM.\n" % fx.SECOND_PERSON * 100
    first = [scan(whole) for scan in scans]
    for i in range(400):
        for scan in scans:
            scan("piece %d" % i)
    for scan, before in zip(scans, first):
        assert scan(whole) is before, scan.__name__
