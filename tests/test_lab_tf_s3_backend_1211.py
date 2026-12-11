"""Ask 2026-12-11-tcp-bqxi-6/-7: a Terraform S3 backend on an OBS bucket of the lab tenant runs through the lab path.
The folder's backend "s3" asks the key service for the object rights of a state; the run's temporary key goes to
Terraform also as AWS_*; the two checksum settings of the session pass unchanged; init gets the credential only in a
folder with an S3 backend (the plain folder keeps init without it, test_lab_tf_unit)."""
import base64
import json

import pytest

from awb import labterraform, labtfexec
from awb.tcp import labtf
from tests.test_lab_tf_unit import _child, _req  # noqa: F401

BACKEND = b'terraform {\n  backend "s3" {\n    bucket = "invented-state"\n    key = "lz.tfstate"\n  }\n}\n'
ANSWER = {"access": "TMPAKINVENTED", "secret": "invented-sk", "securitytoken": "invented-st",
          "auth_url": "https://iam.example.invalid/v3", "region": "eu-de", "project_name": "eu-de", "seconds": 900}


def test_s3b_a_backend_block_asks_for_the_state_rights(tmp_path):
    root = tmp_path / "proj"
    folder = root / "terraform" / "state"
    folder.mkdir(parents=True)
    (folder / "main.tf").write_bytes(BACKEND + b'resource "opentelekomcloud_vpc_v1" "a" {}\n')
    resources, data = labterraform.folder_types(folder, root)
    assert labterraform.BACKEND_S3_TYPE in data and resources == ["opentelekomcloud_vpc_v1"]
    allow, refused = labtf.rights(resources, data)
    assert not refused
    assert set(labtf.BACKEND_S3_RIGHTS) <= set(allow)
    (folder / "main.tf").write_text('resource "opentelekomcloud_vpc_v1" "a" {}\n')
    assert labterraform.BACKEND_S3_TYPE not in labterraform.folder_types(folder, root)[1]


def test_s3b_the_run_key_goes_as_aws_keys_and_the_checksum_settings_pass(monkeypatch):
    monkeypatch.setenv("AWS_REQUEST_CHECKSUM_CALCULATION", "when_required")
    monkeypatch.setenv("AWS_RESPONSE_CHECKSUM_VALIDATION", "anything else")
    monkeypatch.setenv("AWS_ACCESS_KEY_ID", "a key of the session that never goes")
    env = labterraform._Cred(ANSWER).env
    assert env["AWS_ACCESS_KEY_ID"] == env["OS_ACCESS_KEY"] == "TMPAKINVENTED"
    assert env["AWS_SECRET_ACCESS_KEY"] == "invented-sk" and env["AWS_SESSION_TOKEN"] == "invented-st"
    assert env["AWS_REQUEST_CHECKSUM_CALCULATION"] == "when_required"
    assert "AWS_RESPONSE_CHECKSUM_VALIDATION" not in env
    assert set(env) <= set(labtfexec.ENV_KEYS)


def test_s3b_the_unit_refuses_another_checksum_value():
    with pytest.raises(labtfexec.ExecError) as err:
        labtfexec.execute(_req(env={"OS_ACCESS_KEY": "x", "AWS_REQUEST_CHECKSUM_CALCULATION": "off"}))
    assert "checksum" in str(err.value)


def test_s3b_init_gets_the_credential_in_a_folder_with_an_s3_backend(tmp_path):
    import subprocess
    from tests.test_lab_tf_unit import REPO
    files = {"terraform/lz/main.tf": base64.b64encode(BACKEND).decode()}
    req = _req(files=files, env={"OS_ACCESS_KEY": "TMPAKINVENTED", "OS_SECURITY_TOKEN": "tok",
                                 "AWS_SESSION_TOKEN": "tok"})
    done = subprocess.run(_child(tmp_path), input=json.dumps(req).encode(), capture_output=True, timeout=60,
                          cwd=tmp_path, env={"PATH": "/usr/bin:/bin", "HOME": str(tmp_path), "PYTHONPATH": REPO})
    answer = json.loads(done.stdout)
    assert answer["code"] == 0, base64.b64decode(answer["err"])
    seen = [json.loads(x) for x in base64.b64decode(answer["files"]["unit-seen.jsonl"]).splitlines()]
    assert [s["cmd"] for s in seen] == ["init", "plan"]
    assert seen[0]["has_token"] and seen[1]["has_token"]
