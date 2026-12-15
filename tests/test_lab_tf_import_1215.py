"""Asks of tcp-bqxi of 2026-12-15: a plan imports a group or an identity provider the open run made (by a call or by
Terraform) and updates it in place; the end deletes it exactly once; `awb lab run terraform state-rm DIR ADDRESS`
takes a resource the run recorded out of the state and the end still deletes it; the end deletes an ELB IP address
group and a recorded listener may take an ip_group block. The IAM and the API are the stand-in of
tests/test_lr_lab_runs.py, terraform the fake script of tests/test_lab_terraform.py. Every name and id is invented.
"""
from __future__ import annotations

import json
import os

import pytest

from awb import labclient, labterraform, labtfexec
from awb.tcp import labadmin, labtf
from tests.test_keys import calls_logged_here, no_waiting  # noqa: F401
from tests.test_lab_terraform import STATE, SUBNET, VPC, _plan, _resource, _seen, _state, project  # noqa: F401
from tests.test_lab_tf_unit import _req
from tests.test_lr_lab_runs import LAB, P_DE, PROJECT, fake, lab_call, run_op, session, svc  # noqa: F401

GROUP_T = "opentelekomcloud_identity_group_v3"
IDP_T = "opentelekomcloud_identity_provider"
EP_T = "opentelekomcloud_enterprise_project_v1"
IPGROUP_T = "opentelekomcloud_lb_ipgroup_v3"
LISTENER_T = "opentelekomcloud_lb_listener_v3"
IDP = "%s-idp" % PROJECT
IPGROUP = "%08x-9999-4999-8999-%012x" % (0x815, 0x815)
LISTENER = "%08x-aaaa-4aaa-8aaa-%012x" % (0x816, 0x816)
TYPES = sorted(labtf.TF_DELETES)


def _import(rtype, rid, actions=("update",), after=None):
    change = _resource(rtype, "%s-ops" % PROJECT, rid, tags=None, actions=actions, extra=after)
    change["change"]["importing"] = {"id": rid}
    return change


def _record(svc, run):  # noqa: F811
    return next(r for r in labadmin.load_runs(svc.paths_fn()) if r["id"] == run)


# ---------------------------------------------------------------- ask 1: the plan check of an import


def test_an_import_of_a_live_create_of_the_run_is_allowed_with_its_update_in_place():
    group, other = "%032x" % 0x811, "%032x" % 0x812
    importable = {GROUP_T: [group], IDP_T: [IDP]}
    ok = labterraform.plan_check(_plan(_import(GROUP_T, group, after={"description": "ops"}),
                                       _import(IDP_T, IDP, after={"mapping_rules": "[]"})),
                                 PROJECT, [], TYPES, importable=importable)
    assert ok == []
    assert labterraform.plan_check(_plan(_import(GROUP_T, group, actions=("no-op",))), PROJECT, [], TYPES,
                                   importable=importable) == []

    def text(change, recorded=(), imp=importable):
        return " ".join(labterraform.plan_check(_plan(change), PROJECT, list(recorded), TYPES, importable=imp))
    # an id the run did not make (also of an identity provider) and no list at all
    assert "an import adopts a resource the run did not make" in text(_import(GROUP_T, other))
    assert "an import adopts" in text(_import(IDP_T, "%s-foreign" % PROJECT))
    assert "an import adopts" in text(_import(GROUP_T, group), imp=None)
    # the id of a group of the run is no id of an identity provider; a type outside the list stays refused
    assert "an import adopts" in text(_import(IDP_T, group))
    vpc = "opentelekomcloud_vpc_v1"
    assert "an import adopts" in text(_import(vpc, group), imp={vpc: [group]})
    # an unimported update of another group and a delete of the imported one stay refused
    assert "did not record" in text(_resource(GROUP_T, "%s-x" % PROJECT, other, tags=None, actions=("update",)))
    assert "did not record" in text(_import(GROUP_T, group, actions=("delete", "create")))
    # the enterprise project keeps its rule: an id the run recorded from Terraform
    ep = "%08x-7777-4777-8777-%012x" % (0x813, 0x813)
    assert text(_import(EP_T, ep), recorded=[ep], imp={}) == ""


