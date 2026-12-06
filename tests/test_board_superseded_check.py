"""A red check leaves the build line once a later check passed and its commit is the live release (2026-12-06: C-537
stayed red on the board with the step awb build wait C-537 after C-538 of the same fix passed and went live)."""
from __future__ import annotations

from awb import statusstep
from awb.tcp import board
from tests.test_board import shared


def _tsv(live: str) -> str:
    return ("check\tC-537\tred: suite\t2026-12-06T16:00:00\t1a2b3c4\n"
            "check\tC-538\tpassed\t2026-12-06T16:40:00\tabcdef1\n"
            "live\t%s\nmain\tabcdef1\nnot_deployed\t0\n" % live)


def test_a_red_check_a_later_passed_live_check_superseded_leaves_the_line_and_its_step(tmp_path):
    line = board.build_line(shared(tmp_path, _tsv("abcdef1")))
    assert "C-537" not in line and "check C-538 passed" in line
    assert not any("C-537" in step for _, step in statusstep.of(line))


def test_a_red_check_stays_while_the_passed_one_is_not_live_or_came_first(tmp_path):
    assert "check C-537 red" in board.build_line(shared(tmp_path, _tsv("0f0f0f0")))
    later_red = ("check\tC-538\tpassed\t2026-12-06T16:00:00\tabcdef1\n"
                 "check\tC-539\tred: suite\t2026-12-06T16:40:00\t1a2b3c4\n"
                 "live\tabcdef1\nmain\tabcdef1\nnot_deployed\t0\n")
    assert "check C-539 red" in board.build_line(shared(tmp_path, later_red))
