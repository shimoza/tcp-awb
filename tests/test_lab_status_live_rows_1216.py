"""Ask 2026-12-16-tcp-bqxi-8: the status line of a lab run counts its live rows as "N live rows", never "N left",
which a session read as a budget of calls."""
from __future__ import annotations

from awb import labclient


def test_the_status_line_counts_live_rows(monkeypatch, capsys):
    answer = {"ok": True, "runs": [{"run": "run-20261216-000000-abcd", "project": "tcp-q7m4", "tenant": "test-10503",
                                    "state": "open", "minutes": 5, "calls": 12, "kept": 0,
                                    "left": [{"n": 1, "state": "live", "label": "vpc vpcs", "name": "lz"},
                                             {"n": 2, "state": "live", "label": "vpc subnets", "name": "a"}]}]}
    monkeypatch.setattr(labclient, "_request", lambda req, root=None: answer)
    assert labclient._status("tcp-q7m4") == labclient.EXIT_OK
    out = capsys.readouterr().out
    assert "12 calls, 2 live rows, 0 kept" in out
    assert " left," not in out
