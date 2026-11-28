"""Finding F5 of the review of 2026-11-26, the session side: WinLab is an exit (a lab laptop has the public
internet), so the text of `awb winlab run` and `start`, the VM name, the WINPATH of a put and a text file of a put
get the exit check before anything is opened (awb/winlabexit.py, the check of `awb lab obs link`: a registered
name, a secret, a private key, a token; an id is free). A binary file and a file over 8 MiB pass unread, a get is
never checked. The refusal names the class, never the text. The broker side is tests/test_winlab_exit_broker.py.

The fake lab machine and the project are those of tests/test_wl_session.py; every name is one of tests/fixtures.py."""
from __future__ import annotations

import hashlib

import pytest

from awb import cli, gate, winlabexit, winlabsession
from tests import fixtures
from tests.test_hooks import CODE, project  # noqa: F401 - the fixture
from tests.test_wl_session import KEY_ID, KEY_SECRET, MACHINE, WINDIR, WORD, lab, logs  # noqa: F401 - the fixture

NAME = fixtures.CUSTOMER_FORMS[0]


@pytest.fixture
def opened(lab, monkeypatch):  # noqa: F811
    """The lab of the session tests, with every opening of the transport counted in `lab.opened`."""
    lab.opened = []
    monkeypatch.setattr(winlabsession, "connect", lambda machine: lab.opened.append(machine["name"]) or lab)
    return lab


def _silent(text: str) -> None:
    fixtures.assert_no_fixture_name(text, "the refusal")
    for value in (WORD, KEY_ID, KEY_SECRET):
        assert value not in text


def test_f5_put_of_a_text_file_with_a_registered_name_is_refused_before_the_transport_opens(opened, capsys):
    """The F5 path as written: a file of winlab-out/ with a registered name does not leave. Replaces
    test_wl_put_passes_the_file_through_the_name_check_and_the_secret_check (B-080: such a file arrived whole)."""
    lab = opened
    (lab.root / "winlab-out" / "named.txt").write_text("the hosts of %s\n" % NAME, encoding="utf-8")
    (lab.root / "winlab-out" / "keyed.ps1").write_text("password = %s\n" % WORD, encoding="utf-8")
    assert cli.main(["winlab", "put", "winlab-out/named.txt", WINDIR + "named.txt"]) == 1
    err = capsys.readouterr().err
    assert "the exit check found name in the file: nothing was sent" in err
    assert cli.main(["winlab", "put", "winlab-out/keyed.ps1", WINDIR + "keyed.ps1"]) == 1
    err += capsys.readouterr().err
    assert "the exit check found secret in the file: nothing was sent" in err
    assert lab.opened == [] and lab.chunks == [] and lab.files == {} and lab.sent == []
    text = logs(lab.root)
    assert "the exit check found name in the file" in text
    _silent(err + text)


def test_f5_run_and_start_text_with_a_registered_name_is_refused(opened, capsys):
    """Replaces test_wl_a_command_with_a_registered_name_is_refused (B-080: the command, the job, the VM name and
    the path went out as they were). A get of a path with a name still passes."""
    lab = opened
    command = "Get-ADUser -Filter \"Company -eq '%s'\"" % NAME
    assert cli.main(["winlab", "run", MACHINE, "--", command]) == 1
    err = capsys.readouterr().err
    assert "the exit check found name in the command: nothing was sent" in err
    with pytest.raises(winlabexit.ExitRefused, match="found name in the command"):
        winlabsession.start(MACHINE, command)
    with pytest.raises(winlabexit.ExitRefused, match="found name in the command"):
        winlabsession.run(MACHINE, "Get-VM", vm=fixtures.CUSTOMER_FORMS[1])
    (lab.root / "winlab-out" / "plain.txt").write_text("lab row\n", encoding="utf-8")
    with pytest.raises(winlabexit.ExitRefused, match="found name in the command"):
        winlabsession.put("winlab-out/plain.txt", WINDIR + fixtures.CUSTOMER_FORMS[1] + ".txt")
    assert lab.opened == [] and lab.sent == [] and lab.jobs == {} and lab.chunks == []
    text = logs(lab.root)
    assert text.count("refused: the exit check found name in the command") == 4
    _silent(err + text)
    winpath = WINDIR + fixtures.CUSTOMER_FORMS[1] + ".txt"
    lab.files[winpath.lower()] = bytearray(b"result\n")
    assert cli.main(["winlab", "get", winpath, "out.txt"]) == 0
    assert (lab.root / "out.txt").read_bytes() == b"result\n"


