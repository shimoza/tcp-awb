"""REVIEW-SQLBACKUP-F5 (attacker review of 2026-11-28), S1 to S9: a server that carries the tenant key in its user
data (the disk reader, the SQL backup test) is guarded by the key service while it lives. A session may read the
server, delete it and attach or detach another volume (the disk reader's way); every other call that names the server
or its system disk is refused (snapshot, backup, image, reinstall, password, rescue, console output, an attach
elsewhere), and a keyed server never runs on the tenant of bucket_tenant or a customer tenant. Later answers of a run
mask the lab key in every form, user data inside an echoed request is stripped, a keyed server is never kept and a
run that holds one ends by itself. No loopback but the fake endpoint of tests/test_lr_lab_runs.py; every key, id and
name here is invented."""
from __future__ import annotations

import base64
import json
import time

import pytest

from awb.tcp import keys, labadmin
from tests.test_keys import calls_logged_here, no_waiting  # noqa: F401
from tests.test_lr_lab_runs import LAB, P_DE, PROJECT, fake, lab_call, run_op, session, svc  # noqa: F401

READER = "-".join(("1a2b3c4d", "6666", "4777", "8888", "0000000beef1"))
SYS = "-".join(("9f8e7d6c", "aaaa", "4bbb", "8ccc", "ddddeeeeffff"))            # the system disk of the keyed server
SERVER = "-".join(("2b3c4d5e", "1111", "4222", "8333", "000000000001"))        # a stopped server the disk reader reads
FOREIGN = "-".join(("3c4d5e6f", "1111", "4222", "8333", "000000000002"))       # the system volume of that stopped server
PAIR = {"ak": "AKGUARD" + "FAKEKEY01", "sk": "skguard" + "fakesecretvalue0123"}


class Reads:
    """The reads the guard makes: the server answers its system disk at bootIndex 0."""

    def __init__(self, volumes=True):
        self.volumes = volumes
        self.sent = []

    def __call__(self, region, path, query):
        self.sent.append((path, query))
        if path == "/v1/{project_id}/cloudservers/%s" % READER and self.volumes:
            return 200, {"server": {"id": READER, "os-extended-volumes:volumes_attached": [
                {"id": SYS, "bootIndex": "0"}, {"id": FOREIGN, "bootIndex": "-1"}]}}
        return 404, {}


@pytest.fixture
def guard(tmp_path):
    s = keys.Service(tmp_path / "a.sock", tmp_path / "c.sock", log_dir=tmp_path / "log")
    s.keyed = {"test-1": [{"region": "eu-de", "name": "tcp-ab2c-lab-r", "ids": [READER], "job": "", "volumes": []}]}
    s._keyed_read = True
    return s


def ask(s, method, service, path, body=None, query=None, reads=None):
    return s.keyed_refusal("test-1", method, service, path, query, body, reads or Reads())


@pytest.mark.parametrize("method,service,path,body", [
    ("GET", "ecs", "/v1/{project_id}/cloudservers/%s" % READER, None),
    ("DELETE", "ecs", "/v1/{project_id}/cloudservers/%s/detachvolume/%s" % (SERVER, FOREIGN), None),
    ("POST", "ecs", "/v1/{project_id}/cloudservers/%s/attachvolume" % READER,
     {"volumeAttachment": {"volumeId": FOREIGN, "device": "/dev/vdb"}}),
    ("DELETE", "ecs", "/v1/{project_id}/cloudservers/%s/detachvolume/%s" % (READER, FOREIGN), None),
    ("POST", "ecs", "/v1/{project_id}/cloudservers/%s/attachvolume" % SERVER,
     {"volumeAttachment": {"volumeId": FOREIGN, "device": "/dev/sda"}}),
    ("GET", "evs", "/v2/{project_id}/volumes/%s" % SYS, None),
    ("POST", "ecs", "/v1/{project_id}/cloudservers/delete",
     {"servers": [{"id": READER}], "delete_publicip": True, "delete_volume": True}),
    ("POST", "vpc", "/v1/{project_id}/security-groups", {"security_group": {"name": "x"}}),
])
def test_the_disk_reader_still_works_under_the_guard(guard, method, service, path, body):
    assert ask(guard, method, service, path, body) is None
    assert guard.keyed["test-1"][0]["volumes"] == [SYS]          # the system disk only, never the foreign volume


