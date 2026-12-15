"""Asks of tcp-bqxi of 2026-12-15 (-13, -16, -17, -18): a plan imports a VPC, a subnet, a security group or rule or an
OBS bucket the open run made (by a call or by Terraform) and updates it in place, the end deletes it once; a plan
leaves its masked JSON in DIR/.awb-plan.json; an apply -refresh-only changes the state only; a proof read that meets
a rate limit leaves the record unproven for now and `record` reads it again; `awb lab run terraform import DIR
ADDRESS ID` imports by the same rule. The IAM and the API are the stand-in of tests/test_lr_lab_runs.py, terraform
the fake script of tests/test_lab_terraform.py with an import. Every name and id is invented.
"""
from __future__ import annotations

import json
import os
import sys

import pytest

from awb import labclient, labterraform, labtfexec
from awb.tcp import labadmin, labtf
from tests.test_keys import calls_logged_here, no_waiting  # noqa: F401
from tests.test_lab_terraform import FAKE_TERRAFORM, VPC, _plan, _resource, _seen, _state, project  # noqa: F401
from tests.test_lab_tf_unit import _req
from tests.test_lr_lab_runs import LAB, P_DE, PROJECT, fake, lab_call, run_op, session, svc  # noqa: F401

VPC_T = "opentelekomcloud_vpc_v1"
SUBNET_T = "opentelekomcloud_vpc_subnet_v1"
SG3_T = "opentelekomcloud_vpc_secgroup_v3"
SG2_T = "opentelekomcloud_networking_secgroup_v2"
RULE3_T = "opentelekomcloud_vpc_secgroup_rule_v3"
BUCKET_T = "opentelekomcloud_obs_bucket"
GROUP_T = "opentelekomcloud_identity_group_v3"
TYPES = sorted(labtf.TF_DELETES)
SUB = "%08x-2222-4222-8222-%012x" % (0xa02, 0xa02)
SG = "%08x-3333-4333-8333-%012x" % (0xa03, 0xa03)
RULE = "%08x-4444-4444-8444-%012x" % (0xa04, 0xa04)
OTHER = "%08x-5555-4555-8555-%012x" % (0xa05, 0xa05)
BUCKET = "%s-state" % PROJECT


def _import(rtype, rid, actions=("update",), after=None):
    change = _resource(rtype, "%s-lz" % PROJECT, rid, tags=None, actions=actions, extra=after)
    change["change"]["importing"] = {"id": rid}
    return change


def _live(service, path, **extra):
    return dict({"label": "x", "state": "live", "delete": {"method": "DELETE", "service": service, "path": path}},
                **extra)


def _record(svc, run):  # noqa: F811
    return next(r for r in labadmin.load_runs(svc.paths_fn()) if r["id"] == run)


# ---------------------------------------------------------------- part 1: the network and the bucket


def test_the_service_lists_network_and_bucket_creates_of_a_call_by_their_import_id():
    run = {"created": [
        _live("vpc", "/v1/%s/vpcs/%s" % (P_DE, VPC)),
        _live("vpc", "/v1/%s/vpcs/%s/subnets/%s" % (P_DE, VPC, SUB)),
        _live("vpc", "/v1/%s/security-groups/%s" % (P_DE, SG)),
        _live("vpc", "/v3/%s/vpc/security-group-rules/%s" % (P_DE, RULE)),
        _live("obs", "/%s" % BUCKET),
        _live("obs", "/%s/an/object" % BUCKET),                                 # an object is no bucket
        dict(_live("vpc", "/v1/%s/vpcs/%s" % (P_DE, OTHER)), state="removed"),  # gone already
        _live("vpc", "/v1/%s/vpcs/%s" % (P_DE, OTHER), tf_type=VPC_T, tf_id=OTHER, tf_released="terraform/a"),
    ]}
    got = labtf.importable(run)
    assert got[VPC_T] == sorted([VPC, OTHER]) and got[SUBNET_T] == [SUB]
    # a group made by the v1 form is the one of both security group types; a rule of the v3 form is one of v3
    assert got[SG3_T] == [SG] and got[SG2_T] == [SG] and got[RULE3_T] == [RULE]
    assert got[BUCKET_T] == [BUCKET]
    assert labtf.import_id(VPC_T, {"method": "GET", "service": "vpc", "path": "/v1/p/vpcs/%s" % VPC}) is None
    assert labtf.import_id("opentelekomcloud_compute_instance_v2",
                           {"method": "DELETE", "service": "ecs", "path": "/v2.1/p/servers/%s" % VPC}) is None


