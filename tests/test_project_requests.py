"""A reader asks for a project instead of creating one (2026-12-09): the portal never offers New project on the main
host, the gateway stores the request in its state folder after the per-login limits and the name and secret check,
the owner creates the project (the requesting login may open it at once) or declines it, in the console and with
awb web requests. Invented logins and codes; the names come from tests/fixtures.py."""
import io
import json
import os
import re
import struct
from email.message import Message
from pathlib import Path
from types import SimpleNamespace

import pytest

from awb.tcp.web import create_api, gateway, publish, requests_cli, users
from tests import fixtures as fx

DOMAIN = "awb.example.test"
OWNER = "owner.example.test"
MINE, NEW = "tcp-q7m4", "tcp-k2wd"
PAGE = Path(gateway.__file__).with_name("portal.html")
OWNER_PAGE = Path(gateway.__file__).with_name("owner.html")


class Body(io.BytesIO):
    def restart(self, seconds):
        pass


class Site:
    """The real gateway dispatch in process; the backends are recorded (`forwarded`) or answered by `backend`."""

    def __init__(self, root):
        path = root / "users.json"
        for login in ("reader1", "reader2"):
            users.change(path, "add", login, False, rounds=1000)
        users.change(path, "add", "owner1", False, rounds=1000, level="owner")
        users.change(path, "projects", "reader1", False, projects=[MINE])
        self.auth = gateway.Auth(root / "auth.json", path, None)
        self.file = root / "state" / gateway.REQUESTS_NAME
        self.file.parent.mkdir()
        self.server = SimpleNamespace(auth=self.auth, domain=DOMAIN, owner_host=OWNER, v1_marker=None,
                                      project_socket="project-test.sock", projects_port=8182, ask_port=8181,
                                      tenants_port=8183, requests=gateway.ProjectRequests(self.file))
        self.forwarded, self.sent = [], []
        self.found = None               # what the stand-in name check finds; "down" when it does not answer
        self.created = {"code": NEW, "created": True}
        self.owner = self.auth.new_owner_session("owner1")

    def backend(self, where, path, data):
        self.sent.append((path, data))
        if path == gateway.REQUEST_CHECK:
            return None if self.found == "down" else (200, {"found": self.found})
        if path == "/api/projects":
            return (201, self.created) if "code" in self.created else (400, self.created)
        raise AssertionError(path)

    def call(self, method, path, body=None, login="reader1", owner=False, headers=None):
        reply = []
        handler = object.__new__(gateway.Gateway)
        handler.server, handler.command, handler.path = self.server, method, path
        raw = b"" if body is None else (body if isinstance(body, bytes) else json.dumps(body).encode())
        h = {"Host": OWNER if owner else DOMAIN, "Content-Length": str(len(raw))}
        if owner:
            h["Cookie"] = gateway.OWNER_COOKIE + "=" + self.owner
            if method == "POST":
                h.update({"Origin": "https://" + OWNER, "Sec-Fetch-Site": "same-origin",
                          "X-AWB-CSRF": self.auth.owner_csrf(self.owner)})
        else:
            h["Cookie"] = "__Host-awb-session=" + self.auth.new_session(login)
            if method == "POST":
                h.update({"Origin": "https://" + DOMAIN, "Sec-Fetch-Site": "same-origin"})
        if method == "POST":
            h["Content-Type"] = "application/json"
        h.update(headers or {})
        handler.headers = Message()
        for k, v in h.items():
            handler.headers[k] = v
        handler.rfile = Body(raw)
        handler.connection = SimpleNamespace(settimeout=lambda seconds: None)
        handler.client_address = ("127.0.0.1", 12345)
        handler.reply = lambda status, body=b"", headers=None: reply.append((status, body))
        handler.forward = lambda backend, target, data, extra=None: (self.forwarded.append(target),
                                                                     reply.append((200, b'{"forwarded":true}')))
        handler.backend_json = self.backend
        handler.dispatch()
        assert len(reply) == 1
        status, data = reply[0]
        try:
            return status, json.loads(data)
        except ValueError:
            return status, data

    def rows(self):
        return json.loads(self.file.read_text())["requests"] if self.file.exists() else []


