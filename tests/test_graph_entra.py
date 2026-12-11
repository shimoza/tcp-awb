"""Dev ask 2026-12-11-tcp-bqxi-10: calls of the service graph on an Entra test directory through the key service
(awb/tcp/graph.py, awb/tcp/keys.py).

A stand-in HTTP layer plays the token endpoint and Graph: it hands out an app token for the invented client
credential and answers only the newest token. No live call. Every id, secret and token here is invented.
"""
from __future__ import annotations

import json
import urllib.parse

import pytest

from awb import cli
from awb.tcp import graph, keys, xchg
from tests.test_keys import (LAB_WRITES, PROJECT, STORE, calls_logged_here, gw, no_waiting,  # noqa: F401
                             running_service, svc)

ALIAS = "entra-test"


def invented_id(digit: str) -> str:
    """An invented id of the form of an Entra object id, built at run time so no id stands in the file."""
    return "-".join((digit * 8, digit * 4, "4" + digit * 3, "8" + digit * 3, digit * 12))


GRAPH_APP_ID = invented_id("a")                                   # stands for the app id of graph itself
TENANT_ID = invented_id("0")
CLIENT_ID = invented_id("1")
SECRET = "-".join(("Invented", "Entra", "Secret", "0815"))       # built from pieces: an invented value
APP_OID = invented_id("2")                 # an app registration of the test directory
OWN_APP_OID = invented_id("3")             # the key service's own app registration
OTHER_APP_ID = invented_id("4")
SP_OWN_ORG = invented_id("5")              # the service principal of APP_OID
SP_SELF = invented_id("6")                 # the key service's own service principal
SP_FOREIGN = invented_id("7")              # a service principal of another organisation
FOREIGN_ORG = invented_id("8")
USER_ID = invented_id("9")
ENTRA_STORE = {"%s/tenant_id" % ALIAS: TENANT_ID, "%s/client_id" % ALIAS: CLIENT_ID,
               "%s/client_secret" % ALIAS: SECRET}
SETTINGS = {"lab_writes": LAB_WRITES, "entra_test": ALIAS}


class FakeGraph:
    """The token endpoint and Graph in one callable of the shape of graph.https."""

    def __init__(self):
        self.calls: list[tuple[str, str, dict, bytes | None]] = []
        self.tokens = 0
        self.current = ""
        self.life = 3599
        self.echo = False
        self.refuse_token = False
        self.late: dict[str, int] = {}
        self.objects = {
            "applications/" + APP_OID: {"id": APP_OID, "appId": OTHER_APP_ID},
            "applications/" + OWN_APP_OID: {"id": OWN_APP_OID, "appId": CLIENT_ID},
            "servicePrincipals/" + SP_OWN_ORG: {"appId": OTHER_APP_ID, "appOwnerOrganizationId": TENANT_ID},
            "servicePrincipals/" + SP_SELF: {"appId": CLIENT_ID, "appOwnerOrganizationId": TENANT_ID},
            "servicePrincipals/" + SP_FOREIGN: {"appId": GRAPH_APP_ID,
                                                "appOwnerOrganizationId": FOREIGN_ORG},
        }

    def __call__(self, method, url, headers, body):
        self.calls.append((method, url, dict(headers), body))
        parts = urllib.parse.urlsplit(url)
        if parts.hostname == "login.microsoftonline.com":
            form = dict(urllib.parse.parse_qsl(body.decode()))
            if (self.refuse_token or parts.path != "/%s/oauth2/v2.0/token" % TENANT_ID
                    or form.get("client_secret") != SECRET or form.get("client_id") != CLIENT_ID
                    or form.get("scope") != graph.SCOPE or form.get("grant_type") != "client_credentials"):
                return 401, json.dumps({"error": "invalid_client", "error_codes": [7000215],
                                        "error_description": "bad secret " + SECRET}).encode()
            self.tokens += 1
            self.current = "graph-tok-invented-%04d" % self.tokens
            return 200, json.dumps({"access_token": self.current, "expires_in": self.life,
                                    "token_type": "Bearer"}).encode()
        assert parts.hostname == "graph.microsoft.com"
        if headers.get("Authorization") != "Bearer " + self.current:
            return 401, json.dumps({"error": {"code": "InvalidAuthenticationToken", "message": "expired"}}).encode()
        path = parts.path[len("/v1.0/"):] if parts.path.startswith("/v1.0/") else parts.path
        if method == "GET" and self.late.get(path):
            self.late[path] -= 1
            return 404, json.dumps({"error": {"code": "Request_ResourceNotFound"}}).encode()
        if method == "GET" and path in self.objects:
            return 200, json.dumps(self.objects[path]).encode()
        if method == "GET":
            data = {"value": [{"id": APP_OID, "displayName": "oidc-lab"}], "query": parts.query}
            if self.echo:
                data["seen"] = [self.current, SECRET]
            return 200, json.dumps(data).encode()
        if method == "DELETE" or method == "PATCH":
            return 204, b""
        return 201, json.dumps({"id": "new-object", "sent": json.loads(body or b"null")}).encode()

    def sent(self, method=None):
        """The calls to graph.microsoft.com (not the token requests) of `method`, or all of them."""
        return [c for c in self.calls if "graph.microsoft.com" in c[1] and method in (None, c[0])]