def test_a_plan_imports_a_network_or_bucket_create_of_the_run_and_updates_it_in_place():
    imp = {VPC_T: [VPC], SUBNET_T: [SUB], SG3_T: [SG], SG2_T: [SG], RULE3_T: [RULE], BUCKET_T: [BUCKET]}
    plan = _plan(_import(VPC_T, VPC, after={"description": "lz"}), _import(SUBNET_T, SUB),
                 _import(SG3_T, SG, actions=("no-op",)), _import(RULE3_T, RULE, actions=("no-op",)),
                 _import(BUCKET_T, BUCKET, after={"bucket": BUCKET}))
    assert labterraform.plan_check(plan, PROJECT, [], TYPES, importable=imp) == []
    assert labterraform.plan_check(_plan(_import(SG2_T, SG)), PROJECT, [], TYPES, importable=imp) == []

    def text(change, imp=imp, recorded=()):
        return " ".join(labterraform.plan_check(_plan(change), PROJECT, list(recorded), TYPES, importable=imp))
    # an id the run did not make, an id of another type and no list stay refused
    assert "an import adopts a resource the run did not make" in text(_import(VPC_T, OTHER))
    assert "an import adopts" in text(_import(SUBNET_T, VPC))
    assert "an import adopts" in text(_import(BUCKET_T, "%s-foreign" % PROJECT))
    assert "an import adopts" in text(_import(VPC_T, VPC), imp=None)
    # a type outside the list stays refused whatever the list says
    ecs = "opentelekomcloud_compute_instance_v2"
    assert "an import adopts" in text(_import(ecs, VPC), imp={ecs: [VPC]})
    # an imported resource is never deleted or replaced, even when the run recorded it from Terraform
    for actions in (("delete", "create"), ("create", "delete"), ("delete",)):
        assert "never deleted or replaced" in text(_import(VPC_T, VPC, actions=actions), recorded=[VPC])


def test_a_plan_import_of_a_group_keeps_its_rule_and_another_type_stays_refused():
    """Replaces test_an_import_of_a_live_create_of_the_run_is_allowed_with_its_update_in_place of
    tests/test_lab_tf_import_1215.py: its line that a VPC is no import type pinned the list before ask
    2026-12-15-tcp-bqxi-16. The rest holds as there, with a type that stays outside the list."""
    group, other = "%032x" % 0x811, "%032x" % 0x812
    idp_t, idp = "opentelekomcloud_identity_provider", "%s-idp" % PROJECT
    importable = {GROUP_T: [group], idp_t: [idp]}
    ok = labterraform.plan_check(_plan(_import(GROUP_T, group, after={"description": "ops"}),
                                       _import(idp_t, idp, after={"mapping_rules": "[]"})),
                                 PROJECT, [], TYPES, importable=importable)
    assert ok == []

    def text(change, recorded=(), imp=importable):
        return " ".join(labterraform.plan_check(_plan(change), PROJECT, list(recorded), TYPES, importable=imp))
    assert "an import adopts a resource the run did not make" in text(_import(GROUP_T, other))
    assert "an import adopts" in text(_import(idp_t, "%s-foreign" % PROJECT))
    assert "an import adopts" in text(_import(GROUP_T, group), imp=None)
    assert "an import adopts" in text(_import(idp_t, group))
    for outside in ("opentelekomcloud_compute_instance_v2", "opentelekomcloud_networking_secgroup_rule_v2",
                    "opentelekomcloud_obs_bucket_object"):
        assert "an import adopts" in text(_import(outside, group), imp={outside: [group]})
    assert "did not record" in text(_resource(GROUP_T, "%s-x" % PROJECT, other, tags=None, actions=("update",)))
    assert "did not record" in text(_import(GROUP_T, group, actions=("delete", "create")))
    ep = "%08x-7777-4777-8777-%012x" % (0x813, 0x813)
    assert text(_import("opentelekomcloud_enterprise_project_v1", ep), recorded=[ep], imp={}) == ""


