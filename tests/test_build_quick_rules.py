"""build quick, the stages of 2026-12-04: the test list, the repository rules and the note on lost tests.

They are the reasons a full check was red again and again without a fault in the changed module: a count of
build/tests.json that is not the length of its list, a rule over the whole repository (the deploy map, the words of
the tests, the generated COMMANDS.md and so on) and a test that is gone. Each fault is planted in a scratch tree.
"""
from __future__ import annotations

import io
import json
import re
import shutil
import subprocess
from pathlib import Path

import pytest

from awb import buildquick

ROOT = Path(__file__).resolve().parent.parent
RULE = "tests/test_codes.py::test_no_module_spells_a_code_pattern_of_its_own"


def _git(root: Path, *args: str) -> None:
    subprocess.run(["git", "-C", str(root), "-c", "user.name=t", "-c", "user.email=t@example.invalid", *args],
                   check=True, capture_output=True, stdin=subprocess.DEVNULL)


def _rows(n: int) -> list[dict]:
    return [{"id": "X-%d" % i, "phase": "T", "name": "row %d" % i, "run": ".venv/bin/pytest tests/test_one.py::test_a",
             "status": "passing"} for i in range(n)]


def _write_list(root: Path, rows: list[dict], total: int) -> None:
    (root / "build").mkdir(exist_ok=True)
    (root / "build" / "tests.json").write_text(json.dumps({"tests": rows, "total_tests": total}), encoding="utf-8")


@pytest.fixture
def small(tmp_path):
    """A small git tree with one test file of two tests and a test list of two rows, committed on main."""
    root = tmp_path / "small"
    (root / "tests").mkdir(parents=True)
    (root / "tests" / "test_one.py").write_text("def test_a():\n    pass\n\n\ndef test_b():\n    pass\n",
                                                encoding="utf-8")
    _write_list(root, _rows(2), 2)
    _git(root, "init", "-q", "-b", "main")
    _git(root, "add", "-A")
    _git(root, "commit", "-q", "-m", "base")
    return root


def test_the_test_list_names_a_count_that_is_not_the_length_and_the_number_to_set(small):
    assert buildquick.test_list_problems(small) == []
    _write_list(small, _rows(3), 2)
    assert buildquick.test_list_problems(small) == [
        "build/tests.json: total_tests is 2, the list has 3 rows (set total_tests to 3)"]
    _write_list(small, _rows(3), 3)
    assert buildquick.test_list_problems(small) == []


def test_the_test_list_names_an_id_that_is_there_twice_and_a_file_that_is_no_json(small):
    _write_list(small, _rows(2) + _rows(1), 3)
    assert buildquick.test_list_problems(small) == ["build/tests.json: an id is there twice: X-0"]
    (small / "build" / "tests.json").write_text("{", encoding="utf-8")
    assert buildquick.test_list_problems(small) == ["build/tests.json is not readable JSON"]
    (small / "build" / "tests.json").write_text('{"tests": [1]}', encoding="utf-8")
    assert buildquick.test_list_problems(small) == ["build/tests.json has no list of tests with ids"]


def test_a_new_row_that_runs_a_missing_test_is_named_and_a_row_of_the_base_is_not_judged(small):
    new = dict(_rows(1)[0], id="X-9", run=".venv/bin/pytest tests/test_one.py::test_not_there")
    other = dict(_rows(1)[0], id="X-8", run=".venv/bin/pytest tests/test_no_file.py")
    _write_list(small, _rows(2) + [new, other], 4)
    found = buildquick.test_list_problems(small)
    assert found == ["build/tests.json: 2 row(s) run a test that does not exist: "
                     "X-9 runs tests/test_one.py::test_not_there, X-8 runs tests/test_no_file.py"]
    # the same rows once they are in the base: the full check refuses a change of a row of the base, so quick is
    # silent about them
    _git(small, "add", "-A")
    _git(small, "commit", "-q", "-m", "rows")
    assert buildquick.test_list_problems(small) == []


def test_a_removed_and_a_renamed_test_are_lost_and_a_new_test_or_file_is_not(small):
    assert buildquick.lost_tests(small) == []
    one = small / "tests" / "test_one.py"
    one.write_text("def test_a():\n    pass\n\n\ndef test_b_renamed():\n    pass\n\n\ndef test_c():\n    pass\n",
                   encoding="utf-8")
    (small / "tests" / "test_two.py").write_text("def test_new():\n    pass\n", encoding="utf-8")
    assert buildquick.lost_tests(small) == ["tests/test_one.py::test_b"]
    _git(small, "checkout", "-q", "-b", "work")
    _git(small, "add", "-A")
    _git(small, "commit", "-q", "-m", "renamed")
    assert buildquick.lost_tests(small) == ["tests/test_one.py::test_b"]      # in the commits too, not only the tree
    one.unlink()
    assert buildquick.lost_tests(small) == ["tests/test_one.py::test_a", "tests/test_one.py::test_b"]
    assert buildquick.lost_tests(small, "no-such-ref") is None


