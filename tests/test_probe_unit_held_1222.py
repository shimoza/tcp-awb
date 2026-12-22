"""2026-12-22: the owner's mail handler of a failed unit (UX fix 2) reached the units of the build runner through the
drop-in of the prefix awb-. It held each failed probe unit, the next probe start failed and the check read the old
unit's Result as its own: seal/verify.sh reported GitHub and the resolver stub as reachable from a task unit, while no
probe unit had run. The runner's units keep their own OnFailure=, and a check never reads a unit it did not start."""
from __future__ import annotations

import subprocess
from types import SimpleNamespace

from awb import build_probe
from awb.build_units import Ended, Spec, SystemdUnits, Units
from tests.test_seal import SETUP, VERIFY, dropin_lines, fakebin, run_script  # noqa: F401


def test_the_task_units_mask_the_owners_mail_drop_in_and_verify_proves_it(fakebin):
    for args in (["--dry-run"], ["--update", "--dry-run"]):
        res = run_script(SETUP, args, fakebin)
        assert res.returncode == 0, res.stderr
        mask = dropin_lines(res.stdout, "/etc/systemd/system/awb-task-.service.d/10-awb-on-failure.conf")
        assert mask, "the mask of the build runner's units is not written"
        assert not [x for x in mask if x.strip().startswith(("OnFailure", "[Unit]"))]
        general = dropin_lines(res.stdout, "/etc/systemd/system/awb-.service.d/10-awb-on-failure.conf")
        assert "OnFailure=awb_unit_failed@%n.service" in general
    verify = VERIFY.read_text(encoding="utf-8")
    assert 'm="$1/awb-task-.service.d/10-awb-on-failure.conf"' in verify
    assert '! grep -q "^OnFailure=" "$m"' in verify


class _Held(Units):
    def __init__(self, held: int):
        self.held, self.resets, self.started = held, 0, []

    def loaded(self, name):
        return self.resets < self.held

    def reset(self, name):
        self.resets += 1

    def start(self, spec):
        self.started.append(spec.name)
        return SimpleNamespace(poll=lambda: Ended("exit-code", 1))


def _spec():
    return Spec("awb-task-probe", ["/usr/bin/true"], 5, "/", "/tmp")


def test_a_check_never_reads_the_result_of_a_unit_it_did_not_start(monkeypatch):
    monkeypatch.setattr(build_probe, "PROBE_LOADED_WAIT", 0.3)
    units = _Held(held=10 ** 6)
    e = build_probe._probe_wait(SimpleNamespace(units=units), _spec())
    assert e == Ended("start-failed", 1) and units.started == []
    assert units.resets >= 1


def test_a_held_unit_is_reset_and_the_check_starts_after_it_left(monkeypatch):
    monkeypatch.setattr(build_probe, "PROBE_LOADED_WAIT", 5.0)
    units = _Held(held=2)
    e = build_probe._probe_wait(SimpleNamespace(units=units), _spec())
    assert units.resets == 2 and units.started == ["awb-task-probe"] and e == Ended("exit-code", 1)


def test_a_refusal_check_on_a_unit_that_never_started_fails(monkeypatch):
    """The refusal of GitHub passes only as the probe's own exit 1, after the model endpoint connected in the same
    run; a unit that never started is a FAIL."""
    ends = iter([Ended("success", 0), Ended("start-failed", 1)])
    monkeypatch.setattr(build_probe, "probe_spec", lambda *a, **kw: _spec())
    host = SimpleNamespace(units=SimpleNamespace(loaded=lambda n: False, start=lambda s: SimpleNamespace(
        poll=lambda e=next(ends): e)))
    res = build_probe._probe_checks(host, [("model", "the probe unit reaches the model endpoint"),
                                           ("github", "the probe unit cannot reach github.com")], [], [])
    assert res[0][1] is True and res[1][1] is False


def test_systemd_units_read_the_load_state():
    def run(out):
        return lambda cmd, **kw: SimpleNamespace(returncode=0, stdout=out, stderr="")
    assert SystemdUnits("u", run=run("loaded\n")).loaded("awb-task-probe") is True
    assert SystemdUnits("u", run=run("not-found\n")).loaded("awb-task-probe") is False

    def boom(cmd, **kw):
        raise subprocess.TimeoutExpired(cmd, 30)
    assert SystemdUnits("u", run=boom).loaded("awb-task-probe") is False
