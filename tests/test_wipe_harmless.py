"""The harmless text the wipe keeps (wipe-learn, 2026-11-28): calibration/redteam/wipe/cases_harmless.py, one case
per class of harmless text that became a token and a guard case next to each class and the rule behind each class.

Every case runs through the built intake with the harness of the wipe pack. A harmless case carries no value and
comes out without a wipe token; a guard case plants a name or a phone number in the same shape, which must be
unreadable in every output. Every name comes from tests/fixtures.py through the case module; the numbers are
invented. Nothing here prints a planted value.
"""
from __future__ import annotations

import pytest

from awb import patterns, wipe
from calibration.redteam.wipe import harness as wipe_harness
from tests import fixtures as fx

MODULE = wipe_harness.module_path("harmless")
CASES = {c["id"]: c for c in wipe_harness.load_cases(MODULE)}
CLASSES = ("number-label", "noun-compound", "word-lists")


def _phones(text: str) -> list[str]:
    return [text[s.start:s.end] for s in patterns.find_structured(text) if s.cls == "phone"]


# --------------------------------------------------------------------------- the module


def test_the_harmless_module_is_no_dimension_and_every_case_names_its_class():
    assert "harmless" not in wipe_harness.DIMENSIONS
    assert CASES
    for c in CASES.values():
        assert {"id", "class", "carrier", "values", "keep", "build"} <= set(c)
        assert c["class"] in CLASSES and c["keep"]
        # a harmless case plants nothing and asks for no token; a guard case plants a value
        assert (c.get("tokens") is False) == (not c["values"]), c["id"]


def test_every_class_of_the_module_has_a_harmless_case_and_a_guard_or_is_a_word_list():
    for cls in {c["class"] for c in CASES.values()}:
        cases = [c for c in CASES.values() if c["class"] == cls]
        assert any(not c["values"] for c in cases), cls
        assert cls == "word-lists" or any(c["values"] for c in cases), cls


def test_expected_lists_the_harmless_module_with_every_case_clean():
    from calibration.redteam import harness

    path = MODULE.parents[1] / "EXPECTED.md"
    assert "\n## wipe-harmless\n" in path.read_text(encoding="utf-8")
    assert harness.expected_ids(path, "wipe-harmless") == {"none"}


@pytest.mark.parametrize("cid", sorted(CASES))
def test_a_harmless_case_keeps_its_text_and_a_guard_case_wipes_its_value(cid, tmp_path):
    case = CASES[cid]
    entry = wipe_harness.run_case(case, tmp_path)
    rec = entry["run"]
    assert rec["error"] is None and not rec["withheld"]
    assert sorted({l["value"] for l in rec["leaks"]}) == [], "a planted value is readable"
    assert [l["term"] for l in rec["losses"]] == [], "a harmless term became a token"
    if case.get("tokens") is False:
        assert rec["tokens"] == {}, "a harmless case carries a wipe token"


# --------------------------------------------------------------------------- number-label (awb/patterns.py)


@pytest.mark.parametrize("line", [
    "Artikelnummer 4711 0815 12",
    "Bestellnummer: 0151 2345678",
    "Kostenstelle 030 4455 6677",
    "Rechnung %s 0221 334455 ist offen." % "Nr.",
    "Order number: 0171 5550123",
    "Part no. 0221 334455, lot 089 123 456 78",
    "SKU 0711 223344",
    "Bestellung 0171 5550123 / 0172 5550124",
])
def test_a_number_after_the_label_of_another_kind_of_number_is_no_phone_number(line):
    assert _phones(line) == []


@pytest.mark.parametrize("line,number", [
    ("Telefon 030 5550 1234", "030 5550 1234"),
    ("Tel.: 0171 5550123", "0171 5550123"),
    ("Rückruf unter 069 5550 5678", "069 5550 5678"),
    ("Hotline 0800 5550 199", "0800 5550 199"),
    ("Servicenummer 0800 5550 199", "0800 5550 199"),
    ("Telefonnummer 030 5550 1234", "030 5550 1234"),
    ("Bestellung telefonisch unter 0171 5550123", "0171 5550123"),
    ("Artikelnummer 0171 5550123 (mobil)", "0171 5550123"),
    ("Kundennummer 4711, erreichbar unter 0171 5550123", "0171 5550123"),
    ("Kundennummer 4711 Tel 030 5550 1234", "030 5550 1234"),
    ("Zimmer 12, 030 5550 1234", "030 5550 1234"),
    ("Nummer 0171 5550123", "0171 5550123"),
])
def test_a_phone_word_near_the_number_or_no_label_keeps_it_a_phone_number(line, number):
    assert _phones(line) == [number]


