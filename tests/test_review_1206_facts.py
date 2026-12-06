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


# --------------------------------------------------------------------------- F3


def _confirmed(e, days):
    factstats.record([factstats.Check(e.id, (TODAY - datetime.timedelta(days=d)).isoformat(), "confirmed", "live")
                      for d in days])


def test_f3_a_negative_confirmed_three_times_stays_in_the_queue(home):
    """A negative keeps its timer because no docs change would bring it back (kb.untimed). The leave rule took it out
    of the queue after three confirmations all the same, and then nothing checked it again."""
    from awb import factqueue

    long_ago = (TODAY - datetime.timedelta(days=800)).isoformat()
    negative = add("A VPC peering connection does not route to a third VPC", checked=long_ago,
                   tried=["route to a third VPC over two peerings, eu-de: no path",
                          "a static route to the far CIDR in the middle VPC: the packet is dropped"])
    positive = add("A subnet keeps its gateway address after creation", grade="docs", checked=long_ago)
    assert negative.timed and positive.timed
    _confirmed(negative, (30, 20, 10))
    _confirmed(positive, (30, 20, 10))
    assert not factstats.can_leave(negative) and factstats.can_leave(positive)
    entries = kb.load(home)
    picked = recheck.pick("all", today=TODAY)
    assert [e.id for e in picked.left] == [positive.id]
    assert picked.kinds[negative.id] == "timer"
    history = factstats.by_id(factstats.load())
    assert factqueue.counts(entries, TODAY, history) == {"timer": 1, "left": 1}
    wasted = {w["id"]: w["left_queue"] for w in factstats.wasted(entries, factstats.load())}
    assert wasted == {negative.id: False, positive.id: True}


# --------------------------------------------------------------------------- F5


def test_f5_three_confirmations_of_one_day_count_as_one(home):
    """`awb kb log-check ID --outcome confirmed` three times within a minute gave a streak of three and the fact left
    the queue."""
    long_ago = (TODAY - datetime.timedelta(days=800)).isoformat()
    looped = add("A subnet keeps its gateway address after creation", grade="docs", checked=long_ago)
    steady = add("A VPC keeps its CIDR after creation", grade="docs", checked=long_ago)
    _confirmed(looped, (0, 0, 0))
    _confirmed(steady, (20, 10, 0))
    history = factstats.by_id(factstats.load())
    assert factstats.streak(history[looped.id]) == 1 and factstats.streak(history[steady.id]) == 3
    picked = recheck.pick("all", today=TODAY)
    assert [e.id for e in picked.left] == [steady.id] and picked.kinds[looped.id] == "timer"
    # an amended check in between still ends the row, and a day counts once on either side of a not run
    factstats.record([factstats.Check(steady.id, TODAY.isoformat(), "amended", "live"),
                      factstats.Check(steady.id, TODAY.isoformat(), "confirmed", "live"),
                      factstats.Check(steady.id, TODAY.isoformat(), "not run", "live", "stock"),
                      factstats.Check(steady.id, TODAY.isoformat(), "confirmed", "live")])
    assert factstats.streak(factstats.by_id(factstats.load())[steady.id]) == 1


# --------------------------------------------------------------------------- F4


def test_f4_a_named_pipe_or_a_link_in_place_of_a_line_file_is_read_as_empty_and_never_waited_on(home):
    """<shared>/recheck is group writable for the work user. A named pipe in place of history.tsv made the plain open
    of the owner's status timer wait for a writer that never comes."""
    import os
    import signal

    from awb import factqueue

    fact = add("A VPC keeps its CIDR after creation")
    factstats.record([factstats.Check(fact.id, TODAY.isoformat(), "confirmed", "live")])
    recheck.request([(fact.id, TODAY, "release note %s Virtual Private Cloud" % TODAY)])
    assert len(factstats.load()) == 1 and len(factqueue.requests()) == 1
    paths = (factstats.history_path(), factqueue.requested_path(), factqueue.refuted_path())
    real = paths[0].read_bytes()

    def late(*_):
        raise AssertionError("the read waited on a named pipe")

    signal.signal(signal.SIGALRM, late)
    signal.alarm(20)
    try:
        for path in paths:
            path.unlink(missing_ok=True)
            os.mkfifo(path)
        assert factstats.load() == [] and factqueue.requests() == [] and factqueue.refuted() == {}
        elsewhere = home.shared / "recheck" / "elsewhere.tsv"
        elsewhere.write_bytes(real)
        for path in paths:
            path.unlink()
            path.symlink_to(elsewhere)
        assert factstats.load() == [] and factqueue.requests() == [] and factqueue.refuted() == {}
    finally:
        signal.alarm(0)
        signal.signal(signal.SIGALRM, signal.SIG_DFL)
    paths[0].unlink()
    paths[0].write_bytes(real)
    assert len(factstats.load()) == 1


def test_f4_a_free_reason_of_a_hand_written_line_does_not_blank_the_facts_section(home):
    """A "not run" line with a free reason became a key of not_run; a key that is no plain word made facts_ok refuse
    the whole field, and the Facts section of the owner console said "not read yet" for good."""
    from awb import status_shape

    fact = add("A VPC keeps its CIDR after creation")
    factstats.record([factstats.Check(fact.id, TODAY.isoformat(), "confirmed", "live")])
    with open(factstats.history_path(), "a", encoding="utf-8") as fh:
        fh.write("%s\t%s\tnot run\tlive\tA Reason, With Capitals; and <signs>\t\n" % (fact.id, TODAY))
        fh.write("%s\t%s\tnot run\tlive\tthe flavor is sold out in eu-de-02\t\n" % (fact.id, TODAY))
    checks = factstats.load()
    assert [c.why for c in checks if c.outcome == "not run"][0].startswith("A Reason")
    view = factstats.view(kb.load(home), checks, TODAY, queue={})
    assert view["not_run"] == {"other": 1, "stock": 1}
    assert status_shape.facts_ok(json.loads(json.dumps(view)))


