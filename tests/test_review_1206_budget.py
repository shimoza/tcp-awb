"""Finding B1 of the attacker review of 2026-12-06: the reset of a limit comes from text in the output of a build
session, which carries the model's last message. A reset beyond a weekly window writes no subscription reading, is
no closed window for the decision and never holds the runner longer than buildbudget.WEEK_MAX."""
from __future__ import annotations

import json

from awb import budget, budget_core as core, buildbudget
from tests.test_budget_core import RULES
from tests.test_budget_sub_reading import NOW, RESET

FAR = int(NOW) + 400 * 86400
FAR_TEXT = '{"result": "The test prints: Claude AI usage limit reached|%d and weekly limit reached"}' % FAR


def test_b1_the_text_of_a_session_names_a_reset_years_ahead():
    """The attack as the runner sees it: find_limit takes the epoch the text names."""
    assert buildbudget.find_limit([FAR_TEXT, None], NOW) == (True, FAR)


def test_b1_a_weekly_text_with_a_reset_beyond_a_weekly_window_writes_no_reading(tmp_path):
    d = tmp_path / "b"
    assert not buildbudget.note_weekly(d, [FAR_TEXT], FAR, NOW)
    assert not (d / "sub.json").exists()
    assert not buildbudget.note_weekly(d, [FAR_TEXT], int(NOW) - 5, NOW)          # a reset that has passed
    assert buildbudget.note_weekly(d, [FAR_TEXT], int(NOW) + 7 * 86400, NOW)      # a real weekly window
    assert json.loads((d / "sub.json").read_text())["weekly"] == 100.0


def test_b1_a_hold_is_never_longer_than_a_weekly_window(tmp_path):
    runs = tmp_path / "runs"
    assert buildbudget.hit(runs, NOW, FAR) == int(NOW) + buildbudget.WEEK_MAX
    assert buildbudget.hit(runs, NOW, RESET) == int(NOW) + buildbudget.WEEK_MAX   # the older, longer hold stays
    # an older hold beyond the window, written before the cap, is cut at the next hit
    buildbudget.save(runs, {"until": FAR, "announced": None})
    assert buildbudget.hit(runs, NOW + 60, None) == int(NOW + 60) + buildbudget.WEEK_MAX
    other = tmp_path / "other"
    assert buildbudget.hit(other, NOW, RESET) == RESET                             # a reset inside the window as it is


def test_b1_a_reading_that_resets_beyond_a_weekly_window_is_no_closed_window(tmp_path):
    d = tmp_path / "b"
    budget.observe_sub(100, core.iso(FAR), {}, None, "runner limit", NOW - 60, d)
    assert budget.closed_until(d, NOW) is None and buildbudget.reading_reset(d, NOW) is None
    sub = json.loads((d / "sub.json").read_text())
    mode = core.sub_mode(core.sub_reading(sub, NOW), RULES, NOW)
    assert mode["mode"] == "unknown" and mode["closed"] == []                     # nothing moves to the key
    budget.observe_sub(100, core.iso(RESET), {}, None, "runner limit", NOW - 60, d)
    assert budget.closed_until(d, NOW) == RESET
    mode = core.sub_mode(core.sub_reading(json.loads((d / "sub.json").read_text()), NOW), RULES, NOW)
    assert "all" in mode["closed"]
