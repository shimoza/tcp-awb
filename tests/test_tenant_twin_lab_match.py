"""Ask 2026-12-04-tcp-qg4v-3: a lab tenant has two names for the window of the rename (tcp-10491 and its old name
test-10491, awb/tenantname.py). The lab code compared a run's alias with a RESOURCES.md row, another run, a kept
bucket or a job as plain text, so a row or record written under the other name was not found and `awb lab run keep`
was refused. Both names now match both ways for every tenant pair. Every id here is invented."""
from __future__ import annotations

from awb import labruns, tenantname
from awb.tcp import labadmin
from tests import fixtures as fx
from tests.test_keys import calls_logged_here, no_waiting  # noqa: F401
from tests.test_lk_lab_keep import HEAD, _folder, _rule, stand  # noqa: F401
from tests.test_lr_lab_runs import LAB2, PROJECT, fake, lab_call, run_op, svc  # noqa: F401

OLD, NEW = fx.TENANT_ONE, fx.TENANT_ONE_NEW


def test_same_takes_either_name_both_ways_and_nothing_else():
    assert tenantname.same(OLD, NEW) and tenantname.same(NEW, OLD)
    assert tenantname.same(OLD, OLD) and tenantname.same(NEW, NEW)
    assert not tenantname.same(OLD, fx.TENANT_TWO) and not tenantname.same(NEW, fx.TENANT_TWO)
    assert not tenantname.same(None, OLD) and not tenantname.same(OLD, None) and not tenantname.same("", "")
    assert tenantname.same("cust-1", "cust-1") and not tenantname.same("cust-1", "cust-2")


def test_mentioned_is_a_whole_word_of_either_name():
    assert tenantname.mentioned("taken over on %s" % NEW, OLD)
    assert tenantname.mentioned("taken over on %s" % OLD.upper(), NEW)
    assert tenantname.mentioned("(%s)" % OLD, OLD)
    assert not tenantname.mentioned("taken over on %s9" % NEW, OLD)          # tcp-000019 is another tenant
    assert not tenantname.mentioned("taken over on x%s" % NEW, OLD)
    assert not tenantname.mentioned("taken over on %s" % fx.TENANT_TWO, NEW)
    assert not tenantname.mentioned(None, OLD)


def test_tenant_listed_finds_a_row_under_the_other_name():
    row_new = {"note": "taken over on %s" % NEW, "state": "live"}
    row_old = {"note": "taken over on %s" % OLD, "state": "live"}
    assert labadmin.tenant_listed([row_new], OLD) and labadmin.tenant_listed([row_new], NEW)
    assert labadmin.tenant_listed([row_old], NEW) and labadmin.tenant_listed([row_old], OLD)
    assert not labadmin.tenant_listed([row_new], fx.TENANT_TWO)


def test_the_open_run_is_found_under_the_other_name(monkeypatch):
    run = {"id": "r1", "project": PROJECT, "tenant": OLD, "state": "open"}
    monkeypatch.setattr(labruns, "load_runs", lambda p: [run])
    assert labruns.open_run(None, PROJECT, NEW) is run
    assert labruns.open_run(None, PROJECT, OLD) is run
    assert labruns.open_run(None, PROJECT, fx.TENANT_TWO) is None


def test_keep_takes_a_resources_row_written_under_the_new_name(stand, fake):
    svc, uid, folder = stand
    other_sg = "7" * 8 + "-0000-4000-8000-" + "1" * 12
    run2 = run_op(svc, uid, "start", tenant=LAB2)["run"]
    refused = lab_call(svc, uid, "POST", "vpc", "/v1/{project_id}/security-group-rules", run2, tenant=LAB2,
                       body=_rule(other_sg), keep="the stand of the project")
    assert not refused["ok"] and refused["error"] == labadmin.KEEP_ANCHOR_LINE % (PROJECT, LAB2)
    new_name = tenantname.twin(LAB2)
    assert new_name and new_name != LAB2
    (folder / "RESOURCES.md").write_text(HEAD + "| vm-1 | %s | ecs | eu-de | - | - | live | made on %s |\n"
                                         % ("8" * 8 + "-0000-4000-8000-" + "2" * 12, new_name), encoding="utf-8")
    kept = lab_call(svc, uid, "POST", "vpc", "/v1/{project_id}/security-group-rules", run2, tenant=LAB2,
                    body=_rule(other_sg), keep="the stand of the project")
    assert kept["ok"] and kept["kept"], kept