@pytest.fixture
def fake(svc):
    f = FakeGraph()
    svc.graph_http = f
    return f


def load(svc, settings=None, store=None):
    return keys.unlock(svc.admin_path, sorted(STORE), reader=lambda e: STORE[e],
                       settings=dict(SETTINGS) if settings is None else settings,
                       entra_reader=lambda e: (store or ENTRA_STORE)[e])


def call(svc, **req):
    req.setdefault("op", "call")
    req.setdefault("tenant", ALIAS)
    req.setdefault("service", "graph")
    return keys.request(svc.call_path, req)


# --------------------------------------------------------------------------- keys.conf and the load


def test_the_entra_test_line_of_keys_conf(tmp_path):
    conf = tmp_path / "keys.conf"
    conf.write_text("entra_test = entra-test, entra-two\n")
    assert graph.of_settings(xchg.read_settings(conf)) == ["entra-test", "entra-two"]
    for bad in ("tcp-10491", "entra-test entra-test", "Entra-Test", "entra-"):
        conf.write_text("entra_test = %s\n" % bad)
        with pytest.raises(xchg.XchgError) as err:
            xchg.read_settings(conf)
        assert "entra_test" in str(err.value)
    assert graph.of_settings({}) == []


def test_unlock_loads_the_credential_and_the_status_names_no_value(svc, capsys):
    summary = load(svc)
    assert summary[ALIAS]["entra"] is True and summary[ALIAS]["roles"] == []
    assert svc.tenants[ALIAS]["entra"] == {"tenant_id": TENANT_ID, "client_id": CLIENT_ID, "client_secret": SECRET}
    assert cli.main(["keys", "status"]) == 0
    out = capsys.readouterr().out
    assert ALIAS in out and "Entra test directory" in out and SECRET not in out


def test_without_the_line_no_credential_is_read(svc):
    read = []
    keys.unlock(svc.admin_path, sorted(STORE), reader=lambda e: STORE[e], settings={"lab_writes": LAB_WRITES},
                entra_reader=lambda e: read.append(e) or ENTRA_STORE[e])
    assert read == [] and ALIAS not in svc.tenants


def test_a_missing_or_malformed_part_names_the_entry_never_a_value(svc):
    short = {k: v for k, v in ENTRA_STORE.items() if not k.endswith("client_secret")}
    with pytest.raises(keys.KeysError) as err:
        load(svc, store=short)
    assert "awb/entra/entra-test/client_secret" in str(err.value)
    bad = dict(ENTRA_STORE, **{"%s/tenant_id" % ALIAS: "not-an-id-" + SECRET})
    with pytest.raises(keys.KeysError) as err:
        load(svc, store=bad)
    assert "tenant_id" in str(err.value) and SECRET not in str(err.value)


def test_the_store_files_of_the_freshness_lines():
    files = keys._store_files(ALIAS, {"roles": {}, "secrets": {}, "entra": dict.fromkeys(graph.PARTS)})
    assert files["entra/client_secret"] == "awb/entra/entra-test/client_secret"


# --------------------------------------------------------------------------- reads, the token and the mask


def test_a_read_takes_one_token_signs_with_it_and_masks_the_answer(svc, fake, tmp_path):
    load(svc)
    fake.echo = True
    first = call(svc, method="GET", path="/v1.0/applications", query={"$select": "id,displayName"})
    assert first["ok"] and first["status"] == 200, first
    assert first["data"]["value"][0]["id"] == APP_OID
    assert first["data"]["seen"] == [keys.MASK, keys.MASK]
    assert "%24select=id%2CdisplayName" in first["data"]["query"] or "$select=id%2CdisplayName" in \
        first["data"]["query"]
    again = call(svc, method="GET", path="/v1.0/applications")
    assert again["ok"] and fake.tokens == 1, "the token is held, not taken for each call"
    assert all(c[2]["Authorization"] == "Bearer " + fake.current for c in fake.sent())
    log = (tmp_path / "log").glob("cloud-*.tsv")
    lines = [line.split("\t") for f in log for line in f.read_text().splitlines()]
    assert [line[2:8] for line in lines][-1] == [ALIAS, "read", "GET", "graph", "-", "200"]
    assert SECRET not in json.dumps(lines) and fake.current not in json.dumps(lines)


