"""The walk of deploy.DirTree leaves out the working copies of side sessions (2026-12-05).

A working copy with about 100 worktrees under .claude/worktrees held 87 000 files for the walk, so every DirTree of
the repository took 10 s and a deploy test that makes 13 of them ran past its 120 s. A release and an export have no
such folder: what their tree holds is as before.
"""
from __future__ import annotations

from pathlib import Path

from awb import deploy

REPO = Path(__file__).resolve().parent.parent


def _tree(root: Path, files: list[str]) -> None:
    for rel in files:
        (root / rel).parent.mkdir(parents=True, exist_ok=True)
        (root / rel).write_text("x\n", encoding="utf-8")


def test_the_walk_leaves_out_the_worktrees_of_the_root_and_keeps_the_rest(tmp_path):
    _tree(tmp_path, ["awb/a.py", "seal/awb-x.service", ".claude/settings.json",
                     ".claude/worktrees/one/awb/a.py", ".claude/worktrees/one/seal/awb-x.service",
                     ".claude/worktrees/two/.git", "docs/.claude/worktrees/kept.md", "awb/worktrees/b.py",
                     "awb/__pycache__/a.pyc", ".git/config", "sub/.git/config"])
    assert deploy.DirTree(tmp_path).files() == [".claude/settings.json", "awb/a.py", "awb/worktrees/b.py",
                                                "docs/.claude/worktrees/kept.md", "seal/awb-x.service"]
    # a worktree is itself a whole tree: its own root is walked, its .git file is left out as before
    inner = tmp_path / ".claude" / "worktrees" / "one"
    (inner / ".git").write_text("gitdir: elsewhere\n", encoding="utf-8")
    assert deploy.DirTree(inner).files() == ["awb/a.py", "seal/awb-x.service"]
    assert deploy.DirTree(tmp_path / ".git").files() == []


def test_the_walk_holds_what_the_old_walk_held_where_there_are_no_worktrees():
    """The old walk, written out: every file but those under __pycache__ or .git. Compared on the awb and seal
    folders of this repository, the ones a release holds; the walk of the repository itself has no worktree file."""
    def old(root: Path) -> list[str]:
        return sorted(p.relative_to(root).as_posix() for p in root.rglob("*")
                      if p.is_file() and "__pycache__" not in p.parts and ".git" not in p.parts)

    for part in ("awb", "seal", "rules"):
        assert deploy.DirTree(REPO / part).files() == old(REPO / part), part
    files = deploy.DirTree(REPO).files()
    assert "awb/deploy.py" in files and "seal/setup.sh" in files
    assert not [f for f in files if f.startswith(".claude/worktrees/")]
