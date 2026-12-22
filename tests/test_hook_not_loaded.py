"""A hook that cannot be loaded lets nothing pass for a guarded user (awb/__main__.py, awb/cli.py).

The client blocks on exit 2 only. When a module of the release does not load, the hooks that guard a prompt, a
write or a tool call end with exit 2 and one fixed line for the work user and the build user. The session
start says that the start is refused. Another user and every other command get the error as before. The trees are
copies in a temporary folder with one planted fault; the host file is an invented one."""
from __future__ import annotations

import json
import os
import pwd
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

from awb import __main__ as entry
from awb import cli

ROOT = Path(__file__).resolve().parents[1]
ME = pwd.getpwuid(os.geteuid()).pw_name
BLOCKING = ("prompt", "pre-write", "pre-tool", "post-write")
RAISE = 'raise RuntimeError("planted")\n'
BROKEN = "def planted(:\n"


def host_file(tmp_path: Path, guarded: bool, build: bool = False) -> Path:
    path = tmp_path / ("guarded.conf" if guarded else "other.conf")
    name = ME if guarded else "awb-example-user"
    path.write_text("shared = /srv/example\nwork_user = %s\n" % ("awb-example-work" if build else name)
                    + ("build_user = %s\n" % name if build else ""), encoding="utf-8")
    return path


def tree(tmp_path: Path, conf: Path, fault: dict[str, str]) -> Path:
    """A copy of the package with FAULT ({file in awb/: new text}) and the host file of the test."""
    root = tmp_path / "tree"
    if root.exists():
        shutil.rmtree(root)
    shutil.copytree(ROOT / "awb", root / "awb", ignore=shutil.ignore_patterns("__pycache__", "web", "*.html"))
    main = root / "awb" / "__main__.py"
    text = main.read_text(encoding="utf-8")
    assert text.count('HOST_FILE = "/etc/awb/paths.conf"') == 1
    main.write_text(text.replace('HOST_FILE = "/etc/awb/paths.conf"', "HOST_FILE = %r" % str(conf)),
                    encoding="utf-8")
    for name, body in fault.items():
        (root / "awb" / name).write_text(body, encoding="utf-8")
    return root


def run(root: Path, *args: str) -> subprocess.CompletedProcess:
    env = {k: v for k, v in os.environ.items() if not k.startswith(("AWB_", "PYTHON"))}
    env["PYTHONDONTWRITEBYTECODE"] = "1"
    return subprocess.run([sys.executable, "-m", "awb", *args], cwd=root, env=env, input="{}", capture_output=True,
                          text=True, timeout=60)


@pytest.mark.parametrize("fault", [{"cli.py": RAISE}, {"cli.py": BROKEN}, {"hooks.py": RAISE},
                                   {"hooks.py": BROKEN}, {"receipt.py": RAISE}],
                         ids=["cli raises", "cli syntax", "hooks raises", "hooks syntax", "a part raises"])
def test_a_blocking_hook_of_a_guarded_user_ends_with_exit_2_and_the_fixed_line(tmp_path, fault):
    root = tree(tmp_path, host_file(tmp_path, True), fault)
    for name in BLOCKING:
        res = run(root, "hook", name)
        assert res.returncode == 2, (name, res.stderr[-300:])
        assert res.stderr.splitlines()[-1] == "awb hook %s: the hook did not run, nothing passes unchecked" % name
        assert res.stdout == ""


def test_the_build_user_of_the_host_file_is_guarded_too(tmp_path):
    root = tree(tmp_path, host_file(tmp_path, True, build=True), {"hooks.py": RAISE})
    assert run(root, "hook", "pre-tool").returncode == 2


def test_the_session_start_of_a_guarded_user_says_that_the_start_is_refused(tmp_path):
    root = tree(tmp_path, host_file(tmp_path, True), {"hooks.py": RAISE})
    res = run(root, "hook", "session-start")
    assert res.returncode == 0
    out = json.loads(res.stdout)["hookSpecificOutput"]
    assert out["hookEventName"] == "SessionStart" and out["additionalContext"].startswith("Start refused: ")


def test_another_user_and_another_hook_get_the_error_as_before(tmp_path):
    other = tree(tmp_path, host_file(tmp_path, False), {"hooks.py": RAISE})
    for name in BLOCKING + ("session-start",):
        res = run(other, "hook", name)
        assert res.returncode == 1 and "RuntimeError: planted" in res.stderr and res.stdout == ""
    guarded = tree(tmp_path, host_file(tmp_path, True), {"hooks.py": RAISE})
    for name in ("stop", "compact"):
        assert run(guarded, "hook", name).returncode == 1


def test_another_command_fails_as_before_also_for_a_guarded_user(tmp_path):
    root = tree(tmp_path, host_file(tmp_path, True), {"cli.py": RAISE})
    res = run(root, "gate", "--selftest")
    assert res.returncode == 1 and "RuntimeError: planted" in res.stderr


def test_a_tree_without_a_fault_runs_the_hook(tmp_path):
    root = tree(tmp_path, host_file(tmp_path, False), {})
    res = run(root, "hook", "no-such-hook")
    assert res.returncode == 1 and "did not run" not in res.stderr      # a usage error of the real hook


def test_who_is_guarded_is_read_from_the_host_file(tmp_path, monkeypatch):
    monkeypatch.setattr(entry, "HOST_FILE", str(host_file(tmp_path, True)))
    assert entry.hook_user_guarded()
    monkeypatch.setattr(entry, "HOST_FILE", str(host_file(tmp_path, True, build=True)))
    assert entry.hook_user_guarded()
    monkeypatch.setattr(entry, "HOST_FILE", str(host_file(tmp_path, False)))
    assert not entry.hook_user_guarded()
    assert entry.hook_did_not_run("prompt") is None
    # no host file, one without a work user and one that cannot be read guard this user
    monkeypatch.setattr(entry, "HOST_FILE", str(tmp_path / "none.conf"))
    assert entry.hook_user_guarded()
    empty = tmp_path / "empty.conf"
    empty.write_text("shared = /srv/example\n", encoding="utf-8")
    monkeypatch.setattr(entry, "HOST_FILE", str(empty))
    assert entry.hook_user_guarded()
    monkeypatch.setattr(entry, "HOST_FILE", str(tmp_path))
    assert entry.hook_user_guarded()
    assert entry.hook_did_not_run("stop") is None and entry.hook_did_not_run("selftest") is None


def test_the_dispatcher_answers_a_hook_module_that_raises(tmp_path, monkeypatch, capsys):
    import importlib

    def broken(name):
        raise RuntimeError("planted")

    monkeypatch.setattr(importlib, "import_module", broken)
    monkeypatch.setattr(entry, "HOST_FILE", str(host_file(tmp_path, True)))
    assert cli._delegate("hook", ["pre-write"]) == 2
    assert capsys.readouterr().err == "awb hook pre-write: the hook did not run, nothing passes unchecked\n"
    with pytest.raises(RuntimeError):
        cli._delegate("gate", ["--selftest"])
    monkeypatch.setattr(entry, "HOST_FILE", str(host_file(tmp_path, False)))
    with pytest.raises(RuntimeError):
        cli._delegate("hook", ["pre-write"])
