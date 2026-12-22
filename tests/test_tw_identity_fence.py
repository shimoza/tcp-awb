"""The key service signs no write to the identity service, under any of its names and on any of its paths, and a
customer tenant in write mode takes a write only on a listed service (awb/tcp/keys.py: identity_write,
tenant_write_services). Every alias and key is invented (tests/test_tw_tenant_write.py)."""
from __future__ import annotations

import pytest

from awb.tcp import keys, xchg
from tests.test_tw_tenant_write import (PROJECT, READONLY, WRITE_AK, WRITE_LINE, call, world)  # noqa: F401


@pytest.mark.parametrize("service", ["iam", "iam-pub", "iam-x", "iamx", "sts", "sts-eu"])
def test_no_write_reaches_an_identity_service_under_any_name(world, service):  # noqa: F811
    a = call(world, "POST", "/v3/users", service=service, body={"user": {}})
    assert not a["ok"] and "does not write to iam" in a["error"]
    assert world.api.calls == []


@pytest.mark.parametrize("path", ["/v3/users", "/v3/groups/abc", "/v3/auth/tokens", "/v3.0/OS-CREDENTIAL/credentials",
                                  "/v3.0/OS-AGENCY/agencies", "/v3-ext/auth/assumerole", "/v3/OS-FEDERATION/x",
                                  "/V3/Users", "/v3/%75sers", "/v5/users"])
def test_no_write_reaches_an_identity_path_under_another_service_name(world, path):  # noqa: F811
    a = call(world, "POST", path, service="ecs", body={})
    assert not a["ok"]
    assert world.api.calls == []


def test_a_listed_service_still_writes_and_every_service_still_reads(world):  # noqa: F811
    for service in ("ecs", "evs", "ims", "vpc"):                 # the services written on such a tenant today
        a = call(world, "POST", "/v1/{project_id}/things", service=service, body={})
        assert a["ok"] and a["status"] == 201, a
    assert call(world, "PUT", "/a-bucket/x", service="obs")["ok"]
    assert call(world, "GET", "/v3/users", service="iam")["ok"]
    assert call(world, "GET", "/v1/{project_id}/x", service="modelarts")["ok"]
    assert {x["ak"] for x in world.api.calls} == {WRITE_AK}


def test_a_service_outside_the_list_takes_no_write_until_the_owner_names_it(world):  # noqa: F811
    a = call(world, "POST", "/v1/{project_id}/x", service="modelarts", body={})
    assert a == {"ok": False, "error": keys.TENANT_WRITE_SERVICE_LINE % "modelarts"}
    assert world.api.calls == []
    svc = world.service("b", {"readonly": READONLY, "tenant_write": WRITE_LINE,
                              "tenant_write_services": "modelarts, vpc"})
    assert call(world, "POST", "/v1/{project_id}/x", service="modelarts", body={}, svc=svc)["ok"]
    b = call(world, "POST", "/v1/{project_id}/x", service="ecs", body={}, svc=svc)
    assert b == {"ok": False, "error": keys.TENANT_WRITE_SERVICE_LINE % "ecs"}


def test_the_default_list_holds_what_is_written_today_and_no_identity_service():
    names = keys.tenant_write_services({})
    assert {"ecs", "evs", "ims", "obs", "vpc"} <= names
    assert not [n for n in names if keys.identity_write(n, "")]
    assert keys.tenant_write_services({"tenant_write_services": "iam, sts, iam-pub, ecs"}) == {"ecs"}


@pytest.mark.parametrize("value, ok", [("ecs, vpc", True), ("sfs-turbo", True), ("", True), ("iam", False),
                                       ("ecs, iam-pub", False), ("sts", False), ("ECS", False)])
def test_keys_conf_refuses_an_identity_service_in_the_line(tmp_path, monkeypatch, value, ok):
    conf = tmp_path / "keys.conf"
    conf.write_text("tenant_write_services = %s\n" % value, encoding="utf-8")
    monkeypatch.setenv("AWB_KEYS_CONF", str(conf))
    if ok:
        assert xchg.read_settings().get("tenant_write_services") == value
    else:
        with pytest.raises(xchg.XchgError):
            xchg.read_settings()
