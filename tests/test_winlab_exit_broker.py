"""Finding F5 of the review of 2026-11-26, the broker side: the exit check of WinLab lives in the lab broker
(awb/tcp/winbroker.py), the real boundary, because a session holds its key token and can speak to the socket with a
client of its own. A request sent straight to `Broker.handle` is checked like one of `awb winlab`: the text of a run
and every text chunk of a put (a registered name, a secret, a private key, a token; an id is free). A put whose
first chunk is opaque and a put over 8 MiB pass unread, a get is never checked. The journal records what went out:
the length and the SHA-256, never a text or a path (option B of the design).

The fake ssh, the registry and the projects are those of tests/test_wl_broker.py; every name is one of
tests/fixtures.py."""
from __future__ import annotations

import hashlib

import pytest

from awb import gate, projects, winlab, winlabexit, winlabsession
from tests import fixtures
from tests.test_wl_broker import MACHINE, PROJECT, call, lab, open_window, refused, served  # noqa: F401 - fixtures
from tests.test_wl_session import KEY_ID, KEY_SECRET

NAME = fixtures.CUSTOMER_FORMS[0]
PATH = "C:\\lab\\notes.txt" + winlabexit.PART
IDS = ("server %08x-%04x-%04x-%04x-%012x at 10.20.30.40, tenant %032x\n"
       % (0xabc0001, 0xabc2, 0x4bc3, 0x9bc4, 0xabc0005, 0xabc0006)).encode()
"""An invented UUID and an invented 32 digit id, built here so the source carries no id."""


@pytest.fixture
def exit_lab(lab):  # noqa: F811
    """The broker of the broker tests with the fixture register in its vault and an open window."""
    lab.paths.vault.mkdir(parents=True, exist_ok=True)
    (lab.paths.vault / "register.tsv").write_text("\n".join(fixtures.register_lines()) + "\n", encoding="utf-8")
    open_window(lab)
    return lab


def put(lab, data: bytes, offset: int = 0, path: str = PATH, **fields):
    return call(lab, "put_chunk", path=path, offset=offset, length=len(data), payload=lambda: data, **fields)


def _silent(lab, *more: str) -> None:
    text = "\n".join(lab.lines + list(more))
    fixtures.assert_no_fixture_name(text, "the journal")
    assert KEY_SECRET not in text and "notes.txt" not in text and "C:\\" not in text


def test_f5_broker_refuses_a_put_with_a_registered_name_sent_straight_to_it(exit_lab):
    """The same request as the session's, without awb/winlabsession.py: refused, nothing reaches the machine."""
    lab = exit_lab
    line = refused(put(lab, ("the hosts of %s\n" % NAME).encode()))
    assert line == "the exit check found name in the file: nothing was sent"
    line = refused(put(lab, ("ak = %s\nsk = %s\n" % (KEY_ID, KEY_SECRET)).encode()))
    assert line == "the exit check found secret in the file: nothing was sent"
    assert lab.sent == [] and lab.files == {} and [c[0] for c in lab.calls if c[0] != "ssh-keyscan"] == []
    _silent(lab, line)


def test_f5_broker_refuses_run_text_with_a_registered_name_or_a_secret(exit_lab):
    lab = exit_lab
    line = refused(call(lab, text="Get-ADUser -Filter \"Company -eq '%s'\"" % NAME))
    assert line == "the exit check found name in the command: nothing was sent"
    line = refused(call(lab, text="$env:AK=\"%s\"\n$env:SK=\"%s\"" % (KEY_ID, KEY_SECRET)))
    assert line == "the exit check found secret in the command: nothing was sent"
    # a job start carries the command in base64: the scan reads what the block decodes to
    line = refused(call(lab, text=winlabsession.job_start_script("wl-20261105-100500-a1b2", "echo '%s'" % NAME)))
    assert line == "the exit check found name in the command: nothing was sent"
    assert lab.sent == []
    _silent(lab, line)


