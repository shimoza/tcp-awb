"""Facts are rechecked by change, not by time (the owner's word of 2026-12-05).

1. A live fact of the class stable has no time expiry (`expires: none`); availability, stock, flavor lists and quotas
   keep the days of their class, and so does every grade but live. `awb kb migrate-expiry --dry-run|--go`.
2. The recheck queue takes a fact on a reason only (a dispute, a changed section of the service description, a
   changed docs page, a release note, a refute or amendment at the last check, its timer, never checked live), prints
   the reason of each entry in the dry run, orders the run by the error rate of the service and class, lets a fact
   confirmed unchanged three times leave the queue, and names a running resource of a project as a read-only path.
3. The check history (awb/factstats.py): who writes it, the error rates, wasted rechecks, weekly growth, the view of
   the owner console.

Every entry, id and value here is invented; nothing leaves the process.
"""
from __future__ import annotations

import datetime
import json
import re
from pathlib import Path

import pytest

from awb import cli, factstats, kb
from awb.tcp import owner, recheck, refresh, services, tenants
from awb.tcp.web import contract, owner_actions
from tests import fixtures
from tests.test_recheck import OLD, PROJECT, READ_BLOCK, TENANT, Cloud, go, project, write_block  # noqa: F401
from tests.test_web_owner_api import site  # noqa: F401

TODAY = datetime.date.today()
ROOT = Path(__file__).resolve().parents[1]


def add(statement, **kw):
    args = dict(scope="tcp", tags=["vpc"], grade="live", cls="stable", source="live API call, eu-de")
    args.update(kw)
    return kb.add(statement, **args)


def hist(*rows):
    factstats.record([factstats.Check(*r) for r in rows])


# --------------------------------------------------------------------------- 1: the expiry


@pytest.mark.parametrize("cls, tags, statement, kind", [
    ("availability", ["vpc"], "A VPC peering works across projects", "availability"),
    ("stable", ["ecs"], "ECS flavor s3.large.2 is offered in eu-de", "flavor list"),
    ("stable", ["iam"], "The IAM user quota is 500 per tenant", "quota"),
    ("stable", ["ecs"], "The GPU flavors of eu-de are sold out in the evening", "stock"),
    ("stable", ["vpc"], "A VPC keeps its CIDR after creation", ""),
])
def test_short_kind_names_what_changes_by_itself(cls, tags, statement, kind):
    assert kb.short_kind(cls, tags, statement) == kind


def test_a_live_stable_fact_has_no_timer_and_the_others_keep_theirs(home):
    plain = add("A VPC keeps its CIDR after creation")
    assert plain.expires == kb.NEVER and not plain.timed and not plain.is_expired(TODAY + datetime.timedelta(days=9999))
    assert "expires: none" in plain.path.read_text(encoding="utf-8")
    assert kb.get(plain.id).expires == kb.NEVER                          # parses back
    flav = add("ECS flavor s3.large.2 is offered in eu-de", tags=["ecs"])
    assert flav.expires == (TODAY + datetime.timedelta(days=365)).isoformat()
    docs = add("A subnet keeps its gateway after creation", grade="docs")
    assert docs.expires == (TODAY + datetime.timedelta(days=365)).isoformat()
    api = add("Security group rules are listed with GET on the rules path", cls="api")
    assert api.expires == kb.NEVER                     # a changed API shows up as a release note or a docs change
    quota = add("The ECS quota of a project counts instances, cores and RAM in one answer", cls="api")
    assert quota.expires == (TODAY + datetime.timedelta(days=180)).isoformat()    # a quota keeps the class timer
    old = add("An EIP keeps its address while bound", grade="docs", checked=OLD)
    again = kb.recheck(old.id, grade="live", source="live API call, eu-de")
    assert again.expires == kb.NEVER                                     # a live check ends the timer
    assert kb.verify_text(plain.path.read_text(encoding="utf-8"), plain.path.name, home.register) == []


def test_verify_refuses_none_on_a_fact_that_keeps_a_timer(home):
    e = add("ECS flavor s3.large.2 is offered in eu-de", tags=["ecs"])
    text = e.path.read_text(encoding="utf-8").replace("expires: %s" % e.expires, "expires: none")
    assert any("flavor list changes by itself" in p for p in kb.verify_text(text, e.path.name, home.register))


