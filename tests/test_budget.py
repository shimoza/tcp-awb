"""`awb budget` on the Workbench side (awb/budget.py, the owner's yes to D1-D5 of 2026-12-05, D3 changed: the weekly
billing reading comes from the home harness as budget/billing.json) and the runner part it hands the build runner
(awb/buildbudget.py, runs/budget-decision.json): the readings, the key spend of the ledger with its Fable part, the
decision written for build_model = auto, the sync of the shared file with a stand-in bucket, the owner's shares,
the rules with a backup and the console field."""
from __future__ import annotations

import datetime as dt
import json
from pathlib import Path

import pytest

from awb import budget, budget_core as core, buildbudget, obs, status_shape
from awb.tcp.web import owner_actions

UTC = dt.timezone.utc


def at(text: str) -> float:
    return dt.datetime.strptime(text, "%Y-%m-%d %H:%M").replace(tzinfo=UTC).timestamp()


NOW = at("2026-12-05 12:00")
BILLING = {"version": 1, "side": "home", "kind": "billing-reading", "read_at": "2026-12-05T12:11:00+01:00",
           "source": "console billing page via Chrome", "purchased_usd": 4.98, "promo_total_usd": 226.46,
           "grants": [{"name": "API credit (Max)", "remaining_usd": 96.58, "granted_usd": 100.0,
                       "expires": "2026-12-20T01:00:00+01:00", "granted_on": "2026-11-17"},
                      {"name": "API credit (Ultra)", "remaining_usd": 129.88, "granted_usd": 129.88,
                       "expires": "2026-12-26T11:02:00+01:00", "granted_on": "2026-11-26"}]}


@pytest.fixture
def host(tmp_path, monkeypatch):
    """A state folder, a runs folder and a host file of the test's own; build_model = auto."""
    state, runs = tmp_path / "state", tmp_path / "runs"
    runs.mkdir(mode=0o700)
    conf = tmp_path / "paths.conf"
    conf.write_text("build_model = auto\nkey_week_cap_usd = 25\n", encoding="utf-8")
    monkeypatch.setenv("AWB_BUDGET_DIR", str(state))
    monkeypatch.setenv("AWB_BUILD_RUNS", str(runs))
    monkeypatch.setenv("AWB_CONF", str(conf))
    monkeypatch.setenv("AWB_BUDGET_RULES", str(tmp_path / "budget-rules.conf"))
    # root ignores the path variables (P3-4 of the attacker review of 2026-12-05): the tests that act as root find
    # the rules file of the test here, never the host's
    monkeypatch.setattr(budget, "RULES_FILE", str(tmp_path / "budget-rules.conf"))
    return {"state": state, "runs": runs, "conf": conf, "rules": tmp_path / "budget-rules.conf"}


class Bucket:
    """A stand-in for obs.Client: objects in a dict, a 404 for a missing key, every put recorded."""

    def __init__(self, objects: dict[str, object]):
        self.objects = {k: json.dumps(v).encode() for k, v in objects.items()}
        self.puts: list[str] = []

    def head(self, key):
        return {"Content-Length": str(len(self.objects[key]))} if key in self.objects else None

    def get(self, key, to, if_match=None):
        if key not in self.objects:
            raise obs.OBSError("missing", status=404, code="NoSuchKey")
        Path(to).write_bytes(self.objects[key])
        return Path(to)

    def put_bytes(self, key, data, content_type="application/octet-stream"):
        self.objects[key] = data
        self.puts.append(key)


def key_run(runs: Path, tid: str, n: int, wall: float, usd: float, model: str) -> None:
    buildbudget.record(runs, wall, tid, n, "session", usd, "reported")
    folder = runs / tid / str(n)
    folder.mkdir(parents=True)
    (folder / "result.json").write_text(json.dumps({"total_cost_usd": usd, "modelUsage": {model: {}}}),
                                        encoding="utf-8")


# --------------------------------------------------------------------------- readings and spend

