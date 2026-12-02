"""The pre-tool guard: conditions the tests did not reach (hollow-class mutation sample, 2026-12-02). Each condition
below was flipped in a scratch copy and every guard test still passed; each test here fails on that flip. Invented
names and paths only (tests/fixtures.py)."""
from __future__ import annotations

from awb import config, hooks, toolguard
from tests.test_guard import call, world  # noqa: F401  (the fixture of two projects and a user home)
from tests.test_hooks import _build, build_root  # noqa: F401


def _guard(w, payload):
    return hooks.guard(payload, w["p"], w["user"], sealed=True)


def test_a_folder_under_the_projects_root_named_like_a_project_is_another_project_without_a_scope(world):  # noqa: F811
    bare = world["p"].projects_root / "tcp-x8n2"
    bare.mkdir()
    (bare / "notes.md").write_text("x\n", encoding="utf-8")
    assert _guard(world, call(world, "Read", file_path=str(bare / "notes.md"))) == toolguard.ANOTHER_PROJECT


def test_a_project_outside_the_projects_root_and_the_home_is_found_by_its_scope(world, tmp_path):  # noqa: F811
    elsewhere = tmp_path / "elsewhere" / "work"
    elsewhere.mkdir(parents=True)
    (elsewhere / "SCOPE.md").write_text("# Scope\n", encoding="utf-8")
    (elsewhere / "STATE.md").write_text("Status: x\n", encoding="utf-8")
    assert _guard(world, call(world, "Read", file_path=str(elsewhere / "STATE.md"))) == toolguard.ANOTHER_PROJECT


def test_a_workflow_by_name_is_refused_even_beside_an_installed_script_path(world, tmp_path, monkeypatch):  # noqa: F811
    folder = tmp_path / "workflows"
    folder.mkdir()
    script = folder / toolguard.WORKFLOW_FILES[0]
    script.write_text("export {}", encoding="utf-8")
    monkeypatch.setattr(toolguard, "WORKFLOW_DIR", folder)
    assert _guard(world, call(world, "Workflow", scriptPath=str(script))) is None
    assert _guard(world, call(world, "Workflow", scriptPath=str(script), name="planted")) == \
        toolguard.FOREIGN_WORKFLOW


def test_the_tool_results_of_a_transcript_one_level_deeper_are_not_the_own(tmp_path, monkeypatch):
    # the layout of tests/test_guard_tool_results.py: <home>/.claude/projects/<folder>/<session>.jsonl is the own
    monkeypatch.delenv("CLAUDE_PROJECT_DIR", raising=False)
    home = tmp_path
    own = home / "tcp-aaaa"
    own.mkdir()
    (own / "SCOPE.md").write_text("# Scope\n", encoding="utf-8")
    folder = home / ".claude" / "projects" / "-w-tcp-aaaa"
    p = config.Paths(shared=home / "tcp-shared", vault=home / "no-vault", projects_root=home, kb=home / "tcp-kb")
    for transcript in (folder / "s-one", folder / "s-one" / "subagents" / "agent-1"):
        (transcript / "tool-results").mkdir(parents=True)
        (transcript / "tool-results" / "note.txt").write_text("x", encoding="utf-8")

    def read(transcript):
        return toolguard.guard({"tool_name": "Read", "cwd": str(own), "transcript_path": str(transcript) + ".jsonl",
                                "tool_input": {"file_path": str(transcript / "tool-results" / "note.txt")}},
                               p, home, sealed=True)
    assert read(folder / "s-one") is None
    assert read(folder / "s-one" / "subagents" / "agent-1") == toolguard.CLIENT_FOLDER


def test_the_build_guard_refuses_workflow_from_inside_its_own_clone(build_root):  # noqa: F811
    # test_the_build_guard_refuses_workflow (tests/test_pd23_guard.py) calls from no clone and so stops at NO_CLONE
    assert _build(build_root, "Workflow", {"scriptPath": str(build_root / "wt" / "B-001-1" / "x.js")}) == \
        toolguard.OUTSIDE_BUILD
    assert _build(build_root, "Workflow", {}) == toolguard.OUTSIDE_BUILD
