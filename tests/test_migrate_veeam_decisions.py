"""D1 to D3 of the migrate-veeam design, the owner's word of 2026-11-30 (tcp-bytg 2026-11-30-9).

D1: the kit bucket of a customer tenant (awb tenant kit, owner side): `awb lab obs put|get --kit` reaches its kit/ and
reports/ without a lab run, nothing deletes them, a run reaches the bucket with GET and HEAD only.
D2: an egress rule of migr-helper-sg beyond the platform addresses needs the owner's words in the call, has a window
of at most 60 minutes and the key service deletes it when the window is over.
D3: a run on a customer tenant keeps only a target server migr-vm-* from a public image, with no user data, in
migr-target-sg alone, and the volumes named after it.
Every name here is invented (tests/fixtures.py).
"""
from __future__ import annotations

import json
import os
import time
from types import SimpleNamespace

import pytest

from awb import config, labruns
from awb.tcp import kitbucket, labadmin, labobs, owner, ownerextra
from awb.status_shape import StatusError, validate_migration
from tests import fixtures
from tests.test_tw_tenant_write import LOGGED, PROJECT, a_file, job_record, lab, start_run, world  # noqa: F401

KIT = "migr-kit-ab12"
RUN_KIT = "kit-%s" % LOGGED


@pytest.fixture
def vault(tmp_path, monkeypatch):
    monkeypatch.setattr(config, "is_work_user", lambda: False)
    return SimpleNamespace(vault=tmp_path / "vault", projects_root=tmp_path / "projects")


# --------------------------------------------------------------------------- D1: the kit bucket


def test_the_owner_registers_one_kit_bucket_per_customer_tenant(vault):
    assert kitbucket.register(vault, "cust-1", KIT) is True
    assert kitbucket.register(vault, "cust-1", KIT) is False
    assert kitbucket.register(vault, "cust-1", fixtures.BUCKET_TOKEN) is True
    assert kitbucket.kit_of(vault, "cust-1") == fixtures.BUCKET_TOKEN
    assert kitbucket.list_lines(vault)[0].startswith("cust-1 %s" % fixtures.BUCKET_TOKEN)
    assert oct(os.stat(kitbucket.path(vault)).st_mode & 0o777) == "0o600"
    assert kitbucket.remove(vault, "cust-1") is True and kitbucket.list_lines(vault) == ["no kit bucket"]


def test_a_test_tenant_a_bad_bucket_and_the_work_user_are_refused(vault, monkeypatch):
    with pytest.raises(kitbucket.KitError, match="test tenant"):
        kitbucket.register(vault, "tcp-10491", KIT)
    with pytest.raises(kitbucket.KitError, match="bucket"):
        kitbucket.register(vault, "cust-1", "Bad_Bucket")
    monkeypatch.setattr(config, "is_work_user", lambda: True)
    with pytest.raises(kitbucket.KitError, match="owner"):
        kitbucket.register(vault, "cust-1", KIT)


def test_a_broken_kit_file_registers_nothing(vault):
    vault.vault.mkdir(parents=True)
    kitbucket.path(vault).write_text('[{"tenant": "cust-1"}]', encoding="utf-8")
    assert kitbucket.kit_of(vault, "cust-1") is None
    with pytest.raises(kitbucket.KitError, match="broken"):
        kitbucket.register(vault, "cust-1", KIT)


def test_a_token_matches_the_real_name_through_the_mask(vault):
    kitbucket.register(vault, "cust-1", fixtures.BUCKET_TOKEN)
    mask = lambda text: text.replace(fixtures.BUCKET_FORM, fixtures.BUCKET_TOKEN)  # noqa: E731
    assert kitbucket.is_kit(vault, "cust-1", fixtures.BUCKET_FORM, mask=mask)
    assert not kitbucket.is_kit(vault, "cust-1", "other-bucket", mask=mask)
    assert kitbucket.key_ok("kit/extract") and kitbucket.key_ok("reports/app-01/phase1.json")
    assert not kitbucket.key_ok("images/x") and not kitbucket.key_ok("kit/")


