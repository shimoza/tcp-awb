"""The facts findings of the attacker review of 2026-12-06 (presentations/review-2026-12-06/FINDINGS.md). F1: a fact
with an open request or an unsettled check reaches the worklist of the weekly re-check whatever its expiry. Every
entry here is invented."""
from __future__ import annotations

import datetime
import json

from awb import factstats, kb
from awb.tcp import recheck, refresh

TODAY = datetime.date.today()
OLD = (TODAY - datetime.timedelta(days=30)).isoformat()


def add(statement, **kw):
    args = dict(scope="tcp", tags=["vpc"], grade="live", cls="stable", source="live API call, eu-de", checked=OLD)
    args.update(kw)
    return kb.add(statement, **args)


# --------------------------------------------------------------------------- F1


def test_f1_a_fact_without_a_timer_and_without_a_block_reaches_the_worklist_by_its_reason(home):
    """Since 2026-12-05 a live fact has no time expiry. The recheck run takes only entries with a check block and the
    worklist took only expired ones, so a disputed fact without a block was on no list at all."""
    quiet = add("A VPC peering connection routes between two VPCs of one region")
    disputed = add("A VPC route table takes up to 200 routes")
    noted = add("A VPC flow log is written to a log group of LTS")
    amended = add("A VPC endpoint reaches OBS without a public address")
    assert not any(e.timed for e in (quiet, disputed, noted, amended)) and not disputed.block
    assert refresh.worklist(kb.load(home), TODAY) == []                 # before: nothing, whatever the reasons
    recheck.dispute(disputed.id, "live read on a test tenant, %s" % TODAY)
    recheck.request([(noted.id, TODAY, "release note %s Virtual Private Cloud" % TODAY)])
    factstats.record([factstats.Check(amended.id, TODAY.isoformat(), "amended", "live")])
    entries = kb.load(home)
    reasons = refresh.work_reasons(entries, home, TODAY)
    work = {w["id"]: w for w in refresh.worklist(entries, TODAY, reasons)}
    assert set(work) == {disputed.id, noted.id, amended.id}
    assert work[disputed.id]["reason"].startswith("dispute ") and work[disputed.id]["tier"] == "no block"
    assert work[noted.id]["reason"].startswith("release note ")
    assert work[amended.id]["reason"].startswith("amended at its check")
    assert work[disputed.id]["expires"] == kb.NEVER

    part = refresh.part_knowledge(home, home.shared / "refresh" / "f1", today=TODAY)
    lines = [json.loads(x) for x in (home.shared / "refresh" / "f1" / "worklist.jsonl").read_text().splitlines()]
    assert {w["id"] for w in lines} == {disputed.id, noted.id, amended.id}
    assert part.overdue == 3                                             # no block: nobody else takes them
    assert "0 of 4 active entries expired" in part.lines[0]
    assert any(line.startswith("3 more on the worklist with a request or an unsettled check") for line in part.lines)


def test_f1_an_expired_entry_is_listed_as_before_and_a_timer_or_never_live_reason_adds_nothing(home):
    expired = add("ECS flavor s3.large.2 is offered in eu-de", cls="availability",
                  checked=(TODAY - datetime.timedelta(days=400)).isoformat())
    docs = add("The API reference lists a marker for the VPC list", grade="docs", checked=TODAY.isoformat())
    entries = kb.load(home)
    work = refresh.worklist(entries, TODAY, refresh.work_reasons(entries, home, TODAY))
    assert [w["id"] for w in work] == [expired.id] and "reason" not in work[0]
    assert docs.id not in {w["id"] for w in work}                         # never live alone is no work for the agents
