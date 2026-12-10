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
    allow = ["ecs:servers:a%03d" % i for i in range(150)]
    pol = labtf.build_policy(allow, list(labtf.DENIED))
    assert [st["Effect"] for st in pol["Statement"]] == ["Deny", "Allow", "Allow"]
    assert all(len(st["Action"]) <= labtf.MAX_ACTIONS for st in pol["Statement"])
    assert sum(len(st["Action"]) for st in pol["Statement"][1:]) == 150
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
