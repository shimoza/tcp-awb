"""The owner's word of 2026-12-15 for tcp-6edq: reads of the oneclick admin API through the key service
(awb/tcp/oneclick.py, awb/tcp/keys.py).

A stand-in HTTP layer plays the one2 API and its Passport token route. No live call. Every token, secret and id here
is invented.
"""
from __future__ import annotations

import json
import urllib.parse

import pytest

from awb import cli
from awb.tcp import keys, oneclick, xchg
from tests.test_keys import (LAB_WRITES, PROJECT, STORE, calls_logged_here, gw, no_waiting,  # noqa: F401
                             running_service, svc)

ALIAS = "oneclick-6edq"
CODE = "tcp-6edq"
BASE = "https://de-api.oneclick.services/api"
TOKEN = "-".join(("invented", "oneclick", "bearer", "4711"))
CLIENT_SECRET = "-".join(("Invented", "Client", "Secret", "0815"))
TOKEN_STORE = {"%s/base_url" % ALIAS: BASE, "%s/token" % ALIAS: TOKEN}
CLIENT_STORE = {"%s/base_url" % ALIAS: BASE, "%s/client_id" % ALIAS: "7", "%s/client_secret" % ALIAS: CLIENT_SECRET}
SETTINGS = {"lab_writes": LAB_WRITES, "oneclick_read": ALIAS}


class FakeOneclick:
    """The one2 API and its token route in one callable of the shape of graph.https."""

    def __init__(self):
        self.calls: list[tuple[str, str, dict, bytes | None]] = []
        self.issued = 0
        self.valid = {TOKEN}
        self.echo = False
        self.refuse_token = False
        self.extra: list[str] = []

    def __call__(self, method, url, headers, body):
        self.calls.append((method, url, dict(headers), body))
        parts = urllib.parse.urlsplit(url)
        assert parts.hostname == "de-api.oneclick.services"
        if parts.path == "/oauth/token":
            form = dict(urllib.parse.parse_qsl(body.decode()))
            if (self.refuse_token or method != "POST" or form.get("grant_type") != "client_credentials"
                    or form.get("client_id") != "7" or form.get("client_secret") != CLIENT_SECRET):
                return 401, json.dumps({"error": "invalid_client", "message": "bad " + CLIENT_SECRET}).encode()
            self.issued += 1
            fresh = "-".join(("passport", "invented", "%04d" % self.issued))
            self.valid = {fresh}
            return 200, json.dumps({"access_token": fresh, "expires_in": 31536000}).encode()
        auth = headers.get("Authorization", "")
        if auth[len("Bearer "):] not in self.valid:
            return 401, json.dumps({"status": "error", "code": 401, "message": "Unauthenticated."}).encode()
        assert parts.path.startswith("/api/")
        if method == "HEAD":
            return 200, b""
        data = [{"id": 1, "name": "pool-a", "password": "pool-pw-invented", "apiToken": "x-invented",
                 "hasDrive": "1"}]
        if self.echo:
            data.append({"seen": [auth[len("Bearer "):]] + self.extra})
        return 200, json.dumps({"status": "success", "data": data, "query": parts.query}).encode()

    def api(self):
        return [c for c in self.calls if "/oauth/token" not in c[1]]


@pytest.fixture
def fake(svc):
    f = FakeOneclick()
    svc.oneclick_http = f
    svc._active_project = lambda code: code in (PROJECT, CODE)
    return f


def load(svc, settings=None, store=None):
    return keys.unlock(svc.admin_path, sorted(STORE), reader=lambda e: STORE[e],
                       settings=dict(SETTINGS) if settings is None else settings,
                       oneclick_reader=lambda e: (TOKEN_STORE if store is None else store)[e])


def call(svc, **req):
    req.setdefault("op", "call")
    req.setdefault("tenant", ALIAS)
    req.setdefault("service", "oneclick")
    req.setdefault("method", "GET")
    req.setdefault("project", CODE)
    return keys.request(svc.call_path, req)


def logged(tmp_path):
    return [line.split("\t") for f in (tmp_path / "log").glob("cloud-*.tsv") for line in f.read_text().splitlines()]


# --------------------------------------------------------------------------- keys.conf and the load


def test_the_oneclick_read_line_of_keys_conf(tmp_path):
    conf = tmp_path / "keys.conf"
    conf.write_text("oneclick_read = oneclick-6edq, oneclick-two\n")
    assert oneclick.of_settings(xchg.read_settings(conf)) == ["oneclick-6edq", "oneclick-two"]
    for bad in ("tcp-10491", "oneclick-6edq oneclick-6edq", "OneClick-6edq", "oneclick-", "entra-test"):
        conf.write_text("oneclick_read = %s\n" % bad)
        with pytest.raises(xchg.XchgError) as err:
            xchg.read_settings(conf)
        assert "oneclick_read" in str(err.value)
    assert oneclick.of_settings({}) == []


