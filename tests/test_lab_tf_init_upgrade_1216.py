"""Ask 2026-12-15-tcp-bqxi-24: `awb lab run terraform init DIR -- -upgrade` installs the newest provider the folder's
constraints allow from the mirror, also for a folder whose state is on OBS. It replaces the -upgrade refusals of
tests/test_lab_tf_state_1214.py::test_the_unit_refuses_any_other_init_output_or_record[over1] and
::test_init_moves_only_into_a_bucket_of_the_project_with_the_state_rights_alone, which now refuse -get=false there.
Every other init flag stays refused, in the client and in the unit."""
from __future__ import annotations

import pytest

from awb import labclient, labtfexec
from tests.test_keys import calls_logged_here, no_waiting  # noqa: F401
from tests.test_lab_terraform import project  # noqa: F401
from tests.test_lab_tf_state_1214 import _unit
from tests.test_lr_lab_runs import LAB, fake, svc  # noqa: F401


def test_init_takes_upgrade_and_the_unit_accepts_it(project, fake, monkeypatch):  # noqa: F811
    assert labclient.run_main(["start", "--tenant", LAB]) == 0
    calls = _unit(monkeypatch)
    assert labclient.run_main(["terraform", "init", "terraform/landing-zone", "--", "-upgrade"]) == 0
    assert calls == [(False, ["init", "-input=false", "-no-color", "-upgrade"])]   # a local state: no credential
    assert "-upgrade" in labtfexec.INIT_FLAGS


@pytest.mark.parametrize("flag", ["-get=false", "-backend-config=x", "-plugin-dir=/tmp", "-upgrade=false"])
def test_other_init_flags_stay_refused(project, fake, monkeypatch, flag):  # noqa: F811
    assert labclient.run_main(["start", "--tenant", LAB]) == 0
    calls = _unit(monkeypatch)
    assert labclient.run_main(["terraform", "init", "terraform/landing-zone", "--", flag]) == 2
    assert calls == []


@pytest.mark.parametrize("flag", ["-get=false", "-plugin-dir=/tmp"])
def test_the_unit_refuses_other_init_flags(flag):
    from tests.test_lab_tf_unit import _req
    with pytest.raises(labtfexec.ExecError):
        labtfexec.execute(_req(args=["init", "-input=false", "-no-color", flag]), terraform="/bin/false",
                          mirror="/nonexistent")


def test_plan_does_not_take_upgrade(project, fake, monkeypatch):  # noqa: F811
    assert labclient.run_main(["start", "--tenant", LAB]) == 0
    calls = _unit(monkeypatch)
    assert labclient.run_main(["terraform", "plan", "terraform/landing-zone", "--", "-upgrade"]) == 2
    assert calls == []
