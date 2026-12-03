"""Ask 2026-12-02-tcp-j5sy-4: a server made by `POST /v1/{project_id}/cloudservers` (an async answer: a job_id and
serverIds, no server object) was recorded, then set to removed when the session deleted two other servers with the
batch delete `POST /v1/{project_id}/cloudservers/delete` (the same path, other ids in the body), and the end of the
run left it running without naming it.

These tests feed the answer shapes the platform gives (async job answer, sync server object, order alone, v1 and
v1.1) and prove that a batch delete removes only the servers its body names, that a delete of the session which
answered a job is read right after it and again at the end and that `status` lists a create whose removal is not proven yet. Every id
here is invented.
"""
from __future__ import annotations

import json

from awb import labruns
from awb.tcp import labadmin
from tests.test_lr_lab_runs import P_DE, fake, lab_call, run_op, session, svc  # noqa: F401
from tests.test_keys import calls_logged_here, no_waiting  # noqa: F401

PID = "f" * 32
JOB = "ff80808200000000000000000000abcd"
SRV = "11111111-2222-4333-8444-555555555555"
OTHER_1 = "21111111-2222-4333-8444-555555555555"
OTHER_2 = "31111111-2222-4333-8444-555555555555"
ASYNC = {"job_id": JOB, "serverIds": [SRV]}


def _server_entry() -> dict:
    (made,) = labadmin.creates("POST", "ecs", "/v1/%s/cloudservers" % PID, {}, 200, ASYNC, "eu-de")
    return made


# --------------------------------------------------------------------------- every create path is recorded


def test_the_async_answer_of_v1_and_v1_1_records_the_server_with_its_batch_delete():
    for version in ("v1", "v1.1"):
        (made,) = labadmin.creates("POST", "ecs", "/%s/%s/cloudservers" % (version, PID), {}, 200, ASYNC, "eu-de")
        assert made["label"] == "ecs cloudservers" and made["name"] == SRV and "state" not in made
        assert made["delete"]["method"] == "POST"
        assert made["delete"]["path"] == "/v1/%s/cloudservers/delete" % PID
        assert made["delete"]["body"]["servers"] == [{"id": SRV}]


def test_a_sync_answer_with_the_server_object_is_recorded_too():
    (made,) = labadmin.creates("POST", "ecs", "/v1/%s/cloudservers" % PID, {}, 200,
                               {"server": {"id": SRV, "name": "lr-sync"}}, "eu-de")
    assert made["name"] == SRV and made["delete"]["body"]["servers"] == [{"id": SRV}]


def test_a_job_alone_is_recorded_with_its_job_and_an_order_alone_is_never_silent():
    (job,) = labadmin.creates("POST", "ecs", "/v1/%s/cloudservers" % PID, {}, 200, {"job_id": JOB}, "eu-de")
    assert job["state"] == "unrecorded" and job["job"]["id"] == JOB
    (order,) = labadmin.creates("POST", "ecs", "/v1/%s/cloudservers" % PID, {}, 200, {"order_id": "CS0000001"},
                                "eu-de")
    assert order["state"] == "unrecorded" and order["label"] == "ecs cloudservers"


def test_the_nova_create_is_recorded_by_its_server_id():
    (made,) = labadmin.creates("POST", "ecs", "/v2.1/%s/servers" % PID, {}, 202,
                               {"server": {"id": SRV, "links": []}}, "eu-de")
    assert made["delete"] == {"method": "DELETE", "service": "ecs", "path": "/v2.1/%s/servers/%s" % (PID, SRV),
                              "region": "eu-de"}


# --------------------------------------------------------------------------- a batch delete removes what it names


def test_a_batch_delete_of_other_servers_does_not_match_the_recorded_server():
    entry = _server_entry()
    path = "/v1/%s/cloudservers/delete" % PID
    others = {"delete_publicip": False, "delete_volume": True, "servers": [{"id": OTHER_1}, {"id": OTHER_2}]}
    assert not labadmin.matches_delete(entry, "POST", "ecs", path, {}, others)
    assert not labadmin.matches_delete(entry, "POST", "ecs", path, {}, None)
    assert not labadmin.matches_delete(entry, "POST", "ecs", path, {}, {})
    assert labadmin.matches_delete(entry, "POST", "ecs", path, {}, {"servers": [{"id": OTHER_1}, {"id": SRV}]})
    assert labadmin.matches_delete(entry, "DELETE", "ecs", "/v2.1/%s/servers/%s" % (PID, SRV), {}, None)