def test_the_key_spend_comes_from_the_ledger_per_day_with_its_fable_part(host):
    key_run(host["runs"], "B-118", 1, at("2026-12-05 11:00"), 0.16, "claude-fable-5-2")
    key_run(host["runs"], "B-119", 1, at("2026-12-04 10:00"), 2.0, "claude-opus-5-5")
    key_run(host["runs"], "B-050", 1, at("2026-09-01 10:00"), 50.0, "claude-opus-5-5")     # older than 60 days
    s = budget.key_spend(host["runs"], NOW)
    assert s["spent"] == [{"day": "2026-12-04", "usd": 2.0}, {"day": "2026-12-05", "usd": 0.16}]
    assert s["week_usd"] == pytest.approx(2.16) and s["fable_usd"] == pytest.approx(0.16)


def test_credit_set_is_the_manual_billing_reading_and_a_bad_grant_is_refused(host):
    r = budget.credit_set(["API credit (Max)=96.58@2026-12-20T01:00:00+01:00",
                           "API credit (Ultra)=129.88@2026-12-26T11:02:00+01:00"], 4.98, "da", NOW)
    assert r["source"] == "owner's word" and r["side"] == "awb"
    assert json.loads((host["state"] / "billing.json").read_text())["grants"][0]["name"] == "API credit (Max)"
    assert oct((host["state"] / "billing.json").stat().st_mode & 0o777) == "0o600"
    with pytest.raises(budget.BudgetFailed):
        budget.credit_set(["Max 96"], 0, None, NOW)


def test_the_statusline_keeps_the_weekly_window_and_prints_one_short_line(host):
    budget.observe_sub(84, "2026-12-06T00:00:00Z", {"fable": 100}, False, "app usage", NOW - 60)
    line = budget.statusline(json.dumps({"rate_limits": {"seven_day": {"used_percentage": 86,
                                                                         "resets_at": int(at("2026-12-06 00:00"))}}}),
                             NOW)
    assert line.startswith("week 86% · fable closed · credit ")
    sub = json.loads((host["state"] / "sub.json").read_text())
    assert sub["weekly"] == 86 and sub["models"] == {"fable": 100} and sub["source"] == "statusline"
    assert budget.statusline("not json", NOW).startswith("week")


# --------------------------------------------------------------------------- the decision and the runner

def test_decide_apply_hands_the_runner_the_key_and_the_cap_and_the_runner_follows(host):
    (host["state"]).mkdir(parents=True)
    (host["state"] / "billing.json").write_text(json.dumps(core.billing_reading(BILLING)), encoding="utf-8")
    d = budget.decide(True, NOW, host["runs"])
    assert d["credit"]["mode"] == "spend" and d["applied"]["runner_pot"] == "key"
    part = json.loads((host["runs"] / "budget-decision.json").read_text())
    assert part["runner_pot"] == "key" and part["keep_models_on_key"] is True
    assert oct((host["runs"] / "budget-decision.json").stat().st_mode & 0o777) == "0o600"
    # the runner: on the key without a limit hit, the cap of the decision, opus kept
    assert buildbudget.choose("auto", host["runs"], NOW + 60, 25) == ("key", None)
    assert buildbudget.effective_cap("auto", host["runs"], NOW + 60, 25) == pytest.approx(part["key_cap_usd"])
    assert buildbudget.keep_models("auto", host["runs"], NOW + 60) is True
    assert "the model budget spends the credit" in buildbudget.mode_line("auto", host["runs"], NOW + 60, 25)
    # pinned modes and an old decision ignore it
    assert buildbudget.choose("login", host["runs"], NOW + 60, 25) == ("login", None)
    assert buildbudget.choose("auto", host["runs"], NOW + 3 * 3600, 25) == ("login", None)
    # at the cap the runner goes back to the login instead of waiting
    buildbudget.record(host["runs"], NOW, "B-120", 1, "session", part["key_cap_usd"], "reported")
    assert buildbudget.choose("auto", host["runs"], NOW + 60, 25) == ("login", None)