def test_the_service_lists_the_live_creates_of_the_run_a_plan_may_import():
    group, gone, tf_group = "%032x" % 0x821, "%032x" % 0x822, "%032x" % 0x823
    ep = "%08x-7777-4777-8777-%012x" % (0x824, 0x824)
    run = {"created": [
        {"label": "iam groups", "state": "live", "delete": {"method": "DELETE", "service": "iam",
                                                            "path": "/v3/groups/%s" % group}},
        {"label": "iam groups", "state": "removed", "delete": {"method": "DELETE", "service": "iam",
                                                               "path": "/v3/groups/%s" % gone}},
        {"label": "iam identity_providers", "state": "live",
         "delete": {"method": "DELETE", "service": "iam", "path": "/v3/OS-FEDERATION/identity_providers/%s" % IDP}},
        {"label": "eps enterprise-projects", "state": "live",
         "delete": {"method": "POST", "service": "eps", "path": "/v1.0/enterprise-projects/%s/action" % ep}},
        {"label": "vpc vpcs", "state": "live", "delete": {"method": "DELETE", "service": "vpc",
                                                          "path": "/v1/%s/vpcs/%s" % (P_DE, VPC)}},
        {"label": "terraform iam groups", "state": "live", "tf_type": GROUP_T, "tf_id": tf_group,
         "delete": {"method": "DELETE", "service": "iam", "path": "/v3/groups/%s" % tf_group}},
    ]}
    assert labtf.importable(run) == {EP_T: [ep], GROUP_T: sorted([group, tf_group]), IDP_T: [IDP]}


def test_an_imported_create_of_a_call_becomes_the_record_of_terraform_and_goes_once(session, fake):  # noqa: F811
    svc, uid = session
    run = run_op(svc, uid, "start")["run"]
    made = lab_call(svc, uid, "POST", "iam", "/v3/groups", run, body={"group": {"name": "%s-ops" % PROJECT}})
    gid = made["data"]["group"]["id"]
    cred = run_op(svc, uid, "credential", run=run, resources=[GROUP_T], data=[])
    assert cred["ok"] and cred["importable"] == {GROUP_T: [gid]} and gid not in cred["recorded"]
    row = {"type": GROUP_T, "id": gid, "address": "%s.ops" % GROUP_T, "attrs": {}}
    for _ in range(2):                                                  # a second report adds nothing either
        answer = run_op(svc, uid, "terraform", run=run, step="applied", dir="terraform/iam", resources=[row])
        assert answer["ok"]
    rec = _record(svc, run)
    groups = [c for c in rec["created"] if "/v3/groups/" in c["delete"]["path"]]
    assert len(groups) == 1 and len(rec["created"]) == 1
    g = groups[0]
    assert (g["n"], g["state"], g["tf_type"], g["tf_id"], g["tf_dir"]) == (1, "live", GROUP_T, gid, "terraform/iam")
    assert g["label"] == "terraform iam groups" and "imported into terraform/iam" in g["adopted"]
    assert gid in run_op(svc, uid, "credential", run=run, resources=[GROUP_T], data=[])["recorded"]
    fake.deleted.clear()
    ended = run_op(svc, uid, "end")
    assert ended["ok"] and ended["failed"] == [], ended
    assert fake.deleted == ["/v3/groups/%s" % gid]


def test_an_import_by_the_client_runs_and_the_end_deletes_it_once(project, fake, svc, capsys):  # noqa: F811
    folder, tf = project
    assert labclient.run_main(["start", "--tenant", LAB]) == 0
    run = (folder / "notes" / "lab-runs" / ("%s.open" % LAB)).read_text().strip()
    gid = lab_call(svc, os.getuid(), "POST", "iam", "/v3/groups", run,
                   body={"group": {"name": "%s-ops" % PROJECT}})["data"]["group"]["id"]
    (tf / "main.tf").write_text('provider "opentelekomcloud" {\n  region = "eu-de"\n}\n'
                                'resource "%s" "ops" {\n  name = "%s-ops"\n}\n' % (GROUP_T, PROJECT), encoding="utf-8")
    (tf / "plan.json").write_text(json.dumps(_plan(_import(GROUP_T, gid, after={"description": "ops"}))),
                                  encoding="utf-8")
    (tf / "state.json").write_text(json.dumps(_state(("%s.ops" % GROUP_T, GROUP_T, gid, None))), encoding="utf-8")
    (tf / "destroy-plan.json").write_text(json.dumps(_plan(
        _resource(GROUP_T, "%s-ops" % PROJECT, gid, tags=None, actions=("delete",)), kind="destroy")),
        encoding="utf-8")
    assert labclient.run_main(["terraform", "apply", "terraform/landing-zone"]) == 0
    assert "recorded #1 terraform iam groups" in capsys.readouterr().out
    fake.deleted.clear()
    assert labclient.run_main(["end"]) == 0
    assert fake.deleted == ["/v3/groups/%s" % gid]
    assert "created 1, removed 1, failed 0" in capsys.readouterr().out
    other = "%032x" % 0x8ff
    (tf / "plan.json").write_text(json.dumps(_plan(_import(GROUP_T, other))), encoding="utf-8")
    assert labclient.run_main(["start", "--tenant", LAB]) == 0
    assert labclient.run_main(["terraform", "apply", "terraform/landing-zone"]) == 2
    assert "an import adopts a resource the run did not make" in capsys.readouterr().out


