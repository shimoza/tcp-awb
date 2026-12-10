"""The inline policy of the Terraform credential stays within what IAM takes, and a refusal says why (dev asks
2026-12-10-tcp-bqxi-14 and -15: IAM answered 400 for the hub folder, the same login without a policy 201).

IAM checks every action of the policy against its register (IAM.1036) and limits a policy to 8 statements of 100
actions and 6144 characters (IAM.1028, IAM.1033, IAM.1021). Every id and key here is invented.
"""
from __future__ import annotations

import json

import pytest

from awb.tcp import labadmin, labtf
from awb.tcp.keys import Refused
from tests.test_keys import calls_logged_here, no_waiting  # noqa: F401
from tests.test_lab_terraform import project  # noqa: F401
from tests.test_lr_lab_runs import fake, svc  # noqa: F401


class IAM:
    """The securitytokens call as IAM answers it: a policy naming an action outside `registered` gets IAM.1036 for
    the first such action; one over the limits gets its code."""

    def __init__(self, unknown=(), named=True):
        self.unknown, self.named, self.policies = set(unknown), named, []

    def _security_token(self, seconds, policy=None):
        assert policy is not None, "the credential is never asked for without a policy"
        self.policies.append(json.loads(json.dumps(policy)))
        for st in policy["Statement"]:
            if len(st["Action"]) > labtf.MAX_ACTIONS:
                raise labadmin.TokenRefused("x: IAM answered HTTP 400 (IAM.1033)", 400, "IAM.1033")
            for a in st["Action"]:
                if a in self.unknown:
                    msg = "Action '%s' has not been registered." % a if self.named else "Invalid request."
                    raise labadmin.TokenRefused("the temporary key for OBS failed: IAM answered HTTP 400 (IAM.1036, "
                                                "%s)" % msg, 400, "IAM.1036")
        return ("AK", "SK", "TOKEN"), 900.0


def test_policy_a_deny_action_iam_does_not_know_is_left_out_and_named():
    iam = IAM(unknown={"iam:mfa:*", "iam:tokens:*"})
    got, shape = labtf._token(iam, 900, ["vpc:*:*", "obs:*:*"])
    assert got == ("AK", "SK", "TOKEN")
    assert shape.endswith("IAM refused and left out: iam:mfa:*, iam:tokens:*") or \
        shape.endswith("IAM refused and left out: iam:tokens:*, iam:mfa:*")
    last = iam.policies[-1]["Statement"]
    assert last[0]["Effect"] == "Deny" and "iam:users:*" in last[0]["Action"]
    assert "iam:mfa:*" not in last[0]["Action"] and last[1] == {"Effect": "Allow", "Action": ["vpc:*:*", "obs:*:*"]}
    assert len(iam.policies) == 3


def test_policy_an_unknown_allow_action_is_dropped_never_widened():
    iam = IAM(unknown={"eps:enterpriseProjects:disable"})
    allow = ["eps:enterpriseProjects:create", "eps:enterpriseProjects:disable", "vpc:*:*"]
    _got, shape = labtf._token(iam, 900, allow)
    assert iam.policies[-1]["Statement"][1]["Action"] == ["eps:enterpriseProjects:create", "vpc:*:*"]
    assert "left out: eps:enterpriseProjects:disable" in shape
    assert not any("eps:*" in a for p in iam.policies for st in p["Statement"] for a in st["Action"])


def test_policy_a_400_without_a_named_action_drops_only_the_deny_statement():
    iam = IAM(unknown={"iam:credentials:*"}, named=False)
    _got, shape = labtf._token(iam, 900, ["vpc:*:*"])
    assert iam.policies[-1]["Statement"] == [{"Effect": "Allow", "Action": ["vpc:*:*"]}]
    assert "left out: the Deny statement (IAM.1036)" in shape


def test_policy_a_refusal_iam_keeps_giving_ends_with_its_code_and_no_policy_free_try():
    iam = IAM(unknown={"vpc:*:*"}, named=False)
    with pytest.raises(Refused) as err:
        labtf._token(iam, 900, ["vpc:*:*"])
    assert "IAM.1036" in str(err.value) and "left out before: the Deny statement" in str(err.value)
    assert all(p is not None for p in iam.policies) and len(iam.policies) == 2


def test_policy_many_actions_are_split_into_statements_within_the_limits():
    allow = ["e:s:a%03d" % i for i in range(150)]                         # short: 150 actions under 2000 characters
    pol = labtf.build_policy(allow, [])
    assert [st["Effect"] for st in pol["Statement"]] == ["Allow", "Allow"]
    assert all(len(st["Action"]) <= labtf.MAX_ACTIONS for st in pol["Statement"])
    assert sum(len(st["Action"]) for st in pol["Statement"]) == 150
    with pytest.raises(Refused, match="do not fit into one IAM policy"):
        labtf.build_policy(["ecs:servers:a%04d" % i for i in range(900)], [])
    every, _ = labtf.rights(sorted(labtf.TF_DELETES), list(labtf.DATA_IAM_RIGHTS))
    assert len(json.dumps(labtf.policy(every), separators=(",", ":"))) <= labtf.MAX_POLICY


