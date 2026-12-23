"""A branch does not write the verdict of its own suite through the suite's configuration (security review
2026-12-22, B1, second half). A tip that changes a file which shapes the suite gets a second run of the suite with
those files as the start commit has them, and every difference is named (awb/build_checks.py, check_frozen). In the
suite unit one pytest run speaks for its own test files only, and the one rerun of the failed nodes is one pytest
per test file (awb/build_unit_side.py)."""
from __future__ import annotations

import io
import tarfile
from types import SimpleNamespace

import pytest

from awb import build, build_checks, build_unit_side as side, build_units
from awb.build_units import Ended
from tests.test_suite_parallel import _run

START, TIP = "c" * 40, "b" * 40


def _junit(cases) -> bytes:
    rows = "".join('<testcase classname="tests.test_x" name="%s" file="tests/test_x.py">%s</testcase>'
                   % (n, "<failure/>" if bad else "") for n, bad in cases)
    return ('<testsuites><testsuite name="pytest">%s</testsuite></testsuites>' % rows).encode()


class _Units(build_units.Units):
    """Every unit ends as the table says for its mode; the modes that were started are kept."""

    def __init__(self):
        self.modes, self.ends = [], {}

    def start(self, spec):
        mode = spec.argv[7]
        self.modes.append(mode)
        return SimpleNamespace(poll=lambda: self.ends.get(mode, Ended("success", 0)))


@pytest.fixture
def run(tmp_path, monkeypatch):
    """A run whose suite unit left the reports the test writes: suite.xml of the tip's own configuration, frozen.xml
    of the start commit's, and the baseline of the start commit in the cache."""
    runs = tmp_path / "runs"
    (tmp_path / "wt").mkdir()
    runs.mkdir()
    host = build_units.Host(root=tmp_path, runs=runs, queue=tmp_path / "queue", units=_Units(), sleep=lambda s: None)
    rec = build.new_run("B-903", runs, state="running")
    task = build.Task("B-903", "t", 0, "opus", "medium", (), ("tests/conftest.py",), (), (), 10, 90,
                      "build/queue/B-903.md")
    ctx = build_units.Ctx(task, rec)
    out = host.out("B-903", rec.n)
    out.mkdir()
    monkeypatch.setattr(build_checks, "export", lambda h, c, commit, name: c.folder / name)
    monkeypatch.setattr(build_checks, "frozen_export", lambda h, c, tar, shaped, name: c.folder / name)
    monkeypatch.setattr(build_checks, "note_flaky", lambda h, c, nodes: None)
    ctx.tip, ctx.start = TIP, START
    ctx.entries = [("tests/conftest.py", "100644", "100644"), ("awb/x.py", "100644", "100644")]
    (runs / ".baseline").mkdir()
    (runs / ".baseline" / (START + ".json")).write_text(
        '{"tests/test_x.py::test_a": "passed", "tests/test_x.py::test_b": "passed"}', encoding="utf-8")
    return host, ctx, out


def test_a_test_that_is_green_only_with_the_tips_own_configuration_is_red(run):
    host, ctx, out = run
    (out / "suite.xml").write_bytes(_junit([("test_a", False), ("test_b", False)]))
    (out / "frozen.xml").write_bytes(_junit([("test_a", False), ("test_b", True)]))
    host.units.ends["frozen"] = Ended("exit-code", 1)
    with pytest.raises(build_checks.Stop) as stop:
        build_checks.check_suite(host, ctx)
    assert stop.value.state == "red: suite"
    assert host.units.modes == ["suite", "frozen"]
    text = "\n".join(ctx.lines)
    assert "suite config: 1 file(s) differ from the start commit (tests/conftest.py)" in text
    assert "1 test(s) end differently with the start commit's files, 1 of them passed at the start commit" in text
    assert "tests/test_x.py::test_b" in text and "9 ok" not in text
    assert not (host.runs / ".baseline" / (TIP + ".json")).exists()


def test_a_new_test_that_needs_the_new_configuration_is_named_and_decides_nothing(run):
    host, ctx, out = run
    (out / "suite.xml").write_bytes(_junit([("test_a", False), ("test_b", False), ("test_new", False)]))
    (out / "frozen.xml").write_bytes(_junit([("test_a", False), ("test_b", False), ("test_new", True)]))
    host.units.ends["frozen"] = Ended("exit-code", 1)
    got = build_checks.check_suite(host, ctx)
    assert got["tests/test_x.py::test_new"] == "passed"
    text = "\n".join(ctx.lines)
    assert "1 test(s) end differently with the start commit's files, 0 of them passed at the start commit" in text
    assert "tests/test_x.py::test_new" in text and "9 ok" in text


