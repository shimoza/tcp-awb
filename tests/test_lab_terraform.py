"""Terraform in a lab run (dev ask 2026-12-09-tcp-bqxi-4): awb lab run terraform plan|apply|destroy DIR hands the
Terraform process a temporary credential of the run's tenant in its environment only, refuses a plan without the
awb-project and awb-expiry tags, records what the state holds and lets the end destroy it and prove it gone.

The IAM and the API are the stand-in of tests/test_lr_lab_runs.py; terraform is a small fake script that writes a
plan and a state from the scenario files of its folder and tells, without the values, which variables it saw. Every
name, id and key here is invented.
"""
from __future__ import annotations

import json
import os
import sys
import zipfile
from pathlib import Path
from types import SimpleNamespace

import pytest

from awb import config, labclient, labterraform
from awb.tcp import labtf
from tests.test_keys import calls_logged_here, no_waiting  # noqa: F401
from tests.test_lr_lab_runs import LAB, P_DE, PROJECT, fake, svc  # noqa: F401

VERSION = "1.37.15"
BINARY = b"invented provider binary\n"
PACKAGE = {"README.md": b"# invented readme\n", "LICENSE": b"invented license\n",
           "CHANGELOG.md": b"## invented changes\n"}
"""The other files of the mirror's zip: terraform init unpacks them beside the binary (ask 2026-12-09-tcp-bqxi-6)."""
VPC = "%08x-1111-4111-8111-%012x" % (0x7f1, 0x7f1)
SUBNET = "%08x-2222-4222-8222-%012x" % (0x7f2, 0x7f2)
TAGS = {"awb-project": PROJECT, "awb-expiry": "2026-12-31"}

FAKE_TERRAFORM = r'''#!%s
import json, os, sys
args = sys.argv[1:]
folder = args[0].split("=", 1)[1]
cmd, rest = args[1], args[2:]
seen = {"has_key": os.environ.get("OS_ACCESS_KEY", "").startswith("TMPAK"),
        "has_secret": bool(os.environ.get("OS_SECRET_KEY")), "has_token": bool(os.environ.get("OS_SECURITY_TOKEN")),
        "tf_log": "TF_LOG" in os.environ, "home_is_own": os.environ.get("HOME", "").find("awb-tf-") >= 0,
        "cli_config": os.path.exists(os.environ.get("TF_CLI_CONFIG_FILE", "/none")), "cmd": cmd}
with open(os.path.join(folder, "seen.jsonl"), "a") as fh:
    fh.write(json.dumps(seen) + "\n")
def load(name, default):
    p = os.path.join(folder, name)
    return json.load(open(p)) if os.path.exists(p) else default
if cmd == "plan":
    out = [a.split("=", 1)[1] for a in rest if a.startswith("-out=")][0]
    plan = load("destroy-plan.json" if "-destroy" in rest else "plan.json", {})
    json.dump(plan, open(os.path.join(folder, out), "w"))
    print("Plan: signed with " + os.environ.get("OS_ACCESS_KEY", "none"))
elif cmd == "show":
    files = [a for a in rest if not a.startswith("-")]
    if files:
        print(open(os.path.join(folder, files[0])).read())
    else:
        print(json.dumps(load("terraform.tfstate.json", {"values": {}})))
elif cmd == "apply":
    plan = json.load(open(os.path.join(folder, rest[-1])))
    if load("fail.json", {}).get(plan.get("kind", "apply")):
        print("Error: refused by the platform"); sys.exit(1)
    json.dump(load("destroyed-state.json" if plan.get("kind") == "destroy" else "state.json", {"values": {}}),
              open(os.path.join(folder, "terraform.tfstate.json"), "w"))
    print("Apply complete!")
sys.exit(0)
''' % sys.executable


def _resource(rtype, name, rid=None, tags=TAGS, actions=("create",), extra=None):
    after = dict({"name": name}, **(extra or {}))
    if tags is not None:
        after["tags"] = tags
    before = {"id": rid} if rid else None
    return {"address": "%s.%s" % (rtype, name.replace("-", "_")), "mode": "managed", "type": rtype,
            "change": {"actions": list(actions), "before": before, "after": after, "after_unknown": {}}}


