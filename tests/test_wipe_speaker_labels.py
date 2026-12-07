"""Ask 2026-12-07-tcp-7zmx-1: numbered speaker labels are no names.

A training transcript carried its speakers as three letters and a digit on a line of their own (four trainees, the
same three letters and the digits 1 to 4). The intake wiped the letters as a person and kept the digit, so every
label read `[person 1]1`, `[person 1]2` and the trainees could no longer be told apart. The letters were a first
name of rules/first-names.txt: the lone first name rule read the word before the digit as a name. A learned form or
the abbreviation of a wiped company in the same place did the same. A label repeated with other digits on lines of
its own is a label; a name glued to a digit in a host name stays wiped. Names come from tests/fixtures.py.
"""
from __future__ import annotations

from awb.intake.wipe import runstate as rs
from tests import fixtures as fx

BODY = ("We set up the VPC and the subnet now.", "Okay, I see it in the console.", "Please share the screen again.")


def _transcript(prefix: str, rounds: int = 3) -> str:
    return "".join("%s%d\n00:%02d:10 %s\n" % (prefix, i % 4 + 1, i, BODY[i % 3]) for i in range(4 * rounds))


def _wiped(*texts: str) -> list[list[str]]:
    state = rs.WipeState()
    for t in texts:
        rs.learn(state, t, [], [])
    return [[t[w.start:w.end] for w in rs.collect(t, [], state)] for t in texts]


def test_numbered_labels_of_a_first_name_stay():
    (wiped,) = _wiped(_transcript(fx.LABEL_PREFIX))
    assert wiped == []


def test_numbered_labels_with_a_colon_or_a_longer_first_name_stay():
    text = _transcript(fx.MEETING_FIRSTS[5]).replace("\n00:", ":\n00:")
    (wiped,) = _wiped(text)
    assert wiped == []


def test_numbered_labels_of_a_learned_surname_or_a_company_short_stay():
    last = fx.PLANTED_PERSON.split()[1]
    seed = "Ansprechpartner: %s\nDas Angebot kommt von %s.\n" % (fx.PLANTED_PERSON, fx.SECOND_COMPANY)
    for prefix in (last, fx.SECOND_COMPANY_SHORT):
        _, wiped = _wiped(seed, _transcript(prefix))
        assert wiped == [], prefix


def test_a_first_name_in_prose_and_a_name_in_a_host_still_go():
    last = fx.PLANTED_PERSON.split()[1]
    text = (_transcript(fx.LABEL_PREFIX)
            + "Gestern hat %s die Firewall gebaut.\n" % fx.MEETING_FIRSTS[5]
            + "Ansprechpartner: %s\nDer Server srv-%s-01 läuft.\n%s01\n" % (fx.PLANTED_PERSON, last.lower(), last))
    (wiped,) = _wiped(text)
    joined = " ".join(wiped)
    assert fx.MEETING_FIRSTS[5] in wiped
    assert last.lower() in joined.lower().replace(last, "", 1)   # the host name piece
    assert wiped.count(last) == 1   # the one lone line of a learned name glued to a digit
    assert fx.LABEL_PREFIX not in wiped


def test_a_first_name_at_a_line_start_after_a_sentence_line_goes():
    # follow-up of ask 2026-12-07-tcp-7zmx-1: the end of the line before ("fertig." and its line break) read as a
    # name glued to an identifier (Jonas.Vrelkam), so a first name opening the next line stayed
    first = fx.MEETING_FIRSTS[5]
    text = "Wir sind fertig.\n%s hat die Firewall gebaut.\n" % first
    (wiped,) = _wiped(text)
    assert wiped == [first]
    (wiped,) = _wiped("Okay, done.\n%s, can you share the screen?\n" % first)
    assert wiped == [first]


def test_a_first_name_glued_by_a_dot_stays_a_piece_of_an_identifier():
    (wiped,) = _wiped("the login is admin.%s for the console.\n" % fx.MEETING_FIRSTS[5])
    assert fx.MEETING_FIRSTS[5] not in wiped


def test_a_first_name_after_a_greeting_comma_on_its_own_line_goes():
    first, second = fx.MEETING_FIRSTS[5], fx.MEETING_FIRSTS[6]
    text = "Speaker 1\nGood morning, %s.\nSpeaker 2\nMorning, %s. Shall we start?\n" % (first, second)
    (wiped,) = _wiped(text)
    assert wiped == [first, second]


def test_a_numbered_label_after_thanks_or_above_a_role_line_stays():
    # redo of F-IXBX, ask 2026-12-07-tcp-7zmx-1: "Thank you." and a blank line read as a sign-off, so the label below
    # it was wiped as the signer; a label above a role line read as a lone name. No rule wipes such a label now.
    text = "".join("%s%d\n%s\nThank you.\n\n" % (fx.LABEL_PREFIX, i % 4 + 1, BODY[i % 3]) for i in range(8))
    text += "%s3\nSecurity Architect at the partner\n" % fx.LABEL_PREFIX
    (wiped,) = _wiped(text)
    assert wiped == []


def test_a_signer_after_thanks_still_goes_beside_numbered_labels():
    first = fx.MEETING_FIRSTS[5]
    text = _transcript(fx.LABEL_PREFIX) + "Thank you.\n\n%s\n" % first
    (wiped,) = _wiped(text)
    assert wiped == [first]
