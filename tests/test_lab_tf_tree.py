"""The whole configuration reaches the Terraform unit and the landing zone types of its new modules have their end
(dev ask 2026-12-10-tcp-bqxi-13): a module a .tf file names but modules.json does not yet list, and a data file a
module reads with file(), go to the unit; a type without a table entry is named before any credential; a domain
setting is put back at the end to the value read before the apply. Every name and id here is invented.
"""
from __future__ import annotations

import base64
import json

import pytest

from awb import labclient, labterraform, labtfexec
from awb.labclient import LabClientError
from awb.tcp import labadmin, labtf
from tests.test_keys import calls_logged_here, no_waiting  # noqa: F401
from tests.test_lab_terraform import project  # noqa: F401
from tests.test_lr_lab_runs import LAB, PROJECT, fake, svc  # noqa: F401


def _tree(root):
    lz = root / "terraform" / "landing-zone"
    hub = root / "terraform" / "lab-10503" / "hub"
    for d in (hub, lz / "modules" / "baseline", lz / "modules" / "catalogue", lz / "modules" / "compliance",
              lz / "catalogue"):
        d.mkdir(parents=True, exist_ok=True)
    (hub / "main.tf").write_text(
        'module "base" {\n  source = "../../landing-zone/modules/baseline"\n}\n'
        'module "cat" {\n  source = "../../landing-zone/modules/catalogue"\n}\n', encoding="utf-8")
    (lz / "modules" / "baseline" / "main.tf").write_text(
        'resource "opentelekomcloud_vpc_v1" "v" {\n  name = "x"\n}\n', encoding="utf-8")
    (lz / "modules" / "catalogue" / "main.tf").write_text(
        'locals {\n  c = yamldecode(file("${path.module}/../../catalogue/controls.yaml"))\n}\n'
        'module "comp" {\n  source = "../compliance"\n}\n', encoding="utf-8")
    (lz / "modules" / "compliance" / "main.tf").write_text(
        'resource "opentelekomcloud_rms_policy_assignment_v1" "a" {\n  name = "x"\n}\n'
        'data "opentelekomcloud_rms_policy_definitions_v1" "d" {}\n', encoding="utf-8")
    (lz / "catalogue" / "controls.yaml").write_text("controls: []\n", encoding="utf-8")
    (hub / ".terraform" / "modules").mkdir(parents=True)
    (hub / ".terraform" / "modules" / "modules.json").write_text(       # written before the new modules came
        json.dumps({"Modules": [{"Key": "base", "Dir": "../../landing-zone/modules/baseline"}]}), encoding="utf-8")
    return hub, lz


def test_tree_a_module_named_in_a_tf_file_but_not_in_modules_json_is_found(tmp_path):
    hub, lz = _tree(tmp_path)
    mods = labterraform._modules(hub, tmp_path)
    assert {m.name for m in mods} == {"baseline", "catalogue", "compliance"}
    assert labterraform.folder_types(hub, tmp_path) == (
        ["opentelekomcloud_rms_policy_assignment_v1", "opentelekomcloud_vpc_v1"],
        ["opentelekomcloud_rms_policy_definitions_v1"])
    (lz / "modules" / "compliance" / "main.tf").write_text('module "x" {\n  source = "../../../../../x"\n}\n',
                                                           encoding="utf-8")
    with pytest.raises(LabClientError, match="outside the project folder"):
        labterraform._modules(hub, tmp_path)


def test_tree_the_unit_gets_the_modules_and_the_data_files_they_read(tmp_path):
    hub, lz = _tree(tmp_path)
    (lz / "notes with space.txt").write_text("left out\n", encoding="utf-8")
    files = labtfexec.pack(tmp_path, hub, labterraform.config_tree(hub, tmp_path))
    for rel in ("terraform/lab-10503/hub/main.tf", "terraform/landing-zone/modules/compliance/main.tf",
                "terraform/landing-zone/modules/catalogue/main.tf", "terraform/landing-zone/catalogue/controls.yaml"):
        assert rel in files, rel
    assert base64.b64decode(files["terraform/landing-zone/catalogue/controls.yaml"]) == b"controls: []\n"
    assert not [k for k in files if "/.terraform/" in "/" + k or " " in k]
    (hub / "odd name.tf").write_text("\n", encoding="utf-8")
    with pytest.raises(labtfexec.ExecError, match="a name the unit does not take"):
        labtfexec.pack(tmp_path, hub, labterraform.config_tree(hub, tmp_path))


def test_tree_a_type_without_a_table_entry_is_named_before_any_credential():
    allow, refused = labtf.rights(["opentelekomcloud_rds_instance_v3", "opentelekomcloud_rms_policy_assignment_v1",
                                   "opentelekomcloud_identity_login_policy_v3"],
                                  ["opentelekomcloud_rms_policy_definitions_v1"])
    assert refused == ["resource type opentelekomcloud_rds_instance_v3: the end of a run cannot delete it (ask "
                       "development to add it)"]
    assert "rms:*:*" in allow and "rms:*:get*" in allow and "iam:securitypolicies:updateLoginPolicy" in allow
    assert "iam:securitypolicies:updatePasswordPolicy" not in allow


