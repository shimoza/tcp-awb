"""A person asked by name at the end of a question in a transcript is wiped, also a nickname no list holds.

Ask 2026-12-21-tcp-bqxi-1: in a call transcript one speaker asked another "Anything from your end, NAME?" and the short
nickname stood on in the copy, because the vocative and greeting rules read a name only after a greeting or thanks.
One capitalised word after a comma that closes a question is the person asked, unless it is a known word, a word of
the dictionary, vendor or technical lists, a code or a generic addressee. The names come from tests/fixtures.py.
"""
from __future__ import annotations

import pytest

from awb.intake.wipe import runstate as rs
from tests import fixtures as fx

NAMES = (fx.GREETED_FIRST,) + fx.MEETING_NICKNAMES


def _wiped(text: str) -> list[str]:
    state = rs.WipeState()
    rs.learn(state, text, [], [])
    return [text[w.start:w.end] for w in rs.collect(text, [], state)]


def _call(line: str) -> str:
    return "Cust1: we start now with the network.\n%s\nCust2: let us begin with the subnet.\n" % line


@pytest.mark.parametrize("name", NAMES)
@pytest.mark.parametrize("line", [
    "Cust1: Anything from your end, %s?",
    "Cust1: What do you think, %s ?",
    "00:41:10 Cust1: Can you hear me, %s?",
    "Cust1: Was meinst du, %s?",
    "Cust1: okay, any questions from your side, %s? Then we close.",
])
def test_a_name_that_closes_a_question_goes(line, name):
    assert any(name in v for v in _wiped(_call(line % name)))


@pytest.mark.parametrize("word", ["everyone", "Team", "Kubernetes", "Terraform", "zusammen", "CUST-Q7M4", "VPC",
                                  "Okay", "Azure", "Right"])
def test_a_known_word_or_an_addressee_that_closes_a_question_stays(word):
    for line in ("Cust1: Anything from your end, %s?", "Cust1: Do we use the VPC, %s?"):
        assert not any(word in v for v in _wiped(_call(line % word))), line