def test_login_only_holds_the_queue_on_a_limit_hit_instead_of_the_key(host):
    runs = host["runs"]
    (runs / "budget-decision.json").write_text(json.dumps(
        {"version": 1, "until": core.iso(NOW + 3600), "runner_pot": "login-only", "key_cap_usd": None,
         "keep_models_on_key": False}), encoding="utf-8")
    buildbudget.hit(runs, NOW, int(NOW + 1800))
    assert buildbudget.choose("auto", runs, NOW + 10, 25) == ("login", buildbudget.HOLD_LIMIT)
    (runs / "budget-decision.json").write_text('{"version": 1, "until": "x", "runner_pot": "key"}', encoding="utf-8")
    assert buildbudget.decision(runs, NOW) is None
    assert buildbudget.choose("auto", runs, NOW + 10, 25) == ("key", None)


def test_a_pinned_host_never_gets_a_runner_part(host):
    host["conf"].write_text("build_model = key\n", encoding="utf-8")
    budget.decide(True, NOW, host["runs"])
    assert not (host["runs"] / "budget-decision.json").exists()
    assert (host["state"] / "decision.json").exists()


def test_a_broken_rules_file_stops_the_decision_instead_of_spending_more(host):
    host["rules"].write_text("auto_key_cap_max_usd = lots\n", encoding="utf-8")
    with pytest.raises(budget.BudgetFailed):
        budget.decide(True, NOW, host["runs"])
    assert budget.main(["decide", "--apply"]) == 2


# --------------------------------------------------------------------------- the shared file

def test_sync_reads_the_owner_shares_home_and_billing_and_writes_only_awb(host):
    bucket = Bucket({"budget/shares.json": {"version": 1, "by": "owner", "confirmed_at": "2026-12-05T13:00:00+01:00",
                                            "shares": {"awb": 200, "home": 26}, "core_sha256": ""},
                     "budget/home.json": {"version": 1, "side": "home", "at": "2026-12-05T11:00:00Z",
                                          "spent": [{"day": "2026-12-05", "usd": 1.0}], "request": None},
                     "budget/billing.json": BILLING})
    key_run(host["runs"], "B-118", 1, at("2026-12-05 11:00"), 0.16, "claude-fable-5-2")
    lines = budget.sync(NOW, bucket, host["runs"])
    assert bucket.puts == ["budget/awb.json"]
    # the bucket copy is compared, never taken (P1-2 of the attacker review of 2026-12-05)
    assert lines[0].startswith("shares.json: differs from this host, not taken")
    mine = json.loads(bucket.objects["budget/awb.json"])
    assert mine["side"] == "awb" and mine["fable_credit_usd"] == pytest.approx(0.16)
    assert json.loads((host["state"] / "billing.json").read_text())["source"] == "home billing reading"
    v = budget.view(NOW)
    assert v["credit"]["source"] == "home billing reading" and status_shape.budget_ok(v)


def test_sync_refuses_a_billing_reading_of_the_workbench_side_and_shares_that_are_not_the_owners(host):
    bucket = Bucket({"budget/shares.json": {"version": 1, "by": "home", "confirmed_at": "2026-12-05T13:00:00Z",
                                            "shares": {"awb": 1, "home": 225}},
                     "budget/billing.json": dict(BILLING, side="awb")})
    lines = budget.sync(NOW, bucket, host["runs"])
    assert "refused" in lines[0] and lines[2].startswith("billing.json: refused")
    assert not (host["state"] / "shares.json").exists() and not (host["state"] / "billing.json").exists()


def test_a_stale_home_billing_reading_is_marked_and_switches_nothing(host):
    old = dict(BILLING, read_at="2026-11-25T08:00:00+01:00")
    lines = budget.sync(NOW, Bucket({"budget/billing.json": old}), host["runs"])
    assert "stale" in lines[2]
    d = budget.decide(True, NOW, host["runs"])
    assert d["credit"]["mode"] == "unknown" and d["applied"]["runner_pot"] == "login"


