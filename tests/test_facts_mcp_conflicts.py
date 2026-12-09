"""Conflicting facts (server 1.6, candidate S1 of the questions of 2026-12-08): `awb kb conflict` links two facts on
both entries and clears the link, the dataset build carries the link into facts.jsonl and facts.md and the server
shows the pair together with the live fact first (tcp_facts_search), the link (tcp_fact_get) and every open conflict,
the newest first (tcp_conflicts). Invented facts only."""
from __future__ import annotations

import json
import os
import sys
from datetime import date

import pytest

from awb import kb
from awb.tcp import dataset
from tests.test_dataset import TODAY, new
from tests.test_mcp import META, Client

ENV = ("HOME", "PATH", "LANG", "LC_ALL", "TMPDIR")
DOCS = "OBS buckets in eu-de keep at most 100 lifecycle rules per bucket"
LIVE = "OBS buckets in eu-de kept 1000 lifecycle rules per bucket in a planted test"
OLD = "ECS instances in eu-de carry at most 10 tags each"
NEWER = "ECS instances in eu-de carried 20 tags each in a planted test"
SD = "IAM in eu-de allows 50 custom policies per tenant"
PAGE = "IAM in eu-de allows 200 custom policies per tenant as a product page says"
LONE = "Elastic Volume Service (EVS) disks in eu-de grow online up to 32 TiB"


def _server():
    flag = sys.dont_write_bytecode
    try:
        from awb.tcp import tcp_facts_mcp as server
    finally:
        sys.dont_write_bytecode = flag
    return server


def _seed() -> dict:
    """Seven invented facts: three pairs to link and one alone."""
    return {"docs": new(DOCS, grade="docs", tags=["obs"], force_new=True).id,
            "live": new(LIVE, grade="live", tags=["obs"], source="live API call, eu-de", force_new=True).id,
            "old": new(OLD, grade="docs", checked=date(2026, 6, 1), force_new=True).id,
            "newer": new(NEWER, grade="live", source="live API call, eu-de", force_new=True).id,
            "sd": new(SD, grade="contract", tags=["iam"], force_new=True).id,
            "page": new(PAGE, grade="docs", tags=["iam"], force_new=True).id,
            "lone": new(LONE, grade="docs", tags=["evs"], force_new=True).id}


def _link(ids: dict) -> None:
    kb.conflict(ids["docs"], ids["live"], "docs-vs-live", today=date(2026, 10, 5))
    kb.conflict(ids["newer"], ids["old"], "old-vs-new", today=date(2026, 10, 7))
    kb.conflict(ids["sd"], ids["page"], "price-vs-sd", today=date(2026, 10, 6))


@pytest.fixture
def built(home, tmp_path):
    ids = _seed()
    _link(ids)
    return dataset.build(home, out=tmp_path / "ds", today=TODAY, live=False), ids


def _facts(folder) -> dict[str, dict]:
    lines = [json.loads(x) for x in (folder / "facts.jsonl").read_text(encoding="utf-8").splitlines()]
    return {r["id"]: r for r in lines[1:]}


def _call(ds, name: str, args: dict) -> dict:
    res = _server().call_tool(ds, name, args)
    assert res["isError"] is False, res
    return json.loads(res["content"][0]["text"])


# --------------------------------------------------------------------------- the knowledge base


def test_a_link_is_written_on_both_entries_and_cleared_from_both(home):
    ids = _seed()
    a, b = kb.conflict(ids["docs"], ids["live"], "docs-vs-live", today=date(2026, 10, 5))
    assert a.conflicts == ((ids["live"], "docs-vs-live", "2026-10-05"),)
    assert b.conflicts == ((ids["docs"], "docs-vs-live", "2026-10-05"),)
    text = kb.render(kb.get(ids["docs"]))
    assert "conflicts: %s docs-vs-live 2026-10-05\n" % ids["live"] in text
    assert kb.parse(text, ids["docs"]).conflicts == a.conflicts
    assert kb.get(ids["live"]).statement == LIVE                        # the link changes nothing else
    kb.conflict(ids["docs"], ids["sd"], "price-vs-sd", today=date(2026, 10, 6))
    assert [c[0] for c in kb.get(ids["docs"]).conflicts] == sorted([ids["live"], ids["sd"]])
    a, b = kb.conflict(ids["live"], ids["docs"], clear=True)
    assert [c[0] for c in a.conflicts] == [] and [c[0] for c in b.conflicts] == [ids["sd"]]
    assert "conflicts:" not in kb.render(kb.get(ids["live"]))


