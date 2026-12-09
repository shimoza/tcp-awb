"""Move the lab bucket into the front, src/ and _archive/ of 2026-12-09 (docs/bucket-layout.md).

    python tools/bucket_src_archive.py --dry-run [--project CODE]    the plan and the counts, nothing changed
    python tools/bucket_src_archive.py --go [--project CODE]         copy, verify, write the mapping and INDEX.md,
                                                                     then delete the old keys

The logic and its rules are in awb/srcmove.py. Run it from the checkout or from the installed source; it uses the
lab key pair of the password store only and never touches the owner bucket.
"""
from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from awb import srcmove  # noqa: E402

if __name__ == "__main__":
    raise SystemExit(srcmove.main())
