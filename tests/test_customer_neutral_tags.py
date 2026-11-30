"""Nothing in a customer tenant shows the tool or a project code (the owner's word of 2026-11-30, tcp-bytg migr-helper).

On a customer tenant (a read-only tenant the owner granted a project, in write mode) a create of a lab run or of the
plain call path gets the tags purpose=migration and expiry=<ISO date> instead of awb-project and awb-expiry; an awb-*
tag the body carries in its tag field is taken out (its awb-expiry date is kept as the expiry); a create that still
names the tool or a project code anywhere else in its body (the user data aside), or an OBS bucket or object named so,
is refused before it is sent. A write into a bucket that is there already keeps working whatever its name. The
snapshot and the sweep give a resource with purpose=migration to the one project the tenant is granted to. A test
tenant stays as it was. Every key, id, alias and code here is invented; the platform is a stand-in.
"""
from __future__ import annotations

import datetime
import json
from types import SimpleNamespace

from awb import jobs
from awb.tcp import projecttags, readonly, sweep, tenants
from tests.test_tw_helper_key import HELPER_STORE, SERVERS, platform, with_store  # noqa: F401
from tests.test_tw_tenant_write import KEYED, LOGGED, PROJECT, call, lab, start_run, world  # noqa: F401

TODAY = datetime.date.today()
LATER = (TODAY + datetime.timedelta(days=30)).isoformat()


def posted(platform):
    return [s for s in platform.seen if s[0] == "POST"]


def server_create(w, run, server):
    return lab(w, "lab_call", tenant=KEYED, run=run, method="POST", service="ecs", path=SERVERS,
               body={"server": server})


def test_neutral_a_server_create_of_a_run_gets_purpose_and_expiry_and_loses_every_awb_tag(world, platform):
    w = world
    run = start_run(w, KEYED)
    tags = [{"key": "awb-project", "value": PROJECT}, {"key": "awb-expiry", "value": LATER},
            {"key": "team", "value": "ops"}]
    a = server_create(w, run, {"name": "migr-helper", "server_tags": tags})
    assert a["ok"] and a["status"] == 200, a
    sent = posted(platform)[0][3]
    assert sent["server"]["server_tags"] == [{"key": "team", "value": "ops"}, {"key": "purpose", "value": "migration"},
                                             {"key": "expiry", "value": LATER}]
    assert "awb" not in json.dumps(sent).lower() and PROJECT not in json.dumps(sent)
    # the run still records the server for its project: the record, not a tag, says whose it is
    assert a["created"] and a["run"] == run


def test_neutral_a_create_without_an_expiry_gets_today_plus_the_default(world, platform):
    w = world
    run = start_run(w, KEYED)
    assert server_create(w, run, {"name": "migr-helper"})["ok"]
    want = (TODAY + datetime.timedelta(days=projecttags.NEUTRAL_DAYS)).isoformat()
    assert posted(platform)[0][3]["server"]["server_tags"] == [{"key": "purpose", "value": "migration"},
                                                               {"key": "expiry", "value": want}]


def test_neutral_a_name_or_value_with_the_tool_or_a_project_code_is_refused_before_it_is_sent(world, platform):
    w = world
    run = start_run(w, KEYED)
    for server in ({"name": PROJECT + "-migr-helper"}, {"name": "AWB-helper"},
                   {"name": "migr-helper", "metadata": {"source": "hcs-q7m4"}},
                   {"name": "migr-helper", "server_tags": [{"key": "owner", "value": PROJECT}]},
                   {"name": "migr-helper", "description": "made by awb"}):
        a = server_create(w, run, server)
        assert not a["ok"] and "may carry the tool name or a project code" in a["error"], (server, a)
        assert KEYED in a["error"]
    assert posted(platform) == []


