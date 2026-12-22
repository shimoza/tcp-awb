"""A large source package on the path without --trusted (B-141): the intake reads it in minutes. The count of the
names left in data literals is skipped for a large copy and the private report says so, the reading view of the
patterns and the rule of speaker labels cost a line of blanks (a code file as the rules read it) no more than a line
of words, and every reader of a code copy gets the literal pieces of that copy computed once. The wipe takes out
exactly what it took out before.

Every name is an invented fixture name (tests/fixtures.py); the package is the one of tests/test_intake_trusted_fast.py.
"""
from __future__ import annotations

import random
import re
import time
from collections import Counter

import pytest

from awb import intake, patterns
from awb.extract import text as extract_text
from awb.intake.wipe import proposed
from tests import fixtures as fx
from tests import test_intake_trusted_fast as tf

SURNAME = fx.SECOND_LAST                 # no list knows it
BEFORE = "did not finish in 30 min (its 1496 small members alone: 403 s)"
"""The same package on main before B-141, on the build machine (two cores)."""


def _code_file(tmp_path):
    code = tmp_path / "export.py"
    code.write_text('q = "SELECT a FROM t WHERE c = 1"\n'
                    'v = "CREATE VIEW Herr %s AS SELECT a FROM t"\n' % SURNAME, encoding="utf-8")
    return code


def _copy(home, res) -> str:
    (out,) = res.outputs
    return re.sub(r"F-[A-Z0-9]{4}", "F-X", out.read_text(encoding="utf-8"))


# --------------------------------------------------------------------------- left in data


def test_a_copy_above_the_size_gets_no_count_of_left_in_data_and_the_private_report_says_so(home, tmp_path,
                                                                                         monkeypatch):
    res = intake.run([_code_file(tmp_path)], fx.CUSTOMER_CODE, home)
    counted = _copy(home, res)
    assert "left in data: 1 guessed name(s)" in res.private_report.read_text(encoding="utf-8")
    monkeypatch.setattr(intake, "LEFT_IN_DATA_MAX", 40)
    counts = []
    monkeypatch.setattr(intake._extract_text, "data_literals", lambda *a: counts.append(a) or "")
    res = intake.run([_code_file(tmp_path)], fx.CUSTOMER_CODE, home)
    private = res.private_report.read_text(encoding="utf-8")
    assert "left in data: not counted, the copy has more than 40 characters" in private
    assert "left in data: 1" not in private and not counts, "the data literals were not read again"
    public = (home.outbox / fx.CUSTOMER_CODE / "intake-report.md").read_text(encoding="utf-8")
    assert "left in data" not in public
    assert _copy(home, res) == counted, "the copy is the same"


def test_the_limit_of_left_in_data_is_above_a_usual_code_file():
    assert intake.LEFT_IN_DATA_MAX >= 50_000


# --------------------------------------------------------------------------- the literal pieces


def test_the_literal_pieces_of_a_code_copy_are_computed_once_for_all_its_readers(home, tmp_path, monkeypatch):
    seen: Counter = Counter()
    real = extract_text.code_segments

    def counted(text, profile):
        seen[(text, profile)] += 1
        return real(text, profile)
    monkeypatch.setattr(extract_text, "code_segments", counted)
    extract_text._literal_pieces.cache_clear()
    res = intake.run([_code_file(tmp_path)], fx.CUSTOMER_CODE, home)
    assert "left in data: 1 guessed name(s)" in res.private_report.read_text(encoding="utf-8")
    assert seen and max(seen.values()) == 1, sorted(seen.values())


def test_the_pieces_handed_in_give_the_views_the_pieces_computed_give():
    text = ('# owner of the export\nq = "SELECT a FROM t WHERE c = \'x\'"\n'
            'msg = "the run of the night starts at ten"\nk = {"user": "svc_backup"}\n')
    pieces = extract_text.literal_pieces(text, "py")
    assert isinstance(pieces, list) and pieces == list(extract_text.literal_pieces(text, "py"))
    pieces.append((0, 1, "code"))       # a caller's change never reaches the remembered pieces
    assert extract_text.literal_pieces(text, "py") != pieces
    pieces.pop()
    assert extract_text.mask_code(text, "py", pieces=pieces) == extract_text.mask_code(text, "py")
    assert extract_text.mask_code(text, "py", prose=True, pieces=pieces) == extract_text.mask_code(text, "py", True)
    assert extract_text.data_literals(text, "py", pieces) == extract_text.data_literals(text, "py")


# --------------------------------------------------------------------------- the view of the patterns


def test_the_cell_borders_of_the_view_are_the_spans_of_the_pattern():
    rnd = random.Random(141)
    alphabet = " \t*_`~|a1\n"
    for _ in range(20000):
        text = "".join(rnd.choice(alphabet) for _ in range(rnd.randint(0, 24)))
        assert list(patterns._cell_seps(text)) == [m.span() for m in patterns._CELL_SEP_RE.finditer(text)], text
    for text in ("| a | b |", "a ** | ** b", "a ***|*** b", "x\t|\ty", "|||", "a | b\n| c |", " " * 50 + "|"):
        assert list(patterns._cell_seps(text)) == [m.span() for m in patterns._CELL_SEP_RE.finditer(text)], text
    view, _ = patterns._view("+49 30 | 1234 5678 and DE89 | 3704 0044")
    assert view == "+49 30 1234 5678 and DE89 3704 0044"


