"""The daily browser reading of the model budget (presentations/model-budget/BROWSER-READING.md, 2026-12-08): the
organisation limit in the Console reading, the claude.ai account numbers (usage credits, free Fable resets, the
cloud session credit), the warnings of the daily watch (a grant that lapses unused, the organisation limit near, a
reading older than 24 h), the line of the prompt hook and the console field."""
from __future__ import annotations

import datetime as dt
import json

import pytest

from awb import budget, budget_core as core, status_shape

UTC = dt.timezone.utc


def at(text: str) -> float:
    return dt.datetime.strptime(text, "%Y-%m-%d %H:%M").replace(tzinfo=UTC).timestamp()


NOW = at("2026-12-08 09:00")
GRANTS = ["API credit (Max)=96.37@2026-12-20T01:00:00+01:00", "API credit (Ultra)=129.88@2026-12-26T11:02:00+01:00"]
ORG = {"limit_usd": 250.0, "spent_usd": 0.97, "resets": "2027-01-01"}


@pytest.fixture
def host(tmp_path, monkeypatch):
    state, runs = tmp_path / "state", tmp_path / "runs"
    runs.mkdir(mode=0o700)
    conf = tmp_path / "paths.conf"
    conf.write_text("build_model = key\nkey_week_cap_usd = 100\n", encoding="utf-8")
    monkeypatch.setenv("AWB_BUDGET_DIR", str(state))
    monkeypatch.setenv("AWB_BUILD_RUNS", str(runs))
    monkeypatch.setenv("AWB_CONF", str(conf))
    monkeypatch.setenv("AWB_BUDGET_RULES", str(tmp_path / "budget-rules.conf"))
    monkeypatch.setattr(budget, "RULES_FILE", str(tmp_path / "budget-rules.conf"))
    return {"state": state, "runs": runs, "rules": tmp_path / "budget-rules.conf"}


def account(now=NOW):
    return budget.account_set({"balance": 10.39, "cap": 30.0, "spent": 0.0, "on": False, "auto_reload": False},
                              {"count": 2, "expires": "2027-03-09T08:59:00+01:00"}, None, "EUR", "screenshot", now)


def test_credit_set_keeps_the_organisation_limit_and_marks_a_browser_reading(host):
    r = budget.credit_set(GRANTS, 4.98, "daily browser reading 2026-12-08", NOW, org=ORG, browser=True)
    assert r["source"] == "browser reading" and r["org"] == ORG
    on_disk = json.loads((host["state"] / "billing.json").read_text())
    assert core.billing_reading(on_disk, NOW)["org"]["limit_usd"] == 250.0
    with pytest.raises(core.BudgetError):
        core.billing_reading(dict(on_disk, org={"limit_usd": 250, "spent_usd": 1, "resets": "soon"}), NOW)
    # a reading without the org part stays valid (the home harness writes none)
    assert "org" not in core.billing_reading({k: v for k, v in on_disk.items() if k != "org"}, NOW)


def test_the_account_reading_keeps_the_parts_not_given_and_refuses_a_bad_shape(host):
    first = account()
    assert first["usage_credits"]["balance"] == 10.39 and first["fable_resets"]["count"] == 2
    assert first["fable_resets"]["expires"] == "2027-03-09T07:59:00Z" and first["cloud_credit"] is None
    later = budget.account_set(None, None, {"balance": 0.0, "expires": None}, "EUR", "browser", NOW + 60)
    assert later["usage_credits"] == first["usage_credits"] and later["cloud_credit"]["balance"] == 0.0
    with pytest.raises(budget.BudgetFailed):
        budget.account_set(None, None, None, "EUR", "nowhere", NOW)
    with pytest.raises(core.BudgetError):
        budget.account_reading({"version": 1, "read_at": core.iso(NOW), "fable_resets": {"count": True}}, NOW)
    with pytest.raises(core.BudgetError):
        budget.account_reading({"version": 1, "read_at": core.iso(NOW), "currency": "BTC"}, NOW)


