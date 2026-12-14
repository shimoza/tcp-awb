"""Dev ask 2026-12-14-tcp-bqxi-15: a plan may look without a lock and may only refresh; an apply takes no flag."""
from __future__ import annotations

import json

import pytest

from awb import labclient, labterraform, labtfexec
from tests.test_keys import calls_logged_here, no_waiting  # noqa: F401
from tests.test_lab_terraform import project  # noqa: F401
from tests.test_lr_lab_runs import LAB, fake, svc  # noqa: F401

DIR = "terraform/landing-zone"


def _calls(monkeypatch):
    calls = []

    def run(cred, folder, args, home, root=None):
        calls.append(args)
        return 0, json.dumps({"resource_changes": []}) if args[0] == "show" else "", ""
    monkeypatch.setattr(labterraform, "_run", run)
    return calls


def test_a_plan_hands_the_two_looking_flags_to_terraform(project, fake, monkeypatch):  # noqa: F811
    assert labclient.run_main(["start", "--tenant", LAB]) == 0
    calls = _calls(monkeypatch)
    assert labclient.run_main(["terraform", "plan", DIR, "--", "-lock=false", "-refresh-only"]) == 0
    assert calls[0][0] == "plan" and calls[0][-2:] == ["-lock=false", "-refresh-only"]
    assert not any(c[0] == "apply" for c in calls)


@pytest.mark.parametrize("action,flag", [("plan", "-target=x"), ("plan", "-destroy"), ("apply", "-lock=false"),
                                         ("destroy", "-lock=false"), ("output", "-lock=false")])
def test_any_other_flag_is_refused_before_terraform_runs(project, fake, monkeypatch, action, flag):  # noqa: F811
    assert labclient.run_main(["start", "--tenant", LAB]) == 0
    calls = _calls(monkeypatch)
    assert labclient.run_main(["terraform", action, DIR, "--", flag]) == 2
    assert calls == []


@pytest.mark.parametrize("args", [["apply", "-lock=false"], ["show", "-refresh-only"], ["plan", "-lock=true"]])
def test_the_unit_takes_the_flags_with_a_plan_only(args):
    from tests.test_lab_tf_unit import _req
    with pytest.raises(labtfexec.ExecError):
        labtfexec._check(_req(args=args))
    labtfexec._check(_req(args=["plan", "-lock=false", "-refresh-only"]))