def test_neutral_the_older_ecs_tag_field_loses_its_awb_entries(world, platform):
    w = world
    run = start_run(w, KEYED)
    a = server_create(w, run, {"name": "migr-helper", "tags": ["awb-project." + PROJECT, "awb-expiry=" + LATER,
                                                               "team.ops"]})
    assert a["ok"], a
    assert posted(platform)[0][3]["server"]["tags"] == ["team.ops"]


def test_neutral_a_bucket_named_after_a_project_is_not_made_but_a_bucket_there_already_is_written(world):
    w = world
    run = start_run(w)
    a = lab(w, "lab_call", run=run, method="PUT", service="obs", path="/%s-kit2" % PROJECT)
    assert not a["ok"] and "the bucket name" in a["error"], a
    b = lab(w, "lab_call", run=run, method="PUT", service="obs", path="/awb-kit2")
    assert not b["ok"] and "the bucket name" in b["error"], b
    c = lab(w, "lab_call", run=run, method="PUT", service="obs", path="/migr-kit2")
    assert c["ok"] and c["created"] == ["obs bucket"], c
    d = lab(w, "lab_call", run=run, method="PUT", service="obs", path="/migr-kit2/%s.zip" % PROJECT, body="x")
    assert not d["ok"] and "the object name" in d["error"], d
    # the bucket made before the rule (named after the project) keeps taking objects with neutral names
    w.fake.buckets[PROJECT + "-kit"] = {"objects": {}, "uploads": {}}
    e = lab(w, "lab_call", run=run, method="PUT", service="obs", path="/%s-kit/kit/extract" % PROJECT, body="x")
    assert e["ok"], e


def test_neutral_the_plain_call_path_in_write_mode_tags_neutral_and_refuses_a_code(world):
    w = world
    a = call(w, "POST", "/v1/{project_id}/cloudservers", service="ecs",
             body={"server": {"name": "migr-a", "server_tags": [{"key": "awb-project", "value": PROJECT}]}})
    assert a["ok"] and a.get("tagged") == "inline", a
    sent = w.api.calls[-1]["body"]["server"]["server_tags"]
    assert [t["key"] for t in sent] == ["purpose", "expiry"] and sent[0]["value"] == "migration"
    n = len(w.api.calls)
    b = call(w, "POST", body={"vpc": {"name": PROJECT + "-vpc"}})
    assert not b["ok"] and "vpc.name" in b["error"], b
    assert len(w.api.calls) == n


def test_neutral_the_tag_call_after_a_create_sets_the_neutral_pair_and_a_test_tenant_keeps_awb_project():
    data = {"vpc": {"id": "v-1"}}
    call_ = projecttags.after_call("vpc", "/v1/p1/vpcs", data, PROJECT, "2027-01-31")
    assert call_[3] == {"action": "create", "tags": [{"key": "purpose", "value": "migration"},
                                                     {"key": "expiry", "value": "2027-01-31"}]}
    test = projecttags.after_call("vpc", "/v1/p1/vpcs", data, PROJECT)
    assert test[3]["tags"] == [{"key": "awb-project", "value": PROJECT}]
    body = {"server": {"name": PROJECT + "-lab", "server_tags": [{"key": "awb-expiry", "value": LATER}]}}
    out, how = projecttags.inject("POST", "ecs", SERVERS, body, PROJECT)
    assert how == "inline" and out["server"]["server_tags"] == [{"key": "awb-expiry", "value": LATER},
                                                                {"key": "awb-project", "value": PROJECT}]


def test_neutral_a_lab_run_on_a_test_tenant_keeps_the_awb_tags_and_names():
    assert projecttags.neutral_refusal("test-1", "POST", "ecs", SERVERS, {"server": {"name": "x"}}) is None
    # the rule is the customer tenant's only: the service passes `neutral` there alone (labadmin, keys)
    out, _how = projecttags.inject("POST", "ecs", SERVERS, {"server": {"name": PROJECT + "-lab"}}, PROJECT)
    assert out["server"]["name"] == PROJECT + "-lab"
    assert out["server"]["server_tags"] == [{"key": "awb-project", "value": PROJECT}]


