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


# --------------------------------------------------------------------------- 2) ordinary words the wipe took
# 2a) the products of meeting tools and authenticator apps


@pytest.mark.parametrize("line, words", [
    ("ME: Die Authenticator App, also der Microsoft Authenticator, geht nicht.", ("Authenticator",)),
    ("ME: FreeOTP oder Google Authenticator oder Authy, das ist egal.", ("FreeOTP", "Authenticator", "Authy")),
])
def test_2a_an_authenticator_app_stays(line, words):
    text = TALK_DE + "SPEAKER 1  0:01\n" + line + "\n"
    copy = _clean(text)
    assert copy == text
    for w in words:
        assert w in copy


def test_2a_the_meeting_tools_still_stay_and_a_person_next_to_an_app_still_goes():
    text = TALK_DE + "ME: Wir starten im Teams Call, nicht im Zoom Meeting, der Webex-Link geht nicht.\n"
    assert _clean(text) == text
    copy = _clean(TALK_DE + "ME: Herr {ML} nutzt den Microsoft Authenticator.\n".format(ML=fx.MEETING_LASTS[8]))
    _gone(copy, fx.MEETING_LASTS[8])
    assert "Herr [person 1] nutzt den Microsoft Authenticator." in copy


# 2b) a German noun of the word list in a case form


@pytest.mark.parametrize("line", [
    "ME: Mit den Endgeräten gibt es Probleme, wegen des Gebäudes auch.",
    "ME: Bei den Netzwerkabläufen hakt es, wegen des Netzwerkabgleichs.",
])
def test_2b_a_noun_of_the_list_with_an_umlaut_in_a_case_form_stays(line):
    text = TALK_DE + "SPEAKER 1  0:01\n" + line + "\n"
    assert _clean(text) == text
    assert not rs.collect(text, [])


def test_2b_a_noun_without_an_umlaut_still_stays_and_a_surname_with_one_still_goes():
    text = TALK_DE + "ME: Mit den Servern und wegen des Netzes gibt es Probleme.\n"
    assert _clean(text) == text
    copy = _clean(TALK_DE + "ME: Das ist mit Herrn {ML} abgestimmt, {ML}s Team prüft das.\n".format(ML=fx.MEETING_LASTS[8]))
    _gone(copy, fx.MEETING_LASTS[8], fx.MEETING_LASTS[8] + "s")


# 2c) a part of a compound product name of the platform


@pytest.mark.parametrize("line, word", [
    ("ME: Das läuft auf der Open Telecom Cloud, sagt der Kunde.", "Telecom"),
    ("ME: Das Backup liegt auf T Cloud Publik in der Region.", "Publik"),
])
def test_2c_a_part_of_a_platform_name_as_a_speech_to_text_heard_it_stays(line, word):
    text = TALK_DE + "SPEAKER 1  0:01\n" + line + "\n"
    copy = _clean(text)
    assert copy == text and word in copy


def test_2c_a_name_next_to_the_platform_name_and_alone_still_goes():
    copy = _clean(TALK_DE + "ME: Frau Publik hat das gebaut. Herr {ML} von der T Cloud Public kommt auch.\n"
                  .format(ML=fx.MEETING_LASTS[8]))
    _gone(copy, fx.MEETING_LASTS[8])
    assert "Frau [person" in copy and "von der T Cloud Public kommt auch." in copy


# --------------------------------------------------------------------------- 3) one person under one token


def test_3_a_genitive_takes_the_token_of_the_person():
    q = fx.MEETING_LASTS[6]
    text = TALK_DE + ("{Q}\nSPEAKER 1: Hallo zusammen, ja, wir starten mit der Migration.\nSPEAKER 2: Ja, genau, das machen "
                      "wir so.\nSPEAKER 3: Ja, {Q}s Plan ist gut, Herr {Q}.\n").format(Q=q)
    copy = _clean(text)
    _gone(copy, q, q + "s")
    assert "[name" not in copy
    assert copy.count("[person 1]") == 3 and "[person 2]" not in copy, "the label, the genitive and the title: one person"


def test_3_a_speaker_label_line_keeps_its_own_token_before_the_turns_of_another():
    text = TALK_DE + ("{A} {AL}\n{A} {B}: Hallo zusammen, wir starten mit der Migration.\n{A} {B}: Ja, genau, das "
                      "machen wir so.\n").format(B=fx.MEETING_LASTS[3], **N)
    copy = _clean(text)
    lines = copy[len(TALK_DE):].splitlines()
    label = lines[0]
    turns = {re.match(r"(\[person \d+\]):", x).group(1) for x in lines[1:]}
    assert re.fullmatch(r"\[person \d+\]", label) and len(turns) == 1 and label not in turns


def test_3_a_surname_alone_and_a_label_in_capitals_keep_the_one_token():
    text = TALK_DE + ("{U} {JL}  0:01\nHallo zusammen.\n\n{UU} {JLU}  0:05\nJa, {JL} hat recht.\n").format(
        U=fx.MEETING_FIRSTS[0], UU=fx.MEETING_FIRSTS[0].upper(), JL=fx.MEETING_LASTS[0],
        JLU=fx.MEETING_LASTS[0].upper())
    copy = _clean(text)
    assert copy.count("[person 1]") == 3 and "[person 2]" not in copy


def test_3_a_first_name_alone_after_its_full_name_keeps_the_token():
    text = TALK_DE + "ME: Das hat {A} {AL} gebaut.\nSPEAKER 2: Danke, {A}.\n".format(**N)
    copy = _clean(text)
    assert copy.count("[person 1]") == 2 and "[person 2]" not in copy


# --------------------------------------------------------------------------- 4) a person token where a term is expected
# (ask 2026-12-16-tcp-bqxi-10): a product of the word lists that is also a first name, after a section number

REQ = ("# Anforderungsliste\n\n| Nr. | Anforderung | Beschreibung | Priorität |\n| --- | --- | --- | --- |\n"
       "| 5.1 | Verfügbarkeit | Das System muss hoch verfügbar sein. | Muss |\n")


@pytest.mark.parametrize("rows", [
    "| 5.3 | {P1} | Rechenkerne für die Simulation. | Muss |\n",
    "\n5.12 {P2}: GPU-Generation der Rechenknoten.\n",
])
def test_4_a_product_named_like_a_person_after_a_section_number_stays(rows):
    text = REQ + rows.format(P1=fx.PRODUCT_FIRST_NAMES[0], P2=fx.PRODUCT_FIRST_NAMES[1])
    assert _clean(text) == text
    assert not rs.collect(text, [])


@pytest.mark.parametrize("rows", [
    "| 5.3 | {F} | Ansprechpartnerin für die Simulation. | Muss |\n",
    "| 3 | {P1} | Projektleiterin | intern |\n",
])
def test_4_a_first_name_that_is_no_product_or_stands_after_a_plain_number_still_goes(rows):
    text = REQ + rows.format(F=fx.MEETING_FIRSTS[8], P1=fx.PRODUCT_FIRST_NAMES[0])
    copy = _clean(text)
    assert "[person 1]" in copy
    _gone(copy, fx.MEETING_FIRSTS[8], fx.PRODUCT_FIRST_NAMES[0])
