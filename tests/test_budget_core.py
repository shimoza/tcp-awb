"""The standalone core of the model budget (awb/budget_core.py, DESIGN.md of presentations/model-budget, the owner's
yes to D1-D5 of 2026-12-05): the rules, the readings, the modes at their edges, the decision of 2026-12-05 and the
merge of the shares that refuses a share that is not the owner's and a rollback."""
from __future__ import annotations

import ast
import datetime as dt
import json
from pathlib import Path

import pytest

from awb import budget_core as core

UTC = dt.timezone.utc


def at(text: str) -> float:
    return dt.datetime.strptime(text, "%Y-%m-%d %H:%M").replace(tzinfo=UTC).timestamp()


def billing(read_at="2026-12-05T12:11:00+01:00", max_left=96.58, ultra_left=129.88, purchased=4.98):
    return {"version": 1, "side": "home", "kind": "billing-reading", "read_at": read_at,
            "source": "console billing page via Chrome", "purchased_usd": purchased, "promo_total_usd": 226.46,
            "grants": [
                {"name": "API credit (Ultra)", "remaining_usd": ultra_left, "granted_usd": 129.88,
                 "expires": "2026-12-26T11:02:00+01:00", "granted_on": "2026-11-26"},
                {"name": "API credit (Max)", "remaining_usd": max_left, "granted_usd": 100.0,
                 "expires": "2026-12-20T01:00:00+01:00", "granted_on": "2026-11-17"}]}


def sub(weekly=84.0, fable=100.0, reset="2026-12-06T00:00:00Z", read_at="2026-12-05T09:15:00Z"):
    return {"version": 1, "weekly": weekly, "models": {"fable": fable}, "reset": reset, "read_at": read_at,
            "source": "app usage", "extra": False}


def shares(awb=200.0, home=26.0, when="2026-12-05T13:00:00+01:00", by="owner"):
    return {"version": 1, "by": by, "confirmed_at": when, "shares": {"awb": awb, "home": home}, "core_sha256": ""}


RULES = dict(core.RULE_DEFAULTS)


# --------------------------------------------------------------------------- the core stands alone

def test_the_core_imports_nothing_of_the_workbench_and_only_the_standard_library():
    tree = ast.parse(Path(core.__file__).read_text(encoding="utf-8"))
    names = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            names |= {a.name.split(".")[0] for a in node.names}
        elif isinstance(node, ast.ImportFrom):
            names.add((node.module or "").split(".")[0])
    assert "awb" not in names
    assert names <= {"__future__", "argparse", "datetime", "json", "math", "re", "sys", "pathlib", "time"}


# --------------------------------------------------------------------------- rules

def test_the_rules_take_the_defaults_and_refuse_an_unknown_name_or_a_bad_value():
    rules = core.parse_rules("# owner rules\nauto_key_cap_max_usd = 60\nauto_runner_pot = no\n")
    assert rules["auto_key_cap_max_usd"] == 60.0 and rules["auto_runner_pot"] is False
    assert rules["share_awb_usd"] == 200.0 and rules["share_home_usd"] == 26.0
    for bad in ("spend_more = yes", "auto_runner_pot = maybe", "spend_margin = 2", "bucket = Bad_Name",
                "bucket_keys = /etc/key", "key_expiry = awb-ask=31.01.2027", "no equals sign"):
        with pytest.raises(core.BudgetError):
            core.parse_rules(bad)
    assert core.parse_rules(core.rules_text(rules)) == rules


# --------------------------------------------------------------------------- readings

def test_a_billing_reading_of_the_home_harness_is_read_and_the_grants_are_sorted_by_expiry():
    b = core.billing_reading(billing())
    assert [g["name"] for g in b["grants"]] == ["API credit (Max)", "API credit (Ultra)"]
    assert b["read_at"] == "2026-12-05T11:11:00Z" and b["purchased_usd"] == 4.98


@pytest.mark.parametrize("change", [
    {"kind": "other"}, {"side": "nobody"}, {"read_at": "2026-12-05T12:11:00"},
    {"grants": [{"name": "x@y.example", "remaining_usd": 1, "expires": "2026-12-20"}]},
    {"grants": [{"name": "API credit", "remaining_usd": -1, "expires": "2026-12-20"}]},
    {"purchased_usd": "4.98"},
])
def test_a_billing_reading_with_a_wrong_field_is_refused(change):
    with pytest.raises(core.BudgetError):
        core.billing_reading(dict(billing(), **change))


def test_a_side_object_is_its_own_side_only():
    obj = {"version": 1, "side": "home", "at": "2026-12-05T10:00:00Z", "spent": [{"day": "2026-12-05", "usd": 1.5}],
           "request": None}
    assert core.side_object(obj, "home")["spent"][0]["usd"] == 1.5
    with pytest.raises(core.BudgetError):
        core.side_object(obj, "awb")