@pytest.fixture
def site(tmp_path):
    return Site(tmp_path)


def send(site, goal="Size a three-tier web shop on CCE for " + fx.CUSTOMER_CODE, login="reader1", **extra):
    return site.call("POST", gateway.REQUEST_PATH, {"goal": goal, **extra}, login=login)


# ------------------------------------------------------------------------------------------- the reader portal

def test_a_reader_gets_no_create_route_and_the_page_never_offers_new_project(site):
    status, data = site.call("GET", gateway.REQUEST_PATH)
    assert status == 200 and data["can_create"] is False and data["can_request"] is True
    assert data["requests"] == [] and data["kinds"] == ["query", "project"]
    for method, path in (("POST", "/api/projects"), ("GET", "/api/customers"),
                         ("GET", "/api/project-operations/" + "a" * 32)):
        status, _ = site.call(method, path, {} if method == "POST" else None)
        assert status == 404, path
    assert site.forwarded == []
    page = PAGE.read_text(encoding="utf-8")
    # decided up front from the answer above, never after a 404: no New project before or after it
    assert "let canCreate=false;" in page and "loadRequests();" in page
    assert "function newProjectButton(customer=''){if(!canCreate||!ownerRoutesAvailable)return requestProjectButton();" in page
    assert " if(!canCreate||!ownerRoutesAvailable||creation.busy)return;" in page
    assert "canCreate=!!d.can_create;" in page and "fetch('/api/project-requests',{method:'POST'" in page
    form = re.search(r"function openRequest\(\).*?\n", page).group(0)
    assert 'name="goal"' in form and 'name="notes"' in form and 'name="kind"' in form and "customer" not in form.replace(
        "customer or person name", "").replace("customer code", "").replace("The owner chooses the customer", "")
    assert "Never type a customer or person name here" in form


def test_a_request_is_stored_with_who_when_and_state_open(site):
    status, data = send(site, notes="Wanted by Friday.", kind="query")
    assert status == 201 and data["message"].startswith("Request %s is sent." % data["request"]["id"])
    row, = site.rows()
    assert row["login"] == "reader1" and row["state"] == "open" and row["kind"] == "query"
    assert row["notes"] == "Wanted by Friday." and re.fullmatch(r"R-[a-z2-7]{6}", row["id"])
    assert re.fullmatch(r"\d{4}-\d\d-\d\dT\d\d:\d\d:\d\dZ", row["created"])
    assert "login" not in data["request"]                                   # the reader's view has no login
    assert [p for p, _ in site.sent] == [gateway.REQUEST_CHECK]
    assert site.sent[0][1] == {"texts": [row["goal"], "Wanted by Friday."]}
    assert oct(os.stat(site.file).st_mode & 0o777) == "0o600"
    assert not [p for p in site.file.parent.iterdir() if p.name.startswith(".") and ".new-" in p.name]


def test_bad_fields_are_refused_with_a_plain_reason(site):
    assert send(site, goal="  ") == (400, {"error": "Enter the goal."})
    assert send(site, goal="x" * 501)[1] == {"error": "The goal is at most 500 characters long."}
    assert send(site, kind="topic")[1] == {"error": "The kind is query or project."}
    assert send(site, customer=fx.CUSTOMER_CODE)[1] == {"error": "A request has a goal, notes and a kind, nothing else."}
    assert send(site, goal="a\x1bb")[1] == {"error": "The goal has a control character."}
    assert site.call("POST", gateway.REQUEST_PATH, b"[1]")[1] == {"error": "Invalid request."}
    assert site.call("POST", gateway.REQUEST_PATH, {"goal": "x"}, headers={"Origin": "https://other.example"})[0] == 403
    assert site.rows() == []


