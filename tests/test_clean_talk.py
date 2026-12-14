"""The names of a talk (awb/intake/wipe/talk.py): what 60 invented transcripts left over on 2026-12-14. Invented names
of tests/fixtures.py only."""
from pathlib import Path

import pytest

from awb import dewords, laptop, register, words
from awb.clean import run
from awb.intake.wipe import talk
from tests.fixtures import (CYRILLIC_GENITIVE, CYRILLIC_PERSON, MEETING_BRANDS, MEETING_FIRSTS, MEETING_LASTS,
                            MEETING_PLACES, SECOND_LAST, WORD_SURNAME)

JONAS, ANNA = MEETING_FIRSTS[:2]
VREL, _, KWID, BRINK, OSTR = MEETING_LASTS[:5]
BRAND, PLACE = MEETING_BRANDS[0], MEETING_PLACES[0]
RU_LAST = CYRILLIC_PERSON.split()[1]
TALK = "[00:00:%02d --> 00:00:%02d]  %s"


class _Free:
    inner = None

    def hit(self, a, b):
        return False


@pytest.fixture
def clean(tmp_path, monkeypatch):
    monkeypatch.setenv("AWB_LAPTOP_HOME", str(tmp_path / "home"))
    laptop.init()
    register.add(laptop.register_path(), "CUST-Q7M4", "CUST", "Wrzlbrmq GmbH")

    def go(*lines, stamped=True):
        text = "\n".join(TALK % (2 * i, 2 * i + 2, s) if stamped else s for i, s in enumerate(lines))
        (tmp_path / "call.txt").write_text(text + "\n", encoding="utf-8")
        out = run([tmp_path / "call.txt"], "tcp-q7m4", "docs", tmp_path / "out", say=lambda *a: None)
        return Path(out.outputs[0]).read_text(encoding="utf-8")

    return go


SMALL = ("Ja, hallo zusammen, ich glaube wir sind jetzt alle da.", "Okay, dann fangen wir an, ich habe die Liste.",
         "Genau, und du machst bitte das Protokoll, ja?", "Gut, das passt, danke.",
         "Also ich sehe das auch so, wir warten noch auf das Angebot.")


def test_a_talk_is_told_from_a_document():
    assert talk.is_talk("\n".join(TALK % (i, i + 1, s) for i, s in enumerate(SMALL)))
    assert not talk.is_talk("Die Firewall steht im Rechenzentrum. Der Dienst läuft auf zwei Servern. " * 10)
    log = "\n".join("2026-12-14 10:%02d:00 INFO server started on port 8080 with 4 workers" % i for i in range(20))
    assert not talk.is_talk(log)


def test_one_unknown_word_after_an_article_or_a_preposition_is_a_name(clean):
    body = clean(*SMALL, "Das hat der %s gesagt, der sitzt in %s." % (BRINK, PLACE), "Bei %s war das genauso." % BRAND)
    assert BRINK not in body and PLACE not in body and BRAND not in body
    assert "Protokoll" in body and "Angebot" in body


def test_a_surname_that_is_a_word_follows_its_person(clean):
    label = "%s, %s" % (WORD_SURNAME, JONAS)
    body = clean("%s   0:04" % label, SMALL[0], "%s %s   0:09" % (ANNA, VREL),
                 "Der %s kommt später, das ist zu klein." % WORD_SURNAME, "%s   0:17" % label, SMALL[1],
                 "%s %s   0:21" % (ANNA, VREL), SMALL[2], SMALL[4], stamped=False)
    assert WORD_SURNAME not in body and VREL not in body and JONAS not in body
    assert "zu klein" in body


def test_a_title_in_lower_case_takes_a_word_of_the_language(clean):
    body = clean("ja hallo ich bin da", "die frau schatz macht das in der qualität", "und der herr bäcker auch",
                 "die frau hat gesagt ja", "frau von der heide ist nicht da", stamped=False)
    assert "schatz" not in body and "bäcker" not in body and "heide" not in body
    assert "die frau hat gesagt" in body


