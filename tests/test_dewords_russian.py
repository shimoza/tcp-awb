"""the Russian part of the local word list (awb/dewords.py, hunspell-ru) and what a talk does with it. The dictionary
of these tests is written here: five entries and four suffix rules, invented names of tests/fixtures.py only."""
from pathlib import Path

import pytest

from awb import cleanlm, dewords, laptop, register
from awb.clean import run
from awb.intake.wipe import talk
from tests.fixtures import CYRILLIC_PERSON

RU_LAST = CYRILLIC_PERSON.split()[1]
FIRST = CYRILLIC_PERSON.split()[0]
DIC = "7\nсервер/A\nлицензия/B\nёлка/C\nспросить\nнадо\nзапиши\n%s/A\n" % FIRST
AFF = """SET UTF-8
SFX A Y 3
SFX A 0 а [^аья]
SFX A 0 ов р
SFX A 0 ами [^аья]
SFX B Y 2
SFX B я и ия
SFX B я ями ия
SFX C Y 1
SFX C а ами ка
"""


@pytest.fixture
def words_file(tmp_path, monkeypatch):
    (tmp_path / "ru.dic").write_text(DIC, encoding="utf-8")
    (tmp_path / "ru.aff").write_text(AFF, encoding="utf-8")
    (tmp_path / "de.dic").write_text("1\nTresor/S\n", encoding="utf-8")
    (tmp_path / "de.aff").write_text("SFX S Y 1\nSFX S 0 s .\n", encoding="utf-8")
    out = tmp_path / "de-words.txt"
    dewords.build(tmp_path / "de.dic", tmp_path / "de.aff", out, ru_dic=tmp_path / "ru.dic", ru_aff=tmp_path / "ru.aff")
    monkeypatch.setenv(dewords.ENV, str(out))
    talk._russian_words.cache_clear()
    talk._german_forms.cache_clear()
    yield out
    talk._russian_words.cache_clear()
    talk._german_forms.cache_clear()


def test_a_form_is_found_by_its_entry_and_its_ending(words_file):
    ru = dewords.load_russian(words_file)
    assert all(w in ru for w in ("сервер", "серверов", "серверами", "лицензиями", "ёлками", "елками", "спросить"))
    assert not any(w in ru for w in ("серверями", "лицензияа", "спроситьа", RU_LAST.lower(), "ов"))


def test_a_proper_name_and_a_missing_dictionary_give_nothing(words_file, tmp_path):
    assert FIRST not in dewords.load_russian(words_file) and FIRST.lower() not in dewords.load_russian(words_file)
    assert dewords.russian_lines(tmp_path / "none.dic", tmp_path / "none.aff") == []
    assert not dewords.load_russian(tmp_path / "none.txt")


def test_the_german_readers_take_no_russian_line(words_file):
    assert all(not w.startswith("#") and w.isascii() for w in dewords.load(words_file) | dewords.load_talk(words_file))


def test_a_russian_surname_in_small_letters_goes_with_the_dictionary_only(words_file, tmp_path, monkeypatch):
    monkeypatch.setenv("AWB_LAPTOP_HOME", str(tmp_path / "home"))
    laptop.init()
    register.add(laptop.register_path(), "CUST-Q7M4", "CUST", "Wrzlbrmq GmbH")
    low = RU_LAST.lower() + "а"
    src = tmp_path / "call.txt"
    src.write_text("да привет слышно меня\nну да слышно давайте начнём\nлицензии надо у %s спросить\n"
                   "ладно я спрошу а ты запиши\nугу записал спасибо\nну всё тогда пока\n"
                   "да да нет ну вот так вот я и говорю вам это да\nну ладно хорошо спасибо вам\n" % low, encoding="utf-8")

    def go(name):
        out = run([src], "tcp-q7m4", "docs", tmp_path / name, say=lambda *a: None)
        return Path(out.outputs[0]).read_text(encoding="utf-8")

    body = go("with")
    assert low not in body and "лицензии надо у [" in body and "спросить" in body
    monkeypatch.setenv(dewords.ENV, "")
    talk._russian_words.cache_clear()
    talk._german_forms.cache_clear()
    assert low in go("without")


def test_the_running_text_of_a_recorder_is_a_talk():
    words = "ich war heute beim termin und wir haben über die server gesprochen und das angebot kommt dann später "
    assert talk.is_talk(words * 5)
    assert not talk._recording((words * 5).replace(" und ", "; und (").title())
    assert not talk._recording("def run(x): return {x: 1}\n" * 40)


def test_the_answer_of_the_model_is_capped(monkeypatch):
    seen = {}

    class Opener:
        def open(self, req, timeout):
            seen["body"] = req.data.decode("utf-8")
            raise OSError

    model = cleanlm.Model("http://127.0.0.1:4891/v1/chat/completions", "x")
    model.opener = Opener()
    assert model.ask("text") is None
    assert '"max_tokens": %d' % cleanlm.MAX_TOKENS in seen["body"] and cleanlm.MAX_TOKENS <= 300