@pytest.mark.parametrize("rtype,rid,attrs,method,service,path,extra", [
    ("opentelekomcloud_identity_provider", "%s-idp" % PROJECT, {}, "DELETE", "iam",
     "/v3/OS-FEDERATION/identity_providers/%s-idp" % PROJECT, {}),
    ("opentelekomcloud_rms_policy_assignment_v1", "a" * 24, {}, "DELETE", "rms",
     "/v1/resource-manager/domains/{domain_id}/policy-assignments/%s" % ("a" * 24), {"scope": "domain"}),
    ("opentelekomcloud_cts_event_notification_v3", "b" * 32, {}, "DELETE", "cts", "/v3/{project_id}/notifications",
     {"query": {"notification_id": "b" * 32}, "check": "absent"}),
    ("opentelekomcloud_smn_subscription_v2", "urn:smn:eu-de:%s:topic:sub1" % ("c" * 32), {}, "DELETE", "smn",
     "/v2/{project_id}/notifications/subscriptions/urn:smn:eu-de:%s:topic:sub1" % ("c" * 32), {"check": "absent"}),
])
def test_tree_the_new_types_get_their_end(rtype, rid, attrs, method, service, path, extra):
    e = labtf.entry({"type": rtype, "id": rid, "address": "%s.x" % rtype, "attrs": attrs}, "eu-de", "terraform/x")
    assert e["state"] == "live", e
    assert (e["delete"]["method"], e["delete"]["service"], e["delete"]["path"]) == (method, service, path)
    for k, v in extra.items():
        assert e["delete"][k] == v


LOGIN = labtf.SETTING_BASE + "login-policy"
RECORDER = "/v1/resource-manager/domains/{domain_id}/tracker-config"
BEFORE = {"login_policy": {"lockout_duration": 15, "login_failed_times": 5}}


class Settings:
    def __init__(self):
        self.login = json.loads(json.dumps(BEFORE))
        self.recorder = None
        self.calls = []

    def __call__(self, method, path, query, body):
        if path.endswith("/login-policy"):
            self.calls.append((method, "login"))
            if method == "PUT":
                self.login = body
                return 200, body
            return 200, self.login
        if path.endswith("/tracker-config"):
            self.calls.append((method, "recorder"))
            if method == "PUT":
                self.recorder = body
                return 200, body
            if method == "DELETE":
                self.recorder = None
                return 204, None
            return (200, self.recorder) if self.recorder else (404, {"error_msg": "none"})
        return None


def test_tree_a_domain_setting_is_put_back_at_the_end(project, fake, svc, capsys):  # noqa: F811
    folder, tf = project
    st = Settings()
    fake.extra = st
    assert labclient.run_main(["start", "--tenant", LAB]) == 0
    run = (folder / "notes" / "lab-runs" / ("%s.open" % LAB)).read_text().strip()
    base = {"op": "lab_run", "tenant": LAB, "project": PROJECT, "run": run}
    types = ["opentelekomcloud_identity_login_policy_v3", "opentelekomcloud_rms_resource_recorder_v1"]
    cred = labclient._request(dict(base, action="credential", resources=types, data=[]), folder)
    assert cred["ok"], cred
    # Terraform changes both settings, then reports them
    st.login = {"login_policy": {"lockout_duration": 60, "login_failed_times": 3}}
    st.recorder = {"channel": {"obs": {"bucket_name": "%s-rec" % PROJECT}}}
    cred = labclient._request(dict(base, action="credential", resources=types, data=[]), folder)
    record = next(r for r in labadmin.load_runs(svc.paths_fn()) if r["id"] == run)
    assert record["settings"][LOGIN]["body"] == BEFORE                       # the first read stays
    assert record["settings"][RECORDER] == {"status": 404}
    rows = [{"type": types[0], "id": "d" * 32, "address": "module.idp.%s.p" % types[0], "attrs": {}},
            {"type": types[1], "id": "d" * 32 + "r", "address": "module.c.%s.r" % types[1], "attrs": {}}]
    rep = labclient._request(dict(base, action="terraform", step="applied", dir="terraform/landing-zone",
                                  resources=rows), folder)
    assert rep["ok"] and [r["state"] for r in rep["recorded"]] == ["live", "live"], rep
    capsys.readouterr()
    assert labclient.run_main(["end"]) == 0
    assert st.login == BEFORE and st.recorder is None
    assert ("PUT", "login") in st.calls and ("DELETE", "recorder") in st.calls
    created = next(r for r in labadmin.load_runs(svc.paths_fn()) if r["id"] == run)["created"]
    assert [c["state"] for c in created if c.get("setting")] == ["removed", "removed"]


def test_tree_a_setting_that_cannot_be_read_refuses_the_credential(project, fake, svc):  # noqa: F811
    folder, tf = project
    fake.extra = lambda method, path, query, body: (500, {"error_msg": "x"}) if path.endswith("/login-policy") \
        else None
    assert labclient.run_main(["start", "--tenant", LAB]) == 0
    run = (folder / "notes" / "lab-runs" / ("%s.open" % LAB)).read_text().strip()
    before = len(fake.creds)
    answer = labclient._request({"op": "lab_run", "action": "credential", "tenant": LAB, "project": PROJECT,
                                 "run": run, "resources": ["opentelekomcloud_identity_login_policy_v3"], "data": []},
                                folder)
    assert not answer["ok"] and "cannot be read before the apply" in answer["error"]
    assert len(fake.creds) == before