def test_f5_broker_finds_a_name_split_over_two_chunks_and_deletes_the_part(exit_lab):
    lab = exit_lab
    whole = ("row one\nthe hosts of %s\n" % NAME).encode()
    cut = whole.index(NAME.encode()) + 3
    assert put(lab, whole[:cut])[0] == {"ok": True, "size": cut}
    assert refused(put(lab, whole[cut:], offset=cut)) == "the exit check found name in the file: nothing was sent"
    assert bytes(lab.files[PATH.lower()]) == whole[:cut]            # the second chunk never went
    assert lab.sent[-1].startswith("Remove-Item -LiteralPath '%s' -Force" % PATH)
    # the put starts again from nothing: the state of the refused one is gone
    assert not lab.broker.exit.known((PROJECT, MACHINE, PATH.lower()))
    _silent(lab)


def test_f5_broker_passes_ids_and_journals_the_size_and_the_hash(exit_lab):
    """Option B: the journal shows what went out. A run line carries the length and the SHA-256 of the text, a put
    line those of the chunk and how it was read, the digest stat that ends a put those of the whole file; never a
    path or a text."""
    lab = exit_lab
    text = "Write-Output '%s'" % IDS.decode().strip()
    assert call(lab, text=text)[0]["ok"] is True
    assert lab.lines[-2].endswith("op=run machine=%s project=%s out chars=%d sha256=%s" % (
        MACHINE, PROJECT, len(text), hashlib.sha256(text.encode()).hexdigest()))
    assert lab.lines[-1].endswith("op=run machine=%s project=%s ok" % (MACHINE, PROJECT))
    assert put(lab, IDS[:40])[0]["ok"] is True
    assert lab.lines[-2].endswith("op=put_chunk machine=%s project=%s out offset=0 bytes=40 sha256=%s exit=checked" % (
        MACHINE, PROJECT, hashlib.sha256(IDS[:40]).hexdigest()))
    assert put(lab, IDS[40:], offset=40)[0]["size"] == len(IDS)
    assert call(lab, "stat", path=PATH, digest=True)[0]["stat"]["size"] == len(IDS)
    assert lab.lines[-2].endswith("op=stat machine=%s project=%s out put-size=%d put-sha256=%s" % (
        MACHINE, PROJECT, len(IDS), hashlib.sha256(IDS).hexdigest()))
    assert bytes(lab.files[PATH.lower()]) == IDS
    # a refused call is recorded too: what was tried, then the refusal
    refused(call(lab, text="echo '%s'" % NAME))
    assert " out chars=" in lab.lines[-2] and lab.lines[-1].endswith("refused: the exit check found name in the "
                                                                      "command: nothing was sent")
    _silent(lab)


def test_f5_broker_passes_a_binary_and_a_put_over_the_text_limit_unread(exit_lab, monkeypatch):
    lab = exit_lab
    seen = []
    real = winlabexit.found
    monkeypatch.setattr(winlabexit, "found", lambda data, register: seen.append(bytes(data)) or real(data, register))
    row = ("lab row for %s\n" % NAME).encode()
    binary = b"VBK-STORAGE\x00\x01" + b"\x00" * 500 + row
    assert put(lab, binary, path="C:\\lab\\backup.vbk.awb-part")[0]["ok"] is True
    assert lab.lines[-2].endswith("exit=opaque")
    # the later chunk of an opaque put is text alone, and still not read
    assert put(lab, row, offset=len(binary), path="C:\\lab\\backup.vbk.awb-part")[0]["ok"] is True
    assert lab.lines[-2].endswith("exit=opaque")
    assert put(lab, row, path="C:\\lab\\large.log.awb-part", total=gate.TEXT_LIMIT + 1)[0]["ok"] is True
    assert lab.lines[-2].endswith("bytes=%d sha256=%s exit=large" % (len(row), hashlib.sha256(row).hexdigest()))
    assert put(lab, row, offset=gate.TEXT_LIMIT, path="C:\\lab\\tail.log.awb-part")[0]["kind"] == "offset"
    assert lab.lines[-2].endswith("exit=large")
    assert seen and not [data for data in seen if NAME.encode() in data]
    # a chunk that would end after the size its call declared is refused
    assert "ends after the size of its put" in refused(put(lab, row, path="C:\\lab\\short.log.awb-part", total=3))


