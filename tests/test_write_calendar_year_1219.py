"""Ask 2026-12-19-tcp-q4zj-3: awb write translate refused a Russian copy because "in 2028." became "в 2028 году."
and the year word was read as a unit (2028 years). A four-digit calendar year keeps no year unit; a number of years
still does."""
from __future__ import annotations

import pytest

from awb import writing


@pytest.mark.parametrize("before,after", [("Support ends in 2028.", "Поддержка заканчивается в 2028 году."),
                                          ("Support ends in 2028.", "Ende im Jahr 2028."),
                                          ("Support ends in 2028.", "Поддержка до 2028 г.")])
def test_a_calendar_year_with_its_year_word_is_the_same_number(before, after):
    assert writing.keep_lines(writing.keep(before, after, across=True))[0].startswith("numbers  same"), after


def test_a_number_of_years_keeps_its_unit():
    kept = writing.keep("A contract of 3 years.", "Договор на 3 месяца.", across=True)
    assert writing.keep_lines(kept)[0].startswith("numbers  differ")
    kept = writing.keep("A contract of 3 years.", "Договор на 3 года.", across=True)
    assert writing.keep_lines(kept)[0].startswith("numbers  same")