def test_a_link_is_refused_twice_to_itself_to_a_retired_entry_and_a_clear_without_a_link(home):
    ids = _seed()
    kb.conflict(ids["docs"], ids["live"], "docs-vs-live")
    with pytest.raises(kb.Refused) as err:
        kb.conflict(ids["live"], ids["docs"], "old-vs-new")
    assert "linked already (docs-vs-live" in err.value.reasons[0]
    with pytest.raises(kb.KBError):
        kb.conflict(ids["docs"], ids["docs"], "docs-vs-live")
    with pytest.raises(kb.KBError):
        kb.conflict(ids["docs"], ids["old"], "docs-against-live")
    with pytest.raises(kb.Refused) as err:
        kb.conflict(ids["sd"], ids["page"], clear=True)
    assert "not linked" in err.value.reasons[0]
    kb.retire(ids["lone"], "a planted withdrawal")
    with pytest.raises(kb.Refused) as err:
        kb.conflict(ids["sd"], ids["lone"], "old-vs-new")
    assert "%s is retired" % ids["lone"] in err.value.reasons[0]
    assert not kb.get(ids["sd"]).conflicts


def test_a_hand_written_conflicts_line_must_be_well_formed(home):
    ids = _seed()
    text = kb.render(kb.get(ids["docs"]))
    for bad in ("conflicts: %s docs-vs-live" % ids["live"], "conflicts: %s guess 2026-10-05" % ids["live"],
                "conflicts: %s docs-vs-live 2026-10-05" % ids["docs"]):
        with pytest.raises(kb.KBError) as err:
            kb.parse(text.replace("source:", bad + "\nsource:"), ids["docs"])
        assert "conflicts" in str(err.value)


def test_the_command_sets_and_clears_the_link(home, capsys):
    ids = _seed()
    assert kb.main(["conflict", "--kind", "docs-vs-live", ids["docs"], ids["live"]]) == 0
    assert "linked %s and %s as conflicting (docs-vs-live)" % (ids["docs"], ids["live"]) in capsys.readouterr().out
    assert kb.main(["conflict", "--kind", "docs-vs-live", ids["docs"], ids["live"]]) == 1
    assert "refused" in capsys.readouterr().err
    assert kb.main(["show", ids["live"]]) == 0
    assert "conflicts: %s docs-vs-live" % ids["docs"] in capsys.readouterr().out
    assert kb.main(["conflict", "--clear", ids["live"], ids["docs"]]) == 0
    assert "cleared" in capsys.readouterr().out
    assert kb.main(["conflict", ids["live"], ids["docs"]]) == 2                  # a kind or --clear is needed
    assert not kb.get(ids["docs"]).conflicts and not kb.get(ids["live"]).conflicts


# --------------------------------------------------------------------------- the dataset build


def test_the_build_carries_the_links_into_facts_jsonl_and_facts_md(built):
    b, ids = built
    facts = _facts(b.folder)
    assert facts[ids["docs"]]["conflicts_with"] == [ids["live"]]
    assert facts[ids["live"]]["conflicts"] == [{"id": ids["docs"], "kind": "docs-vs-live", "since": "2026-10-05"}]
    assert facts[ids["old"]]["conflicts"] == [{"id": ids["newer"], "kind": "old-vs-new", "since": "2026-10-07"}]
    assert "conflicts" not in facts[ids["lone"]] and "conflicts_with" not in facts[ids["lone"]]
    md = (b.folder / "facts.md").read_text(encoding="utf-8")
    line = [x for x in md.splitlines() if x.startswith("- " + DOCS)][0]
    assert line.endswith("; conflicts with %s, docs-vs-live)" % ids["live"])
    assert "conflicts with %s, price-vs-sd" % ids["sd"] in (b.folder / "topics" / "iam.md").read_text(
        encoding="utf-8")


def test_a_link_to_a_fact_that_stays_out_goes(home, tmp_path):
    ids = _seed()
    _link(ids)
    kb.retire(ids["page"], "a planted withdrawal")
    folder = dataset.build(home, out=tmp_path / "ds", today=TODAY, live=False).folder
    facts = _facts(folder)
    assert ids["page"] not in facts and "conflicts" not in facts[ids["sd"]]
    assert "price-vs-sd" not in (folder / "facts.md").read_text(encoding="utf-8")
    assert facts[ids["docs"]]["conflicts_with"] == [ids["live"]]


