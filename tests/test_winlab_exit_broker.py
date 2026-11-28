"""Finding F5 of the review of 2026-11-26, the broker side: the exit check of WinLab lives in the lab broker
(awb/tcp/winbroker.py), the real boundary, because a session holds its key token and can speak to the socket with a
client of its own. A request sent straight to `Broker.handle` is checked like one of `awb winlab`: the text of a
run, the path of every op and the chunks of a put (a registered name, a secret, a private key, a token; an id is
free). The journal and a file of root record what went out: the length and the SHA-256, never a text or a path
(option B of the design). The owner's word of 2026-11-28, "журнал и проверка", made both live.

The tests named F1 to F5 are the findings of the attacker review of 2026-11-28 (a project session with its key
token): each sends what the review sent. The fake ssh, the registry and the projects are those of
tests/test_wl_broker.py; every name is one of tests/fixtures.py."""
from __future__ import annotations

import hashlib
import os
import stat
import threading
from pathlib import Path

import pytest

from awb import projects, winlab, winlabexit, winlabsession
from awb.tcp import winbroker
from tests import fixtures
from tests.test_wl_broker import MACHINE, OTHER, PROJECT, call, lab, open_window, refused, served  # noqa: F401
from tests.test_wl_session import KEY_ID, KEY_SECRET

NAME = fixtures.CUSTOMER_FORMS[0]
PATH = "C:\\lab\\notes.txt" + winlabexit.PART
IDS = ("server %08x-%04x-%04x-%04x-%012x at 10.20.30.40, tenant %032x\n"
       % (0xabc0001, 0xabc2, 0x4bc3, 0x9bc4, 0xabc0005, 0xabc0006)).encode()
"""An invented UUID and an invented 32 digit id, built here so the source carries no id."""
NAMED = ("the hosts of %s\n" % NAME).encode()
FOUND_IN_FILE = "the exit check found name in the file: nothing was sent"


def _register(lab) -> None:
    lab.paths.vault.mkdir(parents=True, exist_ok=True)
    (lab.paths.vault / "register.tsv").write_text("\n".join(fixtures.register_lines()) + "\n", encoding="utf-8")


@pytest.fixture
def exit_lab(lab, tmp_path):  # noqa: F811
    """The broker of the broker tests with the fixture register in its vault, a file for what went out and an open
    window."""
    _register(lab)
    lab.broker.sent = tmp_path / "state" / "sent.log"
    lab.broker.sent.parent.mkdir()
    open_window(lab)
    return lab


def put(lab, data: bytes, offset: int = 0, path: str = PATH, **fields):
    return call(lab, "put_chunk", path=path, offset=offset, length=len(data), payload=lambda: data, **fields)


def _kept(lab) -> str:
    return lab.broker.sent.read_text(encoding="utf-8") if lab.broker.sent.exists() else ""


def _silent(lab, *more: str) -> None:
    text = "\n".join(lab.lines + list(more)) + _kept(lab)
    fixtures.assert_no_fixture_name(text, "the journal")
    assert KEY_SECRET not in text and "notes.txt" not in text and "C:\\" not in text


def _nothing_went(lab) -> None:
    assert lab.sent == [] and lab.files == {} and [c[0] for c in lab.calls if c[0] != "ssh-keyscan"] == []


def test_f5_broker_refuses_a_put_with_a_registered_name_sent_straight_to_it(exit_lab):
    """The same request as the session's, without awb/winlabsession.py: refused, nothing reaches the machine."""
    lab = exit_lab
    assert refused(put(lab, NAMED)) == FOUND_IN_FILE
    line = refused(put(lab, ("ak = %s\nsk = %s\n" % (KEY_ID, KEY_SECRET)).encode()))
    assert line == "the exit check found secret in the file: nothing was sent"
    _nothing_went(lab)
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
    whole = b"row one\n" + NAMED
    cut = whole.index(NAME.encode()) + 3
    assert put(lab, whole[:cut])[0] == {"ok": True, "size": cut}
    assert refused(put(lab, whole[cut:], offset=cut)) == FOUND_IN_FILE
    assert bytes(lab.files[PATH.lower()]) == whole[:cut]            # the second chunk never went
    assert lab.sent[-1].startswith("Remove-Item -LiteralPath '%s' -Force" % PATH)
    assert not lab.broker.exit.known((PROJECT, MACHINE, PATH.lower()))
    _silent(lab)


