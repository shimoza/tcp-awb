"""A large source package on the path without --trusted (B-141): the intake reads it in minutes. The count of the
names left in data literals is skipped for a large copy and the private report says so, the reading view of the
patterns and the rule of speaker labels cost a line of blanks (a code file as the rules read it) no more than a line
of words, and every reader of a code copy gets the literal pieces of that copy computed once. The wipe takes out
exactly what it took out before.

Every name is an invented fixture name (tests/fixtures.py); the package is the one of tests/test_intake_trusted_fast.py.
"""
from __future__ import annotations

import re

from awb import intake
from tests import fixtures as fx

SURNAME = fx.SECOND_LAST                 # no list knows it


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
