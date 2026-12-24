"""The new prices the service description announces against the price API (2026-12-24): the text gives a price from a day
on, the API still serves the old one. awb/tcp/pricecontract.py reads the rows, awb price, awb pricebook and awb migrate
name them. The tables are invented in the layout of the text, but for one public snippet (NAT gateway)."""
from __future__ import annotations

import datetime
import json
from decimal import Decimal
from pathlib import Path

import pytest

from awb import cli, jobs
from awb.tcp import migrate, price, pricebook, pricecontract
from tests.tcp_fake import FakePriceAPI, default_records, record
from tests.test_migrate import FakeFetch, RECORDS, _mapped, by_row, mig  # noqa: F401
from tests.test_pricebook import folder, quiet, run, sheet_cells, spec_file  # noqa: F401
from tests.test_review import project  # noqa: F401

TODAY = datetime.date(2026, 12, 24)
PASSED, COMING = datetime.date(2026, 12, 1), datetime.date(2099, 2, 1)

INVENTED = """
   Last revised: 18.11.2026
9.1.1         Test gateway
                              Name                   EU-DE        EU-NL
                                                      Open         Open
                                                    Elastic in   Elastic in
                                                    Euro/hour    Euro/hour
                              Test gateway tiny      0.010000 0.010000
                              Test gateway big          9.20        8.10
                                                         from        from
                                                   01.12.2026: 01.12.2026:
                                                     0.600000 0.500000
                              Test gateway slow      0.120000        n.a.
                              for lab                     from
                                                    01.02.2099:
                                                     0.150000

9.1.2         Test log
                              Name                   charging    price EU-   price EU-
                                                     unit        DE in Euro  NL in Euro
                              Test log               GiB/month   0.050000        n.a.
                                                                     from
                                                               01.02.2099:
                                                                 0.060000
"""

LEFT_OUT = """
   Last revised: 18.11.2026
9.2.1         Machines
                              Name       vCPU   Operating   EU-DE        EU-NL
                                                System       Open         Open
                              m1.large   2      Linux       0.100000 0.100000
                                                                from        from
                                                          01.12.2026: 01.12.2026:
                                                            0.090000 0.090000
9.2.2         Reserved only
                              Name                   EU-DE        EU-NL          EU-DE         EU-NL
                                                      Open         Open         reserved      reserved
                              Test node one          0.300000      n.a.         100.00          n.a.
                                                                                  from
                                                                               01.12.2026:
                                                                                  90.00
9.2.3         Tiers
                              Name            TIER               EU-DE        EU-NL
                                                                  Open         Open
                              Test domain     0 to 730           0.200000      n.a.
                                                                     from
                                                               01.12.2026:
                                                                 0.100000
9.2.4         No old price, a page break and two numbers for one date
                              Name                   EU-DE        EU-NL
                                                      Open         Open
                              Test new               n. a.         n.a.
                                                         from
                                                   01.12.2026:
                                                     1.10
                              Test broken            0.400000      n.a.

   Last revised: 18.11.2026
                                                         from
                                                   01.12.2026:
                                                     0.300000
                              Test double            0.500000      n.a.
                                                         from
                                                   01.12.2026:
                                                     0.300000 0.200000
""".replace("TIER", "Tier")                         # the head as it stands in the text

# service description of 2026-11-18, section 6.5.7.1 (public)
NAT = """
   Last revised: 18.11.2026
6.5.7.1        Public NAT Gateway
                        Name                   EU-DE        EU-NL
                                                Open         Open
                                              Elastic in   Elastic in
                                              Euro/hour    Euro/hour
           NAT Gateway extra small            0.000000 0.000000
           NAT Gateway small                   0.137280 0.137280
                                                   from        from
                                             01.12.2026: 01.12.2026:
                                               0.116688    0.116688
           NAT Gateway medium                 0.503360 0.503360
                                                   from        from
                                             01.12.2026: 01.12.2026:
                                               0.172000 0.172000
"""


def rec(rid: str, name: str, payg: str, **kw) -> dict:
    return record(rid, service="tgw", flavor=rid.lower(), name=name, os="Standard", payg=payg, r12="0.000000",
                  r24="0.000000", **kw)


def tgw_records() -> list[dict]:
    return default_records() + [
        rec("TGW_BIG", "Test GATEWAY  big", "9.200000"), rec("TGW_SLOW", "Test gateway slow for lab", "0.120000"),
        rec("TGW_TINY", "Test gateway tiny", "0.010000"), rec("TGW_BIG_NL", "Test gateway big", "8.100000", region="eu-nl")]


def of(raw: dict) -> price.Record:
    return price.Record.from_raw(raw)


@pytest.fixture
def mirror(tmp_path, monkeypatch):
    base = tmp_path / "mirrors"
    sd = base / "service-description" / "2026-11-18"
    sd.mkdir(parents=True)
    (sd.parent / "CURRENT").write_text("2026-11-18\n", encoding="utf-8")
    (sd / "service-description.txt").write_text(INVENTED, encoding="utf-8")
    monkeypatch.setenv("AWB_MIRRORS", str(base))
    return sd / "service-description.txt"