def test_f5_broker_passes_ids_and_journals_the_size_and_the_hash(exit_lab):
    """Option B: the journal shows what went out. A run line carries the length and the SHA-256 of the text, a put
    line those of the chunk and how it was read, the digest stat that ends a put those of the whole file; never a
    path or a text. The same lines are in the file of root, mode 600."""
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
    kept = _kept(lab).splitlines()
    assert kept == [line for line in lab.lines if " out " in line] and len(kept) == 4
    assert stat.S_IMODE(os.stat(lab.broker.sent).st_mode) == 0o600
    _silent(lab)


def test_f5_broker_serves_a_get_of_a_file_with_a_registered_name(exit_lab):
    """The content of a get is not checked (the owner's word of 2026-11-25, kept on 2026-11-28)."""
    lab = exit_lab
    body = ("ak = %s\nsk = %s\nfor %s\n" % (KEY_ID, KEY_SECRET, NAME)).encode()
    lab.files["c:\\lab\\keys.txt"] = bytearray(body)
    answer, data = call(lab, "get_chunk", path="C:\\lab\\keys.txt", offset=0, size=len(body))
    assert answer == {"ok": True, "length": len(body)} and data == body
    assert not [line for line in lab.lines if " out " in line] and _kept(lab) == ""


def test_f5_broker_refuses_when_the_register_cannot_be_read(exit_lab):
    lab = exit_lab
    register = lab.paths.vault / "register.tsv"
    register.unlink()
    register.mkdir()
    assert refused(call(lab)) == "the exit check cannot run: nothing was sent"
    assert refused(put(lab, IDS)) == "the exit check cannot run: nothing was sent"
    assert refused(call(lab, "stat", path="C:\\lab\\a.txt")) == "the exit check cannot run: nothing was sent"
    _nothing_went(lab)


# --------------------------------------------------------------------------- the attacker review of 2026-11-28


@pytest.mark.parametrize("how", ["total", "png", "utf-16", "utf-16-le", "utf-16-be"])
def test_f1_a_put_is_judged_by_its_bytes_not_by_a_field_a_name_or_an_encoding(exit_lab, how):
    """F1.1, F1.2 and F1.4: a 33 byte text with a registered name passed the broker with `"total": 8388609` on the
    call, with a WINPATH that ends in .png and as UTF-16 with or without a byte order mark. Each is refused now and
    nothing reaches the machine."""
    lab = exit_lab
    fields = {"total": 8 * 1024 * 1024 + 1} if how == "total" else {}
    path = "C:\\lab\\picture.png" if how == "png" else PATH
    data = NAMED.decode().encode(how) if how.startswith("utf-16") else NAMED
    assert refused(put(lab, data, path=path, **fields)) == FOUND_IN_FILE
    _nothing_went(lab)
    assert lab.lines[-2].endswith("tried offset=0 bytes=%d" % len(data))


def test_f1_one_nul_byte_still_makes_a_put_opaque_and_the_journal_says_so(exit_lab):
    """F1.3 stays, as the module text says: a put whose first chunk carries a NUL byte is a binary by the gate's
    rule and is not read (a scan of every image would cost a minute per 8 MiB and refuse images by chance). The
    journal and the file of root record its size, its SHA-256 and `exit=opaque`."""
    lab = exit_lab
    data = b"\x00" + NAMED
    assert put(lab, data)[0]["ok"] is True
    want = "out offset=0 bytes=%d sha256=%s exit=opaque" % (len(data), hashlib.sha256(data).hexdigest())
    assert lab.lines[-2].endswith(want) and _kept(lab).rstrip("\n").endswith(want)


def test_f1_a_chunk_is_never_judged_alone(exit_lab):
    """F1.5: the name cut in two chunks, with 256 one byte puts to other paths in between, pushed the state of the
    put out and the second chunk was judged with no bytes before it. The state of a project now holds against its
    own flood (the oldest of that project goes), and a chunk whose put the broker does not know is refused: no
    byte of it is sent."""
    lab = exit_lab
    cut = NAMED.index(NAME.encode()) + 3
    assert put(lab, NAMED[:cut])[0]["ok"] is True
    for n in range(256):
        assert put(lab, b"x", path="C:\\lab\\flood-%d.txt" % n)[0]["ok"] is True
    answer = put(lab, NAMED[cut:], offset=cut)
    assert refused(answer) in (FOUND_IN_FILE, winlabexit.LOST_LINE)
    assert bytes(lab.files.get(PATH.lower(), b"")) in (NAMED[:cut], b"")
    # the state of another project is not touched by that flood
    winlab.close(MACHINE, now=lab.clock[0])
    open_window(lab, project=OTHER)
    other = "C:\\lab\\other.txt"
    assert put(lab, b"plain ", path=other, project=OTHER)[0]["ok"] is True
    assert lab.broker.exit.known((OTHER, MACHINE, other.lower()))
    for n in range(winlabexit.MAX_PUTS + 5):
        lab.broker.exit.keep((PROJECT, MACHINE, "c:\\lab\\more-%d.txt" % n), {"next": 1, "at": 0.0})
    assert lab.broker.exit.known((OTHER, MACHINE, other.lower()))
    assert len([k for k in lab.broker.exit.puts if k[0] == PROJECT]) == winlabexit.MAX_PUTS
    # a put the broker has no state of: the right offset starts again, a wrong one hears the size on the machine
    lab.broker.exit.drop((OTHER, MACHINE, other.lower()))
    sent = len(lab.files[other.lower()])
    assert refused(put(lab, NAMED, offset=sent, path=other, project=OTHER)) == winlabexit.LOST_LINE
    assert bytes(lab.files[other.lower()]) == b"plain "
    wrong = put(lab, NAMED, offset=2, path=other, project=OTHER)[0]
    assert wrong["kind"] == "offset" and wrong["size"] == sent and bytes(lab.files[other.lower()]) == b"plain "


