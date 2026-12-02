"""Owner's word 2026-12-02 (WAF Classic, tcp-xjg4): a fact that names a service the service description marks only
"no longer bookable" stays in the dataset with a note that it holds for existing installations; a service no longer
available or on the hand-kept list keeps the fact out as before."""
from __future__ import annotations

from awb import offered
from awb.tcp import dataset

DAY = "2026-12-02"


def _catalog() -> offered.Catalog:
    return offered.Catalog("2026-11-18", [
        offered.Service("3.9.3", "Web Application Firewall (Classic Mode)", "Security", "offered",
                        ["WAF Classic"], "2026-06-01", "bookable"),
        offered.Service("3.9.4", "Web Application Firewall (Cloud Mode)", "Security", "offered", ["WAF Cloud"]),
        offered.Service("3.2.9", "Volume Backup Service", "Storage", "offered", ["VBS"], "2026-03-01", "available"),
    ], [["Bare Metal Server", "BMS"]])


def _fact(i: str, text: str) -> dict:
    return {"id": i, "statement": text, "negative": False}


def test_a_fact_on_a_service_no_longer_bookable_stays_with_the_note():
    kept, flagged = dataset.facts_check([_fact("KB-AAAA", "WAF Classic at TLS v1.2 offers only AES-GCM.")],
                                        _catalog(), DAY)
    assert flagged == []
    assert kept[0]["statement"] == ("WAF Classic at TLS v1.2 offers only AES-GCM. (Existing installations only: the "
                                    "service description marks Web Application Firewall (Classic Mode) as no longer "
                                    "bookable for new orders from 01.06.2026.)")


def test_a_service_no_longer_available_or_on_the_hand_list_still_keeps_the_fact_out():
    facts = [_fact("KB-BBBB", "VBS takes a backup of one disk."),
             _fact("KB-CCCC", "Bare Metal Server (BMS) is offered in eu-de."),
             _fact("KB-DDDD", "WAF Classic and VBS work together.")]
    kept, flagged = dataset.facts_check(facts, _catalog(), DAY)
    assert kept == [] and [f[0] for f in flagged] == ["KB-BBBB", "KB-CCCC", "KB-DDDD"]


def test_before_the_date_nothing_changes():
    fact = _fact("KB-EEEE", "WAF Classic at TLS v1.2 offers only AES-GCM.")
    kept, flagged = dataset.facts_check([fact], _catalog(), "2026-05-31")
    assert flagged == [] and kept == [fact]