def test_migrate_expiry_shows_the_plan_first_and_writes_only_with_go(home, capsys):
    stable = add("A VPC keeps its CIDR after creation")
    # an entry of the old rule: a live stable fact with the date of its class
    kb._write_atomic(stable.path, kb.render(kb._replace(stable, expires=kb.expires_for(stable.checked, "stable"))))
    flav = add("ECS flavor s3.large.2 is offered in eu-de", tags=["ecs"])
    # a short-lived fact that carries none by a hand edit gets its date back
    kb._write_atomic(flav.path, kb.render(kb._replace(flav, expires=kb.NEVER)))
    docs = add("A subnet keeps its gateway after creation", grade="docs")
    before = {e.id: e.path.read_text(encoding="utf-8") for e in (stable, flav, docs)}
    assert cli.main(["kb", "migrate-expiry"]) == 2 and "--dry-run or --go" in capsys.readouterr().err
    assert cli.main(["kb", "migrate-expiry", "--dry-run"]) == 0
    out = capsys.readouterr().out
    assert "%s: expires %s -> none, holds until a reason (grade live, class stable)" % (
        stable.id, kb.expires_for(stable.checked, "stable")) in out
    assert "%s: expires none -> %s" % (flav.id, kb.expires_for(flav.checked, "stable")) in out
    assert docs.id not in out
    assert "dry run, nothing written: 1 lose their time expiry (live 1), 1 get the date of their class back, " \
           "1 keep their timer (grade docs 1)" in out
    assert {e.id: e.path.read_text(encoding="utf-8") for e in (stable, flav, docs)} == before
    assert cli.main(["kb", "migrate-expiry", "--go"]) == 0
    assert capsys.readouterr().out.splitlines()[-1].startswith("written: 1 lose")
    assert kb.get(stable.id).expires == kb.NEVER and kb.get(flav.id).timed
    assert kb.get(docs.id).path.read_text(encoding="utf-8") == before[docs.id]
    assert "| none |" in (home.kb / "INDEX.md").read_text(encoding="utf-8")
    assert kb.migrate_expiry(go=True)[0] == []                           # a second run has nothing to do


def test_the_dataset_cadence_no_longer_promises_a_yearly_timer():
    from awb.tcp import dataset

    text = dataset.cadence([])
    assert "holds until a reason appears" in text and "after 365" not in text and "stable facts after" not in text


# --------------------------------------------------------------------------- 2: the queue


def test_every_reason_is_named_and_a_dispute_leads(home, project):
    disputed = add("ECS flavor s9.medium.1 is offered in eu-de-01", tags=["ecs"], cls="availability",
                   checked=OLD)
    kb.how(disputed.id, READ_BLOCK)
    assert recheck.dispute(disputed.id, "live read on %s tenant, %s, %s" % (fixtures.CUSTOMER_CODE, PROJECT, TODAY))
    sd = add("The service description lists VPC in section 3.4.1", grade="contract", checked=OLD)
    recheck.request([(sd.id, TODAY, "service description 2026-11-18 section 3.4.1")])
    never = add("A subnet keeps its gateway after creation", grade="docs")
    amended = add("A VPC keeps its CIDR after creation", checked=(TODAY - datetime.timedelta(days=3)).isoformat())
    hist((amended.id, amended.checked, "amended", "live", "recheck run read"))
    quiet = add("An EIP keeps its address while bound")
    p = recheck.pick("read", today=TODAY)
    assert p.reasons[disputed.id][0].startswith("dispute live read on %s tenant" % fixtures.CUSTOMER_CODE)
    assert p.reasons[disputed.id][1].startswith("changes by itself (availability): expires")
    assert p.reasons[sd.id][0].startswith("service description 2026-11-18 section 3.4.1")
    assert p.reasons[amended.id] == ["amended at its check of %s: checked again until it holds once unchanged"
                                     % amended.checked]
    assert [e.id for e in p.never_live] == [never.id] and quiet.id not in p.reasons
    assert [e.id for e in p.run] == [disputed.id]
    assert {e.id for e in p.no_block} == {sd.id, amended.id} and not p.owner
    assert recheck.reason_counts(p) == {"dispute": 1, "service description": 1, "unsettled": 1, "never live": 1}
    code, lines, errors = go(Cloud(), dry_run=True)
    assert code == 0, errors
    i = lines.index("%s: %s" % (disputed.id, kb.get(disputed.id).block["calls"]))
    assert lines[i + 1].startswith("  reason: dispute live read on")
    assert lines[i + 2].startswith("  and: changes by itself (availability)")
    assert "never checked live, docs or contract only: 1 (%s)" % never.id in lines
    assert lines[-1] == "queue by reason: dispute 1, never live 1, service description 1, unsettled 1"
    assert [r for r in recheck.requests() if r[2].startswith("dispute ")][0][0] == disputed.id
    assert ("disputed", "dispute") in [(c.outcome, c.why) for c in factstats.load() if c.id == disputed.id]


