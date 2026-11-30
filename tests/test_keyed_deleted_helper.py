"""tcp-bytg 2026-11-30-8: a keyed server deleted inside a lab run before its system disk was read held back every
write of the run as "not identified yet" until a lease dropped it. A delete of a noted server marks its record; a
404 after that delete (or a DELETED answer) drops the record, so the next keyed server of the run is the only one
guarded. A 404 with no delete before it still holds back the writes (a server not listed yet). Invented ids only."""
from __future__ import annotations

import pytest

from awb.tcp import keys

OLD = "-".join(("1a2b3c4d", "6666", "4777", "8888", "0000000dead1"))
NEW = "-".join(("1a2b3c4d", "6666", "4777", "8888", "0000000beef2"))
SYS = "-".join(("9f8e7d6c", "aaaa", "4bbb", "8ccc", "ddddeeeeffff"))


def reads(deleted_status=False):
    def read(region, path, query):
        if path == "/v1/{project_id}/cloudservers/%s" % NEW:
            return 200, {"server": {"id": NEW, "status": "ACTIVE",
                                    "os-extended-volumes:volumes_attached": [{"id": SYS, "bootIndex": "0"}]}}
        if path == "/v1/{project_id}/cloudservers/%s" % OLD and deleted_status:
            return 200, {"server": {"id": OLD, "status": "DELETED"}}
        return 404, {}
    return read


@pytest.fixture
def svc(tmp_path):
    s = keys.Service(tmp_path / "a.sock", tmp_path / "c.sock", log_dir=tmp_path / "log")
    s.keyed = {"test-1": [{"region": "eu-de", "name": "h", "ids": [OLD], "job": "", "volumes": []},
                          {"region": "eu-de", "name": "h", "ids": [NEW], "job": "", "volumes": []}]}
    s._keyed_read = True
    return s


WRITE = ("POST", "ecs", "/v1/{project_id}/cloudservers/%s/action" % "-".join(("2b3c4d5e", "1111", "4222", "8333",
                                                                                "000000000001")),
         {"os-stop": {"type": "SOFT"}})


def ask(svc, call, read):
    method, service, path, body = call
    return svc.keyed_refusal("test-1", method, service, path, None, body, read)


def test_a_keyed_server_deleted_in_the_run_no_longer_holds_back_the_writes(svc):
    read = reads()
    assert "not identified yet" in ask(svc, WRITE, read)
    assert ask(svc, ("POST", "ecs", "/v1/{project_id}/cloudservers/delete", {"servers": [{"id": OLD}]}), read) is None
    assert ask(svc, WRITE, read) is None
    assert [r["ids"] for r in svc.keyed["test-1"]] == [[NEW]]


def test_a_delete_of_the_server_itself_marks_it_too(svc):
    read = reads()
    assert ask(svc, ("DELETE", "ecs", "/v1/{project_id}/cloudservers/%s" % OLD, None), read) is None
    assert ask(svc, WRITE, read) is None


def test_a_deleted_status_drops_the_record_without_a_delete_call(svc):
    assert ask(svc, WRITE, reads(deleted_status=True)) is None
    assert [r["ids"] for r in svc.keyed["test-1"]] == [[NEW]]


def test_a_404_without_a_delete_still_holds_back_the_writes(svc):
    assert "not identified yet" in ask(svc, WRITE, reads())
    assert "not identified yet" in ask(svc, WRITE, reads())
    assert len(svc.keyed["test-1"]) == 2
