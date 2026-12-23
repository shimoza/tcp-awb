"""A unit of the build runner that did not start, or whose state systemd did not give, never counts as ended well
(awb/build_units.py). systemd answers `Result=success` also for a unit it does not hold, and one failed
`systemctl show` gives no state at all."""
from __future__ import annotations

from types import SimpleNamespace

import pytest

from awb import build, build_checks, build_units
from awb.build_units import Ended, Spec, SystemdUnits


def spec():
    return Spec("awb-task-probe", ["/usr/bin/true"], 5, "/", "/tmp")


class Host:
    """systemctl and systemd-run as a table: what `show` prints and the exit code of the start."""

    def __init__(self, show: str | None, code: int | None, load: list[str] | None = None):
        self.show, self.code, self.load, self.calls = show, code, list(load or ["not-found"]), []

    def run(self, cmd, **kw):
        self.calls.append(cmd)
        if "LoadState" in cmd and "--value" in cmd:
            out = self.load.pop(0) if len(self.load) > 1 else self.load[0]
            return SimpleNamespace(returncode=0, stdout=out + "\n", stderr="")
        if cmd[:2] == ["systemctl", "show"]:
            if self.show is None:
                raise OSError("no systemctl")
            return SimpleNamespace(returncode=0, stdout=self.show, stderr="")
        return SimpleNamespace(returncode=0, stdout="", stderr="")

    def popen(self, argv, **kw):
        self.calls.append(argv)
        return SimpleNamespace(poll=lambda: self.code)

    @property
    def started(self) -> bool:
        return any(c[:3] == ["sudo", "-n", "systemd-run"] for c in self.calls)


UNKNOWN = "ActiveState=inactive\nResult=success\nLoadState=not-found\n"
OLD_SUCCESS = "ActiveState=inactive\nResult=success\nLoadState=loaded\n"


def units(host: Host) -> SystemdUnits:
    return SystemdUnits("u", run=host.run, popen=host.popen)


def test_a_start_that_failed_with_no_unit_left_is_start_failed():
    host = Host(UNKNOWN, 1)
    assert units(host).start(spec()).poll() == Ended("start-failed", 1)


def test_a_start_that_failed_never_takes_the_success_of_a_unit_systemd_still_shows():
    host = Host(OLD_SUCCESS, 1)
    assert units(host).start(spec()).poll() == Ended("start-failed", 1)


def test_a_unit_that_ran_keeps_its_own_result():
    assert units(Host(UNKNOWN, 0)).start(spec()).poll() == Ended("success", 0)
    failed = "ActiveState=failed\nResult=exit-code\nLoadState=loaded\n"
    assert units(Host(failed, 3)).start(spec()).poll() == Ended("exit-code", 3)


def test_a_name_systemd_still_holds_is_reset_and_waited_for(monkeypatch):
    monkeypatch.setattr(build_units, "HELD_NAME_WAIT", 5)
    host = Host(UNKNOWN, 0, load=["loaded", "loaded", "not-found"])
    assert build_units.start_unit(SimpleNamespace(units=units(host)), spec()).poll() == Ended("success", 0)
    assert sum(1 for c in host.calls if "reset-failed" in c) >= 2 and host.started


def test_a_name_that_stays_held_starts_nothing_and_says_so(monkeypatch):
    monkeypatch.setattr(build_units, "HELD_NAME_WAIT", 0.3)
    host = Host("ActiveState=failed\nResult=exit-code\nLoadState=loaded\n", 0, load=["loaded"])
    assert build_units.start_unit(SimpleNamespace(units=units(host)), spec()).poll() == Ended("start-failed", 1)
    assert not host.started


def test_a_session_found_again_is_not_ended_by_a_state_that_could_not_be_read():
    host = Host("ActiveState=active\nResult=success\nLoadState=loaded\n", None)
    handle = units(host).attach("awb-task-probe")
    assert handle is not None and handle.poll() is None
    host.show = None                                   # systemctl gives no answer once
    assert handle.poll() is None
    host.show = ""                                     # or an empty one
    assert handle.poll() is None
    host.show = "ActiveState=failed\nResult=timeout\nLoadState=loaded\n"
    assert handle.poll() == Ended("timeout", 1)


@pytest.mark.parametrize("path", ["tests/conftest.py", "conftest.py", "awb/conftest.py", "pyproject.toml",
                                  "pytest.ini", "setup.py", "setup.cfg", "tox.ini", "tests/__init__.py",
                                  "sitecustomize.py", "tools/x.pth"])
def test_a_file_that_shapes_the_suite_needs_its_own_name_in_the_paths(path):
    assert build.suite_config(path)
    assert not build_checks.path_allowed(path, ("tests/", "awb/", "tools/"))
    assert build_checks.path_allowed(path, ("tests/", path))
    assert build_checks.protected(path)


@pytest.mark.parametrize("path", ["tests/test_guard.py", "awb/build.py", "tests/fixtures.py", "docs/pyproject.md"])
def test_an_ordinary_file_is_covered_by_its_folder_as_before(path):
    assert not build.suite_config(path)
    assert build_checks.path_allowed(path, ("tests/", "awb/", "docs/"))
    assert not build_checks.protected(path)


# --------------------------------------------------------------------------- the checks behind such a unit

