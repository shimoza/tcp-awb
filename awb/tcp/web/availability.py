"""Which service is offered in which region, for the console page Availability (GET /api/availability).

The services and whether they are offered come from the lists `awb service check` reads (awb/offered.py): the latest
service description of the platform. That document says what is offered and gives no table by region, so the answer for
one region is the row the dataset builds for it (awb/tcp/factsflavors.py): the price list of the region, as the weekly
snapshot keeps it, and the hand-kept rows with their facts. Without a proof for the region the answer is "open", never
yes and never no. Reads the lists of the repository, the snapshots and the knowledge base; no network.
"""
from __future__ import annotations

import datetime
import threading

from awb import offered
from awb.tcp import factsflavors, price

REGIONS = factsflavors.REGIONS
KEEP_SECONDS = 600
SWISS = ('The service description covers eu-de and eu-nl. The Swiss offer (eu-ch2) is an offer of its own and no public '
         'service description of it was found (checked on 2026-10-08), so nothing here says yes or no for it. Ask '
         'Telekom before you promise a service there.')
OPEN = 'The service description lists it, but no price list and no fact proves it for this region. Check it first.'
_LOCK = threading.Lock()
_KEPT: dict = {}


def _records(paths) -> list[dict]:
    """The facts as the tables read them. A fact past its check date counts as waiting for a recheck."""
    from awb import kb

    return [{'id': e.id, 'statement': e.statement, 'tags': list(e.tags), 'source': e.source, 'checked': e.checked,
             'level': 'V0' if e.is_expired() else 'V1'} for e in kb.load(paths) if not e.is_retired]


def _snapshots(paths) -> tuple[dict, dict]:
    """(region -> the newest snapshot, region -> its day); a region whose snapshot cannot be read is left out."""
    found, days = {}, {}
    for region in REGIONS:
        path = price.latest_snapshot(paths, region)
        if path is None:
            continue
        try:
            found[region] = price.load_snapshot(path)
        except price.PriceError:
            continue
        days[region] = path.stem
    return found, days


def _other_words(names: list[str]) -> list[str]:
    """What people call the service besides its names: the group of rules/kb-synonyms.txt that holds a short name."""
    from awb import kb

    try:
        lines = kb.SYNONYMS_FILE.read_text(encoding='utf-8').splitlines()
    except OSError:
        return []
    mine = {n.lower() for n in names}
    out = []
    for line in lines:
        terms = [t.strip() for t in line.split(',') if t.strip()]
        if not line.startswith('#') and mine & {t.lower() for t in terms}:
            out += [t for t in terms if t.lower() not in mine]
    return list(dict.fromkeys(out))


def build(paths, today: str | None = None) -> dict:
    """The whole answer: the date of the service description, the day of each price list and one row per service."""
    today = today or datetime.date.today().isoformat()
    catalog = offered.load()
    snapshots, days = _snapshots(paths)
    rows, _, _ = factsflavors.build_availability(_records(paths), snapshots, catalog, today,
                                                 factsflavors.read_curated())
    by_name: dict[str, dict] = {}
    for r in rows:
        by_name.setdefault(r['section'] or r['service'], {})[r['region']] = r
    areas = {s.number: s.area for s in catalog.services}
    out = []
    for group in by_name.values():
        whole = group.get(factsflavors.ANY_REGION)
        if whole is None:
            continue
        yes = whole['offered'] == 'yes'
        regions = {}
        for region in REGIONS:
            row = group.get(region)
            if not yes:
                regions[region] = {'offered': 'no', 'checked': whole['checked'], 'basis': 'service description',
                                   'note': '', 'facts': []}
            elif row is None:
                regions[region] = {'offered': 'open', 'checked': None, 'basis': None, 'note': OPEN, 'facts': []}
            else:
                regions[region] = {'offered': row['offered'], 'checked': row['checked'], 'basis': row['basis'],
                                   'note': row['note'] if row['note'] != whole['note'] else '', 'facts': row['facts']}
        names = list(whole['names'])
        out.append({'service': whole['service'], 'short': whole['short'], 'names': names,
                    'words': _other_words(names), 'area': areas.get(whole['section'], ''),
                    'section': whole['section'], 'offered': whole['offered'], 'status': whole['status'],
                    'note': whole['note'], 'regions': regions})
    return {'source': 'service description of T Cloud Public', 'revision': catalog.revision, 'price_lists': days,
            'regions': list(REGIONS), 'swiss_note': SWISS, 'services': out}


def answer(paths, query: dict):
    """(status, data) of GET /api/availability, kept KEEP_SECONDS: the snapshots are large and change once a week."""
    key = (str(paths.shared), str(paths.kb), datetime.date.today().isoformat())
    now = datetime.datetime.now().timestamp()
    with _LOCK:
        kept = _KEPT.get(key)
        if kept is None or now - kept[0] > KEEP_SECONDS:
            _KEPT.clear()
            kept = _KEPT[key] = (now, build(paths))
    return 200, kept[1]
