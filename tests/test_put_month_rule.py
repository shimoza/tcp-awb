"""The put line names the month the project started (tcp-s5i3 ask 2026-12-06-1): a put of December into a project of
October lands in its October folder, and an older line is told so by `awb projects sync`."""
from __future__ import annotations

from awb import projects, rulesync


def test_the_template_and_a_synced_older_line_name_the_start_month(tmp_path):
    text = projects._claude("tcp-ab2c", "project", projects.NO_CUSTOMER)
    assert "folder <YYYY-MM>/tcp-ab2c/, the month the project started)" in text
    old = text.replace("/tcp-ab2c/, the month the project started)", "/tcp-ab2c/)")
    assert old != text
    (tmp_path / "CLAUDE.md").write_text(old, encoding="utf-8")
    assert rulesync.sync_project(tmp_path) == ["CLAUDE.md"]
    assert (tmp_path / "CLAUDE.md").read_text(encoding="utf-8") == text
    assert rulesync.sync_project(tmp_path) == []