@pytest.mark.parametrize("line", [
    "Seriennummer +49 30 5550 1234",
    "Seriennummer 0049 30 5550 1234",
    "Artikelnummer (030) 5550 1234",
])
def test_an_international_or_bracketed_number_stays_a_phone_number_after_any_label(line):
    assert len(_phones(line)) == 1


def test_a_phone_word_after_the_number_counts_only_when_no_number_of_its_own_follows_it():
    assert _phones("Artikelnummer 4711 0815 12, Telefon 030 5550 1234.") == ["030 5550 1234"]
    assert _phones("Kostenstelle 030 4455 6677, Fax 030 5550 1299") == ["030 5550 1299"]
    assert _phones("Auftrag 0171 5550123, Rückruf erbeten") == ["0171 5550123"]
    # in a sanitised copy the phone number is its placeholder: the labelled number in front stays as written
    assert _phones("Artikelnummer 4711 0815 12, Telefon PHONE-Q7M4.") == []


def test_a_table_column_under_a_number_header_holds_no_phone_number_and_a_phone_column_does():
    table = ("| Artikelnummer | Telefon |\n| --- | --- |\n| 0621 112233 | 030 5550 1234 |\n"
             "| 0621 112234 | 0171 5550123 |\n")
    assert _phones(table) == ["030 5550 1234", "0171 5550123"]
    assert _phones("| Order number | Qty |\n| --- | --- |\n| 0171 5550123 | 4 |\n") == []
    # the bare header Number says nothing about the kind and a cell that carries words in front is not judged
    assert _phones("| Name | Number |\n| --- | --- |\n| a | 0171 5550123 |\n") == ["0171 5550123"]


def test_a_placeholder_of_a_sanitised_copy_in_the_next_cell_is_no_phone_word():
    row = "| Artikelnummer | Telefon |\n| --- | --- |\n| 0621 112233 | PHONE-Q7M4 |\n"
    assert _phones(row) == []


def test_the_phone_word_reads_tel_at_a_word_start_only():
    assert patterns._PHONE_CUE_RE.search("Tel.") and patterns._PHONE_CUE_RE.search("Mobiltelefon")
    assert not patterns._PHONE_CUE_RE.search("Bestellnummer") and not patterns._PHONE_CUE_RE.search("Kostenstelle")
    assert patterns._number_label("Artikelnummer") and patterns._number_label("SKU")
    assert not patterns._number_label("Telefonnummer") and not patterns._number_label("Nummer")
    assert not patterns._number_label("Rufnummer")


# --------------------------------------------------------------------------- noun-compound (awb/intake/wipe)


def _j(*words: str) -> str:
    """Public terms and harmless words joined at run time: the source carries no run of capitalised words that is
    not from the fixtures (tests/test_self_clean.py)."""
    return " ".join(words)


KSM = _j("Kernel", "Samepage", "Merging")


def _wiped(text: str) -> list[str]:
    return wipe.wipe_values(text, [])


@pytest.mark.parametrize("word", [
    "Kundenportal", "Schutzbedarf", "Tarifverwaltung", "Lieferantenportal", "Lagerleitstand", "Auftragseingang",
    "Mengenübersicht", "Datenablage", "Zollabwicklung", "Architekturboard",
])
def test_a_compound_of_known_german_parts_is_a_noun(word):
    assert wipe._noun_compound(word)


def test_a_compound_shaped_surname_or_place_is_no_noun():
    for name in fx.COMPOUND_SURNAMES + (fx.COMPOUND_PLACE,):
        assert not wipe._noun_compound(name), "a name tail was read as a noun part"
    # an unknown word, a first name and a short word are no compound either
    for name in (fx.PLANTED_PERSON.split()[1], fx.LISTED_FIRST, fx.WORD_SURNAME, "Portal"):
        assert not wipe._noun_compound(name)


