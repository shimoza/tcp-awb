"""Ask 2026-12-01-tcp-xjg4-1: the client resolves a Workflow scriptPath to its real path before it checks that the
session may read it, and /opt/tcp-awb/src links to releases/<commit>, so the added folder src/workflows alone is
refused. A project carries the real folder /opt/tcp-awb/releases in .claude/settings.local.json, which git never
tracks: `awb spawn` writes it after the spawn, `awb projects sync` adds it to an older project and keeps every other key."""
from __future__ import annotations

import json
import subprocess
from pathlib import Path

from awb import projects, rulesync
from tests import fixtures

GOAL = "size two app clusters for the next phase"


def _local(folder: Path) -> dict:
    return json.loads((Path(folder) / ".claude" / "settings.local.json").read_text(encoding="utf-8"))


def test_the_releases_folder_is_the_real_folder_behind_the_installed_link():
    assert projects.WORKFLOWS_RELEASES == "/opt/tcp-awb/releases"
    assert projects.WORKFLOWS_INSTALLED.startswith("/opt/tcp-awb/src/")


def test_the_folder_lands_outside_git(home, register_path):
    pr = projects.spawn(home, "engagement", GOAL, fixtures.CUSTOMER_CODE, register_path)
    assert projects.add_releases_dir(Path(pr.path)) is True
    assert _local(pr.path)["permissions"]["additionalDirectories"] == [projects.WORKFLOWS_RELEASES]
    assert projects.add_releases_dir(Path(pr.path)) is False
    out = subprocess.run(["git", "-C", str(pr.path), "status", "--porcelain", "--ignored", "--", ".claude"],
                         capture_output=True, text=True, check=True).stdout
    assert "!! .claude/settings.local.json" in out
    tracked = subprocess.run(["git", "-C", str(pr.path), "ls-files", ".claude"], capture_output=True, text=True,
                             check=True).stdout
    assert "settings.local.json" not in tracked


def test_sync_adds_it_to_an_older_project_and_keeps_every_other_key(home, register_path):
    pr = projects.spawn(home, "engagement", GOAL, fixtures.CUSTOMER_CODE, register_path)
    local = Path(pr.path) / ".claude" / "settings.local.json"
    local.write_text(json.dumps({"env": {"A": "1"}, "permissions": {"additionalDirectories": ["/srv/other"]}}) + "\n")
    got = dict(rulesync.sync_settings(home, [pr.code]))
    assert got == {pr.code: "added"}
    data = _local(pr.path)
    assert data["env"] == {"A": "1"}
    assert data["permissions"]["additionalDirectories"] == ["/srv/other", projects.WORKFLOWS_RELEASES]
    assert dict(rulesync.sync_settings(home, [pr.code])) == {pr.code: "current"}
    exclude = (Path(pr.path) / ".git" / "info" / "exclude").read_text(encoding="utf-8").splitlines()
    assert exclude.count(projects.LOCAL_SETTINGS_EXCLUDE) == 1


def test_a_folder_without_git_gets_the_settings_only(tmp_path):
    (tmp_path / ".claude").mkdir()
    assert projects.add_releases_dir(tmp_path) is True
    assert _local(tmp_path) == {"permissions": {"additionalDirectories": [projects.WORKFLOWS_RELEASES]}}