@pytest.fixture
def api(monkeypatch):
    monkeypatch.setattr(jobs.time, "sleep", lambda s: None)
    with FakePriceAPI(tgw_records()) as f:
        monkeypatch.setenv("AWB_PRICE_API", f.url)
        yield f


# --------------------------------------------------------------------------- the text


def test_the_announced_rows_are_read_with_name_day_regions_and_section():
    c = pricecontract.of_text(INVENTED)
    D = Decimal
    assert c.revision == "2026-11-18"
    assert [(r.name, r.date, r.prices, r.section) for r in c.rows] == [
        ("Test gateway big", PASSED, {"eu-de": (D("9.20"), D("0.600000")), "eu-nl": (D("8.10"), D("0.500000"))},
         "9.1.1 Test gateway"),
        ("Test gateway slow for lab", COMING, {"eu-de": (D("0.120000"), D("0.150000"))}, "9.1.1 Test gateway"),
        ("Test log", COMING, {"eu-de": (D("0.050000"), D("0.060000"))}, "9.1.2 Test log")]


def test_the_public_nat_rows_are_read_as_they_stand():
    c = pricecontract.of_text(NAT)
    assert [(r.name, str(r.date), {k: [str(v) for v in p] for k, p in r.prices.items()}) for r in c.rows] == [
        ("NAT Gateway small", "2026-12-01", {"eu-de": ["0.137280", "0.116688"], "eu-nl": ["0.137280", "0.116688"]}),
        ("NAT Gateway medium", "2026-12-01", {"eu-de": ["0.503360", "0.172000"], "eu-nl": ["0.503360", "0.172000"]})]


def test_a_row_that_is_not_certain_is_left_out():
    c = pricecontract.of_text(LEFT_OUT)
    assert c.read and c.rows == []


def test_a_record_matches_by_its_name_and_the_old_value_of_its_region_only():
    c = pricecontract.of_text(INVENTED)
    hit = c.match(of(rec("A", "TEST gateway  big", "9.200000")))
    assert (hit.new, hit.date, hit.passed(TODAY)) == (Decimal("0.600000"), PASSED, True)
    assert c.match(of(rec("B", "Test gateway big", "8.100000", region="eu-nl"))).new == Decimal("0.500000")
    for raw in (rec("C", "Test gateway big", "0.600000"),                       # the API has the new price
                rec("D", "Test gateway big", "8.100000"),                       # the value of the other region
                rec("E", "Test gateway big two", "9.200000"),
                rec("F", "Test gateway big", "9.200000", region="eu-ch2"),
                rec("G", "Test gateway tiny", "0.010000")):
        assert c.match(of(raw)) is None, raw["_idGroup"]
    twice = pricecontract.Contract("2026-11-18", c.rows + [pricecontract.Announced(
        "Test gateway big", COMING, {"eu-de": (Decimal("9.20"), Decimal("7.00"))}, "9.9 Other")])
    assert twice.match(of(rec("A", "Test gateway big", "9.200000"))) is None    # two answers are none


# --------------------------------------------------------------------------- awb price find


def test_find_names_the_announced_price_under_the_table_and_in_json(api, mirror, capsys):  # noqa: F811
    assert cli.main(["price", "find", "tgw"]) == 0
    out = capsys.readouterr().out
    assert ("Test GATEWAY  big: the service description of 2026-11-18 gives 0.600000 from 2026-12-01, the API still has "
            "9.200000: take 0.600000") in out
    assert ("Test gateway slow for lab: 0.120000 until 2099-02-01, then 0.150000 (service description 2026-11-18)") in out
    assert "gateway tiny:" not in out and "not read" not in out
    assert cli.main(["price", "find", "tgw", "--json"]) == 0
    data = json.loads(capsys.readouterr().out)
    found = {r["id"]: r.get("contract") for r in data["records"]}
    assert data["service_description"] == "2026-11-18" and found["TGW_TINY"] is None
    assert found["TGW_BIG"] == {"old": "9.200000", "new": "0.600000", "from": "2026-12-01", "in_force": True,
                                "take": "0.600000", "revision": "2026-11-18", "section": "9.1.1 Test gateway"}
    assert found["TGW_SLOW"]["in_force"] is False and found["TGW_SLOW"]["take"] == "0.120000"


@pytest.mark.parametrize("state", ["missing", "no text", "bytes"])
def test_without_a_readable_text_there_is_one_quiet_line(api, mirror, capsys, state):  # noqa: F811
    if state == "missing":
        mirror.unlink()
    else:
        mirror.write_bytes(b"nothing of a contract" if state == "no text" else b"\xff\xfe\x00")
    assert cli.main(["price", "find", "tgw"]) == 0
    out = capsys.readouterr().out
    assert out.count("service description not read") == 1 and "take" not in out
    assert cli.main(["price", "find", "tgw", "--json"]) == 0
    data = json.loads(capsys.readouterr().out)
    assert data["service_description"] is None and not any("contract" in r for r in data["records"])


