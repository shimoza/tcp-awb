"""R-6 (combo review of 2026-11-28, fix of C-25): the loop rule refuses a computed item that the body reads through a
substitution, a redirect or a pipe; the counter and echo loops of C-25 still pass."""
from __future__ import annotations

import pytest

from tests.test_guard_review import bash, world  # noqa: F401


@pytest.mark.parametrize("command", [
    'for f in $L; do echo "$(cat $f)"; done',
    'for f in $L; do echo "`cat $f`"; done',
    "for f in $L; do printf x >> $f; done",
    'for f in $L; do echo x > "$f"; done',
    "for f in $L; do echo $f | xargs cat; done",
])
def test_a_computed_item_read_through_a_substitution_a_redirect_or_a_pipe_is_refused(world, command):
    assert bash(world, command) is not None


@pytest.mark.parametrize("command", [
    "for i in $(seq 1 3); do sleep 1; done",
    "for id in $IDS; do echo $id; done",
    'for n in 1 2 3; do printf "%s\\n" "$n"; done',
    "for id in $IDS; do echo $id > out.txt; done",
])
def test_the_counter_and_echo_loops_still_pass(world, command):
    assert bash(world, command) is None
