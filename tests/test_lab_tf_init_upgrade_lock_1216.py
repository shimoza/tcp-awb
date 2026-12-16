"""Ask 2026-12-16-tcp-bqxi-1: `awb lab run terraform init DIR -- -upgrade` in a folder with a lock file ended with
"The -upgrade flag conflicts with -lockfile=readonly". With -upgrade the unit leaves -lockfile=readonly out and the
rewritten lock file comes back to the folder; every other init keeps the lock file read only."""
from __future__ import annotations

import base64
import json

import pytest

from awb import labtfexec
from tests.test_lab_tf_unit import _req

FAKE = """#!/bin/sh
printf '%s\\n' "$*" >> "{log}"
for a in "$@"; do
  case "$a" in -chdir=*) dir="${{a#-chdir=}}";; esac
done
case " $* " in
  *" -upgrade "*) case " $* " in *" -lockfile=readonly "*) echo "conflict" >&2; exit 1;; esac
                  printf 'provider "registry.terraform.io/opentelekomcloud/opentelekomcloud" {{\\n  version = "1.37.15"\\n}}\\n' > "$dir/.terraform.lock.hcl";;
esac
exit 0
"""


def _fake(tmp_path):
    log = tmp_path / "argv.log"
    tf = tmp_path / "bin" / "terraform"
    tf.parent.mkdir()
    tf.write_text(FAKE.format(log=log), encoding="utf-8")
    tf.chmod(0o755)
    return str(tf), log


def _files():
    lock = b'provider "registry.terraform.io/opentelekomcloud/opentelekomcloud" {\n  version = "1.36.64"\n}\n'
    return {"terraform/lz/main.tf": base64.b64encode(b"# invented\n").decode(),
            "terraform/lz/.terraform.lock.hcl": base64.b64encode(lock).decode()}


def test_init_with_upgrade_runs_without_the_read_only_lock_file_and_gives_the_new_one_back(tmp_path):
    tf, log = _fake(tmp_path)
    answer = labtfexec.execute(_req(args=["init", "-input=false", "-no-color", "-upgrade"], files=_files()),
                               terraform=tf, mirror=str(tmp_path / "mirror"), work=str(tmp_path))
    assert answer["code"] == 0, base64.b64decode(answer["err"])
    line = log.read_text(encoding="utf-8")
    assert "-upgrade" in line and "-lockfile=readonly" not in line
    back = base64.b64decode(answer["files"][".terraform.lock.hcl"]).decode()
    assert '"1.37.15"' in back


@pytest.mark.parametrize("extra", [[], ["-reconfigure"], ["-migrate-state", "-force-copy"]])
def test_every_other_init_keeps_the_lock_file_read_only(tmp_path, extra):
    tf, log = _fake(tmp_path)
    answer = labtfexec.execute(_req(args=["init", "-input=false", "-no-color"] + extra, files=_files()),
                               terraform=tf, mirror=str(tmp_path / "mirror"), work=str(tmp_path))
    assert answer["code"] == 0
    assert "-lockfile=readonly" in log.read_text(encoding="utf-8")
    assert ".terraform.lock.hcl" not in answer["files"]
