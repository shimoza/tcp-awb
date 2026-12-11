"""Rights of the Terraform credential (dev ask 2026-12-10-tcp-bqxi-1): the security token carries a policy built from
the resource and data source types of the folder, with IAM by single actions and a Deny of users, keys and
memberships; the plan check lets a role assignment go only to a group of the run and never grant an administrator
role. Every name and id here is invented.
"""
from __future__ import annotations

import pytest

from awb import labclient, labterraform
from awb.tcp import labadmin, labtf
from tests.test_keys import calls_logged_here, no_waiting  # noqa: F401
from tests.test_lab_terraform import TAGS, _plan, _resource, project  # noqa: F401
from tests.test_lr_lab_runs import LAB, PROJECT, fake, svc  # noqa: F401

GROUP = "%032x" % 0x7fc
ROLE_OK = "%032x" % 0x7fd
ROLE_ADMIN = "%032x" % 0x7fe


def test_rights_follow_the_types_and_never_reach_users_or_keys():
    allow, refused = labtf.rights(["opentelekomcloud_vpc_v1", "opentelekomcloud_identity_group_v3",
                                   "opentelekomcloud_identity_role_assignment_v3",
                                   "opentelekomcloud_enterprise_project_v1"],
                                  ["opentelekomcloud_identity_role_v3", "opentelekomcloud_images_image_v2",
                                   "archive_file"])
    assert refused == []
    for want in ("vpc:*:*", "iam:groups:createGroup", "iam:permissions:grantRoleToGroupOnProject",
                 "iam:permissions:grantRoleToGroupOnDomain", "iam:roles:listRoles", "iam:projects:listProjectsForUser",
                 "eps:enterpriseProjects:disable", "ims:*:get*", "ims:*:list*"):
        assert want in allow
    assert not [a for a in allow if a.startswith(("iam:users", "iam:credentials", "iam:mfa", "iam:tokens", "iam:*",
                                                  "eps:*", "*"))]
    assert "iam:permissions:addUserToGroup" not in allow and "ecs:*:*" not in allow
    only_vpc, _ = labtf.rights(["opentelekomcloud_vpc_v1"], [])
    assert not [a for a in only_vpc if a.startswith(("iam:groups", "iam:permissions", "iam:roles"))]


def test_rights_refuse_a_type_the_end_cannot_delete_and_an_unknown_identity_read():
    _, refused = labtf.rights(["opentelekomcloud_identity_user_v3", "opentelekomcloud_identity_credential_v3"],
                              ["opentelekomcloud_identity_credential_v3", "http"])
    text = " ".join(refused)
    assert "resource type opentelekomcloud_identity_user_v3" in text
    assert "resource type opentelekomcloud_identity_credential_v3" in text
    assert "data source opentelekomcloud_identity_credential_v3" in text and "data source http" in text


def test_rights_the_policy_denies_users_keys_and_memberships_before_it_allows():
    pol = labtf.policy(["vpc:*:*"])
    assert pol["Version"] == "1.1"
    deny, allow = pol["Statement"]
    assert deny["Effect"] == "Deny" and allow == {"Effect": "Allow", "Action": ["vpc:*:*"]}
    for a in ("iam:users:*", "iam:credentials:*", "iam:permissions:addUserToGroup", "iam:tokens:*"):
        assert a in deny["Action"]
    for actions in list(labtf.IAM_RIGHTS.values()) + list(labtf.DATA_IAM_RIGHTS.values()):
        for a in actions:
            assert a.count(":") == 2 and "*" not in a and a not in deny["Action"]


