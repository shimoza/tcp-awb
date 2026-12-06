"""The review of the cross-check candidates (awb/crosscheck.py, docs/pii-crosscheck.md) on the owner console.

The owner sees the open candidates with codes only, the line of the anonymised copy of each row fetched for that row
alone with the flagged words marked, ticks "live customer data" on the rows that are, and one button (Apply) confirms
the ticked rows through the confirm path of the command (a person, company or place becomes a register form the name
finder wipes from the next import on, another kind a pattern for the calibration pack) and refuses every other row
the page listed, which makes its words a standing exception the next run drops. Served by the materials service
(awb/tcp/web/materials_api.py: the owner user, the vault, the outbox readable) behind the gateway's owner host:

    GET  /api/owner/crosscheck          the open candidates (id, found, code, file, line, start, end, kind, model)
                                        and the counts by state: codes and numbers only
    GET  /api/owner/crosscheck/line     ?id=XC-0001: the line of the copy, cut around the flagged words, with the
                                        words apart (before, words, after), read from the outbox for this answer alone
    POST /api/owner/crosscheck/apply    {"confirm": [ids], "refuse": [ids]}: the decision, at once; the answer has
                                        the count of confirmed rows, of new exceptions and the outcome of every row

A line is never kept: not in this process after the answer, not in a file, a log, the ledger or the owner status,
and every answer carries Cache-Control no-store (the gateway adds it as well). Nothing is decided that the page did
not send, so a candidate a run added after the page opened waits. confirm is refused when this service runs as the
work user or inside an assistant session, as on the terminal.
"""
from __future__ import annotations

import re
import threading

from awb import config, crosscheck

ROWS = "/api/owner/crosscheck"
LINE = "/api/owner/crosscheck/line"
APPLY = "/api/owner/crosscheck/apply"
PATHS = (ROWS, LINE, APPLY)
ID_RE = re.compile(r"XC-\d{4,6}")
MAX_IDS = 500
BODY_MAX = 32768
AROUND = 120
"""The characters of the line shown before and after the flagged words."""
ROW_KEYS = ("id", "found", "code", "file", "line", "start", "end", "kind", "model")
NO_ROW = "No such open candidate."
CHANGED = "The copy changed since the finding. The next run finds the words again if they are still there."
NOT_OWNER = "Confirm is the owner's. This service does not run as the owner."
BUSY = "A decision runs already. Wait for its result."


class Refused(Exception):
    def __init__(self, status: int, message: str):
        super().__init__(message)
        self.status = status


def ids_of(data, key: str) -> list[str]:
    got = data.get(key, [])
    if not isinstance(got, list) or len(got) > MAX_IDS or not all(isinstance(i, str) and ID_RE.fullmatch(i)
                                                                  for i in got):
        raise Refused(400, "Invalid decision.")
    return list(dict.fromkeys(got))


def _row(r: list[str]) -> dict:
    out = dict(zip(ROW_KEYS, r[:9]))
    for k in ("line", "start", "end"):
        out[k] = int(out[k])
    return out


class Review:
    """The console's review: one decision at a time, the counts of the last one kept in memory."""

    def __init__(self, p: config.Paths | None = None):
        self.p = p or config.paths()
        self.lock = threading.Lock()
        self.last: dict | None = None

    def _open(self) -> list[list[str]]:
        return [r for r in crosscheck.findings(self.p) if r[9] == crosscheck.CANDIDATE and ID_RE.fullmatch(r[0])]

    def rows(self) -> dict:
        try:
            open_rows = self._open()
            counts = crosscheck.counts(self.p)
        except crosscheck.CrossError:
            raise Refused(503, "The cross-check log cannot be read.") from None
        with self.lock:
            last = self.last
        return {"rows": [_row(r) for r in open_rows], "count": len(open_rows), "counts": counts, "last": last}

    def line(self, row_id: str) -> dict:
        """The line of one open candidate, cut to AROUND characters on each side of the words."""
        if not ID_RE.fullmatch(row_id or ""):
            raise Refused(400, "Invalid row id.")
        r = next((x for x in self._open() if x[0] == row_id), None)
        if r is None:
            raise Refused(404, NO_ROW)
        try:
            text, start, end = crosscheck.line_of(self.p, r)
        except crosscheck.CrossError:
            raise Refused(409, CHANGED) from None
        lo = max(0, start - 1 - AROUND)
        hi = min(len(text), end + AROUND)
        return {"id": row_id, "before": ("..." if lo else "") + text[lo:start - 1], "words": text[start - 1:end],
                "after": text[end:hi] + ("..." if hi < len(text) else "")}

    def apply(self, data) -> dict:
        if not isinstance(data, dict) or set(data) - {"confirm", "refuse"}:
            raise Refused(400, "Invalid decision.")
        confirm, refuse = ids_of(data, "confirm"), ids_of(data, "refuse")
        if set(confirm) & set(refuse) or not (confirm or refuse):
            raise Refused(400, "Invalid decision.")
        if confirm and not crosscheck.owner_may_confirm():
            raise Refused(403, NOT_OWNER)
        if not self.lock.acquire(blocking=False):
            raise Refused(409, BUSY)
        try:
            got = []
            try:
                if confirm:
                    got += crosscheck.decide(self.p, confirm, accept=True)
                if refuse:
                    got += crosscheck.decide(self.p, refuse, accept=False)
            except crosscheck.CrossError as err:
                raise Refused(503, "The decision failed: %s." % str(err).rstrip(".")) from None
            confirmed = sum(1 for _, o in got if o.startswith("confirmed"))
            excepted = sum(1 for _, o in got if o == crosscheck.REFUSED_EXCEPTION)
            refused = sum(1 for _, o in got if o.startswith("refused"))
            held = len(got) - confirmed - refused
            self.last = {"confirmed": confirmed, "exceptions": excepted, "refused": refused, "held": held}
            return {**self.last, "results": [{"id": i, "outcome": o} for i, o in got]}
        finally:
            self.lock.release()
