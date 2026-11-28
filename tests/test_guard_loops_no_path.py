"""C-25: the for-loop rule of the tool guard refuses a computed list item only when the body may read it as a path;
a counter loop, an echo loop and a loop over files in /tmp pass again."""
from __future__ import annotations

import pytest

from tests.test_guard_review import bash, world  # noqa: F401


@pytest.mark.parametrize("command", [
    "for i in $(seq 1 3); do sleep 1; done",
    "for id in $IDS; do echo $id; done",
    'for f in /tmp/a.log /tmp/b.log; do wc -l "$f"; done',
    'for n in 1 2 3; do printf "%s\\n" "$n"; done',
])
def test_a_counter_loop_and_a_loop_over_tmp_pass(world, command):
    assert bash(world, command) is None


@pytest.mark.parametrize("command", [
    'for f in $(ls); do cat "$f"; done',
    'for f in $FILES; do $f; done',
    'for f in `ls`; do for g in a; do sed -n 1p "$f"; done; done',
    'for f in /etc/passwd; do wc -l "$f"; done',
    'for f in /tmp/../etc/passwd; do wc -l "$f"; done',
])
def test_a_computed_item_read_as_a_path_and_other_absolute_items_stay_refused(world, command):
    assert bash(world, command) is not None