# ---------------------------------------------------------------- ask 2: state-rm


def test_state_rm_keeps_the_record_live_and_the_end_deletes_it(session, fake):  # noqa: F811
    svc, uid = session
    run = run_op(svc, uid, "start")["run"]
    rows = [{"type": "opentelekomcloud_vpc_v1", "id": VPC, "address": "opentelekomcloud_vpc_v1.lz", "attrs": {}}]
    assert run_op(svc, uid, "terraform", run=run, step="applied", dir="terraform/lz", resources=rows)["ok"]
    refused = run_op(svc, uid, "terraform", run=run, step="state-rm", dir="terraform/lz",
                     address="opentelekomcloud_vpc_v1.other", type="opentelekomcloud_vpc_v1", id="b" * 32)
    assert not refused["ok"] and "state-rm takes only a resource this run recorded" in refused["error"]
    done = run_op(svc, uid, "terraform", run=run, step="state-rm", dir="terraform/lz",
                  address="opentelekomcloud_vpc_v1.lz", type="opentelekomcloud_vpc_v1", id=VPC)
    assert done["ok"] and done["kept"]["state"] == "live"
    # the destroy of the folder no longer holds it: the record stays live, the end deletes it by REST
    assert run_op(svc, uid, "terraform", run=run, step="destroyed", dir="terraform/lz", resources=[])["ok"]
    rec = _record(svc, run)
    assert len(rec["created"]) == 1 and rec["created"][0]["state"] == "live"
    assert "tf_dir" not in rec["created"][0] and rec["created"][0]["tf_released"] == "terraform/lz"
    path = "/v1/%s/vpcs/%s" % (P_DE, VPC)
    fake.store[path] = {"id": VPC}
    fake.deleted.clear()
    ended = run_op(svc, uid, "end")
    assert ended["ok"] and ended["failed"] == [] and fake.deleted == [path], ended


def test_an_import_into_another_folder_gives_the_record_that_folder(session, fake):  # noqa: F811
    svc, uid = session
    run = run_op(svc, uid, "start")["run"]
    rows = [{"type": "opentelekomcloud_vpc_v1", "id": VPC, "address": "opentelekomcloud_vpc_v1.lz", "attrs": {}}]
    assert run_op(svc, uid, "terraform", run=run, step="applied", dir="terraform/a", resources=rows)["ok"]
    assert run_op(svc, uid, "terraform", run=run, step="state-rm", dir="terraform/a",
                  address="opentelekomcloud_vpc_v1.lz", type="opentelekomcloud_vpc_v1", id=VPC)["ok"]
    assert run_op(svc, uid, "terraform", run=run, step="applied", dir="terraform/b", resources=rows)["ok"]
    rec = _record(svc, run)
    assert len(rec["created"]) == 1 and rec["created"][0]["tf_dir"] == "terraform/b"
    assert "tf_released" not in rec["created"][0]


def _states(tf, *rows):
    (tf / "terraform.tfstate.json").write_text(json.dumps(_state(*rows)), encoding="utf-8")