def test_a_filter_with_blanks_and_quotes_reaches_graph_encoded(svc, fake):
    load(svc)
    answer = call(svc, method="GET", path="/v1.0/users", query={"$filter": "startswith(displayName,'lab user')",
                                                                "$count": "true"},
                  headers={"ConsistencyLevel": "eventual"})
    assert answer["ok"], answer
    method, url, headers, _ = fake.sent()[-1]
    assert "%24filter=startswith%28displayName%2C%27lab%20user%27%29" in url.replace("$", "%24")
    assert headers["ConsistencyLevel"] == "eventual"


def test_a_token_near_its_end_is_taken_again_and_a_401_renews_it_once(svc, fake):
    load(svc)
    fake.life = 200                      # below the renew margin: every call takes a new one
    call(svc, method="GET", path="/v1.0/groups")
    call(svc, method="GET", path="/v1.0/groups")
    assert fake.tokens == 2
    fake.life = 3599
    call(svc, method="GET", path="/v1.0/groups")
    fake.current = "graph-tok-revoked"   # Graph no longer takes the held token
    answer = call(svc, method="GET", path="/v1.0/groups")
    assert answer["ok"] and answer["status"] == 200 and fake.tokens == 4


def test_a_refused_client_credential_names_the_code_never_the_secret(svc, fake):
    load(svc)
    fake.refuse_token = True
    answer = call(svc, method="GET", path="/v1.0/applications")
    assert not answer["ok"] and "AADSTS7000215" in answer["error"] and SECRET not in json.dumps(answer)
    assert fake.sent() == []


# --------------------------------------------------------------------------- what is refused


def test_closed_without_the_line_and_only_graph_on_an_entra_alias(svc, fake):
    load(svc)
    assert call(svc, tenant="entra-other", method="GET", path="/v1.0/users")["error"] == \
        graph.CLOSED_LINE % "entra-other"
    assert call(svc, method="GET", service="vpc", path="/v1/{project_id}/vpcs")["error"] == \
        graph.ONLY_GRAPH_LINE % ALIAS
    assert call(svc, tenant="test-1", method="GET", path="/v1.0/users")["error"] == graph.NOT_GRAPH_LINE % "test-1"
    load(svc, settings={"lab_writes": LAB_WRITES})
    assert call(svc, method="GET", path="/v1.0/users")["error"] == graph.CLOSED_LINE % ALIAS
    assert fake.calls == []


@pytest.mark.parametrize("path", ["/v2.0/users", "/v1.0", "/v1.0/../beta/users", "/v1.0/users/./x",
                                  "/v1.0//users", "/v1.0/users?$top=1", "users", "/v1.0/a b"])
def test_a_path_that_is_not_plain_graph_is_refused(svc, fake, path):
    load(svc)
    assert call(svc, method="GET", path=path)["error"] == graph.PATH_LINE
    assert fake.calls == []


def test_a_write_needs_the_lab_role_and_an_active_project(svc, fake):
    load(svc)
    body = {"web": {"redirectUris": ["https://lab.example/cb"]}}
    assert "allows GET only" in call(svc, method="PATCH", path="/v1.0/applications/" + APP_OID, body=body)["error"]
    assert call(svc, method="PATCH", role="lab", path="/v1.0/applications/" + APP_OID,
                body=body)["error"] == "a write needs the code of an active project"
    assert call(svc, method="PATCH", role="lab", path="/v1.0/applications/" + APP_OID, body=body,
                project="tcp-zz99")["error"] == "a write needs the code of an active project"
    assert fake.sent("PATCH") == []
    answer = call(svc, method="PATCH", role="lab", path="/v1.0/applications/" + APP_OID, body=body, project=PROJECT)
    assert answer["ok"] and answer["status"] == 204, answer
    patch = fake.sent("PATCH")
    assert len(patch) == 1 and json.loads(patch[0][3]) == body


