"""Suite speed and changed tests first (2026-12-22): the wall-clock tests of minutes run in a lane of their own beside
the alone runs while the queue keeps workers idle for them, and the tests of the changed files of a check run before
every other file, with a line in the run folder that says how they ended while the rest still runs. Every file still
runs and the whole suite decides. The trees are planted in tmp_path; the runner's world is the one of the selftest."""
from __future__ import annotations

import json
import os
import sys
import tarfile
import types
from pathlib import Path

import pytest

from awb import build, build_checks, build_unit_side as side, buildrun

MARKERS = '[tool.pytest.ini_options]\nmarkers = ["wallclock: alone", "lane: beside the alone runs"]\n'


def _stamp(order: Path) -> str:
    """The head of a planted test file: `_s(name, seconds)` sleeps and writes `name start end` into `order`."""
    return ('import os, time\nimport pytest\n\n\ndef _s(name, seconds=0.0):\n    t = time.time()\n'
            '    time.sleep(seconds)\n    open(%r, "a").write("%%s %%.3f %%.3f\\n" %% (name, t, time.time()))\n'
            % str(order))


def _lane_test(order: Path, rows: int) -> str:
    """A planted lane test that stays busy until `order` holds `rows` lines of other tests (a minute at most): how
    long that takes on a loaded machine decides nothing."""
    return ("\n\n@pytest.mark.wallclock\n@pytest.mark.lane\ndef test_minutes():\n    t = time.time()\n"
            "    while time.time() < t + 60:\n"
            "        if os.path.exists(%r) and len(open(%r).read().splitlines()) >= %d:\n            break\n"
            "        time.sleep(0.05)\n"
            "    open(%r, 'a').write('minutes %%.3f %%.3f\\n' %% (t, time.time()))\n"
            % (str(order), str(order), rows, str(order)))


def _rows(order: Path) -> dict[str, tuple[float, float]]:
    return {r.split()[0]: (float(r.split()[1]), float(r.split()[2])) for r in order.read_text().splitlines()}


def _tree(base: Path, files: dict[str, str]) -> Path:
    tree = base / "src"
    for rel, text in files.items():
        (tree / rel).parent.mkdir(parents=True, exist_ok=True)
        (tree / rel).write_text(text, encoding="utf-8")
    return tree


def _run(tmp_path: Path, files: dict[str, str], mode: str = "suite", tokens: tuple[str, ...] = ()):
    tree = _tree(tmp_path, files)
    tar = tmp_path / "tree.tar"
    with tarfile.open(tar, "w") as t:
        for rel in files:
            t.add(tree / rel, arcname=rel)
    root = tmp_path / "root"
    (root / "wt").mkdir(parents=True)
    with open(tar, "rb") as fin:
        rc = side.unit_suite(str(root), "B-012", "1", mode, sys.executable, list(tokens), fin)
    return rc, root / "wt" / "B-012-1.out"


# --------------------------------------------------------------------------- the lane

def test_the_marked_tests_of_a_wallclock_run_go_into_the_lane_and_the_others_stay_alone(tmp_path):
    tree = _tree(tmp_path, {"tests/test_a.py": "# pytest.mark.wallclock\n# pytest.mark.lane\n",
                            "tests/test_b.py": "# pytest.mark.wallclock\n"})
    pool = ("tests/test_pool.py", ["tests/test_pool.py"], "tests/test_pool.py")
    clock = ("tests/test_a.py", ["tests/test_a.py", "tests/test_b.py", "-m", "wallclock"], "the wall-clock tests")
    lane, alone = side.lane_runs(tree, [pool, clock])
    assert lane == [("tests/test_a.py", ["tests/test_a.py", "-m", "wallclock and lane"],
                     "the wall-clock tests of minutes of 1 file(s), in their lane")]
    assert alone == [pool, ("tests/test_a.py", ["tests/test_a.py", "tests/test_b.py", "-m", "wallclock and not lane"],
                            "the wall-clock tests")]
    only_b = ("tests/test_b.py", ["tests/test_b.py", "-m", "wallclock"], "b")
    assert side.lane_runs(tree, [pool, only_b]) == ([], [pool, only_b]), "no marked file: every run as it was"


