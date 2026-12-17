"""Side sessions take the local Terraform states along and bring them back (ask 2026-12-16-tcp-bqxi-7).

Terraform keeps its local state in git-ignored files of each folder, so a side worktree had none. `awb side start`
copies terraform.tfstate and terraform.tfstate.backup of every folder under terraform/ into the worktree (writable,
at most STATE_COPY_MAX bytes in all) and records the sha256 of each main state; `take` brings a changed state back
over the main one only when the main one is still the one of the start, else beside it as
terraform.tfstate.side-NAME; `status` names the folders whose state differs. The states are plain JSON stand-ins:
no Terraform binary, no network."""
from __future__ import annotations

import hashlib
import json
import os
import stat

from awb import side
from tests.test_side import _git, _wait, proj  # noqa: F401

IGNORE = "*.tfstate\n*.tfstate.*\n.terraform/\n*.tfvars\n*.tfplan\n"


def _state(serial: int, lineage: str = "lin-q7m4") -> str:
    return json.dumps({"version": 4, "serial": serial, "lineage": lineage, "resources": []}) + "\n"


def _sha(text: str) -> str:
    return hashlib.sha256(text.encode()).hexdigest()


def _terraform(root):
    """terraform/net with committed code and both state files, terraform/stacks/dns with an ignored state only,
    terraform/empty with code and no state; tool files beside them that must stay out."""
    (root / ".gitignore").write_text(IGNORE)
    net = root / "terraform" / "net"
    net.mkdir(parents=True)
    (net / "main.tf").write_text('resource "x" "y" {}\n')
    (root / "terraform" / "empty").mkdir()
    (root / "terraform" / "empty" / "main.tf").write_text('resource "x" "z" {}\n')
    _git(root, "add", ".gitignore", "terraform/net/main.tf", "terraform/empty/main.tf")
    _git(root, "commit", "-q", "-m", "terraform code")
    (net / "terraform.tfstate").write_text(_state(3))
    (net / "terraform.tfstate.backup").write_text(_state(2))
    (net / ".terraform").mkdir()
    (net / ".terraform" / "terraform.tfstate").write_text('{"backend": "stand-in"}\n')
    (net / "secrets.tfvars").write_text('password = "stand-in"\n')
    (net / "run.tfplan").write_text("plan stand-in\n")
    dns = root / "terraform" / "stacks" / "dns"
    dns.mkdir(parents=True)
    (dns / "terraform.tfstate").write_text(_state(7, "lin-dns"))
    assert _git(root, "status", "--porcelain") == ""


def _meta(root, name):
    return json.loads((root / ".side" / (name + ".state")).read_text())


def test_start_copies_the_states_of_every_terraform_folder_writable_and_records_their_hashes(proj):
    _terraform(proj)
    msg = side.start("tf", "notes/brief-mail.md", cwd=proj)
    assert "the local Terraform states of 2 folder(s) copied into the worktree" in msg
    wt = proj / ".side" / "tf"
    assert (wt / "terraform" / "net" / "terraform.tfstate").read_text() == _state(3)
    assert (wt / "terraform" / "net" / "terraform.tfstate.backup").read_text() == _state(2)
    assert (wt / "terraform" / "stacks" / "dns" / "terraform.tfstate").read_text() == _state(7, "lin-dns")
    mode = stat.S_IMODE((wt / "terraform" / "net" / "terraform.tfstate").stat().st_mode)
    assert mode & 0o200
    assert (wt / "terraform" / "net" / "terraform.tfstate").stat().st_ino != \
        (proj / "terraform" / "net" / "terraform.tfstate").stat().st_ino
    for other in (".terraform", "secrets.tfvars", "run.tfplan"):
        assert not os.path.lexists(wt / "terraform" / "net" / other)
    assert not os.path.lexists(wt / "terraform" / "empty" / "terraform.tfstate")
    assert _meta(proj, "tf")["tfstates"] == {"terraform/net": _sha(_state(3)),
                                            "terraform/stacks/dns": _sha(_state(7, "lin-dns"))}
    _wait(proj, "tf")
    assert side.status_lines(proj)[1:] == []