def test_neutral_the_snapshot_and_the_sweep_give_a_migration_resource_to_the_one_granted_project(tmp_path):
    p = SimpleNamespace(vault=tmp_path / "vault")
    assert readonly.sole_project(p, KEYED) is None
    readonly.grant(p, KEYED, PROJECT)
    assert readonly.sole_project(p, KEYED) == PROJECT
    assert readonly.sole_project(p, "test-1") is None
    raw = {"id": "s-1", "status": "ACTIVE", "flavor": {"id": "s3.large.2"},
           "tags": [{"key": "purpose", "value": "migration"}, {"key": "expiry", "value": "2027-01-31"}]}

    def lister(service, path, key, paging, **_k):
        return jobs.Listing(jobs.LIST, (raw,)) if service == "ecs" else jobs.Listing(jobs.EMPTY)

    t = tenants.Tenant(KEYED, ("eu-de",), "file:none", "2026-11-30")
    now = datetime.datetime(2026, 11, 30, tzinfo=datetime.timezone.utc)
    snap = tenants.take(t, sweep.Handles(tmp_path / "h.json"), {"eu-de": lister}, now, PROJECT)
    assert [(i["project"], i["expiry"]) for i in snap["items"]] == [(PROJECT, "2027-01-31")]
    # a test tenant (no grant) reads the same resource as untagged, as before
    snap = tenants.take(t, sweep.Handles(tmp_path / "h2.json"), {"eu-de": lister}, now)
    assert [i["project"] for i in snap["items"]] == [""]
    rep = sweep.sweep(lister, datetime.date(2027, 2, 1), sweep.Handles(tmp_path / "h3.json"),
                      neutral_project=PROJECT)
    assert [(i.project, i.reasons) for i in rep.items] == [(PROJECT, ["expired"])]
    assert sweep.attribute({"purpose": "other"}, PROJECT) == {"purpose": "other"}


# --------------------------------------------------------------------------- the move to a neutral bucket
# Development's ask of 2026-11-30 (tcp-bytg): a lab run on a customer tenant makes a bucket with a neutral name, copies
# the objects of the bucket the project made earlier (named after the project) into it and deletes that old bucket.


def test_neutral_a_run_moves_the_objects_of_an_old_project_bucket_to_a_neutral_one_and_deletes_the_old(world):
    w = world
    old, new = PROJECT + "-kit", "migr-kit-ttqwtc"
    w.fake.buckets[old] = {"objects": {"kit/a": {"data": b"theirs", "meta": {}, "etag": '"o"'}}, "uploads": {}}
    run = start_run(w)
    a = lab(w, "lab_call", run=run, method="PUT", service="obs", path="/" + new)
    assert a["ok"] and a["created"] == ["obs bucket"], a
    b = lab(w, "lab_call", run=run, method="PUT", service="obs", path="/%s/kit/a" % new,
            headers={"x-obs-copy-source": "/%s/kit/a" % old})
    assert b["ok"] and b["status"] == 200, b
    c = lab(w, "lab_call", run=run, method="DELETE", service="obs", path="/%s/kit/a" % old)
    assert c["ok"] and c["status"] == 204, c
    d = lab(w, "lab_call", run=run, method="DELETE", service="obs", path="/" + old)
    assert d["ok"] and d["status"] == 204, d
    assert old not in w.fake.buckets and new in w.fake.buckets
    # awb lab run end --keep NEW: the new bucket and what the run put in it outlive the run, in the kept list
    end = lab(w, "lab_run", action="end", keep=[new])
    assert end["ok"] and end["failed"] == [], end
    assert new in w.fake.buckets and old not in w.fake.buckets
    assert [(k["label"], k["id"]) for k in end["kept"]] == [("obs bucket", new)]
