"""awb lab migrate-veeam before its first live run (review of 2026-12-02): the faults a first run on a customer tenant
would have met, each with the fix that holds it.

- step 1 reads the VPC routes, DHCP and the DNS servers of the subnet (field names as a test tenant answered);
- the helper user data parses as cloud-init parses it and the boot trim never blocks the boot;
- reports and triggers of an earlier run of the same VM are never taken for this run's (${run}, or a refusal);
- a server or volume an earlier run left stops the run before a second target is made;
- no wait runs past the keyed run budget, and the target gets its disks back after any stop;
- the analysis sizes are rounded up, at most seven data disks, a HARD stop, the disk types are the caller's;
- the body of a report never reaches the run log.

Every value here is invented; the bucket token and the domain come from tests/fixtures.py.
"""
from __future__ import annotations

import copy
import email
import shutil
import subprocess

import pytest

from awb import labclient
from awb.tcp import migrateveeam as mv
from tests import fixtures
from tests.test_lr_lab_runs import _HARD_RUN, _hard_project
from tests.test_migrate_veeam import GOOD, reader
from tests.test_migrate_veeam_run import REPORT, SCRIPT, FakeLab, held, options  # noqa: F401  (held: a fixture)

RUN_SCRIPT = SCRIPT + "R=reports/${vm}/${run}/\n"
KIT = "/%s" % fixtures.BUCKET_TOKEN


# --------------------------------------------------------------------------- fakes


class Lab(FakeLab):
    """FakeLab with a report folder per run and the attachments of a volume, as the EVS answer carries them."""

    def __init__(self, **kw):
        self.fail_attach_to_helper = kw.pop("fail_attach_to_helper", False)
        self.phase2 = kw.pop("phase2", "ok")
        self.on_phase2 = kw.pop("on_phase2", None)
        self.report = kw.pop("report", REPORT)
        super().__init__(**kw)
        self.attached: dict[str, str] = {}

    def put_text(self, kit, key, text):
        self.puts.append(key)
        folder = key.rsplit("go/", 1)[0]
        if key.endswith("go/phase1.txt"):
            self.objects[folder + "phase1.json"] = self.report
        if key.endswith("go/phase2.txt"):
            if self.on_phase2:
                self.on_phase2()
            if self.phase2 == "ok":
                self.objects[folder + "phase2.json"] = {"ok": True}

    def call(self, method, service, path, body=None, params=None, **extra):
        if service == "ecs" and "/attachvolume" in path:
            sid = path.split("/cloudservers/")[1].split("/")[0]
            vid = body["volumeAttachment"]["volumeId"]
            if self.fail_attach_to_helper and self.servers[sid]["name"].startswith("migr-helper") \
                    and body["volumeAttachment"]["device"] == "/dev/vdc":
                self.calls.append((method, service, path, body, extra))
                raise mv.Refused("the attach answered HTTP 400")
            self.attached[vid] = sid
        if service == "ecs" and "/detachvolume/" in path:
            self.attached.pop(path.rsplit("/", 1)[1], None)
        if service == "evs" and method == "GET":
            self.calls.append((method, service, path, body, extra))
            vid = path.rsplit("/", 1)[1]
            rows = [{"server_id": self.attached[vid]}] if vid in self.attached else []
            return 200, {"volume": {"status": self.volumes[vid], "attachments": rows}}
        if service == "ecs" and path.endswith("/cloudservers") and method == "POST":
            status, data = super().call(method, service, path, body, params, **extra)
            sid = data["serverIds"][0]
            self.attached[self.servers[sid]["os-extended-volumes:volumes_attached"][0]["id"]] = sid
            return status, data
        return super().call(method, service, path, body, params, **extra)


def kit_reader(world, objects=(), servers=(), volumes=()):
    """The read key: the kit listing answers by prefix, the ECS and EVS lists by the part-match of the name."""
    base = reader(world)

    def read(service, path, query):
        if service == "obs" and path == KIT:
            prefix = query.get("prefix", "")
            return {"keys": [{"key": k} for k in list(objects) + ["kit/extract"] if k.startswith(prefix)],
                    "truncated": False}
        if path == "/v1/{project_id}/cloudservers/detail":
            rows = [{"name": n, "status": "SHUTOFF"} for n in servers if query["name"] in n]
            return {"count": len(rows), "servers": rows}
        if path == "/v2/{project_id}/cloudvolumes/detail":
            rows = [{"name": n, "status": "available"} for n in volumes if query["name"] in n]
            return {"count": len(rows), "volumes": rows}
        return base(service, path, query)

    return read


