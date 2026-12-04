"""Names in lower case (ask 2026-12-04-tcp-qg4v-1): a speech recognition writes every word in lower case, so the
capitals the wipe reads a name from are gone. The class, not the instance:

1. a first name of the list that is no word (henrik), also with a genitive s (svenjas laptop);
2. a first name with the surname after it (henrik qwendt, max drabnitz: a word no list knows or a common surname);
3. a word after a title in lower case (herr qwendt) and a word no list knows before a verb only a person does;
4. a name glued to a machine word or a number (svenjapc, srv-svenja, svenja01, zdravimir-laptop);
5. a company: a word no list knows before a company word (drovnik telecom), after firma (firma taldrup) and any word
   but a function word or an adjective before a legal form (lantern gmbh).

The guard side: a word of a list stays in lower case (the wolf, im winter, der koch, matt schwarz, charlie of the
spelling alphabet, max size), and so do the German, EU and NATO classification levels (VS-NfD, streng geheim).

Every value here is invented (tests/fixtures.py).
"""
from __future__ import annotations

import pytest

from awb import intake, wipe
from awb.dewords import SURNAMES
from awb.intake.wipe import proposed
from tests import fixtures as fx

PERSON = fx.LOWER_PERSON
FIRST, LAST = PERSON.split()
WORD_PERSON = fx.LOWER_WORD_FIRST_PERSON
MACHINE = fx.LOWER_MACHINE_FIRST
UNLISTED = fx.LOWER_MACHINE_UNLISTED
TELECOM = fx.LOWER_TELECOM
EMPLOYER = fx.LOWER_EMPLOYER
WORD_BRAND = fx.LOWER_WORD_BRAND
WORD_COMPANY = fx.LOWER_WORD_COMPANY
LIST_SURNAME = next(s for s in sorted(SURNAMES) if proposed._lower_surname(s))


def _values(text: str) -> list[str]:
    return [v.casefold() for v in wipe.wipe_values(text, [])]


def _covered(text: str, word: str) -> bool:
    """`word` stands inside one of the values the wipe takes from `text`."""
    return any(word.casefold() in v.split() or word.casefold() == v for v in _values(text))


# --------------------------------------------------------------------------- the names are wiped


WIPED = [
    ("lone first name", "also ich hab gestern mit %s gesprochen" % FIRST, FIRST),
    ("first name with genitive", "das läuft auf %ss laptop" % MACHINE, MACHINE),
    ("full name", "dann hat %s gesagt das passt" % PERSON, PERSON),
    ("full name, word first name", "das macht %s am montag" % WORD_PERSON, WORD_PERSON),
    ("surname after title", "der herr %s kommt auch" % LAST, LAST),
    ("first and last after title", "die frau %s kommt" % PERSON, PERSON),
    ("surname of the list", "das hat %s gebaut" % LIST_SURNAME, LIST_SURNAME),
    ("unknown word before a person verb", "und %s sagt das geht nicht" % LAST, LAST),
    ("first name glued to a device", "das läuft auf %spc" % MACHINE, MACHINE),
    ("device glued before a first name", "das läuft auf pc%s" % MACHINE, MACHINE),
    ("first name after srv", "das läuft auf srv-%s" % MACHINE, MACHINE),
    ("first name with a number", "der rechner %s01 ist neu" % MACHINE, MACHINE),
    ("unlisted name next to a personal device", "der %s-laptop ist alt" % UNLISTED, UNLISTED),
    ("company word", "der anschluss kommt von %s" % TELECOM, TELECOM),
    ("employer after firma", "sie arbeitet bei der firma %s" % EMPLOYER, EMPLOYER),
    ("known word before a legal form", "wir sprechen mit der %s" % WORD_COMPANY, WORD_COMPANY),
]


@pytest.mark.parametrize("label,text,value", WIPED, ids=[w[0] for w in WIPED])
def test_a_name_in_lower_case_is_wiped(label, text, value):
    values = _values(text)
    assert value.casefold() in values or any(value.casefold() in v for v in values), label


def test_the_machine_piece_alone_is_taken_and_the_device_word_stays():
    text = "das läuft auf %spc und %s-laptop" % (MACHINE, UNLISTED)
    values = _values(text)
    assert MACHINE in values and UNLISTED in values
    assert not any("pc" in v or "laptop" in v for v in values)


