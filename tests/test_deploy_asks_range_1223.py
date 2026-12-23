"""A deploy closes the development asks its commits name. It read the messages of the whole history, so a commit
that went live weeks ago still counted: the next deploy, whatever it held, closed an ask that was opened again and
closed the follow-up of a settled ask "with its chain" (bug hunt of 2026-12-23). Only the commits of the release,
deployed..target, name what the release settles."""
from __future__ import annotations

import json
import os
import shutil
import subprocess

from awb import cli, deploy, devask
from tests.conftest import not_as_root
from tests.test_close_the_loops import asks, new_ask  # noqa: F401
from tests.test_deploy import commit, git, plan_host, synth_tree, world  # noqa: F401


def _history(tmp_path, message: str) -> tuple:
    repo = tmp_path / "history"
    repo.mkdir()
    git(repo, "init", "-q")
    (repo / "f").write_text("1")
    first = commit(repo, message)
    (repo / "f").write_text("2")
    return repo, first, commit(repo, "The board shows one more column")


def test_a_later_release_does_not_close_the_follow_up_of_a_settled_ask(asks, tmp_path):
    home, _ = asks
    first = new_ask(asks, "translate compares a year with its sentence dot")
    repo, fix, later = _history(tmp_path, "Writing keep: every case of the unit (ask %s)" % first.stem)
    assert deploy.released_asks(subprocess.run, repo, fix) == [first.stem]          # the first deploy of all
    assert devask.released(home, [first.stem], fix)[1]
    follow = new_ask(asks, "still refused in %s after the fix, line 50" % first.stem)
    # the release after it holds one commit and that commit names no ask
    assert deploy.released_asks(subprocess.run, repo, later, fix) == []
    assert devask.read(follow)["state"] == "open"
    # a new commit that names the settled ask settles its open follow-up, as before
    (repo / "f").write_text("3")
    again = commit(repo, "Writing keep: the dot after a year too (ask %s)" % first.stem)
    assert deploy.released_asks(subprocess.run, repo, again, later) == [first.stem]


def test_an_ask_that_was_opened_again_waits_for_a_new_commit(asks, tmp_path):
    home, _ = asks
    first = new_ask(asks, "the import stops at a table")
    repo, fix, later = _history(tmp_path, "Import: a table without a head (ask %s)" % first.stem)
    assert devask.released(home, [first.stem], fix)[1]
    assert cli.main(["dev", "reopen", first.stem, "--error", "the same stop on the second table"]) == 0
    assert devask.read(first)["state"] == "open"
    assert deploy.released_asks(subprocess.run, repo, later, fix) == []
    assert deploy.released_asks(subprocess.run, repo, later) == [first.stem]         # no deployed commit: all of it


@not_as_root
def test_the_plan_of_a_deploy_asks_with_the_deployed_commit(world, tmp_path, monkeypatch):
    repo = tmp_path / "plan-repo"
    shutil.copytree(synth_tree(tmp_path).root, repo)
    git(repo, "init", "-q")
    c0 = commit(repo)
    (repo / "tests").mkdir()
    (repo / "tests" / "x.txt").write_text("1\n")
    c1 = commit(repo)
    os.rename(world.root / "releases" / ("a" * 40), world.root / "releases" / c0)
    (world.root / "src").unlink()
    (world.root / "src").symlink_to("releases/%s" % c0)
    (world.root / "DEPLOYED").write_text(json.dumps({"version": 1, "target": c0, "state": "done", "units": {},
                                                     "pending": []}), encoding="utf-8")
    seen = []
    monkeypatch.setattr(deploy, "released_asks", lambda run, repo, target, deployed=None: seen.append(
        (target, deployed)) or [])
    plan = deploy.owner_plan(deploy.Options(), repo, plan_host(world, repo))
    assert plan["deployed"] == c0 and seen == [(c1, c0)]