# --------------------------------------------------------------------------- awb price check


def one(unit_price: str, total: str, rid: str = "TGW_BIG", today=TODAY, term: str = "PAYG") -> price.RowResult:
    f = price.Fetch(jobs.Listing.of([of(r) for r in tgw_records()]), "test", "2026-12-24 12:00 UTC")
    row = {"id": rid, "term": term, "unit_price": unit_price, "quantity": "2", "hours": "730", "total": total,
           "source": "price API", "date": "2026-12-24", "line": 2}
    return price.check_row(row, lambda region: f, today=today, announced=pricecontract.of_text(INVENTED))


def test_check_takes_the_announced_price_from_its_day_on():
    old = one("9.20", "13432.00")
    assert old.verdict == "differs"
    assert ("unit price: sheet 9.20 is the outdated value of the API; the service description of 2026-11-18 gives "
            "0.600000 from 2026-12-01") in old.problems
    new = one("0.60", "876.00")
    assert (new.verdict, new.problems, new.total) == ("ok", [], Decimal("876.00"))
    assert any("the API still has 9.200000" in n for n in new.notes)
    other = one("0.70", "1022.00")
    assert other.verdict == "differs" and "the API still has 9.200000" in other.problems[0]
    assert one("0.60", "876.01").verdict == "differs"                  # the total is checked against the new price


def test_check_notes_a_coming_price_and_keeps_the_present_one():
    now = one("0.12", "175.20", rid="TGW_SLOW")
    assert now.verdict == "ok"
    assert any("0.120000 until 2099-02-01, then 0.150000" in n for n in now.notes)
    early = one("9.20", "13432.00", today=datetime.date(2026, 11, 30))
    assert early.verdict == "ok" and any("until 2026-12-01" in n for n in early.notes)


def test_the_check_command_reads_the_contract(api, mirror, tmp_path, capsys):  # noqa: F811
    sheet = tmp_path / "sheet.csv"
    sheet.write_text("id,unit_price,quantity,hours,total,source,date\nTGW_BIG,9.20,1,730,6716.00,x,2026-12-24\n",
                     encoding="utf-8")
    assert cli.main(["price", "check", str(sheet), "--max-age", "99999"]) == 1
    assert "is the outdated value of the API" in capsys.readouterr().out
    mirror.unlink()
    assert cli.main(["price", "check", str(sheet), "--max-age", "99999"]) == 0
    assert capsys.readouterr().out.count("service description not read") == 1


# --------------------------------------------------------------------------- awb pricebook and awb migrate estimate


def test_pricebook_keeps_the_api_rate_and_says_it_is_outdated(folder, api, mirror, capsys):  # noqa: F811
    spec = spec_file(folder, "title: Sizing\nregion: eu-de\n\n[gateway]\nservice: nat\napi: tgw\nid: TGW_BIG\n"
                             "quantity: 1\n\n[slow]\nservice: nat\napi: tgw\nid: TGW_SLOW\nquantity: 1\n")
    assert run(["build", spec, "--no-record"]) == 0
    out = capsys.readouterr().out
    want = ("priced with the outdated API value 9.200000: the service description of 2026-11-18 gives 0.600000 from "
            "2026-12-01")
    assert "note      gateway: " + want in out
    assert "note      slow: 0.120000 until 2099-02-01, then 0.150000" in out
    assert sheet_cells(folder / "est.xlsx", values=True)["I5"] == 9.2
    assert want in sheet_cells(folder / "est.xlsx", "Sources").values()
    mirror.unlink()
    assert run(["build", spec, "--no-record"]) == 0
    out = capsys.readouterr().out
    assert out.count("service description not read") == 1 and "outdated" not in out


def test_the_migration_estimate_notes_an_announced_price_on_its_row(mig):  # noqa: F811
    _mapped(mig)
    big = next(r for r in RECORDS if r.flavor == "c7n.xlarge.4" and "linux" in r.os.lower())
    announced = pricecontract.Contract("2026-11-18", [pricecontract.Announced(
        big.name, PASSED, {"eu-de": (big.price("PAYG"), Decimal("0.150000"))}, "9.9 Machines")])
    plain = migrate.estimate(mig, lambda region: FakeFetch(RECORDS), "PAYG")
    res = migrate.estimate(mig, lambda region: FakeFetch(RECORDS), "PAYG", announced=announced)
    line = by_row(res["rows"])["R-1"]
    assert line["note"].startswith("priced with the outdated API value 0.200000") and "0.150000" in line["note"]
    assert res["total"] == plain["total"] and plain["notes"] == []            # the rate is not changed in silence
    assert "R-1: " + line["note"] in res["notes"]
    text = (mig / "migration" / "estimate-PAYG.tsv").read_text(encoding="utf-8")
    assert text.splitlines()[1].endswith("\tnote") and line["note"] in text