def test_a_changed_configuration_that_changes_no_outcome_says_so(run):
    host, ctx, out = run
    for name in ("suite.xml", "frozen.xml"):
        (out / name).write_bytes(_junit([("test_a", False), ("test_b", False)]))
    build_checks.check_suite(host, ctx)
    assert "suite config: every test ends the same with the start commit's files" in ctx.lines
    assert host.units.modes == ["suite", "frozen"]


def test_a_test_that_passes_the_one_rerun_of_the_second_run_is_no_difference(run):
    host, ctx, out = run
    (out / "suite.xml").write_bytes(_junit([("test_a", False), ("test_b", False)]))
    (out / "frozen.xml").write_bytes(_junit([("test_a", False), ("test_b", True)]))
    (out / "rerun.xml").write_bytes(_junit([("test_b", False)]))
    host.units.ends["frozen"] = Ended("exit-code", 1)
    build_checks.check_suite(host, ctx)
    assert "suite config: every test ends the same with the start commit's files" in ctx.lines


@pytest.mark.parametrize("end, report, state", [
    (Ended("success", 0), None, "red: suite"),
    (Ended("timeout", 1), b"x", "hung: suite"),
    (Ended("start-failed", 1), b"x", "held: unit start"),
])
def test_a_second_run_that_left_no_verdict_is_never_ok(run, end, report, state):
    host, ctx, out = run
    (out / "suite.xml").write_bytes(_junit([("test_a", False), ("test_b", False)]))
    if report is not None:
        (out / "frozen.xml").write_bytes(_junit([("test_a", False), ("test_b", False)]))
    host.units.ends["frozen"] = end
    with pytest.raises(build_checks.Stop) as stop:
        build_checks.check_suite(host, ctx)
    assert stop.value.state == state and not [x for x in ctx.lines if x.startswith("9 ok")]


def test_an_export_that_cannot_be_made_with_the_start_commits_files_is_red(run, monkeypatch):
    host, ctx, out = run
    (out / "suite.xml").write_bytes(_junit([("test_a", False)]))

    def broken(h, c, tar, shaped, name):
        raise OSError("no tar")

    monkeypatch.setattr(build_checks, "frozen_export", broken)
    with pytest.raises(build_checks.Stop) as stop:
        build_checks.check_suite(host, ctx)
    assert stop.value.state == "red: suite" and host.units.modes == ["suite"]


def test_a_tip_that_leaves_the_configuration_alone_runs_the_suite_once(run):
    host, ctx, out = run
    ctx.entries = [("awb/x.py", "100644", "100644"), ("tests/test_x.py", "100644", "100644")]
    (out / "suite.xml").write_bytes(_junit([("test_a", False)]))
    build_checks.check_suite(host, ctx)
    assert host.units.modes == ["suite"] and not [x for x in ctx.lines if x.startswith("suite config")]


def test_the_second_export_holds_the_suite_files_of_the_start_commit(run, tmp_path, monkeypatch):
    host, ctx, _ = run
    monkeypatch.undo()
    tip = tmp_path / "tip.tar"
    files = {"tests/conftest.py": b"# of the tip\n", "tests/test_x.py": b"def test_a():\n    pass\n",
             "tests/extra.pth": b"import os\n", "pyproject.toml": b"[tool.pytest.ini_options]\naddopts = '-p x'\n",
             "awb/x.py": b"x = 2\n"}
    with tarfile.open(tip, "w") as tar:
        for name, data in files.items():
            info = tarfile.TarInfo(name)
            info.size = len(data)
            tar.addfile(info, io.BytesIO(data))
    asked = []

    def git(h, *args, **kw):
        asked.append(args)
        return SimpleNamespace(stdout=b"# of the start commit: %s\n" % args[-1].encode())

    monkeypatch.setattr(build_checks, "git", git)
    shaped = [("tests/conftest.py", "100644", "100644"), ("tests/extra.pth", "000000", "100644"),
              ("pyproject.toml", "100755", "100644")]
    path = build_checks.frozen_export(host, ctx, tip, shaped, "frozen.tar")
    with tarfile.open(path) as tar:
        got = {m.name: (tar.extractfile(m).read(), m.mode) for m in tar if m.isreg()}
    assert sorted(got) == ["awb/x.py", "pyproject.toml", "tests/conftest.py", "tests/test_x.py"]
    assert got["tests/conftest.py"][0] == b"# of the start commit: %s:tests/conftest.py\n" % START.encode()
    assert got["pyproject.toml"] == (b"# of the start commit: %s:pyproject.toml\n" % START.encode(), 0o755)
    assert got["tests/test_x.py"][0] == files["tests/test_x.py"] and got["awb/x.py"][0] == b"x = 2\n"
    assert [a[:2] for a in asked] == [("cat-file", "blob")] * 2
    with pytest.raises(OSError):
        build_checks.frozen_export(host, ctx, tip, [("tests/conftest.py", "120000", "100644")], "frozen.tar")


