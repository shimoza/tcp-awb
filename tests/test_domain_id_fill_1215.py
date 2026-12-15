"""Ask 2026-12-15-tcp-bqxi-12: `awb cloud call GET ... --tenant ALIAS` on a read-only tenant sent {domain_id} of the
path and of the query as it was written, so IAM answered 403 IAM.0002, Config 400 and the roles of a group 404
"Could not find domain". The client fills it with the account the tenant is known by: the registered domain of a
read-only tenant (login or key), the account IAM names for a test tenant's key. A tenant whose account is not known
is refused before anything is sent. Every login, key, token and domain id here is invented."""
from __future__ import annotations

import urllib.parse

import pytest

from awb import obs
from awb.tcp import cloud, keys
from tests.test_domain_header_iam_eps import DOMAIN_ID, KEY_ALIAS, TEST_DOMAIN, DomainGateway, running  # noqa: F401
from tests.test_keys import AK, SK, short_dir
from tests.test_readonly_tenants import ALIAS, SETTINGS, STORE, FakeIamApi, _service
from tests.test_readonly_tenants import DOMAIN_ID as LOGIN_DOMAIN_ID

GROUP = "f" * 32
ROLES = "/v3/domains/{domain_id}/groups/%s/roles" % GROUP
RULES = "/v1/resource-manager/domains/{domain_id}/policy-assignments"


def _sent(raw: str) -> tuple[str, dict]:
    path, _, query = raw.partition("?")
    return path, dict(urllib.parse.parse_qsl(query, keep_blank_values=True))


class FullIamApi(FakeIamApi):
    """The stand-in IAM of the read-only tests that also keeps every path with its query as it was sent."""

    def __init__(self):
        super().__init__()
        self.raw: list[str] = []
        fake, base = self, self.server.RequestHandlerClass

        class Handler(base):
            def _any(self, method):
                if self.path.partition("?")[0] != "/v3/auth/tokens":
                    fake.raw.append(self.path)
                return super()._any(method)

        self.server.RequestHandlerClass = Handler


@pytest.fixture
def login_svc(tmp_path):
    with FullIamApi() as iam, short_dir() as d:
        s = _service(iam.base, tmp_path / "log", tmp_path / "vault")
        s.admin_path, s.call_path = d / "admin.sock", d / "call.sock"
        s.start()
        try:
            keys.unlock(s.admin_path, sorted(STORE), reader=lambda e: STORE[e], settings=dict(SETTINGS))
            yield s, iam
        finally:
            s.stop()


def call(svc, alias, service, path, query=None):
    req = {"op": "call", "tenant": alias, "method": "GET", "service": service, "path": path}
    if query is not None:
        req["query"] = query
    return keys.request(svc.call_path, req)


def test_a_read_only_login_tenant_fills_domain_id_in_the_path_and_the_query(login_svc):
    svc, iam = login_svc
    a = call(svc, ALIAS, "iam", ROLES)
    assert a["status"] == 200, a
    b = call(svc, ALIAS, "rms", RULES, {"domain_id": "{domain_id}", "limit": "10"})
    assert b["status"] == 200, b
    first, second = (_sent(r) for r in iam.raw[-2:])
    assert first == ("/v3/domains/%s/groups/%s/roles" % (LOGIN_DOMAIN_ID, GROUP), {})
    assert second == ("/v1/resource-manager/domains/%s/policy-assignments" % LOGIN_DOMAIN_ID,
                      {"domain_id": LOGIN_DOMAIN_ID, "limit": "10"})
    assert not any("{domain_id}" in urllib.parse.unquote(r) for r in iam.raw)


def test_a_read_only_key_tenant_fills_its_registered_domain_id(running):  # noqa: F811
    svc, gw = running(DOMAIN_ID)
    call(svc, KEY_ALIAS, "iam", ROLES)
    call(svc, KEY_ALIAS, "rms", RULES, {"domain_id": "{domain_id}"})
    first, second = (_sent(p) for _, p in gw.calls[-2:])
    assert first[0] == "/v3/domains/%s/groups/%s/roles" % (DOMAIN_ID, GROUP)
    assert second == ("/v1/resource-manager/domains/%s/policy-assignments" % DOMAIN_ID, {"domain_id": DOMAIN_ID})
    # the registered domain is used: IAM is never asked for the account of a read-only key tenant
    assert not any(p.startswith("/v3/auth/domains") for _, p in gw.calls)


def test_a_test_tenant_fills_the_account_iam_names_for_its_key(running):  # noqa: F811
    svc, gw = running(TEST_DOMAIN)
    call(svc, "test-1", "rms", RULES, {"domain_id": "{domain_id}"})
    assert _sent(gw.calls[-1][1]) == ("/v1/resource-manager/domains/%s/policy-assignments" % TEST_DOMAIN,
                                      {"domain_id": TEST_DOMAIN})


class NoAccountGateway(DomainGateway):
    """IAM that names no account for the key."""

    def route(self, method, raw_path):
        if raw_path.partition("?")[0] == "/v3/auth/domains":
            return 403, {"error": {"code": "IAM.0002", "message": "forbidden"}}
        return super().route(method, raw_path)


def test_a_tenant_whose_account_is_not_known_is_refused_before_anything_is_sent(running, monkeypatch):  # noqa: F811
    monkeypatch.setattr("tests.test_domain_header_iam_eps.DomainGateway", NoAccountGateway)
    svc, gw = running(TEST_DOMAIN)
    for path, query in ((ROLES, None), (RULES, {"domain_id": "{domain_id}"})):
        a = call(svc, "test-1", "rms", path, query)
        assert a == {"ok": False, "error": keys.DOMAIN_UNKNOWN_LINE % "test-1"}
    assert all(p.startswith("/v3/auth/domains") for _, p in gw.calls)


def test_the_client_fills_a_dict_and_a_list_query_and_leaves_others_as_they_are():
    with DomainGateway(AK, SK) as gw:
        c = cloud.Client(obs.Keys(AK, SK), "eu-de", endpoint=gw.base, domain_id=DOMAIN_ID)
        c.get("rms", RULES, {"domain_id": ["{domain_id}"], "x": "plain"})
        assert _sent(gw.calls[-1][1]) == ("/v1/resource-manager/domains/%s/policy-assignments" % DOMAIN_ID,
                                          {"domain_id": DOMAIN_ID, "x": "plain"})
        c.get("rms", "/v1/x", [("domain_id", "{domain_id}")])
        assert _sent(gw.calls[-1][1]) == ("/v1/x", {"domain_id": DOMAIN_ID})
        q = {"name": "eu-de"}
        assert c.expand_query(q) is q
