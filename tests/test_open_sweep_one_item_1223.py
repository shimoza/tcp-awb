"""A receipt marks an open item only when it can mean that one item (bug hunt of 2026-12-23, D1). `awb open sweep`
matched a `Default taken: X` receipt by the text of the default alone, so one receipt marked every open item that
carries the same default ("Default: yes."). It now marks none of them and the row says which items are meant. An
unambiguous receipt reads as before."""
from __future__ import annotations

from datetime import date, timedelta

from awb import cli
from tests.test_open_sweep import git, project  # noqa: F401  (fixture)


def _rows(capsys) -> list[str]:
    return [r for r in capsys.readouterr().out.splitlines() if r.startswith("| ")][1:]


def test_one_receipt_for_a_default_of_several_items_marks_none_and_names_them(project, capsys):  # noqa: F811
    day = (date.today() - timedelta(days=2)).isoformat()
    (project / "OPEN.md").write_text(
        "# open\n"
        "- %s owner: release ecs-1? Default: yes.\n"
        "- %s owner: keep ecs-2 stopped? Default: keep it stopped.\n"
        "- %s owner: delete the volume of ecs-3? Default: Yes\n" % (day, day, day))
    git(project, "commit", "--allow-empty", "-qm", "Default taken: yes.")
    git(project, "commit", "--allow-empty", "-qm", "Default taken: keep it stopped.")
    assert cli.main(["open", "sweep"]) == 0
    rows = _rows(capsys)
    assert len(rows) == 3
    for row in (rows[0], rows[2]):
        assert "| taken (" not in row
        assert "not marked: the receipt (commit " in row and "fits the items 1, 3 |" in row
    assert "| taken (commit " in rows[1] and "not marked" not in rows[1]


def test_without_a_receipt_the_same_default_of_two_items_says_nothing(project, capsys):  # noqa: F811
    day = date.today().isoformat()
    (project / "OPEN.md").write_text("# open\n- %s owner: one? Default: yes.\n- %s owner: two? Default: yes.\n"
                                     % (day, day))
    assert cli.main(["open", "sweep"]) == 0
    assert all(r.endswith("| yes. |  |") for r in _rows(capsys))