def test_an_imported_vpc_of_a_call_becomes_the_record_of_terraform_and_goes_once(session, fake):  # noqa: F811
    svc, uid = session
    run = run_op(svc, uid, "start")["run"]
    made = lab_call(svc, uid, "POST", "vpc", "/v1/{project_id}/vpcs", run, body={"vpc": {"name": "%s-lz" % PROJECT}})
    vid = made["data"]["vpc"]["id"]
    cred = run_op(svc, uid, "credential", run=run, resources=[VPC_T], data=[])
    assert cred["ok"] and cred["importable"] == {VPC_T: [vid]}
    row = {"type": VPC_T, "id": vid, "address": "%s.lz" % VPC_T, "attrs": {}}
    for _ in range(2):
        assert run_op(svc, uid, "terraform", run=run, step="applied", dir="terraform/lz", resources=[row])["ok"]
    rec = _record(svc, run)
    assert len(rec["created"]) == 1
    c = rec["created"][0]
    assert (c["n"], c["state"], c["tf_type"], c["tf_id"], c["tf_dir"]) == (1, "live", VPC_T, vid, "terraform/lz")
    assert "imported into terraform/lz" in c["adopted"]
    fake.deleted.clear()
    ended = run_op(svc, uid, "end")
    assert ended["ok"] and ended["failed"] == [], ended
    assert fake.deleted == ["/v1/%s/vpcs/%s" % (P_DE, vid)]


def test_a_v1_security_group_of_a_call_imported_as_v3_keeps_one_record(session, fake):  # noqa: F811
    svc, uid = session
    run = run_op(svc, uid, "start")["run"]
    made = lab_call(svc, uid, "POST", "vpc", "/v1/{project_id}/security-groups", run,
                    body={"security_group": {"name": "%s-sg" % PROJECT}})
    gid = made["data"]["security-group"]["id"]            # the stand-in answers by the last segment
    assert run_op(svc, uid, "credential", run=run, resources=[SG3_T], data=[])["importable"][SG3_T] == [gid]
    row = {"type": SG3_T, "id": gid, "address": "%s.sg" % SG3_T, "attrs": {}}
    assert run_op(svc, uid, "terraform", run=run, step="applied", dir="terraform/lz", resources=[row])["ok"]
    rec = _record(svc, run)
    assert len(rec["created"]) == 1 and rec["created"][0]["tf_type"] == SG3_T
    v3 = "/v3/%s/vpc/security-groups/%s" % (P_DE, gid)
    assert rec["created"][0]["delete"]["path"].endswith("/vpc/security-groups/%s" % gid)
    fake.store[v3] = {"id": gid}
    fake.deleted.clear()
    ended = run_op(svc, uid, "end")
    assert ended["ok"] and ended["failed"] == [] and fake.deleted == [v3], ended


def test_a_create_of_another_run_stays_out_of_the_import_list(session, fake):  # noqa: F811
    svc, uid = session
    first = run_op(svc, uid, "start")["run"]
    lab_call(svc, uid, "POST", "vpc", "/v1/{project_id}/vpcs", first, body={"vpc": {"name": "%s-a" % PROJECT}})
    assert run_op(svc, uid, "end")["ok"]
    second = run_op(svc, uid, "start")["run"]
    assert run_op(svc, uid, "credential", run=second, resources=[VPC_T], data=[])["importable"] == {}


def test_the_service_lists_the_live_creates_of_the_run_a_plan_may_import_with_the_network():
    """Replaces test_the_service_lists_the_live_creates_of_the_run_a_plan_may_import of
    tests/test_lab_tf_import_1215.py: it pinned that a VPC made by a call is not listed, which ask
    2026-12-15-tcp-bqxi-16 changed. The same run, the VPC listed now, a removed group still not."""
    ep_t, idp_t = "opentelekomcloud_enterprise_project_v1", "opentelekomcloud_identity_provider"
    group, gone, tf_group = "%032x" % 0x821, "%032x" % 0x822, "%032x" % 0x823
    ep = "%08x-7777-4777-8777-%012x" % (0x824, 0x824)
    idp = "%s-idp" % PROJECT
    run = {"created": [
        _live("iam", "/v3/groups/%s" % group),
        dict(_live("iam", "/v3/groups/%s" % gone), state="removed"),
        _live("iam", "/v3/OS-FEDERATION/identity_providers/%s" % idp),
        dict(_live("eps", "/v1.0/enterprise-projects/%s/action" % ep), delete={
            "method": "POST", "service": "eps", "path": "/v1.0/enterprise-projects/%s/action" % ep}),
        _live("vpc", "/v1/%s/vpcs/%s" % (P_DE, VPC)),
        _live("iam", "/v3/groups/%s" % tf_group, tf_type=GROUP_T, tf_id=tf_group),
    ]}
    assert labtf.importable(run) == {ep_t: [ep], GROUP_T: sorted([group, tf_group]), idp_t: [idp], VPC_T: [VPC]}