def _plan(*changes, kind="apply"):
    return {"kind": kind, "configuration": {
        "provider_config": {"opentelekomcloud": {"name": "opentelekomcloud", "expressions": {"region": {}}}},
        "root_module": {"resources": [{"address": c["address"], "type": c["type"]} for c in changes]}},
        "resource_changes": list(changes)}


def _state(*rows):
    return {"values": {"root_module": {"resources": [
        {"address": a, "mode": "managed", "type": t, "values": dict({"id": i}, **(v or {}))} for a, t, i, v in rows]}}}


STATE = _state(("opentelekomcloud_vpc_v1.lz", "opentelekomcloud_vpc_v1", VPC, None),
               ("opentelekomcloud_vpc_subnet_v1.lz", "opentelekomcloud_vpc_subnet_v1", SUBNET, {"vpc_id": VPC}))


@pytest.fixture
def project(svc, fake, tmp_path, monkeypatch):  # noqa: F811
    folder = tmp_path / "projects" / PROJECT
    tf = folder / "terraform" / "landing-zone"
    prov = tf / ".terraform" / "providers" / labterraform.PROVIDER / VERSION / "linux_amd64"
    prov.mkdir(parents=True)
    (prov / ("terraform-provider-opentelekomcloud_v%s" % VERSION)).write_bytes(BINARY)
    for name, data in PACKAGE.items():
        (prov / name).write_bytes(data)
    (folder / "SCOPE.md").write_text("# %s\n\n- code: %s\n" % (PROJECT, PROJECT), encoding="utf-8")
    (tf / ".terraform.lock.hcl").write_text('provider "%s" {\n  version = "%s"\n}\n' % (labterraform.PROVIDER, VERSION),
                                            encoding="utf-8")
    (tf / "main.tf").write_text('provider "opentelekomcloud" {\n  region = "eu-de"\n}\n'
                                'resource "opentelekomcloud_vpc_v1" "lz" {\n  name = "%s-lz"\n}\n' % PROJECT,
                                encoding="utf-8")
    mirror = tmp_path / "mirror"
    (mirror / labterraform.PROVIDER).mkdir(parents=True)
    with zipfile.ZipFile(mirror / labterraform.PROVIDER / (
            "terraform-provider-opentelekomcloud_%s_linux_amd64.zip" % VERSION), "w") as z:
        z.writestr("terraform-provider-opentelekomcloud_v%s" % VERSION, BINARY)
        for name, data in PACKAGE.items():
            z.writestr(name, data)
    script = tmp_path / "bin" / "terraform"
    script.parent.mkdir()
    script.write_text(FAKE_TERRAFORM, encoding="utf-8")
    script.chmod(0o755)
    monkeypatch.setattr(labterraform, "TERRAFORM", str(script))
    monkeypatch.setattr(labterraform, "MIRROR", mirror)
    monkeypatch.setattr(config, "is_work_user", lambda: False)
    svc._project_row = lambda code: SimpleNamespace(code=code, kind="project", state="active", customer=None,
                                                    path=str(folder)) if code == PROJECT else None
    monkeypatch.chdir(folder)
    (tf / "plan.json").write_text(json.dumps(_plan(
        _resource("opentelekomcloud_vpc_v1", "%s-lz" % PROJECT),
        _resource("opentelekomcloud_vpc_subnet_v1", "%s-lz" % PROJECT))), encoding="utf-8")
    (tf / "state.json").write_text(json.dumps(STATE), encoding="utf-8")
    (tf / "destroy-plan.json").write_text(json.dumps(_plan(
        _resource("opentelekomcloud_vpc_v1", "%s-lz" % PROJECT, VPC, actions=("delete",)),
        _resource("opentelekomcloud_vpc_subnet_v1", "%s-lz" % PROJECT, SUBNET, actions=("delete",)), kind="destroy")),
        encoding="utf-8")
    (tf / "destroyed-state.json").write_text(json.dumps({"values": {}}), encoding="utf-8")
    return folder, tf