def test_unlock_loads_the_token_and_the_status_names_no_value(svc, capsys):
    summary = load(svc)
    assert summary[ALIAS]["oneclick"] == "token" and summary[ALIAS]["roles"] == []
    assert svc.tenants[ALIAS]["oneclick"] == {"base_url": BASE, "token": TOKEN}
    assert cli.main(["keys", "status"]) == 0
    out = capsys.readouterr().out
    assert ALIAS in out and "oneclick instance" in out and TOKEN not in out


def test_without_the_line_nothing_is_read_and_no_call_is_made(svc, fake):
    read = []
    keys.unlock(svc.admin_path, sorted(STORE), reader=lambda e: STORE[e], settings={"lab_writes": LAB_WRITES},
                oneclick_reader=lambda e: read.append(e) or TOKEN_STORE[e])
    assert read == [] and ALIAS not in svc.tenants
    assert call(svc, path="/users")["error"] == oneclick.CLOSED_LINE % ALIAS
    assert fake.calls == []


def test_a_missing_credential_names_the_owners_step_never_a_value(svc, fake):
    with pytest.raises(keys.KeysError) as err:
        load(svc, store={"%s/base_url" % ALIAS: BASE})
    assert "awb/oneclick/oneclick-6edq/token" in str(err.value) and "client_secret" in str(err.value)
    with pytest.raises(keys.KeysError) as err:
        load(svc, store={"%s/token" % ALIAS: TOKEN})
    assert "awb/oneclick/oneclick-6edq/base_url" in str(err.value) and TOKEN not in str(err.value)
    with pytest.raises(keys.KeysError) as err:
        load(svc, store=dict(TOKEN_STORE, **{"%s/base_url" % ALIAS: "http://x.example/" + TOKEN}))
    assert "base_url" in str(err.value) and TOKEN not in str(err.value)
    # the line names the alias, the running service holds no credential of it: the owner's step in one line
    load(svc, settings={"lab_writes": LAB_WRITES})
    with svc.lock:
        svc.settings = dict(svc.settings, oneclick_read=ALIAS)
    line = call(svc, path="/users")["error"]
    assert line == oneclick.UNLOADED_LINE % (ALIAS, ALIAS, ALIAS)
    assert "pass" in line and "awb keys unlock" in line and fake.calls == []


# --------------------------------------------------------------------------- reads


def test_a_get_passes_signed_masked_and_logged_with_the_project(svc, fake, tmp_path):
    load(svc)
    fake.echo = True
    answer = call(svc, path="/destination-pools", query={"page": "2", "filter[name]": "pool a"})
    assert answer["ok"] and answer["status"] == 200, answer
    data = answer["data"]["data"]
    assert data[0]["name"] == "pool-a" and data[0]["hasDrive"] == "1"
    assert data[0]["password"] == keys.MASK and data[0]["apiToken"] == keys.MASK
    assert data[1]["seen"] == [keys.MASK]
    method, url, headers, body = fake.api()[-1]
    assert method == "GET" and body is None and url.startswith(BASE + "/destination-pools?page=2&filter[name]=")
    assert headers["Authorization"] == "Bearer " + TOKEN
    text = json.dumps(answer)
    assert TOKEN not in text and "pool-pw-invented" not in text
    lines = logged(tmp_path)
    assert lines[-1][2:9] == [ALIAS, "read", "GET", "oneclick", "-", "200", CODE]
    assert TOKEN not in json.dumps(lines)


@pytest.mark.parametrize("path", ["/users", "/users/12", "/groups/list", "/app-profiles/3", "/policies/filter",
                                  "/activities", "/app-instances/user/9", "/destination-pools/4/autoscaling-logs",
                                  "/divisions/1/groups"])
def test_the_read_areas_pass(svc, fake, path):
    load(svc)
    assert call(svc, path=path)["status"] == 200


def test_head_passes(svc, fake):
    load(svc)
    answer = call(svc, method="HEAD", path="/users")
    assert answer["ok"] and answer["status"] == 200 and fake.api()[-1][0] == "HEAD"


@pytest.mark.parametrize("method", ["POST", "PUT", "PATCH", "DELETE", "OPTIONS"])
@pytest.mark.parametrize("role", ["read", "lab"])
def test_every_other_method_is_refused_whatever_the_role(svc, fake, method, role):
    load(svc)
    answer = call(svc, method=method, role=role, path="/users/12", body={"name": "x"})
    assert answer["error"] == oneclick.METHOD_LINE
    assert fake.calls == []


@pytest.mark.parametrize("path", ["/login", "/connections", "/oauth/token", "/users/../login", "/users/./1", "//users",
                                  "/users?page=1", "users", "/network-security-groups", "/pwnedpasswords/x",
                                  "/mqtt/helper/channels", "/users/a b", "/users/%2e%2e", "/a/b/c/d/e/f/g"])