def test_a_confirmed_check_settles_an_amended_fact(home):
    e = add("A VPC keeps its CIDR after creation", checked=(TODAY - datetime.timedelta(days=3)).isoformat())
    hist((e.id, e.checked, "amended", "live", ""))
    assert e.id in recheck.pick("read", today=TODAY).reasons
    hist((e.id, TODAY.isoformat(), "confirmed", "live", ""))
    kb.recheck(e.id, grade="live", source="live API call, eu-de")
    assert e.id not in recheck.pick("read", today=TODAY).reasons


def test_a_negative_keeps_its_timer_because_no_docs_change_would_bring_it_back(home):
    neg = add("ECS offers no gadgets endpoint in eu-de", cls="api",
              tried=["GET of the gadgets path answered 404", "the flavor list beside it answered 200"])
    assert neg.expires == (TODAY + datetime.timedelta(days=180)).isoformat()
    again = kb.recheck(neg.id, grade="live", source="live API call, eu-de")
    assert again.expires != kb.NEVER and kb.verify_text(again.path.read_text(encoding="utf-8"), again.path.name,
                                                       home.register) == []
    assert kb.timer_label("live", "api", tried=neg.tried) == "negative"


def test_three_unchanged_confirmations_take_a_timer_fact_out_until_a_reason(home):
    e = add("A subnet keeps its gateway after creation", grade="docs", checked=OLD)
    for d in ("2026-09-01", "2026-10-01", "2026-11-01"):
        hist((e.id, d, "confirmed", "docs", "log-check"))
    p = recheck.pick("read", today=TODAY)
    assert [x.id for x in p.left] == [e.id] and e.id not in [x.id for x in p.never_live]
    assert "left the queue, confirmed unchanged 3 times: 1 (%s)" % e.id in recheck.list_lines(p)
    recheck.request([(e.id, TODAY, "docs mirror virtual-private-cloud/subnets.rst")])
    p = recheck.pick("read", today=TODAY)
    assert e.id in p.reasons and not p.left                              # a reason brings it back


def test_a_short_lived_fact_never_leaves_the_queue_however_often_it_held(home):
    e = add("ECS flavor s9.medium.1 is offered in eu-de-01", tags=["ecs"], cls="availability", checked=OLD)
    kb.how(e.id, READ_BLOCK)
    for d in ("2026-09-01", "2026-10-01", "2026-11-01", "2026-11-15"):
        hist((e.id, d, "confirmed", "live", "recheck run read"))
    p = recheck.pick("read", today=TODAY)
    assert [x.id for x in p.run] == [e.id] and not p.left
    assert factstats.wasted(kb.load(), factstats.load())[0]["left_queue"] is False


def test_the_run_takes_the_service_with_the_higher_error_rate_first(home):
    calm = add("ECS flavor s9.medium.1 is offered in eu-de-01", tags=["ecs"], cls="availability", checked=OLD)
    shaky = add("RDS flavor rds.mysql.large is offered in eu-de-01", tags=["rds"], cls="availability",
                checked=(TODAY - datetime.timedelta(days=200)).isoformat())
    for e in (calm, shaky):
        kb.how(e.id, READ_BLOCK)
    assert [x.id for x in recheck.pick("read", today=TODAY).run] == [calm.id, shaky.id]   # no history: by expiry
    other = add("RDS keeps automated backups for seven days by default", tags=["rds"], grade="live")
    hist((other.id, "2026-11-01", "refuted", "docs", ""), (other.id, "2026-11-02", "amended", "docs", ""),
         (calm.id, "2026-10-01", "confirmed", "live", ""))
    assert [x.id for x in recheck.pick("read", today=TODAY).run] == [shaky.id, calm.id]


