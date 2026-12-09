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
    (_resource("opentelekomcloud_kms_key_v1", "%s-key" % PROJECT), "cannot delete type"),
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
    assert odd["state"] == "unrecorded"
    answer = svc._call_socket({"op": "lab_run", "action": "credential", "tenant": LAB, "project": PROJECT,
                               "run": "run-20261209-120000-abcd"}, os.getuid(), caller=PROJECT)
    assert not answer["ok"] and "no open lab run" in answer["error"]
