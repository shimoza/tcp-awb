"""Ask 2026-12-20-tcp-q4zj-1: "12 months" and its Russian copy "12 месяцами" (the instrumental case) counted as
different numbers, because the unit words knew only some Russian case endings. Every case of month, week, day,
hour and year is the unit now."""
from __future__ import annotations

import pytest

from awb import writing


@pytest.mark.parametrize("before,after", [
    ("each with about 12 months of support", "каждую примерно с 12 месяцами поддержки"),
    ("within 12 months", "в течение 12 месяцев"), ("after 3 months", "по 3 месяцам"),
    ("for 2 weeks", "за 2 неделями"), ("in 5 weeks", "в 5 неделях"),
    ("for 3 days", "с 3 днями"), ("on 4 days", "по 4 дням"),
    ("for 6 hours", "с 6 часами"), ("in 8 hours", "в 8 часах"),
    ("for 2 years", "с 2 годами"), ("in 4 years", "в 4 годах")])
def test_every_russian_case_of_a_unit_is_the_unit(before, after):
    assert writing.keep_lines(writing.keep(before, after, across=True))[0].startswith("numbers  same"), after


def test_another_unit_still_differs():
    assert writing.keep_lines(writing.keep("for 12 months", "с 12 неделями", across=True))[0].startswith(
        "numbers  differ")