def kit_obs(w, action, file, *, key="kit/extract", bucket=KIT, run=RUN_KIT, tenant=LOGGED):
    fds = [os.open(file, os.O_RDONLY if action == "put" else os.O_RDWR),
           os.open(w.folder / "notes" / "lab-runs" / ("%s.log" % run), os.O_WRONLY | os.O_APPEND | os.O_CREAT, 0o600)]
    try:
        return w.svc._call_socket({"op": "lab_obs", "action": action, "tenant": tenant, "project": PROJECT,
                                   "run": run, "bucket": bucket, "key": key}, os.getuid() + 1, caller=PROJECT,
                                  fds=fds)
    finally:
        for fd in fds:
            os.close(fd)


def wait_job(w, job):
    live = w.svc.obs_jobs.live.get(job)
    if live is not None:
        live.thread.join(30)
    return job_record(w, job)


def test_a_kit_put_needs_no_run_and_outlives_the_next_run(world):
    w = world
    kitbucket.register(w.p, LOGGED, KIT)
    w.fake.buckets[KIT] = {"objects": {}, "uploads": {}}
    a = kit_obs(w, "put", a_file(w))
    assert a["ok"] and a["run"] == RUN_KIT, a
    job = wait_job(w, a["job"])
    assert job["state"] == "done" and job["kit"] is True, job
    assert "kit/extract" in w.fake.buckets[KIT]["objects"]
    run = start_run(w)
    end = lab(w, "lab_run", action="end")
    assert end["ok"] and end["removed"] == [], end
    assert "kit/extract" in w.fake.buckets[KIT]["objects"]
    assert not any(c for r in labruns.load_runs(w.p) if r["id"] == run for c in r.get("created", []))


def test_a_kit_transfer_is_refused_with_its_reason(world):
    w = world
    kitbucket.register(w.p, LOGGED, KIT)
    w.fake.buckets[KIT] = {"objects": {}, "uploads": {}}
    f = a_file(w)
    assert "kit/ or reports/" in kit_obs(w, "put", f, key="images/disk.vhdx")["error"]
    assert "holds no kit bucket" in kit_obs(w, "put", f, bucket="migr-other-1")["error"]
    assert "names its tenant" in kit_obs(w, "put", f, run="kit-cust-9")["error"]
    run = start_run(w)
    refused = kit_obs(w, "put", f, run=run)
    assert "is the kit bucket of" in refused["error"] and "--kit" in refused["error"]


def test_a_run_reaches_the_kit_bucket_with_get_and_head_only(world):
    w = world
    kitbucket.register(w.p, LOGGED, KIT)
    w.fake.buckets[KIT] = {"objects": {"kit/extract": {"data": b"x", "meta": {}, "etag": '"e"'}}, "uploads": {}}
    run = start_run(w)
    assert lab(w, "lab_call", run=run, method="GET", service="obs", path="/%s/kit/extract" % KIT)["ok"]
    for method, path, query in (("DELETE", "/%s/kit/extract" % KIT, {}), ("PUT", "/%s/kit/extract" % KIT, {}),
                                ("PUT", "/" + KIT, {"policy": ""}), ("DELETE", "/" + KIT, {})):
        a = lab(w, "lab_call", run=run, method=method, service="obs", path=path, body="x", query=query)
        assert not a["ok"] and "is the kit bucket of" in a["error"], (method, path, a)
    assert "kit/extract" in w.fake.buckets[KIT]["objects"]


# --------------------------------------------------------------------------- D2: the egress of the helper


def test_only_an_egress_rule_beyond_the_platform_addresses_needs_the_word():
    rule = {"direction": "egress", "remote_ip_prefix": "0.0.0.0/0"}
    assert labadmin.egress_needs_word(rule)
    assert labadmin.egress_needs_word({"direction": "egress", "remote_group_id": "g"})
    assert not labadmin.egress_needs_word({"direction": "egress", "remote_ip_prefix": "100.125.0.0/16"})
    assert not labadmin.egress_needs_word({"direction": "ingress", "remote_ip_prefix": "0.0.0.0/0"})
    body = {"security_group_rule": rule}
    assert labadmin._rule_create("POST", "vpc", "/v1/p/security-group-rules", body) == rule
    assert labadmin._rule_create("POST", "vpc", "/v3/p/vpc/security-group-rules", body) == rule
    assert labadmin._rule_create("DELETE", "vpc", "/v1/p/security-group-rules/r", body) is None


