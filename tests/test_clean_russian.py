"""Transcripts in Russian (the owner's word of 2026-12-14: the main flow of `awb clean` on the MacBook): a name stands in
a case, a speech recognition writes it small, and the registered customer is spelled in Cyrillic. Invented names only."""
import pytest

from awb import laptop, matcher, register
from awb.clean import run
from awb.intake.wipe import proposed
from awb.register import Entry

CUSTOMER = "Зыкзволог"                                    # an invented company in Cyrillic


class _Nothing:
    inner = None

    def hit(self, a, b):
        return False


def _names(text, rule=proposed._russian_case_candidates):
    return [text[a:b] for a, b, _ in rule(text, _Nothing())]


def test_the_cases_of_a_russian_word():
    assert register.russian_cases("Сергей") == ("Сергея", "Сергею", "Сергея", "Сергеем", "Сергее")
    assert register.russian_cases("Ольга") == ("Ольги", "Ольге", "Ольгу", "Ольгой", "Ольге")
    assert register.russian_cases("Пётр")[1] == "Петру" and register.russian_cases("Павел")[3] == "Павлом"
    assert register.russian_cases("Peter") == () and register.russian_cases("Ян") == ()


def test_a_first_name_in_a_case_is_found_with_and_without_a_capital():
    assert _names("мы с сергеем посмотрели, а Сергею надо доступ, петр придет") == ["сергеем", "Сергею", "петр"]
    assert _names("Мы с Сергеем Врзлбрмом посмотрели") == ["Сергеем Врзлбрмом"]
    assert _names("это у Врзлбрма Сергея Петровича есть") == ["Врзлбрма Сергея Петровича"]


def test_a_name_that_is_also_a_word_needs_a_capital_inside_a_sentence():
    assert _names("роман читать не надо, света нет, марки машин и кости. Вера в успех есть") == []
    assert _names("а с Верой мы говорили") == ["Верой"]


def test_a_first_name_that_is_a_word_is_found_before_a_verb_of_saying():
    assert _names("peter said it is done, mark hat gesagt nein", proposed._spoken_first_name_candidates) == \
        ["peter", "mark"]
    assert _names("mark the line, we will peter out", proposed._spoken_first_name_candidates) == []


@pytest.mark.parametrize("text", ["из зыкзволога", "в Зыкзвологе", "ЗЫКЗВОЛОГ", "с зыкзвологом", "Зыкзволог"])
def test_a_registered_cyrillic_form_is_found_in_every_case_and_letter_case(text):
    forms = register.forms_for_matching([Entry(code="CUST-Q7M4", kind="CUST", form=CUSTOMER, added="2026-12-14", status="active")])
    spans = matcher.Matcher(forms).find(text)
    assert [text[s.start:s.end] for s in spans] == [text.split()[-1]]


def test_one_person_keeps_one_number_through_the_cases(tmp_path, monkeypatch):
    monkeypatch.setenv("AWB_LAPTOP_HOME", str(tmp_path / "home"))
    laptop.init()
    register.add(laptop.register_path(), "CUST-Q7M4", "CUST", CUSTOMER)
    source = tmp_path / "call.txt"
    source.write_text("мы с Сергеем Врзлбрмом из зыкзволога смотрели ECS, у Врзлбрма есть доступ, Сергею напишу\n",
                      encoding="utf-8")
    run([source], "tcp-q7m4", "docs", tmp_path / "out", say=lambda *a: None)
    clean = (tmp_path / "out" / "call.clean.md").read_text(encoding="utf-8")
    assert clean.split("\n")[0] == ("мы с [person 1] из CUST-Q7M4 смотрели ECS, у [person 1] есть доступ, "
                                    "[person 1] напишу")