def test_share_accept_needs_the_owners_words_and_writes_shares_json(host):
    bucket = Bucket({})
    budget.share_propose(180, 46, "the home harness runs a long eval")
    with pytest.raises(budget.BudgetFailed):
        budget.share_accept(180, 46, "", NOW, bucket)
    r = budget.share_accept(180, 46, "D1 - D5 - da", NOW, bucket)
    assert bucket.puts == ["budget/shares.json"] and r["by"] == "owner" and len(r["core_sha256"]) == 64
    assert not (host["state"] / "request.json").exists()


def test_sync_without_a_bucket_in_the_rules_says_so(host):
    with pytest.raises(budget.BudgetFailed, match="no exchange bucket"):
        budget.sync(NOW)


# --------------------------------------------------------------------------- rules, model, console

def test_rules_set_keeps_a_dated_backup_and_refuses_an_unknown_rule(host):
    host["rules"].write_text("# owner rules\nauto_runner_pot = yes\n", encoding="utf-8")
    assert budget.rules_set("auto_key_cap_max_usd", "60", NOW) == "auto_key_cap_max_usd = 60"
    assert budget.load_rules()["auto_key_cap_max_usd"] == 60.0
    assert len(list(host["rules"].parent.glob("budget-rules.conf.bak-*"))) == 1
    with pytest.raises(core.BudgetError):
        budget.rules_set("spend_everything", "yes", NOW)


def test_the_model_command_and_the_console_field(host, capsys):
    assert budget.main(["model", "build"]) == 0
    assert capsys.readouterr().out.strip() == "claude-opus-5-5 login"
    v = budget.tick(NOW)
    assert status_shape.budget_ok(v) and status_shape.budget_ok({"readable": False})
    assert not status_shape.budget_ok(dict(v, extra=1))
    status = {"written": "2026-12-05T12:00:00+00:00", "vault": {}, "keys": {}, "deployed": {}, "page": {},
              "budget": v}
    code, data = owner_actions.answer("/api/owner/state", status, NOW)
    assert code == 200 and data["budget"]["runner"]["build_mode"] == "auto"
    code, data = owner_actions.answer("/api/owner/state", dict(status, budget=None) and
                                      {k: x for k, x in status.items() if k != "budget"}, NOW)
    assert data["budget"] == {"readable": False}


def test_the_serving_runner_ticks_the_budget_once_a_minute_and_a_test_runner_never(monkeypatch, tmp_path):
    from types import SimpleNamespace

    from awb import buildrun

    calls = []
    monkeypatch.setattr(budget, "tick", lambda now=None, runs=None: calls.append((now, runs)) or {})
    clock = {"t": NOW}
    h = SimpleNamespace(build_mode="none", model="login", runs=tmp_path, wall=lambda: clock["t"], quiet=True)
    r = buildrun.Runner(h)
    assert r.budget_tick() is None and calls == []
    r.serving = True
    r.budget_tick()
    clock["t"] += 30
    r.budget_tick()
    clock["t"] += 31
    r.budget_tick()
    assert calls == [(NOW, tmp_path), (NOW + 61, tmp_path)]


# --------------------------------------------------------------------------- under sudo (live 2026-12-05 after f7c98a2)

def test_rules_set_by_root_leaves_the_file_and_its_backup_to_group_awb_640(host, monkeypatch):
    import grp
    import os

    calls = []
    monkeypatch.setattr(os, "geteuid", lambda: 0)
    monkeypatch.setattr(grp, "getgrnam", lambda name: type("G", (), {"gr_gid": 1001})() if name == "awb"
                        else (_ for _ in ()).throw(KeyError(name)))
    monkeypatch.setattr(os, "chown", lambda path, uid, gid: calls.append((Path(path).name.split(".bak-")[0]
                                                                          + (".bak" if ".bak-" in str(path) else ""),
                                                                          uid, gid)))
    host["rules"].write_text("auto_runner_pot = yes\n", encoding="utf-8")
    host["rules"].chmod(0o600)
    budget.rules_set("bucket", "awb-xchg-503", NOW)
    assert sorted(calls) == [("budget-rules.conf", 0, 1001), ("budget-rules.conf.bak", 0, 1001)]
    assert oct(host["rules"].stat().st_mode & 0o777) == "0o640"
    backup = next(host["rules"].parent.glob("budget-rules.conf.bak-*"))
    assert oct(backup.stat().st_mode & 0o777) == "0o640"