def test_a_name_or_a_secret_is_refused_and_nothing_is_saved(site):
    site.found = "name"
    status, data = send(site, goal="Migrate the shop of " + fx.CUSTOMER_FORMS[1])
    assert status == 400 and data == {"error": gateway.REQUEST_TEXT["name"]}
    assert fx.CUSTOMER_FORMS[1] not in json.dumps(data)
    site.found = "secret"
    assert send(site) == (400, {"error": gateway.REQUEST_TEXT["secret"]})
    site.found = "down"
    assert send(site) == (503, {"error": gateway.REQUEST_CHECK_DOWN})
    assert site.rows() == []


def test_the_check_of_the_creation_service_finds_names_and_secrets(home):
    found = lambda *texts: create_api.text_check(home, list(texts))["found"]
    assert found("Size a three-tier web shop on CCE for " + fx.CUSTOMER_CODE) is None
    assert found("Migrate the shop of " + fx.CUSTOMER_FORMS[1]) == "name"
    assert found("fine", "a call with " + fx.PERSON_FORMS[0]) == "name"
    assert found("the db " + "pass" + "word: " + "Hx7pQ2v" + "Lm9sKw3Zr") == "secret"
    assert found("-----BEGIN OPENSSH " + "PRIVATE KEY-----") == "secret"


def test_the_text_check_route_answers_the_web_user_alone(home):
    store = create_api.ProjectStore(home, home.shared / "pw-state")

    def post(body, uid=os.getuid()):
        out = []
        service = object.__new__(create_api.Handler)
        service.server = SimpleNamespace(mode="projects", web_uid=os.getuid(), owner_uid=-1, store=store)
        service.path, service.command = create_api.TEXT_CHECK, "POST"
        service.connection = SimpleNamespace(getsockopt=lambda *a: struct.pack("3i", 0, uid, 0))
        service.headers = Message()
        for k, v in {"Content-Type": "application/json", "Content-Length": str(len(body))}.items():
            service.headers[k] = v
        service.rfile = io.BytesIO(body)
        service.reply = lambda status, answer: out.append((status, answer))
        service.do_POST()
        return out[0]

    assert post(json.dumps({"texts": ["Visit " + fx.ORG_FORMS[0]]}).encode()) == (200, {"found": "name"})
    assert post(json.dumps({"texts": ["Plain work"]}).encode()) == (200, {"found": None})
    assert post(b'{"texts": []}') == (400, {"error": "Invalid text check."})
    assert post(json.dumps({"texts": ["x"]}).encode(), uid=os.getuid() + 1) == (403, {"error": "Not allowed."})


def test_the_limits_of_one_login(site, monkeypatch):
    for n in range(gateway.REQUEST_RATE):
        assert send(site, goal="Request %d" % n)[0] == 201
    assert send(site) == (429, {"error": "At most 5 requests a day. Try again tomorrow."})
    assert send(site, login="reader2")[0] == 201                            # another login has its own limit
    later = site.server.requests.clock() + gateway.REQUEST_WINDOW + 1
    monkeypatch.setattr(site.server.requests, "clock", lambda: later)
    for n in range(gateway.REQUEST_OPEN_MAX - gateway.REQUEST_RATE):
        assert send(site, goal="Later %d" % n)[0] == 201
    assert send(site)[1] == {"error": "You have 10 open requests. Wait until the owner decides them."}
    # refused tries count as well, so the name check cannot be probed without end
    site.found = "name"
    for _ in range(gateway.REQUEST_TRIES):
        assert send(site, login="reader2")[0] == 400
    assert send(site, login="reader2") == (429, {"error": "Too many tries. Try again in an hour."})


def test_a_reader_sees_only_the_own_requests(site):
    send(site, goal="Mine")
    send(site, goal="Theirs", login="reader2")
    goals = lambda login: [r["goal"] for r in site.call("GET", gateway.REQUEST_PATH, login=login)[1]["requests"]]
    assert goals("reader1") == ["Mine"] and goals("reader2") == ["Theirs"]