def test_the_run_keeps_the_server_live_after_a_batch_delete_of_two_others_and_the_end_deletes_it(session, fake):
    svc, uid = session
    run = run_op(svc, uid, "start")["run"]
    made = lab_call(svc, uid, "POST", "ecs", "/v1/{project_id}/cloudservers", run, body={"server": {}})
    sid = made["data"]["serverIds"][0]
    assert set(made["data"]) == {"job_id", "serverIds"} and made["created"] == ["ecs cloudservers"]
    others = lab_call(svc, uid, "POST", "ecs", "/v1/{project_id}/cloudservers/delete", run,
                      body={"servers": [{"id": OTHER_1}, {"id": OTHER_2}], "delete_volume": True})
    assert others["status"] == 200
    (row,) = run_op(svc, uid, "status")["runs"]
    assert [(c["label"], c["name"], c["state"]) for c in row["left"]] == [("ecs cloudservers", sid, "live")]
    fake.deleted.clear()
    ended = run_op(svc, uid, "end")
    server = "/v1/%s/cloudservers/%s" % (P_DE, sid)
    assert ended["failed"] == [] and fake.deleted == [server], ended
    assert [c["name"] for c in ended["removed"]] == [sid]
    assert server not in fake.store


# --------------------------------------------------------------------------- a 2xx delete of the session is read again


class _Keeps(dict):
    """The store of the stand-in platform that keeps the paths of `keep` through a delete (a delete job that did
    not delete the server)."""

    keep: set = set()

    def pop(self, key, *default):
        return self.get(key, *default) if key in self.keep else super().pop(key, *default)


def test_a_server_the_session_deleted_is_read_again_at_the_end_and_deleted_when_still_there(session, fake):
    svc, uid = session
    run = run_op(svc, uid, "start")["run"]
    sid = lab_call(svc, uid, "POST", "ecs", "/v1/{project_id}/cloudservers", run,
                   body={"server": {}})["data"]["serverIds"][0]
    server = "/v1/%s/cloudservers/%s" % (P_DE, sid)
    fake.store = _Keeps(fake.store)
    fake.store.keep = {server}                      # the platform still has it: the job of the delete proved nothing
    gone = lab_call(svc, uid, "POST", "ecs", "/v1/{project_id}/cloudservers/delete", run,
                    body={"servers": [{"id": sid}]})
    assert gone["status"] == 200 and set(gone["data"]) == {"job_id"}
    (row,) = run_op(svc, uid, "status")["runs"]
    assert [(c["name"], c["state"]) for c in row["left"]] == [(sid, "unproven")]
    fake.store.keep = set()
    fake.deleted.clear()
    ended = run_op(svc, uid, "end")
    assert ended["failed"] == [] and fake.deleted == [server], ended
    assert server not in fake.store
    assert run_op(svc, uid, "status")["runs"] == []


def test_a_server_that_survives_every_delete_is_named_as_failed_by_the_end_and_stays_in_the_status(session, fake):
    svc, uid = session
    run = run_op(svc, uid, "start")["run"]
    sid = lab_call(svc, uid, "POST", "ecs", "/v1/{project_id}/cloudservers", run,
                   body={"server": {}})["data"]["serverIds"][0]
    server = "/v1/%s/cloudservers/%s" % (P_DE, sid)
    fake.store = _Keeps(fake.store)
    fake.store.keep = {server}
    lab_call(svc, uid, "POST", "ecs", "/v1/{project_id}/cloudservers/delete", run, body={"servers": [{"id": sid}]})
    ended = run_op(svc, uid, "end")
    assert [(c["name"], c["error"]) for c in ended["failed"]] == [(sid, "still there after delete: %s" % sid)]
    assert sid not in [c["name"] for c in ended["removed"]]
    (row,) = run_op(svc, uid, "status")["runs"]
    assert [(c["name"], c["state"]) for c in row["left"]] == [(sid, "failed")]


def test_a_server_the_session_deleted_and_that_is_gone_gets_no_second_delete(session, fake):
    svc, uid = session
    run = run_op(svc, uid, "start")["run"]
    sid = lab_call(svc, uid, "POST", "ecs", "/v1/{project_id}/cloudservers", run,
                   body={"server": {}})["data"]["serverIds"][0]
    lab_call(svc, uid, "POST", "ecs", "/v1/{project_id}/cloudservers/delete", run, body={"servers": [{"id": sid}]})
    fake.deleted.clear()
    ended = run_op(svc, uid, "end")
    assert ended["failed"] == [] and fake.deleted == [] and [c["name"] for c in ended["removed"]] == [sid]
    record = json.loads((labadmin.runs_dir(svc.paths_fn()) / ("%s.json" % run)).read_text())
    assert [c.get("unproven") for c in record["created"]] == [None]


def test_an_ended_run_with_an_unproven_removal_is_on_the_owners_list(tmp_path):
    entry = dict(_server_entry(), state="removed", unproven=True, n=1)
    run = {"id": "run-20261202-000000-abcd", "project": "tcp-ab2c", "tenant": "test-10491", "state": "ended",
           "started_ts": 0, "created": [entry]}
    assert [c["state"] for c in labruns.unproven(run)] == ["unproven"]
    p = type("P", (), {"vault": tmp_path})()
    labruns.save(p, run)
    (found,) = labruns.attention(p)
    assert found["why"] == "failed" and [c["state"] for c in found["left"]] == ["unproven"]