def test_rules_set_by_the_owner_changes_no_owner_or_group(host, monkeypatch):
    import os

    monkeypatch.setattr(os, "chown", lambda *a: pytest.fail("chown as the owner"))
    budget.rules_set("bucket", "awb-xchg-503", NOW)
    assert budget.load_rules()["bucket"] == "awb-xchg-503"


def test_under_sudo_share_accept_runs_as_the_owner_and_rules_set_stays_root(host, monkeypatch):
    import os
    import pwd

    steps, seen = [], []
    for name in ("HOME", "USER", "LOGNAME"):
        monkeypatch.setenv(name, os.environ.get(name, "x"))
    monkeypatch.setattr(os, "geteuid", lambda: 0)
    monkeypatch.setenv("SUDO_USER", "owner")
    monkeypatch.setattr(pwd, "getpwnam", lambda name: type("P", (), {"pw_uid": 1000, "pw_gid": 1000,
                                                                       "pw_dir": "/srv/owner-home"})())
    monkeypatch.setattr(os, "initgroups", lambda user, gid: steps.append(("initgroups", user, gid)))
    monkeypatch.setattr(os, "setgid", lambda gid: steps.append(("setgid", gid)))
    monkeypatch.setattr(os, "setuid", lambda uid: steps.append(("setuid", uid)))
    monkeypatch.setattr(budget, "share_accept", lambda a, h, w: seen.append((a, h, w, os.environ["HOME"])) or
                        {"shares": {"awb": a, "home": h}, "confirmed_at": "2026-12-05T13:00:00Z"})
    assert budget.main(["share", "accept", "200", "26", "--owner-word", "D1 - D5 - da"]) == 0
    assert steps == [("initgroups", "owner", 1000), ("setgid", 1000), ("setuid", 1000)]
    assert seen == [(200.0, 26.0, "D1 - D5 - da", "/srv/owner-home")]
    steps.clear()
    monkeypatch.setattr(os, "chown", lambda *a: None)
    monkeypatch.setattr("grp.getgrnam", lambda name: type("G", (), {"gr_gid": 1001})())
    assert budget.main(["rules", "set", "bucket", "awb-xchg-503"]) == 0
    assert steps == []


@pytest.mark.parametrize("sudo_user", ["", "root"])
def test_root_without_an_owner_behind_sudo_is_refused(host, monkeypatch, capsys, sudo_user):
    import os
    import pwd

    monkeypatch.setattr(os, "geteuid", lambda: 0)
    monkeypatch.setenv("SUDO_USER", sudo_user)
    monkeypatch.setattr(pwd, "getpwnam", lambda name: type("P", (), {"pw_uid": 0, "pw_gid": 0, "pw_dir": "/root"})())
    monkeypatch.setattr(os, "setuid", lambda uid: pytest.fail("no drop"))
    assert budget.main(["show"]) == 2
    assert "run awb budget as the owner" in capsys.readouterr().err


# --------------------------------------------------------------------------- attacker review of 2026-12-05

