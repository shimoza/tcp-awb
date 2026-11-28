"""C-21: the commit count of tools/stats.py counts from midnight UTC of its first day, whatever the time of day."""
from __future__ import annotations

import json
from datetime import date

from tests.test_stats_json import _git, _numbers, _put, _tool, repo  # noqa: F401


def test_the_commit_count_does_not_depend_on_the_time_of_day(repo):
    _put(repo, "awb/early.py", "e = 5\n")
    _git(repo, "add", "-A")
    _git(repo, "commit", "-q", "-m", "first second of the day", when="2026-09-28T00:00:01+0000")
    stats = _tool().collect(repo, today=date(2026, 11, 27), ask_build=False)
    assert stats["commits"] == {"value": 3, "counted_by": "git rev-list --count --since=2026-09-28T00:00:00Z HEAD"}


def test_the_tool_counts_a_temporary_git_repository_and_names_the_exact_method_of_every_count(repo):
    """Replaces test_the_tool_counts_a_temporary_git_repository_and_names_the_method_of_every_count of
    tests/test_stats_json.py (C-21): the same counts, the commit count with its bound at midnight UTC."""
    tool = _tool()
    path = tool.write(repo, today=date(2026, 11, 27))
    assert path == repo / "STATS.json"
    stats = json.loads(path.read_text(encoding="utf-8"))
    v = {k: f["value"] for k, f in _numbers(stats).items()}
    assert v == {"date": "2026-11-27", "commits": 2, "lines_awb": 4, "modules": 3, "test_functions": 2, "skills": 1,
                 "agents": 1, "commands": 2}
    for name, field in _numbers(stats).items():
        assert field["counted_by"].strip(), name
    by = {k: f["counted_by"] for k, f in _numbers(stats).items()}
    assert by["commits"] == "git rev-list --count --since=2026-09-28T00:00:00Z HEAD"
    assert "git grep" in by["test_functions"] and "wc -l" in by["lines_awb"]
    assert "awb build list" not in " ".join(by.values())