def test_f1_only_what_lies_after_the_limit_passes_unread(exit_lab, monkeypatch):
    """LARGE comes from the real offset alone: the first bytes of a put up to the limit are scanned whatever the
    call says, a name in them is found also in a later chunk; the bytes after the limit are not read."""
    lab = exit_lab
    monkeypatch.setattr(winlabexit, "limit", lambda: 64)
    plain = b"plain row\n" * 4                                       # 40 bytes
    assert put(lab, plain, total=10 ** 9)[0]["ok"] is True and lab.lines[-2].endswith("exit=checked")
    assert refused(put(lab, NAMED, offset=40, total=10 ** 9)) == FOUND_IN_FILE
    assert put(lab, plain)[0]["ok"] is True
    assert put(lab, b"x" * 30, offset=40)[0]["ok"] is True and lab.lines[-2].endswith("exit=checked")
    assert put(lab, NAMED, offset=70)[0]["ok"] is True and lab.lines[-2].endswith("exit=large")
    # after the limit no state is needed: a resumed image goes on after a restart of the broker
    lab.broker.exit.drop((PROJECT, MACHINE, PATH.lower()))
    assert put(lab, b"tail", offset=70 + len(NAMED))[0]["ok"] is True and lab.lines[-2].endswith("exit=large")


def test_f2_the_path_of_a_stat_a_get_and_a_put_is_checked(exit_lab):
    """F2: `stat` of C:\\lab\\<registered name>.txt answered ok and the path went to the machine in the script. The
    path is text that goes out, whatever the op."""
    lab = exit_lab
    path = "C:\\lab\\%s.txt" % fixtures.CUSTOMER_FORMS[1]
    line = "the exit check found name in the path: nothing was sent"
    assert refused(call(lab, "stat", path=path)) == line
    assert refused(call(lab, "stat", path=path, digest=True)) == line
    assert refused(call(lab, "get_chunk", path=path, offset=0, size=10)) == line
    assert refused(put(lab, b"plain\n", path=path)) == line
    assert refused(put(lab, b"\x00binary", path=path)) == line
    _nothing_went(lab)
    fixtures.assert_no_fixture_name("\n".join(lab.lines) + _kept(lab), "the journal")
    # a path that passed is not scanned again for every chunk of a long get
    scans = []
    real = lab.broker.scans.inline
    lab.broker.scans.inline = lambda data, register: scans.append(data) or real(data, register)
    lab.files["c:\\lab\\image.bin"] = bytearray(b"0123456789")
    for offset in (0, 5):
        assert call(lab, "get_chunk", path="C:\\lab\\image.bin", offset=offset, size=5)[0]["ok"] is True
    assert scans == [b"C:\\lab\\image.bin"]