def test_a_reader_cannot_call_the_owner_actions(site):
    ident = send(site)[1]["request"]["id"]
    for method, path in (("GET", gateway.OWNER_REQUESTS), ("POST", gateway.OWNER_REQUESTS + "/create"),
                         ("POST", gateway.OWNER_REQUESTS + "/decline")):
        assert site.call(method, path, {"id": ident, "customer": "none", "request_id": "a" * 32}
                         if method == "POST" else None)[0] == 404, path
    assert site.rows()[0]["state"] == "open" and [p for p, _ in site.sent] == [gateway.REQUEST_CHECK]
    # an owner session alone opens the owner host; a reader's cookie is not one
    assert site.call("GET", gateway.OWNER_REQUESTS, owner=True,
                     headers={"Cookie": "__Host-awb-session=" + site.auth.new_session("reader1")})[0] == 401


# ----------------------------------------------------------------------------------------- the owner host

def test_owner_create_runs_the_creation_and_grants_the_reader(site):
    ident = send(site, goal="Size the shop", kind="query")[1]["request"]["id"]
    assert site.call("GET", "/api/projects/" + NEW)[0] == 404              # reader1 has a list without it
    status, data = site.call("GET", gateway.OWNER_REQUESTS, owner=True)
    assert status == 200 and data["open"] == 1 and data["requests"][0]["login"] == "reader1"
    body = {"id": ident, "customer": fx.CUSTOMER_CODE, "request_id": "a" * 32, "tags": []}
    status, data = site.call("POST", gateway.OWNER_REQUESTS + "/create", body, owner=True)
    assert status == 201 and data["code"] == NEW and data["request"]["state"] == "created"
    assert site.sent[-1] == ("/api/projects", {"request_id": "a" * 32, "kind": "query", "goal": "Size the shop",
                                               "customer": fx.CUSTOMER_CODE, "tags": []})
    # the grant: the new code joins reader1's list, the gateway forwards it; reader2 had no list and keeps all
    assert site.call("GET", "/api/projects/" + NEW) == (200, {"forwarded": True})
    assert site.call("GET", "/api/projects/tcp-m3nb")[0] == 404
    assert site.auth.projects_of("reader1") == (MINE,)                       # users.json is not touched
    mine = site.call("GET", gateway.REQUEST_PATH)[1]["requests"][0]
    assert (mine["state"], mine["code"]) == ("created", NEW)
    assert site.call("POST", gateway.OWNER_REQUESTS + "/create", body, owner=True) == (
        409, {"error": "This request is decided already."})


def test_a_refused_creation_leaves_the_request_open(site):
    ident = send(site)[1]["request"]["id"]
    site.created = {"error": "Select a customer for customer work.", "field": "customer"}
    status, data = site.call("POST", gateway.OWNER_REQUESTS + "/create",
                             {"id": ident, "customer": "none", "request_id": "b" * 32}, owner=True)
    assert status == 400 and data["field"] == "customer"
    assert site.rows()[0]["state"] == "open" and not site.server.requests.creating
    assert site.call("POST", gateway.OWNER_REQUESTS + "/create", {"id": ident, "goal": "other",
                                                                  "request_id": "b" * 32}, owner=True)[0] == 400


def test_owner_decline_with_a_checked_reason(site):
    ident = send(site)[1]["request"]["id"]
    site.found = "name"
    assert site.call("POST", gateway.OWNER_REQUESTS + "/decline", {"id": ident, "reason": "Ask " + fx.PERSON_FORMS[0]},
                     owner=True) == (400, {"error": gateway.REQUEST_TEXT["name"]})
    site.found = None
    status, data = site.call("POST", gateway.OWNER_REQUESTS + "/decline", {"id": ident, "reason": "Covered by " + MINE},
                             owner=True)
    assert status == 200 and data["request"]["state"] == "declined"
    mine = site.call("GET", gateway.REQUEST_PATH)[1]["requests"][0]
    assert (mine["state"], mine["reason"]) == ("declined", "Covered by " + MINE)
    assert site.call("POST", gateway.OWNER_REQUESTS + "/decline", {"id": ident}, owner=True)[0] == 409
    assert site.call("POST", gateway.OWNER_REQUESTS + "/decline", {"id": "R-aaaaaa"}, owner=True)[0] == 404
    assert site.call("GET", "/api/projects/" + NEW)[0] == 404                # a decline grants nothing