# --------------------------------------------------------------------------- the guard words stay


GUARDS = [
    ("an animal", "der wolf kam aus dem wald", "wolf"),
    ("a season", "im winter ist der server alt", "winter"),
    ("a noun that is a surname", "der koch hat das essen gebracht", "koch"),
    ("an adjective that is a surname", "die platte ist zu klein", "klein"),
    ("a word first name before a word surname", "das display ist matt schwarz", "matt"),
    ("a word first name before a word surname, second", "das display ist matt schwarz", "schwarz"),
    ("the spelling alphabet", "alpha bravo charlie delta", "charlie"),
    ("a data set", "wir testen mit dem iris dataset", "iris"),
    ("a word first name alone", "wir setzen max size auf zehn", "max"),
    ("an English word first name", "we will deploy it till monday", "till"),
    ("a first name before a participle", "das hat %s gesagt" % FIRST, "gesagt"),
    ("a first name before a finite verb", "dann macht %s das backup" % FIRST, "macht"),
    ("an article before a legal form", "wir gründen eine gmbh", "eine"),
    ("an adjective before a legal form", "das ist die neue gmbh", "neue"),
    ("a generic word before a company word", "ich war bei der bank", "bank"),
    ("a technical word before a company word", "die linux client app", "linux"),
    ("a product of the tech terms", "wir installieren terraform und docker", "terraform"),
]


@pytest.mark.parametrize("label,text,word", GUARDS, ids=[g[0] for g in GUARDS])
def test_a_word_of_a_list_stays_in_lower_case(label, text, word):
    assert not _covered(text, word), label


LEVELS = [
    "Das Dokument ist VS-NfD eingestuft.",
    "Die Einstufung ist VS-Vertraulich oder Streng Geheim.",
    "Nur für den Dienstgebrauch, NfD.",
    "das ist vs nfd und streng geheim",
    "die unterlagen sind tlp:amber und vs-nfd",
    "Verschlusssache nach VSA, Geheimschutzhandbuch",
    "Marking: RESTREINT UE, NATO RESTRICTED.",
]


@pytest.mark.parametrize("text", LEVELS)
def test_a_classification_level_is_no_name(text):
    assert wipe.wipe_values(text, []) == []


# --------------------------------------------------------------------------- one transcript through the intake


TRANSCRIPT = (
    "transkript der besprechung zur migration, aufgenommen mit der spracherkennung\n\n"
    "ok also wir fangen an. heute dabei sind %(person)s und %(word)s und von der firma %(employer)s ist auch "
    "jemand da. die leitung kommt von %(telecom)s und das design hat die %(company)s gemacht.\n"
    "%(first)s hat gesagt die vms laufen auf dem rechner %(machine)spc und auf %(unlisted)s-laptop, "
    "das ist alles vs-nfd eingestuft, also nur für den dienstgebrauch.\n"
    "im winter ist der koch noch da und das display ist matt schwarz, das bleibt so.\n"
    "dann noch: %(last)s schickt die liste und %(machine)ss notebook wird neu aufgesetzt.\n"
) % {"person": PERSON, "word": WORD_PERSON, "employer": EMPLOYER, "telecom": TELECOM, "company": WORD_COMPANY,
     "first": FIRST, "machine": MACHINE, "unlisted": UNLISTED, "last": LAST}


def test_a_lower_case_transcript_loses_its_names_and_keeps_its_words(home, tmp_path):
    f = tmp_path / "talk.txt"
    f.write_text(TRANSCRIPT, encoding="utf-8")
    res = intake.run([f], fx.CUSTOMER_CODE, home)
    (copy,) = [o.read_text(encoding="utf-8") for o in res.outputs if o.name != "intake-report.md"]
    low = copy.casefold()
    for i, value in enumerate((FIRST, LAST, WORD_PERSON.split()[1], MACHINE, UNLISTED, fx.LOWER_TELECOM_BRAND,
                               EMPLOYER, WORD_BRAND)):
        assert value not in low, "value %d is still in the copy" % i
    for word in ("vs-nfd", "dienstgebrauch", "winter", "koch", "matt schwarz", "gesagt", "schickt", "pc",
                 "laptop", "notebook"):
        assert word in low, word
    assert "[person" in copy and "[company" in copy