def world():
    w = copy.deepcopy(GOOD)
    groups = w[("vpc", "/v1/{project_id}/security-groups")]["security_groups"]
    groups[0]["id"], groups[1]["id"] = "sg-t", "sg-h"
    return w


class Clock:
    def __init__(self):
        self.now = 0.0

    def __call__(self):
        self.now += 1
        return self.now


def drive(lab, o=None, read=None, clock=None):
    out, err = [], []
    clock = clock or Clock()
    p = mv.vm_params("app-01", fixtures.BUCKET_TOKEN + "/jobs/app-01/", "veeam-enc", "s3.xlarge.2",
                     deny=lambda v: None)
    o = o or options()
    d = mv.Driver(p, o, lab, read or kit_reader(world()), mv.Steps(out=out.append, err=err.append, clock=clock),
                  sleep=lambda s: setattr(clock, "now", clock.now + max(s, 1)), clock=clock, out=out.append)
    return d.go(), out, err, d


def creates(lab, kind):
    return [c[3] for c in lab.calls if c[0] == "POST" and c[2].endswith(kind)]


# --------------------------------------------------------------------------- step 1, as a test tenant answers


LIVE_SUBNET = {"id": "sn-1", "name": mv.SUBNET, "vpc_id": "vpc-0001", "cidr": "192.168.10.0/24",
               "availability_zone": "", "dhcp_enable": True, "primary_dns": "100.125.4.25",
               "secondary_dns": "100.125.129.199", "dnsList": ["100.125.4.25", "100.125.129.199"]}


def live_world(**subnet):
    w = copy.deepcopy(GOOD)
    w[("vpc", "/v1/{project_id}/vpcs")]["vpcs"][0]["routes"] = []
    w[("vpc", "/v1/{project_id}/subnets")]["subnets"] = [dict(LIVE_SUBNET, **subnet)]
    w[("vpc", "/v2.0/vpc/peerings")]["peerings_links"] = [{"href": "https://x/?page_reverse=true", "rel": "previous"}]
    w[("vpc", "/v1/{project_id}/routetables/rt-1")] = {"routetable": {"routes": [
        {"destination": "192.168.10.0/24", "nexthop": "-", "type": "local"},
        {"destination": "198.19.128.0/20", "nexthop": "-", "type": "local"},
        {"destination": "100.64.0.0/10", "nexthop": "-", "type": "local"}]}}
    return w


def test_step_1_passes_the_field_names_a_test_tenant_answers():
    found = {}
    assert "no peering" in mv.isolation(reader(live_world()), found=found)
    assert found["az"] is None and found["subnet"] == "sn-1"


def test_step_1_refuses_a_vpc_route_dhcp_off_and_a_subnet_without_dns():
    w = live_world()
    w[("vpc", "/v1/{project_id}/vpcs")]["vpcs"][0]["routes"] = [{"destination": "0.0.0.0/0", "nexthop": "10.0.0.9"}]
    with pytest.raises(mv.Refused, match="1 route"):
        mv.isolation(reader(w))
    with pytest.raises(mv.Refused, match="DHCP off"):
        mv.isolation(reader(live_world(dhcp_enable=False)))
    with pytest.raises(mv.Refused, match="names no DNS server"):
        mv.isolation(reader(live_world(primary_dns="", dnsList=[])))


# --------------------------------------------------------------------------- the user data


def test_the_user_data_parses_into_a_cloud_config_and_the_helper_script():
    p = mv.vm_params("app-01", "kit-bucket-1/jobs/app-01/", "veeam-enc", "s3.xlarge.2", deny=lambda v: None)
    text = mv.render_script(p, options(script=RUN_SCRIPT, run_label="run-20261202-120000"))
    parts = [m for m in email.message_from_string(text).walk() if not m.is_multipart()]
    assert [m.get_content_type() for m in parts] == ["text/cloud-config", "text/x-shellscript"]
    assert parts[0].get_payload().startswith("#cloud-config\n")
    script = parts[1].get_payload()
    assert script.startswith("#!/bin/sh\n") and "R=reports/app-01/run-20261202-120000/" in script
    assert "--no-block" in mv.BOOT_TRIM and "${" not in script


