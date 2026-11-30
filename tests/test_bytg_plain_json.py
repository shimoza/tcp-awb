"""F6 and F2 of the migration polish (tcp-bytg 2026-11-30-9).

F6: `awb cloud call --json` writes the JSON answer alone on stdout and no note after it on a 2xx answer, so a session
can parse the output of a create even when it joins stderr to stdout. F2: the fields a keyed server create may carry
(`KEYED_SERVER_FIELDS`) stand in docs/tenants.md, so a project reads them instead of learning them from refusals.
"""
from __future__ import annotations

import json
import re
from pathlib import Path

import pytest

from awb.tcp import cloud, keys

ROOT = Path(__file__).resolve().parent.parent


@pytest.fixture
def answer(monkeypatch):
    holder = {}

    def request(sock, req):
        holder["req"] = req
        return holder["answer"]

    monkeypatch.setattr(keys, "request", request)
    monkeypatch.setattr(keys, "call_socket", lambda: "/nowhere")
    return holder


def run(capsys, *extra):
    code = cloud.main(["call", "POST", "vpc", "/v1/{project_id}/vpcs", "--tenant", "test-1", "--role", "lab",
                       "--project", "tcp-q7m4", *extra])
    out = capsys.readouterr()
    return code, out.out, out.err


def test_json_flag_writes_the_answer_alone_and_no_tag_note(answer, capsys):
    answer["answer"] = {"ok": True, "status": 200, "data": {"vpc": {"id": "v-1"}}, "tagged": "inline"}
    code, out, err = run(capsys, "--json")
    assert code == 0
    assert json.loads(out) == {"vpc": {"id": "v-1"}}
    assert err == ""


def test_without_the_flag_the_tag_note_stays(answer, capsys):
    answer["answer"] = {"ok": True, "status": 200, "data": {"vpc": {"id": "v-1"}}, "tagged": "inline"}
    code, out, err = run(capsys)
    assert code == 0 and json.loads(out) == {"vpc": {"id": "v-1"}}
    assert "project tag inline" in err


def test_json_flag_keeps_an_error_status_and_its_exit_code(answer, capsys):
    answer["answer"] = {"ok": True, "status": 400, "data": {"error_msg": "bad"}}
    code, out, err = run(capsys, "--json")
    assert code == 1
    assert json.loads(out) == {"error_msg": "bad"}
    assert "HTTP 400" in err


def test_json_flag_writes_a_text_answer_as_a_json_string(answer, capsys):
    answer["answer"] = {"ok": True, "status": 204, "data": None, "text": ""}
    code, out, err = run(capsys, "--json")
    assert code == 0 and json.loads(out) is None and err == ""


def test_the_keyed_server_fields_stand_in_the_tenant_doc():
    text = (ROOT / "docs" / "tenants.md").read_text(encoding="utf-8")
    block = re.search(r"<!-- keyed-server-fields -->(.*?)<!-- /keyed-server-fields -->", text, re.S)
    assert block, "docs/tenants.md lacks the keyed-server-fields block"
    named = set(re.findall(r"`([a-z_A-Z]+)`", block.group(1)))
    assert keys.KEYED_SERVER_FIELDS - {keys.USER_DATA_SCRIPT} <= named
    for field, parts in keys.KEYED_SERVER_PARTS.items():
        assert parts <= named, field