def _log(folder: Path) -> str:
    return "\n".join(p.read_text(encoding="utf-8") for p in (folder / "notes" / "lab-runs").glob("run-*.log"))


def _seen(tf: Path) -> list[dict]:
    return [json.loads(line) for line in (tf / "seen.jsonl").read_text().splitlines()]


def test_tf_apply_hands_the_credential_to_terraform_only_and_records_the_state(project, fake, capsys):
    folder, tf = project
    assert labclient.run_main(["start", "--tenant", LAB]) == 0
    assert labclient.run_main(["terraform", "apply", "terraform/landing-zone"]) == 0
    out = capsys.readouterr().out
    assert "Apply complete!" in out and "recorded #1 terraform vpc vpcs opentelekomcloud_vpc_v1.lz" in out
    seen = _seen(tf)
    assert [s["cmd"] for s in seen] == ["plan", "show", "apply", "show"]
    assert all(s["has_key"] and s["has_secret"] and s["has_token"] and not s["tf_log"] and s["home_is_own"]
               and s["cli_config"] for s in seen)
    keys = list(fake.creds)
    assert keys and all(k not in out for k in keys) and "signed with [secret]" in out
    secrets = keys + [v for pair in fake.creds.values() for v in pair]
    for path in [p for p in folder.rglob("*") if p.is_file()]:
        text = path.read_bytes()
        assert not any(s.encode() in text for s in secrets), path
    assert not list(tf.glob(".awb-lab-*.tfplan"))
    run = (folder / "notes" / "lab-runs" / ("%s.open" % LAB)).read_text().strip()
    assert (folder / "notes" / "lab-runs" / (run + ".terraform")).read_text() == "terraform/landing-zone\n"
    log = _log(folder)
    assert "for the Terraform process only" in log and "plan check: clean" in log


def test_tf_a_plan_without_the_tags_is_never_applied(project, capsys):
    folder, tf = project
    (tf / "plan.json").write_text(json.dumps(_plan(
        _resource("opentelekomcloud_vpc_v1", "%s-lz" % PROJECT, tags={"awb-project": PROJECT}),
        _resource("opentelekomcloud_networking_secgroup_rule_v2", "%s-rule" % PROJECT, tags=None))), encoding="utf-8")
    assert labclient.run_main(["start", "--tenant", LAB]) == 0
    assert labclient.run_main(["terraform", "apply", "terraform/landing-zone"]) == 2
    captured = capsys.readouterr()
    assert "opentelekomcloud_vpc_v1.tcp_ab2c_lz: tags awb-project=%s and awb-expiry=DATE are missing" % PROJECT \
        in captured.out
    assert "rule" not in captured.out.split("missing")[-1]          # a type without tags passes the tag check
    assert "the plan fails the check" in captured.err
    assert [s["cmd"] for s in _seen(tf)] == ["plan", "show"]       # no apply
    assert not (tf / "terraform.tfstate.json").exists()


@pytest.mark.parametrize("change,word", [
    (_resource("opentelekomcloud_vpc_v1", "other-lz"), "does not carry"),
    (_resource("opentelekomcloud_rds_instance_v3", "%s-db" % PROJECT), "cannot delete type"),
    (_resource("opentelekomcloud_vpc_v1", "%s-lz" % PROJECT, "a" * 32, actions=("delete",)), "did not record"),
    (dict(_resource("opentelekomcloud_vpc_v1", "%s-lz" % PROJECT), importing={"id": "x"}), "an import"),
])
def test_tf_the_plan_check_refuses_names_types_imports_and_foreign_changes(change, word):
    problems = labterraform.plan_check(_plan(change), PROJECT, [], sorted(labtf.TF_DELETES))
    assert problems and word in " ".join(problems)


def test_tf_a_provisioner_or_another_provider_is_refused():
    plan = _plan(_resource("opentelekomcloud_vpc_v1", "%s-lz" % PROJECT))
    plan["configuration"]["root_module"]["resources"].append({"address": "terraform_data.x", "type": "terraform_data",
                                                              "provisioners": [{"type": "local-exec"}]})
    text = " ".join(labterraform.plan_check(plan, PROJECT, [], sorted(labtf.TF_DELETES)))
    assert "not of the OpenTelekomCloud provider" in text and "a provisioner" in text