def test_the_key_service_closes_an_egress_window_that_is_over(tmp_path, monkeypatch):
    p = SimpleNamespace(vault=tmp_path / "vault", projects_root=tmp_path / "projects")
    rid = "r-1"
    run = {"id": "run-20261130-100000-ab12", "project": PROJECT, "tenant": LOGGED, "state": "open",
           "started": "2026-11-30T10:00:00Z", "started_ts": 1.0, "calls": 1,
           "created": [{"n": 1, "label": "vpc security-group-rules", "name": rid, "state": "live", "egress": True,
                        "egress_until": 100.0, "owner_word": "a package",
                        "delete": {"method": "DELETE", "service": "vpc", "region": "eu-de",
                                   "path": "/v1/p/security-group-rules/%s" % rid}},
                       {"n": 2, "label": "vpc security-group-rules", "name": "r-2", "state": "live", "egress": True,
                        "egress_until": 10 ** 12, "delete": {"method": "DELETE", "service": "vpc", "region": "eu-de",
                                                             "path": "/v1/p/security-group-rules/r-2"}}]}
    labruns.save(p, run)
    sent, logged = [], []
    svc = SimpleNamespace(paths_fn=lambda: p, lab=SimpleNamespace(lock=__import__("threading").Lock()),
                          _log=lambda *a: logged.append(a))
    monkeypatch.setattr(labadmin, "_tenant", lambda s, a, pr=None: ({}, {"ak": "x"}))
    monkeypatch.setattr(labadmin, "auth", lambda *a: None)
    monkeypatch.setattr(labadmin, "_send", lambda s, signer, rid_, m, srv, path, *a, **k: (
        sent.append((m, path)) or (204, {}, b"", path)))
    assert labadmin.close_expired_egress(svc, now=200.0) == [rid]
    assert sent == [("DELETE", "/v1/p/security-group-rules/%s" % rid)]
    states = {c["n"]: c["state"] for c in labruns.load_runs(p)[0]["created"]}
    assert states == {1: "removed", 2: "live"}
    assert "egress window closed" in logged[0][6]


# --------------------------------------------------------------------------- D3: the target kept


SG = "sg-target-1"
IMG = "img-win-1"


def target_read(group="migr-target-sg", visibility="public"):
    def read(service, path):
        if path.endswith("/security-groups/%s" % SG):
            return 200, {"security_group": {"name": group}}
        if path == "/v2/images/%s" % IMG:
            return 200, {"visibility": visibility}
        return 404, {}
    return read


def server(**change):
    body = {"name": "migr-vm-app-01", "imageRef": IMG, "flavorRef": "s3.xlarge.2", "security_groups": [{"id": SG}],
            "adminPass": "{{random:password}}"}
    body.update(change)
    return {"server": {k: v for k, v in body.items() if v is not None}}


CREATE = ("POST", "ecs", "/v1/{project_id}/cloudservers")


def test_a_target_server_may_be_kept_and_everything_else_is_refused():
    assert labadmin.target_refusal(*CREATE, server(), {}, target_read()) is None
    assert "migr-vm-" in labadmin.target_refusal(*CREATE, server(name="migr-helper-app-01"), {}, target_read())
    assert "user_data_text" in labadmin.target_refusal(*CREATE, server(user_data_text="x"), {}, target_read())
    assert "publicip" in labadmin.target_refusal(*CREATE, server(publicip={"x": 1}), {}, target_read())
    assert "migr-target-sg" in labadmin.target_refusal(*CREATE, server(), {}, target_read(group="migr-helper-sg"))
    assert "migr-target-sg" in labadmin.target_refusal(*CREATE, server(security_groups=[{"id": SG}, {"id": "b"}]),
                                                       {}, target_read())
    assert "public image" in labadmin.target_refusal(*CREATE, server(), {}, target_read(visibility="private"))
    assert "only a target server" in labadmin.target_refusal("POST", "vpc", "/v1/p/vpcs", {"vpc": {}}, {},
                                                             target_read())


