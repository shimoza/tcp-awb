"""Two guard limits of the audit of 2026-12-06 (docs/limits.md) that contradicted the limits around them.

L-KEYS-2: a handed-over key service forgot the keys 70 seconds after a reload, while one cloud call may take 180
seconds and the deletes of a lab run end 150: a deploy during `awb lab run end` left its deletes without keys.
L-LAB-7: the default waits of a migrate-veeam run with an egress window and a target image (15 + 50 + 30 + 20)
were refused by the run's own budget check (at most 105 minutes).
"""
from __future__ import annotations

from awb.tcp import keys, labadmin
from awb.tcp import migrateveeam as mv
from tests import fixtures


def test_a_handed_over_key_service_outwaits_a_cloud_call_and_a_run_end():
    assert keys.LEAVE_WAIT > keys.CALL_TIMEOUT
    assert keys.LEAVE_WAIT > labadmin.END_BUDGET


def defaults(**change) -> mv.RunOptions:
    o = dict(tenant="cust-1", project="tcp-q7m4", kit=fixtures.BUCKET_TOKEN, script="#!/bin/sh\n",
             helper_image="img-ubu", target_image="img-win")
    o.update(change)
    return mv.RunOptions(**o)


def test_the_default_waits_with_an_egress_window_and_a_target_fit_the_budget():
    assert mv.budget_refusal(defaults(egress_word="a package the image lacks")) is None
    assert mv.budget_refusal(defaults()) is None


def test_the_command_default_of_the_egress_window_is_the_option_default(monkeypatch):
    import argparse

    seen = {}
    real = argparse.ArgumentParser.parse_args

    def spy(self, args=None, namespace=None):
        ns = real(self, args, namespace)
        seen.update(vars(ns))
        raise SystemExit(0)

    monkeypatch.setattr(argparse.ArgumentParser, "parse_args", spy)
    try:
        mv.main(["run", "--vm", "vm1", "--backup", "b/p", "--password", "pw", "--flavor", "s3.large.2", "--kit", "k",
                 "--helper-script", "h.sh", "--helper-image", "i", "--target-image", "t"])
    except SystemExit:
        pass
    assert seen["egress_minutes"] == mv.RunOptions.__dataclass_fields__["egress_minutes"].default == 10


def test_a_longer_window_still_needs_shorter_phases():
    assert "the waits add up to 115 min" in mv.budget_refusal(defaults(egress_word="w", egress_minutes=20))
    assert mv.budget_refusal(defaults(egress_word="w", egress_minutes=20, phase1_minutes=40)) is None
