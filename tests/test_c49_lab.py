"""C-49 of the review of 2026-11-28: lab tests on the production path.

- tests/test_close_kept_bucket.py hands `awb close` a hand-written `kept ...` line; here the kept list comes from a
  real key service through `awb lab run status` (`labclient._kept_lines`) and `cli._kept_buckets` reads that line.
  `awb lab kept drop` (`labclient.kept_main`) runs against the same service.
- tests/test_lab_end_ecs_deleted.py gives `_gone` a DELETE record the service never writes for a server; here the
  record is the one `labadmin.creates` writes for a server create (a batch delete by POST) and the read goes to the
  server's own path.
Every name, key and id is invented.
"""
from __future__ import annotations

import json
from types import SimpleNamespace

from awb import cli, config, labclient
from awb.tcp import labadmin
from tests.test_lo_lab_obs import BUCKET, LAB, PROJECT, world  # noqa: F401 (fixture)


def _kept_run(w, monkeypatch, capsys):
    monkeypatch.chdir(w.folder)
    assert labclient.run_main(["start", "--tenant", LAB]) == 0
    status, _h, _b = labclient.call("PUT", "obs", "/" + BUCKET)
    assert status == 200
    assert labclient.run_main(["end", "--keep", BUCKET]) == 0
    capsys.readouterr()


def test_close_reads_the_kept_bucket_from_the_status_line_the_key_service_prints(world, monkeypatch, capsys,
                                                                                 tmp_path):
    """Planted: a status line in another shape than `_kept_buckets` splits (one space less, a column more) lets the
    work user close a project that keeps a bucket."""
    _kept_run(world, monkeypatch, capsys)
    assert labclient.run_main(["status"]) == 0
    assert any(x.startswith("kept  ") and BUCKET in x for x in capsys.readouterr().out.splitlines())
    work = SimpleNamespace(**{n: getattr(config, n) for n in dir(config) if not n.startswith("__")})
    work.is_work_user = lambda: True                  # cli sees the work user; the client keeps the owner's token
    monkeypatch.setattr(cli, "config", work)
    empty = SimpleNamespace(vault=tmp_path / "no-vault")   # the work user cannot read the kept list of the vault
    assert cli._kept_buckets(PROJECT, empty) == [BUCKET]
    assert capsys.readouterr().out == ""


def test_kept_drop_deletes_the_bucket_and_a_second_drop_is_refused(world, monkeypatch, capsys):
    """Planted: a drop that sends no request, or says gone for a bucket still there."""
    _kept_run(world, monkeypatch, capsys)
    assert BUCKET in world.fake.buckets
    assert labclient.kept_main(["drop", BUCKET]) == labclient.EXIT_OK
    assert "kept bucket %s deleted and gone" % BUCKET in capsys.readouterr().out
    assert BUCKET not in world.fake.buckets
    assert labclient.kept_main(["drop", BUCKET]) == labclient.EXIT_REFUSED
    assert labclient.kept_main(["list"]) == labclient.EXIT_REFUSED


def test_a_recorded_server_create_is_read_at_its_own_path_and_deleted_counts_as_gone(monkeypatch):
    """Planted: a read of the batch delete path (`/cloudservers/delete`) or a status check that never runs for the
    record the service writes."""
    (made,) = labadmin.creates("POST", "ecs", "/v1/proj-1/cloudservers", {}, 200, {"serverIds": ["srv-1"]}, "eu-de")
    record = made["delete"]
    assert record["method"] == "POST" and record["path"].endswith("/cloudservers/delete")
    asked = []

    def send(svc, signer, run_id, method, service, path, *rest):
        asked.append((method, service, path))
        return 200, {}, json.dumps({"server": {"id": "srv-1", "status": answer[0]}}).encode(), path

    answer = ["DELETED"]
    monkeypatch.setattr(labadmin, "_send", send)
    assert labadmin._gone(None, None, "run-1", record) is True
    assert asked == [("GET", "ecs", "/v1/proj-1/cloudservers/srv-1")]
    answer[0] = "ACTIVE"
    assert labadmin._gone(None, None, "run-1", record) is False
