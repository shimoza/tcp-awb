"""UX review 2026-12-18: `awb lab run terraform check DIR` names every finding of the folder check in one pass,
before a run is open and with no credential."""
from __future__ import annotations

from awb import labterraform
from tests.test_keys import calls_logged_here, no_waiting  # noqa: F401
from tests.test_lab_terraform import project  # noqa: F401
from tests.test_lr_lab_runs import fake, svc  # noqa: F401


def test_a_clean_folder_is_named_clean_with_its_types(project):  # noqa: F811
    folder, tf = project
    lines = []
    assert labterraform.check_command(str(tf), start=folder, say=lines.append) == 0
    assert "is clean; resource types:" in lines[-1], lines


def test_every_finding_comes_in_one_pass(project):  # noqa: F811
    folder, tf = project
    lock = tf / ".terraform.lock.hcl"
    lock.write_text(lock.read_text(encoding="utf-8") + 'provider "registry.terraform.io/hashicorp/http" {\n}\n'
                    'provider "registry.terraform.io/hashicorp/null" {\n}\n', encoding="utf-8")
    lines = []
    assert labterraform.check_command(str(tf), start=folder, say=lines.append) == labterraform.EXIT_REFUSED
    findings = [ln for ln in lines if ln.startswith("  ")]
    assert len(findings) >= 2 and "fix them all, then plan" in lines[-1], lines


def test_no_lock_file_is_a_finding_not_a_crash(project):  # noqa: F811
    folder, tf = project
    (tf / ".terraform.lock.hcl").unlink()
    lines = []
    assert labterraform.check_command(str(tf), start=folder, say=lines.append) == labterraform.EXIT_REFUSED
    assert "terraform init" in " ".join(lines)
