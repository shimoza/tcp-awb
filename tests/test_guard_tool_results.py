"""tcp-bytg 2026-11-30-11 and -16: the client keeps a hook note or a long command output in the tool-results folder of
the session next to its transcript. A Read of a file there passes; the rest of the client's folder, the
tool-results folder of another session, a link out of it and every other tool stay refused. Invented paths only."""
from __future__ import annotations

import os
from pathlib import Path

import pytest

from awb import config, toolguard


@pytest.fixture
def world(tmp_path, monkeypatch):
    monkeypatch.delenv("CLAUDE_PROJECT_DIR", raising=False)
    home = tmp_path
    own = home / "tcp-aaaa"
    own.mkdir()
    (own / "SCOPE.md").write_text("# Scope\n", encoding="utf-8")
    folder = home / ".claude" / "projects" / "-w-tcp-aaaa"
    mine = folder / "s-one" / "tool-results"
    theirs = folder / "s-two" / "tool-results"
    for d in (mine, theirs):
        d.mkdir(parents=True)
        (d / "note.txt").write_text("x", encoding="utf-8")
    (home / ".claude" / "settings.json").write_text("{}", encoding="utf-8")
    p = config.Paths(shared=home / "tcp-shared", vault=home / "no-vault", projects_root=home, kb=home / "tcp-kb")
    return home, own, folder, p


def ask(world, tool, tool_input):
    home, own, folder, p = world
    data = {"tool_name": tool, "cwd": str(own), "tool_input": tool_input,
            "transcript_path": str(folder / "s-one.jsonl")}
    return toolguard.guard(data, p, home, sealed=True)


def test_a_read_of_the_own_tool_results_passes(world):
    _home, _own, folder, _p = world
    assert ask(world, "Read", {"file_path": str(folder / "s-one" / "tool-results" / "note.txt")}) is None


def test_the_rest_of_the_client_folder_stays_refused(world):
    home, _own, folder, _p = world
    assert ask(world, "Read", {"file_path": str(home / ".claude" / "settings.json")}) == toolguard.CLIENT_FOLDER
    assert ask(world, "Read", {"file_path": str(folder / "s-two" / "tool-results" / "note.txt")}) \
        == toolguard.CLIENT_FOLDER
    assert ask(world, "Read", {"file_path": str(folder / "s-one.jsonl")}) == toolguard.CLIENT_FOLDER
    assert ask(world, "Read", {"file_path": str(folder / "s-one" / "tool-results" / ".." / ".." / "s-one.jsonl")}) \
        == toolguard.CLIENT_FOLDER


def test_a_link_out_of_the_tool_results_stays_refused(world):
    home, _own, folder, _p = world
    (home / ".ssh").mkdir()
    (home / ".ssh" / "id").write_text("k", encoding="utf-8")
    os.symlink(home / ".ssh" / "id", folder / "s-one" / "tool-results" / "out")
    assert ask(world, "Read", {"file_path": str(folder / "s-one" / "tool-results" / "out")}) is not None


def test_other_tools_and_a_foreign_transcript_get_nothing(world):
    home, own, folder, p = world
    target = str(folder / "s-one" / "tool-results" / "note.txt")
    assert ask(world, "Grep", {"pattern": "x", "path": target}) == toolguard.CLIENT_FOLDER
    data = {"tool_name": "Read", "cwd": str(own), "tool_input": {"file_path": target},
            "transcript_path": str(home / "elsewhere" / "s-one.jsonl")}
    assert toolguard.guard(data, p, home, sealed=True) == toolguard.CLIENT_FOLDER
