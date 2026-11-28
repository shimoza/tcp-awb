"""The console part of the exit check of WinLab (F5; the owner's rule of 2026-11-28: what he sees shows in the web
console). The lab broker records what went out and what its exit check refused; the owner reads it with the op
`sent` (awb.winlab.sent), `awb owner status` prints one line per machine and project, the owner's timer writes it
into the status file as `winlab_sent`, GET /api/owner/state hands it on and owner.html shows the two tables "Lab
sends" and "Refused by the exit check". Numbers, machine names, project codes, class words and times only.

The broker on a real socket is the one of tests/test_wl_broker.py; every name is one of tests/fixtures.py."""
from __future__ import annotations

import copy

import pytest

from awb import ownerwait, status_shape, winlab
from awb.tcp.web import contract
from tests import fixtures
from tests.test_wl_broker import MACHINE, PROJECT, call, lab, served  # noqa: F401 - the fixtures

SENT = copy.deepcopy(contract.OWNER_WINLAB_SENT)
NAMED = ("the hosts of %s\n" % fixtures.CUSTOMER_FORMS[0]).encode()


@pytest.fixture
def sending(served, tmp_path):  # noqa: F811
    """The served broker with the fixture register, a file for what went out and an open window; one command, one
    put and one refused put went through it."""
    lab = served
    lab.paths.vault.mkdir(parents=True, exist_ok=True)
    (lab.paths.vault / "register.tsv").write_text("\n".join(fixtures.register_lines()) + "\n", encoding="utf-8")
    lab.broker.sent = tmp_path / "sent.log"
    winlab.open_(MACHINE, 60, PROJECT, path=lab.registry, now=lab.clock[0])
    assert call(lab, text="Get-VM")[0]["ok"] is True
    plain = b"plain row\n" * 10
    assert call(lab, "put_chunk", path="C:\\lab\\a.txt", offset=0, length=len(plain), payload=lambda: plain)[0]["ok"]
    assert not call(lab, "put_chunk", path="C:\\lab\\b.txt", offset=0, length=len(NAMED),
                    payload=lambda: NAMED)[0]["ok"]
    return lab


def test_the_owner_reads_what_went_out_over_the_socket(sending):
    lab = sending
    answer = winlab.sent(lab.registry, str(lab.broker.socket_path))
    (row,), (no,) = answer["rows"], answer["refused"]
    assert (row["machine"], row["project"], row["commands"], row["puts"], row["bytes"], row["refused"]) == (
        MACHINE, PROJECT, 1, 1, 100, 1)
    assert (no["op"], no["classes"], no["what"]) == ("put_chunk", "name", "file")
    fixtures.assert_no_fixture_name(str(answer), "the answer of sent")
    # another registry than the broker's own, a broker that is not there: nothing, no error
    assert winlab.sent(lab.registry.with_name("other.json"), str(lab.broker.socket_path)) is None
    assert winlab.sent(lab.registry, str(lab.broker.socket_path) + ".none") is None


def test_owner_status_prints_one_line_per_machine_and_project(sending):
    lab = sending
    items = ownerwait.winlab_sent_items(sent=winlab.sent(lab.registry, str(lab.broker.socket_path)))
    assert [(it.label, it.text, it.where) for it in items] == [(
        MACHINE, "sent for %s in 7 days: 1 command, 1 put, 100 B, 1 refused by the exit check" % PROJECT, "")]
    (line,) = ownerwait.winlab_sent_items(sent=SENT)
    assert line.text == ("sent for tcp-q7m4 in 7 days: 57 commands, 3 puts, 41.0 MB (40.0 MB not read), "
                         "1 refused by the exit check")
    assert ownerwait.winlab_sent_items(sent={"rows": [], "refused": []}) == []
    assert "%s: %s" % (MACHINE, items[0].text) in ownerwait.render(items, 0)


def test_the_status_field_takes_the_fixed_shape_only():
    status_shape.validate_winlab_sent({})                                   # an older status file
    status_shape.validate_winlab_sent({"winlab_sent": SENT})
    for change in (lambda d: d["rows"][0].update(machine="C:\\lab\\a.txt"),
                   lambda d: d["rows"][0].update(text="Get-VM"),
                   lambda d: d["rows"][0].update(bytes="many"),
                   lambda d: d["refused"][0].update(classes=fixtures.CUSTOMER_FORMS[0]),
                   lambda d: d["refused"][0].update(what="the text"),
                   lambda d: d.update(readable="yes"),
                   lambda d: d.pop("refused")):
        bad = copy.deepcopy(SENT)
        change(bad)
        with pytest.raises(status_shape.StatusError, match="winlab_sent"):
            status_shape.validate_winlab_sent({"winlab_sent": bad})
