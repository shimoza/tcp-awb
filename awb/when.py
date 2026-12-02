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


def now() -> dt.datetime:
    """The time now in German time."""
    return local(dt.datetime.now(dt.timezone.utc))


def german(t: dt.datetime) -> str:
    """`02.12.2026 16:16 MEZ`: the German date form of the board and the console pages."""
    t = local(t)
    return t.strftime("%d.%m.%Y %H:%M ") + word(t)


def hhmm(t: dt.datetime) -> str:
    """`1616`: the German hour and minute of a name, as the put names of the bucket carry it (no zone word)."""
    return local(t).strftime("%H%M")


STAMP = "%Y-%m-%d-%H%M%S"
"""The stamp of an import (`awb import CODE --redo STAMP`): UTC, it names the private report and stays as it is."""


def of_stamp(stamp: str) -> dt.datetime | None:
    """The UTC time of an import stamp `2026-12-02-151628` (a longer text is read by its first 17 characters); None
    when it is no stamp."""
    try:
        return dt.datetime.strptime(stamp[:17], STAMP).replace(tzinfo=dt.timezone.utc)
    except (TypeError, ValueError):
        return None


def stamp_shown(stamp: str) -> str:
    """An import stamp as he reads it: the stamp he types and its German time, `2026-12-02-151628 (16:16 MEZ)`, with
    the German date when it is another day than the stamp's (`2026-12-02-233000 (2026-12-03 00:30 MEZ)`); the
    stamp alone when it is no stamp."""
    t = of_stamp(stamp)
    if t is None:
        return stamp
    return "%s (%s)" % (stamp, hm(t, t.date()) if local(t).date() == t.date() else full(t))


def parse_full(text: str) -> dt.datetime | None:
    """The aware time of a text `full` wrote (`2026-11-29 12:50 MEZ`); a time without a zone word is UTC (the form
    before 2026-12-02). None for anything else."""
    import re

    m = re.fullmatch(r"(\d{4}-\d{2}-\d{2} \d{2}:\d{2})(?: (MEZ|MESZ|UTC))?", text.strip())
    if not m:
        return None
    t = dt.datetime.strptime(m.group(1), "%Y-%m-%d %H:%M")
    if m.group(2) in ("MEZ", "MESZ"):
        offset = dt.timedelta(hours=1 if m.group(2) == "MEZ" else 2)
        return (t - offset).replace(tzinfo=dt.timezone.utc)
    return t.replace(tzinfo=dt.timezone.utc)
