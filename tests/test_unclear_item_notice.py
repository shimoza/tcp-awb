"""C-36: an owner item his list marks "(unclear, the project rewrites it)" reaches its project session once, at the
next prompt; a clear item and an item told before say nothing."""
from __future__ import annotations

from pathlib import Path

from awb import ownerwait
from tests.test_lessons_distill import guarded, run_hook
from tests.test_lifecycle import spawn


def test_an_unclear_item_reaches_its_project_once(home, register_path, monkeypatch, capsys):
    guarded(monkeypatch)
    pr = spawn(home, register_path)
    root = Path(pr.path)
    (root / "OPEN.md").write_text("# Open\n\n## Owner\n\n- think about the network\n"
                                  "- run `awb vault unlock` in your terminal\n", encoding="utf-8")
    payload = {"cwd": pr.path, "session_id": "c36-s1", "prompt": "go on"}
    _, out, _ = run_hook("prompt", payload, monkeypatch, capsys)
    assert out.count("think about the network") == 1 and ownerwait.UNCLEAR_MARK in out
    assert "awb vault unlock" not in out
    _, out, _ = run_hook("prompt", dict(payload, session_id="c36-s2"), monkeypatch, capsys)
    assert "think about the network" not in out
    with open(root / "OPEN.md", "a", encoding="utf-8") as f:
        f.write("- the second vague thing\n")
    assert [l for l in ownerwait.unclear_notices(home, root)] == [
        ownerwait.UNCLEAR_LINE % ("the second vague thing", ownerwait.UNCLEAR_MARK)]
    assert ownerwait.unclear_notices(home, root) == []
