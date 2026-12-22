"""`awb cloud call` adds the resource names of its answer to the list the facts are checked against
(awb/labnames.py), for every tenant and role, as the lab client does for its own calls."""
from __future__ import annotations

import pytest

from awb import labnames
from awb.tcp import cloud, keys

NAME = "Qwxzv-Harbor-Node"


@pytest.fixture
def answer(home, monkeypatch):
    (home.shared / "tenants").mkdir(parents=True, exist_ok=True)
    holder = {}

    def request(sock, req):
        holder["req"] = req
        return holder["answer"]

    monkeypatch.setattr(keys, "request", request)
    monkeypatch.setattr(keys, "call_socket", lambda: "/nowhere")
    holder["home"] = home
    return holder


def call(*extra) -> int:
    return cloud.main(["call", "GET", "ecs", "/v1/{project_id}/cloudservers/detail", "--tenant", "test-1",
                       "--project", "tcp-q7m4", *extra])


def test_a_read_of_a_tenant_records_the_names_it_shows(answer, capsys):
    answer["answer"] = {"ok": True, "status": 200, "data": {"servers": [{"id": "s-1", "name": NAME}]}}
    assert call() == 0
    assert NAME not in capsys.readouterr().err
    names = labnames.load(answer["home"])
    assert names.count("the server %s answered 200" % NAME) == 1


def test_a_refused_or_failed_call_records_nothing(answer, capsys):
    answer["answer"] = {"ok": True, "status": 404, "data": {"message": "no server %s" % NAME, "name": NAME}}
    call()
    answer["answer"] = {"ok": False, "error": "refused"}
    call()
    capsys.readouterr()
    assert len(labnames.load(answer["home"])) == 0


def test_a_list_that_cannot_be_written_never_fails_the_call(answer, capsys):
    labnames.path_of(answer["home"]).mkdir(parents=True)
    answer["answer"] = {"ok": True, "status": 200, "data": {"servers": [{"id": "s-1", "name": NAME}]}}
    assert call() == 0
