"""Findings L8, F6 and F7 of section P3 of the attacker review of 2026-12-06. DLI is never called: every answer is
planted. Every entry and id here is invented."""
from __future__ import annotations

import datetime
import json

from awb import factqueue, factstats, kb, kbimport
from awb.tcp import labadmin, recheck

TODAY = datetime.date.today()
P = "0" * 32
U1 = "0000001a-0000-4000-8000-00000000001a"


# --------------------------------------------------------------------------- L8


def test_l8_a_dli_create_that_answers_is_success_false_is_not_recorded():
    """DLI answers a failed create with 200 and the queue name of the request: recorded, the end of the run would
    delete a queue of that name that somebody else made."""
    failed = {"is_success": False, "message": "the queue was not created", "queue_name": "lr_queue"}
    assert labadmin.creates("POST", "dli", "/v1.0/%s/queues" % P, {}, 200, failed, "eu-de") == []
    # the same verdict on another DLI create that names what it made
    conn = {"is_success": False, "message": "failed", "connection_id": U1}
    assert labadmin.creates("POST", "dli", "/v2.0/%s/datasource/enhanced-connections" % P, {}, 200, conn,
                            "eu-de") == []
    # a create DLI calls a success is still recorded and deleted by its name
    made = labadmin.creates("POST", "dli", "/v1.0/%s/queues" % P, {}, 200,
                            {"is_success": True, "queue_name": "lr_queue"}, "eu-de")
    assert [(m["label"], m["name"]) for m in made] == [("dli queues", "lr_queue")]


# --------------------------------------------------------------------------- F6


def _reasons(e, today=TODAY):
    history = factstats.by_id(factstats.load()).get(e.id, [])
    return [k for k, _ in factqueue.queue_reasons(e, today, factqueue.requests(), history, {})]


def test_f6_a_request_of_the_day_of_the_check_is_taken_once(home):
    """A session rechecked the fact in the morning; a docs change found in the afternoon of the same day asks for a
    recheck. The request was never taken (`e.checked < day`). Once a check of that day answered it, it is not taken
    again a week later."""
    e = kb.add("A VPC route table takes up to 200 routes", scope="tcp", tags=["vpc"], grade="live", cls="stable",
               source="live API call, eu-de", checked=TODAY.isoformat())
    factstats.record([factstats.Check(e.id, TODAY.isoformat(), "confirmed", "live")])     # the morning check
    assert "request" not in _reasons(e)
    recheck.request([(e.id, TODAY, "docs mirror page changed")])
    assert "request" in _reasons(e)
    assert "request" in _reasons(e, TODAY + datetime.timedelta(days=7))

    # the recheck run of the same day answers it: its history line says so, and the request is closed for good
    factstats.record([factstats.Check(e.id, TODAY.isoformat(), "confirmed", "live", "recheck run read")])
    last = factstats.by_id(factstats.load())[e.id][-1]
    assert last.why.startswith(factstats.AFTER_REQUEST) and "recheck run read" in last.why
    assert "request" not in _reasons(e)
    assert "request" not in _reasons(e, TODAY + datetime.timedelta(days=7))


def test_f6_a_check_that_could_not_run_answers_no_request(home):
    e = kb.add("A VPC flow log is written to a log group of LTS", scope="tcp", tags=["vpc"], grade="live",
               cls="stable", source="live API call, eu-de", checked=TODAY.isoformat())
    recheck.request([(e.id, TODAY, "release note %s Virtual Private Cloud" % TODAY)])
    factstats.record([factstats.Check(e.id, TODAY.isoformat(), "not run", "live", "cap")])
    assert not factstats.by_id(factstats.load())[e.id][-1].why.startswith(factstats.AFTER_REQUEST)
    assert "request" in _reasons(e)


# --------------------------------------------------------------------------- F7


def _import(tmp_path, records):
    meta = {"dataset": "TCP Facts", "date": "2026-10-19", "count": len(records)}
    f = tmp_path / "facts.jsonl"
    f.write_text("".join(json.dumps(x, sort_keys=True) + "\n" for x in [meta] + records), encoding="utf-8")
    return kbimport.import_facts(kbimport.read_source(f), today=TODAY)


def _record(kb_id, statement, **kw):
    checked = (TODAY - datetime.timedelta(days=2)).isoformat()
    r = {"id": kb_id, "scope": "tcp", "statement": statement, "grade": "docs", "checked": checked, "class": "api",
         "expires": "none", "expired": False, "tags": ["ecs"], "source": "docs mirror, user guide",
         "negative": False, "tried": []}
    r.update(kw)
    return r


def test_f7_import_gives_expires_none_only_where_kb_add_would(home, tmp_path):
    """A record with `expires: none` was taken as it is, also for a docs fact or a negative; `awb kb verify` then
    named it. Import follows `kb.expiry`, the rule of `awb kb add`."""
    recs = [_record("KB-AAAA", "Flavor s3.large.2 is offered in region eu-de with two vCPUs."),
            _record("KB-BBBB", "Shared storage cannot be mounted on a bare metal server.", grade="live",
                    tried=["mounted the share on a bare metal host", "read the service limits page"], negative=True),
            _record("KB-CCCC", "A VPC peering connection routes between two VPCs of one region.", grade="live", tags=["vpc"],
                    **{"class": "stable"})]
    r = _import(tmp_path, recs)
    assert r["imported"] == 3, r
    docs, negative, live = kb.get("KB-AAAA"), kb.get("KB-BBBB"), kb.get("KB-CCCC")
    assert docs.expires == kb.expires_for(docs.checked, "api")
    assert negative.expires == kb.expires_for(negative.checked, "api")
    assert live.expires == kb.NEVER
    assert [why for _, why in kb.verify([docs.path, negative.path, live.path]) if "expires" in why] == []
