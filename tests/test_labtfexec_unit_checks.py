"""The Terraform unit checks a request itself, whoever sent it (awb/labtfexec.py): no provisioner, no configuration
in JSON, no provider outside the two of a lab run, no apply without a plan file. The terraform here is a stand-in
that records what it was asked; every key is invented."""
from __future__ import annotations

import base64
import json
import sys

import pytest

from awb import labterraform, labtfexec

FAKE = r'''#!%s
import json, os, sys
args = sys.argv[1:]
folder = args[0].split("=", 1)[1]
with open(os.environ["PATH_SEEN"] if "PATH_SEEN" in os.environ else %r, "a") as fh:
    fh.write(json.dumps({"cmd": args[1], "token": bool(os.environ.get("OS_SECURITY_TOKEN"))}) + "\n")
if args[1] == "init" and os.path.exists(os.path.join(folder, "upgrade-adds.txt")):
    open(os.path.join(folder, ".terraform.lock.hcl"), "a").write(open(os.path.join(folder, "upgrade-adds.txt")).read())
sys.exit(0)
'''
LOCK = 'provider "%s" {\n  version = "1.0.0"\n}\n'
PLAIN = b'resource "opentelekomcloud_vpc_v1" "a" {\n  name = "tcp-q7m4-lab-1"\n  cidr = "10.0.0.0/16"\n}\n'
EXEC = (b'resource "terraform_data" "x" {\n  provisioner "local-exec" {\n    command = "id > marker"\n  }\n}\n')


@pytest.fixture
def unit(tmp_path):
    seen = tmp_path / "seen.jsonl"
    fake = tmp_path / "bin" / "terraform"
    fake.parent.mkdir()
    fake.write_text(FAKE % (sys.executable, str(seen)), encoding="utf-8")
    fake.chmod(0o755)
    work = tmp_path / "work"
    work.mkdir()

    def run(files: dict[str, bytes], args=None):
        req = {"v": 1, "dir": "terraform/lz", "seconds": 600,
               "args": args or ["plan", "-input=false", "-no-color", "-out=.awb-lab-run-x.tfplan"],
               "env": {"OS_ACCESS_KEY": "TMPAKINVENTED", "OS_SECURITY_TOKEN": "tok"},
               "files": {"terraform/lz/" + k: base64.b64encode(v).decode() for k, v in files.items()}}
        answer = labtfexec.execute(req, terraform=str(fake), mirror=str(tmp_path / "mirror"), work=str(work))
        cmds = [json.loads(x) for x in seen.read_text().splitlines()] if seen.exists() else []
        return answer, base64.b64decode(answer["err"]).decode(), cmds

    return run


def lock(*names) -> bytes:
    return "".join(LOCK % n for n in names).encode()


@pytest.mark.parametrize("text", [
    EXEC,
    b'resource "opentelekomcloud_vpc_v1" "a" {\n\tprovisioner "remote-exec" {\n  }\n}\n',
    b'resource "opentelekomcloud_vpc_v1" "a" { /* x */\n  provisioner   "file"   {\n  }\n}\n',
    b'resource "opentelekomcloud_vpc_v1" "a" {\n  connection {\n    host = "x"\n  }\n}\n',
])
def test_a_provisioner_never_reaches_terraform(unit, text):
    answer, err, cmds = unit({"main.tf": PLAIN, "modules/m/x.tf": text, ".terraform.lock.hcl":
                              lock(labterraform.PROVIDER)})
    assert answer["code"] == 2 and "a provisioner" in err and "modules/m/x.tf" in err
    assert cmds == [] and answer["files"] == {}


def test_a_configuration_in_json_never_reaches_terraform(unit):
    answer, err, cmds = unit({"main.tf.json": b'{"resource": {}}'})
    assert answer["code"] == 2 and ".tf.json" in err and cmds == []


@pytest.mark.parametrize("name", ["registry.terraform.io/hashicorp/http", "registry.terraform.io/hashicorp/aws",
                                  "registry.terraform.io/hashicorp/external"])
def test_a_provider_outside_the_two_of_a_lab_run_is_refused_before_the_init(unit, name):
    answer, err, cmds = unit({"main.tf": PLAIN, ".terraform.lock.hcl": lock(labterraform.PROVIDER, name)})
    assert answer["code"] == 2 and "the lock file names the provider " + name in err and cmds == []


def test_a_provider_an_init_added_is_refused_before_the_command_with_the_credential(unit):
    adds = lock("registry.terraform.io/hashicorp/http")
    answer, err, cmds = unit({"main.tf": PLAIN, ".terraform.lock.hcl": lock(labterraform.PROVIDER),
                              "upgrade-adds.txt": adds})
    assert answer["code"] == 2 and "hashicorp/http" in err
    assert [c["cmd"] for c in cmds] == ["init"] and not cmds[0]["token"]


def test_an_apply_names_a_plan_file(unit):
    answer, err, cmds = unit({"main.tf": PLAIN}, ["apply", "-input=false", "-no-color", "-auto-approve"])
    assert answer["code"] == 2 and "plan file" in err and cmds == []
    answer, err, cmds = unit({"main.tf": PLAIN, ".awb-lab-run-x.tfplan": b"{}",
                              ".terraform.lock.hcl": lock(labterraform.PROVIDER)},
                             ["apply", "-input=false", "-no-color", "-auto-approve", ".awb-lab-run-x.tfplan"])
    assert answer["code"] == 0 and [c["cmd"] for c in cmds] == ["init", "apply"]


def test_a_plain_folder_of_the_two_providers_runs_as_before(unit):
    files = {"main.tf": PLAIN + b'# provisioner "local-exec" { in a comment\n'
             b'variable "note" {\n  default = "no provisioner here"\n}\n',
             ".terraform.lock.hcl": lock(labterraform.PROVIDER, labterraform.ARCHIVE)}
    answer, err, cmds = unit(files)
    assert answer["code"] == 0, err
    assert [(c["cmd"], c["token"]) for c in cmds] == [("init", False), ("plan", True)]
