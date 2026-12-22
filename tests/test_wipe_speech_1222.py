"""The shapes a speech to text gives a name (fix 6 of the UX review of 2026-12-18): a short call without capitals, a
surname with a possessive, of two names with a hyphen, of four letters or split in two, a name in lower case in a text
with capitals, a Latin name with a Russian ending, the speaker a tool wraps in brackets, names in a JSON export, and
the words around them that name nobody. The cases of the pack are calibration/redteam/wipe/cases_speech.py. Invented
names of tests/fixtures.py only."""
import json
from pathlib import Path

import pytest

from awb import dewords, laptop, register
from awb.clean import run
from awb.intake.wipe import talk
from tests.fixtures import (MEETING_BRANDS, MEETING_FIRSTS, MEETING_LASTS, SPEECH_CYRILLIC_FIRSTS, SPEECH_CYRILLIC_LASTS,
                            UNLISTED_FIRSTS)

JONAS = MEETING_FIRSTS[0]
VREL, ZRBL, KWID, BRINK, OSTR, WENZ = MEETING_LASTS[:6]
OXTREL = MEETING_BRANDS[0]
UNLISTED = UNLISTED_FIRSTS[0]
RU_VREL = SPEECH_CYRILLIC_LASTS[0]

DE_LOW = ("ja also wir fangen mal an ich habe mir die umgebung angeschaut und wir haben da noch ein paar offene punkte "
          "genau das backup läuft aber die firewall ist noch nicht fertig %s okay dann machen wir das so ich schicke "
          "euch das protokoll nach dem termin und wir sehen uns in der nächsten woche wieder danke euch bis dann")
EN_LOW = ("yeah so let's start i had a look at the environment and we still have a few open points right the backup "
          "runs but the firewall is not done yet %s okay so we do it that way i will send you the minutes after the "
          "call and we meet again next week thanks see you then")
RU_LOW = ("да ну давайте начнём я посмотрел окружение и у нас есть ещё несколько открытых вопросов вот бэкап работает "
          "а сеть ещё не готова %s ну ладно так и сделаем я пришлю вам протокол после встречи и мы увидимся на "
          "следующей неделе спасибо вам пока")
DE = ("Ja, also wir fangen mal an. Ich habe mir die Umgebung angeschaut und wir haben da noch ein paar offene Punkte. "
      "Genau, das Backup läuft, aber die Firewall ist noch nicht fertig.\n%s\nOkay, dann machen wir das so. Ich "
      "schicke euch das Protokoll nach dem Termin. Danke euch, bis dann.")
RU = ("Да, ну давайте начнём. Я посмотрел окружение, и у нас есть ещё несколько открытых вопросов. Вот, бэкап "
      "работает, а сеть ещё не готова.\n%s\nНу ладно, так и сделаем. Спасибо вам, пока.")

german_list = pytest.mark.skipif(not dewords.load_talk(), reason="the long German list is not on this host")
russian_list = pytest.mark.skipif(not dewords.load_russian(), reason="the Russian dictionary is not on this host")


@pytest.fixture
def clean(tmp_path, monkeypatch):
    monkeypatch.setenv("AWB_LAPTOP_HOME", str(tmp_path / "home"))
    laptop.init()
    register.add(laptop.register_path(), "CUST-Q7M4", "CUST", "Wrzlbrmq GmbH")

    runs = []

    def go(text, name="call.txt"):
        room = tmp_path / ("run%d" % len(runs))      # a run of its own: the same file name twice is one file to a run
        runs.append(room)
        room.mkdir()
        (room / name).write_text(text + "\n", encoding="utf-8")
        out = run([room / name], "tcp-q7m4", "docs", room / "out", say=lambda *a: None)
        return Path(out.outputs[0]).read_text(encoding="utf-8")

    return go


@russian_list
def test_a_short_call_without_capitals_is_a_recording(clean):
    low = RU_VREL.lower()
    text = ("да привет слышно меня\nну да слышно давайте начнём\nдоступ надо у %sа спросить\n"
            "ладно я напишу %sу а ты запиши\nугу записал спасибо\nну всё тогда пока" % (low, low))
    assert talk.is_talk(text)
    body = clean(text)
    assert low not in body and "доступ" in body and "спасибо" in body
    assert not talk.is_talk("ecs evs obs vpc elb rds dcs dms cce cci swr sfs cbr css dws mrs dli nat eip vpn dns")
    assert not talk.is_talk("server name region flavor image disk network subnet port status owner created updated tag")


def test_a_surname_with_a_possessive_in_an_english_recording(clean):
    body = clean(EN_LOW % ("%s's script restarts the pods and nobody else knows it that's fine let's go" % VREL.lower()))
    assert VREL.lower() not in body
    assert "script restarts the pods" in body and "that's fine let's go" in body