# --------------------------------------------------------------------------- estimate

def test_the_spend_since_the_reading_comes_off_the_earliest_grant_first_and_the_purchased_balance_last():
    b = core.billing_reading(billing())
    est = core.estimate(b, 100.0, 0.0)
    assert [g["estimate_usd"] for g in est["grants"]] == [0.0, 126.46]
    assert est["purchased_usd"] == 4.98 and est["overdrawn_usd"] == 0
    est = core.estimate(b, 230.0, 2.0)
    assert [g["estimate_usd"] for g in est["grants"]] == [0.0, 0.0] and est["purchased_usd"] == 0.0
    assert est["overdrawn_usd"] == pytest.approx(0.56)


# --------------------------------------------------------------------------- modes

def test_subscription_burn_save_normal_and_unknown_at_their_edges():
    now = at("2026-12-05 09:30")
    assert core.sub_mode(sub(weekly=60), RULES, now)["mode"] == "burn"        # 14.5 h left, 40 % left
    assert core.sub_mode(sub(weekly=84), RULES, now)["mode"] == "normal"      # 16 % left: below burn_left_percent
    early = sub(weekly=60, reset="2026-12-10T00:00:00Z", read_at="2026-12-05T09:00:00Z")
    assert core.sub_mode(early, RULES, now)["mode"] == "save"                 # pace about 35 %, use 60 %
    assert core.sub_mode(sub(), RULES, now + 13 * 3600)["mode"] == "unknown"  # stale
    assert core.sub_mode(sub(read_at="2026-12-05T23:00:00Z"), RULES, at("2026-12-06 00:30"))["mode"] == "unknown"
    assert core.sub_mode(None, RULES, now)["mode"] == "unknown"
    assert core.sub_mode(sub(), RULES, now)["closed"] == ["fable"]


def test_credit_spend_when_the_pace_leaves_the_grants_unused_save_when_little_is_left():
    now = at("2026-12-05 12:00")
    b = core.billing_reading(billing())
    idle = {"spent": [], "week_usd": 0.0}
    c = core.credit_mode(b, idle, None, None, RULES, now)
    assert c["mode"] == "spend" and c["awb_left"] == 200.0 and c["need_week"] > 0
    busy = {"spent": [], "week_usd": 80.0}
    assert core.credit_mode(b, busy, None, None, RULES, now)["mode"] == "normal"
    low = core.billing_reading(billing(max_left=3.0, ultra_left=5.0, purchased=1.0))
    assert core.credit_mode(low, idle, None, None, RULES, now)["mode"] == "save"
    used = {"spent": [{"day": "2026-12-06", "usd": 196.0}], "week_usd": 0.0}
    assert core.credit_mode(b, used, None, core.shares_object(shares()), RULES, at("2026-12-07 08:00"))["mode"] == "save"


def test_a_billing_reading_older_than_eight_days_is_stale_and_switches_nothing():
    b = core.billing_reading(billing())
    c = core.credit_mode(b, {"spent": [], "week_usd": 0.0}, None, None, RULES, at("2026-12-14 12:00"))
    assert c["mode"] == "unknown" and c["stale"] is True
    d = core.decide(core.sub_mode(None, RULES, 0), c, RULES, "auto", 0.0, at("2026-12-14 12:00"))
    assert d["applied"]["runner_pot"] == "login" and d["applied"]["key_cap_usd"] is None
    assert any("older than 8 days" in w for w in d["warnings"])


# --------------------------------------------------------------------------- the decision

def test_the_decision_of_2026_12_05_runner_on_the_key_cap_raised_fable_from_the_credit():
    now = at("2026-12-05 12:00")
    state = {"sub": core.sub_reading(sub()), "billing": core.billing_reading(billing()),
             "shares": core.shares_object(shares()), "awb": {"spent": [], "week_usd": 0.0}, "home": None}
    d = core.evaluate(state, RULES, "auto", now)
    assert d["subscription"]["mode"] == "normal" and d["credit"]["mode"] == "spend"
    assert d["applied"]["runner_pot"] == "key" and d["applied"]["keep_models_on_key"] is True
    # 195 USD usable (200 less the margin of 5) over 21 days to the last expiry: 65.25 a week, under the 100 cap
    assert d["applied"]["key_cap_usd"] == pytest.approx(65.25, abs=0.1)
    assert d["models"]["judgment"] == {"model": "fable", "id": "claude-fable-5-2", "pot": "key"}
    assert d["models"]["build"]["id"] == "claude-opus-5-5" and d["models"]["mechanical"]["model"] == "sonnet"
    assert core.model_for(d, "judgment") == ("claude-fable-5-2", "key")


