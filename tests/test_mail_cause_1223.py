"""A mail that cannot go out says why (bug hunt of 2026-12-23). `keys.send_mail` promises a word for the log, but
the client of the key service raises its own error when the service is not running, refuses this user or gives no
answer, and that error is no OSError: the word "the key service is not reachable" was never said, the callers that
compare the word with "sent" (the import, the owner commands of a project, the build runner) got an exception
instead, and the daily channel check wrote "check: failed" and "test: not sent" without a cause."""
from __future__ import annotations

import datetime as dt
import socket

import pytest

from awb import channels
from awb.tcp import channelwatch, keys  # noqa: F401  (channelwatch fills channels.PLATFORM)

NOW = dt.datetime(2026, 12, 23, 9, 0, tzinfo=dt.timezone.utc)


@pytest.fixture
def no_service(tmp_path, monkeypatch):
    """The admin socket of a key service that does not run, and an empty record of the channels."""
    monkeypatch.setenv(keys.ADMIN_SOCKET_ENV, str(tmp_path / "keys-admin.sock"))
    monkeypatch.setenv(channels.STATE_ENV, str(tmp_path / "channels.json"))
    return tmp_path


def test_a_mail_without_a_key_service_is_a_word_with_the_cause_never_an_exception(no_service):
    assert keys.send_mail("Workbench: a subject", "a body\n") == "not sent: the key service is not running"


def test_a_key_service_that_closes_without_an_answer_is_named(no_service):
    """Planted: a socket that accepts and closes at once, as a service that died inside the request."""
    path = no_service / "keys-admin.sock"
    server = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
    server.bind(str(path))
    server.listen(1)
    server.settimeout(10)
    import threading

    def serve():
        conn, _ = server.accept()
        conn.recv(1 << 16)
        conn.close()

    t = threading.Thread(target=serve, daemon=True)
    t.start()
    try:
        word = keys.send_mail("Workbench: a subject", "a body\n")
    finally:
        t.join(10)
        server.close()
    assert word.startswith("not sent: ") and "key service" in word and word != "not sent: "


def test_the_daily_channel_check_names_the_key_service_that_does_not_run(no_service):
    words = channels.weekly(now=NOW)
    assert words == ["check: the key service is not running", "test: not sent: the key service is not running"]


def test_a_failure_of_another_kind_is_said_by_its_class_and_no_text_of_it(no_service):
    def request(sock, obj, timeout=None):
        raise RuntimeError("a text that may hold anything")

    words = channels.weekly(request, lambda subject, body: "sent", NOW)
    assert words == ["check: failed (RuntimeError)", "test: sent"]
