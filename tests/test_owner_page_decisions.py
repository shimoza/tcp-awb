"""UX21: status-file decisions of the owner page. The page itself: tests/test_owner_ux_1214.py."""
import json
from pathlib import Path
from email.message import Message
from types import SimpleNamespace
import time

import pytest

from awb import config, ledger, ownerwait, projects
from awb.tcp import owner
from awb.tcp.web import contract, gateway, owner_actions
from tests import fixtures as fx
from tests.test_web_owner_api import OWNER, status_doc
from tests.test_owner_take_default import Body, Site, DOMAIN

ROUTE = "/api/owner/items"


@pytest.fixture
def decisions(home, monkeypatch, tmp_path):
    monkeypatch.setattr(config, "is_work_user", lambda: False)
    pr = projects.spawn(home, "project", "check the cluster", fx.CUSTOMER_CODE, home.register)
    conf = tmp_path / "paths.conf"
    conf.write_text("work_host = awb-test\nprojects = %s\n" % home.projects_root)
    monkeypatch.setenv("AWB_CONF", str(conf))
    text = ["(tooling) fix the runner", "owner: review ecs-1. Default: keep ecs-1 stopped.",
            "owner: review ecs-2.", "owner: " + "wait for capacity " * 10 + "Default: keep ecs-3 stopped."]
    text += ["owner: decide ecs-%d." % n for n in range(4, 8)]
    (Path(pr.path) / "OPEN.md").write_text("## Waiting on the owner\n" +
                                         "".join("- %s\n" % t for t in text))
    return home, pr


def test_written_status_keeps_checked_items_original_indexes_and_app(decisions, monkeypatch, tmp_path):
    home, pr = decisions
    for name, value in (("daemons", {"vault": status_doc()["vault"], "keys": status_doc()["keys"]}),
                        ("deployed", status_doc()["deployed"]), ("page", status_doc()["page"]),
                        ("ui_runs", [])):
        monkeypatch.setattr(owner, name, lambda *a, _value=value, **k: _value)
    data = owner.collect(home)
    assert [r["item"] for r in data["decisions"]] == [1, 2, 3, 4, 5]
    rows = data["decisions"]
    assert [r["has_default"] for r in rows[:3]] == [True, False, True]
    shown, _ = ownerwait.collect(home)
    assert [r["text"] for r in rows] == [it.text for it in shown if it.kind == "owner"]
    assert all(r["code"] == pr.code for r in rows)
    assert all(r["app"] == "app: SSH host awb-test, folder %s" % pr.path for r in rows)
    path = tmp_path / "status.json"
    owner.write(data, path, checker=lambda text: "passed")
    assert owner_actions.read_status(path) == data
    fx.assert_no_fixture_name(path.read_text())


def test_names_and_unavailable_checks_never_offer_a_default(decisions, monkeypatch):
    home, pr = decisions
    (Path(pr.path) / "OPEN.md").write_text("## Waiting on the owner\n- owner: " +
                                         fx.PERSON_FORMS[0] + ". Default: keep ecs-1 stopped.\n")
    # DMZ 4 (B-088): no content check inside, a name is shown as written and the default is offered
    rows = ownerwait.page_items(home)
    assert rows and fx.PERSON_FORMS[0] in rows[0]["text"] and rows[0]["has_default"]
    assert rows[0]["text"] != ledger.WITHHELD

    def unavailable(*args):
        raise ledger.LedgerError("unavailable")
    monkeypatch.setattr(ledger, "hit_indexes", unavailable)
    assert ownerwait.page_items(home) == rows


def test_app_line_is_checked_and_never_guessed(decisions, monkeypatch):
    home, pr = decisions
    monkeypatch.setattr(config, "host_conf", lambda: {"work_host": "awb-test", "projects": "/different"})
    assert all(r["app"] == "app: destination unavailable." for r in ownerwait.page_items(home))
    monkeypatch.setattr(config, "host_conf", lambda: {"work_host": fx.CUSTOMER_FORMS[1],
                                                    "projects": str(home.projects_root)})
    rows = ownerwait.page_items(home)
    # DMZ 4: the configured host is shown as written, a host name that reads like a name included
    assert rows and all(r["app"] == "app: SSH host %s, folder %s" % (fx.CUSTOMER_FORMS[1], pr.path) for r in rows)


