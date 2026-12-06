"""awb/tcp/recheck.py: the lifetime cap of a write-tier recheck is a parameter of the run, not one global 30 minutes.

Until 2026-12-06 every recipe of a recheck run was cut to 30 minutes (lab.capped with RECHECK_LIFETIME), so a recipe
whose teardown alone needs 30 minutes or more could never be rechecked: its fact stayed expired run after run. Now a
run keeps the recipe's own guard (at most lab.MAX_LIFETIME) unless it is given --cap-minutes N. The stand-in and the
fixtures are those of tests/test_recheck.py; every id and value is invented.
"""
from __future__ import annotations

import copy

import pytest

from awb import cli, kb
from awb.tcp import lab, recheck
from tests.test_lab import RECIPE, write_recipe
from tests.test_recheck import PROJECT, TENANT, Cloud, entry, go, project, write_block  # noqa: F401

LONG = "widget-long"


def long_recipe(folder) -> dict:
    """The widget recipe with a guard of 90 minutes and a teardown of 40: it does not fit in the old 30."""
    r = copy.deepcopy(RECIPE)
    r["name"] = LONG
    r["guard"]["lifetime_minutes"] = 90
    r["budget"] = {"minutes": 45, "teardown_minutes": 40}
    write_recipe(folder, r)
    return r


@pytest.fixture
def long(project, tmp_path):  # noqa: F811
    long_recipe(tmp_path / "recipes")
    return project


def run_with(cloud, cap=None):
    from tests.lab_fake import Clock

    clock = Clock()
    lines, errors = [], []
    code = recheck.run("write", [], PROJECT, TENANT, send=cloud, clock=clock, sleep=clock.sleep, out=lines.append,
                       err=errors.append, cap_minutes=cap)
    return code, lines, errors


def test_a_recipe_longer_than_thirty_minutes_is_rechecked_with_its_own_guard(long):
    e = entry("A widget of size small reaches the state active in eu-de", write_block(recipe=LONG))
    cloud = Cloud()
    code, lines, errors = run_with(cloud)
    assert code == 0, errors
    assert not kb.get(e.id).is_expired()
    assert cloud.created() and not cloud.live()


def test_a_cap_given_to_the_run_still_cuts_the_recipe(long):
    e = entry("A widget of size small reaches the state active in eu-de", write_block(recipe=LONG))
    cloud = Cloud()
    code, lines, errors = run_with(cloud, cap=30)
    assert kb.get(e.id).is_expired()
    assert not cloud.created()
    result = next((long / "evidence").glob("recheck-*/%s.md" % e.id)).read_text()
    assert "undecided" in result and "does not fit in the cap of 30 minutes" in result


def test_a_short_recipe_is_untouched_by_a_cap_above_its_guard(project):  # noqa: F811
    e = entry("A widget of size small reaches the state active in eu-de", write_block())
    code, lines, errors = run_with(Cloud(), cap=lab.MAX_LIFETIME)
    assert code == 0, errors
    assert not kb.get(e.id).is_expired()


@pytest.mark.parametrize("cap", [0, -5, lab.MAX_LIFETIME + 1, True])
def test_a_cap_outside_one_to_the_ceiling_is_refused_before_any_call(project, cap):  # noqa: F811
    entry("A widget of size small reaches the state active in eu-de", write_block())
    cloud = Cloud()
    code, lines, errors = run_with(cloud, cap=cap)
    assert code == recheck.EXIT_STOPPED
    assert errors == ["awb kb recheck-run: --cap-minutes takes 1 to %d minutes" % lab.MAX_LIFETIME]
    assert not cloud.calls


def test_the_command_takes_cap_minutes(project, monkeypatch):  # noqa: F811
    seen = {}

    def fake_run(tier, ids, project_, tenant, **kw):
        seen.update(kw, tier=tier)
        return 0

    monkeypatch.setattr(recheck, "run", fake_run)
    assert cli.main(["kb", "recheck-run", "--tier", "write", "--tenant", TENANT, "--cap-minutes", "45"]) == 0
    assert seen["cap_minutes"] == 45 and seen["tier"] == "write"
    assert cli.main(["kb", "recheck-run", "--tier", "write", "--tenant", TENANT]) == 0
    assert seen["cap_minutes"] is None