# ---------------------------------------------------------------- the fake terraform with import, a signed show

SHOW_PLAN = "        print(open(os.path.join(folder, files[0])).read())\n"
FAKE_MORE = FAKE_TERRAFORM.replace(SHOW_PLAN, '''        p = json.load(open(os.path.join(folder, files[0])))
        p["signed_by"] = os.environ.get("OS_ACCESS_KEY", "")
        print(json.dumps(p))
''').replace("sys.exit(0)\n", '''elif cmd == "import":
    with open(os.path.join(folder, "import-args.json"), "w") as fh:
        json.dump(rest, fh)
    addr, rid = rest[-2], rest[-1]
    st = load("terraform.tfstate.json", {})
    st.setdefault("values", {}).setdefault("root_module", {}).setdefault("resources", []).append(
        {"address": addr, "mode": "managed", "type": addr.split(".")[-2], "values": {"id": rid}})
    json.dump(st, open(os.path.join(folder, "terraform.tfstate.json"), "w"))
    print("Import successful! signed with " + os.environ.get("OS_ACCESS_KEY", "none"))
sys.exit(0)
''')
assert FAKE_MORE.count("signed_by") == 1 and "Import successful" in FAKE_MORE


@pytest.fixture
def more(project, tmp_path, monkeypatch):  # noqa: F811
    script = tmp_path / "bin" / "terraform-more"
    script.write_text(FAKE_MORE, encoding="utf-8")
    script.chmod(0o755)
    monkeypatch.setattr(labterraform, "TERRAFORM", str(script))
    return project


def _open_run(folder):
    assert labclient.run_main(["start", "--tenant", LAB]) == 0
    return (folder / "notes" / "lab-runs" / ("%s.open" % LAB)).read_text().strip()


# ---------------------------------------------------------------- part 2: the masked plan in DIR/.awb-plan.json


def test_a_plan_leaves_its_masked_json_in_the_folder_and_out_of_git(more, fake, capsys):  # noqa: F811
    folder, tf = more
    hidden = "invented-sensitive-value-7781"
    change = _resource(VPC_T, "%s-lz" % PROJECT, extra={"description": hidden, "pw": {"inner": hidden}})
    change["change"]["after_sensitive"] = {"description": True, "pw": {"inner": True}}
    plan = _plan(change)
    plan["planned_values"] = {"root_module": {"resources": [{"address": change["address"], "values": {
        "description": hidden}, "sensitive_values": {"description": True}}]},
        "outputs": {"pw": {"sensitive": True, "value": hidden}, "name": {"sensitive": False, "value": "lz"}}}
    plan["variables"] = {"pw": {"value": hidden}, "region": {"value": "eu-de"}}
    plan["configuration"]["root_module"]["variables"] = {"pw": {"sensitive": True}, "region": {}}
    (tf / "plan.json").write_text(json.dumps(plan), encoding="utf-8")
    _open_run(folder)
    assert labclient.run_main(["terraform", "plan", "terraform/landing-zone"]) == 0
    written = (tf / labterraform.PLAN_JSON).read_text(encoding="utf-8")
    got = json.loads(written)
    assert hidden not in written and written.count(labterraform.SENSITIVE) == 5
    assert got["variables"]["region"]["value"] == "eu-de" and got["planned_values"]["outputs"]["name"]["value"] == "lz"
    # the credential the show saw is masked as in the printed output
    assert got["signed_by"] == "[secret]" and not any(k in written for k in fake.creds)
    assert got["resource_changes"][0]["change"]["after"]["name"] == "%s-lz" % PROJECT
    assert labterraform.PLAN_JSON in (folder / ".gitignore").read_text(encoding="utf-8").splitlines()
    # the folder check passes over it and the unit never gets it
    assert labterraform.check_dir(tf, folder) == []
    sent = labtfexec.pack(folder, tf, [])
    assert "terraform/landing-zone/main.tf" in sent and not any(k.endswith(labterraform.PLAN_JSON) for k in sent)
    # a second plan writes it again, the .gitignore line stays one
    assert labclient.run_main(["terraform", "plan", "terraform/landing-zone"]) == 0
    assert (folder / ".gitignore").read_text(encoding="utf-8").splitlines().count(labterraform.PLAN_JSON) == 1


