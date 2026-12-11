"""Where the rule lists are (B-138, 2026-12-11): `rules/` beside the package in a clone of the repository and
`awb/_rules/` inside an installed wheel (`pip install` of the release zip on a laptop, setup.py maps rules/ there).
The packaged folder wins when it exists, so a foreign `rules` folder in site-packages is never read."""
from __future__ import annotations

from pathlib import Path

PACKAGE = Path(__file__).resolve().parent
PACKAGED = PACKAGE / "_rules"


def rules_dir() -> Path:
    return PACKAGED if PACKAGED.is_dir() else PACKAGE.parent / "rules"


RULES_DIR = rules_dir()