def test_the_lane_starts_with_the_alone_runs_and_the_queue_does_not_wait_for_it(tmp_path):
    order = tmp_path / "order.txt"
    files = {"tests/test_q%d.py" % i: _stamp(order) + "\n\ndef test_t():\n    _s(os.path.basename(__file__), 0.2)\n"
             for i in range(4)}
    files["tests/test_clock.py"] = _stamp(order) + (
        "\n\ndef test_t():\n    _s('plain')\n\n\n@pytest.mark.wallclock\ndef test_bound():\n    _s('bound', 0.3)\n"
        + _lane_test(order, 6))
    files["pyproject.toml"] = MARKERS
    rc, out = _run(tmp_path, files)
    assert rc == 0
    rows = _rows(order)
    queued = [n for n in rows if n.startswith("test_q")] + ["plain"]
    assert len(rows) == 7 and len(queued) == 5
    assert all(rows["bound"][1] <= rows[n][0] for n in queued), "the short wall-clock test still runs before the queue"
    assert all(rows[n][1] < rows["minutes"][1] for n in queued), "the queue ran while the lane was still busy"
    got = side.outcomes((out / "suite.xml").read_bytes())
    assert len(got) == 7 and set(got.values()) == {"passed"}, "each case once: lane, alone and queue"
    log = (out / "suite.log").read_text(encoding="utf-8")
    assert "=== the wall-clock tests of minutes of 1 file(s), in their lane (exit 0" in log
    assert "=== tests/test_clock.py (wall-clock tests, alone) (exit 0" in log
    assert log.splitlines()[-1].startswith("=== the whole suite: 5 files on")


def test_while_the_lane_runs_the_queue_leaves_the_spare_workers_idle(tmp_path):
    order = tmp_path / "order.txt"
    files = {"tests/test_q%d.py" % i: _stamp(order) + "\n\ndef test_t():\n    _s(os.path.basename(__file__), 0.4)\n"
             for i in range(10)}
    files["tests/test_clock.py"] = _stamp(order) + _lane_test(order, 8)
    files["pyproject.toml"] = MARKERS
    tree = _tree(tmp_path, files)
    work = tmp_path / "w"
    work.mkdir()
    env = {"HOME": str(work), "PATH": os.environ.get("PATH", "/usr/bin:/bin"), "TMPDIR": str(work)}
    workers = side.LANE_SPARE + 1
    rc = side._suite_parallel(sys.executable, tree, work, env, tmp_path / "suite.log", tmp_path / "junit.xml", None,
                              workers=workers)
    assert rc == 0
    rows = _rows(order)
    lane = rows.pop("minutes")
    inside = sorted(v for v in rows.values() if lane[0] <= v[0] and v[1] <= lane[1])
    assert len(inside) >= 3, "the queue ran while the lane was busy"
    assert all(a[1] <= b[0] for a, b in zip(inside, inside[1:])), "one worker only: no two of them overlap"
    assert len(side.outcomes((tmp_path / "junit.xml").read_bytes())) == 11


def test_the_real_tree_has_the_lane_marker_registered_and_on_a_wallclock_test_only():
    import tomllib

    root = Path(__file__).resolve().parent.parent
    conf = tomllib.loads((root / "pyproject.toml").read_text(encoding="utf-8"))["tool"]["pytest"]["ini_options"]
    assert any(m.startswith("lane:") for m in conf["markers"])
    files = side.suite_files(root)
    lane, alone = side.lane_runs(root, side.alone_runs(side.suite_jobs(root, files)[0]))
    assert len(lane) == 1 and lane[0][1][-2:] == ["-m", "wallclock and lane"]
    assert any(args[-2:] == ["-m", "wallclock and not lane"] for _, args, _ in alone)
    for rel in lane[0][1][:-2]:
        text = (root / rel).read_text(encoding="utf-8")
        for block in text.split("\n\n\n"):
            if "@pytest.mark.lane" in block:
                assert "@pytest.mark.wallclock" in block, "%s: a lane test is a wall-clock test" % rel


