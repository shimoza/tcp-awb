"""tcp-bqxi ask 4 (2026-12-15): `awb desk ask` in a side session's worktree (`<project>/.side/NAME`, awb side start)
sends the ask for the parent project and names the side; it shares the one check of `awb dev ask`
(devask._where). A folder that is neither a project nor a side worktree is still refused."""
from __future__ import annotations

import subprocess
from pathlib import Path

import pytest

from awb import cli, config, devask, projects
from tests import fixtures as fx


@pytest.fixture
def world(home, monkeypatch):
    pr = projects.spawn(home, "query", "check the docs", fx.CUSTOMER_CODE, home.register)
    monkeypatch.setattr(config, "paths", lambda: home)
    monkeypatch.setattr(config, "is_work_user", lambda: True)
    return home, pr


def _worktree(root: Path, name: str = "dnsfix") -> Path:
    wt = root / ".side" / name
    subprocess.run(["git", "-C", str(root), "worktree", "add", "-q", "-b", "side/" + name, str(wt)],
                   check=True, capture_output=True)
    return wt


def _asks(home) -> list[Path]:
    folder = home.shared / "notices/desk"
    return sorted(folder.glob("*.md")) if folder.is_dir() else []


def test_desk_ask_in_a_side_worktree_lands_for_the_parent_project_with_the_side_name(world, monkeypatch, capsys):
    home, pr = world
    wt = _worktree(Path(pr.path))
    (wt / "notes").mkdir(exist_ok=True)
    monkeypatch.chdir(wt / "notes")
    assert cli.main(["desk", "ask", "--blocks", "two DNS records for the lab"]) == 0
    (path,) = _asks(home)
    assert path.name.endswith("-%s-1.md" % pr.code)
    data = devask.read(path)
    assert data["project"] == pr.code and data["side"] == "dnsfix" and data["blocks"] is True
    text = path.read_text()
    assert "Project: %s\nSide: dnsfix\n" % pr.code in text and "two DNS records for the lab" in text
    fx.assert_no_fixture_name(capsys.readouterr().out)


def test_desk_ask_in_the_project_itself_names_no_side(world, monkeypatch):
    home, pr = world
    monkeypatch.chdir(pr.path)
    assert cli.main(["desk", "ask", "an EIP"]) == 0
    (path,) = _asks(home)
    assert "side" not in devask.read(path) and "Side:" not in path.read_text()


def test_desk_ask_refuses_a_plain_folder_and_a_side_folder_that_is_no_worktree(world, monkeypatch, tmp_path,
                                                                              capsys):
    home, pr = world
    root = Path(pr.path)
    fake = root / ".side" / "fake"
    fake.mkdir(parents=True)
    (fake / "SCOPE.md").write_text((root / "SCOPE.md").read_text())
    (fake / ".git").write_text("gitdir: %s/elsewhere/.git/worktrees/fake\n" % tmp_path)
    plain = tmp_path / "plain"
    plain.mkdir()
    for where in (fake, plain):
        monkeypatch.chdir(where)
        assert cli.main(["desk", "ask", "an EIP"]) != 0
        assert "run awb desk ask in a registered project" in capsys.readouterr().err
    assert _asks(home) == []
