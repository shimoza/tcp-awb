"""The answer forms of a small local model that `awb clean --llm` reads (the owner's measure of 2026-12-23: Llama 3.2
3B gave no usable list for 41 of 66 pieces). No such model runs on this host: the answers below are the recorded
shapes of small model answers, rebuilt with the invented names of tests/fixtures.py. A plain "none" is an empty
list, one name per line is a second form next to the JSON list, the kind may come in the model's own word and the
prompt is short and carries one example.
"""
from __future__ import annotations

import io
import json

import pytest

from awb import cleanlm
from tests import fixtures as fx

PERSON = " ".join((fx.MEETING_FIRSTS[0], fx.MEETING_LASTS[0]))
COMPANY = fx.MEETING_COMPANIES[0]
BRAND = fx.MEETING_BRANDS[1]
PLACE = fx.MEETING_PLACES[0]

P = {"text": PERSON, "kind": "person"}
C = {"text": COMPANY, "kind": "company"}
B = {"text": BRAND, "kind": "company"}
L = {"text": PLACE, "kind": "place"}


@pytest.mark.parametrize("answer", [
    "None", "none.", "NONE", "No names.", "No names found.", "No names in this text.", "keine Namen gefunden", "Keine.",
    "Нет имён.", "\"none\"", "n/a", "Nothing.",
])
def test_a_plain_none_is_an_empty_list_and_no_missed_piece(answer):
    assert cleanlm.parse_spans(answer) == []


@pytest.mark.parametrize("answer", [
    "There are no names in this text about %s." % BRAND,        # goes on about a word that may be a name
    "there are no names",                                      # pinned as a missed piece since B-051
    "I cannot help with that.",
    "The text is about a firewall migration and a backup.",
    "No names, but %s is mentioned twice in the second paragraph of the text and may be one." % BRAND,
    PERSON,                                                     # one bare line without a kind is no list
    "3",
    "",
])
def test_an_answer_that_says_neither_names_nor_none_stays_a_missed_piece(answer):
    assert cleanlm.parse_spans(answer) is None


@pytest.mark.parametrize("answer, spans", [
    ("person: %s\ncompany: %s\nplace: %s" % (PERSON, COMPANY, PLACE), [P, C, L]),
    ("Here are the names:\n- %s (person)\n- %s (company)\n* %s - place" % (PERSON, COMPANY, PLACE), [P, C, L]),
    ("1. %s: person\n2. %s | organization\n3. %s, location" % (PERSON, COMPANY, PLACE), [P, C, L]),
    ("Persons:\n1. %s\nCompanies:\n1. %s\nPlaces:\nNone" % (PERSON, COMPANY), [P, C]),
    ("**Person:** %s\n**Firma:** %s\n**Ort:** %s" % (PERSON, BRAND, PLACE), [P, B, L]),
    ("person: %s\ncompany: none\nplace: none" % PERSON, [P]),
    ("person: none\ncompany: none\nplace: none", []),
    ("%s\n%s" % (PERSON, PLACE), [P, dict(L, kind="person")]),  # bare lines: a person, the pass checks the rest
    ("Sure, here is the list.\n- %s" % PERSON, [P]),
])
def test_one_name_per_line_is_read_as_the_second_form(answer, spans):
    assert cleanlm.parse_spans(answer) == spans


@pytest.mark.parametrize("answer, spans", [
    (json.dumps([PERSON, BRAND]), [P, dict(B, kind="person")]),
    (json.dumps({"persons": [PERSON], "companies": [COMPANY], "places": []}), [P, C]),
    (json.dumps({"person": PERSON, "place": PLACE}), [P, L]),
    (json.dumps([{"name": COMPANY, "type": "ORGANIZATION"}, {"entity": PLACE, "label": "LOC"}]), [C, L]),
    (json.dumps([{"text": PERSON, "kind": "Person"}, {"text": PLACE, "kind": "Location"}]), [P, L]),
    (json.dumps([{"text": PERSON}]), [P]),
    (json.dumps([{"text": "VPN", "kind": "product"}, {"text": PERSON, "kind": "person"}]), [P]),
    (json.dumps({"names": [{"text": COMPANY, "kind": "company"}]}), [C]),
])
def test_a_json_answer_in_the_shape_of_the_model_is_read(answer, spans):
    assert cleanlm.parse_spans(answer) == spans


def test_the_forms_of_before_are_read_as_before():
    whole = json.dumps([P, C])
    assert cleanlm.parse_spans(whole) == [P, C]
    assert cleanlm.parse_spans("```json\n%s\n```" % whole) == [P, C]
    assert cleanlm.parse_spans(whole[:-12]) == [P]             # cut off inside the second object
    assert cleanlm.parse_spans("[]") == []
    assert cleanlm.parse_spans(json.dumps({"spans": [L]})) == [L]


def test_the_prompt_is_short_and_carries_one_example():
    prompt = cleanlm.PROMPT
    assert len(prompt) < 900
    assert prompt.count("Example text:") == 1 and prompt.count("Example answer:") == 1
    example = prompt.split("Example answer:", 1)[1].strip()
    spans = cleanlm.parse_spans(example)
    assert spans and {s["kind"] for s in spans} == set(cleanlm.KINDS)
    text = prompt.split("Example text:", 1)[1].split("Example answer:", 1)[0]
    assert all(s["text"] in text for s in spans)
    for must in ("[person 1]", "[owner]", "[secret]", "CUST-", "[]", "JSON"):
        assert must in prompt


class _Answer(io.BytesIO):
    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False


def _model(monkeypatch, answers):
    m = cleanlm.Model("http://127.0.0.1:9/v1/chat/completions", "a-model", 1.0)
    left = list(answers)

    def opened(req, timeout=None):
        return _Answer(json.dumps({"choices": [{"message": {"content": left.pop(0)}}]}).encode())
    monkeypatch.setattr(m.opener, "open", opened)
    return m


def test_a_none_answer_and_a_line_answer_cost_no_piece(monkeypatch):
    m = _model(monkeypatch, ["None", "- %s (person)\n- %s (place)" % (PERSON, PLACE)])
    assert m.ask("a piece") == []
    assert m.ask("another piece") == [P, L]
    assert m.sent == 2 and m.missed == 0 and not m.causes


def test_a_name_of_a_line_answer_is_taken_only_where_it_stands_and_a_term_never(monkeypatch):
    from awb.intake.engine import _Engine

    body = "Wir haben mit %s über das Backup und die Firewall gesprochen.\n" % PERSON
    answer = "- %s (person)\n- Firewall (company)\n- %s (company)" % (PERSON, COMPANY)
    m = _model(monkeypatch, [answer])
    out, counts, stats = cleanlm.model_pass(_Engine([]), body, "a.txt", m, {})
    assert PERSON not in out and "[person 1]" in out and "Firewall" in out and "Backup" in out
    assert counts == {"person": 1}
    assert stats["taken person"] == 1 and stats["public company"] == 1 and stats["absent company"] == 1
    assert stats["missed"] == 0
