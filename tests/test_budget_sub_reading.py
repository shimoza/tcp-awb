"""A live subscription reading (2026-12-06): `awb budget show` said "subscription: unknown" because nothing called
the statusline reader. The statusline now writes sub.json only when the reading changed (one small write, silent on
a failure), `awb budget statusline --install` sets it in the calling user's client settings, and the build runner
adds a second source: a weekly limit text with its reset writes weekly 100 % into the owner's reading, and an
api_error with 0 tokens on the login holds until the reset of a closed weekly window that reading shows.

The runner runs in the throw-away world of awb.buildrun.World with a stand-in client in front of the world's own.
"""
from __future__ import annotations

import datetime as dt
import json
import os
import sys

import pytest

from awb import budget, budget_core as core, build, buildbudget, buildrun

UTC = dt.timezone.utc


def at(text: str) -> float:
    return dt.datetime.strptime(text, "%Y-%m-%d %H:%M").replace(tzinfo=UTC).timestamp()


NOW = at("2026-12-05 12:00")
RESET = int(at("2026-12-06 00:00"))


def line(pct, resets=RESET) -> str:
    return json.dumps({"rate_limits": {"seven_day": {"used_percentage": pct, "resets_at": resets}}})


@pytest.fixture
def state(tmp_path, monkeypatch):
    d = tmp_path / "state"
    runs = tmp_path / "runs"
    runs.mkdir(mode=0o700)
    conf = tmp_path / "paths.conf"
    conf.write_text("build_model = auto\nkey_week_cap_usd = 25\n", encoding="utf-8")
    monkeypatch.setenv("AWB_BUDGET_DIR", str(d))
    monkeypatch.setenv("AWB_BUILD_RUNS", str(runs))
    monkeypatch.setenv("AWB_CONF", str(conf))
    monkeypatch.setenv("AWB_BUDGET_RULES", str(tmp_path / "budget-rules.conf"))
    monkeypatch.setattr(budget, "RULES_FILE", str(tmp_path / "budget-rules.conf"))
    return d


def read_at(d) -> str:
    return json.loads((d / "sub.json").read_text())["read_at"]


# --------------------------------------------------------------------------- the statusline

def test_the_statusline_writes_only_when_the_reading_changed_or_is_ten_minutes_old(state):
    budget.statusline(line(40), NOW)
    assert read_at(state) == core.iso(NOW)
    budget.statusline(line(40.2), NOW + 60)
    assert read_at(state) == core.iso(NOW)
    budget.statusline(line(41), NOW + 120)
    assert read_at(state) == core.iso(NOW + 120)
    budget.statusline(line(41), NOW + 120 + budget.STATUSLINE_KEEP)
    assert read_at(state) == core.iso(NOW + 120 + budget.STATUSLINE_KEEP)
    budget.statusline(line(41, RESET + 7 * 86400), NOW + 130 + budget.STATUSLINE_KEEP)
    assert json.loads((state / "sub.json").read_text())["reset"] == core.iso(RESET + 7 * 86400)


def test_a_failed_write_is_silent_and_the_line_still_comes(state):
    state.parent.mkdir(exist_ok=True)
    state.write_text("not a folder\n")
    out = budget.statusline(line(40), NOW)
    assert isinstance(out, str) and out and "\n" not in out


def test_a_statusline_without_rate_limits_writes_nothing(state):
    budget.statusline(json.dumps({"model": {"id": "x"}}), NOW)
    assert not (state / "sub.json").exists()


def test_install_sets_the_statusline_and_keeps_every_other_key_and_the_mode(tmp_path):
    s = tmp_path / ".claude" / "settings.json"
    s.parent.mkdir()
    s.write_text(json.dumps({"hooks": {"Stop": []}, "tui": "fullscreen"}))
    s.chmod(0o640)
    assert budget.statusline_install(s).startswith("written: ")
    obj = json.loads(s.read_text())
    assert obj["statusLine"] == {"type": "command", "command": budget.STATUSLINE_COMMAND, "padding": 0}
    assert obj["hooks"] == {"Stop": []} and obj["tui"] == "fullscreen"
    assert oct(s.stat().st_mode & 0o777) == "0o640"
    assert budget.statusline_install(s).startswith("already set: ")


def test_install_refuses_another_statusline_and_a_broken_file(tmp_path):
    s = tmp_path / "settings.json"
    s.write_text(json.dumps({"statusLine": {"type": "command", "command": "my-line"}}))
    with pytest.raises(budget.BudgetFailed):
        budget.statusline_install(s)
    assert json.loads(s.read_text())["statusLine"]["command"] == "my-line"
    s.write_text("{broken")
    with pytest.raises(budget.BudgetFailed):
        budget.statusline_install(s)
    assert s.read_text() == "{broken"


def test_install_from_the_command_line_writes_the_home_settings(tmp_path, monkeypatch, capsys):
    monkeypatch.setenv("HOME", str(tmp_path))
    if os.geteuid() == 0:
        pytest.skip("root drops to the owner")
    assert budget.main(["statusline", "--install"]) == 0
    assert "written: " in capsys.readouterr().out
    assert json.loads((tmp_path / ".claude" / "settings.json").read_text())["statusLine"]["command"] == \
        budget.STATUSLINE_COMMAND


# --------------------------------------------------------------------------- the runner's limit reading