def test_the_client_state_rm_runs_only_for_a_recorded_address(project, fake, svc, capsys):  # noqa: F811
    folder, tf = project
    assert labclient.run_main(["start", "--tenant", LAB]) == 0
    assert labclient.run_main(["terraform", "apply", "terraform/landing-zone"]) == 0
    _states(tf, ("opentelekomcloud_vpc_v1.lz", "opentelekomcloud_vpc_v1", VPC, None),
            ("opentelekomcloud_vpc_subnet_v1.lz", "opentelekomcloud_vpc_subnet_v1", SUBNET, {"vpc_id": VPC}),
            ("opentelekomcloud_vpc_v1.other", "opentelekomcloud_vpc_v1", "c" * 32, None))
    capsys.readouterr()
    before = len(_seen(tf))
    # an address of the state the run did not record, one the state lacks, a data source and a module
    assert labclient.run_main(["terraform", "state-rm", "terraform/landing-zone", "opentelekomcloud_vpc_v1.other"]) == 2
    assert "state-rm takes only a resource this run recorded" in capsys.readouterr().err
    assert labclient.run_main(["terraform", "state-rm", "terraform/landing-zone", "opentelekomcloud_vpc_v1.gone"]) == 2
    assert "holds no resource" in capsys.readouterr().err
    for bad in ("data.opentelekomcloud_vpc_v1.x", "module.lz", "-lock=false"):
        assert labclient.run_main(["terraform", "state-rm", "terraform/landing-zone", bad]) == 2
    assert labclient.run_main(["terraform", "state-rm", "terraform/landing-zone"]) == 2
    assert labclient.run_main(["terraform", "plan", "terraform/landing-zone", "opentelekomcloud_vpc_v1.lz"]) == 2
    assert "state" not in [s["cmd"] for s in _seen(tf)[before:]]
    assert labclient.run_main(["terraform", "state-rm", "terraform/landing-zone", "opentelekomcloud_vpc_v1.lz"]) == 0
    assert "kept #1 terraform vpc vpcs" in capsys.readouterr().out
    assert [s["cmd"] for s in _seen(tf)[before:]][-1] == "state"
    run = (folder / "notes" / "lab-runs" / ("%s.open" % LAB)).read_text().strip()
    vpc = next(c for c in _record(svc, run)["created"] if c.get("tf_id") == VPC)
    assert vpc["state"] == "live" and vpc["tf_released"] == "terraform/landing-zone" and "tf_dir" not in vpc


@pytest.mark.parametrize("args,ok", [
    (["state", "rm", "opentelekomcloud_vpc_v1.lz"], True),
    (["state", "rm", 'module.net.opentelekomcloud_lb_listener_v3.l["a b"]'], True),
    (["state", "rm", "data.opentelekomcloud_vpc_v1.lz"], False),
    (["state", "rm", "module.net"], False),
    (["state", "rm", "-lock=false"], False),
    (["state", "rm", "opentelekomcloud_vpc_v1.a", "opentelekomcloud_vpc_v1.b"], False),
    (["state", "mv", "opentelekomcloud_vpc_v1.a", "opentelekomcloud_vpc_v1.b"], False),
    (["state", "rm"], False),
])
def test_the_unit_takes_state_rm_of_one_resource_address_only(args, ok):
    if ok:
        assert labtfexec._check(_req(args=args))[1] == args
    else:
        with pytest.raises(labtfexec.ExecError):
            labtfexec._check(_req(args=args))


# ---------------------------------------------------------------- ask 3: the ELB IP address group


def test_the_end_deletes_an_ip_address_group_and_reads_it_gone():
    row = labtf._rows({"resources": [{"type": IPGROUP_T, "id": IPGROUP, "address": "%s.allow" % IPGROUP_T,
                                      "attrs": {}}]})[0]
    e = labtf.entry(row, "eu-de", "terraform/lb")
    path = "/v3/{project_id}/elb/ipgroups/%s" % IPGROUP
    assert e["state"] == "live" and e["label"] == "terraform elb ipgroups"
    assert (e["delete"]["method"], e["delete"]["service"], e["delete"]["path"]) == ("DELETE", "elb", path)
    assert labadmin._read_path(e["delete"]) == path                     # the proof: GET of the same path, 404
    allow, refused = labtf.rights([IPGROUP_T, LISTENER_T], [])
    assert refused == [] and "elb:*:*" in allow


def test_a_recorded_listener_takes_an_ip_group_block_of_a_new_group():
    group = _resource(IPGROUP_T, "%s-allow" % PROJECT, tags=None,
                      extra={"ip_list": [{"ip": "192.0.2.0/24"}]})

    def listener(blocks):
        change = _resource(LISTENER_T, "%s-https" % PROJECT, LISTENER, tags=TAGS_L, actions=("update",),
                           extra={"ip_group": blocks})
        change["change"]["after_unknown"] = {"ip_group": [{"id": True}]} if blocks else {}
        return change
    assert labterraform.plan_check(_plan(group, listener([{"enable": True, "type": "white"}])), PROJECT, [LISTENER],
                                   TYPES) == []
    assert labterraform.plan_check(_plan(listener([])), PROJECT, [LISTENER], TYPES) == []        # removed again
    refused = " ".join(labterraform.plan_check(_plan(listener([{"enable": True}])), PROJECT, [], TYPES))
    assert "did not record" in refused


TAGS_L = {"awb-project": PROJECT, "awb-expiry": "2026-12-31"}