def test_a_running_resource_of_a_project_is_named_as_a_read_only_path(home, project, monkeypatch):
    gpu = add("A GPU flavor needs the driver image of the vendor", tags=["ecs"], grade="docs", checked=OLD)
    kb.how(gpu.id, write_block().replace("tier: write", "tier: decision").replace("needs: none", "needs: a GPU flavor"))
    db = add("RDS keeps automated backups for seven days by default", tags=["rds"], grade="docs", checked=OLD)
    snap = {"items": [{"handle": "ecs-7", "kind": "ecs", "size": "pi2.2xlarge.4", "project": PROJECT,
                       "state": "ACTIVE", "created": "2026-11-30T10:00:00Z"},
                      {"handle": "ecs-8", "kind": "ecs", "size": "s3.large.2", "project": "-", "state": "ACTIVE"},
                      {"handle": "rds-2", "kind": "rds", "size": "rds.pg.large", "project": "-",
                       "state": "ACTIVE"},
                      {"handle": "ecs-9", "kind": "ecs", "size": "p3.2xlarge.8", "project": PROJECT,
                       "state": "SHUTOFF"}]}
    monkeypatch.setattr(tenants, "load", lambda p: [type("T", (), {"alias": "test-1"})()])
    monkeypatch.setattr(tenants, "latest", lambda p, alias: snap)
    paths = recheck.read_only_paths(kb.load(), home)
    assert paths[gpu.id][0].startswith("gpu ecs-7 runs in %s on test-1 (size pi2.2xlarge.4, since 2026-11-30): "
                                       "read it with GET" % PROJECT)
    assert len(paths[gpu.id]) == 1                                       # ecs-9 is stopped
    assert db.id not in paths                                            # rds-2 belongs to no project
    lines = recheck.list_lines(recheck.pick("read", today=TODAY), paths)
    assert any(x.startswith("    read-only path: gpu ecs-7") for x in lines)


def test_an_unrelated_running_server_is_never_offered_as_a_read_only_path(home, project, monkeypatch):
    """2026-12-10: one ECS of a project was offered under every fact of the owner's list, OBS in eu-nl, MRS, HSS
    and DRS among them. A path needs the entry's own service and its flavor family or the resource by name."""
    obs = add("OBS in eu-nl serves a bucket to a server in another region", tags=["obs"], grade="docs", checked=OLD)
    mrs = add("An MRS cluster node uses the flavor s3.xlarge.2 at least", tags=["mrs"], grade="docs", checked=OLD)
    hss = add("HSS protects an elastic cloud server after the agent install", tags=["hss"], grade="docs",
              checked=OLD)
    other = add("ECS flavor c4.large.2 is offered in eu-de-01", tags=["ecs"], grade="docs", checked=OLD)
    same = add("ECS flavor s3.xlarge.4 is offered in eu-de-02", tags=["ecs"], grade="docs", checked=OLD)
    named = add("An ECS keeps its system disk after a stop, as ecs-33 shows", tags=["ecs"], grade="docs",
                checked=OLD)
    snap = {"items": [{"handle": "ecs-33", "kind": "ecs", "size": "s3.large.2", "project": PROJECT,
                       "state": "ACTIVE"}]}
    monkeypatch.setattr(tenants, "load", lambda p: [type("T", (), {"alias": "test-1"})()])
    monkeypatch.setattr(tenants, "latest", lambda p, alias: snap)
    paths = recheck.read_only_paths(kb.load(), home)
    for unrelated in (obs, mrs, hss, other):
        assert unrelated.id not in paths, unrelated.statement
    assert paths[same.id][0].startswith("ecs ecs-33 runs in %s on test-1" % PROJECT)
    assert paths[named.id][0].startswith("ecs ecs-33 runs in %s" % PROJECT)


def test_a_dispute_needs_a_clean_source_and_a_standing_entry(home, capsys):
    e = add("A VPC keeps its CIDR after creation")
    assert cli.main(["kb", "dispute", "--source", "\u0447\u0442\u0435\u043d\u0438\u0435 on test-1", e.id]) == 1
    assert "not in English" in capsys.readouterr().err
    assert cli.main(["kb", "dispute", "--source", "live read on test-1, %s, %s" % (PROJECT, TODAY), e.id]) == 0
    assert "the next weekly recheck takes it first" in capsys.readouterr().out
    assert cli.main(["kb", "dispute", "--source", "live read on test-1, %s, %s" % (PROJECT, TODAY), e.id]) == 0
    assert "open already" in capsys.readouterr().out
    kb.retire(e.id, "replaced by a newer entry")
    assert cli.main(["kb", "dispute", "--source", "x", e.id]) == 2


