"""Dev ask 2026-12-05-tcp-qg4v-1: run run-20261205-195218-mwbi made PUT /v1/{project_id}/vpcs/{vpc_id}/subnets/{id},
which only renamed a subnet that was there, and the end counted it as created 1 and kept 1.

Only a POST that answers a new id (or the create step of a recipe) makes a resource. A PUT, PATCH or tag call on a
resource that was there before the run is recorded as changed: the end never deletes it and lists it as "changed N
(not removed by the end, existed before)".

The platform is a stand-in function in place of labadmin._http and the client end gets a stubbed answer of the key
service, so no TCP socket is used. Every id here is invented."""
from __future__ import annotations

import json

import pytest

from awb import labclient, labruns
from awb.tcp import labadmin
from tests.test_keys import calls_logged_here, no_waiting  # noqa: F401
from tests.test_lab_end_lts_iam import Api
from tests.test_lr_lab_runs import LAB, P_DE, PROJECT, fake, lab_call, run_op, session, svc  # noqa: F401

VPC = "%032x" % 0x7c0de1
SUBNET = "%032x" % 0x5b0e7
SERVER = "%032x" % 0xec5e7
GROUP = "%032x" % 0x9a0b


class PutApi(Api):
    """The stand-in platform that also takes a PUT or PATCH (200) and a tag POST (204)."""

    def __call__(self, method, url, headers, data, timeout=0):
        path = "/" + url.split("?")[0].partition("//")[2].partition("/")[2]
        if method in ("PUT", "PATCH"):
            self.sent.append((method, path))
            return 200, {}, json.dumps({"subnet": {"id": SUBNET, "status": "ACTIVE"}}).encode()
        return super().__call__(method, url, headers, data, timeout)


@pytest.fixture
def api(monkeypatch):
    a = PutApi()
    monkeypatch.setattr(labadmin, "_http", a)
    return a


def _record(svc, run: str) -> dict:
    return next(r for r in labruns.load_runs(svc.paths_fn()) if r["id"] == run)


def test_a_subnet_rename_is_changed_1_created_0_kept_0(session, api):
    svc, uid = session
    run = run_op(svc, uid, "start")["run"]
    # the read before the PUT answers 404 at this path (VPC reads a subnet at /v1/{project_id}/subnets/{id})
    path = "/v1/{project_id}/vpcs/%s/subnets/%s" % (VPC, SUBNET)
    one = lab_call(svc, uid, "PUT", "vpc", path, run, body={"subnet": {"name": "lr-net-renamed"}})
    two = lab_call(svc, uid, "PUT", "vpc", path, run, body={"subnet": {"name": "lr-net-again"}})
    assert one["ok"] and one["created"] == [] and one["changed"] == ["vpc subnets"], one
    assert two["ok"] and two["created"] == [], two
    record = _record(svc, run)
    assert record.get("created", []) == []
    assert [(c["label"], c["name"], c["calls"]) for c in record["changed"]] == [("vpc subnets", SUBNET, 2)]
    api.sent.clear()
    ended = run_op(svc, uid, "end")
    assert ended["ok"] and ended["created"] == 0 and ended["kept"] == [] and ended["removed"] == [], ended
    assert ended["changed"] == [{"label": "vpc subnets", "name": SUBNET}], ended
    assert [m for m, _p in api.sent if m == "DELETE"] == [], "the end never undoes a change"


def test_a_post_and_its_delete_still_give_created_1_removed_1(session, api):
    svc, uid = session
    run = run_op(svc, uid, "start")["run"]
    api.answers["groups"] = (201, {"log_group_id": GROUP})
    made = lab_call(svc, uid, "POST", "lts", "/v2/{project_id}/groups", run, body={"log_group_name": "lr-group"})
    assert made["created"] == ["lts groups"] and "changed" not in made, made
    api.live.add("/v2/%s/groups/%s" % (P_DE, GROUP))
    gone = lab_call(svc, uid, "DELETE", "lts", "/v2/{project_id}/groups/%s" % GROUP, run)
    assert gone["ok"] and gone["status"] == 204, gone
    ended = run_op(svc, uid, "end")
    assert ended["created"] == 1 and len(ended["removed"]) == 1 and ended["kept"] == [], ended
    assert ended["changed"] == [] and ended["failed"] == [], ended