def test_tf_the_folder_check_refuses_before_any_credential(project, fake, capsys):
    folder, tf = project
    (tf / "main.tf").write_text('provider "opentelekomcloud" {\n  auth_url = "http://127.0.0.1:9"\n'
                                '  access_key = var.ak\n}\n', encoding="utf-8")
    assert labclient.run_main(["start", "--tenant", LAB]) == 0
    before = len(fake.creds)
    assert labclient.run_main(["terraform", "plan", "terraform/landing-zone"]) == 2
    out = capsys.readouterr().out
    assert "the provider sets auth_url" in out and "the provider sets access_key" in out
    assert len(fake.creds) == before and not (tf / "seen.jsonl").exists()
    (tf / "main.tf").write_text('provider "opentelekomcloud" {\n  region = "eu-de"\n}\n', encoding="utf-8")
    binary = next((tf / ".terraform" / "providers").rglob("terraform-provider-*"))
    binary.write_bytes(b"a provider the session built\n")
    assert labclient.run_main(["terraform", "plan", "terraform/landing-zone"]) == 2
    assert "is not the one of the mirror" in capsys.readouterr().out
    binary.write_bytes(BINARY)
    (tf / ".terraform.lock.hcl").write_text('provider "registry.terraform.io/hashicorp/external" {\n}\n'
                                            'provider "%s" {\n}\n' % labterraform.PROVIDER, encoding="utf-8")
    assert labclient.run_main(["terraform", "plan", "terraform/landing-zone"]) == 2
    assert "hashicorp/external" in capsys.readouterr().out
    assert len(fake.creds) == before


def test_tf_the_end_destroys_and_proves_them_gone(project, fake, capsys):
    folder, tf = project
    assert labclient.run_main(["start", "--tenant", LAB]) == 0
    assert labclient.run_main(["terraform", "apply", "terraform/landing-zone"]) == 0
    capsys.readouterr()
    assert labclient.run_main(["end"]) == 0
    out = capsys.readouterr().out
    assert "terraform destroy terraform/landing-zone: done" in out
    assert "created 2, removed 2, failed 0" in out
    assert [s["cmd"] for s in _seen(tf)][-4:] == ["plan", "show", "apply", "show"]
    log = _log(folder)
    assert "terraform destroy terraform/landing-zone: done" in log


def test_tf_a_failed_destroy_leaves_the_end_to_delete_by_rest_and_prove(project, fake, capsys):
    folder, tf = project
    assert labclient.run_main(["start", "--tenant", LAB]) == 0
    assert labclient.run_main(["terraform", "apply", "terraform/landing-zone"]) == 0
    for path in ("/v1/%s/vpcs/%s" % (P_DE, VPC), "/v1/%s/vpcs/%s/subnets/%s" % (P_DE, VPC, SUBNET)):
        fake.store[path] = {"id": path.rsplit("/", 1)[1]}
    (tf / "fail.json").write_text(json.dumps({"destroy": True}), encoding="utf-8")
    capsys.readouterr()
    assert labclient.run_main(["end"]) == 0
    out = capsys.readouterr().out
    assert "terraform destroy terraform/landing-zone: failed" in out
    assert "/v1/%s/vpcs/%s" % (P_DE, VPC) in fake.deleted
    assert "/v1/%s/vpcs/%s/subnets/%s" % (P_DE, VPC, SUBNET) in fake.deleted
    assert "created 2, removed 2, failed 0" in out


