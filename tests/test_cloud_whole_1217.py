"""`awb cloud call --whole` (dev ask 2026-12-15-tcp-bytg-3): a GET of an OBS object of text came back cut to its
first 300 bytes, so a project could not read a report its helper wrote to OBS. With --whole the text comes whole up
to cloud.WHOLE bytes, with the key taken out like any answer; any other call keeps the cut. Every key is invented."""
from __future__ import annotations

from awb import obs
from awb.tcp import cloud, keys
from tests.test_cloud import AK, SK, wire  # noqa: F401


def report(n: int) -> bytes:
    return b"".join(b"line %04d of the helper report\n" % i for i in range(n))


def test_whole_gives_a_text_object_whole_and_takes_the_key_out(wire):
    wire.body = report(60) + b"signed with " + SK.encode() + b"\n"
    c = cloud.Client(obs.Keys(AK, SK))
    c.whole = True
    r = c.request("GET", "obs", "/tcp-ab2c-lab-1/progress.txt")
    assert not r.cut and r.size == len(wire.body) and len(wire.body) > cloud.CUT
    assert r.text.startswith("line 0000") and "line 0059 of the helper report" in r.text
    assert SK not in r.text and "<sk>" in r.text


def test_without_whole_the_same_object_is_still_cut(wire):
    wire.body = report(60)
    r = cloud.Client(obs.Keys(AK, SK)).request("GET", "obs", "/tcp-ab2c-lab-1/progress.txt")
    assert r.cut and len(r.text) == cloud.CUT


def test_whole_keeps_the_cut_for_an_error_and_for_an_object_over_the_bound(wire):
    c = cloud.Client(obs.Keys(AK, SK))
    c.whole = True
    wire.body = b"x" * (cloud.WHOLE + 1)
    r = c.request("GET", "obs", "/tcp-ab2c-lab-1/big.txt")
    assert r.cut and len(r.text) == cloud.CUT
    wire.status, wire.body = 404, b"y" * 2000
    r = c.request("GET", "obs", "/tcp-ab2c-lab-1/gone.txt")
    assert r.status == 404 and len(r.text) <= cloud.CUT


def test_the_key_service_reads_whole_only_for_a_get_of_obs():
    assert keys.whole_read({"whole": True}, "GET", "obs")
    assert not keys.whole_read({"whole": True}, "GET", "ecs")
    assert not keys.whole_read({"whole": True}, "PUT", "obs")
    assert not keys.whole_read({"whole": "yes"}, "GET", "obs")
    assert not keys.whole_read({}, "GET", "obs")


def test_the_command_asks_for_whole_and_refuses_it_outside_a_get_of_obs(monkeypatch, capsys):
    from awb.tcp import keys as k

    sent = []
    monkeypatch.setattr(k, "call_socket", lambda: "unused")
    monkeypatch.setattr(k, "request", lambda sock, req, **kw: sent.append(req) or
                        {"ok": True, "status": 200, "data": None, "text": "whole text", "cut": False})
    assert cloud.main(["call", "GET", "obs", "/tcp-ab2c-lab-1/progress.txt", "--tenant", "test-10503",
                       "--whole", "--project", "tcp-ab2c"]) == 0
    assert sent[-1]["whole"] is True and "whole text" in capsys.readouterr().out
    assert cloud.main(["call", "GET", "ecs", "/v1/{project_id}/cloudservers", "--tenant", "test-10503",
                       "--whole", "--project", "tcp-ab2c"]) == 2
    assert "--whole reads an OBS object" in capsys.readouterr().err and len(sent) == 1