def test_p1_1_a_reading_dated_in_the_future_is_refused_and_never_pins_spend(host):
    future = dict(BILLING, read_at="2030-01-01T00:00:00+01:00")
    with pytest.raises(core.BudgetError, match="future"):
        core.billing_reading(future, NOW)
    budget.credit_set(["API credit (Max)=3@2026-12-20T01:00:00+01:00"], 1.0, "his reading", NOW)
    home = {"version": 1, "side": "home", "at": "2099-01-01T00:00:00Z", "spent": [], "request": None}
    lines = budget.sync(NOW, Bucket({"budget/billing.json": future, "budget/home.json": home}), host["runs"])
    assert "billing.json: refused (time in the future)" in lines and "home.json: refused (time in the future)" in lines
    assert json.loads((host["state"] / "billing.json").read_text())["source"] == "owner's word"
    assert budget.decide(True, NOW, host["runs"])["credit"]["mode"] == "save"
    # a future reading already lying in the state folder counts as none, and so does a subscription reading
    (host["state"] / "billing.json").write_text(json.dumps(core.billing_reading(future)), encoding="utf-8")
    assert budget.decide(False, NOW, host["runs"])["credit"]["mode"] == "unknown"
    sub = {"version": 1, "weekly": 10, "models": {}, "reset": "2026-12-06T00:00:00Z", "read_at": "2030-01-01T00:00:00Z"}
    with pytest.raises(core.BudgetError, match="future"):
        core.sub_reading(sub, NOW)
    assert core.sub_mode(core.sub_reading(sub), dict(core.RULE_DEFAULTS), NOW)["mode"] == "unknown"


def test_p1_2_shares_in_the_bucket_are_compared_never_taken(host):
    budget.share_accept(200, 26, "D1 - D5 - da", NOW, Bucket({}))
    forged = {"version": 1, "by": "owner", "confirmed_at": "2026-12-05T11:50:00Z",
              "shares": {"awb": 100000, "home": 0}, "core_sha256": ""}
    lines = budget.sync(NOW + 60, Bucket({"budget/shares.json": forged}), host["runs"])
    assert lines[0].startswith("shares.json: differs from this host, not taken; the owner's shares awb 200.00")
    st = budget.state(NOW + 60, host["runs"])
    assert st["shares"]["shares"] == {"awb": 200.0, "home": 26.0}
    # a forged far-future copy never blocks his next share accept
    far = dict(forged, confirmed_at="2099-01-01T00:00:00Z")
    lines = budget.sync(NOW + 120, Bucket({"budget/shares.json": far}), host["runs"])
    assert lines[0].startswith("shares.json: refused (time in the future)")
    r = budget.share_accept(180, 46, "his word", NOW + 180, Bucket({}))
    assert budget.state(NOW + 180, host["runs"])["shares"]["shares"] == r["shares"] == {"awb": 180.0, "home": 46.0}


def test_p2_4_the_fable_cap_binds_the_runner_and_counts_the_home_side(host):
    state = {"billing": core.billing_reading(BILLING), "awb": {"spent": [], "week_usd": 0.0},
             "fable_credit_usd": 100.0, "home_fable_usd": 60.0}
    d = core.evaluate(state, dict(core.RULE_DEFAULTS), "auto", NOW)
    assert d["fable_credit_usd"] == 160.0 and d["applied"]["fable_on_key"] is False
    assert d["applied"]["runner_pot"] == "key" and d["models"]["judgment"]["model"] == "opus"
    runs = host["runs"]
    part = {"version": 1, "until": core.iso(NOW + 3600), "runner_pot": "key", "key_cap_usd": None,
            "keep_models_on_key": True, "fable_on_key": False}
    (runs / "budget-decision.json").write_text(json.dumps(part), encoding="utf-8")
    assert buildbudget.key_model("auto", runs, NOW, "fable", "a design task") == "opus"
    assert buildbudget.key_model("auto", runs, NOW, "opus", "a build task") == "opus"
    (runs / "budget-decision.json").write_text(json.dumps(dict(part, fable_on_key=True)), encoding="utf-8")
    assert buildbudget.key_model("auto", runs, NOW, "fable", "a design task") == "fable"
    # the runner part that decide writes carries the cap
    (host["state"]).mkdir(parents=True, exist_ok=True)
    (host["state"] / "billing.json").write_text(json.dumps(core.billing_reading(BILLING)), encoding="utf-8")
    key_run(runs, "B-121", 1, NOW - 600, 151.0, "claude-fable-5-2")
    budget.decide(True, NOW, runs)
    assert json.loads((runs / "budget-decision.json").read_text())["fable_on_key"] is False