def test_a_post_without_its_delete_still_gives_kept_1(session, api, monkeypatch):
    svc, uid = session
    monkeypatch.setattr(labadmin, "_keep_check", lambda *a, **k: None)     # the project lists the tenant
    run = run_op(svc, uid, "start")["run"]
    api.answers["groups"] = (201, {"log_group_id": GROUP})
    made = lab_call(svc, uid, "POST", "lts", "/v2/{project_id}/groups", run, body={"log_group_name": "lr-group"},
                    keep="the next run reads it")
    assert made["created"] == ["lts groups"] and len(made.get("kept") or []) == 1, made
    ended = run_op(svc, uid, "end")
    assert ended["created"] == 1 and len(ended["kept"]) == 1 and ended["removed"] == [], ended
    assert ended["changed"] == [], ended


def test_a_server_put_and_a_tag_call_are_changed_and_a_put_on_what_the_run_made_is_not(session, api):
    svc, uid = session
    run = run_op(svc, uid, "start")["run"]
    api.live.add("/v1/%s/cloudservers/%s" % (P_DE, SERVER))
    put = lab_call(svc, uid, "PUT", "ecs", "/v1/{project_id}/cloudservers/%s" % SERVER, run,
                   body={"server": {"name": "lr-vm-renamed"}})
    api.answers["action"] = (204, {})
    tag = lab_call(svc, uid, "POST", "ecs", "/v1/{project_id}/cloudservers/%s/tags/action" % SERVER, run,
                   body={"action": "create", "tags": [{"key": "lr", "value": "x"}]})
    assert put["created"] == [] and put["changed"] == ["ecs cloudservers"], put
    assert tag["created"] == [] and tag["changed"] == ["ecs cloudservers"], tag
    api.answers["groups"] = (201, {"log_group_id": GROUP})
    lab_call(svc, uid, "POST", "lts", "/v2/{project_id}/groups", run, body={"log_group_name": "lr-group"})
    api.live.add("/v2/%s/groups/%s" % (P_DE, GROUP))
    own = lab_call(svc, uid, "PUT", "lts", "/v2/{project_id}/groups/%s" % GROUP, run, body={"ttl_in_days": 3})
    assert own["created"] == [] and "changed" not in own, own
    record = _record(svc, run)
    assert [(c["label"], c["name"], c["calls"]) for c in record["changed"]] == [("ecs cloudservers", SERVER, 2)]
    ended = run_op(svc, uid, "end")
    assert ended["created"] == 1 and len(ended["removed"]) == 1, ended
    assert ended["changed"] == [{"label": "ecs cloudservers", "name": SERVER}], ended


def test_change_reads_the_verb_and_the_path():
    p = "/v1/%s" % P_DE
    assert labadmin.change("PUT", "vpc", p + "/vpcs/%s/subnets/%s" % (VPC, SUBNET), 200, absent=True)["path"] \
        == p + "/vpcs/%s/subnets/%s" % (VPC, SUBNET)
    assert labadmin.change("PATCH", "ecs", "/v2.1/%s/servers/%s" % (P_DE, SERVER), 200)["label"] == "ecs servers"
    assert labadmin.change("PUT", "vpc", p + "/vpcs/lr-name", 200, absent=True) is None, "a free path may be a create"
    assert labadmin.change("PUT", "vpc", p + "/vpcs/%s" % VPC, 400) is None
    assert labadmin.change("POST", "ecs", p + "/cloudservers", 200) is None
    assert labadmin.change("POST", "ecs", p + "/cloudservers/%s/action" % SERVER, 200) is None
    assert labadmin.change("POST", "tms", "/v1.0/predefine_tags/action", 204) is None
    assert labadmin.change("GET", "ecs", p + "/cloudservers/%s" % SERVER, 200) is None


RUN = "run-20261205-195218-q7m4"


def test_the_client_says_changed_not_removed_by_the_end_existed_before(tmp_path, monkeypatch, capsys):
    folder = tmp_path / "projects" / PROJECT
    (folder / "notes" / "lab-runs").mkdir(parents=True)
    (folder / "SCOPE.md").write_text("# %s\n\n- code: %s\n" % (PROJECT, PROJECT), encoding="utf-8")
    monkeypatch.setattr(labclient, "_request", lambda req, root=None, fds=(): {
        "ok": True, "run": RUN, "created": 0, "removed": [], "failed": [], "kept": [], "recycled": [],
        "changed": [{"label": "vpc subnets", "name": SUBNET}]})
    monkeypatch.setattr(labclient, "_event", lambda *a, **k: None)
    assert labclient._end(folder, PROJECT, LAB) == labclient.EXIT_OK
    out = capsys.readouterr().out
    assert "created 0, removed 0, failed 0, kept 0, changed 1 (not removed by the end, existed before)" in out, out
    assert "  changed  vpc subnets %s: not removed by the end, existed before" % SUBNET in out, out
    log = (folder / "notes" / "lab-runs" / (RUN + ".log")).read_text(encoding="utf-8")
    assert "changed 1 (not removed by the end, existed before)" in log, log
