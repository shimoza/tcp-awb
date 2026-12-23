"""The name finder on a machine without the long word lists (a fresh install, a laptop, the build check).

The full check C-727 of 2026-12-23 ran without the German list and the Russian dictionary of the host: the rule of
the lone words took every noun the hand list does not hold. Here the false-positive shapes of tests/test_wipe.py run
in a process of their own whose word list is switched off (AWB_DE_WORDS empty), as on such a machine.
"""
from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path

from awb import dewords

ROOT = Path(__file__).resolve().parents[1]

SCRIPT = """
import json, sys
sys.path.insert(0, %r)
from awb.intake.wipe import lexicon, lone
from tests import test_wipe
mark = [m for m in test_wipe.test_the_false_positive_shapes_lose_nothing.pytestmark if m.name == "parametrize"][0]
shapes = list(mark.args[1])
changed = [i for i, text in enumerate(shapes) if test_wipe._wiped(text) != text]
print(json.dumps({"shapes": len(shapes), "changed": changed, "german": lone.german_ready(),
                  "russian": lone.russian_ready(), "local": len(lexicon._GERMAN_LOCAL)}))
"""


def _shapes(env_value: str | None) -> dict:
    env = dict(os.environ)
    env.pop(dewords.ENV, None)
    if env_value is not None:
        env[dewords.ENV] = env_value
    out = subprocess.run([sys.executable, "-c", SCRIPT % str(ROOT)], env=env, capture_output=True, text=True,
                         timeout=110, cwd=str(ROOT))
    assert out.returncode == 0, out.stderr[-2000:]
    return json.loads(out.stdout.strip().splitlines()[-1])


def test_the_false_positive_shapes_lose_nothing_without_any_dictionary():
    seen = _shapes("")
    assert seen["local"] == 0 and not seen["german"] and not seen["russian"]
    assert seen["shapes"] >= 10 and seen["changed"] == []


def test_the_false_positive_shapes_lose_nothing_with_a_list_that_is_not_there(tmp_path):
    seen = _shapes(str(tmp_path / "no-such-words.txt"))
    assert seen["local"] == 0 and not seen["german"] and seen["changed"] == []
