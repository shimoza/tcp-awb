"""The reference COMMANDS.md says it lists every command. The generator kept a list of its own for `awb lab run`,
so `awb lab run answer` and `awb lab run terraform` had no section although the dispatcher knows both (bug hunt of
2026-12-23): the list is the dispatcher's now."""
from __future__ import annotations

from pathlib import Path

from awb import labclient

ROOT = Path(__file__).resolve().parent.parent


def test_every_action_of_awb_lab_run_has_its_section_in_the_reference():
    text = (ROOT / "COMMANDS.md").read_text(encoding="utf-8")
    heads = [line for line in text.splitlines() if line.startswith("### `awb lab run ")]
    for action in labclient.RUN_ACTIONS + ("terraform",):
        assert any(h.startswith("### `awb lab run %s" % action) for h in heads), action
