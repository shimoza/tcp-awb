"""Move both buckets (the lab bucket and the owner bucket) into the one layout of 2026-12-05.

    python tools/bucket_relayout.py --dry-run          the plan and the counts, nothing changed
    python tools/bucket_relayout.py --go               copy, verify, write the mapping, then delete old keys

The logic and its rules are in awb/relayout.py (docs/bucket-layout.md says the layout). Run it from the checkout
or from the installed source; it uses the lab key pair of the password store only.
"""
from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from awb import relayout  # noqa: E402

if __name__ == "__main__":
    raise SystemExit(relayout.main())
