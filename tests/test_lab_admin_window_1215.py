"""Ask 2026-12-15-tcp-bqxi-10, owner's word 2026-12-15 "да, открывай до удаления стенда": a plan of the one run
run-20261214-113019-nx35 of tcp-bqxi on tcp-10503 may grant te_admin and secu_admin to a group of that run until the
stand removal (2026-12-16 18:00 UTC). Every other case keeps the refusal. Ids are invented; the window's project is
replaced by the invented test project so the plan helpers fit."""
from __future__ import annotations

import pytest

from awb import labterraform
from awb.tcp import labtf
from tests.test_lab_terraform import _plan, _resource
from tests.test_lab_tf_rights import ROLE_ADMIN, _assignment, _with_roles
from tests.test_lr_lab_runs import PROJECT

GROUP_T = "opentelekomcloud_identity_group_v3"
TYPES = sorted(labtf.TF_DELETES)
RUN = "run-20261214-113019-nx35"
UNTIL = 1797444000.0
BEFORE, AFTER = UNTIL - 3600, UNTIL + 1
ROLE_SECU = "%032x" % 0x7fc
MINE, FOREIGN = "%032x" % 0x9c1, "%032x" % 0x9c2


def _roles(plan):
    plan = _with_roles(plan)
    plan["prior_state"]["values"]["root_module"]["resources"] += [
        {"address": "data.opentelekomcloud_identity_role_v3.secu", "mode": "data",
         "type": "opentelekomcloud_identity_role_v3",
         "values": {"id": ROLE_SECU, "name": "secu_admin", "display_name": "Security Administrator"}},
        {"address": "data.opentelekomcloud_identity_role_v3.full", "mode": "data",
         "type": "opentelekomcloud_identity_role_v3",
         "values": {"id": "%032x" % 0x7fb, "name": "admin", "display_name": "Admin"}}]
    return plan


@pytest.fixture
def window(monkeypatch):
    w = dict(labterraform.ADMIN_GRANT_WINDOWS[0], project=PROJECT)
    monkeypatch.setattr(labterraform, "ADMIN_GRANT_WINDOWS", (w,))


def _check(role, group=MINE, tenant="tcp-10503", run=RUN, now=BEFORE, project=PROJECT):
    plan = _roles(_plan(_assignment(group, role)))
    return " ".join(labterraform.plan_check(plan, project, [], TYPES, importable={GROUP_T: [MINE]},
                                            tenant=tenant, run=run, now=now))


def test_the_window_holds_exactly_his_word():
    assert labterraform.ADMIN_GRANT_WINDOWS == ({
        "project": "tcp-bqxi", "tenants": frozenset(("tcp-10503", "test-10503")), "run": RUN,
        "roles": frozenset(("te_admin", "secu_admin")), "until": UNTIL},)


def test_te_admin_and_secu_admin_pass_for_a_group_of_the_run_before_the_removal(window):
    assert _check(ROLE_ADMIN) == ""
    assert _check(ROLE_SECU) == ""
    assert _check(ROLE_ADMIN, tenant="test-10503") == ""


@pytest.mark.parametrize("kw", [dict(group=FOREIGN), dict(tenant="tcp-10491"), dict(run="run-20261215-000000-abcd"),
                                dict(now=AFTER), dict(project="tcp-zzzz")])
def test_each_condition_broken_alone_keeps_the_refusal(window, kw):
    assert "administrator role" in _check(ROLE_ADMIN, **kw)


def test_another_admin_role_stays_refused(window):
    plan = _roles(_plan(_assignment(MINE, "%032x" % 0x7fb)))
    text = " ".join(labterraform.plan_check(plan, PROJECT, [], TYPES, importable={GROUP_T: [MINE]},
                                            tenant="tcp-10503", run=RUN, now=BEFORE))
    assert "administrator role admin" in text


def test_without_the_window_the_refusal_stays():
    assert "administrator role te_admin" in _check(ROLE_ADMIN)
