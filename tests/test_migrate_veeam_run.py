"""awb lab migrate-veeam run (tcp-bytg 2026-11-30-9): steps 1 to 14 of one VM in one lab run, against a fake lab.

The fake answers the calls the run makes (ECS, EVS, IMS, VPC rules, the reports of the kit bucket) and moves the
helper through its phases when the triggers arrive. Every value here is invented.
"""
from __future__ import annotations

import json

import pytest

from awb.tcp import keys, migrateveeam as mv
from tests import fixtures
from tests.test_migrate_veeam import GOOD, reader

SCRIPT = ("#!/bin/sh\n# helper of ${vm}: kit ${kit}, backup ${bucket}/${prefix} in ${region}\n"
          "AK={{secret:obs-ak}}\nSK={{secret:obs-sk}}\nPW=${password}\n")
REPORT = {"windows": "Server 2019", "language": "de-DE", "boot": "bios", "virtio": False, "format": "vhdx",
          "system_gb": 80, "data_disks_gb": [20], "domain": "corp.invalid"}


class FakeLab:
    def __init__(self, *, boot_image="bios", phase1="ok", egress_ok=True):
        self.calls: list[tuple] = []
        self.started = self.ended = 0
        self.puts: list[str] = []
        self.servers: dict[str, dict] = {}
        self.volumes: dict[str, str] = {}
        self.objects: dict[str, object] = {}
        self.boot_image, self.phase1, self.egress_ok = boot_image, phase1, egress_ok
        self.n = 0

    def start(self, note):
        self.started += 1

    def end(self):
        self.ended += 1
        return 0

    def put_text(self, kit, key, text):
        self.puts.append(key)
        vm = key.split("/")[1]
        if key.endswith("go/phase1.txt"):
            if self.phase1 == "ok":
                self.objects["reports/%s/phase1.json" % vm] = REPORT
            elif self.phase1 == "failed":
                self.objects["reports/%s/phase1.failed" % vm] = "x"
        if key.endswith("go/phase2.txt"):
            self.objects["reports/%s/phase2.json" % vm] = {"ok": True}

    def _id(self, kind):
        self.n += 1
        return "%s-%04d" % (kind, self.n)

    def call(self, method, service, path, body=None, params=None, **extra):
        self.calls.append((method, service, path, body, extra))
        if service == "ecs" and path.endswith("/cloudservers") and method == "POST":
            sid = self._id("srv")
            name = body["server"]["name"]
            sysvol = self._id("vol")
            self.volumes[sysvol] = "in-use"
            self.servers[sid] = {"name": name, "status": "ACTIVE",
                                 "os-extended-volumes:volumes_attached": [{"id": sysvol, "bootIndex": "0"}]}
            if name.startswith("migr-helper"):
                self.objects["reports/%s/boot.json" % name[len("migr-helper-"):]] = {"booted": True}
            return 200, {"job_id": "j", "serverIds": [sid]}
        if service == "ecs" and "/cloudservers/" in path and method == "GET":
            return 200, {"server": self.servers[path.rsplit("/", 1)[1]]}
        if service == "ecs" and path.endswith("/cloudservers/action"):
            sid = (body.get("os-stop") or body.get("os-start"))["servers"][0]["id"]
            self.servers[sid]["status"] = "SHUTOFF" if "os-stop" in body else "ACTIVE"
            return 202, {}
        if service == "ecs" and "/attachvolume" in path:
            self.volumes[body["volumeAttachment"]["volumeId"]] = "in-use"
            return 202, {}
        if service == "ecs" and "/detachvolume/" in path:
            self.volumes[path.rsplit("/", 1)[1]] = "available"
            return 202, {}
        if service == "ecs" and path.endswith("/action"):
            return 200, {"output": "line one\nline two"}
        if service == "evs" and method == "POST":
            vid = self._id("vol")
            self.volumes[vid] = "available"
            return 200, {"volume": {"id": vid}}
        if service == "evs" and method == "GET":
            return 200, {"volume": {"status": self.volumes[path.rsplit("/", 1)[1]]}}
        if service == "ims":
            return 200, {"hw_firmware_type": self.boot_image, "min_disk": 40}
        if service == "vpc" and method == "POST":
            if not self.egress_ok or not extra.get("owner_word"):
                raise mv.Refused("an egress rule needs the owner's word")
            return 201, {"security_group_rule": {"id": self._id("rule")}}
        if service == "vpc" and method == "DELETE":
            return 204, None
        if service == "obs" and method == "GET":
            key = path.split("/", 2)[2]
            return (200, self.objects[key]) if key in self.objects else (404, None)
        raise AssertionError("unexpected call %s %s %s" % (method, service, path))