def test_policy_the_error_line_names_the_iam_code_and_its_short_message(monkeypatch):
    signer = object.__new__(labadmin._Auth)
    monkeypatch.setattr(signer, "token", lambda scope: ("MIItoken", {}), raising=False)
    monkeypatch.setattr(signer, "_iam", lambda: "https://iam.example.invalid", raising=False)
    answer = {"error": {"code": "IAM.1036", "message": "Action 'iam:mfa:*' has not been registered.\n" + "x" * 400}}
    monkeypatch.setattr(labadmin, "_http", lambda *a, **k: (400, {}, json.dumps(answer).encode()))
    with pytest.raises(labadmin.TokenRefused) as err:
        signer._security_token(900, policy={"Version": "1.1", "Statement": []})
    line = str(err.value)
    assert err.value.status == 400 and err.value.code == "IAM.1036"
    assert line.startswith("the temporary key for OBS failed: IAM answered HTTP 400 (IAM.1036, Action 'iam:mfa:*' "
                           "has not been registered. xxx")
    assert len(line) < 300 and "\n" not in line
    secret = "Zm9v" + "YmFy" * 9                                       # invented, built here so no scan trips
    monkeypatch.setattr(labadmin, "_http", lambda *a, **k: (400, {}, json.dumps(
        {"error_msg": "bad request sk=%s" % secret}).encode()))
    with pytest.raises(labadmin.TokenRefused) as err:
        signer._security_token(900, policy={"Version": "1.1", "Statement": []})
    assert secret not in str(err.value) and "bad request" in str(err.value)
    monkeypatch.setattr(labadmin, "_http", lambda *a, **k: (400, {}, b"<html>bad</html>"))
    with pytest.raises(labadmin.TokenRefused) as err:
        signer._security_token(900, policy={"Version": "1.1", "Statement": []})
    assert str(err.value) == "the temporary key for OBS failed: IAM answered HTTP 400"


HUB = ["cts:*:*", "er:*:*", "kms:*:*", "nat:*:*", "obs:*:*", "rms:*:*", "smn:*:*", "vpc:*:*"] + [
    "eps:enterpriseProjects:%s" % v for v in ("create", "disable", "enable", "get", "list", "update")] + [
    "iam:securitypolicies:%s%s" % (v, k) for v in ("get", "update")
    for k in ("ApiAclPolicy", "ConsoleAclPolicy", "LoginPolicy", "PasswordPolicy", "ProtectPolicy")] + [
    "iam:permissions:%sRoleFor%s%s" % (v, who, on) for v in ("check", "grant", "list", "revoke")
    for who in ("Agency", "Group") for on in ("", "OnDomain", "OnProject")]


def test_policy_a_token_policy_over_2048_characters_names_a_resource_type_as_a_whole():
    # live probe 2026-12-10 on tcp-10503 (KB-6LKM): 2041 characters taken, 2082 refused, whatever the actions
    assert labtf.MAX_POLICY <= 2041
    assert labtf._size({"Version": "1.1", "Statement": [{"Effect": "Allow", "Action": HUB}]}) > labtf.MAX_POLICY - 900
    allow, whole = labtf.fit(HUB + ["iam:roles:%sRole" % v for v in ("create", "delete", "get", "update")]
                             + ["iam:groups:%sGroup" % v for v in ("create", "delete", "get", "update")]
                             + ["iam:agencies:%sAgency" % v for v in ("create", "delete", "get", "update")]
                             + ["iam:identityProviders:%sIdentityProvider" % v for v in ("create", "get", "update")]
                             + ["vpn:x%02d:get" % i for i in range(12)], list(labtf.DENIED))
    assert whole[0] == "iam:permissions:*" and "iam:permissions:*" in allow
    assert not [a for a in allow if a.startswith("iam:permissions:") and a != "iam:permissions:*"]
    assert not [a for a in allow if a in ("iam:*:*", "eps:*:*")]                 # never a whole service
    pol = labtf.build_policy(allow, list(labtf.DENIED))
    assert labtf._size(pol) <= labtf.MAX_POLICY
    assert pol["Statement"][0] == {"Effect": "Deny", "Action": list(labtf.DENIED)}  # the Deny is never shortened
    small, none = labtf.fit(["obs:*:*", "vpc:*:*"], list(labtf.DENIED))
    assert none == [] and small == ["obs:*:*", "vpc:*:*"]