def test_tf_the_service_records_and_refuses_outside_a_run(project, svc):  # noqa: F811
    entry = labtf.entry({"type": "opentelekomcloud_vpc_subnet_v1", "id": SUBNET, "address": "a.b",
                         "attrs": {"vpc_id": VPC}}, "eu-de", "terraform/x")
    assert entry["delete"]["path"] == "/v1/{project_id}/vpcs/%s/subnets/%s" % (VPC, SUBNET)
    assert entry["state"] == "live" and entry["label"] == "terraform vpc subnets"
    odd = labtf.entry({"type": "opentelekomcloud_unknown_v9", "id": "x" * 10, "address": "a.b", "attrs": {}},
                      "eu-de", "terraform/x")
    assert odd["state"] == "kept" and odd["reason"].startswith("unknown type, kept, listed for the owner")
    answer = svc._call_socket({"op": "lab_run", "action": "credential", "tenant": LAB, "project": PROJECT,
                               "run": "run-20261209-120000-abcd"}, os.getuid(), caller=PROJECT)
    assert not answer["ok"] and "no open lab run" in answer["error"]


# ---------------------------------------------------------------- ask 2026-12-09-tcp-bqxi-6: the whole package


def test_tf_the_folder_check_takes_the_whole_package_of_the_mirror(project, fake, capsys):
    folder, tf = project
    prov = next((tf / ".terraform" / "providers").rglob("README.md")).parent
    assert labterraform.check_dir(tf, folder) == []                 # a plain terraform init from the mirror passes
    (prov / "LICENSE").unlink()
    assert labterraform.check_dir(tf, folder) == []                 # a file of the zip the folder lacks runs nothing
    (prov / "README.md").write_bytes(b"# changed\n")
    assert "README.md is not the one of the mirror" in " ".join(labterraform.check_dir(tf, folder))
    (prov / "README.md").write_bytes(PACKAGE["README.md"])
    (prov / "helper.so").write_bytes(b"not of the zip\n")
    assert "helper.so is not in the mirror's package" in " ".join(labterraform.check_dir(tf, folder))
    (prov / "helper.so").unlink()
    (prov / ("terraform-provider-opentelekomcloud_v%s" % VERSION)).unlink()
    assert "the provider binary of" in " ".join(labterraform.check_dir(tf, folder))


# ---------------------------------------------------------------- ask 2026-12-09-tcp-bqxi-5: more types


