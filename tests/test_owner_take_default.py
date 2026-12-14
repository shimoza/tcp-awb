"""UX20: the owner takes a server-read default through the owner host."""
import json
import io
import os
import struct
from email.message import Message
from pathlib import Path
from types import SimpleNamespace

import pytest

from awb import config, devnote, ledger, projects
from awb.tcp.web import create_api, gateway, users
from tests import fixtures as fx

DOMAIN = "awb.example.test"
OWNER = "owner.example.test"
ROUTE = "/api/owner/items/take-default"
ITEMS = [
    "2026-11-11 owner: decide ecs-1. Default: keep ecs-1 stopped.",
    "2026-11-11 owner: **review** `ecs-2`. Default: keep ecs-2 stopped. " + "wait for capacity " * 8,
]


class Body(io.BytesIO):
    def restart(self, seconds):
        pass


class Site:
    """Run the real gateway dispatch and service handler with an in-process transport."""

    def __init__(self, root, home):
        users_path = root / "users.json"
        users.change(users_path, "add", "owner1", False, rounds=1000, level="owner")
        self.auth = gateway.Auth(root / "auth.json", users_path, None)
        self.projects = SimpleNamespace(mode="projects", web_uid=os.getuid(),
                                        store=create_api.ProjectStore(home, root / "project-state"))
        self.forwarded = []
        self.server = SimpleNamespace(auth=self.auth, domain=DOMAIN, owner_host=OWNER, v1_marker=None,
                                      owner_socket="owner-test.sock", project_socket="project-test.sock")

    def request(self, body, headers, host):
        response = []
        handler = object.__new__(gateway.Gateway)
        handler.server, handler.command, handler.path = self.server, "POST", ROUTE
        handler.headers = Message()
        for key, value in {"Host": host, "Content-Length": str(len(body)), **headers}.items():
            handler.headers[key] = value
        handler.rfile = Body(body)
        handler.connection = SimpleNamespace(settimeout=lambda seconds: None)
        handler.client_address = ("127.0.0.1", 12345)
        handler.reply = lambda status, body=b"", headers=None: response.append((status, headers, body))

        def forward(target, path, data, extra=None):
            self.forwarded.append(target)
            assert target == ("unix", self.server.project_socket)
            service = object.__new__(create_api.Handler)
            service.server, service.path, service.command = self.projects, path, "POST"
            service.connection = SimpleNamespace(getsockopt=lambda *args: struct.pack("3i", 0, os.getuid(), 0))
            service.headers = Message()
            for key, value in {"X-AWB-Level": handler.level, "Content-Type": "application/json",
                               "Content-Length": str(len(data))}.items():
                service.headers[key] = value
            service.rfile = Body(data)
            service.reply = lambda status, answer: response.append((status, {}, json.dumps(answer).encode()))
            service.do_POST()

        handler.forward = forward
        handler.dispatch()
        assert len(response) == 1
        return response[0]


@pytest.fixture
def action(home, tmp_path, monkeypatch):
    monkeypatch.setattr(config, "is_work_user", lambda: False)
    pr = projects.spawn(home, "project", "check the cluster", fx.CUSTOMER_CODE, home.register)
    root = Path(pr.path)
    (root / "OPEN.md").write_text("## Waiting on the owner\n\n" +
                                  "".join("- %s\n" % item for item in ITEMS))
    site = Site(tmp_path, home)
    token = site.auth.new_owner_session("owner1")
    headers = {"Cookie": gateway.OWNER_COOKIE + "=" + token, "Origin": "https://" + OWNER,
               "Sec-Fetch-Site": "same-origin", "Content-Type": "application/json",
               "X-AWB-CSRF": site.auth.owner_csrf(token)}

    def post(item=1, *, extra=None, request_headers=None, host=OWNER):
        return site.request(json.dumps({"code": pr.code, "item": item, **(extra or {})}).encode(),
                            headers if request_headers is None else request_headers, host)

    return home, pr, root, site, headers, post


def artifacts(action):
    home, _, root, *_ = action
    return sorted((root / devnote.FOLDER).glob("*.md")), ledger.load(home)


def test_out_of_range_index_writes_nothing(action):
    for index in (-1, len(ITEMS), 10**20):
        assert action[-1](index)[0] == 409
        assert artifacts(action) == ([], [])


def test_parked_project_writes_nothing(action):
    home, pr, *_ = action
    rows = projects.load(home)
    next(row for row in rows if row.code == pr.code).state = "parked"
    projects._save(home, rows)
    assert action[-1]()[0] == 409
    assert artifacts(action) == ([], [])


def test_request_types_cannot_select_an_item_or_path(action):
    post = action[-1]
    for value in (True, False, "1", 1.0, None, [], {}):
        assert post(value)[0] == 400
    for value in ("../tcp-q7m4", fx.PERSON_FORMS[0], None, 1):
        status, _, raw = post(extra={"code": value})
        assert status == 400
        fx.assert_no_fixture_name(raw.decode())
    assert artifacts(action) == ([], [])
