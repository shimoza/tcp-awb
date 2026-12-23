"""A mapping row that cites a merged fact cites the fact that stays (2026-12-23: the rehearsal of the release of
2026-12-24 lost ten rows, Amazon EKS and AWS IAM among them, after a facts audit had merged what they cite)."""
from __future__ import annotations

from awb.tcp import factsmapping as fm
from tests.test_facts_tables import ECS_FACT, catalog


def row(**kw):
    return dict({"cloud": "aws", "service": "Planted EC2", "names": [], "tcp": ["Elastic Cloud Server"], "fit": "close",
                 "note": "Virtual servers", "gap": "six service names (KB-AAAA)", "facts": ["KB-AAAA", "KB-3KHR"],
                 "families": [], "line": 1}, **kw)


def build(seed, merged=None):
    return fm.build_mapping([ECS_FACT], catalog(), "2026-12-24", [], [], seed, merged=merged)


def test_a_row_that_cites_a_merged_fact_keeps_its_place_and_cites_the_one_that_stays():
    assert build([row()]).rows == []                                   # before: the row left without a word to follow
    got = build([row()], {"KB-AAAA": "KB-BBBB", "KB-BBBB": "KB-3KHR"}).rows
    assert len(got) == 1 and got[0]["facts"] == ["KB-3KHR"] and got[0]["gap"] == "six service names (KB-3KHR)"


def test_a_fact_that_went_for_good_still_takes_the_row_along():
    built = build([row()], {"KB-CCCC": "KB-3KHR"})
    assert built.rows == [] and built.left["its text cites a fact the dataset no longer holds"] == 1


def test_a_ring_of_merges_ends():
    assert build([row()], {"KB-AAAA": "KB-BBBB", "KB-BBBB": "KB-AAAA"}).rows == []
