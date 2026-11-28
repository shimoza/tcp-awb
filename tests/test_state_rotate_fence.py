"""C-13: a `# comment` inside a fenced block of a dated layer does not end the layer; a `pinned:` there is no mark;
an OSError of a history file is said as such."""
from __future__ import annotations

from awb import state
from tests.test_state_rotate import _layer, project  # noqa: F401

OLD = ("### 2026-11-01 old step\n\n```bash\n# run the check\nawb check\n```\n\nthe text after the block\n"
       "```\npinned: Nonsense here\n```\n")


def _text() -> str:
    return ("# State of tcp-q7m4\n\nStatus: building\nNext: the network\n\n" + OLD
            + _layer("2026-11-22") + _layer("2026-11-23") + _layer("2026-11-24"))


def test_a_comment_line_in_a_code_block_does_not_end_a_layer(project):
    (project / "STATE.md").write_text(_text(), encoding="utf-8")
    moved, files = state.rotate(project, 3)
    assert moved == 1 and files == ["history/STATE-2026-11-01.md"]
    old = (project / "history" / "STATE-2026-11-01.md").read_text(encoding="utf-8")
    assert "# run the check\nawb check\n```\n\nthe text after the block" in old
    text = (project / "STATE.md").read_text(encoding="utf-8")
    assert "awb check" not in text and "the text after the block" not in text and "```" not in text


def test_a_history_folder_that_is_a_file_is_not_called_not_a_project(project, capsys):
    (project / "STATE.md").write_text(_text(), encoding="utf-8")
    (project / "history").write_text("x", encoding="utf-8")
    assert state.main(["rotate", "--project", str(project)]) == 1
    err = capsys.readouterr().err
    assert "cannot be read or written" in err and "not in a project folder" not in err
