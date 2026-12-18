"""`awb cloud wait` (UX review 2026-12-18, finding 1): one state of a resource instead of a hand-made sleep loop."""
from __future__ import annotations

import pytest

from awb.tcp import cloudwait


def _run(answers, until=None, gone=False, fail=None, timeout=100.0, every=10.0):
    seq = list(answers)
    now = {"t": 0.0}
    lines = []

    def ask():
        return seq.pop(0) if len(seq) > 1 else seq[0]

    def sleep(s):
        now["t"] += s
    code = cloudwait.wait(ask, until, gone, fail, timeout, every, out=lines.append, clock=lambda: now["t"],
                          sleep=sleep)
    return code, lines


def test_it_waits_until_the_field_holds_and_prints_each_change_once():
    srv = lambda s: (200, {"server": {"status": s}})  # noqa: E731
    code, lines = _run([srv("BUILD"), srv("BUILD"), srv("BUILD"), srv("ACTIVE")],
                       until=cloudwait.condition("server.status=ACTIVE"))
    assert code == cloudwait.EXIT_REACHED
    assert [l.split("s  ", 1)[1] for l in lines[:-1]] == ["server.status=BUILD", "server.status=ACTIVE"], lines
    assert lines[-1].startswith("awb cloud wait: reached after 30 s")


def test_gone_waits_for_a_404():
    code, lines = _run([(200, {}), (200, {}), (404, None)], gone=True)
    assert code == cloudwait.EXIT_REACHED and "HTTP 404 (gone)" in lines[-2]


def test_a_failure_value_stops_with_exit_1():
    code, _ = _run([(200, {"status": {"phase": "Creating"}}), (200, {"status": {"phase": "Error"}})],
                   until=cloudwait.condition("status.phase=Available"), fail=cloudwait.condition("status.phase=Error"))
    assert code == cloudwait.EXIT_FAILED


def test_the_timeout_ends_with_exit_3_and_names_the_last_state():
    code, lines = _run([(200, {"items": [{"status": "PENDING"}]})], until=cloudwait.condition("items[0].status=OK"),
                       timeout=30.0, every=10.0)
    assert code == cloudwait.EXIT_TIMEOUT and "items[0].status=PENDING" in lines[-1]


@pytest.mark.parametrize("spec", ["", "status", "=ACTIVE", "a b=c", "x=,"])
def test_a_bad_condition_is_refused(spec):
    with pytest.raises(cloudwait.WaitError):
        cloudwait.condition(spec)
