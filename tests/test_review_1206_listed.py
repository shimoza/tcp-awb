"""Review of 2026-12-06, L4: the guard of the resources RESOURCES.md lists live read only DELETE PATH/ID and
POST .../delete. A KMS key is deleted with POST .../schedule-key-deletion and its id in the body, so a session
could schedule a listed key for deletion without delete_listed. Every id here is invented."""
from __future__ import annotations

from awb.tcp import labadmin
from tests.test_keys import calls_logged_here, no_waiting  # noqa: F401
from tests.test_lk_lab_keep import SG, stand  # noqa: F401
from tests.test_lr_lab_runs import LAB, PROJECT, fake, lab_call, run_op, svc  # noqa: F401

ROWS = [{"handle": "key-1", "id": SG, "type": "kms key", "state": "live"}]
KMS = "/v1.0/{project_id}/kms/schedule-key-deletion"


def test_l4_a_scheduled_key_deletion_names_the_listed_key():
    body = {"key_id": SG, "pending_days": "7"}
    found = labadmin.listed_targets(ROWS, "POST", "/v1.0/p/kms/schedule-key-deletion", body)
    assert [f["handle"] for f in found] == ["key-1"]
    assert labadmin.listed_targets(ROWS, "POST", "/v1/p/alarms/batch-delete", {"alarm_ids": [SG]})
    # a call that is no delete stays free: the key is only described or switched off
    assert labadmin.listed_targets(ROWS, "POST", "/v1.0/p/kms/describe-key", {"key_id": SG}) == []
    assert labadmin.listed_targets(ROWS, "POST", "/v1.0/p/kms/disable-key", {"key_id": SG}) == []


def test_l4_the_service_refuses_to_schedule_a_listed_key_without_the_flag(stand, fake):
    svc, uid, _folder = stand
    run = run_op(svc, uid, "start")["run"]
    refused = lab_call(svc, uid, "POST", "kms", KMS, run, body={"key_id": SG, "pending_days": "7"})
    assert not refused["ok"] and refused["error"] == labadmin.LISTED_DELETE_LINE % ("sg-1", PROJECT), refused
    other = lab_call(svc, uid, "POST", "kms", KMS, run, body={"key_id": "0" * 8 + SG[8:], "pending_days": "7"})
    assert other.get("error") != refused["error"]
