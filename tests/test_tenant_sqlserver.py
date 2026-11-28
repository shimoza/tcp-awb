"""`awb tenant sqlserver ALIAS [--yes]` (awb/tcp/sqlserverkey.py, the owner's word of 2026-11-28): the IAM user
awb-sqlserver with programmatic access in no group, its key into the password store (role sqlserver) and the bucket
awb-sqlserver-lab with its tags, a 14-day lifecycle and a bucket policy for that user alone. A dry run changes
nothing, a second run says nothing to do, no line carries a key. IAM, OBS and the store are stand-ins; every name,
id and key here is invented."""
from __future__ import annotations

import json

import pytest

from awb import config, obs
from awb.tcp import keys, sqlserverkey
from awb.tcp.tenants import TenantError

ALIAS = "tcp-00001"
DOMAIN = "d" * 32
NEW_AK, NEW_SK = "AKSQLNEWFAKE01", "sk-sql-new-fake-secret"
TEMP = ("TMPAKFAKE01", "tmp-sk-fake", "tmp-token-fake")


class FakeStore:
    def __init__(self):
        self.data = {"awb/admin/%s/%s" % (ALIAS, k): v for k, v in
                     (("domain", "dom-fake"), ("user", "admin-fake"), ("password", "pw-" + "fake"))}

    def has(self, entry):
        return entry in self.data

    def show(self, entry):
        return self.data[entry]

    def insert(self, entry, value, replace=False):
        assert replace or entry not in self.data
        self.data[entry] = value


class FakeIam:
    endpoint = None

    def __init__(self):
        self.users, self.groups, self.creds, self.sent = {}, {}, {}, []
        self.token = ""

    def login(self, domain, user, password, domain_id, project=None):
        self.token = "MII" + "t" * 40
        return {"domain": {"id": DOMAIN, "name": "dom-fake"}, "user": {"id": "a" * 32}}

    def call(self, method, service, path, body=None, query=None, token=None, ok=(200, 201, 204), shown=None):
        self.sent.append((method, path, body))
        if path == "/v3/users" and method == "GET":
            return 200, {"users": [u for u in self.users.values() if u["name"] == (query or {}).get("name")]}
        if path == "/v3/users" and method == "POST":
            u = {"id": "u" * 32, "name": body["user"]["name"]}
            self.users[u["id"]] = u
            return 201, {"user": u}
        if path.startswith("/v3.0/OS-USER/users/"):
            self.users[path.rsplit("/", 1)[1]]["access_mode"] = body["user"]["access_mode"]
            return 200, {}
        if path.endswith("/groups") and path.startswith("/v3/users/"):
            return 200, {"groups": self.groups.get(path.split("/")[3], [])}
        if path == "/v3.0/OS-CREDENTIAL/credentials" and method == "GET":
            uid = (query or {}).get("user_id")
            return 200, {"credentials": [{"access": a} for a, u in self.creds.items() if u == uid]}
        if path == "/v3.0/OS-CREDENTIAL/credentials" and method == "POST":
            self.creds[NEW_AK] = body["credential"]["user_id"]
            return 201, {"credential": {"access": NEW_AK, "secret": NEW_SK}}
        if path == "/v3.0/OS-CREDENTIAL/securitytokens":
            return 201, {"credential": dict(zip(("access", "secret", "securitytoken"), TEMP))}
        raise AssertionError("unexpected IAM call %s %s" % (method, path))


class FakeObs:
    """One bucket: its existence and its sub-resources, answered as obs.Client._send would."""

    def __init__(self):
        self.bucket = None
        self.sent = []

    def __call__(self, keys_, region):
        assert (keys_.ak, keys_.sk, keys_.token) == TEMP
        return self

    def _send(self, method, key="", *, query="", sub="", data=None, headers=None, to=None):
        self.sent.append((method, sub, headers or {}))
        assert (headers or {}).get("x-obs-security-token") == TEMP[2]
        if method == "HEAD":
            if self.bucket is None:
                raise obs.OBSError("HTTP 404", 404)
            return 200, {}, b""
        if method == "PUT" and not sub:
            assert headers["x-obs-acl"] == "private" and b"<Location>eu-de</Location>" in data
            self.bucket = {}
            return 200, {}, b""
        if method == "PUT":
            assert headers.get("Content-MD5")
            self.bucket[sub] = data
            return 204, {}, b""
        if method == "GET":
            if sub not in (self.bucket or {}):
                raise obs.OBSError("HTTP 404", 404)
            return 200, {}, self.bucket[sub]
        raise AssertionError(method)


