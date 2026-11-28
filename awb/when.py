"""Times shown to the owner: German time with its zone (his rule of 2026-11-25).

The host clock is UTC and every stored time stays UTC. A time the owner reads is Europe/Berlin with the German
zone word: `19:01 MEZ` in winter, `20:01 MESZ` in summer. One formatter for the status lines, the ended block, the
lab window items and the push mail (item 4 of the UX review of 2026-11-28).
"""
from __future__ import annotations

import datetime as dt

ZONE = "Europe/Berlin"
WORDS = {"CET": "MEZ", "CEST": "MESZ"}


def zone() -> dt.tzinfo:
    """Europe/Berlin; UTC on a host without the zone data."""
    try:
        from zoneinfo import ZoneInfo

        return ZoneInfo(ZONE)
    except Exception:
        return dt.timezone.utc


def local(t: dt.datetime) -> dt.datetime:
    """An aware time in German time; a naive one is read as UTC."""
    if t.tzinfo is None:
        t = t.replace(tzinfo=dt.timezone.utc)
    return t.astimezone(zone())


def word(t: dt.datetime) -> str:
    """MEZ or MESZ for a time of `local`, UTC on a host without the zone data."""
    name = t.tzname() or "UTC"
    return WORDS.get(name, name)


def today(now: dt.datetime) -> dt.date:
    return local(now).date()


def hm(t: dt.datetime, day: dt.date | None = None) -> str:
    """`19:01 MEZ` for a time on `day` (German date), `11-29 12:50 MEZ` for another day or without `day`."""
    t = local(t)
    return t.strftime("%H:%M " if day is not None and t.date() == day else "%m-%d %H:%M ") + word(t)


def full(t: dt.datetime) -> str:
    """`2026-11-29 12:50 MEZ`."""
    t = local(t)
    return t.strftime("%Y-%m-%d %H:%M ") + word(t)