ER = "%08x-3333-4333-8333-%012x" % (0x7f3, 0x7f3)
RT = "%08x-4444-4444-8444-%012x" % (0x7f4, 0x7f4)
ATT = "%08x-5555-4555-8555-%012x" % (0x7f5, 0x7f5)
GROUP = "%032x" % 0x7f6
ROLE = "%032x" % 0x7f7
KEY = "%08x-6666-4666-8666-%012x" % (0x7f8, 0x7f8)
EP = "%08x-7777-4777-8777-%012x" % (0x7f9, 0x7f9)
NEW_TYPES = [
    ("opentelekomcloud_er_instance_v3", ER, {}, "DELETE", "er", "/v3/{project_id}/enterprise-router/instances/%s" % ER),
    ("opentelekomcloud_er_route_table_v3", RT, {"instance_id": ER}, "DELETE", "er",
     "/v3/{project_id}/enterprise-router/%s/route-tables/%s" % (ER, RT)),
    ("opentelekomcloud_er_vpc_attachment_v3", ATT, {"instance_id": ER}, "DELETE", "er",
     "/v3/{project_id}/enterprise-router/%s/vpc-attachments/%s" % (ER, ATT)),
    ("opentelekomcloud_er_association_v3", "%s/%s" % (RT, ATT),
     {"instance_id": ER, "route_table_id": RT, "attachment_id": ATT}, "POST", "er",
     "/v3/{project_id}/enterprise-router/%s/route-tables/%s/disassociate" % (ER, RT)),
    ("opentelekomcloud_er_propagation_v3", "%s/%s" % (RT, ATT),
     {"instance_id": ER, "route_table_id": RT, "attachment_id": ATT}, "POST", "er",
     "/v3/{project_id}/enterprise-router/%s/route-tables/%s/disable-propagations" % (ER, RT)),
    ("opentelekomcloud_er_static_route_v3", "a" * 32, {"route_table_id": RT}, "DELETE", "er",
     "/v3/{project_id}/enterprise-router/route-tables/%s/static-routes/%s" % (RT, "a" * 32)),
    ("opentelekomcloud_identity_group_v3", GROUP, {}, "DELETE", "iam", "/v3/groups/%s" % GROUP),
    ("opentelekomcloud_identity_role_assignment_v3", "%s/%s/%s" % ("d" * 32, GROUP, ROLE),
     {"group_id": GROUP, "role_id": ROLE}, "DELETE", "iam",
     "/v3/domains/{domain_id}/groups/%s/roles/%s" % (GROUP, ROLE)),
    ("opentelekomcloud_identity_role_assignment_v3", "%s/%s/%s" % (P_DE, GROUP, ROLE),
     {"group_id": GROUP, "role_id": ROLE, "project_id": P_DE}, "DELETE", "iam",
     "/v3/projects/%s/groups/%s/roles/%s" % (P_DE, GROUP, ROLE)),
    ("opentelekomcloud_identity_agency_v3", "b" * 32, {}, "DELETE", "iam", "/v3.0/OS-AGENCY/agencies/%s" % ("b" * 32)),
    ("opentelekomcloud_kms_key_v1", KEY, {}, "POST", "kms", "/v1.0/{project_id}/kms/schedule-key-deletion"),
    ("opentelekomcloud_cts_tracker_v3", "system", {"tracker_name": "system"}, "DELETE", "cts",
     "/v3/{project_id}/trackers"),
    ("opentelekomcloud_enterprise_project_v1", EP, {}, "POST", "eps", "/v1.0/enterprise-projects/%s/action" % EP),
    ("opentelekomcloud_enterprise_vpn_gateway_v5", "c" * 32, {}, "DELETE", "vpn",
     "/v5/{project_id}/vpn-gateways/%s" % ("c" * 32)),
    ("opentelekomcloud_enterprise_vpn_customer_gateway_v5", "e" * 32, {}, "DELETE", "vpn",
     "/v5/{project_id}/customer-gateways/%s" % ("e" * 32)),
    ("opentelekomcloud_enterprise_vpn_connection_v5", "f" * 32, {}, "DELETE", "vpn",
     "/v5/{project_id}/vpn-connection/%s" % ("f" * 32)),
]


@pytest.mark.parametrize("rtype,rid,attrs,method,service,path", NEW_TYPES)
def test_tf_the_landing_zone_types_get_their_end_action(rtype, rid, attrs, method, service, path):
    e = labtf.entry({"type": rtype, "id": rid, "address": "%s.x" % rtype, "attrs": attrs}, "eu-de", "terraform/x")
    assert e["state"] == "live" and rtype in labtf.TF_DELETES
    assert (e["delete"]["method"], e["delete"]["service"], e["delete"]["path"]) == (method, service, path)
    labtf._rows({"resources": [{"type": rtype, "id": rid, "address": "%s.x" % rtype, "attrs": attrs}]})


def test_tf_the_end_actions_name_what_they_undo_and_what_the_owner_keeps():
    def one(rtype, rid, attrs=None):
        return labtf.entry({"type": rtype, "id": rid, "address": "a.b", "attrs": attrs or {}}, "eu-de", "x")

    assoc = one("opentelekomcloud_er_association_v3", "%s/%s" % (RT, ATT),
                {"instance_id": ER, "route_table_id": RT, "attachment_id": ATT})
    assert assoc["delete"]["body"] == {"attachment_id": ATT} and assoc["delete"]["check"] == "absent"
    assert assoc["delete"]["read"]["path"].endswith("/route-tables/%s/associations" % RT)
    no_att = one("opentelekomcloud_er_association_v3", "%s/%s" % (RT, ATT), {"instance_id": ER, "route_table_id": RT})
    assert no_att["state"] == "unrecorded"
    tracker = one("opentelekomcloud_cts_tracker_v3", "system", {"tracker_name": "system"})
    assert tracker["delete"]["query"] == {"tracker_name": "system", "tracker_type": "system"}
    key = one("opentelekomcloud_kms_key_v1", KEY)
    assert key["delete"]["body"]["key_id"] == KEY and key["delete"]["check"] == "kms"
    assert key["kept_if"] == "done" and "owner's word of 2026-12-09" in key["kept_word"]
    ep = one("opentelekomcloud_enterprise_project_v1", EP)
    assert ep["delete"]["body"] == {"action": "disable"} and ep["delete"]["scope"] == "domain"
    assert ep["kept_if"] == "done" and "disabled" in ep["kept_word"]
    worm = one("opentelekomcloud_obs_bucket", "%s-worm" % PROJECT, {"worm": "true"})
    assert worm["kept_if"] == "failed" and "WORM" in worm["kept_word"]
    assert "kept_word" not in one("opentelekomcloud_obs_bucket", "%s-logs" % PROJECT)
    assert labterraform._attrs({"worm_policy": [{"years": 1}], "bucket": "x"}) == {"bucket": "x", "worm": "true"}
    plan = _plan(_resource("opentelekomcloud_cts_tracker_v3", "system", tags=None))
    assert labterraform.plan_check(plan, PROJECT, [], sorted(labtf.TF_DELETES)) == []


