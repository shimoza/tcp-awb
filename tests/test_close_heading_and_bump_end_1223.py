"""Two faults that lost or doubled lines of a project file (bug hunt of 2026-12-23).

1. Every `awb open close` wrote one more "## Closed" heading at the end of OPEN.md: two closes, two sections.
2. `awb deliverable bump` at 1.999 wrote 1.1000, a version the list does not read back, so the row of the
   deliverable was gone after the bump."""
from __future__ import annotations

import pytest

from awb import deliverables, opensweep, projects
from tests.test_open_sweep import project  # noqa: F401 (fixture)

OPEN = ("# open\n\n"
        "- owner: decide ecs-1. Default: keep ecs-1 stopped.\n"
        "- owner: decide ecs-2. Default: keep ecs-2 stopped.\n"
        "- owner: decide ecs-3. Default: keep ecs-3 stopped.\n")


def test_two_closes_leave_one_closed_heading(project):  # noqa: F811
    (project / "OPEN.md").write_text(OPEN)
    assert opensweep.close(project, [1]) == 1
    assert opensweep.close(project, [1]) == 1
    text = (project / "OPEN.md").read_text()
    assert text.count("## Closed") == 1
    closed = text.split("## Closed", 1)[1]
    assert closed.count("- [x] ") == 2 and "ecs-1" in closed and "ecs-2" in closed
    assert len(projects.open_bullets(text)) == 1 and "ecs-3" in text.split("## Closed", 1)[0]


def test_a_section_after_the_closed_one_stays_where_it_is(project):  # noqa: F811
    (project / "OPEN.md").write_text(OPEN + "\n## Closed\n\n- [x] an old one\n\n## Notes\n\nkept\n")
    assert opensweep.close(project, [2]) == 1
    text = (project / "OPEN.md").read_text()
    assert text.count("## Closed") == 1
    closed, notes = text.split("## Closed", 1)[1].split("## Notes", 1)
    assert "- [x] an old one" in closed and "ecs-2" in closed and notes.strip() == "kept"


def test_the_helper_makes_the_heading_when_there_is_none():
    assert opensweep._with_closed("# open\n- a\n", ["- [x] b"]) == "# open\n- a\n\n## Closed\n\n- [x] b\n"


def test_a_bump_at_the_end_of_the_numbers_is_refused_and_the_row_stays(tmp_path):
    deliverables.set_version(tmp_path, "offer", "1.999")
    with pytest.raises(deliverables.DeliverableError, match=r"at the end of its numbers \(999\).*--major"):
        deliverables.bump(tmp_path, "offer")
    assert deliverables.load(tmp_path)["offer"]["version"] == "1.999"
    assert "raised from 1.999 to 2.0" in deliverables.bump(tmp_path, "offer", major=True)
    assert deliverables.load(tmp_path)["offer"]["version"] == "2.0"
    deliverables.set_version(tmp_path, "plan", "999.1")
    with pytest.raises(deliverables.DeliverableError, match="at the end of its numbers"):
        deliverables.bump(tmp_path, "plan", major=True)
    assert deliverables.load(tmp_path)["plan"]["version"] == "999.1"