def test_f3_calls_without_a_project_write_no_line_each_and_the_out_lines_have_a_file(exit_lab, monkeypatch):
    """F3: every request, even one with an unknown op, wrote a journal line before the token was looked at, so a
    flood could make journald drop the `out` lines of a put. Such calls are counted now, one line a minute; the
    `out` lines and the refusals of the exit check are in a file only the broker writes; the unit sets no rate
    limit for its journal and keeps the file in a folder of root."""
    lab = exit_lab
    before = len(lab.lines)
    for n in range(500):
        lab.broker.handle({"op": "noise-%d" % n}, 1000)
        lab.broker.handle({"op": "run", "project": PROJECT, "token": "0" * 64, "machine": MACHINE, "text": "x"}, 1000)
    assert lab.lines[before:] == []
    assert put(lab, IDS)[0]["ok"] is True
    refused(call(lab, text="echo '%s'" % NAME))
    monkeypatch.setattr(winbroker, "UNBOUND_EVERY", 0.0)
    lab.broker.handle({"op": "noise"}, 1000)
    assert lab.lines[-1].endswith(" 1001 calls that named no project with its key token were refused")
    kept = _kept(lab).splitlines()
    assert len(kept) == 3 and " out offset=0 bytes=%d " % len(IDS) in kept[0] and " tried chars=" in kept[1]
    assert kept[2].endswith("refused: the exit check found name in the command: nothing was sent")
    # the file rolls over to one older generation and never follows a link
    monkeypatch.setattr(winbroker, "SENT_MAX", 1)
    assert call(lab)[0]["ok"] is True
    older = lab.broker.sent.with_name("sent.log.1")
    assert older.read_text(encoding="utf-8").splitlines()[:3] == kept and not lab.broker.sent.exists()
    target = lab.broker.sent.parent / "elsewhere"
    target.write_text("", encoding="utf-8")
    lab.broker.sent.symlink_to(target)
    assert call(lab)[0]["ok"] is True
    assert target.read_text(encoding="utf-8") == "" and "cannot be written" in "\n".join(lab.lines[-3:])
    unit = (Path(winbroker.__file__).resolve().parents[2] / "seal" / "awb-winlab.service").read_text(encoding="utf-8")
    for line in ("LogRateLimitIntervalSec=0", "StateDirectory=awb-winlab", "StateDirectoryMode=0700"):
        assert line in unit.splitlines()