def test_rights_the_folder_names_its_types_with_its_modules(tmp_path):
    root = tmp_path
    folder = root / "terraform" / "hub"
    mod = root / "modules" / "baseline"
    folder.mkdir(parents=True)
    mod.mkdir(parents=True)
    (folder / "main.tf").write_text(
        'resource "opentelekomcloud_vpc_v1" "hub" {\n  name = "x"\n}\n'
        '# resource "opentelekomcloud_identity_user_v3" "no" {}\n'
        '/* data "opentelekomcloud_identity_credential_v3" "no" {} */\n'
        'data "opentelekomcloud_identity_role_v3" "ro" {\n  name = "readonly"\n}\n'
        'data "archive_file" "code" {\n  type = "zip"\n}\n', encoding="utf-8")
    (mod / "iam.tf").write_text('resource "opentelekomcloud_identity_group_v3" "g" {\n  name = "x"\n}\n',
                                encoding="utf-8")
    (folder / ".terraform" / "modules").mkdir(parents=True)
    (folder / ".terraform" / "modules" / "modules.json").write_text(
        '{"Modules": [{"Key": "base", "Dir": "../../modules/baseline"}]}', encoding="utf-8")
    assert labterraform.folder_types(folder, root) == (
        ["opentelekomcloud_identity_group_v3", "opentelekomcloud_vpc_v1"],
        ["archive_file", "opentelekomcloud_identity_role_v3"])


def test_rights_the_credential_of_an_apply_carries_the_policy_of_the_folder(project, fake, monkeypatch,  # noqa: F811
                                                                            capsys):
    sent = []
    real = labadmin._Auth._security_token

    def spy(self, seconds, policy=None):
        sent.append(policy)
        return real(self, seconds, policy)
    monkeypatch.setattr(labadmin._Auth, "_security_token", spy)
    assert labclient.run_main(["start", "--tenant", LAB]) == 0
    assert labclient.run_main(["terraform", "apply", "terraform/landing-zone"]) == 0
    capsys.readouterr()
    pols = [p for p in sent if p is not None]
    assert pols and len(pols) == len(sent)
    allow = pols[-1]["Statement"][1]["Action"]
    assert "vpc:*:*" in allow and not [a for a in allow if a.startswith("iam:") and "Project" not in a]


def test_rights_the_service_refuses_a_credential_without_the_types(project, fake, capsys):  # noqa: F811
    folder, tf = project
    assert labclient.run_main(["start", "--tenant", LAB]) == 0
    capsys.readouterr()
    run = (folder / "notes" / "lab-runs" / ("%s.open" % LAB)).read_text().strip()
    before = len(fake.creds)
    base = {"op": "lab_run", "action": "credential", "tenant": LAB, "project": PROJECT, "run": run}
    for extra, word in (({}, "takes the resources types"),
                        ({"resources": ["opentelekomcloud_identity_user_v3"], "data": []}, "cannot delete it"),
                        ({"resources": [], "data": ["opentelekomcloud_identity_credential_v3"]}, "no read right")):
        answer = labclient._request(dict(base, **extra), folder)
        assert not answer["ok"] and word in answer["error"]
    assert len(fake.creds) == before                                  # IAM was never asked
    answer = labclient._request(dict(base, resources=["opentelekomcloud_vpc_v1"], data=[]), folder)
    assert answer["ok"] and answer["rights"] == ["iam:projects:listProjectsForUser", "vpc:*:*"]


def _assignment(group=None, role=None, user=None):
    rc = _resource("opentelekomcloud_identity_role_assignment_v3", "a", tags=None)
    after, unknown = {}, {}
    for key, value in (("group_id", group), ("role_id", role), ("user_id", user)):
        if value is True:
            unknown[key] = True
        elif value:
            after[key] = value
    rc["change"]["after"], rc["change"]["after_unknown"] = after, unknown
    return rc


def _with_roles(plan):
    plan["prior_state"] = {"values": {"root_module": {"resources": [
        {"address": "data.opentelekomcloud_identity_role_v3.ro", "mode": "data",
         "type": "opentelekomcloud_identity_role_v3", "values": {"id": ROLE_OK, "name": "readonly",
                                                                  "display_name": "Tenant Guest"}}],
        "child_modules": [{"resources": [
            {"address": "module.b.data.opentelekomcloud_identity_role_v3.adm", "mode": "data",
             "type": "opentelekomcloud_identity_role_v3", "values": {"id": ROLE_ADMIN, "name": "te_admin",
                                                                      "display_name": "Tenant Administrator"}}]}]}}}
    return plan


