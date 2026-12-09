"""Put the sanitised copies of the intakes before 2026-12-09 into input/ of the lab bucket (docs/bucket-layout.md).

    python tools/bucket_input_backfill.py --dry-run [--project CODE]    the plan and the counts, nothing changed
    python tools/bucket_input_backfill.py --go [--project CODE]         put each copy and its INDEX.md row

The logic and its rules are in awb/inputfill.py. Run it as the owner from the checkout or from the installed source;
it reads the outbox and the projects' input/, uses the lab key pair of the password store only and never touches the
owner bucket or in/.
"""
from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from awb import inputfill  # noqa: E402

if __name__ == "__main__":
    raise SystemExit(inputfill.main())