# --------------------------------------------------------------------------- changed tests first, the unit side

def test_the_first_files_are_the_changed_tests_the_tests_named_after_a_module_and_the_ones_that_import_it(tmp_path):
    tree = _tree(tmp_path, {"tests/test_calc.py": "", "tests/test_calc_more.py": "", "tests/test_other.py": "",
                            "tests/test_user.py": "from awb import calc\n", "tests/test_deep.py": "import awb.tcp.board\n",
                            "tests/test_zz.py": ""})
    files = sorted("tests/" + p.name for p in (tree / "tests").iterdir())
    assert side.first_files(tree, files, []) == []
    assert side.first_files(tree, files, ["tests/test_zz.py", "tests/test_gone.py", "README.md"]) == ["tests/test_zz.py"]
    assert side.first_files(tree, files, ["awb/calc.py"]) == ["tests/test_calc.py", "tests/test_calc_more.py",
                                                              "tests/test_user.py"]
    assert side.first_files(tree, files, ["awb/tcp/board.py", "tests/test_other.py"]) == ["tests/test_deep.py",
                                                                                          "tests/test_other.py"]
    assert side.first_files(tree, files, ["../tests/test_zz.py", "/etc/passwd"]) == [], "a path is compared, never opened"


def test_a_module_that_most_files_import_puts_only_its_own_tests_first(tmp_path, monkeypatch):
    monkeypatch.setattr(side, "FIRST_MAX", 3)
    files = {"tests/test_u%d.py" % i: "from awb import config\n" for i in range(5)}
    files["tests/test_config.py"] = ""
    tree = _tree(tmp_path, files)
    names = sorted(files)
    assert side.first_files(tree, names, ["awb/config.py"]) == ["tests/test_config.py"]
    assert len(side.first_files(tree, names, names)) == 3, "never more than FIRST_MAX"


def test_the_changed_tests_run_before_every_other_file_and_the_out_folder_says_how_they_ended(tmp_path):
    order = tmp_path / "order.txt"
    files = {"tests/test_q%d.py" % i: _stamp(order) + "\n\ndef test_t():\n    _s(os.path.basename(__file__), 0.2)\n"
             for i in range(4)}
    files["tests/test_clock.py"] = _stamp(order) + ("\n\n@pytest.mark.wallclock\ndef test_bound():\n    _s('bound')\n")
    files["tests/test_zchanged.py"] = _stamp(order) + (
        "\n\ndef test_t():\n    _s('changed')\n\n\n@pytest.mark.wallclock\ndef test_bound():\n    _s('changed-bound')\n")
    files["pyproject.toml"] = MARKERS
    rc, out = _run(tmp_path, files, tokens=(side.CHANGED_ARG + "tests/test_zchanged.py", side.CHANGED_ARG + "README.md"))
    assert rc == 0
    rows = _rows(order)
    others = [n for n in rows if n not in ("changed", "changed-bound")]
    assert len(others) == 5
    assert rows["changed-bound"][1] <= rows["changed"][0], "its wall-clock test alone, before its other tests"
    assert all(rows["changed"][1] <= rows[n][0] for n in others), "then every other file, the alone runs included"
    first = json.loads((out / side.FIRST_FILE).read_text(encoding="utf-8"))
    assert first["files"] == 1 and first["passed"] == 2 and first["failed"] == 0 and first["red"] == []
    got = side.outcomes((out / "suite.xml").read_bytes())
    assert len(got) == 7 and set(got.values()) == {"passed"}
    log = (out / "suite.log").read_text(encoding="utf-8").splitlines()
    assert log[-2].startswith("=== the changed tests first: 1 files, 2 passed, 0 failed, 0 errors, 0 skipped after ")
    assert log[-1].startswith("=== the whole suite: 6 files on")