def _group():
    return _resource("opentelekomcloud_identity_group_v3", "%s-ops" % PROJECT, tags=None)


@pytest.mark.parametrize("changes,word", [
    ([_group(), _assignment(True, ROLE_ADMIN)], "administrator role te_admin"),
    ([_assignment(GROUP, ROLE_OK)], "a group this run did not make"),
    ([_assignment(True, ROLE_OK)], "its group is not one this plan makes"),
    ([_group(), _assignment(True, "%032x" % 1)], "not read by name"),
    ([_group(), _assignment(True, True)], "neither read by name nor a custom role"),
    ([_group(), _assignment(True, ROLE_OK, user="%032x" % 2)], "a role assignment to a user"),
])
def test_rights_a_role_assignment_goes_to_a_group_of_the_run_and_never_grants_admin(changes, word):
    out = labterraform.plan_check(_with_roles(_plan(*changes)), PROJECT, [], sorted(labtf.TF_DELETES))
    assert word in " ".join(out)


def test_rights_a_grant_of_the_run_passes():
    plan = _with_roles(_plan(_group(), _assignment(True, ROLE_OK)))
    assert labterraform.plan_check(plan, PROJECT, [], sorted(labtf.TF_DELETES)) == []
    plan = _with_roles(_plan(_assignment(GROUP, ROLE_OK)))
    assert labterraform.plan_check(plan, PROJECT, [GROUP], sorted(labtf.TF_DELETES)) == []


def test_rights_an_agency_or_a_custom_role_never_carries_admin_or_iam():
    agency = _resource("opentelekomcloud_identity_agency_v3", "%s-agency" % PROJECT, tags=None)
    agency["change"]["after"].update(domain_roles=["Security Administrator"],
                                     project_role=[{"project": "eu-de", "roles": ["te_admin", "KMS Administrator"]}])
    role = _resource("opentelekomcloud_identity_role_v3", "r", tags=None)
    role["change"]["after"] = {"display_name": "%s-rotate" % PROJECT,
                               "statement": [{"effect": "Allow", "action": ["kms:cmk:list", "iam:users:createUser"]},
                                             {"effect": "Allow", "action": ["*:*:*"]}]}
    out = " ".join(labterraform.plan_check(_plan(agency, role), PROJECT, [], sorted(labtf.TF_DELETES)))
    assert "the agency grants the administrator role Security Administrator, te_admin" in out
    assert "the custom role allows *:*:*, iam:users:createUser" in out
    role["change"]["after"]["statement"] = [{"effect": "Allow", "action": ["kms:cmk:list", "kms:cmk:create"]}]
    agency["change"]["after"].update(domain_roles=[], project_role=[{"project": "eu-de", "roles": ["KMS Administrator"]}])
    assert labterraform.plan_check(_plan(agency, role), PROJECT, [], sorted(labtf.TF_DELETES)) == []


def test_rights_a_custom_role_may_carry_only_the_two_oidc_key_rotation_actions():
    role = _resource("opentelekomcloud_identity_role_v3", "r", tags=None)
    rotate = ["iam:identityProviders:getOpenIDConnectConfig", "iam:identityProviders:updateOpenIDConnectConfig"]
    role["change"]["after"] = {"display_name": "%s-rotate" % PROJECT,
                               "statement": [{"effect": "Allow", "action": rotate + ["functiongraph:function:list"]}]}
    assert labterraform.plan_check(_plan(role), PROJECT, [], sorted(labtf.TF_DELETES)) == []
    for wider in ("iam:identityProviders:*", "iam:identityProviders:updateIdentityProvider",
                  "iam:identityProviders:createOpenIDConnectConfig", "iam:users:createUser"):
        role["change"]["after"]["statement"] = [{"effect": "Allow", "action": rotate + [wider]}]
        out = " ".join(labterraform.plan_check(_plan(role), PROJECT, [], sorted(labtf.TF_DELETES)))
        assert "the custom role allows %s (no IAM action" % wider in out