def test_policy_the_credential_names_what_it_took_as_a_whole_and_its_size():
    iam = IAM()
    _got, shape = labtf._token(iam, 900, HUB + ["iam:roles:%sRole" % v for v in ("create", "delete", "get",
                                                                                  "update", "list")] * 1
                               + ["lts:g%02d:get" % i for i in range(30)])
    sent = iam.policies[-1]
    assert labtf._size(sent) <= labtf.MAX_POLICY and len(iam.policies) == 1
    assert "whole resource types to fit IAM's 2048: " in shape and "%d characters" % labtf._size(sent) in shape


def test_policy_a_folder_whose_rights_stay_over_the_limit_is_refused_with_a_line():
    allow = ["svc%s:*:*" % "".join(chr(97 + (i // 26 ** k) % 26) for k in range(3)) for i in range(250)]
    with pytest.raises(Refused, match="do not fit into one IAM policy.*split the folder"):
        labtf._token(IAM(), 900, allow)


def test_policy_the_security_token_body_goes_out_as_compact_json(monkeypatch):
    signer = object.__new__(labadmin._Auth)
    monkeypatch.setattr(signer, "token", lambda scope: ("MIItoken", {}), raising=False)
    monkeypatch.setattr(signer, "_iam", lambda: "https://iam.example.invalid", raising=False)
    sent = []
    monkeypatch.setattr(labadmin, "_http", lambda m, u, h, data, **k: sent.append(data) or (400, {}, b""))
    with pytest.raises(labadmin.TokenRefused):
        signer._security_token(900, policy={"Version": "1.1", "Statement": [{"Effect": "Allow", "Action": ["a:b:c"]}]})
    assert b", " not in sent[0] and b'"Version":"1.1"' in sent[0]


def test_policy_the_provider_gets_the_account_so_its_iam_calls_are_not_project_scoped(project, fake, svc):  # noqa: F811
    # live probe 2026-12-10 on tcp-10503 (ask 2026-12-10-tcp-bqxi-21): GET /v3/roles with a temporary key answers
    # 200 without X-Project-Id and 403 iam:roles:listRoles with it, with or without a policy; the provider signs its
    # IAM calls for the account only when it knows the domain id
    folder, _tf = project
    from awb import labclient, labterraform, labtfexec
    from tests.test_lr_lab_runs import DOMAIN_ID, LAB, PROJECT
    assert labclient.run_main(["start", "--tenant", LAB]) == 0
    run = (folder / "notes" / "lab-runs" / ("%s.open" % LAB)).read_text().strip()
    answer = labclient._request({"op": "lab_run", "action": "credential", "tenant": LAB, "project": PROJECT,
                                 "run": run, "resources": [], "data": ["opentelekomcloud_identity_role_v3"]}, folder)
    assert answer["ok"] and answer["domain_id"] == DOMAIN_ID, answer
    assert "iam:roles:listRoles" in answer["rights"]
    cred = labterraform._Cred(answer)
    assert cred.env["OS_DOMAIN_ID"] == DOMAIN_ID and "OS_DOMAIN_ID" in labtfexec.ENV_KEYS
    assert "OS_DOMAIN_ID" not in labterraform._Cred(dict(answer, domain_id="not an id")).env


HUB_RESOURCES = [
    'cts_event_notification_v3', 'cts_tracker_v3', 'enterprise_project_v1', 'er_association_v3', 'er_instance_v3',
    'er_propagation_v3', 'er_route_table_v3', 'er_static_route_v3', 'er_vpc_attachment_v3', 'identity_acl_v3',
    'identity_agency_v3', 'identity_group_v3', 'identity_login_policy_v3', 'identity_password_policy_v3',
    'identity_protection_policy_v3', 'identity_provider', 'identity_role_assignment_v3', 'identity_role_v3',
    'kms_key_v1', 'nat_gateway_v2', 'nat_snat_rule_v2', 'obs_bucket', 'rms_policy_assignment_v1',
    'rms_resource_recorder_v1', 'smn_subscription_v2', 'smn_topic_v2', 'vpc_eip_v1', 'vpc_route_table_v1',
    'vpc_subnet_v1', 'vpc_v1',
]
HUB_DATA = [
    'identity_role_v3', 'rms_policy_definitions_v1',
]


def test_policy_the_hub_type_set_keeps_its_iam_reads_and_fits():
    # the resource and data source types of terraform/lab-10503/hub of tcp-bqxi with its modules (folder_types)
    allow, refused = labtf.rights(["opentelekomcloud_" + t for t in HUB_RESOURCES],
                                  ["opentelekomcloud_" + t for t in HUB_DATA])
    assert refused == []
    pol = labtf.policy(allow)
    actions = [a for st in pol["Statement"] if st["Effect"] == "Allow" for a in st["Action"]]
    for need in ("iam:roles:listRoles", "iam:roles:getRole", "iam:groups:listGroups", "iam:agencies:listAgencies",
                 "iam:projects:listProjectsForUser"):
        assert need in actions, need
    assert labtf._size(pol) <= labtf.MAX_POLICY < 2048
    assert pol["Statement"][0] == {"Effect": "Deny", "Action": list(labtf.DENIED)}