def test_above_the_bound_no_state_is_copied_and_the_start_line_names_the_folders(proj, monkeypatch):
    _terraform(proj)
    monkeypatch.setattr(side, "STATE_COPY_MAX", len(_state(7, "lin-dns")) + 10)
    msg = side.start("tf", "notes/brief-mail.md", cwd=proj)
    wt = proj / ".side" / "tf"
    assert msg.endswith("MB: terraform/net; awb side status, then awb side take tf") and "states left out" in msg
    assert "of 1 folder(s) copied" in msg
    assert not os.path.lexists(wt / "terraform" / "net" / "terraform.tfstate")
    assert not os.path.lexists(wt / "terraform" / "net" / "terraform.tfstate.backup")
    assert (wt / "terraform" / "stacks" / "dns" / "terraform.tfstate").is_file()
    assert set(_meta(proj, "tf")["tfstates"]) == {"terraform/stacks/dns"}
    _wait(proj, "tf")


def test_the_bound_is_twenty_megabytes_in_all():
    assert side.STATE_COPY_MAX == 20 * 1024 * 1024


def test_take_writes_a_changed_state_back_when_the_main_one_is_still_the_one_of_the_start(proj):
    _terraform(proj)
    side.start("tf", "notes/brief-mail.md", cwd=proj)
    _wait(proj, "tf")
    wt = proj / ".side" / "tf"
    (wt / "terraform" / "net" / "terraform.tfstate.backup").write_text(_state(3))
    (wt / "terraform" / "net" / "terraform.tfstate").write_text(_state(4))
    assert side.status_lines(proj)[1] == "  terraform state differs from the main folder: terraform/net"
    out = side.take("tf", cwd=proj)
    assert any(x.startswith("terraform state of terraform/net brought back") for x in out)
    assert (proj / "terraform" / "net" / "terraform.tfstate").read_text() == _state(4)
    assert (proj / "terraform" / "net" / "terraform.tfstate.backup").read_text() == _state(3)
    assert (proj / "terraform" / "stacks" / "dns" / "terraform.tfstate").read_text() == _state(7, "lin-dns")
    assert not any("terraform/stacks/dns" in x for x in out)
    assert _meta(proj, "tf")["tfstates"]["terraform/net"] == _sha(_state(4))
    assert side.status_lines(proj)[1:] == []
    # a second take finds nothing to bring; a later change of the side comes back over the state it brought
    assert not any(x.startswith("terraform state") for x in side.take("tf", cwd=proj))
    (wt / "terraform" / "net" / "terraform.tfstate").write_text(_state(5))
    side.take("tf", cwd=proj)
    assert (proj / "terraform" / "net" / "terraform.tfstate").read_text() == _state(5)
    assert "tfstate" not in _git(proj, "status", "--porcelain", "--untracked-files=all")


def test_take_never_overwrites_a_main_state_that_changed_meanwhile(proj):
    _terraform(proj)
    side.start("tf", "notes/brief-mail.md", cwd=proj)
    _wait(proj, "tf")
    wt = proj / ".side" / "tf"
    (wt / "terraform" / "net" / "terraform.tfstate").write_text(_state(4, "lin-side"))
    (proj / "terraform" / "net" / "terraform.tfstate").write_text(_state(4, "lin-main"))
    out = side.take("tf", cwd=proj)
    lines = [x for x in out if x.startswith("terraform state")]
    assert lines == ["terraform state of terraform/net: the main state changed since the start, so the side state "
                     "is terraform/net/terraform.tfstate.side-tf beside it; nothing overwritten"]
    assert (proj / "terraform" / "net" / "terraform.tfstate").read_text() == _state(4, "lin-main")
    assert (proj / "terraform" / "net" / "terraform.tfstate.backup").read_text() == _state(2)
    assert (proj / "terraform" / "net" / "terraform.tfstate.side-tf").read_text() == _state(4, "lin-side")
    assert "terraform.tfstate.side-*" in (proj / ".git" / "info" / "exclude").read_text()
    assert "tfstate" not in _git(proj, "status", "--porcelain", "--untracked-files=all")