@pytest.mark.skipif(shutil.which("cloud-init") is None, reason="cloud-init is not installed on this host")
def test_the_boot_trim_is_a_valid_cloud_config(tmp_path):
    f = tmp_path / "trim.yaml"
    f.write_text(mv.BOOT_TRIM)
    done = subprocess.run(["cloud-init", "schema", "-c", str(f)], capture_output=True, text=True, timeout=60)
    assert done.returncode == 0 and "Valid schema" in done.stdout


def test_a_helper_script_without_its_first_line_is_refused():
    p = mv.vm_params("app-01", "kit-bucket-1/jobs/app-01/", "veeam-enc", "s3.xlarge.2", deny=lambda v: None)
    with pytest.raises(mv.Refused, match="starts with its #! line"):
        mv.render_script(p, options(script="\n" + SCRIPT))


# --------------------------------------------------------------------------- an earlier run of the same VM


def test_reports_of_an_earlier_run_stop_a_script_without_run_at_step_2(held):
    lab = Lab()
    read = kit_reader(world(), objects=["reports/app-01/phase1.json", "reports/app-01/go/phase2.txt"])
    code, out, err, d = drive(lab, read=read)
    assert code == 2 and lab.started == 0
    assert err[0].startswith("refused: step 2 kit") and "phase1.json, go/phase2.txt" in err[0]
    assert "${run}" in err[0]


def test_a_script_with_run_gets_its_own_report_folder_beside_an_earlier_one(held):
    lab = Lab()
    read = kit_reader(world(), objects=["reports/app-01/phase1.failed", "reports/app-01/go/phase2.txt"])
    code, out, err, d = drive(lab, options(script=RUN_SCRIPT, run_label="run-20261202-120000"), read=read)
    assert code == 0, err
    assert lab.puts == ["reports/app-01/run-20261202-120000/go/phase1.txt",
                        "reports/app-01/run-20261202-120000/go/phase2.txt"]
    reads = [c[2] for c in lab.calls if c[1] == "obs"]
    assert reads and all(r.startswith(KIT + "/reports/app-01/run-20261202-120000/") for r in reads)
    helper = creates(lab, "/cloudservers")[0]["server"]
    assert "reports/app-01/run-20261202-120000/" in helper["user_data_text"]


def test_a_run_label_is_made_when_the_script_names_run(held):
    o = options(script=RUN_SCRIPT)
    d = mv.Driver(mv.VmParams("app-01", "b", "p/", "veeam-enc", "s3.xlarge.2", None), o, Lab(), reader({}),
                  mv.Steps(out=lambda x: None, err=lambda x: None))
    assert o.run_label.startswith("run-2") and d.folder == "reports/app-01/%s/" % o.run_label


def test_a_target_or_helper_left_by_an_earlier_run_stops_the_run_before_it_opens(held):
    lab = Lab()
    read = kit_reader(world(), servers=["migr-vm-app-01"], volumes=["migr-vm-app-01-volume-0000"])
    code, out, err, d = drive(lab, options(leftovers=True), read=read)
    assert code == 2 and lab.started == 0
    assert "server migr-vm-app-01" in err[0] and "volume migr-vm-app-01-volume-0000" in err[0]
    lab = Lab()
    read = kit_reader(world(), servers=["migr-helper-app-01"])
    code, out, err, d = drive(lab, options(leftovers=True), read=read)
    assert code == 2 and "server migr-helper-app-01" in err[0]


def test_a_name_the_filter_matches_only_in_part_is_no_leftover(held):
    lab = Lab()
    read = kit_reader(world(), servers=["migr-vm-app-010"], volumes=["migr-vm-app-010-volume-0000"])
    code, out, err, d = drive(lab, options(leftovers=True), read=read)
    assert code == 0, err


# --------------------------------------------------------------------------- the keyed run budget and the clean-up


def test_no_wait_runs_past_the_keyed_run_budget():
    clock = Clock()
    d = mv.Driver(mv.VmParams("app-01", "b", "p/", "veeam-enc", "s3.xlarge.2", None), options(every=30.0), Lab(),
                  reader({}), mv.Steps(out=lambda x: None, err=lambda x: None),
                  sleep=lambda s: setattr(clock, "now", clock.now + s), clock=clock)
    d.deadline = clock.now + 120
    with pytest.raises(mv.Refused, match="keyed run budget ran out"):
        d.wait("phase 2", 60, lambda: False)
    assert clock.now < 400