@pytest.mark.parametrize("method,service,path,body", [
    ("POST", "evs", "/v2/{project_id}/cloudsnapshots", {"snapshot": {"volume_id": SYS}}),
    ("POST", "evs", "/v3/{project_id}/snapshots", {"snapshot": {"volume_id": SYS}}),
    ("POST", "cbr", "/v3/{project_id}/checkpoint", {"checkpoint": {"resources": [{"id": READER}]}}),
    ("POST", "ims", "/v2/cloudimages/action", {"name": "x", "instance_id": READER}),
    ("POST", "ecs", "/v2/{project_id}/cloudservers/%s/reinstallos" % READER, {"os-reinstall": {"adminpass": "x"}}),
    ("PUT", "ecs", "/v1/{project_id}/cloudservers/%s/os-reset-password" % READER, {"reset-password": {}}),
    ("POST", "ecs", "/v2/{project_id}/servers/%s/action" % READER, {"os-getConsoleOutput": {}}),
    ("POST", "ecs", "/v2.1/{project_id}/servers/%s/action" % READER, {"rescue": {"adminPass": "x"}}),
    ("GET", "ecs", "/v2/{project_id}/servers/%s/os-server-password" % READER, None),
    ("POST", "ecs", "/v1/{project_id}/cloudservers/action", {"os-stop": {"servers": [{"id": READER}]}}),
    ("DELETE", "ecs", "/v1/{project_id}/cloudservers/%s/detachvolume/%s" % (READER, SYS), None),
    ("POST", "ecs", "/v1/{project_id}/cloudservers/%s/attachvolume" % SERVER,
     {"volumeAttachment": {"volumeId": SYS}}),
    ("POST", "evs", "/v2/{project_id}/volumes", {"volume": {"snapshot_id": "x", "source_volid": SYS}}),
])
def test_every_way_to_the_disk_of_a_keyed_server_is_refused(guard, method, service, path, body):
    assert ask(guard, method, service, path, body) is not None


def test_a_keyed_server_not_known_yet_holds_back_the_writes_that_could_reach_it(guard):
    reads = Reads(volumes=False)
    assert "not identified yet" in ask(guard, "POST", "evs", "/v2/{project_id}/cloudsnapshots",
                                       {"snapshot": {"volume_id": "anything"}}, reads=reads)
    assert ask(guard, "GET", "evs", "/v2/{project_id}/volumes", reads=reads) is None
    assert ask(guard, "POST", "ecs", "/v1/{project_id}/cloudservers", {"server": {"name": "y"}}, reads=reads) is None
    assert ask(guard, "POST", "ecs", "/v1/{project_id}/cloudservers/delete", {"servers": [{"id": READER}]},
               reads=reads) is None
    assert ask(guard, "POST", "vpc", "/v1/{project_id}/vpcs", {"vpc": {}}, reads=reads) is None


def test_a_tenant_without_a_keyed_server_is_not_guarded(guard):
    assert guard.keyed_refusal("test-2", "POST", "evs", "/v2/{project_id}/cloudsnapshots", None,
                               {"snapshot": {"volume_id": SYS}}, Reads()) is None


# --------------------------------------------------------------------------- through the lab run


def _keyed(svc):
    svc.keyed = {LAB: [{"region": "eu-de", "name": "r", "ids": [READER], "job": "", "volumes": [SYS]}]}


def test_a_lab_call_that_snapshots_the_keyed_system_disk_is_refused_before_it_is_sent(session, fake):
    svc, uid = session
    run = run_op(svc, uid, "start")["run"]
    _keyed(svc)
    n = len(fake.seen_tokens)
    out = lab_call(svc, uid, "POST", "evs", "/v2/{project_id}/cloudsnapshots", run,
                   body={"snapshot": {"volume_id": SYS, "name": "steal"}})
    assert not out["ok"] and "system disk of a server" in out["error"], out
    out = lab_call(svc, uid, "POST", "ecs", "/v2/{project_id}/servers/%s/action" % READER, run,
                   body={"os-getConsoleOutput": {}})
    assert not out["ok"] and "carries the tenant key" in out["error"], out
    assert len(fake.seen_tokens) == n                            # nothing went to the platform


def _with_key(monkeypatch):
    monkeypatch.setattr(keys, "with_user_data", lambda body, *a, **k: (body, True))


@pytest.mark.parametrize("why", ["bucket_tenant", "customer", "keep"])
def test_a_keyed_create_on_the_bucket_tenant_a_customer_tenant_or_with_keep_is_refused(session, fake, monkeypatch,
                                                                                       why):
    svc, uid = session
    run = run_op(svc, uid, "start")["run"]
    _with_key(monkeypatch)
    extra = {}
    if why == "bucket_tenant":
        svc.settings = dict(svc.settings, bucket_tenant=LAB)
    elif why == "customer":
        held = labadmin._tenant(svc, LAB, PROJECT)
        monkeypatch.setattr(labadmin, "_tenant", lambda s, alias, project=None: held)
        monkeypatch.setattr(labadmin, "_is_customer", lambda s, alias: True)
        monkeypatch.setattr(svc, "_readonly", lambda alias: {"regions": ["eu-de"]}, raising=False)
    else:
        extra["keep"] = "a stand the project keeps"
    out = lab_call(svc, uid, "POST", "ecs", "/v1/{project_id}/cloudservers", run,
                   body={"server": {"name": "r", "user_data_script": {}}}, **extra)
    assert not out["ok"], out
    assert {"bucket_tenant": "exchange buckets", "customer": "test tenant only",
            "keep": "never kept"}[why] in out["error"]


