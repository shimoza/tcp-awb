"""B-142 part 2 (dev ask 2026-12-14-tcp-bqxi-2): two shapes in which a misheard name stayed in a German meeting
transcript of a speech to text, rebuilt with the invented names of tests/fixtures.py.

a) A speaker introduces himself: "ich bin X Y", "mein Name ist X Y", "ich heiße X Y", "I am X Y", "my name is X Y",
   "меня зовут X Y", two capitalised words of which at least one is in no word list. A role, a product or a place
   after "ich bin" stays.
b) A person is followed by a comma and one capitalised word in no word list, then a comma, a full stop or the end of
   the clause ("mit [person 4], Xxxxxx, dass"): the rest of a name the speech to text cut in two, the same person.

Both give a person token. The cases of the wipe pack (calibration/redteam/wipe/cases_asks.py, ask-intro-* and
ask-rest-*) run the same shapes through the built intake.
"""
from __future__ import annotations

import re

import pytest

from awb import intake
from awb.intake.engine import _Engine
from awb.intake.wipe import runstate as rs
from tests import fixtures as fx

N = {"J": fx.MEETING_FIRSTS[0], "JL": fx.MEETING_LASTS[0], "A": fx.MEETING_FIRSTS[1], "AL": fx.MEETING_LASTS[1],
     "U": fx.UNLISTED_FIRSTS[0], "R": fx.HEARD_REST, "P": fx.PLANTED_PERSON, "S": fx.SECOND_PERSON,
     "RU": fx.CYRILLIC_PERSON, "Y": fx.UNLISTED_FIRSTS[1]}
TALK = ("Besprechung zur Migration. Wir haben die Server und das Netz besprochen und dann die Kosten, das Backup "
        "läuft und die Firewall ist noch nicht fertig.\n")


def _clean(text: str) -> str:
    engine = _Engine([])
    engine.detect("1 detect", text)
    return engine.sanitize(text, "1")[0]


def _gone(copy: str, *values: str) -> None:
    for i, v in enumerate(values):
        assert not re.search(r"(?<![^\W_])%s(?![^\W_])" % re.escape(v), copy, re.IGNORECASE), "value %d left" % i


def _spans(text: str) -> list[tuple[str, str, str]]:
    return [(text[w.start:w.end], w.cls, w.rule) for w in rs.collect(text, [])]


# --------------------------------------------------------------------------- a) the introduction of a speaker


@pytest.mark.parametrize("line", [
    "SPEAKER 2: Hallo zusammen, ich bin {U} {R}, ich mache das Netz.",
    "SPEAKER 2: Guten " "Morgen, mein Name ist {U} {R} und ich bin neu hier.",
    "SPEAKER 2: Hallo, ich heiße {U} {R}.",
    "SPEAKER 2: Hi all, I am {U} {R} from the network team.",
    "SPEAKER 2: Hello, my name is {U} {R}.",
    "SPEAKER 2: Всем привет, меня зовут {RU}, я из команды сети.",
])
def test_a_speaker_who_says_his_name_becomes_a_person(line):
    text = TALK + line.format(**N) + "\n"
    copy = _clean(text)
    _gone(copy, N["U"], N["R"], *N["RU"].split())
    assert re.search(r"(?:bin|ist|heiße|am|is|зовут) \[person \d+\]", copy)
    assert ("introduction of a speaker" in {r for _, _, r in _spans(text)})


@pytest.mark.parametrize("line", [
    "ME: Ich bin Architekt und mache das Netz.",
    "ME: Ich bin Product " "Owner für das Backup.",
    "ME: I am Cloud Architect for the network.",
    "ME: Ich bin Montag " "Vormittag im Büro.",
    "ME: Ich bin Teamleiter " "Netzwerk.",
])
def test_a_role_a_product_or_a_place_after_ich_bin_stays(line):
    text = TALK + line + "\n"
    assert _clean(text) == text
    assert _spans(text) == []


def test_the_introduced_name_is_learned_for_the_rest_of_the_text():
    copy = _clean(TALK + "SPEAKER 2: Ich bin {U} {R}.\nSPEAKER 1: Danke, {R} hat recht.\n".format(**N))
    _gone(copy, N["U"], N["R"])
    assert copy.count("[person 1]") == 2


# --------------------------------------------------------------------------- b) the rest of a name after a comma


@pytest.mark.parametrize("line", [
    "ME: Das habe ich mit {J} {JL}, {R}, dass es so geht, abgestimmt.",
    "ME: Das macht {A} {AL}, {R}.",
    "ME: Gefragt habe ich {J} {JL}, {R}\n",
])
def test_the_rest_of_a_name_after_a_comma_is_the_same_person(line):
    copy = _clean(TALK + line.format(**N) + "\n")
    _gone(copy, N["R"], N["JL"], N["AL"])
    assert re.search(r"(\[person \d+\]), \1", copy), "the rest gets the token of the person before it"
    text = TALK + line.format(**N) + "\n"
    assert (N["R"], "person", rs.REST_RULE) in _spans(text)


def test_a_person_token_already_in_the_text_takes_the_rest_too():
    engine = _Engine([])
    first = "ME: Ich habe mit {J} {JL} gesprochen.\n".format(**N)
    engine.detect("1 detect", first)
    clean, _ = engine.sanitize(first, "1")
    token = re.search(r"\[person \d+\]", clean).group(0)
    later = "ME: Das habe ich mit %s, %s, dass es geht, abgestimmt.\n" % (token, N["R"])
    assert engine.sanitize(later, "2")[0] == "ME: Das habe ich mit %s, %s, dass es geht, abgestimmt.\n" % (token, token)


@pytest.mark.parametrize("line", [
    "ME: Das habe ich mit {J} {JL}, Terraform, Backup und Firewall abgestimmt.",
    "ME: Das habe ich mit {J} {JL}, Kunde, dass es geht, abgestimmt.",
    "ME: Das habe ich mit {J} {JL}, Grafana.",
    "ME: Das " "Netz, Firewall, Backup.",
])
def test_a_word_of_the_lists_after_a_person_and_a_comma_stays(line):
    text = TALK + line.format(**N) + "\n"
    copy = _clean(text)
    for word in ("Terraform", "Kunde", "Grafana", "Firewall", "Backup", "Netz"):
        if word in text:
            assert word in copy
    assert rs.REST_RULE not in {r for _, _, r in _spans(text)}


def test_both_shapes_through_the_intake(home, tmp_path):
    f = tmp_path / "transkript.txt"
    f.write_text(TALK + "SPEAKER 2: Hallo, ich bin {U} {R}.\nME: Das habe ich mit {J} {JL}, {Y}, dass es geht, "
                 "abgestimmt.\n".format(**N), encoding="utf-8")
    res = intake.run([f], fx.CUSTOMER_CODE, home)
    (copy,) = [o.read_text(encoding="utf-8") for o in res.outputs if o.name != "intake-report.md"]
    _gone(copy, N["U"], N["R"], N["JL"], N["Y"])
    assert "ich bin [person " in copy and res.wiped["person"] >= 3
    private = res.private_report.read_text(encoding="utf-8")
    assert "introduction of a speaker" in private and rs.REST_RULE in private