def test_f4_a_large_scan_runs_outside_the_broker_and_holds_no_other_project(exit_lab):
    """F4: the scan ran in the threads of the one broker of all projects, about a minute for 8 MiB. More than
    INLINE bytes go to a worker process now, one at a time per project: while the scan of one project runs, a call
    of another is answered, and a second large chunk of the same project waits for the first."""
    lab = exit_lab
    winlab.add("lab-2", 2202, winbroker.fingerprint(lab.scan_key), True, today="2026-11-05")
    winlab.open_("lab-2", 60, OTHER, now=lab.clock[0])
    started, release, order = threading.Event(), threading.Event(), []

    def worker(data, register):
        order.append("start")
        started.set()
        assert release.wait(20)
        order.append("end")
        return []

    inline = []
    lab.broker.scans = winlabexit.Scans(inline=lambda data, register: inline.append(len(data)) or [], worker=worker)
    big = b"plain row\n" * (winlabexit.INLINE // 10 + 1)
    answers = []
    first = threading.Thread(target=lambda: answers.append(put(lab, big)[0]))
    first.start()
    assert started.wait(20)
    second = threading.Thread(target=lambda: answers.append(put(lab, big, path="C:\\lab\\two.txt")[0]))
    second.start()
    assert call(lab, project=OTHER, machine="lab-2", text="Get-VM")[0]["ok"] is True      # served meanwhile
    assert call(lab, "check")[0]["ok"] is True
    second.join(0.3)
    assert second.is_alive() and order == ["start"]             # the same project waits for its own scan
    release.set()
    first.join(20)
    second.join(20)
    assert [a["ok"] for a in answers] == [True, True] and order == ["start", "end", "start", "end"]
    assert inline and max(inline) <= winlabexit.INLINE


def test_f4_the_worker_process_finds_what_the_broker_would(exit_lab):
    """The real worker (no fake): a process of its own reads the register and gives the classes; a register it
    cannot read refuses."""
    lab = exit_lab
    register = lab.paths.vault / "register.tsv"
    assert winlabexit.found_in_process(NAMED + ("sk = %s\nak = %s\n" % (KEY_SECRET, KEY_ID)).encode(),
                                       register) == ["name", "secret"]
    assert winlabexit.found_in_process(IDS, register) == []
    register.unlink()
    register.mkdir()
    with pytest.raises(winlabexit.ExitRefused, match="cannot run"):
        winlabexit.found_in_process(IDS, register)


def test_f5_the_journal_holds_no_hash_of_a_refused_text(exit_lab):
    """F5: the note was set before the check, so the SHA-256 of a command with a name or a password was written and
    a short text could be confirmed by guessing. A refused call is recorded with its length alone."""
    lab = exit_lab
    text = "echo '%s'" % NAME
    refused(call(lab, text=text))
    assert lab.lines[-2].endswith("op=run machine=%s project=%s tried chars=%d" % (MACHINE, PROJECT, len(text)))
    refused(put(lab, NAMED))
    assert lab.lines[-2].endswith("op=put_chunk machine=%s project=%s tried offset=0 bytes=%d" % (
        MACHINE, PROJECT, len(NAMED)))
    everything = "\n".join(lab.lines) + _kept(lab)
    assert "sha256=" not in everything
    for value in (text.encode(), NAMED):
        assert hashlib.sha256(value).hexdigest() not in everything


def test_f5_the_owner_reads_what_went_out_and_no_session_does(exit_lab):
    """The op `sent` of the broker: the owner (the uid that owns the registry) gets the rows per machine and
    project and the last refusals of the exit check, for `awb owner status` and the console; any other uid is
    refused."""
    lab = exit_lab
    assert call(lab, text="Get-VM")[0]["ok"] is True
    assert put(lab, IDS)[0]["ok"] is True
    assert put(lab, b"\x00" * 100, path="C:\\lab\\image.bin")[0]["ok"] is True
    refused(put(lab, NAMED, path="C:\\lab\\named.txt"))
    ask = {"op": "sent", "registry": str(lab.registry)}
    answer, data = lab.broker.handle(ask, os.getuid())
    assert data == b"" and answer["ok"] is True
    (row,) = answer["rows"]
    assert {k: row[k] for k in ("machine", "project", "commands", "puts", "bytes", "unread", "refused")} == {
        "machine": MACHINE, "project": PROJECT, "commands": 1, "puts": 2, "bytes": len(IDS) + 100, "unread": 100,
        "refused": 1}
    (line,) = answer["refused"]
    assert {k: line[k] for k in ("machine", "project", "op", "classes", "what")} == {
        "machine": MACHINE, "project": PROJECT, "op": "put_chunk", "classes": "name", "what": "file"}
    fixtures.assert_no_fixture_name(str(answer), "the sent answer")
    no = {"ok": False, "kind": "refused", "error": "sent is the owner's: nothing was read"}
    assert lab.broker.handle(dict(ask, project=PROJECT, token=lab.tokens[PROJECT]), os.getuid() + 1)[0] == no
    # the owner of another registry (a test, another host file) reads nothing of this broker
    assert lab.broker.handle({"op": "sent", "registry": str(lab.registry) + ".other"}, os.getuid())[0] == no
    assert lab.broker.handle({"op": "sent"}, os.getuid())[0] == no


def test_f5_the_session_reads_the_refusals_of_the_broker_as_they_are(served):
    """Over the real socket: the client hands the lines of the exit check on as they are (each names a class or is
    a fixed line, nothing else) and the session's put starts again when the broker lost its state."""
    lab = served
    _register(lab)
    winlab.open_(MACHINE, 60, PROJECT, path=lab.registry, now=lab.clock[0])
    root = lab.paths.projects_root / PROJECT
    transport = winlabsession._CheckedTransport(
        winlabsession.BrokerTransport(MACHINE, PROJECT, projects.read_key_token(root)))
    with pytest.raises(winlabexit.ExitRefused, match="^the exit check found name in the command: nothing was sent$"):
        transport.run("echo '%s'" % NAME)
    with pytest.raises(winlabexit.ExitRefused, match="^the exit check found name in the file: nothing was sent$"):
        transport.put_chunk(PATH, 0, NAMED)
    with pytest.raises(winlabexit.ExitRefused, match="^the exit check found name in the path: nothing was sent$"):
        transport.stat("C:\\lab\\%s.txt" % fixtures.CUSTOMER_FORMS[1])
    assert lab.sent == []
    source = root / "big.log"
    source.write_bytes(b"x" * 100)
    assert transport.put_chunk(PATH, 0, b"x" * 64) == 64
    lab.broker.exit.drop((PROJECT, MACHINE, PATH.lower()))             # the broker was restarted
    with pytest.raises(winlabexit.ExitRefused, match="^%s$" % winlabexit.LOST_LINE):
        transport.put_chunk(PATH, 64, b"x" * 36)
    assert winlabsession._send(transport, source, PATH, 64, 100) == 0
    assert bytes(lab.files[PATH.lower()]) == b"x" * 100


def test_f5_the_broker_unit_restarts_when_the_exit_check_changes():
    """The broker imports awb/winlabexit.py at the top and the session does too: a change of the check restarts
    awb-winlab with the deploy, and the deploy map has no gap."""
    from awb import deploy
    from tests.test_deploy import REPO, problems, restarted

    tree = deploy.DirTree(REPO)
    assert "awb-winlab.service" in restarted(tree, ["awb/winlabexit.py"])
    assert problems(tree) == []
    assert winbroker.winlabexit is winlabexit and winlabsession.winlabexit is winlabexit
