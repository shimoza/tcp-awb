"""A command of the Workbench run as its own process in a throw-away home (bug hunt of 2026-12-23): the exit code and
the two streams a person at the terminal gets. The process sees no host file, no vault, no key service and no client
session: every place is a folder below the given base and every socket a path where nothing listens."""
from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent

_DROPPED = ("AWB_", "CLAUDE", "XDG_", "MONITOR_", "PYTHON")
"""Prefixes of the variables the box never hands on: the places of the host, the marks of a client session, the
state folders of the user, what systemd tells a failure handler and the settings of the interpreter."""


def env(base: Path, **more: str) -> dict[str, str]:
    """The environment of the box below `base`; `more` adds or replaces variables."""
    base = Path(base)
    home = base / "home"
    home.mkdir(parents=True, exist_ok=True)
    conf = base / "paths.conf"
    if not conf.exists():
        conf.write_text("", encoding="utf-8")
    out = {k: v for k, v in os.environ.items() if not k.startswith(_DROPPED)}
    out.update({
        "HOME": str(home), "PYTHONPATH": str(ROOT), "PYTHONDONTWRITEBYTECODE": "1",
        "AWB_CONF": str(conf), "AWB_SHARED": str(home / "tcp-shared"), "AWB_VAULT": str(home / "tcp-vault"),
        "AWB_PROJECTS": str(home), "AWB_KB": str(home / "tcp-kb"),
        "AWB_CHECK_SOCKET": str(base / "check.sock"), "AWB_ADMIN_SOCKET": str(base / "admin.sock"),
        "AWB_KEYS_SOCKET": str(base / "keys.sock"), "AWB_KEYS_ADMIN": str(base / "keys-admin.sock"),
        "AWB_KEYS_CONF": str(base / "keys.conf"), "AWB_UNIT_FAILED": str(base / "unit-failed"),
        "AWB_THROTTLE_DIR": str(base / "throttle"), "XDG_STATE_HOME": str(base / "state"),
        "GIT_CONFIG_GLOBAL": os.devnull, "GIT_CONFIG_SYSTEM": os.devnull,
        "GIT_AUTHOR_NAME": "box", "GIT_AUTHOR_EMAIL": "box@example.invalid",
        "GIT_COMMITTER_NAME": "box", "GIT_COMMITTER_EMAIL": "box@example.invalid",
    })
    out.update(more)
    return out


def awb(base: Path, *argv: str, cwd: Path | None = None, stdin: str | None = None,
        **more: str) -> subprocess.CompletedProcess:
    """`awb ARGV...` as a process of the box below `base`, started in `cwd` (default: the home of the box)."""
    environment = env(base, **more)
    return subprocess.run([sys.executable, "-m", "awb", *argv], capture_output=True, text=True, timeout=110,
                          env=environment, cwd=str(cwd or Path(base) / "home"), input=stdin,
                          stdin=None if stdin is not None else subprocess.DEVNULL)
