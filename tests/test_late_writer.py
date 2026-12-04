"""A peer that writes late (the broken pipe class of the build runs of 2026-11-20 to 2026-12-04).

A server that answers or refuses before it read the request closed the connection while the client still wrote. The
client's send then failed with a broken pipe, or its read with a reset, and the answer was lost. Under the eight
workers of the full suite this made the peer tests of the vault, the gateway and the owner sockets fail now and then.
Each test here is the slow client made certain: it connects, waits and only then writes. Nothing here needs a name.
"""
from __future__ import annotations

import os
import socket
import threading
import time
from pathlib import Path

import pytest

from awb import handover
from awb.tcp.web import gateway, owner_actions
from awb.tcp.web import tenant_api

WAIT = 0.3
"""Seconds the client waits before it writes: far longer than a server needs to refuse and close."""


def late(path, request: bytes, parts: int = 1) -> bytes:
    """Connect, wait, write the request in `parts` pieces with a wait between them, read to the end. An error of
    the send or of the read is not caught: it is the fault."""
    s = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
    s.settimeout(10)
    s.connect(str(path))
    data = b""
    try:
        step = max(1, len(request) // parts)
        pieces = [request[i:i + step] for i in range(0, len(request), step)]
        for piece in pieces:
            time.sleep(WAIT)
            s.sendall(piece)
        while chunk := s.recv(65536):
            data += chunk
    finally:
        s.close()
    return data


def serve_once(path: Path, end) -> threading.Thread:
    """A listener that accepts one connection, answers without reading and ends it with `end`."""
    srv = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
    srv.bind(str(path))
    srv.listen(1)

    def run():
        conn, _ = srv.accept()
        conn.sendall(b"refused\n")
        end(conn)
        srv.close()

    t = threading.Thread(target=run, daemon=True)
    t.start()
    return t


def test_end_conn_lets_a_late_writer_finish_and_read_the_answer_and_a_plain_close_does_not(tmp_path):
    """Planted: the same server with a plain close breaks the client's send."""
    t = serve_once(tmp_path / "a.sock", handover.end_conn)
    assert late(tmp_path / "a.sock", b'{"op": "status"}\n') == b"refused\n"
    t.join(5)
    assert not t.is_alive()
    t = serve_once(tmp_path / "b.sock", lambda conn: conn.close())
    with pytest.raises(OSError):
        late(tmp_path / "b.sock", b'{"op": "status"}\n')
    t.join(5)


@pytest.mark.wallclock
def test_end_conn_gives_up_on_a_peer_that_never_closes_and_on_one_that_sends_without_end(tmp_path):
    a, b = socket.socketpair()
    t0 = time.monotonic()
    handover.end_conn(a, seconds=0.2)
    assert 0.15 <= time.monotonic() - t0 < 2
    assert a.fileno() == -1
    b.close()
    a, b = socket.socketpair()
    b.sendall(b"x" * 4096)
    t0 = time.monotonic()
    handover.end_conn(a, seconds=5, cap=1024)
    assert time.monotonic() - t0 < 2
    b.close()


def test_the_gateway_twin_does_the_same(tmp_path):
    def end(conn):
        gateway.linger(conn)
        conn.close()

    t = serve_once(tmp_path / "a.sock", end)
    assert late(tmp_path / "a.sock", b"GET / HTTP/1.0\r\n\r\n") == b"refused\n"
    t.join(5)
    assert (gateway.LINGER_SECONDS, gateway.LINGER_BYTES) == (handover.LINGER_SECONDS, handover.LINGER_BYTES)


@pytest.mark.wallclock
def test_the_front_socket_ends_a_late_writer_of_another_uid_cleanly_and_the_accept_loop_does_not_wait(tmp_path):
    server = gateway.UnixServer(gateway.unix_listener(str(tmp_path / "front.sock")), gateway.Gateway,
                                os.getuid() + 1)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    try:
        # two refused peers that never write: the third is refused at once, the loop did not wait for the first two
        idle = []
        for _ in range(2):
            s = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
            s.connect(str(tmp_path / "front.sock"))
            idle.append(s)
        t0 = time.monotonic()
        s = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        s.settimeout(5)
        s.connect(str(tmp_path / "front.sock"))
        assert s.recv(10) == b""
        assert time.monotonic() - t0 < gateway.LINGER_SECONDS / 2
        s.close()
        for s in idle:
            s.close()
        assert late(tmp_path / "front.sock", b"GET / HTTP/1.0\r\nHost: x.example.test\r\n\r\n", parts=2) == b""
    finally:
        server.shutdown()
        server.server_close()


class Early(gateway.Gateway):
    """A gateway route that answers before it reads the body, as the 405 and the 403 of the gateway do."""

    def do_POST(self):
        self.reply(405, b"Method not allowed.\n")


def test_a_gateway_answer_sent_before_the_body_reaches_a_client_that_sends_the_body_late(tmp_path):
    server = gateway.UnixServer(gateway.unix_listener(str(tmp_path / "gw.sock")), Early)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    s = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
    s.settimeout(10)
    try:
        s.connect(str(tmp_path / "gw.sock"))
        s.sendall(b"POST /x HTTP/1.0\r\nContent-Type: application/json\r\nContent-Length: 2\r\n\r\n")
        time.sleep(WAIT)
        s.sendall(b"{}")
        data = b""
        while chunk := s.recv(65536):
            data += chunk
    finally:
        s.close()
        server.shutdown()
        server.server_close()
    assert data.startswith(b"HTTP/1.0 405") and data.endswith(b"Method not allowed.\n")


def test_the_owner_sockets_end_a_late_writer_of_another_uid_cleanly(tmp_path):
    actions = owner_actions.Server(gateway.unix_listener(str(tmp_path / "a.sock")), os.getuid() + 1,
                                   tmp_path / "status.json", None)

    class Fake:
        def get(self, refresh=False):
            return {"tenants": []}

    tenants = tenant_api.OwnerServer(tenant_api.owner_listener(str(tmp_path / "t.sock"), environ={}),
                                     os.getuid() + 1, Fake())
    for server, name in ((actions, "a.sock"), (tenants, "t.sock")):
        threading.Thread(target=server.serve_forever, daemon=True).start()
        try:
            assert late(tmp_path / name, b"GET /api/owner/state HTTP/1.0\r\n\r\n", parts=2) == b""
        finally:
            server.shutdown()
            server.server_close()