def test_the_masked_plan_hides_lists_drift_and_output_changes():
    plan = {"resource_drift": [{"change": {"before": {"k": ["a", "b"]}, "after": {"k": ["a", "c"]},
                                           "before_sensitive": {"k": [False, True]},
                                           "after_sensitive": {"k": [False, True]}}}],
            "output_changes": {"o": {"before": "x", "after": "y", "before_sensitive": True, "after_sensitive": False}},
            "prior_state": {"values": {"root_module": {"child_modules": [{"resources": [
                {"values": {"s": "v"}, "sensitive_values": {"s": True}}]}]}}}}
    got = labterraform.masked_plan(plan)
    assert got["resource_drift"][0]["change"]["after"] == {"k": ["a", "[sensitive]"]}
    assert got["output_changes"]["o"]["before"] == "[sensitive]" and got["output_changes"]["o"]["after"] == "y"
    assert got["prior_state"]["values"]["root_module"]["child_modules"][0]["resources"][0]["values"] == {
        "s": "[sensitive]"}
    assert plan["output_changes"]["o"]["before"] == "x"                          # the plan of the check unchanged


# ---------------------------------------------------------------- part 3: apply -- -refresh-only


def test_an_apply_refresh_only_applies_a_plan_without_resource_changes(more, capsys):  # noqa: F811
    folder, tf = more
    (tf / "plan.json").write_text(json.dumps(_plan(
        _resource(VPC_T, "%s-lz" % PROJECT, VPC, actions=("no-op",)))), encoding="utf-8")
    _open_run(folder)
    before = len(_seen(tf)) if (tf / "seen.jsonl").exists() else 0
    assert labclient.run_main(["terraform", "apply", "terraform/landing-zone", "--", "-refresh-only"]) == 0
    assert "Apply complete!" in capsys.readouterr().out
    seen = [s["cmd"] for s in _seen(tf)[before:]]
    assert seen == ["plan", "show", "apply", "show"]


def test_a_refresh_only_plan_with_a_change_and_other_flags_stay_refused(more, capsys):  # noqa: F811
    folder, tf = more
    _open_run(folder)                                       # plan.json of the fixture creates a VPC and a subnet
    assert labclient.run_main(["terraform", "apply", "terraform/landing-zone", "--", "-refresh-only"]) == 2
    out = capsys.readouterr()
    assert "a refresh-only apply changes the state alone" in out.out and "apply" not in [
        s["cmd"] for s in _seen(tf)]
    for action, flags in (("apply", ["-lock=false"]), ("apply", ["-refresh-only", "-destroy"]),
                          ("destroy", ["-refresh-only"]), ("apply", ["-target=x"])):
        assert labclient.run_main(["terraform", action, "terraform/landing-zone", "--"] + flags) == 2
        assert "refused" in capsys.readouterr().err
    assert labterraform.plan_check(_plan(_resource(VPC_T, "%s-lz" % PROJECT, VPC, actions=("update",))), PROJECT,
                                   [VPC], TYPES, refresh_only=True) != []
    assert labterraform.plan_check(_plan(), PROJECT, [], TYPES, refresh_only=True) == []


# ---------------------------------------------------------------- part 4: a rate limit proves nothing


ROLE_T = "opentelekomcloud_identity_role_v3"


def _roles(n):
    return ["%032x" % (0xd00 + i) for i in range(n)]


