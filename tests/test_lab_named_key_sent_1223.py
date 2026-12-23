"""The record of a lab run takes a 2xx POST for a create when its answer holds a key named after the last segment of
the path (record sweep of 2026-12-22). A call that reads or switches a resource the caller named answers the same
key with the id it was sent: `POST kms /v1.0/{project_id}/kms/describe-key` with a key id was recorded as a create
that nothing can delete, so the end of the run was red and the owner got "ended red, 1 left" for a read (bug hunt of
2026-12-23)."""
from __future__ import annotations

import pytest

from awb.tcp import labadmin
from tests.test_lab_creates_table import U1, U2
from tests.test_lr_lab_runs import P_DE

KMS = "/v1.0/%s/kms" % P_DE


@pytest.mark.parametrize("action, answer", [
    ("describe-key", {"key_info": {"key_id": U1, "key_alias": "alias/default", "key_state": "2"}}),
    ("enable-key", {"key_info": {"key_id": U1, "key_state": "2"}}),
    ("disable-key", {"key_info": {"key_id": U1, "key_state": "3"}}),
    ("cancel-key-deletion", {"key_id": U1, "key_state": "3"}),
])
def test_a_call_that_names_the_key_it_reads_or_switches_makes_no_record(action, answer):
    assert labadmin.creates("POST", "kms", "%s/%s" % (KMS, action), {}, 200, answer, "eu-de",
                            body={"key_id": U1, "sequence": "919c82d4-8046-4722-9094-35c3c6524cff"}) == []


def test_the_same_answer_with_an_id_the_call_did_not_send_is_still_named_as_left_behind():
    made = labadmin.creates("POST", "kms", KMS + "/describe-key", {}, 200, {"key_info": {"key_id": U2}}, "eu-de",
                            body={"key_id": U1})
    assert [m["state"] for m in made] == ["unrecorded"]
    # no body at all, as the sweep of 2026-12-22 has it
    made = labadmin.creates("POST", "lts", "/v3/%s/lts/host-group" % P_DE, {}, 200,
                            {"host_group_id": U1, "host_group_name": "lr"}, "eu-de", body={"host_group_name": "lr"})
    assert [m["state"] for m in made] == ["unrecorded"]


def test_the_values_of_a_body_are_read_at_any_depth_and_a_flag_is_no_value():
    assert labadmin._sent({"a": [{"b": U1}, 7], "c": True, "d": None}) == {U1, "7"}
    assert labadmin._sent(None) == set() and labadmin._sent([]) == set()
