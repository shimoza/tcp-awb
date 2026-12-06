"""The recheck queue as the owner status counts it, apart from the run (awb/tcp/recheck.py): the request and refute
files of the shared folder and why an entry is in the queue. Standard library and the core modules only, so the owner
status reads it without importing the lab run code (tests/test_deploy.py: a module of a unit never pulls in what only a
working session runs). awb/tcp/recheck.py imports every name here and keeps its own spelling of them.
"""
from __future__ import annotations

import datetime
import re

from awb import codes, kb, safefile

REFUTED_TSV = ("recheck", "refuted.tsv")
REQUESTED_TSV = ("recheck", "requested.tsv")
REQUEST_KINDS = ("release note", "service description", "docs mirror", "dispute")
"""The reasons a refresh requests a recheck, each the start of the REASON of a line of requested.tsv; a dispute is
the request of a project that saw the fact contradicted (`awb kb dispute`)."""

MAX_BYTES = 8 * 1024 * 1024
"""What is read of requested.tsv and of refuted.tsv at most: the work user writes both."""
DUE_DAYS = 8
"""A weekly run takes every entry that expires within the 7 days to the next run plus 1 day of margin (task KS)."""


def queue_reasons(e: kb.Entry, today: datetime.date, rows: list[tuple[str, str, str]], history: list,
                  refutes: dict[str, str]) -> list[tuple[str, str]]:
    """Why an entry is in the recheck queue (the owner's word of 2026-12-05: a recheck on a reason, never by a timer
    alone), as (kind, one line), the strongest first:
    - request: a dispute of a project, a changed section of the service description, a changed docs page or a
      release note (a line of requested.tsv dated up to the next run and not answered by the entry's check). The
      request, the entry's check and the history carry days, no times. A request dated after the check is taken; one
      dated the day of the check is taken too (a docs change found in the afternoon of a day a session rechecked the
      fact in the morning, review of 2026-12-06, F6), unless a decided check of that day carries
      factstats.AFTER_REQUEST: the history marks a check written while the request of its day stood in
      requested.tsv, so the check that answered the request is not followed by a second one a week later;
    - unsettled: its last check refuted or amended it (refuted.tsv or the check history): checked until it holds once
      unchanged;
    - timer: its time expiry, for a fact that keeps one (kb.untimed: availability, stock, flavor lists, quotas; every
      grade but live);
    - never live: a docs or contract fact never checked live (a run never raises a grade: listed, never run)."""
    from awb import factstats

    limit = today + datetime.timedelta(days=DUE_DAYS)
    answered = {c.date for c in history if c.outcome in factstats.DECIDED and c.why.startswith(factstats.AFTER_REQUEST)}
    out = []
    for i, day, reason in sorted(rows, key=lambda r: (request_kind(r[2]) != "dispute", r[1])):
        if i == e.id and day <= limit.isoformat() and (e.checked < day or (e.checked == day and day not in answered)):
            out.append(("request", "%s, requested %s" % (reason, day)))
    last = factstats.unsettled(history)
    if last is not None and last.date >= e.checked:
        out.append(("unsettled", "%s at its check of %s: checked again until it holds once unchanged"
                    % (last.outcome, last.date)))
    elif refutes.get(e.id, "") >= e.checked:
        out.append(("unsettled", "refuted at its check of %s: checked again until it holds once unchanged"
                    % refutes[e.id]))
    if e.is_expired(limit):
        kind = kb.short_kind(e.cls, e.tags, e.statement)
        out.append(("timer", "%s expires %s" % ("changes by itself (%s):" % kind if kind else "keeps the timer of "
                                                "its %s:" % kb.timer_label(e.grade, e.cls, tried=e.tried), e.expires)))
    if e.grade in ("docs", "contract"):
        out.append(("never live", "grade %s, never checked live" % e.grade))
    return out


def refuted_path():
    from awb import config

    return config.paths().shared.joinpath(*REFUTED_TSV)


def refuted(path=None) -> dict[str, str]:
    """The newest refute date by id from refuted.tsv; empty when the file is missing."""
    out: dict[str, str] = {}
    try:
        text = safefile.read_head(path or refuted_path(), MAX_BYTES).decode("utf-8")
    except (OSError, UnicodeDecodeError):
        return out
    for line in text.splitlines():
        bits = line.split("\t")
        if len(bits) == 2 and re.fullmatch(codes.KB, bits[0]) and re.fullmatch(r"\d{4}-\d{2}-\d{2}", bits[1]):
            out[bits[0]] = max(out.get(bits[0], ""), bits[1])
    return out


