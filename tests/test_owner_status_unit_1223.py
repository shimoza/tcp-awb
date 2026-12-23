"""2026-12-23: the project pages showed no grants, buckets and lab runs on the live host. The unit of the owner status
writes that summary below the work home, where ProtectHome= made every place read-only and the error was silent."""
from __future__ import annotations

from pathlib import Path

from awb.tcp.web import holds

UNIT = Path(__file__).resolve().parents[1] / "seal" / "web" / "awb-owner-status.service"


def test_the_unit_of_the_owner_status_may_write_the_summary_of_the_project_pages():
    lines = UNIT.read_text(encoding="utf-8").splitlines()
    assert "ProtectHome=read-only" in lines and "ReadWritePaths=-@SHARED@/owner-waits" in lines
    assert holds.HOLDS_FILE == "holds.json"
    assert [x for x in lines if x.startswith("ReadWritePaths=")] == ["ReadWritePaths=-@SHARED@/owner-waits"]
