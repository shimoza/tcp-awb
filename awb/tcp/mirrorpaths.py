"""Where the public mirrors lie and the index of the release notes: the light part of awb/tcp/mirror.py for a command
that only reads (awb/tcp/relnotes.py under `awb kb find`), without the network modules a sync needs."""
from __future__ import annotations

import datetime
import json
import os
from pathlib import Path

from awb import config

ROOT_ENV = "AWB_MIRRORS"
SEALED_ROOT = Path("/srv/tcp-mirrors")
RN = "release-notes"
INDEX = "INDEX.json"


def root() -> Path:
    """The mirrors: the host file's `mirrors` (SEALED_ROOT without one) for the work user, AWB_MIRRORS or
    ~/tcp-mirrors on the owner side."""
    if config.is_work_user():
        return Path(config.host_conf().get("mirrors") or SEALED_ROOT)
    return Path(os.environ.get(ROOT_ENV) or "~/tcp-mirrors").expanduser()


def load_rn_index(base: Path) -> dict:
    try:
        data = json.loads((base / RN / INDEX).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {"notes": {}}
    return data if isinstance(data.get("notes"), dict) else {"notes": {}}


def rn_age(base: Path, now: datetime.datetime | None = None) -> int | None:
    """Whole days since the release notes were last read, None when that is not known."""
    try:
        last = datetime.datetime.strptime(load_rn_index(base).get("last_run") or "", "%Y-%m-%dT%H:%M:%SZ")
    except (TypeError, ValueError):
        return None
    now = now or datetime.datetime.now(datetime.timezone.utc)
    return max(0, (now.replace(tzinfo=None) - last).days)