def _sd(sections: dict[str, tuple[str, str]]) -> str:
    """A service description text: the table of contents of chapter 3, then each section's heading and body."""
    toc = ["3 Services  10", "3.1 Compute  10"] + ["%s %s  %d" % (n, title, 10 + i)
                                                     for i, (n, (title, _)) in enumerate(sections.items())]
    body = ["Front matter.", "", "3 Services", "3.1 Compute", "Compute services."]
    for n, (title, text) in sections.items():
        body += ["%s %s" % (n, title), text, ""]
    return "\n".join(toc) + "\n\n" + "\n".join(body) + "\n4 General provisions\n"


def test_a_new_revision_requests_only_the_facts_resting_on_a_changed_section(home, tmp_path):
    base = {"3.1.%d" % i: ("Filler number %d" % i, "Filler text %d." % i) for i in range(3, 25)}
    base["3.1.1"] = ("Elastic Cloud Server", "Elastic Cloud Server (ECS) offers servers. Flavors s3 and s9.")
    base["3.1.2"] = ("Virtual Private Cloud", "Virtual Private Cloud (VPC) offers networks.")
    new = dict(base)
    new["3.1.1"] = ("Elastic Cloud Server", "Elastic Cloud Server (ECS) offers servers. Flavors s3, s9 and p6e.")
    old_path, new_path = tmp_path / "old.txt", tmp_path / "new.txt"
    old_path.write_text(_sd(base), encoding="utf-8")
    new_path.write_text(_sd(new), encoding="utf-8")
    assert services.changed_sections(_sd(base), _sd(new)) == {"3.1.1"}
    ecs = add("The service description lists ECS with the flavors s3 and s9", tags=["ecs"], grade="contract")
    vpc = add("The service description lists VPC as a network service", tags=["vpc"], grade="contract")
    live_sd = add("ECS servers are offered as the service description says", tags=["ecs"],
                  source="service description section 3.1.1")
    live = add("ECS servers keep their disks after a stop", tags=["ecs"])
    loose = add("The general terms apply to every order", tags=["other"], grade="contract")
    part = refresh.Part("mirrors")
    rows = refresh.sd_requests(kb.load(), old_path, new_path, "2026-11-18", TODAY, part)
    got = {i: r for i, _, r in rows}
    assert got == {ecs.id: "service description 2026-11-18 section 3.1.1",
                   live_sd.id: "service description 2026-11-18 section 3.1.1",
                   loose.id: "service description 2026-11-18"}
    assert vpc.id not in got and live.id not in got
    assert part.lines[-1].startswith("service description: 1 section(s) changed (3.1.1); 3 entry(ies)")
    # a text without its sections: every contract entry, as before
    whole = refresh.sd_requests(kb.load(), tmp_path / "gone.txt", new_path, "2026-11-18", TODAY)
    assert {i for i, _, _ in whole} == {ecs.id, vpc.id, loose.id}


# --------------------------------------------------------------------------- 3: the history and its numbers


def test_the_history_keeps_its_form_and_refuses_a_bad_line(home):
    hist(("KB-AAAA", "2026-11-01", "not run", "live", "the cost guard of the recipe", 2, 15))
    rows = factstats.load()
    assert rows == [factstats.Check("KB-AAAA", "2026-11-01", "not run", "live", "cap", 2, 15)]
    path = factstats.history_path()
    assert path.read_text() == "KB-AAAA\t2026-11-01\tnot run\tlive\tcap\t2/15\n"
    with pytest.raises(factstats.StatsError):
        hist(("not-an-id", "2026-11-01", "confirmed", "", ""))
    path.write_text(path.read_text() + "garbage line\nKB-BBBB\t2026-11-02\tconfirmed\tlive\t\t\n")
    assert [c.id for c in factstats.load()] == ["KB-AAAA", "KB-BBBB"]


@pytest.mark.parametrize("text, why", [("cost guard: the recipe creates 3 resources", "cap"),
                                       ("matches line 4 of recipes/DENY.txt (a denied flavor)", "deny list"),
                                       ("needs a person at the console", "console"),
                                       ("the flavor is sold out in eu-de-02", "stock"),
                                       ("no answer (TimeoutError)", "other")])
def test_why_a_check_did_not_run(text, why):
    assert factstats.not_run_why(text) == why