def test_observe_account_from_the_command_line_needs_one_part(host, capsys):
    assert budget.main(["observe", "account"]) == 2
    assert budget.main(["observe", "account", "--usage-credits", "10.39", "--usage-credits-cap", "30",
                        "--usage-credits-on", "off", "--auto-reload", "off", "--fable-resets", "2",
                        "--fable-resets-expire", "2027-03-09T08:59+01:00", "--source", "screenshot"]) == 0
    out = capsys.readouterr().out
    assert "usage credits 10.39 EUR, off, monthly cap 30.00 EUR, auto-reload off" in out
    assert "free Fable resets: 2" in out
    assert budget.main(["observe", "sub"]) == 2


def test_a_grant_that_lapses_unused_and_the_organisation_limit_are_warned(host):
    budget.credit_set(GRANTS, 4.98, "w", NOW, org=dict(ORG, spent_usd=220.0), browser=True)
    account()
    d = budget.decide(False, NOW, host["runs"])
    lapse = [w for w in d["warnings"] if w.startswith("API credit (Max): about 96.37 USD lapse on 2026-12-20")]
    assert lapse and "7-day pace 0.00" in lapse[0]
    assert any("organisation monthly limit is at about 88 %" in w and "only the owner" in w for w in d["warnings"])
    assert not any("daily browser reading" in w for w in d["warnings"])
    # the Ultra grant lapses in 18 days: past credit_lapse_warn_days, no warning
    assert not any(w.startswith("API credit (Ultra)") for w in d["warnings"])


def test_a_reading_older_than_24_hours_is_said_and_its_numbers_stay(host):
    budget.credit_set(GRANTS, 4.98, "w", NOW, org=ORG, browser=True)
    account()
    later = NOW + 25 * 3600
    d = budget.decide(False, later, host["runs"])
    assert any("daily browser reading is due" in w and "numbers of the last reading stay" in w for w in d["warnings"])
    v = budget.view(later)
    assert v["account"]["reading_due"] is True and v["account"]["usage_credits"]["balance"] == 10.39
    assert v["credit"]["org"]["limit_usd"] == 250.0
    lines = budget.account_lines(later)
    assert any("due (older than 24 h)" in line for line in lines)


def test_the_console_field_with_the_account_passes_the_status_shape_and_an_older_one_too(host):
    budget.credit_set(GRANTS, 4.98, "w", NOW, org=ORG, browser=True)
    account()
    v = budget.view(NOW)
    assert status_shape.budget_ok(v)
    old = {k: x for k, x in v.items() if k != "account"}
    assert status_shape.budget_ok(old)
    assert not status_shape.budget_ok(dict(v, extra=1))


def test_the_prompt_hook_line_comes_once_per_session_and_day_from_nine_berlin(host, tmp_path, monkeypatch):
    from awb import config

    monkeypatch.setattr(config, "is_work_user", lambda: False)
    monkeypatch.setattr(config, "is_build_user", lambda: False)
    repo = tmp_path / "repo"
    (repo / ".git").mkdir(parents=True)
    (repo / "awb").mkdir()
    (repo / "awb" / "budget.py").write_text("", encoding="utf-8")
    early = at("2026-12-08 07:30")                       # 08:30 MEZ
    assert budget.reading_notice(str(repo), "s1", early) == ""
    line = budget.reading_notice(str(repo), "s1", NOW)  # 10:00 MEZ, never read
    assert line.startswith("budget: the daily browser reading is due") and "BROWSER-READING.md" in line
    assert budget.reading_notice(str(repo), "s1", NOW + 60) == ""
    assert budget.reading_notice(str(repo), "s2", NOW + 60) != ""
    assert budget.reading_notice(str(tmp_path / "elsewhere"), "s3", NOW) == ""
    budget.credit_set(GRANTS, 4.98, "w", NOW, org=ORG, browser=True)
    account()
    assert budget.reading_notice(str(repo), "s4", NOW + 3600) == ""


def test_rules_show_names_who_decides(host, capsys):
    assert budget.main(["rules", "show"]) == 0
    out = capsys.readouterr().out
    assert "credit_lapse_warn_days = 14" in out and "org_warn_percent = 85" in out
    assert "# only the owner: the organisation monthly limit, buying credit, auto-reload" in out
    assert "using a free Fable reset" in out