def options(**change):
    o = dict(tenant="cust-1", project="tcp-q7m4", kit=fixtures.BUCKET_TOKEN, script=SCRIPT, helper_image="img-ubu",
             target_image="img-win", every=0.0)
    o.update(change)
    return mv.RunOptions(**o)


@pytest.fixture
def held(monkeypatch):
    tenants = {"cust-1": {"roles": ["helper", "read", "write"], "secrets": ["veeam-enc"], "mode": "write"}}
    monkeypatch.setattr(keys, "request", lambda sock, req: {"ok": True, "tenants": tenants})
    monkeypatch.setattr(keys, "call_socket", lambda: "/nowhere")
    return tenants


def drive(lab, o=None, read_world=None):
    out, err = [], []
    world = json.loads(json.dumps({"%s|%s" % k: v for k, v in (GOOD if read_world is None else read_world).items()}))
    world = {tuple(k.split("|", 1)): v for k, v in world.items()}
    groups = world[("vpc", "/v1/{project_id}/security-groups")]["security_groups"]
    groups[0]["id"], groups[1]["id"] = "sg-t", "sg-h"
    world[("obs", "/%s" % fixtures.BUCKET_TOKEN)] = {"contents": [{"key": "kit/extract"}]}
    p = mv.vm_params("app-01", fixtures.BUCKET_TOKEN + "/jobs/app-01/", "veeam-enc", "s3.xlarge.2",
                     deny=lambda v: None)
    clock = iter(range(0, 10 ** 6, 1))
    d = mv.Driver(p, o or options(), lab, reader(world), mv.Steps(out=out.append, err=err.append,
                                                                  clock=lambda: next(clock)),
                  sleep=lambda s: None, clock=lambda: next(clock), out=out.append)
    return d.go(), out, err, d


def test_the_whole_run_keeps_the_target_and_ends_the_run(held):
    lab = FakeLab()
    code, out, err, d = drive(lab)
    assert code == 0, err
    assert lab.started == 1 and lab.ended == 1 and err == []
    steps = [line.split(":")[0] for line in out if line.startswith("step ")]
    assert steps == ["step %d %s" % (n, s) for n, s in (
        (1, "isolation"), (2, "kit"), (3, "helper key"), (4, "run start"), (5, "helper egress"), (6, "helper"),
        (7, "data volume"), (8, "phase 1"), (9, "target"), (10, "system volume"), (11, "phase 2"),
        (12, "volume back"), (13, "console"), (14, "run end"))]
    assert all(" ok in " in line for line in out if line.startswith("step "))
    keeps = [(c[2], c[4].get("keep")) for c in lab.calls if c[4].get("keep")]
    assert keeps == [("/v1/{project_id}/cloudservers", "target of app-01"),
                     ("/v2/{project_id}/volumes", "data disk 1 of app-01")]
    target = [c for c in lab.calls if c[2].endswith("/cloudservers") and c[0] == "POST"][1][3]["server"]
    assert target["name"] == "migr-vm-app-01" and target["security_groups"] == [{"id": "sg-t"}]
    assert target["root_volume"]["size"] == 80 and "user_data_text" not in target
    assert "analysis language: de-DE" in out and "analysis domain: joined" in out
    assert not any("corp.invalid" in line for line in out)
    assert lab.servers[d.target]["status"] == "ACTIVE"
    assert lab.volumes[d.sysvol] == "in-use" and d.on_helper == []
    assert lab.puts == ["reports/app-01/go/phase1.txt", "reports/app-01/go/phase2.txt"]


def test_the_helper_user_data_carries_the_boot_trim_and_the_filled_places(held):
    lab = FakeLab()
    drive(lab, options(target_image=None))
    helper = [c for c in lab.calls if c[2].endswith("/cloudservers") and c[0] == "POST"][0][3]["server"]
    text = helper["user_data_text"]
    assert text.startswith("Content-Type: multipart/mixed") and "#cloud-config" in text
    assert "helper of app-01" in text and "{{secret:veeam-enc}}" in text and "{{secret:obs-ak}}" in text
    assert "${" not in text and helper["adminPass"] == "{{random:password}}"
    assert set(helper) <= keys.KEYED_SERVER_FIELDS | {"user_data_text"}


