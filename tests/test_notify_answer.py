"""The owner mail of the key service counts as sent only when the topic took it (2026-12-07): `_notify` returned
True for any answer of the cloud, so a refused publish (403) showed as a mail sent in `awb watch channels`. Every
key and topic here is invented; no cloud is called."""
from __future__ import annotations

import tempfile
from pathlib import Path

import pytest

from awb.tcp import cloud, keys


class _Client:
    status = 200
    calls: list = []

    def __init__(self, *a, **k):
        pass

    def request(self, method, service, path, query=None, body=None, headers=None):
        _Client.calls.append((method, service))
        return cloud.Response(_Client.status, {}, "")


@pytest.fixture
def svc(tmp_path, monkeypatch):
    d = Path(tempfile.mkdtemp(prefix="awbn", dir="/tmp"))
    s = keys.Service(d / "admin.sock", d / "call.sock", log_dir=tmp_path / "log")
    s.settings = {"notify_topic": "urn:smn:eu-de:0000:topic-1", "bucket_tenant": "test-1"}
    s._lab_keys = lambda alias: ("AK", "SK") if alias == "test-1" else None
    monkeypatch.setattr(cloud, "Client", _Client)
    _Client.calls = []
    return s


@pytest.mark.parametrize("status", [400, 403, 404, 500])
def test_a_publish_the_topic_refused_is_not_sent(svc, status):
    _Client.status = status
    assert svc._notify("awb list", "text") is False
    assert _Client.calls == [("POST", "smn")]
    assert svc._notify_why() == "the topic refused or did not answer"


def test_a_publish_the_topic_took_is_sent(svc):
    _Client.status = 200
    assert svc._notify("awb list", "text") is True
