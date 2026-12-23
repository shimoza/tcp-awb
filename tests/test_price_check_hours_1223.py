"""`awb price check` (bug hunt of 2026-12-23), against invented records (tests/tcp_fake.py).

1. A pay-as-you-go row with hours on a record whose unit is no hourly one (GB/month) was multiplied by the hours
   and read "ok" when the total of the sheet held the same mistake: 0.12 x 2000 x 720 h. `awb pricebook` refuses the
   same line. The check now says it and counts the month once.
2. A row whose service and flavor are there and whose OS unit is none of the record's read "the flavor is listed
   under sn=ecs, so give that service": the service the row already has."""
from __future__ import annotations

from decimal import Decimal

from tests.test_price import check, row


def test_hours_on_a_monthly_rate_are_a_problem_and_the_month_is_counted_once():
    res = check(row(id="TEST_EVS_SSD", unit_price="0.12", quantity="2000", hours="720", total="172800.00"))
    assert res.verdict == "differs"
    assert any(p.startswith("hours apply to an hourly rate; the unit of this record is GB/month") for p in res.problems)
    assert res.total == Decimal("240.00")
    assert any(p.startswith("total: sheet 172800.00, recomputed 240.00") for p in res.problems)


def test_the_same_row_without_hours_is_right():
    res = check(row(id="TEST_EVS_SSD", unit_price="0.12", quantity="2000", hours="", total="240.00"))
    assert res.verdict == "ok" and res.total == Decimal("240.00") and not res.problems


def test_an_hourly_rate_still_takes_its_hours():
    res = check(row())
    assert res.verdict == "ok" and res.total == Decimal("122.40")


def test_an_os_unit_the_flavor_does_not_have_names_the_units_it_has():
    res = check(row(id="", service="ecs", flavor="s3.large.2", os="Oracle Linux"))
    assert res.verdict == "missing"
    assert res.problems == ["no record of the flavor has an OS unit like Oracle Linux (it has: Open Linux, Windows); "
                            "give one of them or the id"]


def test_a_flavor_under_another_service_still_names_that_service():
    res = check(row(id="", service="dcs", flavor="evs.ssd", os=""))
    assert res.verdict == "missing" and "the flavor is listed under sn=evs" in res.problems[0]