def test_pinned_modes_stay_pinned_and_save_keeps_the_runner_on_the_login():
    now = at("2026-12-05 12:00")
    low = core.billing_reading(billing(max_left=3.0, ultra_left=5.0, purchased=1.0))
    c = core.credit_mode(low, {"spent": [], "week_usd": 0.0}, None, None, RULES, now)
    s = core.sub_mode(core.sub_reading(sub()), RULES, now)
    assert core.decide(s, c, RULES, "auto", 0.0, now)["applied"]["runner_pot"] == "login-only"
    assert core.decide(s, c, RULES, "key", 0.0, now)["applied"]["runner_pot"] == "pinned key"
    assert core.decide(s, c, RULES, "login", 0.0, now)["models"]["judgment"]["model"] == "opus"


def test_without_the_owner_rule_a_switch_is_a_proposal_and_the_fable_cap_closes_fable():
    now = at("2026-12-05 12:00")
    rules = dict(RULES, auto_runner_pot=False, auto_fable_from_credit=False)
    state = {"sub": core.sub_reading(sub()), "billing": core.billing_reading(billing()),
             "awb": {"spent": [], "week_usd": 0.0}}
    d = core.evaluate(state, rules, "auto", now)
    assert d["applied"]["runner_pot"] == "login"
    assert len(d["proposals"]) == 2 and d["models"]["judgment"]["model"] == "opus"
    d = core.evaluate(dict(state, fable_credit_usd=150.0), RULES, "auto", now)
    assert d["models"]["judgment"]["model"] == "opus"
    assert any("Fable cap" in w for w in d["warnings"])


def test_key_expiry_and_a_lapsing_grant_warn():
    rules = dict(RULES, key_expiry="awb-ask=2027-01-02")
    state = {"billing": core.billing_reading(billing()), "awb": {"spent": [], "week_usd": 0.0}}
    d = core.evaluate(state, rules, "auto", at("2026-12-18 12:00"))
    assert any("awb-ask expires 2027-01-02" in w for w in d["warnings"])
    assert any("API credit (Max) lapses" in w for w in d["warnings"])


def test_a_decision_is_used_until_its_until_only():
    d = core.evaluate({}, RULES, "auto", at("2026-12-05 12:00"))
    assert core.fresh(d, at("2026-12-05 13:00")) and not core.fresh(d, at("2026-12-05 15:00"))
    assert core.model_for(None, "build") == ("claude-opus-5-5", "login")
    with pytest.raises(core.BudgetError):
        core.model_for(d, "poetry")


# --------------------------------------------------------------------------- shares

def test_the_shares_are_the_owners_only_and_never_roll_back():
    seen = core.shares_object(shares())
    kept, warn = core.merge_shares(seen, shares(by="awb"))
    assert kept is seen and "refused" in warn
    kept, warn = core.merge_shares(seen, shares(awb=150, home=76, when="2026-12-01T10:00:00Z"))
    assert kept is seen and "older" in warn
    new, warn = core.merge_shares(seen, shares(awb=180, home=46, when="2026-12-06T10:00:00Z"))
    assert warn is None and new["shares"] == {"awb": 180.0, "home": 46.0}


# --------------------------------------------------------------------------- standalone

def test_the_home_harness_runs_the_core_alone_over_a_folder(tmp_path, capsys):
    (tmp_path / "billing.json").write_text(json.dumps(billing()), encoding="utf-8")
    (tmp_path / "shares.json").write_text(json.dumps(shares()), encoding="utf-8")
    assert core.main(["model", "build", "--state", str(tmp_path)]) == 0
    assert capsys.readouterr().out.split()[0] == "claude-opus-5-5"
    assert core.main(["show", "--state", str(tmp_path)]) == 0
    assert "credit" in capsys.readouterr().out


def test_a_closed_weekly_window_moves_the_login_classes_to_the_key_while_the_credit_holds():
    now = at("2026-12-05 22:00")
    s = core.sub_mode(core.sub_reading(sub(weekly=100.0, read_at="2026-12-05T21:55:00Z")), RULES, now)
    assert "all" in s["closed"]
    b = core.billing_reading(billing())
    for week in (0.0, 80.0):                                    # spend and normal credit
        c = core.credit_mode(b, {"spent": [], "week_usd": week}, None, None, RULES, now)
        d = core.decide(s, c, RULES, "auto", 0.0, now)
        assert {d["models"][k]["pot"] for k in ("mechanical", "build", "review")} == {"key"}
        assert d["applied"]["runner_pot"] == "key"
    low = core.billing_reading(billing(max_left=3.0, ultra_left=5.0, purchased=1.0))
    c = core.credit_mode(low, {"spent": [], "week_usd": 0.0}, None, None, RULES, now)
    d = core.decide(s, c, RULES, "auto", 0.0, now)
    assert d["models"]["build"]["pot"] == "login" and d["applied"]["runner_pot"] == "login-only"
