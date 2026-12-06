"""Review of 2026-12-06, H2: the harvest rule orders the project and customer code into the source of a fact read
live ("live read on CUST-XXXX tenant, tcp-xxxx, DATE"), and the exit check withheld every such fact from the
dataset. The dataset build now takes the code out of the source of its copy; the knowledge base keeps it. The codes
here are invented."""
from __future__ import annotations

from awb import kb
from awb.tcp import dataset
from tests import fixtures as fx
from tests.test_dataset import TODAY, facts, live, new  # noqa: F401

CODE = "tcp-q7m4"
DAY = "2026-10-06"
ON_CUSTOMER = "live read on %s tenant, %s, %s" % (fx.CUSTOMER_CODE, CODE, DAY)
ON_TEST = "lab run of %s on a test tenant, GET /v1/{project_id}/vpcs, 200" % CODE


def test_h2_the_source_of_the_copy_says_where_and_when_and_carries_no_code():
    assert kb.code_free_source(ON_CUSTOMER, "live", "2026-10-08") == "live read on a customer tenant, %s" % DAY
    assert kb.code_free_source(ON_TEST, "live", "2026-10-08") == "live read on a test tenant, 2026-10-08"
    assert kb.code_free_source("live read on a customer tenant, %s, %s" % (CODE, DAY), "live", "2026-10-08") == \
        "live read on a customer tenant, %s" % DAY
    plain = "live API call on a test tenant, eu-de"
    assert kb.code_free_source(plain, "live", DAY) == plain                 # no code: as it is
    assert kb.code_free_source("said in the call of %s" % CODE, "said", DAY) == "said in the call of %s" % CODE


def test_h2_a_harvested_fact_leaves_in_the_dataset_and_the_knowledge_base_keeps_its_code(home, facts, tmp_path):
    customer = new("A VPC of the tenant keeps its CIDR after a subnet is added", grade="live", tags=["vpc"],
                   source=ON_CUSTOMER)
    test = new("A VPC list answers with a marker for the next page", grade="live", tags=["vpc"], source=ON_TEST)
    stated = new("The VPC quota of %s was raised to 20" % CODE, grade="live", tags=["vpc"], source=ON_TEST)
    said = new("The API reference names a marker for the VPC list", grade="docs", tags=["vpc"],
               source="found for %s in the user guide" % CODE)
    records, left = kb.export(today=TODAY, include_expired=True)
    assert {customer.id, test.id, stated.id, said.id}.isdisjoint({r["id"] for r in records}) and left["withheld"] == 4
    records, left = kb.export(today=TODAY, include_expired=True, code_free_sources=True)
    by_id = {r["id"]: r for r in records}
    assert by_id[customer.id]["source"] == "live read on a customer tenant, %s" % DAY
    assert by_id[test.id]["source"] == "live read on a test tenant, %s" % TODAY.isoformat()
    assert stated.id not in by_id and said.id not in by_id and left["withheld"] == 2    # a code elsewhere, and one in a source that is no live read, keeps it in
    built = dataset.build(home, out=tmp_path / "out", today=TODAY)
    rows = {row["id"]: row for row in dataset.read_facts(built.folder / "facts.jsonl")}
    assert rows[customer.id]["source"] == "live read on a customer tenant, %s" % DAY
    assert rows[test.id]["source"] == "live read on a test tenant, %s" % TODAY.isoformat()
    assert stated.id not in rows and said.id not in rows
    for item in built.folder.rglob("*"):
        if item.is_file() and item.suffix in (".jsonl", ".md", ".json", ".txt"):
            text = item.read_text(encoding="utf-8", errors="replace")
            assert CODE not in text and fx.CUSTOMER_CODE not in text, item.name
    kept = {e.id: e.source for e in kb.load(home)}
    assert kept[customer.id] == ON_CUSTOMER and kept[test.id] == ON_TEST         # the knowledge base keeps the code
