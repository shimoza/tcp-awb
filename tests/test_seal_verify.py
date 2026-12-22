"""seal/verify.sh: a line that expects a refusal passes only when its control ran (denied_with).

The control is the planted action in a form that must succeed. A refusal counts only next to a control that ran, and
a host whose pdf tools run direct must say so in its host file. The functions are taken out of verify.sh and run
with stand-in commands in a temporary folder; nothing of the host is touched."""
from __future__ import annotations

import os
import re
import shutil
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
VERIFY = ROOT / "seal" / "verify.sh"
TEXT = VERIFY.read_text(encoding="utf-8")


def function(name: str) -> str:
    return re.search(r"^%s\(\) \{\n.*?^\}\n" % re.escape(name), TEXT, re.S | re.M).group(0)


def variable(name: str) -> str:
    return re.search(r"^%s='.*?'\n" % re.escape(name), TEXT, re.S | re.M).group(0)


def bash(script: str, tmp_path: Path, path: str | None = None) -> subprocess.CompletedProcess:
    head = "set -euo pipefail\nfails=0\nchecks=0\n" + function("report") + function("denied_with")
    env = dict(os.environ, PATH=path or os.environ["PATH"], HOME=str(tmp_path), TMPDIR=str(tmp_path))
    return subprocess.run(["/bin/bash", "-c", head + script], capture_output=True, text=True, timeout=60, env=env,
                          cwd=tmp_path)


def test_a_control_that_fails_is_a_fail_that_says_so(tmp_path):
    res = bash('dry_run=0\ndenied_with "the user cannot do it" false -- false\necho "fails=$fails"\n', tmp_path)
    assert res.returncode == 0, res.stderr
    assert res.stdout == "FAIL  the user cannot do it (the control did not run)\nfails=1\n"


def test_a_control_that_ran_and_a_refused_action_pass_and_an_allowed_action_fails(tmp_path):
    res = bash('dry_run=0\ndenied_with "refused" true -- false\ndenied_with "allowed" true -- true\n'
               'echo "fails=$fails checks=$checks"\n', tmp_path)
    assert res.stdout == "PASS  refused\nFAIL  allowed\nfails=1 checks=2\n"


def test_a_line_without_a_control_or_without_an_action_fails(tmp_path):
    res = bash('dry_run=0\ndenied_with "no control" -- false\ndenied_with "no action" true\n'
               'denied_with "no action either" true --\necho "fails=$fails"\n', tmp_path)
    assert res.stdout.count("(the control did not run)") == 3 and res.stdout.endswith("fails=3\n")


def test_the_dry_run_lists_the_line_and_its_control_and_runs_nothing(tmp_path):
    res = bash('dry_run=1\ndenied_with "the user cannot do it" touch ran -- touch ran\n', tmp_path)
    assert res.stdout == "CHECK the user cannot do it\nCHECK control: the user cannot do it\n"
    assert not (tmp_path / "ran").exists()


@pytest.mark.skipif(not shutil.which("git"), reason="git is not installed")
def test_the_push_check_fails_when_the_push_cannot_start_and_passes_on_a_refusal(tmp_path):
    closed = tmp_path / "closed.git"
    subprocess.run(["git", "init", "-q", "--bare", str(closed)], check=True)
    hook = closed / "hooks" / "pre-receive"
    hook.write_text("#!/bin/sh\nexit 1\n", encoding="utf-8")
    hook.chmod(0o755)
    open_ = tmp_path / "open.git"
    subprocess.run(["git", "init", "-q", "--bare", str(open_)], check=True)
    line = ('dry_run=0\n' + variable("PUSH_SH") + variable("PUSH_OWN_SH")
            + 'denied_with "cannot push" sh -c "$PUSH_OWN_SH" verify "$PUSH_SH" -- sh -c "$PUSH_SH" verify "$1"\n')
    assert bash("set -- %s\n" % closed + line, tmp_path).stdout == "PASS  cannot push\n"
    assert bash("set -- %s\n" % open_ + line, tmp_path).stdout == "FAIL  cannot push\n"
    # without git the push cannot start: the refusal is not counted
    bare = tmp_path / "bin"
    bare.mkdir()
    for tool in ("sh", "mktemp", "rm"):
        (bare / tool).symlink_to(shutil.which(tool))
    res = bash("set -- %s\n" % closed + line, tmp_path, path=str(bare))
    assert res.stdout == "FAIL  cannot push (the control did not run)\n"


def test_the_build_user_push_line_carries_its_control():
    assert ('denied_with "the build user cannot push into main.git" as_build sh -c "$PUSH_OWN_SH" verify "$PUSH_SH" '
            '-- \\\n        as_build sh -c "$PUSH_SH" verify "$build_root/main.git"\n') in TEXT
    assert '"control: the build user cannot push into main.git"' in function("build_dry")