def test_analysis_only_stops_after_phase_1_and_ends_the_run(held):
    lab = FakeLab()
    code, out, err, d = drive(lab, options(target_image=None))
    assert code == 0 and lab.ended == 1 and d.target is None
    assert any("analysis only" in line for line in out)


def test_a_boot_mode_mismatch_is_refused_at_step_9_and_the_run_still_ends(held):
    lab = FakeLab(boot_image="uefi")
    code, out, err, d = drive(lab)
    assert code == 2 and lab.ended == 1
    assert len(err) == 1 and err[0].startswith("refused: step 9 target after ")
    assert "boots bios and the image uefi" in err[0]


def test_a_failed_phase_1_is_refused_with_the_console_tail(held):
    lab = FakeLab(phase1="failed")
    code, out, err, d = drive(lab)
    assert code == 2 and lab.ended == 1
    assert "phase1.failed" in err[0] and "console: line two" in out


def test_a_phase_that_never_ends_is_refused_after_its_minutes(held):
    lab = FakeLab(phase1="never")
    code, out, err, d = drive(lab, options(phase1_minutes=1))
    assert code == 2 and "not reached within 1 min" in err[0] and lab.ended == 1


def test_a_broken_isolation_stops_before_the_run_opens(held):
    world = dict(GOOD)
    world[("nat", "/v2.0/nat_gateways")] = {"nat_gateways": [{"router_id": "vpc-0001"}]}
    lab = FakeLab()
    code, out, err, d = drive(lab, read_world=world)
    assert code == 2 and lab.started == 0 and lab.ended == 0 and err[0].startswith("refused: step 1 isolation")


def test_a_tenant_without_write_mode_or_the_secret_stops_at_step_3(held):
    held["cust-1"]["secrets"] = []
    lab = FakeLab()
    code, out, err, d = drive(lab)
    assert code == 2 and lab.started == 0 and "holds no secret veeam-enc" in err[0]
    held["cust-1"]["mode"] = None
    code, out, err, d = drive(FakeLab())
    assert "not in write mode" in err[0]


def test_egress_opens_with_the_owner_word_and_closes_before_phase_1(held):
    lab = FakeLab()
    code, out, err, d = drive(lab, options(egress_word="a package the image lacks", egress_minutes=15,
                                                    phase1_minutes=40))
    assert code == 0, err
    rules = [c for c in lab.calls if c[1] == "vpc" and c[0] == "POST"]
    assert len(rules) == 3 and all(c[4] == {"owner_word": "a package the image lacks", "egress_minutes": 15}
                                   for c in rules)
    order = [(c[0], c[1]) for c in lab.calls]
    last_delete = max(i for i, c in enumerate(order) if c == ("DELETE", "vpc"))
    first_phase1 = [i for i, c in enumerate(lab.calls) if c[2].endswith("phase1.json")][0]
    assert last_delete < first_phase1 and d.rules == []
    assert "egress: closed before phase 1" in out


def test_without_the_word_no_egress_rule_is_made(held):
    lab = FakeLab()
    code, out, err, d = drive(lab)
    assert not [c for c in lab.calls if c[1] == "vpc"]
    assert any("step 5 helper egress: ok" in line and "closed" in line for line in out)


def test_the_waits_must_fit_the_end_of_a_keyed_run(held):
    lab = FakeLab()
    code, out, err, d = drive(lab, options(phase1_minutes=90))
    assert code == 2 and lab.started == 0 and "ends after 115 min" in err[0]


def test_a_script_without_its_places_is_refused_before_the_helper(held):
    lab = FakeLab()
    code, out, err, d = drive(lab, options(script="#!/bin/sh\necho {{secret:obs-ak}} {{secret:obs-sk}}\n"))
    assert code == 2 and "lacks the place" in err[0] and lab.ended == 1


def test_the_report_lines_mask_a_bucket_name_and_cut_long_values():
    lines = mv.report_lines({"windows": "x" * 200, "language": "en-US", "domain": "", "other": "never"})
    assert lines == ["analysis windows: " + "x" * 60, "analysis language: en-US", "analysis domain: none (workgroup)"]