def test_error_rates_wasted_rechecks_and_weekly_growth(home):
    ecs = add("ECS flavor s9.medium.1 is offered in eu-de-01", tags=["ecs"], cls="availability")
    rds = add("RDS keeps automated backups for seven days by default", tags=["rds"])
    monday = TODAY - datetime.timedelta(days=TODAY.weekday())
    hist((ecs.id, "2026-09-01", "confirmed", "live", "", 1, 10), (ecs.id, "2026-10-01", "confirmed", "live", "", 1, 12),
         (ecs.id, "2026-11-01", "not run", "live", "stock"), (ecs.id, "2026-11-02", "confirmed", "live", "", 1, 8),
         (rds.id, monday.isoformat(), "refuted", "docs", ""), (rds.id, monday.isoformat(), "added", "live", ""),
         (rds.id, monday.isoformat(), "amended", "docs", ""))
    entries, checks = kb.load(), factstats.load()
    r = factstats.rates(entries, checks)
    assert r["service"][0] == {"key": "rds", "checks": 2, "errors": 2, "rate": 1.0}
    assert r["grade"][0]["key"] == "docs" and {x["key"] for x in r["class"]} == {"availability", "stable"}
    w = factstats.wasted(entries, checks)
    assert w == [{"id": ecs.id, "service": "ecs", "class": "availability", "streak": 3, "resources": 3,
                  "minutes": 30, "left_queue": False}]                  # availability never leaves
    week = factstats.weekly(entries, checks, TODAY)[0]
    assert week["from"] == monday.isoformat() and (week["added"], week["amended"], week["refuted"]) == (1, 1, 1)
    v = factstats.view(entries, checks, TODAY, queue={"timer": 1})
    assert v["readable"] and v["facts"] == 2 and v["untimed"] == 1 and v["wasted_minutes"] == 30
    assert v["not_run"] == {"stock": 1} and v["queue"] == {"timer": 1}
    assert factstats.priority(rds, r) > factstats.priority(ecs, r)
    data = owner_actions.answer("/api/owner/state", dict(STATUS, facts=v), 0.0)[1]
    assert contract.validate(contract.build(), data["facts"], contract.ref("OwnerFacts")) == []
    from awb import status_shape

    assert status_shape.facts_ok(json.loads(json.dumps(v))) and status_shape.facts_ok({"readable": False})
    bad = json.loads(json.dumps(v))
    bad["wasted"][0]["service"] = "A statement, with a comma and capitals"
    assert not status_shape.facts_ok(bad)


STATUS = {"written": "2026-12-05T18:00:00Z", "vault": {"state": "unlocked", "since": None},
          "keys": {"state": "unlocked", "since": None}, "deployed": {}, "page": {}, "ui_runs": [], "intake": []}


def test_the_commands_of_a_session_write_the_history(home, capsys):
    assert cli.main(["kb", "add", "--scope", "tcp", "--tag", "vpc", "--grade", "live", "--class", "stable",
                     "--source", "live API call, eu-de", "A VPC keeps its CIDR after creation"]) == 0
    kb_id = re.search(r"added (KB-\S+)", capsys.readouterr().out).group(1)
    assert cli.main(["kb", "recheck", "--grade", "live", "--source", "live API call, eu-de", kb_id]) == 0
    assert cli.main(["kb", "amend", kb_id, "A VPC keeps its CIDR after it was created"]) == 0     # wording only
    assert cli.main(["kb", "amend", "--checked", TODAY.isoformat(), kb_id, "A VPC keeps its CIDR for its life"]) == 0
    assert cli.main(["kb", "log-check", "--outcome", "not run", "--why", "needs the console of the tenant",
                     "--cost", "1/5", kb_id]) == 0
    assert [(c.outcome, c.why) for c in factstats.load()] == [("added", ""), ("confirmed", ""), ("amended", ""),
                                                             ("not run", "console")]
    capsys.readouterr()
    assert cli.main(["kb", "history", kb_id]) == 0
    out = capsys.readouterr().out
    assert out.startswith("%s: 4 check(s)" % kb_id) and "lab 1 resource(s), 5 min" in out
    assert cli.main(["kb", "stats"]) == 0
    out = capsys.readouterr().out
    assert "error rate by service: vpc 50% of 2" in out and "week       added" in out
    assert cli.main(["kb", "stats", "--json"]) == 0
    assert json.loads(capsys.readouterr().out)["checks"] == 4
    assert cli.main(["kb", "log-check", "--outcome", "added", kb_id]) == 2


