"""awb/obs.py create_bucket and set_tags against a stand-in that behaves like the object storage on 2026-12-05: a
tagging PUT without Content-MD5 answers 400 InvalidRequest, a wrong Content-MD5 400 InvalidDigest, a create of a
bucket that exists 409. Every request carries a checked V2 signature."""
from __future__ import annotations

import base64
import hashlib
import threading
import urllib.parse
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import pytest

from awb import obs
from tests.obs_fake import error_xml, signed_v2

AK, SK = "AKFAKE", "sk-fake-secret"
BUCKET = "tcp-q7m4-lab-1"


class BucketFake:
    def __init__(self):
        self.buckets: dict[str, dict] = {}
        self.seen: list[dict] = []
        fake = self

        class H(BaseHTTPRequestHandler):
            def log_message(self, *a):
                pass

            def _answer(self, status, body=b""):
                self.send_response(status)
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                if body and self.command != "HEAD":
                    self.wfile.write(body)

            def _route(self, method):
                length = int(self.headers.get("Content-Length") or 0)
                body = self.rfile.read(length) if length else b""
                parts = urllib.parse.urlsplit(self.path)
                query = urllib.parse.parse_qs(parts.query, keep_blank_values=True)
                fake.seen.append({"method": method, "path": parts.path, "query": dict(query),
                                  "md5": self.headers.get("Content-MD5"), "body": body,
                                  "acl": self.headers.get("x-obs-acl")})
                if not signed_v2(self, method, AK, SK):
                    return self._answer(403, error_xml("SignatureDoesNotMatch", "bad signature"))
                name = parts.path.strip("/").partition("/")[0]
                if method == "PUT" and "tagging" in query:
                    if not self.headers.get("Content-MD5"):
                        return self._answer(400, error_xml("InvalidRequest", "Content-MD5 is required"))
                    want = base64.b64encode(hashlib.md5(body).digest()).decode()
                    if self.headers["Content-MD5"] != want:
                        return self._answer(400, error_xml("InvalidDigest", "digest"))
                    if name not in fake.buckets:
                        return self._answer(404, error_xml("NoSuchBucket", "none"))
                    fake.buckets[name]["tagging"] = body
                    return self._answer(204)
                if method == "PUT":
                    if name in fake.buckets:
                        return self._answer(409, error_xml("BucketAlreadyOwnedByYou", "exists"))
                    fake.buckets[name] = {"create": body}
                    return self._answer(200)
                if method == "GET" and "tagging" in query:
                    tagging = fake.buckets.get(name, {}).get("tagging")
                    if tagging is None:
                        return self._answer(404, error_xml("NoSuchTagSet", "none"))
                    return self._answer(200, tagging)
                return self._answer(405)

            def do_PUT(self):
                self._route("PUT")

            def do_GET(self):
                self._route("GET")

        self.server = ThreadingHTTPServer(("127.0.0.1", 0), H)
        self.server.socket.settimeout(1.0)
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)

    def __enter__(self):
        self.thread.start()
        return self

    def __exit__(self, *exc):
        self.server.shutdown()
        self.server.server_close()

    def client(self, bucket=BUCKET):
        return obs.Client(bucket, obs.Keys(AK, SK), "eu-de",
                          endpoint="http://127.0.0.1:%d" % self.server.server_address[1], timeout=5)


@pytest.fixture
def fake():
    with BucketFake() as f:
        yield f


def test_set_tags_sends_content_md5_of_its_body(fake):
    c = fake.client()
    assert c.create_bucket("eu-de") == 200
    assert c.set_tags({"awb-project": "tcp-q7m4", "purpose": "lab & test"}) == 204
    put = [s for s in fake.seen if s["method"] == "PUT" and "tagging" in s["query"]][-1]
    assert put["md5"] == base64.b64encode(hashlib.md5(put["body"]).digest()).decode()
    assert b"<Key>awb-project</Key><Value>tcp-q7m4</Value>" in put["body"]
    assert b"lab &amp; test" in put["body"]
    assert c.tags() == {"awb-project": "tcp-q7m4", "purpose": "lab & test"}


def test_tagging_without_md5_is_what_the_live_store_refuses(fake):
    """The stand-in refuses as the store did on 2026-12-05, so the test above proves the header and not luck."""
    c = fake.client()
    c.create_bucket()
    body = obs.tagging_xml({"awb-project": "tcp-q7m4"})
    with pytest.raises(obs.OBSError) as err:
        c._send("PUT", "", sub="tagging", data=body, headers={"Content-Type": "application/xml"})
    assert err.value.status == 400 and err.value.code == "InvalidRequest"


