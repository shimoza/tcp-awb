"""The public pages say what is true today (his question of 2026-12-25: are the texts and pictures on GitHub current):
the README of the dataset names the reads on a customer tenant and the areas whose fact waits for a recheck and shows
how a fact is made; COMMANDS.md has no dead link; no row of the test list carries a second word for passing."""
from __future__ import annotations

import json
import re
from pathlib import Path

from awb.tcp import dataset

ROOT = Path(__file__).resolve().parent.parent


def test_the_sources_name_the_reads_on_a_customer_tenant():
    records = [{"source": "live read on a customer tenant, 2026-10-02"}, {"source": "live call on a test tenant"},
               {"source": "service description, customer data"}, {}]
    assert dataset.customer_reads(records) == 1
    assert "except 1 on the tenant of a customer" in dataset.sources_text(10, 9, 1)
    assert "customer" not in dataset.sources_text(10, 9)


def test_an_area_whose_fact_waits_for_a_recheck_says_so():
    def fact(ident, area, level):
        return {"id": ident, "class": "stable", "negative": False, "level": level,
                "statement": "T Cloud Public (TCP) covers %s: with a service." % area}
    text = "\n".join(t for _, t in dataset.coverage_blocks(
        [fact("KB-AAAA", "backup", "V3"), fact("KB-BBBB", "logging", "V0")], [], "18.11.2026"))
    assert "(KB-AAAA)" in text and "(KB-BBBB, recheck due)" in text


def test_the_picture_of_the_dataset_carries_no_number():
    kind, text = dataset.HOW_IT_WORKS
    assert kind == "p" and text.startswith("```mermaid\nflowchart LR\n") and text.endswith("```")
    assert not re.search(r"\d", text)


def test_every_link_between_the_pages_leads_to_a_file():
    dead = []
    for page in [ROOT / "README.md", ROOT / "COMMANDS.md", *sorted((ROOT / "docs").glob("*.md"))]:
        for link in re.findall(r"\]\(([^)#:\s]+\.md)(?:#[^)]*)?\)", page.read_text(encoding="utf-8")):
            if not (page.parent / link).exists():
                dead.append("%s: %s" % (page.name, link))
    assert dead == []


def test_the_test_list_has_one_word_for_passing():
    rows = json.loads((ROOT / "build" / "tests.json").read_text(encoding="utf-8"))["tests"]
    assert "pass" not in {r["status"] for r in rows}
