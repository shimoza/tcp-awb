"""The review queue of the wipe learning loop (awb/wipelearn.py) on the owner console, the owner's word of 2026-11-29.

The owner sees the waiting rows, clicks only the rows that are real names or must stay wiped, and one button
("confirm the rest") refuses the marked rows and accepts every other row the page listed, the accepted values through
the calibration pack in one run. Served by the materials service (awb/tcp/web/materials_api.py: the owner user, the
vault, the readers of the intake) behind the gateway's owner host:

    GET  /api/owner/wipe-review          the waiting rows (id, customer, projects, file, token, rule, reason, day,
                                         stamp of the import), grouped per project and import, newest first, with a
                                         count, and the last decision (running, results per row): codes and fixed
                                         words only
    GET  /api/owner/wipe-review/value    ?id=WL-0001: the value of one waiting row and the line of the original
                                         around it, read from the vault for this request alone
    POST /api/owner/wipe-review/decide   {"refuse": [ids], "accept": [ids]}: the decision runs in a thread, the page
                                         asks GET /api/owner/wipe-review until it is no longer running

A value is never kept: not in this process after the answer, not in a file, a log, the ledger or the owner status,
and every answer carries Cache-Control no-store (the gateway adds it as well). Nothing is accepted that the page did
not send in `accept`, so a row an import added after the page opened waits. There is no timer. A refused row only
closes in the queue; the name register is never touched.
"""
from __future__ import annotations

import re
import threading

from awb import config, projects, wipelearn, wipelearn_show
from awb.tcp import unread

ROWS = "/api/owner/wipe-review"
VALUE = "/api/owner/wipe-review/value"
DECIDE = "/api/owner/wipe-review/decide"
PATHS = (ROWS, VALUE, DECIDE)
ID_RE = re.compile(r"WL-\d{4,6}")
MAX_IDS = 500
KINDS = ("learned", "refused-pack", "refused-owner", "waiting", "none")
"""The result of a row: learned, refused by the pack, refused by the owner, left waiting (the text says why), no such
row or decided before."""
BUSY = "A decision runs already. Wait for its result."
NO_ROW = "No such waiting row."


UNREADABLE = "The review queue cannot be read."


class Refused(Exception):
    def __init__(self, status: int, message: str):
        super().__init__(message)
        self.status = status


def _projects_of(p: config.Paths) -> dict[str, list[str]]:
    """customer code -> the codes of its projects; a project without a customer under its own code."""
    out: dict[str, list[str]] = {}
    for pr in projects.load(p):
        key = pr.code if pr.customer == projects.NO_CUSTOMER else pr.customer
        out.setdefault(key, []).append(pr.code)
    return out


def ids_of(data, key: str) -> list[str]:
    """The ids of one side of a decision, checked: a list of WL-NNNN, at most MAX_IDS."""
    got = data.get(key, [])
    if not isinstance(got, list) or len(got) > MAX_IDS or not all(isinstance(i, str) and ID_RE.fullmatch(i)
                                                                  for i in got):
        raise Refused(400, "Invalid decision.")
    return list(dict.fromkeys(got))


class Review:
    """The state of the console's review: one decision at a time, its results kept in memory (codes and fixed
    words only) until the next one."""

    def __init__(self, p: config.Paths | None = None, run=None):
        self.p = p or config.paths()
        self.lock = threading.Lock()
        self.running = False
        self.results: list[dict] = []
        self.run = run or wipelearn.review
        self.thread: threading.Thread | None = None

    def rows(self) -> dict:
        """The waiting rows (everything the imports left since the last decision), each with the stamp of the import
        that took its file, and the groups per customer and import, newest import first, with their count."""
        # the state first: a decision that ends while the rows are read leaves an answer that says running, never
        # one that calls it ended and still lists its rows as waiting
        with self.lock:
            running, results = self.running, list(self.results)
        try:
            unread._wipe_learn(self.p, {})
        except Exception:  # noqa: BLE001 - C10: a queue that cannot be read is never an empty one
            raise Refused(503, UNREADABLE) from None
        waiting = [r for r in wipelearn._read_rows(wipelearn.review_file(self.p), wipelearn._RW)
                   if r[1] == wipelearn.WAITING]
        owners = _projects_of(self.p) if waiting else {}
        reports = wipelearn.Reports(self.p)
        out, groups = [], {}
        for r in waiting:
            try:
                stamp = reports.report_for(r[2], r[3] if r[3] != "-" else None).name.split(".", 1)[0]
            except Exception:  # noqa: BLE001 - a row whose report is gone still shows, under no import
                stamp = "-"
            row = {"id": r[0], "customer": r[2], "projects": owners.get(r[2], []), "file": r[3], "token": r[4],
                   "rule": r[5], "reason": r[6], "day": r[8], "stamp": stamp}
            out.append(row)
            g = groups.setdefault((r[2], stamp), {"customer": r[2], "projects": row["projects"], "stamp": stamp,
                                                 "count": 0, "rows": []})
            g["count"] += 1
            g["rows"].append(r[0])
        order = sorted(groups.values(), key=lambda g: (g["stamp"] != "-", g["stamp"], g["customer"]), reverse=True)
        return {"rows": out, "groups": order, "running": running, "results": results}

    def value(self, row_id: str) -> dict:
        """The value of one waiting row and the line around it, read for this answer alone."""
        if not ID_RE.fullmatch(row_id or ""):
            raise Refused(400, "Invalid row id.")
        row = next((r for r in wipelearn._read_rows(wipelearn.review_file(self.p), wipelearn._RW)
                    if r[0] == row_id and r[1] == wipelearn.WAITING), None)
        if row is None:
            raise Refused(404, NO_ROW)
        value, line = wipelearn_show.row_view(self.p, row, wipelearn_show.Originals(self.p))
        return {"id": row_id, "value": value, "line": line}

    def decide(self, data) -> dict:
        if not isinstance(data, dict) or set(data) - {"refuse", "accept"}:
            raise Refused(400, "Invalid decision.")
        refuse, accept = ids_of(data, "refuse"), ids_of(data, "accept")
        if set(refuse) & set(accept) or not (refuse or accept):
            raise Refused(400, "Invalid decision.")
        with self.lock:
            if self.running:
                raise Refused(409, BUSY)
            self.running, self.results = True, []
        self.thread = threading.Thread(target=self._work, args=(refuse, accept), daemon=True)
        self.thread.start()
        return {"started": True, "refuse": len(refuse), "accept": len(accept)}

    def _work(self, refuse, accept) -> None:
        try:
            got = [{"id": i, "kind": kind, "text": text} for i, kind, text in self.run(self.p, refuse, accept)]
        except Exception as err:  # noqa: BLE001 - the page shows that the decision failed, never a message
            got = [{"id": i, "kind": "waiting", "text": "the decision failed (%s), left waiting" % type(err).__name__}
                   for i in list(refuse) + list(accept)]
        with self.lock:
            self.results, self.running = got, False
