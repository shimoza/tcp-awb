"""Side sessions, the asks of 2026-12-10: -3 and -4 (a side worktree holds the project's uncommitted input/ files as
read-only copies, so a side session reads them without leaving its folder; the guard is unchanged) and -6 (take
--merge never writes its result over a notes/side-NAME.md the branch holds: it takes notes/side-NAME-result.md, or
refuses when the branch holds both)."""
from __future__ import annotations

import os
import stat
import subprocess

import pytest

from awb import side, toolguard
from tests.test_side import _git, _wait, proj  # noqa: F401


def _input(root):
    (root / "input").mkdir(exist_ok=True)
    (root / "input" / "F-AB12.md").write_text("committed copy\n")
    _git(root, "add", "input/F-AB12.md")
    _git(root, "commit", "-q", "-m", "committed input")
    (root / "input" / "F-CD34.md").write_text("uncommitted copy\n")
    (root / "input" / "F-EF56").mkdir()
    (root / "input" / "F-EF56" / "F-EF56.1.py").write_text("print('member')\n")
    (root / "input" / "disk.qcow2").write_text("an ignored image\n")
    (root / "input" / "link.md").symlink_to(root / "STATE.md")
    with open(root / ".git" / "info" / "exclude", "a") as fh:
        fh.write("*.qcow2\n")


def test_start_copies_the_uncommitted_input_read_only(proj):
    _input(proj)
    msg = side.start("lz", "notes/brief-mail.md", cwd=proj)
    assert "2 uncommitted file(s) of input/ copied read-only" in msg
    wt = proj / ".side" / "lz"
    assert (wt / "input" / "F-AB12.md").read_text() == "committed copy\n"
    assert (wt / "input" / "F-CD34.md").read_text() == "uncommitted copy\n"
    assert (wt / "input" / "F-EF56" / "F-EF56.1.py").read_text() == "print('member')\n"
    mode = stat.S_IMODE((wt / "input" / "F-CD34.md").stat().st_mode)
    assert mode & 0o222 == 0
    assert not (wt / "input" / "disk.qcow2").exists() and not os.path.lexists(wt / "input" / "link.md")
    # a copy is no link: a write in the worktree cannot reach the project's own file
    assert (wt / "input" / "F-CD34.md").stat().st_ino != (proj / "input" / "F-CD34.md").stat().st_ino
    _wait(proj, "lz")
    assert "never change or commit them" in side.PREAMBLE
    # the merge brings nothing of the copies back and the drop removes them
    assert "merged side/lz" in side.take("lz", merge=True, cwd=proj)
    assert "input/F-CD34.md" not in _git(proj, "ls-files").split()
    assert not (proj / ".side" / "lz").exists()


def test_the_guard_still_refuses_the_parent_project_from_a_side_worktree(proj, tmp_path):
    (proj / "SCOPE.md").write_text("scope\n")
    _git(proj, "add", "SCOPE.md")
    _git(proj, "commit", "-q", "-m", "scope")
    _input(proj)
    side.start("idp", "notes/brief-mail.md", cwd=proj)
    wt = proj / ".side" / "idp"
    assert toolguard.project_root(wt / "input" / "F-CD34.md") == wt.resolve()
    assert toolguard.project_root(proj / "input" / "F-CD34.md") == proj.resolve()   # another project to the side
    _wait(proj, "idp")


def _side_with_own_note(root, name, *, both=False):
    side.start(name, "notes/brief-mail.md", cwd=root)
    _wait(root, name)
    wt = root / ".side" / name
    (wt / "notes").mkdir(exist_ok=True)
    (wt / "notes" / ("side-%s.md" % name)).write_text("the side session's own full note\n" * 50)
    paths = ["notes/side-%s.md" % name]
    if both:
        (wt / "notes" / ("side-%s-result.md" % name)).write_text("another own note\n")
        paths.append("notes/side-%s-result.md" % name)
    _git(wt, "add", *paths)
    r = subprocess.run(["git", "-C", str(wt), "-c", "user.name=t", "-c", "user.email=t@example.invalid", "commit",
                        "-qm", "own note"], capture_output=True, text=True)
    assert r.returncode == 0, r.stderr


def test_take_merge_keeps_the_branchs_own_note_and_writes_the_result_beside_it(proj):
    _side_with_own_note(proj, "research")
    out = side.take("research", merge=True, cwd=proj)
    assert "result: notes/side-research-result.md (the branch holds its own notes/side-research.md, kept as it " \
           "is)" in out
    assert "merged side/research" in out
    assert (proj / "notes" / "side-research.md").read_text() == "the side session's own full note\n" * 50
    assert (proj / "notes" / "side-research-result.md").read_text().startswith("result of the side work")
    files = _git(proj, "ls-files").split()
    assert {"notes/side-research.md", "notes/side-research-result.md"} <= set(files)
    assert _git(proj, "status", "--porcelain") == ""


def test_a_plain_take_also_writes_beside_the_branchs_note(proj):
    _side_with_own_note(proj, "plain")
    side.take("plain", cwd=proj)
    assert not (proj / "notes" / "side-plain.md").exists()
    assert (proj / "notes" / "side-plain-result.md").exists()
    assert "merged side/plain" in side.take("plain", merge=True, cwd=proj)
    assert (proj / "notes" / "side-plain.md").read_text().startswith("the side session's own full note")


def test_take_refuses_when_the_branch_holds_both_names(proj):
    _side_with_own_note(proj, "both", both=True)
    with pytest.raises(side.SideError, match="refused: side/both holds its own notes/side-both.md and "
                                             "notes/side-both-result.md"):
        side.take("both", merge=True, cwd=proj)
    assert (proj / ".side" / "both").is_dir()
    assert _git(proj, "status", "--porcelain") == ""


def test_a_side_without_its_own_note_keeps_the_old_name(proj):
    side.start("mail", "notes/brief-mail.md", cwd=proj)
    _wait(proj, "mail")
    out = side.take("mail", merge=True, cwd=proj)
    assert "result: notes/side-mail.md" in out
    assert "notes/side-mail.md" in _git(proj, "ls-files").split()