def requested_path():
    from awb import config

    return config.paths().shared.joinpath(*REQUESTED_TSV)


def requests(path=None) -> list[tuple[str, str, str]]:
    """(id, date, reason) of every well formed line of requested.tsv; empty when the file is missing."""
    try:
        text = safefile.read_head(path or requested_path(), MAX_BYTES).decode("utf-8")
    except (OSError, UnicodeDecodeError):
        return []
    out = []
    for line in text.splitlines():
        bits = line.split("\t")
        if len(bits) == 3 and re.fullmatch(codes.KB, bits[0]) and re.fullmatch(r"\d{4}-\d{2}-\d{2}", bits[1]):
            out.append((bits[0], bits[1], bits[2]))
    return out


_CHANGING_SOURCE_RE = re.compile(r"(?i)\b(?:docs|documentation) mirror\b|service description|leistungsbeschreibung")


def no_source(entries, catalog=None) -> list:
    """The standing facts without a time expiry that no source can bring back to the queue: they name no service of
    the catalogue, so no release note and no changed page of a docs repository reaches them, and their source cites
    neither a page of the docs mirror nor the service description. They hold until a project disputes them (the
    steering decision of 2026-12-06 on finding F2 of the review: shown in the Facts section, no timer)."""
    from awb import offered

    catalog = catalog or offered.load()
    out = []
    for e in entries:
        if e.is_retired or e.timed or _CHANGING_SOURCE_RE.search(e.source or ""):
            continue
        if not any(offered.named_by(s, e.tags, e.statement) for s in catalog.services):
            out.append(e)
    return out


DEMAND_RANK = {"hot": 0, "warm": 1, "cold": 2, "on-request": 0}
"""The order of the run by the demand class of the fact's service (awb/demand.py): hot services first; a service
the demand file does not name ranks as warm. A fact of a service on request reaches the run only by a question (a
dispute of a project or `--id`): that is demand now, so it ranks with the hot ones."""


def held_on_request(e: kb.Entry, why: list[tuple[str, str]], demand: dict[str, str], ids=()) -> bool:
    """Whether a fact waits for a question instead of a run of our own initiative: its service is on request
    (awb/demand.py, the owner's word of 2026-12-06), no dispute of a project asks for it and the run does not name
    it (`--id`, a project's question). A hint: the fact stays in the knowledge base and in the queue's counts, and
    its leave rules (negatives and short-lived classes never leave) are untouched."""
    from awb import factstats

    if demand.get(factstats.service_of(e)) != "on-request" or e.id in set(ids):
        return False
    return not any(k == "request" and w.startswith("dispute") for k, w in why)


def request_kind(reason: str) -> str:
    """The kind of a request (REQUEST_KINDS) from its reason, "other" for none of them."""
    return next((k for k in REQUEST_KINDS if reason.startswith(k)), "other")


def counts(entries, today: datetime.date, history: dict, rows=None, refutes=None, demand=None) -> dict[str, int]:
    """The queue by the kind of its leading reason, as recheck.reason_counts gives it for a pick of every tier: the
    request kinds, unsettled, timer, never live, left (confirmed unchanged LEAVE_AFTER times, short-lived ones
    excepted) and on request (held_on_request). `history` is factstats.by_id of the check history, `demand` the
    classes of awb/demand.py (read from its file when None)."""
    from awb import demand as _demand, factstats

    rows = requests() if rows is None else rows
    refutes = refuted() if refutes is None else refutes
    demand = _demand.classes() if demand is None else demand
    out: dict[str, int] = {}
    for e in entries:
        if e.is_retired:
            continue
        why = queue_reasons(e, today, rows, history.get(e.id, []), refutes)
        if not why:
            continue
        kinds = {k for k, _ in why}
        kind = why[0][0]
        if ("timer" in kinds and kinds <= {"timer", "never live"} and factstats.can_leave(e)
                and factstats.streak(history.get(e.id, [])) >= factstats.LEAVE_AFTER):
            kind = "left"
        elif kinds != {"never live"} and held_on_request(e, why, demand):
            kind = "on request"
        elif kind == "request":
            kind = request_kind(why[0][1])
        out[kind] = out.get(kind, 0) + 1
    return out
