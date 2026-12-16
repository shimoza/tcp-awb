"""Ask 2026-12-16-tcp-bytg-2: a fact from a customer's tenant may name a software version of four dotted parts when a
version word stands before it in its line (Veeam source-version 13.0.2.29); an address in prose stays refused, also
in the same statement as a version."""
from __future__ import annotations

import pytest

from awb import kb
from tests import fixtures

LIVE = "live read on %s tenant, tcp-q7m4, 2026-12-16" % fixtures.CUSTOMER_CODE


@pytest.mark.parametrize("statement", [
    "A backup made with Veeam source-version 13.0.2.29 restores with the Linux extract utility of version 13.0.1.4.",
    "The agent at version 10.0.1.4 needs a reboot after its update.",
    "The build 13.0.2.29 of the backup server writes a .vbk the extract utility reads.",
])
def test_a_version_number_with_its_version_word_passes(statement):
    assert kb.customer_id_problems(statement, LIVE) == []


@pytest.mark.parametrize("statement", [
    "The helper answers on 10.12.4.29 and drops idle flows after 60 seconds.",
    "Veeam version 13.0.2.29 runs on the server at 10.12.4.7.",
    "Veeam Backup 13.0.2.29 restores slower.",
])
def test_an_address_or_a_bare_dotted_quad_stays_refused(statement):
    got = kb.customer_id_problems(statement, LIVE)
    assert got and "an IPv4 address" in got[0]


def test_an_address_before_a_full_stop_is_refused_and_a_longer_dotted_number_is_none():
    assert kb.customer_id_problems("The helper answers on 10.12.4.7.", LIVE)
    assert kb.customer_id_problems("The package 1.2.3.4.5 installs in eu-de.", LIVE) == []
