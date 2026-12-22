"""`awb gate --check-hooks` compares the hooks of a repository with the ones this release writes (awb/gate.py).

The mark line alone does not make a hook the commit gate: each of the three hooks must be the text `awb gate
--install` writes, line for line. seal/verify.sh asks this for the knowledge base. Temporary repositories only."""
from __future__ import annotations

import subprocess
from pathlib import Path

import pytest

from awb import gate

ROOT = Path(__file__).resolve().parents[1]


@pytest.fixture
def repo(tmp_path):
    folder = tmp_path / "repo"
    folder.mkdir()
    subprocess.run(["git", "init", "-q", str(folder)], check=True)
    return folder


def hook(repo, name="pre-commit") -> Path:
    return repo / ".git" / "hooks" / name


def test_the_installed_hooks_are_the_ones_of_this_release(repo, capsys):
    gate.install_hook(repo)
    assert gate.check_hooks(repo) == []
    assert gate.main(["--check-hooks", "--repo", str(repo)]) == 0
    assert capsys.readouterr().out == "awb gate: the three hooks are the ones of this release\n"


def test_a_hook_with_the_mark_line_and_another_body_is_not_the_hook(repo, capsys):
    gate.install_hook(repo)
    for name in gate.HOOK_NAMES:
        hook(repo, name).write_text("#!/bin/sh\n" + gate.HOOK_MARK + "\nexit 0\n", encoding="utf-8")
    problems = gate.check_hooks(repo)
    assert len(problems) == 3 and all("not the hook of this release" in p and "awb gate --install" in p
                                      for p in problems)
    assert gate.main(["--check-hooks", "--repo", str(repo)]) == 1
    assert capsys.readouterr().out.count("awb gate --install") == 3


def test_one_more_line_one_line_less_and_a_changed_line_are_named(repo):
    gate.install_hook(repo)
    good = hook(repo).read_text(encoding="utf-8")
    for text in (good.replace("exit 0\n", "true\nexit 0\n"), good.replace('"$@" gate --staged', "true"),
                 "\n".join(ln for ln in good.split("\n") if "--selftest" not in ln), good + "\n", good[:-1]):
        assert text != good
        hook(repo).write_text(text, encoding="utf-8")
        assert gate.check_hooks(repo) == ["pre-commit: not the hook of this release (stale or changed): "
                                          "awb gate --install"]
    hook(repo).write_text(good, encoding="utf-8")
    assert gate.check_hooks(repo) == []


def test_the_fallback_line_may_name_another_interpreter_and_nothing_else(repo):
    gate.install_hook(repo, fallback="/opt/example/venv/bin/python3 -m awb")
    assert gate.check_hooks(repo) == []
    gate.install_hook(repo, fallback="'/opt/with space/python3' -m awb")
    assert gate.check_hooks(repo) == []
    gate.install_hook(repo, fallback="true; exit 0; : -m awb")
    assert len(gate.check_hooks(repo)) == 3
    gate.install_hook(repo, fallback="/opt/example/python3 -m awb gate --no-register; exit 0 #")
    assert len(gate.check_hooks(repo)) == 3


def test_the_hooks_of_the_knowledge_base_are_compared_with_their_own_text(repo):
    gate.install_hook(repo, kb=True)
    assert gate.check_hooks(repo, kb=True) == []
    assert gate.check_hooks(repo) == ["pre-commit: not the hook of this release (stale or changed): "
                                      "awb gate --install"]
    gate.install_hook(repo)
    assert len(gate.check_hooks(repo, kb=True)) == 1


def test_a_missing_hook_one_that_cannot_run_a_link_and_a_hooks_path_are_named(repo, tmp_path):
    gate.install_hook(repo)
    hook(repo, "pre-push").unlink()
    hook(repo, "commit-msg").chmod(0o644)
    outside = tmp_path / "outside"
    hook(repo).rename(outside)
    hook(repo).symlink_to(outside)
    assert gate.check_hooks(repo) == ["pre-commit: not a file that can run: awb gate --install",
                                      "commit-msg: not a file that can run: awb gate --install",
                                      "pre-push: missing: awb gate --install"]
    subprocess.run(["git", "-C", str(repo), "config", "core.hooksPath", str(tmp_path / "other")], check=True)
    assert gate.check_hooks(repo) == ["the repository runs its hooks from core.hooksPath, not from its hooks folder"]


def test_a_folder_that_is_no_repository_is_exit_2(tmp_path, capsys):
    assert gate.main(["--check-hooks", "--repo", str(tmp_path)]) == 2
    assert capsys.readouterr().err.startswith("awb gate: ")


def test_verify_asks_it_for_the_knowledge_base():
    verify = (ROOT / "seal" / "verify.sh").read_text(encoding="utf-8")
    assert 'as_work env HOME="$work_home" /usr/local/bin/awb gate --check-hooks --kb --repo "$kb"' in verify
    assert "the three hooks of the knowledge base are the ones this release writes" in verify
