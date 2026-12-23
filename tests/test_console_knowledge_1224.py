"""The page of the knowledge base for a person who has only the browser (2026-12-24): the obvious question finds its fact, every
fact shows where it comes from and when it was checked, and the page uses words a stranger knows. Invented facts."""
from __future__ import annotations

import pytest

from awb import kb
from awb.tcp.web import contract, factsearch, reader_api
from tests import portalpage

LIMIT = ("RDS for MySQL is capped at 4 TB of storage: the service description gives RDS disks of 40 GiB to 4 TiB.")
REPLICAS = "Relational Database Service (RDS) for PostgreSQL allows a maximum of five read replicas per instance."
CRYPT = "For RDS for PostgreSQL the encryption covers the instance disk, never the copy in the object storage."
URL = "https://docs.example.test/rds/limits"


@pytest.fixture
def facts(home, register_path):
    ids = {}
    for key, statement, tags in (("limit", LIMIT, ["rds", "storage"]), ("replicas", REPLICAS, ["rds", "rds-pg"]),
                                 ("crypt", CRYPT, ["rds-pg"]),
                                 ("buckets", "An account can create at most 100 buckets by default, the limit counts "
                                             "all its users.", ["obs"]),
                                 ("group", "A security group holds up to 50 rules of each direction.", ["vpc"])):
        ids[key] = kb.add(statement, scope="tcp", tags=tags, grade="contract", cls="stable",
                          source="service description, section 3.2.1, %s." % URL, where=home,
                          register_path=register_path).id
    return home, ids


@pytest.mark.parametrize("question", ["maximum disk size RDS PostgreSQL", "how big can an RDS disk be",
                                      "What is the maximum disk size of RDS for PostgreSQL?"])
def test_the_obvious_question_finds_the_fact_that_says_it_with_other_words(facts, question):
    home, ids = facts
    assert factsearch.find(question, where=home)[0][1].id == ids["limit"]


def test_the_search_names_the_words_a_fact_lacks_and_leaves_weak_matches_out(facts):
    home, ids = facts
    found = {e.id: lacks for _, e, lacks in factsearch.find("maximum disk size RDS PostgreSQL", where=home)}
    assert found[ids["limit"]] == ["postgresql"] and "disk" in found[ids["replicas"]]
    assert ids["group"] not in found
    assert [e.id for _, e, _ in factsearch.find("how many buckets can I create", where=home)][0] == ids["buckets"]
    assert factsearch.find("nothingmatcheszzz", where=home) == [] and factsearch.find("the of", where=home) == []


def test_the_answer_carries_the_source_its_links_and_the_check_date(facts):
    home, ids = facts
    status, data = reader_api.kb_answer(home, {"q": "maximum disk size RDS PostgreSQL"})
    fact = data["facts"][0]
    assert status == 200 and fact["id"] == ids["limit"] and fact["links"] == [URL] and URL in fact["source"]
    assert fact["checked"] and fact["lacks"] == ["postgresql"]
    doc = contract.build()
    assert contract.validate(doc, data, contract.ref("KbAnswer")) == []


def test_a_link_is_a_web_address_and_never_its_punctuation():
    assert reader_api.links("see https://a.example.test/x, (https://b.example.test/y). http://c.example.test and "
                            "javascript:alert(1); https://a.example.test/x") == ["https://a.example.test/x",
                                                                                 "https://b.example.test/y"]


FACT = {"id": "KB-Q7M4", "statement": LIMIT, "grade": "contract", "class": "stable", "checked": "2026-11-28",
        "expires": "2026-12-01", "expired": True, "source": "section 3.2.1, %s <b>" % URL, "links": [URL],
        "lacks": ["postgresql"]}
ANSWER = {"source": "AWB knowledge base", "fetched_at": "2026-12-23T10:00:00+00:00", "query": "x", "withheld": 0,
          "facts": [FACT]}


def test_every_fact_on_the_page_shows_source_date_and_words_a_stranger_knows():
    row, dialog = portalpage.run("state.query='x';await searchKnowledge();factDetail('KB-Q7M4');"
                                 "return [$('#kb-results').innerHTML,$('#detail-title').textContent+$('#detail-body').innerHTML]",
                                 {"/api/kb": ANSWER})
    for html in (row, dialog):
        words = portalpage.text(html)
        assert "28 Nov 2026" in words and "section 3.2.1" in words and "Contract" in words and "KB-Q7M4" in words
        assert 'href="%s"' % URL in html and 'rel="noopener noreferrer"' in html and "<b>" not in html
        assert "Check due" in words and "stable" not in words
    assert "postgresql" in portalpage.text(row)


def test_the_page_says_so_when_no_fact_answers():
    words = portalpage.text(portalpage.run("state.query='x';await searchKnowledge();return $('#kb-results').innerHTML",
                                           {"/api/kb": dict(ANSWER, facts=[])}))
    assert "No fact" in words and "Ask" in words and "name check" not in words
