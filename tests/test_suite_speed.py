"""Suite speed (presentations/suite-speed-2026-11-28): the runner holds the host's pytest lock for a suite unit, the
wall-clock tests of every file run in one alone pytest, the bytecode of an export is warmed once outside the tree,
and a call to a stand-in gateway on loopback does not sleep the throttle's interval."""
from __future__ import annotations

import fcntl
import os
import subprocess
import sys
import tarfile
import types
from pathlib import Path

from awb import build_checks, build_unit_side as side, build_units
from awb.tcp import throttle
from tests.conftest import SUITE_PYTHON


def _host(lock: Path | None, clock: list[float]):
    def sleep(s):
        clock[0] += s

    return types.SimpleNamespace(pytest_lock=lock, wall=lambda: clock[0], sleep=sleep, tick=1.0)


def test_the_suite_unit_holds_the_hosts_pytest_lock_so_a_sessions_flock_waits(tmp_path):
    lock = tmp_path / "awb-pytest.lock"
    with build_checks.pytest_lock(_host(lock, [0.0])):
        probe = subprocess.run(["flock", "-n", str(lock), "true"], check=False)
        assert probe.returncode != 0, "a session's flock -n finds the lock taken while the suite runs"
    assert subprocess.run(["flock", "-n", str(lock), "true"], check=False).returncode == 0, "free after the suite"
    assert build_units.PYTEST_LOCK == Path("/tmp/awb-pytest.lock")
    assert build_units.Host(root=tmp_path, runs=tmp_path, queue=tmp_path, units=None).pytest_lock is None, \
        "the tests and the selftest never wait on the host's lock"


def test_a_lock_held_too_long_lets_the_suite_run_without_it_and_no_lock_runs_at_once(tmp_path):
    lock = tmp_path / "awb-pytest.lock"
    fd = os.open(lock, os.O_RDONLY | os.O_CREAT, 0o666)
    fcntl.flock(fd, fcntl.LOCK_EX)
    try:
        clock = [0.0]
        ran = []
        child = subprocess.Popen([sys.executable, "-c", "import fcntl, os, sys, time\n"
                                  "fd = os.open(sys.argv[1], os.O_RDONLY)\n"
                                  "fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)\n", str(lock)])
        assert child.wait(30) != 0, "the lock is held"
        with build_checks.pytest_lock(_host(lock, clock)):
            ran.append(clock[0])
        assert ran and ran[0] >= build_units.PYTEST_LOCK_WAIT, "it waited the whole bound, then ran"
    finally:
        os.close(fd)
    clock = [0.0]
    with build_checks.pytest_lock(_host(None, clock)):
        assert clock[0] == 0.0


def test_the_wallclock_tests_of_several_files_go_into_one_alone_run_and_a_pool_file_stays_whole():
    alone = [("tests/test_pool.py", ["tests/test_pool.py"], "tests/test_pool.py"),
             ("tests/test_a.py", ["tests/test_a.py", "-m", "wallclock"], "tests/test_a.py (wall-clock tests, alone)"),
             ("tests/test_b.py", ["tests/test_b.py", "-m", "wallclock"], "tests/test_b.py (wall-clock tests, alone)")]
    runs = side.alone_runs(alone)
    assert runs[0] == alone[0]
    assert runs[1][1] == ["tests/test_a.py", "tests/test_b.py", "-m", "wallclock"] and len(runs) == 2
    assert runs[1][2] == "the wall-clock tests of 2 files, alone"
    assert side.alone_runs(alone[:2]) == alone[:2], "one such file keeps its own run and label"