def test_a_rate_limited_proof_read_leaves_the_record_unproven_and_record_proves_it(session, fake, monkeypatch):  # noqa: F811
    svc, uid = session
    waits = []
    monkeypatch.setattr(labadmin.time, "sleep", lambda s: waits.append(s))
    run = run_op(svc, uid, "start")["run"]
    ids = _roles(3)
    rows = [{"type": ROLE_T, "id": i, "address": "%s.r%d" % (ROLE_T, n), "attrs": {}} for n, i in enumerate(ids)]
    assert run_op(svc, uid, "terraform", run=run, step="applied", dir="terraform/iam", resources=rows)["ok"]
    reads = []

    def limit(method, path, query, body):
        if method == "GET" and path.startswith("/v3.0/OS-ROLE/roles/"):
            reads.append(path)
            return 429, {"error_code": "IAM.0021", "error_msg": "too many requests"}
        return None
    fake.extra = limit
    done = run_op(svc, uid, "terraform", run=run, step="destroyed", dir="terraform/iam", resources=[])
    assert done["ok"] and len(done["removed"]) == 3 and len(done["unproven"]) == 3
    # each read was sent again after each wait, and IAM reads were paced
    assert len(reads) == 3 * (1 + len(labadmin.PROVE_WAITS))
    assert waits.count(1.0) == 3 and waits.count(4.0) == 3
    rec = _record(svc, run)
    assert all(c["state"] == "removed" and c.get("unproven") for c in rec["created"])
    # the limit is over: the next report of the folder (awb lab run terraform record DIR) proves them gone
    fake.extra = None
    again = run_op(svc, uid, "terraform", run=run, step="applied", dir="terraform/iam", resources=[])
    assert again["ok"] and again["unproven"] == []
    assert not any(c.get("unproven") for c in _record(svc, run)["created"])


def test_a_proof_read_that_answers_stays_unproven_and_a_server_error_is_read_again(session, fake):  # noqa: F811
    svc, uid = session
    run = run_op(svc, uid, "start")["run"]
    ids = _roles(2)
    rows = [{"type": ROLE_T, "id": i, "address": "%s.r%d" % (ROLE_T, n), "attrs": {}} for n, i in enumerate(ids)]
    assert run_op(svc, uid, "terraform", run=run, step="applied", dir="terraform/iam", resources=rows)["ok"]
    there = "/v3.0/OS-ROLE/roles/%s" % ids[0]
    fake.store[there] = {"role": {"id": ids[0]}}                 # still answers: no proof, as before
    flaky = []

    def five(method, path, query, body):
        if method == "GET" and path == "/v3.0/OS-ROLE/roles/%s" % ids[1]:
            flaky.append(path)
            return (503, {"error_msg": "busy"}) if len(flaky) == 1 else (404, {"error_msg": "not found"})
        return None
    fake.extra = five
    done = run_op(svc, uid, "terraform", run=run, step="destroyed", dir="terraform/iam", resources=[])
    assert [e["name"] for e in done["unproven"]] == ["%s.r0" % ROLE_T] and len(flaky) == 2


def test_the_end_keeps_a_rate_limited_record_unproven_instead_of_live(session, fake):  # noqa: F811
    svc, uid = session
    run = run_op(svc, uid, "start")["run"]
    rid = _roles(1)[0]
    rows = [{"type": ROLE_T, "id": rid, "address": "%s.r" % ROLE_T, "attrs": {}}]
    assert run_op(svc, uid, "terraform", run=run, step="applied", dir="terraform/iam", resources=rows)["ok"]
    fake.extra = lambda method, path, query, body: (429, {"error_msg": "limit"}) \
        if path == "/v3.0/OS-ROLE/roles/%s" % rid else None
    assert run_op(svc, uid, "terraform", run=run, step="destroyed", dir="terraform/iam", resources=[])["ok"]
    fake.deleted.clear()
    ended = run_op(svc, uid, "end")
    rec = _record(svc, run)
    c = rec["created"][0]
    assert c["state"] == "removed" and c.get("unproven") and fake.deleted == [], (ended, c)


# ---------------------------------------------------------------- part 5: awb lab run terraform import DIR ADDRESS ID