@pytest.mark.parametrize("method,path,body,line", [
    ("POST", "/v1.0/applications/%s/addPassword" % APP_OID, {}, graph.CREDENTIAL_LINE),
    ("POST", "/v1.0/servicePrincipals/%s/addKey" % SP_OWN_ORG, {}, graph.CREDENTIAL_LINE),
    ("POST", "/v1.0/applications/%s/microsoft.graph.addPassword" % APP_OID, {}, graph.CREDENTIAL_LINE),
    ("POST", "/beta/Applications/%s/AddPassword" % APP_OID, {}, graph.CREDENTIAL_LINE),
    ("POST", "/v1.0/$Batch", {"requests": []}, graph.GRANT_LINE),
    ("POST", "/v1.0/applications/%s/federatedIdentityCredentials" % APP_OID, {}, graph.CREDENTIAL_LINE),
    ("PATCH", "/v1.0/applications/" + APP_OID, {"keyCredentials": []}, graph.CREDENTIAL_LINE),
    ("POST", "/v1.0/applications", {"displayName": "x", "passwordCredentials": [{}]}, graph.CREDENTIAL_LINE),
    ("POST", "/v1.0/users/%s/authentication/temporaryAccessPassMethods" % USER_ID, {}, graph.CREDENTIAL_LINE),
    ("POST", "/v1.0/oauth2PermissionGrants", {}, graph.GRANT_LINE),
    ("POST", "/v1.0/directoryRoles/x/members/$ref", {}, graph.GRANT_LINE),
    ("POST", "/v1.0/roleManagement/directory/roleAssignments", {}, graph.GRANT_LINE),
    ("POST", "/v1.0/$batch", {"requests": []}, graph.GRANT_LINE),
    ("PATCH", "/v1.0/applications(appId='%s')" % CLIENT_ID, {}, graph.WRITE_FORM_LINE),
    ("PATCH", "/v1.0/servicePrincipals(appId='%s')" % GRAPH_APP_ID, {}, graph.WRITE_FORM_LINE),
    ("POST", "/v1.0/servicePrincipals", {"appId": CLIENT_ID}, graph.OWN_APP_LINE),
])
def test_credentials_grants_batch_and_name_forms_are_refused_before_any_call(svc, fake, method, path, body, line):
    load(svc)
    answer = call(svc, method=method, role="lab", path=path, body=body, project=PROJECT)
    assert answer["error"] == line
    assert fake.calls == []


def test_a_credential_read_is_refused_too(svc, fake):
    load(svc)
    assert call(svc, method="GET", path="/v1.0/applications/%s/federatedIdentityCredentials"
                % APP_OID)["error"] == graph.CREDENTIAL_LINE


def test_the_own_app_registration_and_a_foreign_service_principal_stay_untouched(svc, fake):
    load(svc)
    for method, path, line in (("PATCH", "/v1.0/applications/" + OWN_APP_OID, graph.OWN_APP_LINE),
                               ("DELETE", "/v1.0/applications/" + OWN_APP_OID, graph.OWN_APP_LINE),
                               ("PATCH", "/v1.0/servicePrincipals/" + SP_SELF, graph.OWN_APP_LINE),
                               ("PATCH", "/v1.0/servicePrincipals/" + SP_FOREIGN, graph.FOREIGN_SP_LINE),
                               ("POST", "/v1.0/servicePrincipals/%s/owners/$ref" % SP_FOREIGN, graph.FOREIGN_SP_LINE)):
        body = None if method == "DELETE" else {"tags": ["lab"]}
        assert call(svc, method=method, role="lab", path=path, body=body, project=PROJECT)["error"] == line, path
    assert [c[0] for c in fake.sent()] == ["GET"] * 5
    answer = call(svc, method="PATCH", role="lab", path="/v1.0/servicePrincipals/" + SP_OWN_ORG,
                  body={"appRoleAssignmentRequired": True}, project=PROJECT)
    assert answer["ok"] and answer["status"] == 204, answer


