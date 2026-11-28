"""C-20 and C-42: a second feed of the same day keeps the day's change list, `--since` never changes a count, the
cv-line keeps "key" as a noun."""
from __future__ import annotations

from awb import career, ledger
from tests.test_career_feed import FIRST, SECOND, changes, planted, run_feed  # noqa: F401


def test_a_second_feed_of_the_same_day_keeps_the_changes(planted):
    run_feed(planted, FIRST)
    ledger.add("proof", "Built a second proof for the lab", tags=["ecs"], day="2026-12-08", p=planted)
    first = run_feed(planted, SECOND).path.read_text(encoding="utf-8")
    assert "- new:" in changes(first)
    again = run_feed(planted, SECOND).path.read_text(encoding="utf-8")
    assert changes(again) == changes(first) and "- no change" not in changes(again)
    assert "Last feed: %s." % FIRST.isoformat() in again


def test_since_never_shows_a_count_change(planted):
    run_feed(planted, FIRST)
    ledger.add("proof", "Built one more step for the lab", project="tcp-a2bc", day="2026-12-08", p=planted)
    text = run_feed(planted, SECOND, since="2026-12-01").path.read_text(encoding="utf-8")
    assert "ledger entries from 1 to 2" in changes(text)
    later = run_feed(planted, date_after(SECOND)).path.read_text(encoding="utf-8")
    assert "ledger entries from" not in changes(later)


def date_after(day):
    from datetime import timedelta
    return day + timedelta(days=7)


def test_the_cv_line_keeps_key_as_a_noun():
    r = career.Record(key="k", claim="Built the key service and rotated the access key", status="done",
                      period="2026-11-03", numbers=[], evidence="", measured="2026-11-03", weekly=False, note="",
                      verify="ask", scope="tool", sector="not recorded", role="built", targets=[],
                      changed_on="2026-11-03")
    assert "the key service and rotated the access key" in r.cv_line()
