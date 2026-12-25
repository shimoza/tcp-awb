"""Frictions of the projects found open on 2026-12-25: a certification claim could not pass the text check at all (it
asked for a source and refused the source in the same text), a host kept out of the repository on purpose and a tenant
without a dashboard token stayed on the owner's list for good. The knowledge base and the hosts are invented."""
from __future__ import annotations

import datetime
import json

from awb import config, kb, ownerwait, writing
from tests.test_doc_hosts_add import HOST, extra  # noqa: F401

SAYS = "The platform is certified for ISO 27001."


def certified(statement: str, **kw):
    args = dict(scope="tcp", tags=["security"], grade="docs", cls="stable", source="certificate page, read today")
    args.update(kw)
    return kb.add(statement, **args)


def claims(text: str) -> list[tuple[bool, str]]:
    return [(t.blocking, t.hint) for t in writing.check_text(text)[0] if t.cls == "certification"]


def test_a_certification_a_fact_names_is_reported_with_its_id_and_no_longer_blocks():
    assert [b for b, _ in claims(SAYS)] == [True]
    e = certified("TCP is listed as certified for ISO/IEC 27001 and 27017")
    (blocks, hint), = claims(SAYS)
    assert not blocks and e.id in hint
    assert [b for b, _ in claims("The platform is certified for TISAX.")] == [True]


def test_a_retired_fact_or_one_that_is_no_certificate_does_not_clear_the_claim():
    e = certified("TCP is listed as certified for ISO/IEC 27001 and 27017")
    kb.retire(e.id, "withdrawn")
    assert [b for b, _ in claims(SAYS)] == [True]
    certified("The user guide of a service has a page on ISO 27001 controls")
    assert [b for b, _ in claims(SAYS)] == [True]


def test_a_host_marked_host_only_is_not_asked_for_the_repository(extra):  # noqa: F811
    extra.write_text("%s  # 2026-12-21 vendor guide\n" % HOST, encoding="utf-8")
    assert len(ownerwait.doc_host_lines()) == 1
    extra.write_text("%s  # 2026-12-21 host-only, names the programs of one customer\n" % HOST, encoding="utf-8")
    assert ownerwait.doc_host_lines() == []


def test_a_failed_pull_nobody_repeats_leaves_the_list(tmp_path, monkeypatch):
    now = datetime.datetime(2026, 12, 25, 12, tzinfo=datetime.timezone.utc)
    folder = tmp_path / "tenants" / "test-20001"
    folder.mkdir(parents=True)

    class P:
        shared = tmp_path

    def rows(written: str) -> int:
        (folder / "pull-state.json").write_text(json.dumps(
            {"state": "failed", "word": "pull", "since": "2026-12-18T18:07:53Z", "written": written}))
        return len(ownerwait.billed_items(P, now=now))

    assert rows("2026-12-25T11:20:00Z") == 1
    assert rows("2026-12-22T13:41:57Z") == 0
