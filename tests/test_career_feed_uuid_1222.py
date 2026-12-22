"""`awb career feed`: the exit check refuses the id of a resource in its UUID form. The feed of 2026-12-18 let the
id of a backup through in two lines; the commit gate caught it afterwards. Every id here is invented."""
from __future__ import annotations

import pytest

from awb import career, ledger

UUID = "-".join(("0a1b2c3d", "4e5f", "4a6b", "8c7d", "0123456789ab"))   # in parts: the gate reads this file too


@pytest.mark.parametrize("text", [
    "restored the backup %s in the lab" % UUID,
    "restored the backup %s in the lab" % UUID.upper(),
    "GET /v3/backups/%s/restore answered 202" % UUID,
    "vault_%s was kept" % UUID,
    "the id=%s." % UUID,
])
def test_the_exit_check_stops_the_file_on_a_uuid_and_never_shows_it(home, text):
    with pytest.raises(career.FeedStopped) as err:
        career.exit_check([("record ev-001", "claim", text)], ledger.register_path(home))
    msg = str(err.value)
    assert "resource-id" in msg and "record ev-001, field claim" in msg
    assert UUID not in msg and UUID.upper() not in msg and UUID[:8] not in msg


@pytest.mark.parametrize("text", [
    "the plan of 2026-12-18 to 2026-12-24 with 4 steps",
    "a 12-month term and 1.340,15 EUR",
    "the range 0a1b2c3d-4e5f is no id",
    "eu-de-01 and eu-de-02",
])
def test_a_date_a_range_and_a_zone_still_pass(home, text):
    assert not career._UUID_RE.search(text)
    career.exit_check([("record ev-001", "claim", text)], ledger.register_path(home))


def test_the_text_of_a_record_carries_an_id_as_a_word():
    said = career.internal_words("restored the backup %s and the server %s" % (UUID, UUID.upper()))
    assert said == "restored the backup an id and the server an id"
    assert "resource-id" not in career.internal_classes(said)
    assert career.internal_classes("the backup %s" % UUID) == ["resource-id"]