def test_tf_the_end_keeps_the_key_the_project_and_the_worm_bucket_by_the_owners_word(project, fake, capsys,
                                                                                     monkeypatch):
    from awb.tcp import labadmin

    folder, tf = project
    bucket = "%s-worm" % PROJECT
    rows = [("opentelekomcloud_kms_key_v1.k", "opentelekomcloud_kms_key_v1", KEY, None),
            ("opentelekomcloud_enterprise_project_v1.ep", "opentelekomcloud_enterprise_project_v1", EP, None),
            ("opentelekomcloud_obs_bucket.worm", "opentelekomcloud_obs_bucket", bucket,
             {"bucket": bucket, "worm_policy": [{"days": 1}]}),
            ("opentelekomcloud_er_instance_v3.er", "opentelekomcloud_er_instance_v3", ER, None)]
    (tf / "plan.json").write_text(json.dumps(_plan(
        _resource("opentelekomcloud_kms_key_v1", "%s-key" % PROJECT),
        _resource("opentelekomcloud_enterprise_project_v1", "%s-ep" % PROJECT, tags=None),
        _resource("opentelekomcloud_obs_bucket", "%s-worm" % PROJECT, extra={"bucket": bucket}),
        _resource("opentelekomcloud_er_instance_v3", "%s-er" % PROJECT))), encoding="utf-8")
    (tf / "state.json").write_text(json.dumps(_state(*rows)), encoding="utf-8")
    (tf / "fail.json").write_text(json.dumps({"destroy": True}), encoding="utf-8")
    er_path = "/v3/%s/enterprise-router/instances/%s" % (P_DE, ER)
    fake.store[er_path] = {"id": ER}
    real = labadmin._read_gone
    reads = []

    def read_gone(svc, signer, run_id, d):
        reads.append(d.get("check"))
        if d.get("check") in ("kms", "eps"):
            return True, 200                    # the key pending deletion, the project disabled
        if d.get("service") == "obs":
            return False, 200                   # the WORM bucket answers: its locked objects keep it
        return real(svc, signer, run_id, d)

    monkeypatch.setattr(labadmin, "_read_gone", read_gone)
    assert labclient.run_main(["start", "--tenant", LAB]) == 0
    assert labclient.run_main(["terraform", "apply", "terraform/landing-zone"]) == 0
    capsys.readouterr()
    assert labclient.run_main(["end"]) == 0
    out = capsys.readouterr().out
    assert "failed 0, kept 3" in out and "removed 1" in out
    assert "kept     terraform kms keys %s: pending deletion, kept by the owner's word of 2026-12-09" % KEY in out
    assert "kept     terraform eps enterprise-projects %s: disabled, kept by the owner's word" % EP in out
    assert "kept     terraform obs bucket %s: a WORM bucket, kept by the owner's word" % bucket in out
    assert er_path in fake.deleted and "kms" in reads and "eps" in reads
    log = _log(folder)
    assert "kept terraform kms keys %s: pending deletion, kept by the owner's word of 2026-12-09" % KEY in log