def test_the_key_path_refuses_a_keyed_create_on_the_bucket_tenant(tmp_path, monkeypatch):
    s = keys.Service(tmp_path / "a.sock", tmp_path / "c.sock", log_dir=tmp_path / "log")
    s.settings = {"bucket_tenant": "tcp-00001"}
    assert s._bucket_tenant_named("tcp-00001") and s._bucket_tenant_named("test-00001")
    assert not s._bucket_tenant_named("tcp-00002")


def test_a_later_answer_of_the_run_masks_the_lab_key_in_every_form(session, fake):
    svc, uid = session
    run = run_op(svc, uid, "start")["run"]
    svc.tenants[LAB].setdefault("roles", {})["lab"] = dict(PAIR)
    inner = base64.b64encode(b'AK = "%s"\nSK = "%s"\n' % (PAIR["ak"].encode(), PAIR["sk"].encode())).decode()
    fake.store["/v1/%s/console" % P_DE] = {"output": "AK = \"%s\"\nSK = \"%s\"" % (PAIR["ak"], PAIR["sk"]),
                                          "b64": "x" + inner}
    out = lab_call(svc, uid, "GET", "ecs", "/v1/{project_id}/console", run)
    text = json.dumps(out)
    assert out["ok"] and PAIR["ak"] not in text and PAIR["sk"] not in text, out
    for form in keys._b64_inner(PAIR["sk"].encode()):
        assert form not in text


def test_user_data_inside_an_echoed_request_text_is_stripped():
    echoed = {"traces": [{"request": json.dumps({"server": {"name": "r", "user_data": "IyEvYmluL3NoCmVjaG8="}})}]}
    out = keys.without_user_data(echoed)
    assert "IyEvYmluL3NoCmVjaG8=" not in json.dumps(out)
    assert json.loads(out["traces"][0]["request"]) == {"server": {"name": "r"}}
    assert keys.without_user_data({"note": "{not json, user"}) == {"note": "{not json, user"}


def test_a_key_value_of_another_shape_is_never_filled_into_either_script():
    """Replaces test_a_key_value_of_another_shape_is_never_filled: the sqlbackup script now takes the bucket
    awb-sqlserver-lab and the sqlserver key; both scripts refuse a key value with a quote, a backslash or a line
    break (S7 of REVIEW-SQLBACKUP-F5)."""
    sql = {"name": "sqlbackup", "params": {"bucket": "awb-sqlserver-lab", "region": "eu-de", "key": "tcp-ab2c/a.bak",
                                           "size_mb": "10"}}
    reader = {"name": "diskreader", "params": {"bucket": "tcp-ab2c-lab-20261128-abcd", "region": "eu-de",
                                               "volume": SYS, "files": ""}}
    for bad in ('AKQUOTE"x', "AK\\back12", "AKLINE12\nx"):
        odd = {"ak": bad, "sk": PAIR["sk"]}
        for spec, roles in ((sql, {"sqlserver": odd}), (reader, {})):
            body = {"server": {"name": "r", "user_data_script": json.loads(json.dumps(spec))}}
            with pytest.raises(keys.Refused, match="plain form"):
                keys.with_user_data(body, "POST", "ecs", "/v1/{project_id}/cloudservers", odd, project="tcp-ab2c",
                                    region="eu-de", fill_pairs=roles)


def test_a_run_that_holds_a_keyed_server_ends_by_itself_after_the_budget(session, fake, monkeypatch):
    svc, uid = session
    run = run_op(svc, uid, "start")["run"]
    lab_call(svc, uid, "POST", "vpc", "/v1/{project_id}/vpcs", run, body={"vpc": {"name": "kv"}})
    p = svc.paths_fn()
    rec = next(r for r in labadmin.load_runs(p) if r["id"] == run)
    rec["created"][0]["keyed"] = True
    labadmin.save(p, rec)
    assert labadmin.end_stale_keyed(svc) == []                     # still inside the budget
    assert labadmin.end_stale_keyed(svc, now=time.time() + labadmin.KEYED_RUN_SECONDS + 60) == [run]
    rec = next(r for r in labadmin.load_runs(p) if r["id"] == run)
    assert rec["state"] == "ended" and rec["created"][0]["state"] == "removed" and "key service" in rec["ended_by"]
