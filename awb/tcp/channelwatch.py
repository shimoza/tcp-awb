"""The platform side of `awb watch channels` (awb/channels.py): the key service client and the topic setting.

The core module awb/channels.py imports nothing of the platform package; this module fills its PLATFORM with the
key service's request, send_mail and admin socket and with the notify_topic setting of keys.conf, and is the entry of
`awb watch`. The owner's status and mail timers (awb/tcp/owner.py) import it before they ask the core.
"""
from __future__ import annotations

import sys

from awb import channels
from awb.tcp import keys, xchg


def _topic() -> bool:
    return bool(xchg.read_settings().get("notify_topic"))


channels.PLATFORM.update(request=keys.request, send=keys.send_mail, admin=keys.admin_socket, topic=_topic,
                         error=keys.KeysError)


def main(argv: list[str] | None = None) -> int:
    """`awb watch channels [--json|--test]` (awb/channels.py main)."""
    return channels.main(argv)


if __name__ == "__main__":
    sys.exit(main())