def test_a_noun_ending_alone_proves_nothing():
    # a surname may end in -ung: the planted one of the tables dimension of the pack stays a candidate under a header
    surname = "Qwertz" + "ung"
    assert not wipe._noun_compound(surname) and not wipe._noun_value(surname)
    assert surname in _wiped("| Task | Accountable |\n| --- | --- |\n| Migration | %s |\n" % surname)


def test_a_place_name_opener_never_opens_a_compound():
    assert wipe._noun_compound("Datenportal")
    assert not wipe._noun_compound("Westerdaten") and not wipe._noun_compound("Nordportal")


def test_a_part_of_the_section_compound_parts_is_no_known_word_alone():
    assert "zoll" in wipe._COMPOUND_PARTS and "zoll" not in wipe._GERMAN_KNOWN
    assert not wipe._known_word("Zoll")
    assert wipe._noun_compound("Zollabwicklung")


def test_a_noun_value_needs_a_noun_by_shape_and_no_first_name_or_unknown_word():
    assert wipe._noun_value("Lagerleitstand, Schichtführung")
    assert wipe._noun_value("Lieferantenportal")
    last = fx.PLANTED_PERSON.split()[1]
    assert not wipe._noun_value("%s, Schichtführung" % last)
    assert not wipe._noun_value("%s Lieferantenportal" % fx.LISTED_FIRST)
    assert not wipe._noun_value(fx.PLANTED_PERSON)


def test_german_nouns_in_name_slots_stay_and_a_name_in_the_same_slot_is_wiped():
    last = fx.PLANTED_PERSON.split()[1]
    text = ("Name: Lieferantenportal\nAutor: Tarifverwaltung\nAutor: %s\n\n## Mengenübersicht\n\n## %s\n\n"
            "%s stehen Lagerleitstand, Schichtführung bereit.\n" % (last, last, _j("Für", "Rückfragen")))
    wiped = _wiped(text)
    assert last in wiped
    for term in ("Lieferantenportal", "Tarifverwaltung", "Mengenübersicht", "Lagerleitstand, Schichtführung"):
        assert term not in wiped


def test_a_strong_rule_is_not_judged_by_the_shape_of_the_word():
    # a title, a salutation and a legal form are stronger than the shape: the word after them stays a candidate
    titled = "Sehr geehrter %s, anbei das Angebot.\n" % _j("Herr", "Lieferantenportal")
    assert any("Lieferantenportal" in v for v in _wiped(titled))
    formed = "heute läuft der Vertrag mit der %s aus.\n" % _j("Tarifverwaltung", "GmbH")
    assert any("Tarifverwaltung" in v for v in _wiped(formed))


def test_a_spared_candidate_is_remembered_with_its_reason_and_without_its_value():
    state = wipe.WipeState()
    assert wipe.collect("Autor: Tarifverwaltung\n", [], state) == []
    assert list(state.spared.values()) == [(wipe.SPARED_NOUN, "label")]
    assert "tarifverwaltung" not in repr(state.spared).casefold()


# --------------------------------------------------------------------------- word-lists (rules/)


def test_public_product_words_are_technical_terms_and_no_names():
    for term in ("PgBouncer", "Catalina", "Patroni", "Quarkus", "Liquibase", "Terragrunt", KSM):
        assert term.casefold() in wipe._TECH_TERMS, term
    text = "%s stays off.\n%s on port 8080.\nPgBouncer runs in front.\n" % (KSM, _j("Starting", "Tomcat", "Catalina"))
    assert _wiped(text) == []


def test_russian_department_words_in_the_genitive_are_known_words():
    assert _wiped("Отдел Закупок согласует лицензии. Служба Эксплуатации готовит регламент.\n") == []


def test_no_word_of_the_german_and_russian_lists_is_a_first_name_of_the_list():
    # a first name always stays a candidate: the lists that make a word known never carry one, the section
    # compound-parts included
    for name in ("known-words-ru.txt", "known-words-de.txt"):
        words = {line.strip().casefold() for line in (patterns.RULES_DIR / name).read_text(encoding="utf-8").splitlines()
                 if line.strip() and not line.startswith("#")}
        assert len(words) > 400 and not words & wipe._FIRST_NAMES, name
