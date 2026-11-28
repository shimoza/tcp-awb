"""C-09: a "# comment" inside a fenced block and a heading with a closed word that settles nothing keep the owner
items."""
from __future__ import annotations

from awb import opensweep, projects


def test_a_comment_in_a_fence_and_a_heading_with_done_inside_keep_the_items():
    text = ("# Open\n"
            "- owner: send the export\n"
            "```bash\n# when done, tell the session\nawb export\n```\n"
            "- owner: check the quota\n"
            "## Owner: to be done before the workshop\n"
            "- sign the order\n"
            "## Done\n"
            "- owner: old thing\n")
    assert projects._owner_items(text) == ["owner: send the export", "owner: check the quota", "sign the order"]
    assert len(opensweep.parse(text)) == 3


def test_a_closed_word_still_settles_and_a_negated_one_does_not():
    for heading in ("## Closed 2026-10-01", "## Owner items (done)", "## done", "## What is done so far"):
        assert projects._owner_items("%s\n- owner: x\n" % heading) == [], heading
    assert projects._owner_items("## Owner: not done\n- y\n") == ["y"]
    assert projects._owner_items("## Owner: undone\n- z\n") == ["z"]