def test_a_volume_is_kept_only_when_named_after_the_target_of_the_run():
    run = {"created": [{"target": True, "target_name": "migr-vm-app-01", "state": "kept"}]}
    vol = ("POST", "evs", "/v2/{project_id}/volumes")
    assert labadmin.target_refusal(*vol, {"volume": {"name": "migr-vm-app-01-data-1"}}, run, target_read()) is None
    assert "named after" in labadmin.target_refusal(*vol, {"volume": {"name": "migr-helper-app-01-data"}}, run,
                                                    target_read())
    assert "named after" in labadmin.target_refusal(*vol, {"volume": {"name": "migr-vm-app-01-data-1"}},
                                                    {"created": []}, target_read())
    assert "empty volume" in labadmin.target_refusal(*vol, {"volume": {"name": "migr-vm-app-01-x",
                                                                       "snapshot_id": "s"}}, run, target_read())


def test_keep_on_a_customer_tenant_holds_only_for_a_recorded_target(monkeypatch):
    monkeypatch.setattr(labadmin, "_is_customer", lambda svc, alias: True)
    labadmin._keep_check(None, PROJECT, LOGGED, [], None, True)
    with pytest.raises(Exception, match="recorded as such"):
        labadmin._keep_check(None, PROJECT, LOGGED, [], None, False)
    with pytest.raises(Exception, match="keep works on the lab tenants"):
        labadmin._keep_check(None, PROJECT, LOGGED, [], None)


# --------------------------------------------------------------------------- the console


def test_the_owner_status_lists_kit_buckets_and_kept_targets(vault):
    kitbucket.register(vault, "cust-1", fixtures.BUCKET_TOKEN)
    labruns.save(vault, {"id": "run-20261130-100000-ab12", "project": PROJECT, "tenant": "cust-1", "state": "ended",
                         "started": "2026-11-30T10:00:00Z", "created": [
                             {"n": 1, "label": "ecs cloudservers", "name": "i-1", "state": "kept", "target": True,
                              "target_name": "migr-vm-app-01", "kept_at": "2026-11-30T11:00:00Z"},
                             {"n": 2, "label": "evs volumes", "name": "migr-vm-app-01-data-1", "state": "kept",
                              "target": True, "kept_at": "2026-11-30T11:01:00Z"},
                             {"n": 3, "label": "ecs cloudservers", "name": "i-2", "state": "removed"}]})
    m = ownerextra.migration(vault)
    validate_migration({"migration": m})
    assert m["kit"] == [{"tenant": "cust-1", "bucket": fixtures.BUCKET_TOKEN, "day": m["kit"][0]["day"]}]
    assert [(t["kind"], t["name"]) for t in m["targets"]] == [("server", "migr-vm-app-01"),
                                                             ("volume", "migr-vm-app-01")]
    assert owner.migration(vault) == m
    with pytest.raises(StatusError):
        validate_migration({"migration": dict(m, kit=[{"tenant": "cust-1", "bucket": "Bad Name", "day": "x"}])})


def test_the_api_contract_and_the_page_carry_the_migration_field():
    from pathlib import Path

    from awb.tcp.web import contract, owner_actions

    doc = contract.build()
    state = doc["components"]["schemas"]["OwnerState"]
    assert "migration" in state["properties"] and "migration" not in state["required"]
    assert "OwnerMigration" in doc["components"]["schemas"] and contract.check(doc) == []
    assert (Path(contract.__file__).resolve().parents[3] / "docs" / "api" / "openapi.yaml").read_text(
        encoding="utf-8") == contract.to_yaml(doc)
    page = (Path(owner_actions.__file__).parent / "owner.html").read_text(encoding="utf-8")
    assert "kit bucket" in page and "kept target" in page
    status = {"written": "2026-11-30T10:00:00Z", "vault": {}, "keys": {}, "deployed": {}, "page": {}}
    code, state = owner_actions.answer("/api/owner/state", status, time.time())
    assert code == 200 and state["migration"] == {"readable": True, "kit": [], "targets": []}
