"""UX review 2026-12-18, finding 6: a branch that does not rebase onto the main of now is red when the check is asked
for, without waiting for the runner's lock and the queue."""
from __future__ import annotations

from awb import buildrun
from tests.test_build_runner import check, checks_of, move_main, outside_branch, seeded, suite_specs, world  # noqa: F401


def test_a_conflict_with_main_is_red_at_once_without_the_runner(world, capsys, monkeypatch):
    outside_branch(world)
    move_main(world, "awb/x.py", "VALUE = 9\n")

    def busy(_runs):
        raise AssertionError("the check waited for the runner")
    monkeypatch.setattr(buildrun, "acquire_lock", busy)
    rc, out, run = check(world, "pr-1", capsys)
    assert rc == 1 and run.state == "red: rebase conflict", out
    assert "rebase it first" in checks_of(run) and "awb/x.py" in checks_of(run)
    assert not suite_specs(world)


def test_a_branch_that_goes_onto_main_clean_is_not_held_by_the_early_look(world, capsys):
    outside_branch(world)
    move_main(world, "README.md", "# tiny\n\nhis line\n")
    rc, _out, run = check(world, "pr-1", capsys)
    assert run.state != "red: rebase conflict"