@pytest.fixture
def world(monkeypatch):
    monkeypatch.setattr(config, "is_work_user", lambda: False)
    unlocked = []
    return FakeStore(), FakeIam(), FakeObs(), unlocked


def go(world, yes):
    store, iam, bucket, unlocked = world
    return sqlserverkey.run(ALIAS, yes=yes, store=store, iam=iam, bucket_client=bucket,
                            unlock=lambda: unlocked.append(1) or {})


def test_a_dry_run_reads_and_changes_nothing(world):
    store, iam, bucket, unlocked = world
    lines, changed = go(world, False)
    assert not changed and not unlocked and bucket.bucket is None and not iam.users
    assert [m for m, _p, _b in iam.sent if m != "GET" and not _p.endswith("securitytokens")] == []
    text = "\n".join(lines)
    assert "dry run" in text and "user awb-sqlserver: would be created" in text
    assert "bucket awb-sqlserver-lab: would be created" in text


def test_yes_makes_the_user_the_key_and_the_bucket_and_a_second_run_does_nothing(world):
    store, iam, bucket, unlocked = world
    lines, changed = go(world, True)
    assert changed and unlocked == [1]
    user = next(iter(iam.users.values()))
    assert user["name"] == "awb-sqlserver" and user["access_mode"] == "programmatic"
    assert not [p for m, p, _b in iam.sent if "/groups/" in p and m == "PUT"]          # never put into a group
    assert store.data["awb/tenant/%s/sqlserver/ak" % ALIAS] == NEW_AK
    assert store.data["awb/tenant/%s/sqlserver/sk" % ALIAS] == NEW_SK
    pol = json.loads(bucket.bucket["policy"])
    (stmt,) = pol["Statement"]
    assert stmt["Principal"] == {"ID": ["domain/%s:user/%s" % (DOMAIN, user["id"])]}
    assert set(stmt["Action"]) >= {"PutObject", "GetObject", "DeleteObject", "ListBucket"}
    assert stmt["Resource"] == ["awb-sqlserver-lab", "awb-sqlserver-lab/*"] and stmt["Effect"] == "Allow"
    assert b"<Days>14</Days>" in bucket.bucket["lifecycle"]
    assert sqlserverkey._tags_of(bucket.bucket["tagging"]) == {"awb-project": "shared", "awb-expiry": "2099-12-31"}
    text = "\n".join(lines)
    for value in (NEW_AK, NEW_SK, TEMP[0], TEMP[1], TEMP[2], "pw-fake", iam.token):
        assert value not in text
    lines, changed = go(world, True)
    assert not changed and unlocked == [1] and "nothing to do" in "\n".join(lines)


def test_a_user_of_that_name_in_a_group_stops_it(world):
    store, iam, bucket, unlocked = world
    iam.users["u" * 32] = {"id": "u" * 32, "name": "awb-sqlserver"}
    iam.groups["u" * 32] = [{"name": "admin"}]
    with pytest.raises(TenantError, match="is in a group"):
        go(world, True)
    assert bucket.bucket is None and not store.has("awb/tenant/%s/sqlserver/ak" % ALIAS)


def test_the_work_user_is_refused(world, monkeypatch):
    monkeypatch.setattr(config, "is_work_user", lambda: True)
    with pytest.raises(TenantError, match="owner side"):
        go(world, False)


def test_the_key_store_takes_the_sqlserver_role_and_no_call_is_signed_with_it():
    held = {"%s/sqlserver/ak" % ALIAS: NEW_AK, "%s/sqlserver/sk" % ALIAS: NEW_SK, "%s/ak" % ALIAS: "AKREAD0001",
            "%s/sk" % ALIAS: "sk-read"}
    tenants = keys.collect(sorted(held), reader=lambda e: held[e])
    assert tenants[ALIAS]["roles"]["sqlserver"] == {"ak": NEW_AK, "sk": NEW_SK}
    assert "sqlserver" not in keys.ROLES