def test_a_phase_2_that_meets_the_budget_gives_the_disks_back_and_ends_the_run(held):
    clock = Clock()
    lab = Lab(phase2="never", on_phase2=lambda: setattr(clock, "now", clock.now + 100 * 60))
    code, out, err, d = drive(lab, options(phase2_minutes=30, every=60.0), clock=clock)
    assert code == 2 and "keyed run budget ran out" in err[0] and lab.ended == 1
    assert lab.attached[d.sysvol] == d.target and all(lab.attached[v] == d.target for v in d.data_vols)
    assert any(line.startswith("step 12 volume back after a stop: ok") for line in out)


def test_a_stop_between_the_detach_and_the_attach_gives_the_system_volume_back(held):
    lab = Lab(fail_attach_to_helper=True)
    code, out, err, d = drive(lab)
    assert code == 2 and err[0].startswith("refused: step 10 system volume")
    back = [c for c in lab.calls if "/attachvolume" in c[2] and c[2].split("/cloudservers/")[1].startswith(d.target)]
    assert back and back[0][3]["volumeAttachment"] == {"volumeId": d.sysvol, "device": "/dev/vda"}
    assert lab.attached[d.sysvol] == d.target and lab.ended == 1


def test_a_server_in_error_is_refused_at_once(held):
    lab = Lab()
    real = lab.call

    def call(method, service, path, body=None, params=None, **extra):
        status, data = real(method, service, path, body, params, **extra)
        if method == "GET" and service == "ecs" and isinstance(data, dict) and "server" in data:
            data = {"server": dict(data["server"], status="ERROR")}
        return status, data

    lab.call = call
    code, out, err, d = drive(lab)
    assert code == 2 and "went to ERROR" in err[0] and err[0].startswith("refused: step 6 helper")


# --------------------------------------------------------------------------- the target


def test_sizes_are_rounded_up_the_stop_is_hard_and_the_disk_types_are_given(held):
    lab = Lab(report=dict(REPORT, system_gb="59.6", data_disks_gb=[20.2]))
    code, out, err, d = drive(lab, options(helper_disk_type="GPSSD", target_disk_type="SSD", helper_disk_gb=500))
    assert code == 0, err
    target = creates(lab, "/cloudservers")[1]["server"]
    assert target["root_volume"] == {"volumetype": "SSD", "size": 60}
    vols = [b["volume"] for b in creates(lab, "/volumes")]
    assert [(v["name"], v["size"], v["volume_type"]) for v in vols] == [
        ("migr-helper-app-01-data", 500, "GPSSD"), ("migr-vm-app-01-data-1", 21, "SSD")]
    stops = [c[3]["os-stop"] for c in lab.calls if c[2].endswith("/cloudservers/action") and "os-stop" in c[3]]
    assert stops == [{"type": "HARD", "servers": [{"id": d.target}]}]


def test_more_than_seven_data_disks_or_an_odd_size_are_refused_before_the_target(held):
    lab = Lab(report=dict(REPORT, data_disks_gb=[10] * 8))
    code, out, err, d = drive(lab)
    assert code == 2 and "8 data disks" in err[0] and d.target is None
    lab = Lab(report=dict(REPORT, system_gb="eighty"))
    code, out, err, d = drive(lab)
    assert code == 2 and "system_gb as no number" in err[0] and d.target is None


# --------------------------------------------------------------------------- the run log


def test_the_report_reads_are_quiet_and_the_run_log_holds_no_domain(held, tmp_path, monkeypatch):
    lab = Lab()
    drive(lab)
    reads = [c for c in lab.calls if c[1] == "obs"]
    assert reads and all(c[4] == {"quiet": True} for c in reads)
    root, logs = _hard_project(tmp_path, monkeypatch)
    monkeypatch.setattr(labclient, "_request", lambda *a: {"ok": True, "status": 200, "headers": {},
                                                           "data": dict(REPORT, domain=fixtures.CUSTOMER_DOMAIN)})
    status, _h, out = labclient.call("GET", "obs", "/kit-bucket-1/reports/app-01/phase1.json", quiet=True)
    assert status == 200 and out["domain"] == fixtures.CUSTOMER_DOMAIN
    log = (logs / (_HARD_RUN + ".log")).read_text()
    assert fixtures.CUSTOMER_DOMAIN not in log and "answer body: [withheld, " in log