def test_a_russian_word_with_a_capital_inside_a_sentence_is_a_name(clean):
    body = clean("Да, привет, коллеги, я вас слышу.", "Ну вот, мы ждём письмо от %s." % CYRILLIC_GENITIVE,
                 "%s обещал, так что ладно." % RU_LAST, "Если %s не ответит, позвоню сам." % RU_LAST,
                 "Спасибо, если что, я на связи.", "Кать, ты записала? Да, вот, записала.",
                 "Ну хорошо, мы тогда смотрим Заббикс и Графану.")
    assert RU_LAST not in body and "Кать" not in body
    assert "если что" in body and "Если" in body and "Заббикс" in body and "Графану" in body


def test_an_english_first_name_that_is_a_word_needs_the_capital_inside_a_sentence(clean):
    body = clean("Yeah, hi, we are all here, right?", "Okay, I'm Will, I run the platform.",
                 "We will do it, I will send the list.", "Can you hear me? Yes, we can.", "Thanks, so we are done.", "Right, and I think you have the rest, okay?")
    assert "I'm Will" not in body
    assert "We will do it, I will send" in body and "Can you hear me" in body


def test_the_sides_of_a_spoken_address(clean):
    body = clean(*SMALL, "Schreib an b punkt %s at %s punkt de." % (KWID.lower(), BRAND.lower()),
                 "Oder an max punkt muster at gmail punkt com.")
    assert KWID.lower() not in body and BRAND.lower() not in body and "gmail" in body


def test_a_legend_of_initials_names_the_speakers(clean):
    body = clean("# Protokoll", "Kürzel: %s%s = %s %s, %s%s = %s %s" % (
        JONAS[0], VREL[0], JONAS, VREL, ANNA[0], BRINK[0], ANNA, BRINK), "**%s%s** Das Budget ist grün." % (JONAS[0], VREL[0]),
        "**%s%s** Personal: Wir suchen noch." % (ANNA[0], BRINK[0]), stamped=False)
    assert "JV" not in body and "AB" not in body and VREL not in body
    assert "Personal: Wir suchen noch." in body


@pytest.mark.parametrize("label", ["Спикер 1", "Голос А", "Собеседник 2", "Conference Room 4", "Unbekannter Sprecher",
                                   "Raum Ahorn", "Person 3"])
def test_a_speaker_nobody_named_keeps_its_label(clean, label):
    lines = [x for s in SMALL for x in ("%s  00:0%d" % (label, len(s) % 10), s)]
    assert clean(*lines, stamped=False).count(label) == len(SMALL)


def test_an_everyday_word_is_cut_off_a_name():
    text = "Если %s, %s Latein, Danke euch" % (RU_LAST, VREL)
    a = text.index(VREL)
    assert talk.trim_everyday(text, 0, 4 + 1 + len(RU_LAST)) == (5, 5 + len(RU_LAST))
    assert talk.trim_everyday(text, a, a + len(VREL) + 7) == (a, a + len(VREL))
    assert talk.trim_everyday(text, text.index("Danke"), len(text)) is None


def test_one_word_tells_a_company_of_several(tmp_path, monkeypatch):
    assert laptop.telling_words("Labor %s GmbH" % SECOND_LAST) == [SECOND_LAST]
    assert laptop.telling_words("Stadtwerke Beispielstadt") == [] or "Stadtwerke" not in laptop.telling_words(
        "Stadtwerke Beispielstadt")
    assert laptop.telling_words(SECOND_LAST) == []


def test_the_long_german_list_carries_the_words_of_a_talk_apart(tmp_path):
    path = tmp_path / "de-words.txt"
    path.write_text("%s\n# words: 1\nangebot\n%sstrom\n" % (dewords.MARKER, dewords.TALK_MARK), encoding="utf-8")
    assert dewords.load(path) == {"angebot"} and dewords.load_talk(path) == {"strom"}
    assert dewords.load_talk(tmp_path / "none.txt") == frozenset()


def test_the_everyday_words_hold_no_first_name_alone():
    assert {"haus", "если", "okay"} <= words.talk_words()


def test_the_place_right_after_a_site_word(clean):
    body = clean("Notizen zum Termin", "- Kunde wohnt weit weg, Filiale %s, 30 Arbeitsplätze." % PLACE,
                 "- Standort Nord, Werk Zwei.", stamped=False)
    assert PLACE not in body and "Standort Nord" in body and "Arbeitsplätze" in body