def test_two_files_with_wallclock_tests_report_every_case_in_the_one_junit(tmp_path):
    files = {"pyproject.toml": '[tool.pytest.ini_options]\nmarkers = ["wallclock: alone"]\n'}
    for name in ("a", "b"):
        files["tests/test_%s.py" % name] = ("import pytest\n\n\ndef test_plain():\n    pass\n\n\n"
                                            "@pytest.mark.wallclock\ndef test_bound():\n    pass\n")
    tree = tmp_path / "src"
    for rel, text in files.items():
        (tree / rel).parent.mkdir(parents=True, exist_ok=True)
        (tree / rel).write_text(text, encoding="utf-8")
    tar = tmp_path / "tree.tar"
    with tarfile.open(tar, "w") as t:
        for rel in files:
            t.add(tree / rel, arcname=rel)
    root = tmp_path / "root"
    (root / "wt").mkdir(parents=True)
    with open(tar, "rb") as fin:
        rc = side.unit_suite(str(root), "B-012", "1", "suite", sys.executable, [], fin)
    out = root / "wt" / "B-012-1.out"
    assert rc == 0
    got = side.outcomes((out / "suite.xml").read_bytes())
    assert got == {"tests/test_a.py::test_plain": "passed", "tests/test_a.py::test_bound": "passed",
                   "tests/test_b.py::test_plain": "passed", "tests/test_b.py::test_bound": "passed"}
    log = (out / "suite.log").read_text(encoding="utf-8")
    assert "=== the wall-clock tests of 2 files, alone (exit 0" in log


def test_the_warm_pass_fills_the_prefix_and_never_writes_the_tree(tmp_path):
    tree = tmp_path / "tree"
    (tree / "pkg").mkdir(parents=True)
    (tree / "tests").mkdir()
    (tree / "pkg" / "__init__.py").write_text("X = 1\n", encoding="utf-8")
    (tree / "tests" / "__init__.py").write_text("", encoding="utf-8")
    (tree / "tests" / "test_x.py").write_text("import pkg\n\n\ndef test_x():\n    assert pkg.X == 1\n",
                                              encoding="utf-8")
    before = sorted(str(p.relative_to(tree)) for p in tree.rglob("*"))
    prefix = tmp_path / "pyc"
    env = {"HOME": str(tmp_path), "PATH": os.environ.get("PATH", "/usr/bin:/bin"), "TMPDIR": str(tmp_path)}
    # the suite's own interpreter, as the suite unit has it: the tree venv of sys.executable writes no bytecode
    side.warm_bytecode(SUITE_PYTHON, tree, env, prefix, ["tests/test_x.py"], tmp_path / "warm.log", workers=2)
    assert sorted(str(p.relative_to(tree)) for p in tree.rglob("*")) == before, "nothing new in the tree"
    names = {p.name for p in prefix.rglob("*.pyc")}
    assert "__init__.cpython-%d%d.pyc" % sys.version_info[:2] in names, "the package of the tree"
    assert any(n.startswith("test_x.") and "pytest" in n for n in names), "pytest's rewritten test module"
    assert any(n.startswith("os.") for n in names), "the interpreter's own modules, read through the prefix too"
    xml = tmp_path / "x.xml"
    rc = side._pytest_run(SUITE_PYTHON, tree, env, xml, tmp_path / "x.log", ["tests/test_x.py"], 60, prefix)
    assert rc == 0 and side.outcomes(xml.read_bytes()) == {"tests/test_x.py::test_x": "passed"}
    assert sorted(str(p.relative_to(tree)) for p in tree.rglob("*")) == before


def test_a_call_to_a_loopback_host_does_not_sleep_the_interval_and_still_stamps(tmp_path, monkeypatch):
    monkeypatch.setenv("AWB_THROTTLE_DIR", str(tmp_path / "throttle"))
    assert throttle.wait_turn.__wrapped__ is not throttle.wait_turn
    for host in ("127.0.0.1:8443", "localhost:80", "[::1]:9"):
        assert throttle.wait_turn(host) == 0.0 and throttle.wait_turn(host) == 0.0
    assert (tmp_path / "throttle" / "127.0.0.1_8443").is_file(), "the lock file and the stamp as before"

    class Clock:
        now = 1000.0

        def time(self):
            return self.now

        def sleep(self, s):
            self.now += s

    clk = Clock()
    throttle.wait_turn("127.0.0.1:8443", clock=clk.time, sleep=clk.sleep)
    assert throttle.wait_turn("127.0.0.1:8443", clock=clk.time, sleep=clk.sleep) > 0, \
        "a caller with its own clock and sleep keeps the real spacing"