class _NeverStarts(build_units.Units):
    def start(self, spec):
        return SimpleNamespace(poll=lambda: Ended("start-failed", 1))


def _junit(cases) -> bytes:
    rows = "".join('<testcase classname="tests.test_x" name="%s" file="tests/test_x.py">%s</testcase>'
                   % (n, "<failure/>" if bad else "") for n, bad in cases)
    return ('<testsuites><testsuite name="pytest">%s</testsuite></testsuites>' % rows).encode()


@pytest.fixture
def stale(tmp_path, monkeypatch):
    """A run whose out folder still holds the files of the round before, and a unit layer that starts nothing."""
    runs = tmp_path / "runs"
    (tmp_path / "wt").mkdir()
    runs.mkdir()
    host = build_units.Host(root=tmp_path, runs=runs, queue=tmp_path / "queue", units=_NeverStarts(),
                            sleep=lambda s: None)
    run = build.new_run("B-902", runs, state="running")
    task = build.Task("B-902", "t", 0, "opus", "medium", (), ("awb/x.py",), (), (), 10, 90, "build/queue/B-902.md")
    ctx = build_units.Ctx(task, run)
    out = host.out("B-902", run.n)
    out.mkdir()
    (out / "task.bundle").write_bytes(b"the bundle of the hand-over before")
    (out / "status.txt").write_bytes(b"")
    (out / "suite.xml").write_bytes(_junit([("test_a", False), ("test_flaky", True)]))
    (out / "rerun.xml").write_bytes(_junit([("test_flaky", False)]))
    (out / "suite.log").write_bytes(b"old log\n")
    (out / "base.xml").write_bytes(_junit([("test_a", False)]))
    monkeypatch.setattr(build_checks, "export", lambda h, c, commit, name: c.folder / name)
    monkeypatch.setattr(build_checks, "note_flaky", lambda h, c, nodes: None)
    ctx.tip, ctx.start = "b" * 40, "c" * 40
    return host, ctx


def test_a_hand_over_that_did_not_start_takes_no_file_of_the_one_before(stale):
    host, ctx = stale
    assert build_checks.handover(host, ctx) is False
    assert ctx.unstarted == "handover"
    assert not (ctx.folder / "task.bundle").exists() and not (ctx.folder / "status.txt").exists()


def test_a_suite_that_did_not_start_is_held_and_never_ok(stale):
    host, ctx = stale
    with pytest.raises(build_checks.Stop) as stop:
        build_checks.check_suite(host, ctx)
    assert stop.value.state == "held: unit start"
    assert not [x for x in ctx.lines if x.startswith("9 ok")]
    assert not (host.runs / ".baseline" / ("b" * 40 + ".json")).exists()


def test_a_baseline_that_did_not_start_gives_none_and_writes_no_cache(stale):
    host, ctx = stale
    assert build_checks.baseline(host, ctx) is None
    assert not (host.runs / ".baseline" / ("c" * 40 + ".json")).exists()


def test_a_clean_that_did_not_start_says_so_once(stale):
    host, ctx = stale
    build_checks.clean(host, ctx, "home")
    build_checks.clean(host, ctx, "home")
    assert ctx.lines.count(build_checks.CLEAN_UNSTARTED_LINE) == 1


@pytest.mark.parametrize("changed, cached", [("tests/test_x.py", True), ("tests/conftest.py", False),
                                             ("pyproject.toml", False)])
def test_a_tip_that_changed_the_suite_configuration_is_no_baseline_for_later_tasks(stale, changed, cached,
                                                                                   monkeypatch):
    host, ctx = stale
    host.units.start = lambda spec: SimpleNamespace(poll=lambda: Ended("success", 0))
    out = host.out("B-902", ctx.run.n)
    (out / "suite.xml").write_bytes(_junit([("test_a", False)]))
    # such a tip gets a second run with the start commit's files (tests/test_build_frozen_suite.py): its stand-ins
    monkeypatch.setattr(build_checks, "frozen_export", lambda h, c, tar, shaped, name: c.folder / name)
    (out / "frozen.xml").write_bytes(_junit([("test_a", False)]))
    ctx.entries = [(changed, "100644", "100644")]
    assert build_checks.check_suite(host, ctx) == {"tests/test_x.py::test_a": "passed"}
    assert (host.runs / ".baseline" / ("b" * 40 + ".json")).exists() is cached


def test_a_unit_whose_state_cannot_be_read_at_the_restart_is_not_taken_as_gone():
    host = Host(None, None)
    handle = units(host).attach("awb-task-probe")
    assert handle is not None and handle.poll() is None
    host.show = "ActiveState=inactive\nResult=success\nLoadState=not-found\n"
    assert units(host).attach("awb-task-probe") is None


def test_the_runner_stops_the_unit_of_a_session_it_gives_up_on():
    from pathlib import Path
    text = (Path(__file__).resolve().parent.parent / "awb" / "buildrun.py").read_text(encoding="utf-8")
    block = text[text.index('handle = h.units.attach("awb-task-%s" % tid)'):]
    block = block[:block.index('self.finish(ctx, "interrupted")')]
    assert block.rstrip().endswith('clean(h, ctx, "home")')
    assert block.index('h.units.stop("awb-task-%s" % tid)') < block.rindex('clean(h, ctx, "home")')