def test_an_unknown_path_is_refused(svc, fake, path):
    load(svc)
    assert call(svc, path=path)["error"] == oneclick.PATH_LINE
    assert fake.calls == []


@pytest.mark.parametrize("path", ["/app-instances/shortcut/abc/gateway", "/app-instances/5/settings",
                                  "/divisions/1/settings", "/users/4/events/logout", "/app-profiles/shortcut/x/login",
                                  "/users/4/Password"])
def test_sign_in_gateway_events_and_settings_segments_are_refused(svc, fake, path):
    load(svc)
    assert call(svc, path=path)["error"] == oneclick.SEGMENT_LINE
    assert fake.calls == []


def test_another_project_is_refused(svc, fake):
    load(svc)
    assert call(svc, path="/users", project=PROJECT)["error"] == oneclick.PROJECT_LINE
    assert call(svc, path="/users", project="")["error"] == oneclick.PROJECT_LINE
    svc._active_project = lambda code: code == PROJECT          # tcp-6edq closed: refused as well
    assert call(svc, path="/users")["error"] == oneclick.PROJECT_LINE
    assert fake.calls == []


def test_a_session_of_another_project_and_the_console_are_refused(svc, fake):
    load(svc)
    req = {"tenant": ALIAS, "service": "oneclick", "method": "GET", "path": "/users", "project": CODE}
    with pytest.raises(keys.Refused) as err:
        svc._call(dict(req), 4242, caller=PROJECT)       # a session of tcp-ab2c names tcp-6edq: its folder decides
    assert "folder of an active project" in str(err.value)
    with pytest.raises(keys.Refused) as err:
        svc._call(dict(req, project=PROJECT), 4242, caller=PROJECT)
    assert str(err.value) == oneclick.PROJECT_LINE
    svc._console_uid = lambda: 4243
    with pytest.raises(keys.Refused) as err:
        svc._call(dict(req), 4243)
    assert str(err.value) == oneclick.CONSOLE_LINE
    assert fake.calls == []


def test_only_the_service_oneclick_on_a_oneclick_alias(svc, fake):
    load(svc)
    assert call(svc, service="vpc", path="/v1/{project_id}/vpcs")["error"] == oneclick.ONLY_LINE % ALIAS
    assert call(svc, tenant="test-1", path="/users")["error"] == oneclick.NOT_ONECLICK_LINE % "test-1"
    assert fake.calls == []


# --------------------------------------------------------------------------- an API client instead of a token


def test_an_api_client_takes_a_token_by_the_client_credentials_grant_and_never_shows_it(svc, fake, tmp_path):
    summary = load(svc, store=CLIENT_STORE)
    assert summary[ALIAS]["oneclick"] == "client"
    fake.echo = True
    fake.extra = [CLIENT_SECRET]
    first = call(svc, path="/users")
    again = call(svc, path="/groups")
    assert first["status"] == 200 and again["status"] == 200 and fake.issued == 1
    token_calls = [c for c in fake.calls if c[1].endswith("/oauth/token")]
    assert [c[1] for c in token_calls] == ["https://de-api.oneclick.services/oauth/token"]
    assert first["data"]["data"][1]["seen"] == [keys.MASK, keys.MASK]
    fake.valid = {"revoked"}                       # the held token is no longer taken: one new token, one retry
    assert call(svc, path="/users")["status"] == 200 and fake.issued == 2
    assert CLIENT_SECRET not in json.dumps(logged(tmp_path)) and "passport-invented" not in json.dumps(logged(tmp_path))
    assert keys.request(svc.admin_path, {"op": "lock"})["ok"]
    assert svc.oneclick_tokens.values() == []


def test_a_refused_api_client_names_the_status_never_the_secret(svc, fake):
    load(svc, store=CLIENT_STORE)
    fake.refuse_token = True
    answer = call(svc, path="/users")
    assert not answer["ok"] and "HTTP 401 invalid_client" in answer["error"]
    assert CLIENT_SECRET not in json.dumps(answer) and fake.api() == []


# --------------------------------------------------------------------------- the command line


def test_awb_cloud_call_reads_oneclick_through_the_service(svc, fake, capsys):
    load(svc)
    rc = cli.main(["cloud", "call", "GET", "oneclick", "/policies", "--tenant", ALIAS, "--project", CODE])
    out = capsys.readouterr()
    assert rc == 0, out.err
    assert json.loads(out.out)["data"][0]["name"] == "pool-a" and TOKEN not in out.out
    rc = cli.main(["cloud", "call", "DELETE", "oneclick", "/policies/3", "--tenant", ALIAS, "--role", "lab",
                   "--project", CODE])
    err = capsys.readouterr().err
    assert rc == 2 and "GET and HEAD" in err