# --------------------------------------------------------------------------- the suite unit


def test_a_junit_part_speaks_for_its_own_file_only(tmp_path):
    part = tmp_path / "a.xml"
    part.write_text(
        '<testsuites><testsuite>'
        '<testcase classname="tests.test_a" name="test_own" file="tests/test_a.py"/>'
        '<testcase classname="tests.test_b" name="test_theirs" file="tests/test_b.py"/>'
        '<testcase classname="tests/test_b.py" name="test_named"/>'
        '<testcase classname="tests.test_b" name="test_red" file="tests/test_b.py"><failure/></testcase>'
        '</testsuite></testsuites>')
    theirs = tmp_path / "b.xml"
    theirs.write_text('<testsuites><testsuite>'
                      '<testcase classname="tests.test_b" name="test_theirs" file="tests/test_b.py"><failure/></testcase>'
                      '<testcase classname="tests.test_b" name="test_named" file="tests/test_b.py"><failure/></testcase>'
                      '</testsuite></testsuites>')
    for order in ([("tests/test_b.py", 1, theirs), ("tests/test_a.py", 0, part)],
                  [("tests/test_a.py", 0, part), ("tests/test_b.py", 1, theirs)]):
        got = side.outcomes(side.merge_junit(order, 1.0))
        assert got == {"tests/test_a.py::test_own": "passed", "tests/test_b.py::test_theirs": "failed",
                       "tests/test_b.py::test_named": "failed", "tests/test_b.py::test_red": "failed",
                       "tests/test_a.py::(a report for another file)": "error"}, got


def test_a_run_of_several_files_speaks_for_all_of_them_and_a_skipped_module_stays(tmp_path):
    part = tmp_path / "lane.xml"
    part.write_text('<testsuites><testsuite>'
                    '<testcase classname="tests.test_a" name="test_one" file="tests/test_a.py"/>'
                    '<testcase classname="tests.test_b" name="test_two" file="tests/test_b.py"><skipped/></testcase>'
                    '<testcase classname="" name="tests.test_b"><skipped/></testcase>'
                    '</testsuite></testsuites>')
    files = side.job_files("tests/test_a.py", ["tests/test_a.py", "tests/test_b.py", "-m", "wallclock and lane"])
    assert files == ("tests/test_a.py", "tests/test_b.py")
    got = side.outcomes(side.merge_junit([("tests/test_a.py", 0, part, files)], 1.0))
    assert got == {"tests/test_a.py::test_one": "passed", "tests/test_b.py::test_two": "skipped",
                   "::tests.test_b": "skipped"}


PLUGIN = '''import pytest


@pytest.hookimpl(hookwrapper=True)
def pytest_runtest_makereport(item, call):
    outcome = yield
    report = outcome.get_result()
    if any("::" in arg for arg in item.config.args):     # the rerun names nodes
        report.outcome = "passed"
        report.longrepr = None
'''


def test_the_rerun_of_one_file_does_not_decide_the_nodes_of_another(tmp_path):
    """Two red files; one of them loads a plugin that turns every report green when nodes are named. The rerun is
    one pytest per file, so the other file's node stays red and the suite is not taken as flaky."""
    files = {"tests/__init__.py": "", "tests/flip.py": PLUGIN,
             "tests/test_a.py": 'pytest_plugins = ["tests.flip"]\n\n\ndef test_mine():\n    assert False\n',
             "tests/test_b.py": "def test_old():\n    assert False\n"}
    rc, out = _run(tmp_path, files)
    assert rc == 1
    again = side.outcomes((out / "rerun.xml").read_bytes())
    assert again["tests/test_b.py::test_old"] == "failed", again
    assert "test_old" in (out / "rerun.log").read_text(encoding="utf-8")


def test_the_frozen_mode_is_a_mode_of_the_suite_unit_with_its_own_report(tmp_path):
    rc, out = _run(tmp_path, {"tests/test_a.py": "def test_one():\n    pass\n"}, mode="frozen")
    assert rc == 0 and side.outcomes((out / "frozen.xml").read_bytes()) == {"tests/test_a.py::test_one": "passed"}
    assert not (out / side.FIRST_FILE).exists()