def test_p3_1_a_lapsed_grant_absorbs_no_spend():
    b = core.billing_reading(BILLING)
    after = at("2026-12-21 12:00")                                 # the Max grant lapsed on 2026-12-20
    est = core.estimate(b, 10.0, 0.0, after)
    assert [g["estimate_usd"] for g in est["grants"]] == [0.0, 119.88]
    assert est["purchased_usd"] == 4.98


def test_p3_2_an_object_larger_than_the_cap_is_never_fetched(host):
    class Big(Bucket):
        def head(self, key):
            return {"content-length": str(5 << 30)} if key == "budget/shares.json" else None

        def get(self, key, to, if_match=None):
            pytest.fail("fetched before the size check")

    with pytest.raises(budget.BudgetFailed, match="larger than 256 KiB"):
        budget.sync(NOW, Big({}), host["runs"])


def test_p3_4_root_ignores_the_path_variables(host, monkeypatch, tmp_path):
    import os

    monkeypatch.setenv("AWB_BUDGET_RULES", str(tmp_path / "elsewhere.conf"))
    monkeypatch.setenv("AWB_BUDGET_DIR", str(tmp_path / "elsewhere"))
    assert budget.rules_path() == tmp_path / "elsewhere.conf"
    monkeypatch.setattr(os, "geteuid", lambda: 0)
    assert budget.rules_path() == Path(budget.RULES_FILE) == host["rules"]
    assert budget.state_dir() != tmp_path / "elsewhere"


# --------------------------------------------------------------------------- live on 88cf3ba, 2026-12-05

def test_show_after_a_sync_counts_the_new_billing_and_home_readings_at_once(host):
    # the tick of the minute before wrote a decision without a billing reading or a home side, valid for two hours
    before = budget.decide(True, NOW, host["runs"])
    assert before["credit"]["mode"] == "unknown" and "the home harness has not reported its spend" in before["warnings"]
    home = {"version": 1, "side": "home", "at": "2026-12-05T11:00:00Z",
            "spent": [{"day": "2026-12-%02d" % d, "usd": 0.5} for d in range(1, 6)], "request": None}
    lines = budget.sync(NOW + 60, Bucket({"budget/billing.json": BILLING, "budget/home.json": home}), host["runs"])
    assert "home.json: 5 days, written 2026-12-05T11:00:00Z" in lines
    d = budget.current(NOW + 120)
    assert d["credit"]["mode"] != "unknown" and d["credit"]["why"] != "no billing reading"
    assert not [w for w in d["warnings"] if "home harness" in w or "billing" in w]
    assert budget.view(NOW + 120)["credit"]["source"] == "home billing reading"


def test_shares_name_the_policy_version_and_an_edit_of_the_core_file_alone_changes_nothing(host):
    mine = budget.share_accept(200, 26, "D1 - D5 - da", NOW, Bucket({}))
    assert mine["core_version"] == core.CORE_VERSION
    # the same shares, accepted before a deploy that changed a line of budget_core.py: another file hash
    copy = dict(mine, core_sha256="0" * 64)
    lines = budget.sync(NOW + 60, Bucket({"budget/shares.json": copy}), host["runs"])
    assert lines[0].startswith("shares.json: the same as the owner's shares awb 200.00")
    assert not [x for x in lines if "budget_core" in x or "policy version" in x]
    lines = budget.sync(NOW + 60, Bucket({"budget/shares.json": dict(copy, core_version=core.CORE_VERSION + 1)}),
                        host["runs"])
    assert "shares.json: confirmed under budget policy version %d, this host runs version %d" % (
        core.CORE_VERSION + 1, core.CORE_VERSION) in lines
