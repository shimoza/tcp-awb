"""tcp-bytg 2026-11-30-5, the owner's word: the console output of a keyed helper server on a customer tenant is read
while it lives (it holds no disk content); every other part of the hold stays, and a test tenant keeps the refusal."""
from __future__ import annotations

from awb.tcp import keys
from tests.test_keyed_server_guard import READER, SYS, Reads


def _svc(tmp_path, monkeypatch, customer):
    s = keys.Service(tmp_path / "a.sock", tmp_path / "c.sock", log_dir=tmp_path / "log")
    s.keyed = {"cust-1": [{"region": "eu-de", "name": "migr-helper", "ids": [READER], "job": "", "volumes": []}]}
    s._keyed_read = True
    monkeypatch.setattr(keys.Service, "_customer_tenant", lambda self, alias: customer)
    return s


def ask(s, path, body):
    return s.keyed_refusal("cust-1", "POST", "ecs", path, None, body, Reads())


def test_the_console_output_of_a_keyed_helper_on_a_customer_tenant_is_served(tmp_path, monkeypatch):
    s = _svc(tmp_path, monkeypatch, True)
    assert ask(s, "/v2.1/{project_id}/servers/%s/action" % READER, {"os-getConsoleOutput": {"length": 200}}) is None
    assert ask(s, "/v2/{project_id}/servers/%s/action" % READER, {"os-getConsoleOutput": {}}) is None


def test_the_rest_of_the_hold_stays_on_a_customer_tenant(tmp_path, monkeypatch):
    s = _svc(tmp_path, monkeypatch, True)
    path = "/v2.1/{project_id}/servers/%s/action" % READER
    assert "carries the tenant key" in ask(s, path, {"os-getConsoleOutput": {}, "rescue": {}})
    assert "carries the tenant key" in ask(s, path, {"rescue": {}})
    assert "carries the tenant key" in ask(s, path, {"changePassword": {"adminPass": "x"}})
    assert ask(s, "/v2/{project_id}/cloudsnapshots", {"snapshot": {"volume_id": SYS}}) is not None


def test_a_test_tenant_keeps_the_refusal_of_the_console_output(tmp_path, monkeypatch):
    s = _svc(tmp_path, monkeypatch, False)
    path = "/v2.1/{project_id}/servers/%s/action" % READER
    assert "carries the tenant key" in ask(s, path, {"os-getConsoleOutput": {}})
