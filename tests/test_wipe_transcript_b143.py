"""B-143 (ask 2026-12-17-tcp-bqxi-1): what the wipe left and what it took in a mixed English and German meeting
transcript of a speech to text, rebuilt with the invented names of tests/fixtures.py. Every class has two cases that
change and two that must stay as they are.

1) Names left: a surname after its cue (a), a company after its cue (b), a first name heard as an ordinary English
   word where a person is spoken to, three places or more (c), the words after Herr or Frau that a speech to text made
   of a surname (d).
"""
from __future__ import annotations

import re

import pytest

from awb import register
from awb.intake.engine import _Engine
from awb.intake.wipe import runstate as rs
from tests import fixtures as fx

N = {"J": fx.MEETING_FIRSTS[0], "A": fx.MEETING_FIRSTS[1], "AL": fx.MEETING_LASTS[1], "U": fx.UNLISTED_FIRSTS[0],
     "R": fx.HEARD_REST, "RU": fx.CYRILLIC_PERSON.split()[1], "OX": fx.MEETING_BRANDS[0], "PZ": fx.MEETING_BRANDS[1],
     "TD": fx.MEETING_BRANDS[2], "GB": fx.MEETING_BRANDS[3], "W": fx.HEARD_WORD_FIRST,
     "S1": fx.HEARD_SURNAME_PHRASES[0], "S2": fx.HEARD_SURNAME_PHRASES[1], "CUST": fx.CUSTOMER_FORMS[1]}
TALK_DE = ("Besprechung zur Migration. Wir haben die Server und das Netz besprochen und dann die Kosten, das Backup "
           "läuft und die Firewall ist noch nicht fertig.\n")
TALK_EN = ("Migration meeting, transcript of the recording. We talked about the servers and the network and then about "
           "the cost, the backup runs and the firewall is not done yet.\n")


def _clean(text: str, entries=None) -> str:
    engine = _Engine(entries or [])
    engine.detect("1 detect", text)
    return engine.sanitize(text, "1")[0]


def _gone(copy: str, *values: str) -> None:
    for i, v in enumerate(values):
        assert not re.search(r"(?<![^\W_])%s(?![^\W_])" % re.escape(v), copy, re.IGNORECASE), "value %d left" % i


def _rules(text: str) -> set[str]:
    return {w.rule for w in rs.collect(text, [])}


# --------------------------------------------------------------------------- 1a) a surname after its cue


@pytest.mark.parametrize("line", [
    "SPEAKER 2: Hello, I am {U}, my last name is {R}, I run the network.\nSPEAKER 1: Thanks, {R} is noted.",
    "SPEAKER 2: Ich bin {J}, mein Nachname ist {R}.\nSPEAKER 1: Gut, ich schreibe {R} auf.",
])
def test_1a_a_surname_after_its_cue_is_the_person_of_its_sentence(line):
    text = (TALK_EN if "Hello" in line else TALK_DE) + line.format(**N) + "\n"
    copy = _clean(text)
    _gone(copy, N["R"], N["U"], N["J"])
    tokens = re.findall(r"\[person \d+\]", copy)
    assert len(tokens) == 3 and len(set(tokens)) == 1, "the first name, the surname and its later mention: one token"
    assert "surname after its cue" in _rules(text)


@pytest.mark.parametrize("line", [
    "SPEAKER 2: Last name is {R}.",
    "SPEAKER 2: Nachname {R}, das schreibt man mit P.",
    "SPEAKER 2: Моя фамилия {RU}.",
])
def test_1a_every_cue_takes_the_surname(line):
    copy = _clean(TALK_DE + line.format(**N) + "\n")
    _gone(copy, N["R"], N["RU"])
    assert "[person 1]" in copy


@pytest.mark.parametrize("line", [
    "ME: Im Formular ist das Feld Nachname Pflicht.",
    "ME: My last name is not important here, the backup is.",
])
def test_1a_a_word_of_the_lists_after_the_cue_stays(line):
    text = TALK_DE + line + "\n"
    assert _clean(text) == text