def test_every_repository_rule_names_a_test_that_exists():
    """A rule that was renamed would drop out of quick without a word."""
    assert len(buildquick.REPO_RULES) == len(set(buildquick.REPO_RULES)) >= 9
    for rule in buildquick.REPO_RULES:
        path, _, name = rule.partition("::")
        text = (ROOT / path).read_text(encoding="utf-8")
        assert not name or re.search(r"^def %s\(" % re.escape(name), text, re.M), rule
    assert buildquick.is_whole(ROOT)


@pytest.fixture
def whole(tmp_path, monkeypatch):
    """A scratch git tree that counts as a whole working copy, with one repository rule (the code patterns)."""
    root = tmp_path / "tree"
    ignore = shutil.ignore_patterns("__pycache__", "*.pyc")
    for part in ("awb", "rules"):
        shutil.copytree(ROOT / part, root / part, ignore=ignore)
    (root / "tests").mkdir()
    helpers = [p.name for p in (ROOT / "tests").iterdir() if p.is_file() and not p.name.startswith("test_")]
    for name in helpers + ["test_codes.py", "test_price.py"]:
        shutil.copy(ROOT / "tests" / name, root / "tests" / name)
    (root / "tools").mkdir()
    (root / "seal").mkdir()
    (root / "tools" / "gen_docs.py").write_text("", encoding="utf-8")
    (root / "COMMANDS.md").write_text("", encoding="utf-8")
    _write_list(root, _rows(2), 2)
    _git(root, "init", "-q", "-b", "main")
    _git(root, "add", "-A")
    _git(root, "commit", "-q", "-m", "base")
    monkeypatch.setattr(buildquick, "REPO_RULES", (RULE,))
    return root


def _quick(root: Path) -> tuple[int, str]:
    out = io.StringIO()
    return buildquick.quick(root, "main", out), out.getvalue()


def test_quick_in_a_whole_working_copy_runs_the_test_list_and_the_rules_and_is_red_at_each_planted_fault(whole):
    code, text = _quick(whole)
    assert code == 0, text
    ran = next(ln for ln in text.splitlines() if ln.startswith("quick: ran "))
    assert ran.index(buildquick.IMPORT_RULES[0]) < ran.index("build/tests.json") < ran.index(RULE) \
        < ran.index("awb gate --selftest")
    # the count of the test list: red before a test of the rules runs
    _write_list(whole, _rows(3), 2)
    code, text = _quick(whole)
    assert code == 1
    assert "quick: red at test list: build/tests.json: total_tests is 2, the list has 3 rows" in text
    assert RULE not in text and "awb gate --selftest" not in text
    _write_list(whole, _rows(2), 2)
    # a rule over the whole repository: a module that spells a code pattern of its own
    target = whole / "awb" / "handover.py"
    target.write_text(target.read_text(encoding="utf-8") + '\nPLANTED = r"tcp-[a-z2-7]{4}"\n', encoding="utf-8")
    code, text = _quick(whole)
    assert code == 1
    assert "quick: red at repository rules: " + RULE in text
    assert "awb gate --selftest" not in text


def test_quick_names_a_lost_test_in_a_note_and_stays_green(whole):
    lost = whole / "tests" / "test_codes.py"
    text = lost.read_text(encoding="utf-8")
    name = re.search(r"^def (test_\w+)\(", text, re.M).group(1)
    assert name != RULE.partition("::")[2]
    lost.write_text(text.replace("def %s(" % name, "def %s_renamed(" % name, 1), encoding="utf-8")
    code, out = _quick(whole)
    assert code == 0, out
    assert "quick: note: 1 test(s) of main are gone from their file (tests/test_codes.py::%s)" % name in out
    assert "red: tests lost" in out and "--tests-replaced" in out
    assert out.rstrip().splitlines()[-1].startswith("quick: green in ")


def test_a_partial_tree_runs_neither_the_test_list_nor_the_rules(tmp_path):
    assert not buildquick.is_whole(tmp_path)
    (tmp_path / "build").mkdir()
    (tmp_path / "build" / "tests.json").write_text("{}", encoding="utf-8")
    assert not buildquick.is_whole(tmp_path)
