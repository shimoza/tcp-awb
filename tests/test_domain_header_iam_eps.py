"""Ask 2026-12-10 (KB-N66Y): IAM answers 403 to GET /v3/groups and /v3/users signed with the key of an admin group
member unless the call names the account in X-Domain-Id, and EPS answers 401 EPS.0003 the same way. The key service
sends the header, signed, on every key-signed IAM and EPS call: the registered domain of a read-only key tenant, the
account it read once for a test tenant. Every key and domain id here is invented."""
from __future__ import annotations

from types import SimpleNamespace

import pytest

from awb import obs
from awb.tcp import cloud, keys
from tests.tcp_fake import FakeGateway
from tests.test_keys import AK, SK, short_dir

KEY_ALIAS = "cust-2"
DOMAIN_ID = "d" * 32
TEST_DOMAIN = "c" * 32
STORE = {"%s/ak" % KEY_ALIAS: AK, "%s/sk" % KEY_ALIAS: SK, "test-1/ak": AK, "test-1/sk": SK}
SETTINGS = {"readonly": "%s:key:%s:eu-de" % (KEY_ALIAS, DOMAIN_ID)}


class DomainGateway(FakeGateway):
    """IAM group and user reads and the EPS list that answer only a call whose signature covers X-Domain-Id of
    the right account, and the account listing of IAM."""

    def __init__(self, *a, account=DOMAIN_ID, **kw):
        super().__init__(*a, **kw)
        self.account = account

    def signed_domain(self) -> str | None:
        seen = self.headers_seen[-1]
        names = seen.get("authorization", "").partition("SignedHeaders=")[2].partition(",")[0].split(";")
        return seen.get("x-domain-id") if "x-domain-id" in names else None

    def route(self, method, raw_path):
        path = raw_path.partition("?")[0]
        if path == "/v3/auth/domains":
            return 200, {"domains": [{"id": self.account, "name": "invented-account"}]}
        if path in ("/v3/groups", "/v3/users"):
            if self.signed_domain() != self.account:
                return 403, {"error": {"code": 403, "message": "You are not authorized to perform the requested "
                                                               "action."}}
            return 200, {path.rpartition("/")[2]: []}
        if path == "/v1.0/enterprise-projects":
            if self.signed_domain() != self.account:
                return 401, {"error_code": "EPS.0003", "error_msg": "Unauthorized."}
            return 200, {"enterprise_projects": [], "total_count": 0}
        return super().route(method, raw_path)


@pytest.fixture
def running():
    def make(account):
        gw = DomainGateway(AK, SK, account=account)
        gw.__enter__()
        d = short_dir()
        path = d.__enter__()
        s = keys.Service(path / "a", path / "c", endpoint=gw.base, log_dir=path / "log",
                         paths_fn=lambda: SimpleNamespace(vault=path / "vault"))
        s._registered = lambda: {"test-1": ("eu-de",)}
        s.admin_path, s.call_path = path / "admin.sock", path / "call.sock"
        s.start()
        keys.unlock(s.admin_path, sorted(STORE), reader=lambda e: STORE[e], settings=dict(SETTINGS))
        held.append((s, d, gw))
        return s, gw

    held: list = []
    yield make
    for s, d, gw in held:
        s.stop()
        d.__exit__(None, None, None)
        gw.__exit__(None, None, None)


def call(svc, alias, service, path):
    return keys.request(svc.call_path, {"op": "call", "tenant": alias, "method": "GET", "service": service,
                                        "path": path})


def test_a_read_only_key_tenant_names_its_registered_account_on_iam_and_eps(running):
    svc, gw = running(DOMAIN_ID)
    for service, path in (("iam", "/v3/groups"), ("iam", "/v3/users"), ("eps", "/v1.0/enterprise-projects")):
        a = call(svc, KEY_ALIAS, service, path)
        assert a["ok"] and a["status"] == 200, (path, a)
        assert gw.signed_domain() == DOMAIN_ID
    # the registered domain is used: IAM is never asked for the account of a read-only key tenant
    assert not any(p.startswith("/v3/auth/domains") for _, p in gw.calls)


def test_a_test_tenant_key_reads_its_account_once_and_names_it(running):
    svc, gw = running(TEST_DOMAIN)
    assert call(svc, "test-1", "iam", "/v3/groups")["status"] == 200
    assert call(svc, "test-1", "eps", "/v1.0/enterprise-projects")["status"] == 200
    assert gw.signed_domain() == TEST_DOMAIN
    assert sum(1 for _, p in gw.calls if p.startswith("/v3/auth/domains")) == 1
    # a regional service gets no account header
    assert call(svc, "test-1", "vpc", "/v1/{project_id}/vpcs")["status"] in (200, 404)
    assert "x-domain-id" not in gw.headers_seen[-1]


def test_the_caller_still_cannot_set_the_header():
    with pytest.raises(keys.Refused, match="sets header X-Domain-Id itself"):
        keys.call_headers({"service": "iam", "headers": {"X-Domain-Id": "e" * 32}})


def test_a_client_names_a_known_account_and_never_asks_for_one_on_iam():
    with DomainGateway(AK, SK) as gw:
        known = cloud.Client(obs.Keys(AK, SK), "eu-de", endpoint=gw.base, domain_id=DOMAIN_ID)
        assert known.get("iam", "/v3/groups").status == 200
        assert known.get("eps", "/v1.0/enterprise-projects").status == 200
        plain = cloud.Client(obs.Keys(AK, SK), "eu-de", endpoint=gw.base)
        assert plain.get("iam", "/v3/groups").status == 403          # the answer the ask saw, without the header
        assert plain.get("eps", "/v1.0/enterprise-projects").status == 401
        assert not any(p.startswith("/v3/auth/domains") for _, p in gw.calls)
        # a header of the caller of the client (a lab helper) is kept as it is
        assert known.get("iam", "/v3/groups", headers={"X-Domain-Id": "e" * 32}).status == 403
