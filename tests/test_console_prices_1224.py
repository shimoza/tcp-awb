"""The page of the prices for a person who has only the browser (2026-12-24): a month beside the hour, words for the
reserved terms, never a bare 0, a clear sentence for a region without prices and every column on a phone. The answers
of the price API are invented; no network."""
from __future__ import annotations

from decimal import Decimal
from types import SimpleNamespace

import pytest

from awb import jobs
from awb.tcp import price
from awb.tcp.web import contract, reader_api
from tests import portalpage

DOC = contract.build()


def raw(ident, payg, unit="h", **more):
    zero = {t: "0.000000 EUR" for t in ("R12", "R24", "R36", "RU12", "RU24", "RU36")}
    return dict({"id": ident, "productIdParameter": "ecs", "opiFlavour": "x1.large.4", "productName": "Invented x1",
                 "osUnit": "Open Linux", "unit": unit, "region": "eu-de", "priceAmount": payg + " EUR",
                 "idGroupTiered": ""}, **{**zero, **more})


SERVER = raw("A", "0.244514", R12="123.490000 EUR", R24="108.960000 EUR", RU12="110.000000 EUR")
FREE_TIER = raw("B", "0.000000", "GB/month", idGroupTiered="T", fromOn=0, upTo=1)
PAID_TIER = raw("C", "0.080000", "GB/month", idGroupTiered="T", fromOn=2, upTo=1000)
NO_PRICE = raw("D", "0.000000", R12="0.000000 EUR")


@pytest.fixture
def listing(monkeypatch):
    def give(*raws, reason=None):
        got = jobs.Listing.unknown(reason) if reason else jobs.Listing.of(price.Record.from_raw(r) for r in raws)
        fetch = price.Fetch(got, "x", "2026-12-23 18:45 UTC", "2026-11-12 15:16:08", len(raws))
        monkeypatch.setattr(price, "fetch", lambda service, region: fetch)
    return give


def answer(**query):
    status, data = reader_api.price_answer(None, dict({"service": "ecs", "region": "eu-de"}, **query))
    if status == 200:
        assert contract.validate(DOC, data, contract.ref("PriceAnswer")) == []
    return status, data


def test_a_month_stands_beside_the_hour_and_the_hours_are_stated(listing):
    listing(SERVER)
    status, data = answer()
    terms = data["rates"][0]["terms"]
    assert status == 200 and data["hours_per_month"] == 730
    assert terms["PAYG"] == {"state": "price", "amount": "0.244514", "per_month": "178.50"}
    # Reserved is a flat amount per month whatever the unit of the row says (KB-DXYK)
    assert terms["R12"] == {"state": "price", "amount": "123.490000", "per_month": "123.49"}
    assert terms["RU12"]["per_month"] == "110.00" and list(terms) == list(price.TERMS)


def test_a_zero_is_never_shown_as_a_price(listing):
    listing(SERVER, FREE_TIER, PAID_TIER, NO_PRICE)
    server, free, paid, none = answer()[1]["rates"]
    assert server["terms"]["R36"] == {"state": "not_offered", "amount": None, "per_month": None}
    assert free["terms"]["PAYG"]["state"] == "free" and free["tier"] == "0 to 1"
    assert paid["terms"]["PAYG"]["state"] == "price" and paid["terms"]["PAYG"]["per_month"] is None
    assert paid["tier"] == "2 to 1000"
    assert none["terms"]["PAYG"]["state"] == "no_price" and none["terms"]["PAYG"]["amount"] is None


def test_the_age_of_the_price_list_is_a_date(listing):
    listing(SERVER)
    data = answer()[1]
    assert data["fetched_at"] == "2026-12-23 18:45 UTC" and data["list_date"] == "2026-11-12"


def test_a_region_without_prices_gets_a_sentence_and_no_outage(listing):
    listing(reason=price.REFUSED + "; it answers this way to a service name it does not know")
    status, data = answer(service="dms", region="eu-ch2")
    assert status == 200 and data["records"] == [] and data["rates"] == []
    assert "no prices for dms in eu-ch2" in data["note"] and "Swiss" in data["note"]
    status, data = answer(service="dms")
    assert status == 200 and "no prices for dms in eu-de" in data["note"] and "Swiss" not in data["note"]
    listing()
    assert "no prices for ecs in eu-nl" in answer(region="eu-nl")[1]["note"]
    listing(reason="the price API did not answer (timeout)")
    assert answer()[0] == 503
    # the Swiss region says it also above the few rows there are
    listing(dict(SERVER, region="eu-ch2"))
    assert "Swiss" in answer(region="eu-ch2")[1]["note"]


def test_the_reason_of_the_price_api_is_the_one_the_page_reads(monkeypatch):
    monkeypatch.setattr(price, "_get_json", lambda url, timeout: (500, {"response": {"code": "Error"}}))
    assert price.fetch("dms", "eu-ch2", base="http://127.0.0.1:1/").listing.reason.startswith(price.REFUSED)


def test_a_filter_that_leaves_nothing_says_where_the_other_machine_types_are(listing):
    listing(SERVER)
    data = answer(grep="m9.")[1]
    assert data["records"] == [] and "ecsflex" in data["note"]


def test_the_page_shows_words_and_never_a_zero_or_an_internal_label(listing):
    listing(SERVER, FREE_TIER, PAID_TIER, NO_PRICE)
    data = answer()[1]
    html = portalpage.run("await lookUpPrices();return $('#price-results').innerHTML", {"/api/price": data}, "#prices")
    words = portalpage.text(html)
    for need in ("Pay as you go", "Reserved 12 months", "Reserved 24 months", "Reserved 36 months", "not offered",
                 "178.50 EUR a month", "0.244514 EUR per hour", "730 hours", "123.49 EUR a month", "free of charge",
                 "paid upfront", "110.00 EUR a month", "no price listed", "12 Nov 2026", "2 to 1000"):
        assert need in words, need
    for gone in ("PAYG", "R12", "R24", "R36", "RU12", "KB-5LLN", "0.000000", "server time"):
        assert gone not in words, gone
    # on a phone each cell carries the name of its column
    assert html.count('data-label="Reserved 12 months"') == 4


def test_the_page_tells_a_region_without_prices_from_an_outage(listing):
    listing(reason=price.REFUSED)
    data = answer(service="dms", region="eu-ch2")[1]
    code = "await lookUpPrices({service:'dms',region:'eu-ch2',grep:''});return $('#price-results').innerHTML"
    words = portalpage.text(portalpage.run(code, {"/api/price": data}, "#prices"))
    assert "no prices for dms in eu-ch2" in words and "Try again" not in words
    down = portalpage.text(portalpage.run(code, {"/api/price": [503, {"error": reader_api.NO_PRICES}]}, "#prices"))
    assert "Try again" in down


def test_a_record_of_a_stand_in_without_the_new_terms_still_reads():
    rec = SimpleNamespace(unit="h", prices={"PAYG": Decimal("1"), "R12": None})
    got = reader_api.rate(rec, set())
    assert got["terms"]["R12"]["state"] == "unknown" and got["terms"]["RU36"]["state"] == "unknown"