def test_a_recheck_run_writes_one_history_line_per_entry(home, project):
    from tests.test_recheck import entry

    ok = entry("ECS flavor s9.medium.1 is offered in eu-de-01", READ_BLOCK)
    code, lines, errors = go(Cloud())
    assert code == 0, errors
    rows = factstats.load()
    assert [(c.id, c.outcome, c.grade, c.date) for c in rows] == [(ok.id, "confirmed", "live", TODAY.isoformat())]
    kb._write_atomic(kb.get(ok.id).path, kb.render(kb._replace(kb.get(ok.id), checked=OLD,
                                                               expires=kb.expires_for(OLD, "availability"))))
    code, lines, errors = go(Cloud(s9="sellout"))
    assert [c.outcome for c in factstats.load()] == ["confirmed", "refuted"]
    assert recheck.pick("read", today=TODAY).reasons[ok.id][0].startswith("refuted at its check of")


def test_refresh_apply_writes_the_history(home):
    a = add("A VPC keeps its CIDR after creation", checked=OLD)
    b = add("A subnet keeps its gateway after creation", checked=OLD)
    refresh.apply([{"id": a.id, "verdict": "confirmed", "grade": "live", "source": "live API call, eu-de"},
                   {"id": b.id, "verdict": "unchecked", "why": "the check needs the console"}])
    assert [(c.id, c.outcome, c.why) for c in factstats.load()] == [(a.id, "confirmed", "refresh apply"),
                                                                    (b.id, "not run", "console")]


def test_the_owner_status_carries_the_facts_and_rebuilds_them_every_fifteen_minutes(home, monkeypatch):
    add("A VPC keeps its CIDR after creation")
    monkeypatch.setattr(owner, "_FACTS_CACHE", {})
    v = owner.facts(home, now=1000.0)
    assert v["readable"] and v["facts"] == 1 and v["untimed"] == 1
    add("A subnet keeps its gateway after creation", grade="docs")
    assert owner.facts(home, now=1000.0 + 60)["facts"] == 1              # cached
    later = owner.facts(home, now=1000.0 + owner.FACTS_EVERY + 1)
    assert later["facts"] == 2 and later["queue"] == {"never live": 1}
    monkeypatch.setattr(owner, "_FACTS_CACHE", {})
    monkeypatch.setattr(factstats, "view", lambda *a, **k: 1 / 0)
    assert owner.facts(home, now=5.0) == {"readable": False}


def test_the_console_and_the_session_rules_carry_it():
    html = (ROOT / "awb/tcp/web/owner.html").read_text(encoding="utf-8")
    start = html.index('<section class="view" id="v-system"')
    system = html[start:html.index('<section class="view" id="v-budget"')]
    for need in ('id="h-facts"', 'id="facts"', 'href="/facts"'):
        assert need in system, need
    assert "s.facts" in html
    page = (ROOT / "awb/tcp/web/owner-facts.html").read_text(encoding="utf-8")
    for need in ("/api/owner/state", "rates", "weeks", "wasted", "queue"):
        assert need in page, need
    assert "innerHTML" not in page and "http://" not in page and "https://" not in page
    for word in ("awb vault", "awb keys", "sudo", "awb intake", "awb register", "passphrase"):
        assert word not in page, word
    portal = (ROOT / "awb/tcp/web/portal.html").read_text(encoding="utf-8")
    assert "no timer, rechecked on a reason" in portal
    rules = (ROOT / "seal/work-claude/CLAUDE.md").read_text(encoding="utf-8")
    assert "read it with GET calls only" in rules and "never a resource name, an IP, an ID" in rules
    assert "`awb kb dispute KB-XXXX --source" in rules


def test_the_facts_page_is_served_on_the_owner_host_with_its_script_hashes(site):
    from awb.tcp.web import gateway
    from tests.test_web_owner_api import OWNER, owner_headers
    status, _, _ = site.request("/facts", host=OWNER)
    assert status == 303
    token = site.owner_session()
    status, h, page = site.request("/facts", host=OWNER, headers=owner_headers(site, token))
    assert status == 200 and page == Path(gateway.__file__).with_name("owner-facts.html").read_bytes()
    assert h["Cross-Origin-Opener-Policy"] == "same-origin" and "'sha256-" in h["Content-Security-Policy"]
