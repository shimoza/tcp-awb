"""awb context profile: what a session loads at its start, by source (2026-12-06)."""
from __future__ import annotations

import json
from pathlib import Path

import pytest

from awb import build, cli, ctxprofile, hooks, projects

ROOT = Path(__file__).resolve().parent.parent


def test_the_project_kind_counts_the_work_rules_the_template_the_skill_and_two_hook_answers():
    prof = ctxprofile.profile("project")
    by = {r.source: r for r in prof.rows}
    rules = by["work rules (the work user's ~/.claude/CLAUDE.md)"]
    assert rules.size == len((ROOT / "seal" / "work-claude" / "CLAUDE.md").read_bytes())
    template = by["project CLAUDE.md (the template, kind project)"]
    assert template.size == len(projects._claude("tcp-q7m4", "project", "CUST-Q7M4").encode("utf-8"))
    hook_rows = [r for r in prof.rows if r.source.startswith("hook ")]
    assert len(hook_rows) == 2 and all(r.size == hooks.INLINE_LIMIT and r.always for r in hook_rows)
    again = [r for r in prof.rows if "@ import" in r.source]
    assert len(again) == 1 and not again[0].always and again[0].size == rules.size
    assert prof.total == sum(r.size for r in prof.rows if r.always)
    assert prof.tokens == sum((r.size + 3) // 4 for r in prof.rows if r.always)


def test_the_runner_kind_is_the_home_claude_md_and_the_prompt_header():
    prof = ctxprofile.profile("runner")
    header = build.HEADER.format(id="B-000", title="a task title")
    assert prof.total == len((ROOT / "CLAUDE.md").read_bytes()) + len(header.encode("utf-8"))
    assert [r.always for r in prof.rows] == [True, True]


def _skill(folder: Path, name: str, description: str) -> None:
    folder.mkdir(parents=True)
    (folder / "SKILL.md").write_text("---\nname: %s\ndescription: %s\n---\n\nBODY-NOT-COUNTED\n" % (name, description),
                                     encoding="utf-8")


def test_a_skill_listing_counts_one_line_per_skill_from_the_front_matter(tmp_path):
    _skill(tmp_path / "a", "alpha", "Short one.")
    (tmp_path / "b").mkdir()
    (tmp_path / "b" / "SKILL.md").write_text("---\nname: beta\ndescription: >\n  folded over\n  two lines\n---\nx\n",
                                             encoding="utf-8")
    size, n = ctxprofile.listing_size(tmp_path, "p:")
    assert n == 2
    assert size == len("- p:alpha: Short one.\n") + len("- p:beta: > folded over two lines\n")


def test_the_side_kind_reads_the_owner_files_the_memory_index_and_the_plugins(tmp_path, monkeypatch):
    home = tmp_path / "home"
    (home / ".claude").mkdir(parents=True)
    (home / ".claude" / "CLAUDE.md").write_text("g" * 100, encoding="utf-8")
    repo = tmp_path / "repo"
    (repo / "awb").mkdir(parents=True)
    (repo / "CLAUDE.md").write_text("r" * 40, encoding="utf-8")
    (repo / "CLAUDE.local.md").write_text("l" * 30, encoding="utf-8")
    memory = home / ".claude" / "projects" / projects.memory_key(repo) / "memory"
    memory.mkdir(parents=True)
    (memory / "MEMORY.md").write_text("".join("line %03d\n" % i for i in range(250)), encoding="utf-8")
    plugin = home / "cache" / "awb"
    _skill(plugin / "skills" / "facts", "facts", "Facts first.")
    (plugin / "agents").mkdir()
    (plugin / "agents" / "worker.md").write_text("---\nname: worker\ndescription: Runs a phase.\n---\n", "utf-8")
    (home / ".claude" / "settings.json").write_text(json.dumps({"enabledPlugins": {"awb@m": True, "off@m": False}}),
                                                     encoding="utf-8")
    (home / ".claude" / "plugins").mkdir()
    (home / ".claude" / "plugins" / "installed_plugins.json").write_text(json.dumps(
        {"plugins": {"awb@m": [{"scope": "user", "installPath": str(plugin)}]}}), encoding="utf-8")
    _skill(home / ".claude" / "plugins" / "synced" / "acct" / "legal" / "skills" / "nda", "nda", "Triage an NDA.")
    monkeypatch.setattr(ctxprofile, "REPO", repo)
    monkeypatch.setattr(ctxprofile, "_home", lambda user: home)
    prof = ctxprofile.profile("side")
    by = {r.source: r for r in prof.rows}
    assert by["the owner's global ~/.claude/CLAUDE.md"].size == 100
    assert by["repository CLAUDE.md"].size == 40
    assert by["CLAUDE.local.md (this host, not in git)"].size == 30
    assert by["auto memory MEMORY.md (first 200 lines)"].size == 200 * len("line 000\n")
    assert by["plugin awb: 1 skills, 1 agents"].size == len("- awb:facts: Facts first.\n") + len(
        "- awb:worker: Runs a phase.\n")
    assert by["account plugins of the app (1 skills: legal)"].size == len("- legal:nda: Triage an NDA.\n")
    assert not any("off" in r.source for r in prof.rows)


def test_the_table_gives_shares_of_the_total_and_keeps_conditional_rows_out_of_it():
    prof = ctxprofile.profile("project")
    text = ctxprofile.table(prof)
    assert text.startswith("project session: %d bytes, about %d tokens" % (prof.total, prof.tokens))
    shares = [float(line.split("|")[4].strip().rstrip(" %")) for line in text.splitlines()
              if line.startswith("| ") and line.split("|")[4].strip().endswith("%")]
    assert abs(sum(shares) - 100.0) < 0.5
    assert "| if |" in text


def test_the_profile_prints_sizes_and_never_content(tmp_path, monkeypatch, capsys):
    home = tmp_path / "home"
    (home / ".claude").mkdir(parents=True)
    (home / ".claude" / "CLAUDE.md").write_text("PLANTED-MARKER-7Q\n", encoding="utf-8")
    monkeypatch.setattr(ctxprofile, "_home", lambda user: home)
    assert cli.main(["context", "profile", "--kind", "side"]) == 0
    out = capsys.readouterr().out
    assert "PLANTED-MARKER-7Q" not in out and "side session:" in out


def test_the_command_gives_json_per_kind_and_refuses_a_bad_project_code(capsys):
    assert cli.main(["context", "profile", "--kind", "runner", "--json"]) == 0
    data = json.loads(capsys.readouterr().out)
    assert data["kind"] == "runner" and data["bytes"] == sum(r["bytes"] for r in data["rows"] if r["always"])
    assert cli.main(["context", "profile", "--kind", "project", "--project", "../etc"]) == 2
    assert cli.main(["context", "profile", "--kind", "nothing"]) == 2


@pytest.mark.parametrize("kind", ctxprofile.KINDS)
def test_every_kind_has_rows_and_a_positive_total(kind):
    prof = ctxprofile.profile(kind)
    assert prof.rows and prof.total > 0