def test_the_import_command_takes_a_live_create_of_the_run_and_the_end_deletes_it_once(more, fake, svc, capsys):  # noqa: F811
    folder, tf = more
    run = _open_run(folder)
    vid = lab_call(svc, os.getuid(), "POST", "vpc", "/v1/{project_id}/vpcs", run,
                   body={"vpc": {"name": "%s-lz" % PROJECT}})["data"]["vpc"]["id"]
    capsys.readouterr()
    assert labclient.run_main(["terraform", "import", "terraform/landing-zone", "%s.lz" % VPC_T, vid]) == 0
    out = capsys.readouterr().out
    assert "Import successful! signed with [secret]" in out and "recorded #1 terraform vpc vpcs" in out
    assert json.loads((tf / "import-args.json").read_text()) == ["-input=false", "-no-color", "%s.lz" % VPC_T, vid]
    rec = _record(svc, run)
    assert len(rec["created"]) == 1 and rec["created"][0]["tf_dir"] == "terraform/landing-zone"
    assert "terraform/landing-zone" in labterraform.folders(folder, run)
    # the end destroys the folder (the fake plan deletes the VPC) and the key service deletes nothing twice
    (tf / "destroy-plan.json").write_text(json.dumps(_plan(
        _resource(VPC_T, "%s-lz" % PROJECT, vid, actions=("delete",)), kind="destroy")), encoding="utf-8")
    fake.deleted.clear()
    assert labclient.run_main(["end"]) == 0
    assert fake.deleted == ["/v1/%s/vpcs/%s" % (P_DE, vid)]


def test_the_import_command_refuses_an_id_not_of_the_run_a_type_outside_and_odd_arguments(more, capsys):  # noqa: F811
    folder, tf = more
    _open_run(folder)
    capsys.readouterr()
    before = len(_seen(tf)) if (tf / "seen.jsonl").exists() else 0
    cases = [
        (["%s.lz" % VPC_T, OTHER], "an import adopts a resource the run did not make"),
        (["opentelekomcloud_compute_instance_v2.vm", OTHER], "an import takes a resource of"),
        (["data.%s.lz" % VPC_T, OTHER], "ADDRESS is the address of one managed resource"),
        (["module.lz", OTHER], "ADDRESS is the address of one managed resource"),
        (["%s.lz" % VPC_T, "-lock=false"], "unrecognized arguments"),          # argparse takes it for a flag
        (["%s.lz" % VPC_T, "../x"], "ID is the id"),
    ]
    for args, why in cases:
        assert labclient.run_main(["terraform", "import", "terraform/landing-zone"] + args) == 2
        assert why in capsys.readouterr().err
    for argv in (["terraform", "import", "terraform/landing-zone", "%s.lz" % VPC_T],
                 ["terraform", "import", "terraform/landing-zone", "%s.lz" % VPC_T, OTHER, "--", "-lock=false"],
                 ["terraform", "state-rm", "terraform/landing-zone", "%s.lz" % VPC_T, OTHER],
                 ["terraform", "plan", "terraform/landing-zone", "%s.lz" % VPC_T, OTHER]):
        assert labclient.run_main(argv) == 2
    cmds = [s["cmd"] for s in _seen(tf)[before:]] if (tf / "seen.jsonl").exists() else []
    assert "import" not in cmds


@pytest.mark.parametrize("args,ok", [
    (["import", "-input=false", "-no-color", "opentelekomcloud_vpc_v1.lz", VPC], True),
    (["import", "-input=false", "-no-color", 'module.net.opentelekomcloud_obs_bucket.b["x"]', BUCKET], True),
    (["import", "opentelekomcloud_vpc_v1.lz", VPC], False),
    (["import", "-input=false", "-no-color", "data.opentelekomcloud_vpc_v1.lz", VPC], False),
    (["import", "-input=false", "-no-color", "module.net", VPC], False),
    (["import", "-input=false", "-no-color", "opentelekomcloud_vpc_v1.lz", "-allow-missing-config"], False),
    (["import", "-input=false", "-no-color", "opentelekomcloud_vpc_v1.lz", VPC, "x"], False),
    (["import", "-input=false", "-no-color", "-var=x=y", "opentelekomcloud_vpc_v1.lz", VPC], False),
    (["import", "-input=false", "-no-color", "opentelekomcloud_vpc_v1.lz", "a/b"], False),
])
def test_the_unit_takes_import_of_one_resource_address_and_one_id_only(args, ok):
    if ok:
        assert labtfexec._check(_req(args=args))[1] == args
    else:
        with pytest.raises(labtfexec.ExecError):
            labtfexec._check(_req(args=args))
