"""A deploy keeps the release a running process may still import from (B-141, 2026-12-14: the second deploy within the hour
removed the release under the build runner, which broke at its last step)."""
from awb import deploy

A, B, C = "a" * 40, "b" * 40, "c" * 40


def _releases(tmp_path):
    for name in (A, B, C):
        (tmp_path / "releases" / name).mkdir(parents=True)
    return tmp_path / "releases"


def test_a_release_that_left_today_survives_the_second_deploy(tmp_path):
    releases, now = _releases(tmp_path), 1_800_000_000.0
    assert deploy.left_lately(releases, A, now) == {A}
    kept = {C, B} | deploy.left_lately(releases, B, now + 900)
    assert A in kept and deploy.retain(releases, kept) == []


def test_a_release_that_left_days_ago_goes(tmp_path):
    releases, now = _releases(tmp_path), 1_800_000_000.0
    deploy.left_lately(releases, A, now)
    assert deploy.retain(releases, {B, C} | deploy.left_lately(releases, B, now + 3 * 86400)) == [A]
    (tmp_path / "LEFT").write_text("[broken", encoding="utf-8")
    assert deploy.left_lately(releases, None, now) == set()
    assert deploy.left_lately(tmp_path / "none" / "releases", None, now) == set()