def test_a_state_the_side_made_comes_back_only_when_the_main_folder_still_has_none(proj):
    _terraform(proj)
    side.start("tf", "notes/brief-mail.md", cwd=proj)
    _wait(proj, "tf")
    wt = proj / ".side" / "tf"
    (wt / "terraform" / "empty" / "terraform.tfstate").write_text(_state(1, "lin-empty"))
    (wt / "terraform" / "fresh").mkdir()
    (wt / "terraform" / "fresh" / "terraform.tfstate").write_text(_state(1, "lin-fresh"))
    (proj / "terraform" / "fresh").mkdir()
    (proj / "terraform" / "fresh" / "terraform.tfstate").write_text(_state(1, "lin-main"))
    differ = side.status_lines(proj)[1]
    assert differ == "  terraform state differs from the main folder: terraform/empty, terraform/fresh"
    out = side.take("tf", cwd=proj)
    assert "terraform state of terraform/empty brought back (the main folder had none)" in out
    assert (proj / "terraform" / "empty" / "terraform.tfstate").read_text() == _state(1, "lin-empty")
    assert (proj / "terraform" / "fresh" / "terraform.tfstate").read_text() == _state(1, "lin-main")
    assert (proj / "terraform" / "fresh" / "terraform.tfstate.side-tf").read_text() == _state(1, "lin-fresh")
    assert any(x.startswith("terraform state of terraform/fresh: the main state changed") for x in out)


def test_take_merge_brings_the_state_back_before_it_removes_the_worktree(proj):
    _terraform(proj)
    side.start("tf", "notes/brief-mail.md", cwd=proj)
    _wait(proj, "tf")
    wt = proj / ".side" / "tf"
    (wt / "terraform" / "stacks" / "dns" / "terraform.tfstate").write_text(_state(8, "lin-dns"))
    out = side.take("tf", merge=True, cwd=proj)
    assert "merged side/tf" in out and "side session tf removed" in out
    assert out.index("side session tf removed") > out.index(
        "terraform state of terraform/stacks/dns brought back (the main state was the one of the start, now its "
        ".backup)")
    assert (proj / "terraform" / "stacks" / "dns" / "terraform.tfstate").read_text() == _state(8, "lin-dns")
    assert (proj / "terraform" / "stacks" / "dns" / "terraform.tfstate.backup").read_text() == _state(7, "lin-dns")
    assert not wt.exists()
    assert "terraform.tfstate" not in _git(proj, "ls-files")


def test_a_linked_state_in_the_worktree_is_never_followed_or_brought_back(proj, tmp_path):
    _terraform(proj)
    side.start("tf", "notes/brief-mail.md", cwd=proj)
    _wait(proj, "tf")
    wt = proj / ".side" / "tf"
    outside = tmp_path / "outside.tfstate"
    outside.write_text(_state(9, "lin-out"))
    target = wt / "terraform" / "net" / "terraform.tfstate"
    target.unlink()
    target.symlink_to(outside)
    assert side.status_lines(proj)[1:] == []
    out = side.take("tf", cwd=proj)
    assert not any(x.startswith("terraform state") for x in out)
    assert (proj / "terraform" / "net" / "terraform.tfstate").read_text() == _state(3)


def test_a_project_without_terraform_starts_as_before(proj):
    msg = side.start("plain", "notes/brief-mail.md", cwd=proj)
    assert "Terraform" not in msg
    assert _meta(proj, "plain")["tfstates"] == {}
    _wait(proj, "plain")
    assert not any(x.startswith("terraform state") for x in side.take("plain", cwd=proj))
