"""UX review 2026-12-18: a refused tag names the nearest known tags, never the given text."""
from awb import kb


def test_a_near_miss_names_the_known_tag(monkeypatch):
    monkeypatch.setattr(kb, "known_tags", lambda: ["ecs", "evs", "network", "cce"])
    _tags, refusals = kb._clean_tags(["ecs,netwrok"])
    assert refusals == ["tag 2 is not in rules/tags.txt; the nearest: network"]


def test_a_far_miss_points_to_the_list_and_echoes_nothing(monkeypatch):
    monkeypatch.setattr(kb, "known_tags", lambda: ["ecs", "evs"])
    _tags, refusals = kb._clean_tags(["zzqq"])
    assert refusals == ["tag 1 is not in rules/tags.txt; rules/tags.txt lists them"] and "zzqq" not in refusals[0]