def test_a_red_changed_test_is_said_first_and_every_other_file_still_runs_and_the_suite_decides(tmp_path):
    files = {"tests/test_a.py": "def test_ok():\n    pass\n", "tests/test_b.py": "def test_ok():\n    pass\n",
             "tests/test_new.py": "def test_ok():\n    pass\n\n\ndef test_red():\n    assert 1 == 2\n"}
    rc, out = _run(tmp_path, files, tokens=(side.CHANGED_ARG + "tests/test_new.py",))
    assert rc == 1
    first = json.loads((out / side.FIRST_FILE).read_text(encoding="utf-8"))
    assert first["red"] == ["tests/test_new.py"] and first["failed"] == 1 and first["passed"] == 1
    assert first["nodes"] == ["tests/test_new.py::test_red"]
    got = side.outcomes((out / "suite.xml").read_bytes())
    assert got == {"tests/test_a.py::test_ok": "passed", "tests/test_b.py::test_ok": "passed",
                   "tests/test_new.py::test_ok": "passed", "tests/test_new.py::test_red": "failed"}
    assert side.outcomes((out / "rerun.xml").read_bytes()) == {"tests/test_new.py::test_red": "failed"}


def test_the_first_red_changed_file_is_said_while_the_other_changed_files_still_run(tmp_path):
    said = tmp_path / "root" / "wt" / "B-012-1.out" / side.FIRST_FILE
    seen = tmp_path / "seen.txt"
    slow = ("import os, time\n\n\ndef test_slow():\n    t = time.time()\n"
            "    while time.time() < t + 60 and not os.path.exists(%r):\n        time.sleep(0.05)\n"
            "    open(%r, 'w').write(open(%r).read() if os.path.exists(%r) else 'nothing')\n"
            % (str(said), str(seen), str(said), str(said)))
    files = {"tests/test_a_slow.py": slow, "tests/test_b_red.py": "def test_red():\n    assert 1 == 2\n",
             "tests/test_c.py": "def test_ok():\n    pass\n"}
    rc, out = _run(tmp_path, files, tokens=(side.CHANGED_ARG + "tests/test_a_slow.py",
                                            side.CHANGED_ARG + "tests/test_b_red.py"))
    assert rc == 1
    early = json.loads(seen.read_text(encoding="utf-8"))
    assert early["red"] == ["tests/test_b_red.py"] and early["failed"] == 1 and early["files"] == 2
    assert early["passed"] == 0, "written while the slow changed file was still running"
    last = json.loads(said.read_text(encoding="utf-8"))
    assert last["red"] == ["tests/test_b_red.py"] and last["passed"] == 1 and last["failed"] == 1
    assert len(side.outcomes((out / "suite.xml").read_bytes())) == 3


def test_without_changed_paths_and_in_the_baseline_nothing_runs_first_and_no_file_says_so(tmp_path):
    files = {"tests/test_a.py": "def test_ok():\n    pass\n"}
    rc, out = _run(tmp_path / "plain", files)
    assert rc == 0 and not (out / side.FIRST_FILE).exists()
    assert "changed tests first" not in (out / "suite.log").read_text(encoding="utf-8")
    rc, out = _run(tmp_path / "base", files, mode="base", tokens=(side.CHANGED_ARG + "tests/test_a.py",))
    assert rc == 0 and not (out / side.FIRST_FILE).exists()
    assert side.outcomes((out / "base.xml").read_bytes()) == {"tests/test_a.py::test_ok": "passed"}, \
        "the changed paths are no pytest arguments"
    rc, out = _run(tmp_path / "other", files, tokens=(side.CHANGED_ARG + "awb/unrelated.py",))
    assert rc == 0 and not (out / side.FIRST_FILE).exists(), "no test file belongs to the change"


def test_a_first_file_of_an_earlier_suite_in_the_out_folder_is_removed(tmp_path):
    files = {"tests/test_a.py": "def test_ok():\n    pass\n"}
    tree = _tree(tmp_path, files)
    tar = tmp_path / "tree.tar"
    with tarfile.open(tar, "w") as t:
        t.add(tree / "tests/test_a.py", arcname="tests/test_a.py")
    out = tmp_path / "root" / "wt" / "B-012-1.out"
    out.mkdir(parents=True)
    (out / side.FIRST_FILE).write_text('{"red": ["tests/test_old.py"]}', encoding="utf-8")
    with open(tar, "rb") as fin:
        assert side.unit_suite(str(tmp_path / "root"), "B-012", "1", "suite", sys.executable, [], fin) == 0
    assert not (out / side.FIRST_FILE).exists()


