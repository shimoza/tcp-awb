"""A repeated seal/setup.sh keeps the owner of each file in the shared tree (2026-12-12): after the host move its
chown of the whole tree stopped the owner's jobs, who may replace only a file of his own in a sticky folder."""
import re
import subprocess
from pathlib import Path

import pytest

SETUP = Path(__file__).resolve().parent.parent / "seal" / "setup.sh"


def _step(tmp_path, owner: str | None) -> str:
    body = re.search(r"^step_moves\(\) \{\n.*?^\}\n", SETUP.read_text(encoding="utf-8"), re.M | re.S).group(0)
    if owner is not None:
        (tmp_path / "tcp-shared").mkdir()
    script = ('set -eu\nWORK_USER=awb WORK_GROUP=awb work_home="%s"\nrun() { echo "+ $*"; }\ninfo() { echo "# $*"; }\n'
              'move_folder() { :; }\nmove_projects() { :; }\nstat() { echo "%s"; }\n%s\nstep_moves\n'
              % (tmp_path, owner or "nobody", body))
    return subprocess.run(["bash", "-c", script], capture_output=True, text=True, check=True).stdout


def test_a_shared_tree_that_stands_on_the_work_side_keeps_its_file_owners(tmp_path):
    out = _step(tmp_path, "awb")
    shared = "%s/tcp-shared" % tmp_path
    assert "chown -R awb:awb %s\n" % shared not in out
    assert "+ chown awb:awb %s %s/outbox %s/ledger %s/tenants\n" % ((shared,) * 4) in out


@pytest.mark.parametrize("owner", [None, "ubuntu"])
def test_a_tree_that_just_moved_goes_to_the_work_user_whole(tmp_path, owner):
    assert "+ chown -R awb:awb %s/tcp-shared\n" % tmp_path in _step(tmp_path, owner)
