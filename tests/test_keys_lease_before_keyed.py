"""The key service notes every lease it gives and sends no server create with the key of the tenant in its user data
while a lease of that tenant is out (awb/tcp/keys.py: lease_until). The note outlives a restart and a hand-over.
The platform is the stand-in of tests/test_keys_g1_lease_reads.py; every key and id is invented."""
from __future__ import annotations

import json
import os

import pytest

from awb import config
from awb.tcp import keys
from tests.test_keys_g1_lease_reads import CODE, NAME, PATH, SCRIPT, Platform, lease, service  # noqa: F401


def create(s, body=None):
    return s._call({"tenant": "test-1", "role": "lab", "method": "POST", "service": "ecs", "path": PATH,
                    "region": "eu-de", "body": body or {"server": {"name": NAME, "user_data_script": SCRIPT}},
                    "project": CODE}, os.getuid())


def posts(platform) -> int:
    return len([x for x in platform.sent if x[0] == "POST" and x[2] == PATH])


def test_a_keyed_create_waits_for_the_end_of_a_lease(service, monkeypatch):  # noqa: F811
    s, platform = service
    assert lease(s)["ok"]
    with pytest.raises(keys.Refused) as err:
        create(s)
    assert "a lease of test-1 is out until" in str(err.value) and posts(platform) == 0
    assert create(s, {"server": {"name": NAME}})["ok"]            # a server without the key is created as before
    real = keys.time.time
    monkeypatch.setattr(keys.time, "time", lambda: real() + 3601)
    assert create(s)["ok"] and posts(platform) == 2


def test_without_a_lease_a_keyed_create_is_sent_as_before(service):  # noqa: F811
    s, platform = service
    assert s.lease_until("test-1") is None
    assert create(s)["ok"] and posts(platform) == 1


def test_the_note_of_a_lease_outlives_a_restart_and_a_hand_over(service, home, tmp_path):  # noqa: F811
    s, platform = service
    vault = config.paths().vault
    vault.mkdir(parents=True, exist_ok=True)
    assert lease(s)["ok"]
    saved = json.loads((vault / keys.KEYED_FILE).read_text(encoding="utf-8"))
    assert list(saved[keys.LEASES_KEY]) == ["test-1"]
    again = keys.Service(tmp_path / "admin2.sock", tmp_path / "call2.sock", log_dir=tmp_path / "log")
    again.tenants, again.settings = s.tenants, s.settings
    again._registered, again._active_project = s._registered, s._active_project
    with pytest.raises(keys.Refused, match="a lease of test-1 is out until"):
        create(again)
    third = keys.Service(tmp_path / "admin3.sock", tmp_path / "call3.sock", log_dir=tmp_path / "log")
    keys._hold(third, {"tenants": s.tenants, "settings": s.settings, "keyed": {}, "leases": dict(s.leases)})
    (vault / keys.KEYED_FILE).unlink()
    assert third.lease_until("test-1") is not None
    assert posts(platform) == 0


def test_a_failed_lease_notes_nothing(service, monkeypatch):  # noqa: F811
    from awb.tcp.cloud import Response

    s, platform = service
    monkeypatch.setattr(Platform, "__call__", lambda self, c, m, sv, pth, **k: Response(403, {}, ""))
    with pytest.raises(keys.Refused):
        lease(s)
    assert s.lease_until("test-1") is None