# --------------------------------------------------------------------------- F2


def _catalog():
    from awb import offered

    return offered.Catalog("12.2026", [
        offered.Service("1", "Virtual Private Cloud", "network", "offered", ["VPC"]),
        offered.Service("2", "Distributed Message Service", "application", "offered", ["DMS"])], [])


def _page(folder, repo, path, title, first):
    target = folder / repo / path
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(":original_name: x.html\n\n.. _x:\n\n%s\n%s\n\n%s\n\nA later paragraph about route tables.\n"
                      % (title, "=" * len(title), first), encoding="utf-8")


def test_f2_a_changed_page_of_a_service_repository_requests_the_live_facts_of_its_topic(home, tmp_path):
    """A live fact cites its lab run and no page, so of the 1068 facts without a timer one could be reached by a
    docs change. Now the changed page of the repository of a service requests the live facts that name the service
    and share its topic."""
    peering = add("A VPC peering connection routes between two VPCs of one region")
    flowlog = add("A VPC flow log is written to a log group of LTS")
    docs = add("The API reference lists a peering connection of a VPC by its id", grade="docs",
               checked=TODAY.isoformat())
    other = add("A DMS Kafka instance keeps a peering connection to its network", tags=["dms"])
    cited = add("A VPC route table takes up to 200 routes")
    folder = tmp_path / "docs"
    page = "umn/source/vpc_peering_connection/creating_a_peering_connection.rst"
    _page(folder, "virtual-private-cloud", page, "Creating a VPC Peering Connection",
          "A peering connection routes traffic between two VPCs.")
    entries = kb.load(home)
    assert not peering.timed and not peering.block
    changed = {"virtual-private-cloud": [page, "umn/source/_static/images/a.png"], "docsportal": ["doc/x.rst"],
               "elastic-cloud-server": []}
    rows, unknown, unread = refresh.docs_service_requests(entries, changed, _catalog(), TODAY, folder,
                                                          skip={cited.id})
    assert rows == [(peering.id, TODAY, "docs mirror virtual-private-cloud/%s" % page)]
    assert unknown == ["docsportal"] and unread == 0
    assert {flowlog.id, docs.id, other.id, cited.id}.isdisjoint({r[0] for r in rows})
    # the request brings the fact into the queue and onto the worklist like any docs mirror request
    assert refresh.docs_requests(entries, changed, {"virtual-private-cloud"}, TODAY) == []     # before: nothing
    recheck.request([(i, TODAY - datetime.timedelta(days=0), why) for i, _, why in rows])
    work = {w["id"]: w for w in refresh.worklist(entries, TODAY, refresh.work_reasons(entries, home, TODAY))}
    assert work[peering.id]["reason"].startswith("docs mirror virtual-private-cloud/")


def test_f2_a_repository_that_could_not_be_compared_requests_every_live_fact_of_its_service(home):
    vpc = add("A VPC keeps its CIDR after creation")
    dms = add("A DMS Kafka instance has three brokers at least", tags=["dms"])
    rows, unknown, _ = refresh.docs_service_requests(kb.load(home), {"distributed-message-service-rocketmq": None},
                                                     _catalog(), TODAY)
    assert rows == [(dms.id, TODAY, "docs mirror distributed-message-service-rocketmq (every page)")] and not unknown
    assert vpc.id not in {r[0] for r in rows}
    assert [s.name for s in refresh.repo_services("identity-access-management-5", _catalog())] == []
    assert [s.name for s in refresh.repo_services("virtual-private-cloud", _catalog())] == ["Virtual Private Cloud"]


def test_f2_the_facts_no_source_can_bring_back_are_counted_for_the_facts_section(home):
    """A fact without a timer that names no service of the catalogue is reached by no release note and no docs
    page. It gets no timer; the Facts section counts it as "no source that can change"."""
    from awb import factqueue, status_shape

    named = add("A VPC keeps its CIDR after creation")
    orphan = add("A token of the platform is valid for 24 hours", tags=["api"])
    mirrored = add("A token of the platform carries the roles of its user", tags=["api"],
                   source="live API call, eu-de; docs mirror: identity/api-ref/token.rst")
    timed = add("A token of the platform is not accepted after its user is deleted", tags=["api"],
                tried=["a call with the token after the delete: 401", "a second region with the same token: 401"])
    entries = kb.load(home)
    assert [e.id for e in factqueue.no_source(entries, _catalog())] == [orphan.id]
    assert not orphan.timed and timed.timed and named.id != mirrored.id
    view = factstats.view(entries, [], TODAY, queue={})
    assert view["no_source"] == len(factqueue.no_source(entries))
    assert status_shape.facts_ok(json.loads(json.dumps(view)))
    old = {k: v for k, v in json.loads(json.dumps(view)).items() if k != "no_source"}
    assert status_shape.facts_ok(old) and not status_shape.facts_ok(dict(old, no_source="many"))
    assert any(line.startswith("no source that can change: %d fact(s)" % view["no_source"])
               for line in factstats.stats_lines(view))
