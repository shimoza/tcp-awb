"""Is a service offered in a region (2026-12-24): the lists of `awb service check` with the date of the service
description, the price list of the region as the proof and "open" where nothing proves it. Invented price records; the
service names are the public ones of rules/services.tsv."""
from __future__ import annotations

import json

import pytest

from awb import offered
from awb.tcp.web import availability, contract, factsearch, reader_api
from tests import portalpage

DOC = contract.build()


def snapshot(home, region, day, *services):
    folder = home.shared / "prices" / "tcp" / region
    folder.mkdir(parents=True, exist_ok=True)
    rows = [{"id": "%s-%d" % (region, n), "productIdParameter": code, "productId": name, "region": region,
             "priceAmount": "1.000000 EUR", "unit": "h"} for n, (code, name) in enumerate(services)]
    (folder / (day + ".json")).write_text(json.dumps({"fetched_at": day + " 10:00 UTC", "records": rows}))


@pytest.fixture
def data(home):
    availability._KEPT.clear()
    snapshot(home, "eu-de", "2026-12-12", ("obs", "Object Storage Service"))
    snapshot(home, "eu-de", "2026-12-19", ("obs", "Object Storage Service"), ("evs", "Elastic Volume Service"))
    snapshot(home, "eu-nl", "2026-12-19", ("evs", "Elastic Volume Service"))
    status, got = reader_api.availability_answer(home, {})
    assert status == 200 and contract.validate(DOC, got, contract.ref("Availability")) == []
    yield got
    availability._KEPT.clear()


def row(data, short):
    return next(s for s in data["services"] if s["short"] == short)


def test_every_service_of_the_check_is_there_with_the_date_of_its_source(data):
    catalog = offered.load()
    assert data["revision"] == catalog.revision and data["price_lists"] == {"eu-de": "2026-12-19", "eu-nl": "2026-12-19"}
    named = {s["service"] for s in data["services"]}
    assert {s.name for s in catalog.services} | {r[0] for r in catalog.not_offered} == named
    for s in data["services"]:
        found = catalog.find(s["service"])
        assert (s["offered"] == "yes") == offered.check(s["service"], catalog).offered or len(found) > 1, s["service"]


def test_a_region_says_yes_only_with_a_proof_and_open_without_one(data):
    obs, evs, gone, bms = (row(data, x) for x in ("OBS", "EVS", "VBS", "BMS"))
    assert obs["regions"]["eu-de"]["offered"] == "yes" and obs["regions"]["eu-de"]["checked"] == "2026-12-19"
    assert obs["regions"]["eu-nl"]["offered"] == "open" and "Check it first" in obs["regions"]["eu-nl"]["note"]
    assert evs["regions"]["eu-nl"]["offered"] == "yes"
    assert {r["offered"] for x in (gone, bms) for r in x["regions"].values()} == {"no"}
    assert "2026-01-01" in gone["note"] and "bucket" in obs["words"]


def test_a_host_without_price_lists_and_facts_proves_nothing(home):
    got = availability.build(home)
    states = {r["offered"] for s in got["services"] if s["offered"] == "yes" for r in s["regions"].values()}
    assert states == {"open"} and got["price_lists"] == {}


def test_the_answer_is_an_error_when_a_list_cannot_be_read(home, monkeypatch):
    availability._KEPT.clear()
    monkeypatch.setattr(availability.factsflavors, "read_curated", lambda: (_ for _ in ()).throw(OSError("gone")))
    assert reader_api.availability_answer(home, {}) == (503, {"error": reader_api.NO_AVAILABILITY})


def page(data, query, region):
    code = ("state.offerQuery=%s;state.offerRegion=%s;await loadAvailability();return $('#offer-results').innerHTML"
            % (json.dumps(query), json.dumps(region)))
    return portalpage.text(portalpage.run(code, {"/api/availability": data}, "#availability"))


def test_the_page_answers_the_question_in_a_sentence_with_its_date(data):
    words = page(data, "OBS", "eu-de")
    assert "Yes. Object Storage Service (OBS) is offered in eu-de." in words and "19 Dec 2026" in words
    words = page(data, "bucket", "eu-nl")
    assert "Not proven. " in words and "Object Storage Service" in words
    words = page(data, "bare metal", "eu-de")
    assert "No. Bare Metal Server (BMS) is not offered." in words
    words = page(data, "obs", "eu-ch2")
    assert "Swiss" in words and "Yes." not in words and "No." not in words
    words = page(data, "no such thing", "eu-de")
    assert "does not list" in words and offered.revision_label(offered.load())[:2] in words
    # without a question the page lists everything with one column per region
    words = page(data, "", "eu-de")
    assert "Germany" in words and "Netherlands" in words and "Elastic Cloud Server" in words


def test_a_fact_named_by_its_id_is_found_by_its_id(home, register_path):
    from awb import kb
    a = kb.add("The invented region has two zones.", scope="tcp", tags=["ecs"], grade="live", cls="stable",
               source="an invented check", where=home, register_path=register_path).id
    assert [e.id for _, e, _ in factsearch.find("see " + a.lower(), where=home)] == [a]
    assert factsearch.find("KB-ZZZZ", where=home) == []