def test_the_owner_page_lists_the_requests_with_create_and_decline():
    page = OWNER_PAGE.read_text(encoding="utf-8")
    assert 'id="h-requests"' in page and 'api("/api/owner/project-requests")' in page
    assert '"/api/owner/project-requests/create"' in page and '"/api/owner/project-requests/decline"' in page
    assert "loadRequests();loadTenants();" in page


# ---------------------------------------------------------------------------------------------- the CLI

def cli(site, *argv):
    out = []
    host = publish.Host(environ={"AWB_WEB_REQUESTS": str(site.file)}, geteuid=lambda: 1000)
    real = publish._say
    publish._say = out.append
    try:
        code = publish.main(["requests", *argv], host)
    finally:
        publish._say = real
    return code, out


def test_cli_list_create_and_decline(site, monkeypatch):
    first = send(site, goal="First")[1]["request"]["id"]
    second = send(site, goal="Second", login="reader2")[1]["request"]["id"]
    code, out = cli(site, "list")
    assert code == 0 and len(out) == 2 and out[0].startswith(second) and "reader2" in out[0]
    spawned = []
    monkeypatch.setattr(requests_cli, "_spawn", lambda kind, goal, tags: spawned.append((kind, goal, tags)) or NEW)
    monkeypatch.setattr(requests_cli, "_check", lambda texts: None)
    assert cli(site, "create", first, "--kind", "query") == (0, ["created %s from %s; reader1 may open it now"
                                                                 % (NEW, first)])
    assert spawned == [("query", "First", [])]
    assert site.call("GET", "/api/projects/" + NEW) == (200, {"forwarded": True})
    assert cli(site, "decline", second, "--reason", "Not now") == (0, ["declined %s; reader2 sees it in the portal"
                                                                       % second])
    assert cli(site, "list") == (0, ["no open requests"])
    assert len(cli(site, "list", "--all")[1]) == 2
    assert cli(site, "decline", second)[0] == 1                               # decided already
    assert cli(site, "create")[0] == 1                                        # no id


def test_cli_refuses_the_host_file_without_sudo(tmp_path):
    host = publish.Host(environ={}, geteuid=lambda: 1000)
    assert publish.main(["requests", "list"], host) == 1


def test_the_gateway_reaches_the_check_of_the_creation_service_on_its_socket(home, tmp_path):
    import threading
    sock = str(tmp_path / "create.sock")
    server = gateway.UnixServer(gateway.unix_listener(sock), create_api.Handler)
    server.mode, server.web_uid, server.owner_uid = "projects", os.getuid(), -1
    server.store = create_api.ProjectStore(home, home.shared / "pw-state")
    threading.Thread(target=server.serve_forever, daemon=True).start()
    try:
        handler = object.__new__(gateway.Gateway)
        handler.server, handler.level = SimpleNamespace(domain=DOMAIN, project_socket=sock), "reader"
        assert handler.backend_json(sock, gateway.REQUEST_CHECK, {"texts": ["Plain work"]}) == (200, {"found": None})
        with pytest.raises(gateway.RequestRefused) as refused:
            handler.check_texts(["Visit " + fx.CUSTOMER_FORMS[0]])
        assert (refused.value.status, refused.value.message) == (400, gateway.REQUEST_TEXT["name"])
        assert handler.backend_json(str(tmp_path / "none.sock"), gateway.REQUEST_CHECK, {"texts": ["x"]}) is None
    finally:
        server.shutdown()
        server.server_close()