# --------------------------------------------------------------------------- the server


def test_a_search_shows_the_pair_together_with_the_live_fact_first(built):
    b, ids = built
    ds = _server().Dataset(b.folder)
    got = _call(ds, "tcp_facts_search", {"query": "obs lifecycle rules at most 100"})
    order = [h["id"] for h in got["facts"]]
    assert order.index(ids["live"]) + 1 == order.index(ids["docs"])        # together, the live fact first
    docs = [h for h in got["facts"] if h["id"] == ids["docs"]][0]
    assert docs["conflicts_with"] == [ids["live"]] and "the documentation against a live test" in docs["conflict"]
    assert "never pick one in silence" in got["conflict_note"]
    only = _call(ds, "tcp_facts_search", {"query": "lifecycle rules", "grade": "docs"})
    assert [h["id"] for h in only["facts"]][:2] == [ids["live"], ids["docs"]]
    assert only["facts"][0]["shown_with"] == ids["docs"] and "score" not in only["facts"][0]
    plain = _call(ds, "tcp_facts_search", {"query": "evs disks grow online"})
    assert plain["facts"][0]["id"] == ids["lone"] and "conflict_note" not in plain
    assert "conflicts_with" not in plain["facts"][0]


def test_fact_get_shows_the_other_fact_of_the_link(built):
    b, ids = built
    ds = _server().Dataset(b.folder)
    got = _call(ds, "tcp_fact_get", {"id": ids["old"]})
    assert got["conflicts_with"] == [ids["newer"]]
    [other] = got["conflicts"]
    assert (other["id"], other["kind"], other["since"], other["statement"]) == (
        ids["newer"], "old-vs-new", "2026-10-07", NEWER)
    assert other["citation"].startswith("(%s, V3 live" % ids["newer"]) and got["conflict_note"]
    lone = _call(ds, "tcp_fact_get", {"id": ids["lone"]})
    assert "conflicts" not in lone and "conflict_note" not in lone


def test_tcp_conflicts_lists_the_open_conflicts_newest_first(built):
    b, ids = built
    ds = _server().Dataset(b.folder)
    got = _call(ds, "tcp_conflicts", {})
    assert got["count"] == 3
    assert [(c["kind"], c["since"]) for c in got["conflicts"]] == [
        ("old-vs-new", "2026-10-07"), ("price-vs-sd", "2026-10-06"), ("docs-vs-live", "2026-10-05")]
    assert [f["id"] for f in got["conflicts"][0]["facts"]] == [ids["newer"], ids["old"]]      # the live fact first
    assert [f["id"] for f in got["conflicts"][1]["facts"]] == [ids["sd"], ids["page"]]        # V2 before V1
    assert all(f["citation"] for c in got["conflicts"] for f in c["facts"])
    obs = _call(ds, "tcp_conflicts", {"service": "OBS"})
    assert obs["count"] == 1 and obs["conflicts"][0]["kind"] == "docs-vs-live" and obs["service"] == "OBS"
    none = _call(ds, "tcp_conflicts", {"service": "EVS"})
    assert none["count"] == 0 and none["conflicts"] == [] and "no open conflict about EVS" in none["note"]


def test_a_dataset_without_links_has_no_open_conflict(home, tmp_path):
    _seed()
    folder = dataset.build(home, out=tmp_path / "ds", today=TODAY, live=False).folder
    got = _call(_server().Dataset(folder), "tcp_conflicts", {})
    assert got["count"] == 0 and "built before server 1.6 carries no links" in got["note"]


def test_the_tool_answers_over_stdio_read_only(built):
    b, ids = built
    c = Client("--data", str(b.folder), env={k: os.environ[k] for k in ENV if k in os.environ})
    try:
        listed = c.request("tools/list", {"_meta": META})["result"]["tools"]
        tool = [t for t in listed if t["name"] == "tcp_conflicts"][0]
        assert tool["annotations"]["readOnlyHint"] and "required" not in tool["inputSchema"]
        res = c.request("tools/call", {"_meta": META, "name": "tcp_conflicts", "arguments": {"service": "iam"}})
        got = json.loads(res["result"]["content"][0]["text"])
        assert got["count"] == 1 and got["conflicts"][0]["kind"] == "price-vs-sd"
    finally:
        assert c.close() == 0