# --------------------------------------------------------------------------- a reading that failed (owner's word 2026-12-08)

def test_a_failed_reading_is_a_warning_in_show_the_view_and_the_status_shape_until_a_reading_replaces_it(host):
    budget.credit_set(GRANTS, 4.98, "w", NOW, org=ORG, browser=True)
    account()
    f = budget.reading_failed("console", "browser not connected", NOW + 3600)
    assert f == {"at": core.iso(NOW + 3600), "reason": "browser not connected"}
    d = budget.decide(False, NOW + 3700, host["runs"])
    line = [w for w in d["warnings"] if w.startswith("the console reading failed at")]
    assert line and "browser not connected" in line[0] and "last good reading is " + core.iso(NOW) in line[0]
    assert any(x.startswith("warning: the console reading failed") for x in budget.show_text(d))
    v = budget.view(NOW + 3700)
    assert v["account"]["failures"] == [{"page": "console", "at": core.iso(NOW + 3600),
                                         "reason": "browser not connected", "state": "open",
                                         "source": "browser reading"}]
    assert status_shape.budget_ok(v)
    # a new browser reading replaces it: no warning, the file forgets it
    budget.credit_set(GRANTS, 4.98, "w", NOW + 7200, org=ORG, browser=True)
    d = budget.decide(False, NOW + 7300, host["runs"])
    assert not any("reading failed" in w for w in d["warnings"])
    assert json.loads((host["state"] / "failures.json").read_text()) == {}


def test_a_reading_from_a_fallback_source_names_that_source_and_the_failure(host):
    account()
    budget.reading_failed("account", "the extension refuses claude.ai Settings", NOW + 60)
    later = budget.account_set(None, {"count": 1, "expires": None}, None, "EUR", "screenshot", NOW + 120)
    assert later["source"] == "screenshot"
    lines = budget.failure_lines(NOW + 180)
    assert lines == ["the account reading failed at %s (the extension refuses claude.ai Settings); the numbers come "
                     "from the fallback screenshot of %s" % (core.iso(NOW + 60), core.iso(NOW + 120))]
    assert budget.view(NOW + 180)["account"]["failures"][0]["state"] == "fallback"


def test_reading_failed_from_the_command_line_refuses_an_unknown_page_and_a_bad_reason(host, capsys):
    assert budget.main(["reading-failed", "usage", "--reason", "timeout after 30 s"]) == 0
    assert "failed reading recorded: usage" in capsys.readouterr().out
    with pytest.raises(SystemExit):
        budget.main(["reading-failed", "bank", "--reason", "x"])
    assert budget.main(["reading-failed", "console", "--reason", "line one\x00"]) == 2
    with pytest.raises(budget.BudgetFailed):
        budget.reading_failed("console", "x" * 201, NOW)
    # a broken failures file is read as no failures, never raises
    (host["state"] / "failures.json").write_text("{not json", encoding="utf-8")
    assert budget.failure_rows(NOW) == []


def test_the_prompt_hook_names_a_new_failure_again_the_same_day(host, tmp_path, monkeypatch):
    from awb import config

    monkeypatch.setattr(config, "is_work_user", lambda: False)
    monkeypatch.setattr(config, "is_build_user", lambda: False)
    repo = tmp_path / "repo"
    (repo / ".git").mkdir(parents=True)
    (repo / "awb").mkdir()
    (repo / "awb" / "budget.py").write_text("", encoding="utf-8")
    budget.credit_set(GRANTS, 4.98, "w", NOW, org=ORG, browser=True)
    account()
    assert budget.reading_notice(str(repo), "s1", NOW + 60) == ""
    budget.reading_failed("console", "a login page", NOW + 120)
    line = budget.reading_notice(str(repo), "s1", NOW + 180)
    assert "the console reading failed" in line and "a login page" in line and "every status reply" in line
    assert budget.reading_notice(str(repo), "s1", NOW + 240) == ""
    budget.reading_failed("usage", "timeout", NOW + 300)
    assert "the usage reading failed" in budget.reading_notice(str(repo), "s1", NOW + 360)
