"""H1 of the review of 2026-12-06 (the owner's yes, narrow): a fact whose source names a customer carries no IPv4
address, no UUID and no 32-character id; the test tenants stay free and nothing else is checked (B-089)."""
from __future__ import annotations

import pytest

from awb import kb
from awb.tcp import labadmin
from tests import fixtures
from tests.test_kb import new

LIVE = "live read on %s tenant, tcp-q7m4, 2026-12-06" % fixtures.CUSTOMER_CODE
IP = "The ELB of the project answers on 10.12.4.7 and drops idle flows after 60 seconds."
UUID = "The subnet %s keeps its DHCP lease for 24 hours." % "-".join(("3f2b8c1e", "9d4a", "4e6b", "8c2f", "1a5b7d9e0c34"))
HEX = "The image %s boots with UEFI only in eu-de." % ("0a1b2c3d" * 4)


@pytest.mark.parametrize("statement,kind", [(IP, "an IPv4 address"), (UUID, "a UUID"), (HEX, "a 32-character id")])
def test_a_fact_from_a_customer_tenant_with_an_address_or_an_id_is_refused(home, statement, kind):
    with pytest.raises(kb.Refused) as got:
        new(statement, grade="live", source=LIVE, where=home)
    text = " ".join(got.value.reasons)
    assert "the statement carries %s and the source names a customer" % kind in text
    assert "10.12.4.7" not in text and "3f2b8c1e" not in text


@pytest.mark.parametrize("source", ["live read on a customer tenant, 2026-12-06", "live call on tcp-123456, 2026-12-06"])
def test_the_other_forms_of_a_customer_source_count(source):
    assert kb.customer_id_problems(IP, source)


def test_a_test_tenant_a_network_with_its_prefix_and_a_docs_source_stay_free(home):
    for alias in ("tcp-10491", "test-10503", "tcp-10497", "tcp-10498"):
        assert kb.customer_id_problems(IP, "live call on %s, project tcp-q7m4, 2026-12-06" % alias) == []
    assert kb.customer_id_problems("The default VPC range is 192.168.0.0/16 in eu-de.", LIVE) == []
    assert kb.customer_id_problems(IP, "docs mirror, user guide") == []
    assert new("ECS flavors of the s3 family boot from EVS in eu-de, checked on the customer tenant.", grade="live",
               source=LIVE, where=home).source == LIVE


def test_a_tried_text_an_amend_and_a_recheck_are_checked_too(home):
    tried = ("a GET of the port 10.12.4.7 in eu-de", "a console look in eu-de")
    assert kb.customer_id_problems("X is not offered in eu-de", LIVE, tried)[0].startswith("tried 1 carries")
    e = new("ELB drops idle TCP flows after 60 seconds in eu-de.", grade="live", source=LIVE, where=home)
    with pytest.raises(kb.Refused):
        kb.amend(e.id, IP, where=home)
    plain = new("NAT gateway SNAT rules take a whole subnet in eu-de.", grade="live",
                source="live call on tcp-10491, 2026-12-06", where=home)
    kb.amend(plain.id, "NAT gateway SNAT rules take a whole subnet, like 10.12.4.7 in eu-de.", where=home)
    with pytest.raises(kb.Refused):
        kb.recheck(plain.id, grade="live", source=LIVE, where=home)


def test_the_test_tenants_cover_the_lab_tenants():
    assert {a.split("-")[1] for a in labadmin.ALLOWED + labadmin.NO_GRANT} <= kb.TEST_TENANTS