def test_a_weekly_limit_text_writes_weekly_100_and_keeps_the_model_windows_of_the_same_reset(tmp_path):
    d = tmp_path / "b"
    budget.observe_sub(84, core.iso(RESET), {"fable": 100}, False, "app usage", NOW - 60, d)
    texts = [b'{"result": "You\'ve hit your weekly limit \xc2\xb7 resets 12am (UTC)"}', None]
    assert buildbudget.note_weekly(d, texts, RESET, NOW)
    sub = json.loads((d / "sub.json").read_text())
    assert (sub["weekly"], sub["reset"], sub["models"], sub["source"], sub["extra"]) == (
        100.0, core.iso(RESET), {"fable": 100.0}, "runner limit", False)


@pytest.mark.parametrize("texts, reset, where", [
    (["You've hit your 5-hour limit · resets 10:30pm"], RESET, True),
    (["You've hit your weekly limit"], None, True),
    (["You've hit your weekly limit · resets 12am (UTC)"], RESET, False),
    (["all fine"], RESET, True),
])
def test_no_weekly_reading_without_a_weekly_text_a_reset_or_a_folder(tmp_path, texts, reset, where):
    d = tmp_path / "b"
    assert not buildbudget.note_weekly(d if where else None, texts, reset, NOW)
    assert not (d / "sub.json").exists()


def test_closed_until_is_the_reset_of_a_closed_window_that_has_not_passed(tmp_path):
    d = tmp_path / "b"
    assert buildbudget.reading_reset(d, NOW) is None
    budget.observe_sub(90, core.iso(RESET), {}, None, "statusline", NOW - 3 * 86400, d)
    assert buildbudget.reading_reset(d, NOW) is None
    budget.observe_sub(core.CLOSED_AT, core.iso(RESET), {}, None, "statusline", NOW - 3 * 86400, d)
    assert buildbudget.reading_reset(d, NOW) == RESET
    assert buildbudget.reading_reset(d, RESET + 1) is None
    assert buildbudget.reading_reset(None, NOW) is None
    (d / "sub.json").write_text("{broken")
    assert buildbudget.reading_reset(d, NOW) is None


# --------------------------------------------------------------------------- in the runner

_WRAP = r'''
import json, sys, uuid
prompt = sys.stdin.read()
if "SCENARIO: weekly" in prompt:
    text, tokens = "You've hit your weekly limit · resets 12am (UTC)", 5
else:
    text, tokens = "API Error", 0
print(json.dumps({"type": "result", "subtype": "success", "is_error": True, "num_turns": 1,
                  "terminal_reason": "api_error", "api_error_status": None,
                  "usage": {"input_tokens": tokens, "output_tokens": 0},
                  "result": text, "session_id": str(uuid.uuid4()), "total_cost_usd": 0}))
sys.exit(1)
'''


@pytest.fixture
def world(tmp_path):
    w = buildrun.World(tmp_path / "w")
    wrap = tmp_path / "wrap.py"
    wrap.write_text(_WRAP, encoding="utf-8")
    w.units.commands[buildrun.CLIENT] = [sys.executable, "-I", str(wrap)]
    d = w.root / "home" / ".claude"
    d.mkdir(mode=0o700, exist_ok=True)
    login = d / ".credentials.json"
    login.write_text(json.dumps({"claudeAiOauth": {"accessToken": "fake-login-a", "refreshToken": "fake-login-r",
                                                   "expiresAt": 1_900_000_000_000, "subscriptionType": "max"}}))
    login.chmod(0o600)
    key = tmp_path / "model.key"
    key.write_text("fake-model-key-for-tests\n")
    key.chmod(0o400)
    w.host.model, w.host.model_key = "login", key
    w.host.budget_dir = tmp_path / "budget"
    yield w
    w.close()


def polls(w, n: int = 8) -> None:
    r = w.runner()
    for _ in range(n):
        if not r.poll_once():
            break


def test_the_runner_writes_the_weekly_reading_when_the_login_hits_the_weekly_limit(world):
    tid = world.task("weekly")
    polls(world)
    assert [r.state for r in build.runs_of(tid, world.runs)] == [buildbudget.HELD_LIMIT]
    sub = json.loads((world.host.budget_dir / "sub.json").read_text())
    assert sub["weekly"] == 100.0 and sub["source"] == "runner limit"
    assert core.parse_time(sub["reset"]) == buildbudget.load(world.runs)["until"]


def test_an_api_error_with_0_tokens_on_the_login_holds_until_the_reset_of_the_closed_window(world):
    reset = int(world.host.wall()) + 3 * 86400
    budget.observe_sub(100, core.iso(reset), {}, None, "statusline", world.host.wall() - 600, world.host.budget_dir)
    tid = world.task("apierr0")
    polls(world)
    assert [r.state for r in build.runs_of(tid, world.runs)] == [buildbudget.HELD_LIMIT]
    assert buildbudget.load(world.runs)["until"] == reset


def test_an_api_error_with_0_tokens_and_an_open_window_waits_the_default_hour(world):
    budget.observe_sub(40, core.iso(int(world.host.wall()) + 86400), {}, None, "statusline", world.host.wall() - 600,
                       world.host.budget_dir)
    tid = world.task("apierr0")
    before = world.host.wall()
    polls(world)
    assert [r.state for r in build.runs_of(tid, world.runs)] == [buildbudget.HELD_LIMIT]
    until = buildbudget.load(world.runs)["until"]
    assert before + buildbudget.DEFAULT_WAIT - 5 <= until <= world.host.wall() + buildbudget.DEFAULT_WAIT