def test_f5_broker_serves_a_get_of_a_file_with_a_registered_name(exit_lab):
    lab = exit_lab
    body = ("ak = %s\nsk = %s\nfor %s\n" % (KEY_ID, KEY_SECRET, NAME)).encode()
    lab.files["c:\\lab\\keys.txt"] = bytearray(body)
    answer, data = call(lab, "get_chunk", path="C:\\lab\\keys.txt", offset=0, size=len(body))
    assert answer == {"ok": True, "length": len(body)} and data == body
    assert not [line for line in lab.lines if " out " in line]


def test_f5_broker_refuses_when_the_register_cannot_be_read(exit_lab):
    lab = exit_lab
    register = lab.paths.vault / "register.tsv"
    register.unlink()
    register.mkdir()
    assert refused(call(lab)) == "the exit check cannot run: nothing was sent"
    assert refused(put(lab, IDS)) == "the exit check cannot run: nothing was sent"
    assert lab.sent == [] and lab.files == {}


def test_f5_the_session_reads_the_broker_refusal_and_sends_the_size_of_its_put(served, monkeypatch):
    """Over the real socket: the client hands the line of the exit check on as it is (it names a class and nothing
    else) and a put declares the size of its file, so the broker does not read one over 8 MiB."""
    lab = served
    lab.paths.vault.mkdir(parents=True, exist_ok=True)
    (lab.paths.vault / "register.tsv").write_text("\n".join(fixtures.register_lines()) + "\n", encoding="utf-8")
    winlab.open_(MACHINE, 60, PROJECT, path=lab.registry, now=lab.clock[0])
    root = lab.paths.projects_root / PROJECT
    transport = winlabsession._CheckedTransport(
        winlabsession.BrokerTransport(MACHINE, PROJECT, projects.read_key_token(root)))
    with pytest.raises(winlabexit.ExitRefused, match="^the exit check found name in the command: nothing was sent$"):
        transport.run("echo '%s'" % NAME)
    with pytest.raises(winlabexit.ExitRefused, match="^the exit check found name in the file: nothing was sent$"):
        transport.put_chunk(PATH, 0, ("for %s\n" % NAME).encode())
    assert lab.sent == []
    source = root / "big.log"
    source.write_bytes(b"x" * 100)
    monkeypatch.setattr(winlabsession, "CHUNK", 64)
    winlabsession._send(transport, source, PATH, 0, 100)
    assert bytes(lab.files[PATH.lower()]) == b"x" * 100
    big = winlabsession.BrokerTransport(MACHINE, PROJECT, projects.read_key_token(root))
    big.put_total(gate.TEXT_LIMIT + 1)
    assert big.put_chunk("C:\\lab\\large.log.awb-part", 0, ("for %s\n" % NAME).encode()) > 0
    assert [line for line in lab.lines if line.endswith("exit=large")]


def test_f5_the_broker_unit_restarts_when_the_exit_check_changes():
    """The broker imports awb/winlabexit.py at the top and the session does too: a change of the check restarts
    awb-winlab with the deploy, and the deploy map has no gap."""
    from awb import deploy
    from awb.tcp import winbroker
    from tests.test_deploy import REPO, problems, restarted

    tree = deploy.DirTree(REPO)
    assert "awb-winlab.service" in restarted(tree, ["awb/winlabexit.py"])
    assert problems(tree) == []
    assert winbroker.winlabexit is winlabexit and winlabsession.winlabexit is winlabexit