@pytest.mark.parametrize("command", [
    "password = %s" % WORD,
    "$env:AK=\"%s\"\n$env:SK=\"%s\"" % (KEY_ID, KEY_SECRET),
])
def test_f5_run_text_with_a_secret_is_refused(opened, capsys, command):
    """Replaces test_wl_a_command_carrying_a_secret_is_refused (B-080: it was sent as it is). The check is the
    gate's: what the gate calls a secret (an assignment, a key pair) is refused, no more."""
    lab = opened
    assert cli.main(["winlab", "run", MACHINE, "--", command]) == 1
    err = capsys.readouterr().err
    assert "the exit check found secret in the command: nothing was sent" in err
    assert lab.opened == [] and lab.sent == []
    _silent(err + logs(lab.root))


def test_f5_an_id_an_ip_and_a_uuid_pass_in_a_command_and_in_a_file(opened, capsys):
    lab = opened
    # an invented UUID and an invented 32 digit id, built here so the source carries no id
    uuid = "%08x-%04x-%04x-%04x-%012x" % (0xabc0001, 0xabc2, 0x4bc3, 0x9bc4, 0xabc0005)
    body = "server %s at 10.20.30.40, tenant %032x\n" % (uuid, 0xabc0006)
    command = "Write-Output '%s'" % body.strip()
    assert cli.main(["winlab", "run", MACHINE, "--", command]) == 0, capsys.readouterr().err
    assert body.strip() in lab.sent[-1]
    (lab.root / "winlab-out" / "ids.txt").write_text(body, encoding="utf-8")
    assert cli.main(["winlab", "put", "winlab-out/ids.txt", WINDIR + "ids.txt"]) == 0, capsys.readouterr().err
    assert bytes(lab.files[(WINDIR + "ids.txt").lower()]) == body.encode()


def test_f5_a_file_over_the_text_limit_and_a_binary_pass_unread(opened, capsys, monkeypatch):
    """A put of a binary or of a file over 8 MiB is not read: no scan sees its bytes and it arrives whole."""
    lab = opened
    seen = []
    real = winlabexit.found
    monkeypatch.setattr(winlabexit, "found", lambda data, register: seen.append(bytes(data)) or real(data, register))
    row = ("lab row for %s\n" % NAME).encode()
    large = row * (gate.TEXT_LIMIT // len(row) + 1)
    binary = b"VBK-STORAGE\x00\x01" + b"\x00" * 500 + row + b"\x00" * 64
    assert gate.TEXT_LIMIT < len(large) < gate.TEXT_LIMIT + 2 * len(row)
    for name, data in (("large.log", large), ("backup.vbk", binary)):
        (lab.root / "winlab-out" / name).write_bytes(data)
        assert cli.main(["winlab", "put", "winlab-out/" + name, WINDIR + name]) == 0, capsys.readouterr().err
        assert hashlib.sha256(bytes(lab.files[(WINDIR + name).lower()])).hexdigest() == hashlib.sha256(data).hexdigest()
    assert seen and not [data for data in seen if NAME.encode() in data]


def test_f5_a_get_of_a_file_with_a_registered_name_and_a_key_passes(opened, capsys):
    """Replaces test_with_the_checks_off_a_text_file_with_a_key_passes_get_and_put for the half that stays (the
    get; his word of 2026-11-25) and turns its other half: the same file is refused by a put, a command with the
    key by the exit check."""
    lab = opened
    body = ("ak = %s\nsk = %s\nfor %s\n" % (KEY_ID, KEY_SECRET, NAME)).encode()
    lab.files[(WINDIR + "keys.txt").lower()] = bytearray(body)
    assert cli.main(["winlab", "get", WINDIR + "keys.txt", "keys.txt"]) == 0, capsys.readouterr().err
    assert (lab.root / "keys.txt").read_bytes() == body
    (lab.root / "winlab-out" / "keys.txt").write_bytes(body)
    with pytest.raises(winlabexit.ExitRefused, match="found name, secret in the file"):
        winlabsession.put("winlab-out/keys.txt", WINDIR + "put-keys.txt")
    with pytest.raises(winlabexit.ExitRefused, match="found secret in the command"):
        winlabsession.exit_guard("echo %s" % ("sk = %s" % KEY_SECRET))
    assert (WINDIR + "put-keys.txt").lower() not in lab.files and [c for c in lab.chunks if c[0] != "get"] == []


def test_f5_a_register_that_cannot_be_read_refuses(opened, capsys, home):
    """Without the name check nothing goes out: a register that is no file refuses a command and a put."""
    lab = opened
    home.register.unlink()
    home.register.mkdir()
    (lab.root / "winlab-out" / "plain.txt").write_text("lab row\n", encoding="utf-8")
    assert cli.main(["winlab", "run", MACHINE, "--", "Get-VM"]) == 1
    assert "the exit check cannot run: nothing was sent" in capsys.readouterr().err
    assert cli.main(["winlab", "put", "winlab-out/plain.txt", WINDIR + "plain.txt"]) == 1
    assert "the exit check cannot run: nothing was sent" in capsys.readouterr().err
    assert lab.opened == [] and lab.sent == [] and lab.chunks == []