# --------------------------------------------------------------------------- changed tests first, the owner side

def _host(names: bytes, fail: bool = False):
    def git_run(cmd, **kw):
        assert cmd[-5:-2] == ["--name-only", "--no-renames", "-z"], cmd
        return types.SimpleNamespace(returncode=1 if fail else 0, stdout=names, stderr=b"")

    return types.SimpleNamespace(main_git=Path("/nonexistent/main.git"), git_run=git_run)


def _ctx(start: str = "a" * 40, tip: str = "b" * 40):
    return types.SimpleNamespace(start=start, tip=tip)


def test_the_changed_paths_of_a_check_are_plain_python_names_of_the_two_folders_only():
    names = b"awb/calc.py\0tests/test_calc.py\0README.md\0awb/tcp/board.py\0tests/fixtures.py\0"
    assert build_checks.changed_args(_host(names), _ctx()) == tuple(
        side.CHANGED_ARG + n for n in ("awb/calc.py", "tests/test_calc.py", "awb/tcp/board.py", "tests/fixtures.py"))
    odd = b"awb/../x.py\0tests/-x.py\0tests/a b.py\0awb/x.py\nawb/y.py\0/awb/x.py\0tests/\xff.py\0seal/x.py\0"
    assert build_checks.changed_args(_host(odd), _ctx()) == ()
    assert build_checks.changed_args(_host(b"awb/calc.py\0", fail=True), _ctx()) == ()
    assert build_checks.changed_args(_host(b"awb/calc.py\0"), _ctx(start="main")) == (), "two commit ids or nothing"
    many = b"".join(b"awb/m%d.py\0" % i for i in range(build_checks.CHANGED_MAX + 1))
    assert build_checks.changed_args(_host(many), _ctx()) == (), "a broad change runs in the usual order"


def test_the_line_of_the_changed_tests_holds_counts_fixed_words_and_plain_test_file_names():
    green = {"files": 3, "passed": 57, "failed": 0, "error": 0, "skipped": 1, "seconds": 48, "red": [], "nodes": []}
    assert build_checks.first_line(green) == "changed tests green: 57 passed in 3 files after 48 s"
    red = dict(green, failed=2, error=1, red=["tests/test_a.py", "tests/test_b.py"])
    line = build_checks.first_line(red)
    assert line == ("changed tests red: 3 failed in 3 files after 48 s (tests/test_a.py, tests/test_b.py); "
                    "the whole suite still runs and decides")
    assert build.FIRST_RE.fullmatch(line) and build.FIRST_RE.fullmatch(build_checks.first_line(green))
    planted = dict(red, red=["tests/test_a.py", "tests/test_x.py; rm -rf /"])
    line = build_checks.first_line(planted)
    assert "rm -rf" not in line and "(2 files)" in line and build.FIRST_RE.fullmatch(line)
    six = dict(red, red=["tests/test_%d.py" % i for i in range(7)])
    assert "tests/test_4.py and 2 more)" in build_checks.first_line(six)
    for bad in (None, [], {"files": 1}, dict(green, passed="many"), dict(green, red="tests/test_a.py"),
                dict(green, seconds=-1), dict(green, files=10 ** 9)):
        assert build_checks.first_line(bad) is None


@pytest.fixture
def runs(tmp_path, monkeypatch):
    r = tmp_path / "runs"
    monkeypatch.setenv("AWB_BUILD_QUEUE", str(tmp_path / "queue"))
    monkeypatch.setenv("AWB_BUILD_RUNS", str(r))
    return r


RED = ("changed tests red: 2 failed in 3 files after 48 s (tests/test_a.py); the whole suite still runs and decides")
GREEN = "changed tests green: 57 passed in 3 files after 48 s"


def _check(runs: Path, state: str = "running", first: str | None = None) -> build.Run:
    run = build.new_check(runs)
    (run.folder / "head").write_text("a" * 40 + "\n")
    build.write_state(run.folder, state)
    if first is not None:
        (run.folder / "first").write_text(first + "\n", encoding="utf-8")
    return build.latest(run.id, runs)


