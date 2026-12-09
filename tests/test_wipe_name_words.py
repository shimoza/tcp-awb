"""Ask 2026-12-08-tcp-7zmx-1: plain words that are also names are no names.

The redo of a PDF of training notes wiped two forms of a common English verb, a capitalised table header, the plural
of a service abbreviation and an open-source product that shares a first name. Four causes: rules/common-words.txt
leaves out every word the Moby lists also hold as a name or a place, so a lower-case verb counted as a word no list
knows ("we can VERB" read as a first name and a surname) and the learned form then spread over the whole run; the run
rule took that kind of word capitalised at a cell start; the plural of an abbreviation of rules/stop-words.txt was no
technical word; a first name in a list of products was a lone first name. These tests run the rules over invented
texts of the same shapes; every person in them comes from tests/fixtures.py, and each case has a real invented name in
the same place that is still wiped.
"""
from __future__ import annotations

from awb.intake.wipe import lexicon, proposed
from awb.intake.wipe import runstate as rs
from tests import fixtures as fx


def _run(*texts: str) -> list[list[str]]:
    """Learn every text like one import run, then wipe each: the wiped values of each text."""
    state = rs.WipeState()
    for t in texts:
        rs.learn(state, t, [], [])
    return [[t[w.start:w.end] for w in rs.collect(t, [], state)] for t in texts]


FIRST, LAST = fx.FIRST_LAST.split()


def test_name_words_list_is_loaded_and_holds_no_first_name():
    assert len(lexicon._NAME_WORDS) > 1000
    assert {"amend", "born", "care"} <= lexicon._NAME_WORDS
    assert not lexicon._NAME_WORDS & lexicon._FIRST_NAMES


def test_lower_case_verb_after_can_is_no_person_and_teaches_no_form():
    transcript = "yeah so we can amend the offer there. they don't know how to amend, which is strange.\n"
    notes = "the provider had to decide how to amend slices. The platform amends all of them at once.\n"
    assert _run(transcript, notes) == [[], []]


def test_lower_case_person_in_the_same_place_still_goes_everywhere():
    transcript = "yeah so we spoke to %s %s there.\n" % (FIRST.casefold(), LAST.casefold())
    notes = "the provider asked %s about slices.\n" % LAST.casefold()
    one, two = _run(transcript, notes)
    assert one == ["%s %s" % (FIRST.casefold(), LAST.casefold())]
    assert two == [LAST.casefold()]


def test_surname_that_is_a_verb_is_matched_capitalised_only():
    first = "Herr %s hat das Angebot geprüft.\n" % fx.PLAIN_WORD_SURNAME
    second = ("We cannot %s on the price. Wir warten auf %s und die Freigabe.\n"
              % (fx.PLAIN_WORD_SURNAME.casefold(), fx.PLAIN_WORD_SURNAME))
    one, two = _run(first, second)
    assert any(fx.PLAIN_WORD_SURNAME in v for v in one)
    assert two == [fx.PLAIN_WORD_SURNAME]


_TABLE = "Table 2\n\n Generation                                    %s on\n\n Skylake 6151 3.0 GHz   older sizes\n"


def test_table_header_word_that_is_also_a_name_stays():
    assert _run(_TABLE % "Born") == [[]]


def test_invented_surname_in_the_same_header_cell_still_goes():
    assert _run(_TABLE % fx.MEETING_LASTS[1]) == [[fx.MEETING_LASTS[1]]]


def test_plural_of_a_listed_mixed_case_abbreviation_is_technical():
    assert lexicon._technical_word("TaurusDBs")
    assert _run("Instances cannot move between TaurusDBs or the public pool.\n") == [[]]


def test_plural_of_an_unknown_mixed_case_word_still_goes():
    brand = fx.MEETING_BRANDS[0] + "DBs"
    assert not lexicon._technical_word(brand)
    assert not lexicon._technical_word(fx.MEETING_FIRSTS[1] + "s")
    assert _run("Instances cannot move between %s or the public pool.\n" % brand) == [[brand]]


_ZOO = ("the managed Hadoop service wraps the open source zoo:\n  HDFS, YARN, Spark, Flink, Kafka, Hive, Presto, Hudi, ClickHouse, "
        "%s, Impala, Kudu, Ranger, ZooKeeper and more.\n")


def test_first_name_as_an_item_of_a_product_list_stays():
    product = fx.MEETING_FIRSTS[7]
    assert product.casefold() in lexicon._FIRST_NAMES
    assert _run(_ZOO % product) == [[]]


def test_person_with_surname_in_the_same_product_list_slot_still_goes():
    person = "%s %s" % (fx.MEETING_FIRSTS[7], fx.MEETING_LASTS[7])
    assert _run(_ZOO % person) == [[person]]


def test_list_of_first_names_still_goes():
    text = "The workshop had guests:\n  %s came.\n" % ", ".join(fx.MEETING_FIRSTS[1:6])
    assert _run(text) == [list(fx.MEETING_FIRSTS[1:6])]


def test_first_name_in_prose_next_to_one_product_still_goes():
    text = "We moved Kafka, %s and the logs to the new cluster.\n" % fx.MEETING_FIRSTS[7]
    assert not proposed._product_list_item(text, text.index(fx.MEETING_FIRSTS[7]),
                                           text.index(fx.MEETING_FIRSTS[7]) + len(fx.MEETING_FIRSTS[7]))
    assert fx.MEETING_FIRSTS[7] in _run(text)[0]