@pytest.mark.wallclock
def test_a_line_of_blanks_costs_the_view_no_more_than_a_line_of_words():
    blanks = " " * 20000 + "\nmember: repo/a.json | b\n"
    started = time.monotonic()
    view, _ = patterns._view(blanks)
    took = time.monotonic() - started
    assert view == blanks.replace(" | ", " ")
    assert took < 1.0, "the view of 20000 blanks took %.2f s" % took


# --------------------------------------------------------------------------- the speaker rule


class _Open:
    def hit(self, a, b):
        return False


def test_the_lines_of_a_meeting_chat_are_the_matches_of_the_pattern():
    rnd = random.Random(1412)
    words = (" ", "  ", "\t", "\n", fx.MEETING_FIRSTS[1], fx.MEETING_LASTS[1], "10:30", "1:05:22", "AM", " pm", "x",
             "9", ":", "12:5", "\n\n")
    for _ in range(20000):
        text = "".join(rnd.choice(words) for _ in range(rnd.randint(0, 14)))
        want = [(m.span(), m.group("label")) for m in proposed._TEAMS_RE.finditer(text)]
        assert [(m.span(), m.group("label")) for m in proposed._teams_matches(text)] == want, text
    chat = "%s  10:02\nGuten Morgen zusammen.\n%s %s\t10:03 AM\nDer Plan steht.\n" % (
        fx.MEETING_FIRSTS[0], fx.MEETING_FIRSTS[1], fx.MEETING_LASTS[1])
    assert [m.group("label") for m in proposed._teams_matches(chat)] == [
        fx.MEETING_FIRSTS[0], "%s %s" % (fx.MEETING_FIRSTS[1], fx.MEETING_LASTS[1])]


@pytest.mark.wallclock
def test_a_line_of_blanks_costs_the_speaker_rule_no_more_than_a_line_of_words():
    text = " " * 20000 + "\nencoding: utf-8\nmember: repo/modules/rds/f0002.json\n"
    started = time.monotonic()
    assert proposed._speaker_candidates(text, _Open()) == []
    took = time.monotonic() - started
    assert took < 1.0, "the speaker rule on 20000 blanks took %.2f s" % took


def test_a_table_separator_is_the_line_of_the_pattern():
    rnd = random.Random(1413)
    for _ in range(20000):
        line = "".join(rnd.choice(" \t|:-x") for _ in range(rnd.randint(0, 16)))
        assert proposed._table_sep(line) == (proposed._TABLE_SEP_RE.match(line) is not None), line
    assert proposed._table_sep("| --- | :---: |") and not proposed._table_sep("| - | - |")


def test_a_reply_pattern_matches_only_where_its_word_stands():
    lines = ("Am 3. März 2026 um 10:12 schrieb %s <x@example.test>:" % fx.SECOND_PERSON,
             "On 3 Mar 2026 at 10:12, %s <x@example.test>\nwrote:" % fx.SECOND_PERSON,
             "%s написал:" % fx.CYRILLIC_PERSON,
             "%s wrote the following:" % fx.SECOND_PERSON,
             "Montag, 3. März 2026, %s <x@example.test>:" % fx.SECOND_PERSON)
    for (rx, needle), line in zip(proposed._REPLY_NEEDLES, lines):
        text = line + "\n> der Plan\n"
        assert rx.search(text) and needle.search(text), line
        assert proposed._reply_candidates(text, _Open()), line
        assert not needle.search(" " * 500 + "\n")


@pytest.mark.wallclock
def test_the_candidate_rules_read_a_line_of_100000_blanks_in_seconds():
    text = " " * 100000 + "\nencoding: utf-8\nmember: repo/data/rules.min.json\n"
    started = time.monotonic()
    for rule in proposed.PROPOSED_RULES:
        rule(text, _Open())
    took = time.monotonic() - started
    assert took < 15, "the candidate rules on 100000 blanks took %.1f s" % took


# --------------------------------------------------------------------------- the package


@pytest.mark.wallclock
@pytest.mark.lane   # five minutes against a bound of ten: beside the alone runs, never next to a full queue
@pytest.mark.long   # 1500 members and four of 1 to 2 MB without --trusted: the size of a partner's package is the proof
@pytest.mark.timeout(1200)   # the import takes up to ten minutes; the zip and the reading of the tree come on top
def test_a_package_of_1500_members_imports_without_trusted_in_under_ten_minutes(home, tmp_path, capsys):
    members = tf.timing_members()
    path = tf._zip(tmp_path / "package.zip", members)
    started = time.monotonic()
    res = intake.run([path], fx.CUSTOMER_CODE, home)
    took = time.monotonic() - started
    with capsys.disabled():
        print("\nwithout --trusted: %d text members (%.1f MB) in %.1f s; before B-141 %s" % (
            len(members), sum(len(t) for t in members.values()) / 1e6, took, BEFORE))
    assert res.members["copied"] == len(members), res.members
    (fid,) = res.trees
    planted = (home.outbox / fx.CUSTOMER_CODE / fid / "repo/modules/vpc/network/v0/f0000.tf").read_text(encoding="utf-8")
    assert tf.REGISTERED not in planted and fx.SECOND_PERSON not in planted, "a name of the package is wiped"
    private = res.private_report.read_text(encoding="utf-8")
    assert "left in data: not counted, the copy has more than %d characters" % intake.LEFT_IN_DATA_MAX in private
    assert took < 600, "the import of 1500 members without --trusted took %.1f s" % took