def test_get_decisions_uses_only_the_status_file_and_owner_host(home, tmp_path, monkeypatch):
    row = {"code": "tcp-q7m4", "item": 7, "text": "owner: review ecs-1.",
           "has_default": False, "app": "app: SSH host awb-test, folder /work/tcp-q7m4"}
    path = tmp_path / "status.json"
    path.write_text(json.dumps(status_doc(decisions=[row])))
    site = Site(tmp_path, home)
    token = site.auth.new_owner_session("owner1")
    def forbidden(*args, **kwargs):
        pytest.fail("owner-actions tried to read projects")
    monkeypatch.setattr(projects, "load", forbidden)

    def request(host=OWNER, cookie=token):
        answers = []
        handler = object.__new__(gateway.Gateway)
        handler.server, handler.command, handler.path = site.server, "GET", ROUTE
        handler.headers = Message()
        handler.headers["Host"] = host
        handler.headers["Cookie"] = gateway.OWNER_COOKIE + "=" + cookie
        handler.rfile = Body()
        handler.connection = SimpleNamespace(settimeout=lambda seconds: None)
        handler.client_address = ("127.0.0.1", 12345)
        handler.reply = lambda status, body=b"", headers=None: answers.append((status, body))
        def forward(target, route, body, extra=None):
            assert target == ("unix", site.server.owner_socket)
            service = object.__new__(owner_actions.Handler)
            service.server = SimpleNamespace(status=path, clock=time.time)
            service.path, service.command = route, "GET"
            service.headers = {"X-AWB-Level": handler.level}
            service.reply = lambda status, data, word: answers.append((status, json.dumps(data).encode()))
            service.do_GET()
        handler.forward = forward
        handler.dispatch()
        assert len(answers) == 1
        return answers[0]

    status, raw = request()
    assert status == 200
    data = json.loads(raw)
    assert data["items"] == [row] and "written" in data and "stale" in data
    assert contract.validate(contract.build(), data, contract.ref("OwnerItems")) == []
    assert request(cookie="")[0] == 401
    assert request(host=DOMAIN)[0] != 200


@pytest.mark.parametrize("change", [{"item": True}, {"item": -1}, {"code": "../tcp-q7m4"},
                                     {"has_default": "yes"}, {"app": "bad\nline"}, {"extra": "value"}])
def test_malformed_decisions_are_refused_on_write_and_read(tmp_path, change):
    row = {"code": "tcp-q7m4", "item": 0, "text": "owner: review ecs-1.",
           "has_default": False, "app": "app: destination unavailable.", **change}
    path = tmp_path / "status.json"
    good = status_doc(decisions=[{"code": "tcp-q7m4", "item": 0, "text": "owner: review ecs-1.",
                                 "has_default": False, "app": "app: destination unavailable."}])
    owner.write(good, path, checker=lambda text: "passed")
    before = path.read_bytes()
    broken = status_doc(decisions=[row])
    with pytest.raises(owner.StatusError):
        owner.write(broken, path, checker=lambda text: "passed")
    assert path.read_bytes() == before
    path.write_text(json.dumps(broken))
    assert owner_actions.read_status(path) is None


def test_the_decisions_are_rebuilt_at_most_every_fifteen_minutes(tmp_path, monkeypatch):
    """2026-11-14: the minute timer rebuilt the decisions each run and used up the owner's name check budget."""
    import json as _json
    import time as _time

    from awb import ownerwait as _ow
    from awb.tcp import owner as _owner

    calls = []
    monkeypatch.setattr(_ow, "page_items", lambda p: calls.append(1) or [])
    status = tmp_path / "owner-status.json"
    rows, built = _owner._decisions(None, status)
    assert calls == [1] and rows == []
    status.write_text(_json.dumps({"decisions": [], "decisions_built": built}))
    assert _owner._decisions(None, status) == ([], built) and calls == [1]
    status.write_text(_json.dumps({"decisions": [], "decisions_built": built - _owner.DECISIONS_EVERY - 1}))
    _owner._decisions(None, status)
    assert calls == [1, 1]
    old = _time.time() - _owner.DECISIONS_EVERY - 5
    status.write_text(_json.dumps({"decisions": [], "decisions_built": int(_time.time())}))
    import os as _os

    _os.utime(status, (old, old))
    _owner._decisions(None, status)
    assert calls == [1, 1, 1]