def test_app_roles_are_assigned_only_of_an_app_of_the_test_directory(svc, fake):
    load(svc)
    path = "/v1.0/users/%s/appRoleAssignments" % USER_ID
    graph_role = {"principalId": USER_ID, "resourceId": SP_FOREIGN, "appRoleId": invented_id("b")}
    assert call(svc, method="POST", role="lab", path=path, body=graph_role,
                project=PROJECT)["error"] == graph.ASSIGN_FOREIGN_LINE
    assert call(svc, method="POST", role="lab", path=path, body={"principalId": USER_ID},
                project=PROJECT)["error"] == graph.ASSIGN_LINE
    to_self = "/v1.0/servicePrincipals/%s/appRoleAssignments" % SP_SELF
    assert call(svc, method="POST", role="lab", path=to_self, body=dict(graph_role, resourceId=SP_OWN_ORG),
                project=PROJECT)["error"] == graph.OWN_APP_LINE
    assert fake.sent("POST") == []
    own = dict(graph_role, resourceId=SP_OWN_ORG)
    answer = call(svc, method="POST", role="lab", path=path, body=own, project=PROJECT)
    assert answer["ok"] and answer["status"] == 201 and answer["data"]["sent"] == own
    assigned = call(svc, method="POST", role="lab", path="/v1.0/servicePrincipals/%s/appRoleAssignedTo" % SP_OWN_ORG,
                    body=own, project=PROJECT)
    assert assigned["ok"] and assigned["status"] == 201


def test_a_service_principal_made_a_moment_ago_is_read_again_until_graph_shows_it(svc, fake, monkeypatch):
    load(svc)
    waits = []
    monkeypatch.setattr(graph.time, "sleep", waits.append)
    own = {"principalId": USER_ID, "resourceId": SP_OWN_ORG, "appRoleId": "00000000-0000-0000-0000-000000000000"}
    path = "/v1.0/servicePrincipals/%s/appRoleAssignedTo" % SP_OWN_ORG
    fake.late["servicePrincipals/" + SP_OWN_ORG] = 2
    answer = call(svc, method="POST", role="lab", path=path, body=own, project=PROJECT)
    assert answer["ok"] and answer["status"] == 201, answer
    assert waits == list(graph.SETTLE[:2])
    fake.late["servicePrincipals/" + SP_OWN_ORG] = len(graph.SETTLE) + 1
    unseen = call(svc, method="POST", role="lab", path=path, body=own, project=PROJECT)
    assert unseen["error"] == graph.UNSEEN_LINE % ("the service principal " + SP_OWN_ORG)
    assert len(fake.sent("POST")) == 1


def test_a_test_user_password_may_be_drawn_and_never_comes_back(svc, fake):
    load(svc)
    body = {"displayName": "lab-user-1", "accountEnabled": True, "mailNickname": "labuser1",
            "userPrincipalName": "labuser1@lab.example", "passwordProfile": {"password": keys.RANDOM_PASSWORD,
                                                                             "forceChangePasswordNextSignIn": False}}
    answer = call(svc, method="POST", role="lab", path="/v1.0/users", body=body, project=PROJECT)
    assert answer["ok"] and answer["data"]["sent"]["passwordProfile"]["password"] == keys.MASK
    sent = json.loads(fake.sent("POST")[-1][3])["passwordProfile"]["password"]
    assert sent != keys.RANDOM_PASSWORD and len(sent) == 16


def test_a_session_calls_only_from_a_granted_project_and_the_console_not_at_all(svc, fake):
    load(svc)
    req = {"tenant": ALIAS, "service": "graph", "method": "GET", "path": "/v1.0/users", "project": PROJECT}
    with pytest.raises(keys.Refused) as err:
        svc._call(dict(req), 4242, caller=None)
    assert "folder of an active project" in str(err.value)
    svc._console_uid = lambda: 4243
    with pytest.raises(keys.Refused) as err:
        svc._call(dict(req), 4243)
    assert str(err.value) == graph.CONSOLE_LINE
    assert fake.calls == []


def test_lock_forgets_the_token(svc, fake):
    load(svc)
    call(svc, method="GET", path="/v1.0/users")
    assert svc.graph_tokens.values() == [fake.current]
    assert keys.request(svc.admin_path, {"op": "lock"})["ok"]
    assert svc.graph_tokens.values() == []


# --------------------------------------------------------------------------- the command line


def test_awb_cloud_call_reaches_graph_through_the_service(svc, fake, capsys):
    load(svc)
    rc = cli.main(["cloud", "call", "GET", "graph", "/v1.0/applications", "--tenant", ALIAS, "--project", PROJECT,
                   "--query", "$select=id"])
    out = capsys.readouterr()
    assert rc == 0, out.err
    assert json.loads(out.out)["value"][0]["id"] == APP_OID
    rc = cli.main(["cloud", "call", "POST", "graph", "/v1.0/applications/%s/addPassword" % APP_OID, "--tenant",
                   ALIAS, "--role", "lab", "--project", PROJECT])
    err = capsys.readouterr().err
    assert rc == 2 and "credential" in err and "RESOURCES.md" not in err