def test_the_runner_copies_the_line_from_the_out_folder_into_the_run_folder_once(tmp_path, runs):
    run = _check(runs)
    out = tmp_path / "out"
    out.mkdir()
    host = types.SimpleNamespace(out=lambda tid, n: out, uid=os.geteuid)
    ctx = types.SimpleNamespace(tid=run.id, n=run.n, folder=run.folder, first=None)
    build_checks.note_first(host, ctx)
    assert ctx.first is None and not (run.folder / "first").exists(), "nothing yet: it looks again at the next poll"
    (out / side.FIRST_FILE).write_text(json.dumps({"files": 1, "passed": 0, "failed": 1, "error": 0, "skipped": 0,
                                                   "seconds": 7, "red": ["tests/test_a.py"], "nodes": []}))
    build_checks.note_first(host, ctx)
    assert (run.folder / "first").read_text(encoding="utf-8").startswith("changed tests red: 1 failed in 1 files")
    (run.folder / "first").unlink()
    build_checks.note_first(host, ctx)
    assert not (run.folder / "first").exists(), "read once per suite"
    ctx.first = None
    (out / side.FIRST_FILE).write_text("not json")
    build_checks.note_first(host, ctx)
    assert ctx.first == "" and not (run.folder / "first").exists(), "a file of another form is no line"


def test_list_and_the_one_line_of_a_running_check_carry_the_line_and_an_ended_check_does_not(runs):
    run = _check(runs, first=RED)
    assert build.line(run).endswith("; " + RED) and build.line(run).startswith("build check C-001 running since ")
    assert [ln for ln in build.list_lines(runs=runs) if ln.startswith("C-001")][0].endswith("; " + RED)
    build.write_state(run.folder, "red: suite")
    ended = build.latest(run.id, runs)
    assert "changed tests" not in build.line(ended)
    assert "changed tests" not in [ln for ln in build.list_lines(runs=runs) if ln.startswith("C-001")][0]
    other = _check(runs, first="changed tests red: text of another form")
    assert build.line(other) == "build check C-002 running since %s" % build._hm(other.since)


def test_status_ended_says_a_red_line_of_a_running_check_once_and_a_green_one_never(runs):
    _check(runs, first=RED)
    _check(runs, first=GREEN)
    assert build.ended_lines(runs) == ["build check C-001 running; " + RED]
    assert build.ended_lines(runs) == []
    build.write_state(runs / "C-001" / "1", "red: suite")
    (line,) = build.ended_lines(runs)
    assert line.startswith("build check C-001 red: suite"), "the end of the check is still said"


def test_wait_ends_with_exit_three_at_a_red_line_once_and_the_next_wait_waits_for_the_end(runs, capsys):
    _check(runs, first=RED)
    sleeps = []
    assert build.cmd_wait(["C-001"], runs=runs, sleep=sleeps.append) == 3
    assert capsys.readouterr().out.strip() == "build check C-001 running; " + RED
    assert sleeps == []

    def end(_seconds):
        sleeps.append(1)
        build.write_state(runs / "C-001" / "1", "passed")

    assert build.cmd_wait(["C-001"], runs=runs, sleep=end) == 0
    assert sleeps == [1] and capsys.readouterr().out.startswith("C-001  passed  ")
    _check(runs, first=GREEN)
    assert build.cmd_wait(["C-002"], runs=runs, timeout=0, sleep=sleeps.append) == 2, "a green line ends no wait"


def test_a_task_of_the_runner_runs_the_tests_of_its_changed_module_first_and_keeps_the_line(tmp_path):
    w = buildrun.World(tmp_path / "w")
    try:
        run = w.run("good")
        assert run.state == "done"
        line = (run.folder / "first").read_text(encoding="utf-8").strip()
        assert build.FIRST_RE.fullmatch(line) and line.startswith("changed tests green: ") and " in 1 files " in line
        log = (run.folder / "suite.log").read_text(encoding="utf-8")
        assert "=== the changed tests first: 1 files, " in log
    finally:
        w.close()