def test_create_bucket_names_region_and_private_acl(fake):
    c = fake.client()
    assert c.create_bucket("eu-nl") == 200
    put = fake.seen[-1]
    assert put["acl"] == "private" and b"<Location>eu-nl</Location>" in put["body"]
    assert put["md5"] == base64.b64encode(hashlib.md5(put["body"]).digest()).decode()


def test_a_refused_create_or_tagging_raises_never_returns(fake):
    c = fake.client()
    c.create_bucket()
    with pytest.raises(obs.OBSError) as err:
        c.create_bucket()
    assert err.value.status == 409
    with pytest.raises(obs.OBSError) as err:
        fake.client("tcp-q7m4-lab-2").set_tags({"awb-project": "tcp-q7m4"})
    assert err.value.status == 404


def test_tags_refused_before_any_call(fake):
    c = fake.client()
    for bad in ({}, {"k%d" % i: "v" for i in range(11)}, {"": "v"}, {"k": "v" * 44}, {"k" * 37: "v"}):
        with pytest.raises(obs.OBSError):
            c.set_tags(bad)
    with pytest.raises(obs.OBSError):
        c.create_bucket("not a region")
    with pytest.raises(obs.OBSError):
        fake.client("").set_tags({"k": "v"})
    assert fake.seen == []


def test_no_tags_reads_as_empty(fake):
    c = fake.client()
    c.create_bucket()
    assert c.tags() == {}


# -- the key service's OBS path (awb/tcp/cloud.py, the op call) and the lab run's (awb/tcp/labadmin.py)

TAGGING = {"Tagging": {"TagSet": {"Tag": [{"Key": "awb-project", "Value": "tcp-q7m4"},
                                          {"Key": "awb-expiry", "Value": "2026-12-31"}]}}}


def _cloud(fake):
    from awb.tcp import cloud

    return cloud.Client(obs.Keys(AK, SK), "eu-de", endpoint="http://127.0.0.1:%d" % fake.server.server_address[1],
                        timeout=5)


def test_a_tagging_call_through_the_key_service_goes_as_xml_with_md5(fake):
    c = _cloud(fake)
    assert c.request("PUT", "obs", "/" + BUCKET, body={"CreateBucketConfiguration": {"Location": "eu-de"}}
                     ).status == 200
    r = c.request("PUT", "obs", "/" + BUCKET, query={"tagging": ""}, body=TAGGING)
    assert r.status == 204, r.text
    put = fake.seen[-1]
    assert put["body"].startswith(b"<Tagging><TagSet><Tag><Key>awb-project</Key>")
    assert put["md5"] == obs.content_md5(put["body"])
    assert fake.client().tags() == {"awb-project": "tcp-q7m4", "awb-expiry": "2026-12-31"}


def test_request_body_keeps_a_policy_json_and_refuses_a_bad_element():
    data, kind = obs.request_body({"Statement": [{"Effect": "Deny"}]})
    assert kind == "application/json" and data.startswith(b'{"Statement"')
    data, kind = obs.request_body({"LifecycleConfiguration": {"Rule": [{"ID": "a", "Expiration": {"Days": 3}}]}})
    assert kind == "application/xml"
    assert data == b"<LifecycleConfiguration><Rule><ID>a</ID><Expiration><Days>3</Days></Expiration></Rule>" \
                   b"</LifecycleConfiguration>"
    with pytest.raises(obs.OBSError):
        obs.request_body({"Tagging": {"tag set": "x"}})
    assert obs.request_body(None) is None


def test_the_lab_run_sends_an_obs_body_as_xml_with_md5(monkeypatch):
    from types import SimpleNamespace

    from awb.tcp import labadmin

    sent = []

    def http(method, url, headers, data, **kw):
        sent.append((method, url, dict(headers), data))
        return 204, {}, b""

    monkeypatch.setattr(labadmin, "_http", http)

    class Auth:
        region = "eu-de"
        pair = None

        def credential(self):
            return AK, SK, ""

    labadmin._send(SimpleNamespace(endpoint="http://obs.invalid"), Auth(), "run-1", "PUT", "obs", "/" + BUCKET,
                   {"tagging": ""}, TAGGING, {}, None, None, None)
    method, url, headers, data = sent[-1]
    assert "/%s/?tagging" % BUCKET in url
    assert headers["Content-Type"] == "application/xml"
    assert headers["Content-MD5"] == obs.content_md5(data)
    assert data.startswith(b"<Tagging>")