@german_list
def test_a_surname_of_two_names_with_a_hyphen_in_a_recording(clean):
    pair = "%s-%s" % (OSTR.lower(), WENZ.lower())
    body = clean(DE_LOW % ("frau %s hat angerufen und die %s will das angebot wir nehmen das vpc-peering und den "
                           "ipsec-tunnel" % (pair, pair)))
    assert OSTR.lower() not in body and WENZ.lower() not in body
    assert "vpc-peering" in body and "ipsec-tunnel" in body and "angebot" in body


@german_list
def test_a_short_or_split_surname_where_only_a_person_stands(clean):
    split = "%s %s" % (VREL[:4].lower(), VREL[4:].lower())
    body = clean(DE_LOW % ("die %s hat das freigegeben und der %s schicken wir das angebot das hat der %s gesagt der "
                           "vpn tunnel steht und die elb hat zwei listener der poc läuft" % (ZRBL.lower(), ZRBL.lower(), split)))
    assert ZRBL.lower() not in body and VREL[:4].lower() not in body
    assert "vpn tunnel" in body and "die elb hat zwei listener" in body and "der poc läuft" in body


def test_a_split_surname_in_an_english_recording(clean):
    split = "%s %s" % (VREL[:4].lower(), VREL[4:].lower())
    body = clean(EN_LOW % ("that was %s who said that and %s knows the network the vpn runs and the elb is up" % (split, split)))
    assert VREL[:4].lower() not in body
    assert "the vpn runs and the elb is up" in body


@german_list
def test_a_name_in_lower_case_after_an_article_in_a_german_talk_with_capitals(clean):
    body = clean(DE % ("Ja, das hat der %s gesagt, und die %s auch. Wir nehmen die containerisierte Anwendung und den "
                       "virtualisierten Server, und die laufen dann beide." % (VREL.lower(), BRINK.lower())))
    assert VREL.lower() not in body and BRINK.lower() not in body
    assert "die containerisierte Anwendung" in body and "den virtualisierten Server" in body and "die laufen dann" in body


def test_a_latin_name_with_a_russian_ending(clean):
    body = clean(RU % ("Спросим у %sа, напишем %sу. Сервер стоит в VPCе, а доступ через VPNом не нужен." % (VREL, KWID)))
    assert VREL not in body and KWID not in body
    assert "Сервер" in body and "доступ" in body


def test_a_latin_name_in_a_russian_recording(clean):
    body = clean(RU_LOW % ("лицензии спросим у %s а terraform и kubernetes уже готовы" % WENZ.lower()))
    assert WENZ.lower() not in body
    assert "terraform" in body and "kubernetes" in body and "лицензии" in body


def test_the_speaker_a_tool_wraps_in_brackets(clean):
    body = clean("[%s] Wir starten mit dem Netz.\n[Applause] Das war gut so.\n[%s] Dann testen wir am Freitag.\n"
                 "[Applause] Danke, das passt.\n[INFO] Server läuft wieder.\n[INFO] Server steht jetzt."
                 % (UNLISTED, UNLISTED))
    assert UNLISTED not in body
    assert "[Applause]" in body and "[INFO]" in body and "Netz" in body
    glued = (JONAS + VREL).lower()
    body = clean("<%s> wir starten mit dem netz\n<%s> gut, das vpc steht schon\n<%s> dann testen wir am freitag\n"
                 "<%s> ja, passt\n<main> der server läuft wieder\n<main> der server steht jetzt"
                 % (glued, UNLISTED.lower(), glued, UNLISTED.lower()), "chat.log")
    assert VREL.lower() not in body and UNLISTED.lower() not in body
    assert "<main>" in body and "vpc" in body


def test_the_name_and_the_company_in_brackets_after_a_speaker(clean):
    body = clean("Sprecher 1 (%s): Wir starten mit dem Netz.\nSprecher 2 (Kunde): Gut, das VPC steht schon.\n"
                 "Sprecher 1 (%s): Dann testen wir am Freitag.\nSprecher 2 (Kunde): Ja, passt." % (KWID, KWID))
    assert KWID not in body and "Sprecher 1" in body and "Sprecher 2 (Kunde)" in body
    body = clean("%s (%s): Wir starten mit dem Netz.\n%s (Netzwerk): Gut, das VPC steht schon.\n"
                 "%s (%s): Dann testen wir am Freitag.\n%s (Netzwerk): Ja, passt."
                 % (VREL, OXTREL, JONAS, VREL, OXTREL, JONAS))
    assert VREL not in body and OXTREL not in body and "(Netzwerk)" in body


