"""UX review 2026-11-28, the console side of item 4: the console page names the German zone as MEZ or MESZ.

The page already showed Europe/Berlin; the status time carried the browser's CET and the board times no zone."""
from __future__ import annotations

import json
import re
import subprocess
from pathlib import Path

PORTAL = Path(__file__).resolve().parents[1] / "awb" / "tcp" / "web" / "portal.html"


def _function(page: str, name: str) -> str:
    m = re.search(r"^function %s\(.*$" % name, page, re.M)
    assert m, name
    return m.group(0)


def test_the_status_time_and_the_board_time_say_mez_in_winter_and_mesz_in_summer():
    page = PORTAL.read_text(encoding="utf-8")
    code = "\n".join(_function(page, n) for n in ("germanZone", "statusDateTime", "pultTime"))
    script = ("const esc=x=>x;\n" + code + "\nconsole.log(JSON.stringify([statusDateTime('2026-11-28T18:10:00Z'),"
              "statusDateTime('2026-07-01T17:01:00Z'),pultTime('2026-11-28T18:10:00Z'),pultTime('2026-07-01T17:01:00Z'),"
              "pultTime(''),statusDateTime(null)]));")
    out = subprocess.run(["node", "-e", script], capture_output=True, text=True, timeout=15)
    assert out.returncode == 0, out.stderr
    winter, summer, board_winter, board_summer, empty, unknown = json.loads(out.stdout)
    assert winter.endswith("19:10 MEZ") and summer.endswith("19:01 MESZ")
    assert board_winter == "28/11 19:10 MEZ" and board_summer == "01/07 19:01 MESZ"
    assert empty == "" and unknown == "Unknown"
    assert "CET" not in winter + summer + board_winter + board_summer
