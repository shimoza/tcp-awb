import uuid
"""Ask 2026-11-25-tcp-s2z5-1: a failed side session shows why in awb side status: the client writes its error into
the JSON answer, not to standard error."""
import json

from awb import side
import pytest

from tests.test_side import _record, proj  # noqa: F401 - the fixture


@pytest.fixture(autouse=True)
def side_register(home):
    """The output checks use the temporary fixture register, never a host service."""
    return home.register


def test_a_failed_session_shows_the_error_of_the_client_answer(proj):
    p = _record(proj)
    p["exit"].write_text("1")
    p["out"].write_text(json.dumps({"is_error": True, "subtype": "error", "num_turns": 0,
                                    "result": "There's an issue with the selected model.\nmore"}))
    lines = side.status_lines(proj)
    assert " failed " in lines[0]
    assert lines[1] == "  reason: There's an issue with the selected model."


def test_a_failed_session_with_nothing_says_so(proj):
    p = _record(proj)
    p["exit"].write_text("1")
    lines = side.status_lines(proj)
    assert lines[1] == "  reason: the client gave no reason (no answer and an empty error file)"


def test_a_stopped_session_reads_stopped_and_names_who_stopped_it(proj, monkeypatch):
    """Replaces test_a_stopped_session_says_stopped_not_no_reason (tcp-bytg 2026-11-30-13, second part: "a stopped
    one should read stopped", and -12: the stop came from another session). The state is stopped, never failed; a
    stop of awb side stop names its time and whether this session or another one ran it; a TERM or KILL exit with
    no stop record is a signal from outside."""
    mine, other = str(uuid.UUID(int=0x3f0c9d52 << 96)), str(uuid.UUID(int=0x9b1d2e3f << 96))
    p = _record(proj)
    p["exit"].write_text("143\n")
    lines = side.status_lines(proj)
    assert lines[0].split()[1] == "stopped" and " failed " not in lines[0]
    assert lines[1] == ("  reason: stopped by a TERM or KILL signal that awb side stop did not send (another "
                        "process, a restart or a deploy), not an error of the client")
    meta = json.loads(p["state"].read_text())
    p["state"].write_text(json.dumps(dict(meta, stopped="2026-11-30T11:46:10Z", stopped_by=other[:8])))
    monkeypatch.setenv(side.SESSION_ENV, mine)
    assert side.status_lines(proj)[1] == ("  reason: stopped (awb side stop) at 2026-11-30T11:46:10Z by another "
                                          "session (9b1d2e3f), not by this one; not an error of the client, its "
                                          "work stays in the worktree")
    monkeypatch.setenv(side.SESSION_ENV, other)
    assert "by this session (9b1d2e3f)" in side.status_lines(proj)[1]
    p["state"].write_text(json.dumps(dict(meta, stopped="2026-11-30T11:46:10Z", stopped_by="terminal")))
    assert "from a terminal or a command outside a client session, not by this session" in side.status_lines(proj)[1]
    # a record a file edit bent is not trusted: the plain signal line
    p["state"].write_text(json.dumps(dict(meta, stopped="yesterday", stopped_by="the owner\x1b[31m")))
    assert side.status_lines(proj)[1].startswith("  reason: stopped by a TERM or KILL signal")
    for rc in ("137", "-9", "-15"):
        p["exit"].write_text(rc + "\n")
        assert side.status_lines(proj)[0].split()[1] == "stopped"