def test_a_label_before_a_stamp_in_brackets_and_a_label_that_speaks_once(clean):
    body = clean("%s [00:00:09]: Gut, das VPC steht schon.\n%s [00:00:21]: Ja, passt.\nStatus [00:00:30]: Fertig.\n"
                 "Status [00:00:40]: Offen." % (UNLISTED, UNLISTED))
    assert UNLISTED not in body and "Status" in body
    body = clean("1\n00:00:01,000 --> 00:00:04,000\n%s %s: Wir starten mit dem Netz.\n\n"
                 "2\n00:00:05,000 --> 00:00:09,000\n%s: Gut, das VPC steht schon.\n\n"
                 "3\n00:00:10,000 --> 00:00:13,000\n%s %s: Dann testen wir am Freitag." % (JONAS, VREL, UNLISTED, JONAS, VREL),
                 "meeting.srt")
    assert UNLISTED not in body and VREL not in body and "VPC" in body


def test_the_speaker_field_of_a_json_export(clean):
    rows = [{"speaker": UNLISTED.lower(), "text": "Gut, das VPC steht schon."},
            {"speaker": "SPEAKER_00", "text": "Wir starten mit dem Netz."},
            {"speaker": "unknown", "text": "Ja, passt."}, {"speaker": "customer", "text": "Danke."}]
    body = clean(json.dumps({"segments": rows}, indent=1), "transcript.json")
    assert UNLISTED.lower() not in body
    assert "SPEAKER_00" in body and '"unknown"' in body and '"customer"' in body


@german_list
def test_a_greeting_an_office_and_a_long_compound_name_nobody(clean):
    body = clean(DE % "Moin zusammen. Hallo allerseits, danke vielmals. Hallo %s, hörst du uns?" % UNLISTED)
    assert "Hallo allerseits" in body and "danke vielmals" in body and UNLISTED not in body
    body = clean(DE_LOW % "der übergabepunkt ist am notstromaggregat und herr %s kommt später" % WENZ.lower())
    assert "notstromaggregat" in body and WENZ.lower() not in body
    body = clean(EN_LOW % "mister chairman we go on and mister %s asked for the sizing" % WENZ.lower())
    assert "mister chairman" in body and WENZ.lower() not in body


@german_list
def test_a_name_in_lower_case_after_a_cue_in_a_talk_with_capitals(clean):
    body = clean(DE % ("Ich habe mit %s gesprochen, und von %s kam nichts. Dann frag doch mal %s. Und %s auch. Wir "
                       "müssen das noch deployen und mergen, und mit kubectl geht das. Der pusht das dann."
                       % (VREL.lower(), BRINK.lower(), UNLISTED.lower(), UNLISTED_FIRSTS[1].lower())))
    for name in (VREL, BRINK, UNLISTED, UNLISTED_FIRSTS[1]):
        assert name.lower() not in body
    assert "deployen und mergen" in body and "mit kubectl" in body and "Der pusht das" in body
    body = clean("Yeah, so let's start. I had a look at the environment and we still have a few open points. Right, "
                 "the backup runs.\nYeah, ask %s about it, and then we talk to %s again. We run it with kubectl and "
                 "systemd, and tell everybody to upgrade.\nOkay, so we do it that way. Thanks, see you then."
                 % (VREL.lower(), BRINK.lower()))
    assert VREL.lower() not in body and BRINK.lower() not in body
    assert "with kubectl and systemd" in body and "tell everybody to upgrade" in body


@russian_list
def test_a_name_the_russian_dictionary_does_not_hold_opens_a_sentence(clean):
    first, last = SPEECH_CYRILLIC_FIRSTS[3], SPEECH_CYRILLIC_LASTS[1]
    body = clean(RU % ("%s проверит лицензии. %s не пришёл. Сервер готов. Лицензии есть. Кластер работает." % (first, last)))
    assert first not in body and last not in body
    assert "Сервер готов. Лицензии есть. Кластер работает." in body


def test_more_wrappers_of_a_speaker(clean):
    body = clean("(%s, 00:09) gut das vpc steht\n(%s, 00:21) ja passt\n(siehe oben, 00:30) so war das\n"
                 "(siehe oben, 00:40) so ist das" % (UNLISTED.lower(), UNLISTED.lower()))
    assert UNLISTED.lower() not in body and "siehe oben" in body
    body = clean("%s - Gut, das VPC steht schon.\n%s - Ja, passt.\nBackup - läuft jeden Tag durch.\n"
                 "Backup - steht heute still." % (UNLISTED, UNLISTED))
    assert UNLISTED not in body and "Backup - läuft" in body
    body = clean("Speaker 1 - %s: Wir starten mit dem Netz.\nSpeaker 2 - Kunde: Gut, das VPC steht schon.\n"
                 "Speaker 1 - %s: Dann testen wir.\nSpeaker 2 - Kunde: Ja, passt." % (UNLISTED, UNLISTED))
    assert UNLISTED not in body and "Speaker 1" in body and "Speaker 2 - Kunde" in body
