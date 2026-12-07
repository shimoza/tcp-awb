"""A person greeted or thanked by name in a transcript is wiped, also when the name is on no list.

After the redo of a transcript (ask 2026-12-07-tcp-7zmx-1) a first name stood on in a speaker's greeting, because
the name is not in rules/first-names.txt and the salutation rule reads a greeting only at the start of a line: a time
stamp, a speaker label or a short word before it, or a greeting the rule does not know (Morning, Danke, Thank you very
much, Welcome), left the name. One capitalised word right after a greeting and a comma that ends the clause is the
person spoken to, unless it is a known word, a word of the dictionary, vendor or technical lists, a code or a generic
addressee. The names come from tests/fixtures.py.
"""
from __future__ import annotations

import pytest

from awb.intake.wipe import runstate as rs
from tests import fixtures as fx

NAME = fx.GREETED_FIRST


def _wiped(text: str) -> list[str]:
    state = rs.WipeState()
    rs.learn(state, text, [], [])
    return [text[w.start:w.end] for w in rs.collect(text, [], state)]


def _reply(line: str) -> str:
    return "00:00:10 we start now with the network.\n%s\n00:02:10 let us begin with the subnet.\n" % line


@pytest.mark.parametrize("line", [
    "00:01:10 Good morning, %s.",
    "[00:01:10] Good morning, %s!",
    "okay. Good morning, %s.",
    "Morning, %s.",
    "Danke, %s!",
    "Thank you very much, %s.",
    "Welcome, %s.",
    "Hello, %s, can you share the screen?",
    "Hi, %s",
    "Good morning, %s. How are you?",
])
def test_an_unlisted_name_after_a_greeting_goes(line):
    wiped = _wiped(_reply(line % NAME))
    assert any(NAME in v for v in wiped)


@pytest.mark.parametrize("word", ["everyone", "Team", "World", "Kubernetes", "Okay", "Sure", "Terraform", "zusammen",
                                  "CUST-Q7M4", "VPC"])
def test_a_known_word_or_an_addressee_after_a_greeting_stays(word):
    for line in ("00:01:10 Good morning, %s.", "Danke, %s!", "Morning, %s."):
        text = _reply(line % word)
        assert not any(word in v for v in _wiped(text)), line


def test_a_greeting_before_a_sentence_takes_no_word_of_it():
    text = _reply("00:01:10 Hello, Brief question about the VPC.")
    assert _wiped(text) == []
