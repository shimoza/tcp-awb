"""A blocking hook that cannot be loaded ends with exit 2 and its fixed line for a guarded user (2026-12-22). The
dispatcher answered an ImportError one branch earlier with "the command hook is not built yet": a name that one
module of a release imports from another and does not find there, the most likely load fault, never reached the
new branch, and the session start got no word that the start is refused (bug hunt of 2026-12-23)."""
from __future__ import annotations

import json

from tests.test_hook_not_loaded import BLOCKING, host_file, run, tree

MISSING = "from awb import nothing_of_this_name\n"


def test_a_hooks_module_that_misses_a_name_blocks_like_any_other_load_fault(tmp_path):
    root = tree(tmp_path, host_file(tmp_path, True), {"hooks.py": MISSING})
    for name in BLOCKING:
        res = run(root, "hook", name)
        assert res.returncode == 2, (name, res.stderr[-300:])
        assert res.stderr.splitlines()[-1] == "awb hook %s: the hook did not run, nothing passes unchecked" % name
    res = run(root, "hook", "session-start")
    assert res.returncode == 0
    assert json.loads(res.stdout)["hookSpecificOutput"]["additionalContext"].startswith("Start refused: ")


def test_another_command_whose_module_is_missing_is_still_not_built(tmp_path):
    root = tree(tmp_path, host_file(tmp_path, True), {})
    (root / "awb" / "calc.py").unlink()
    res = run(root, "calc", "list")
    assert res.returncode == 2 and res.stderr.splitlines()[-1] == "awb: the command calc is not built yet"