# --------------------------------------------------------------------------- 1b) a company after its cue


@pytest.mark.parametrize("line, values", [
    ("SPEAKER 2: I work at {OX} {TD} and we run the network.", ("{OX}", "{TD}")),
    ("SPEAKER 2: I am with {GB} since May.\nSPEAKER 1: Ich arbeite bei {PZ} und mache das Netz.", ("{GB}", "{PZ}")),
])
def test_1b_a_company_after_its_cue_is_a_company(line, values):
    text = TALK_EN + line.format(**N) + "\n"
    copy = _clean(text)
    _gone(copy, *(v.format(**N) for v in values))
    assert "[company 1]" in copy and "[person" not in copy and "[name" not in copy
    assert "company after its cue" in _rules(text)


def test_1b_a_registered_form_after_the_cue_wins():
    entries = register.parse("\n".join(fx.register_lines()) + "\n")
    copy = _clean(TALK_EN + "SPEAKER 2: I work for {CUST} and we run the network.\n".format(**N), entries)
    assert fx.CUSTOMER_CODE in copy and "[company" not in copy


@pytest.mark.parametrize("line", [
    "ME: I am with you on that, the Backup stays.",
    "ME: Ich arbeite bei der Migration mit und I work at Home on Mondays.",
])
def test_1b_words_of_the_lists_after_the_cue_stay(line):
    text = TALK_EN + line + "\n"
    assert _clean(text) == text


# --------------------------------------------------------------------------- 1c) an ordinary word where a person is spoken to


@pytest.mark.parametrize("lines", [
    ["Thanks, {W}. I will check the backup.", "Hi {W}, the firewall is done.", "{W}, can you send the list?",
     "Is that fine for you, {W}?"],
    ["Danke {W}, dann teste ich das.", "{W}, kannst du das Backup prüfen?", "Passt das für dich, {W}?"],
])
def test_1c_three_places_of_address_make_the_word_one_person(lines):
    text = TALK_EN + "".join("SPEAKER %d: %s\n" % (i % 2 + 1, x.format(**N)) for i, x in enumerate(lines))
    copy = _clean(text)
    _gone(copy, N["W"])
    assert copy.count("[person 1]") == len(lines) and "[person 2]" not in copy
    assert "word in the place of an addressed person" in _rules(text)


@pytest.mark.parametrize("lines", [
    ["Thanks, {W}. I will check the backup.", "Hi {W}, the firewall is done."],
    ["Thanks, {W}. I will check the backup.", "Hi {W}, the firewall is done.", "{W}, can you send it?",
     "We found a {W} in the cable duct."],
])
def test_1c_two_places_or_the_word_used_elsewhere_change_nothing(lines):
    text = TALK_EN + "".join("SPEAKER %d: %s\n" % (i % 2 + 1, x.format(**N)) for i, x in enumerate(lines))
    assert _clean(text) == text


# --------------------------------------------------------------------------- 1d) the words after Herr or Frau


@pytest.mark.parametrize("line, value", [
    ("ME: Das hat Herr {S1} gesagt.\nSPEAKER 2: Ja, Herr {S1}, danke.", "{S1}"),
    ("ME: Das macht Frau {S2}, die kennt das Netz.", "{S2}"),
])
def test_1d_lower_case_words_after_herr_or_frau_are_the_person(line, value):
    text = TALK_DE + line.format(**N) + "\n"
    copy = _clean(text)
    for word in value.format(**N).split():
        _gone(copy, word)
    assert re.search(r"(?:Herr|Frau) \[person 1\]", copy)
    assert ("gesagt" in copy) == ("gesagt" in text), "the participle that ends the clause stays"


@pytest.mark.parametrize("line", [
    "ME: Die Frau von nebenan hat angerufen. Meine Frau kommt mit.",
    "ME: Frau ist krank, Herr im Haus.",
])
def test_1d_herr_and_frau_as_words_of_a_sentence_stay(line):
    text = TALK_DE + line + "\n"
    assert _clean(text) == text
