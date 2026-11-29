"""`awb wipe-learn show [ID...]`, the owner's command: the value of each waiting review row of the wipe learning loop
(awb/wipelearn.py) and the line of the original around it, to his own terminal only. Loaded by name from
`awb.wipelearn.main`, so no unit reaches the readers it uses. Nothing is written anywhere."""
from __future__ import annotations

import re
import sys
from pathlib import Path

from awb import config, wipelearn


SHOW_REFUSED = ("awb wipe-learn show: refused; it runs only as the owner, outside an assistant session and to his own "
                "terminal (never to a pipe or a file)")
SHOW_WIDTH = 60


def _mark_line(text: str, value: str, width: int = SHOW_WIDTH) -> str | None:
    """About `width` characters of `text` around the first place of `value` (any case, any run of white space), on
    one line, the value marked >>like this<<; None when the text does not carry it."""
    words = [re.escape(w) for w in value.split()]
    if not words:
        return None
    m = re.search(r"\s+".join(words), text, re.IGNORECASE)
    if m is None:
        return None
    side = max(0, (width - (m.end() - m.start())) // 2)
    before = re.sub(r"\s+", " ", text[max(0, m.start() - side):m.start()])
    after = re.sub(r"\s+", " ", text[m.end():m.end() + side])
    return "%s>>%s<<%s" % (before.lstrip(), m.group(0), after.rstrip())


class Originals:
    """The texts of the originals one call needs, each original copied out of the vault and read with the readers of
    the intake once, whatever the number of rows that stand in it (before 2026-11-29 every row read every private
    report of its customer and its original again). In memory for the call only."""

    def __init__(self, p: config.Paths, reports: wipelearn.Reports | None = None):
        self.p = p
        self.reports = reports or wipelearn.Reports(p)
        self._texts: dict[tuple[str, str], list[str] | None] = {}

    def texts(self, customer: str, file_id: str) -> list[str] | None:
        key = (customer, file_id)
        if key not in self._texts:
            self._texts[key] = self._read(customer, file_id)
        return self._texts[key]

    def _read(self, customer: str, file_id: str) -> list[str] | None:
        import shutil
        import tempfile

        from awb import candidates, extract
        from awb import intake as _intake

        original = next((o for _, rows, _ in candidates.import_rows(self.p, customer, read=self.reports.text)
                         for fid, o in rows if fid == file_id), None)
        if original is None:
            return None
        config.make_dir(self.p.vault / "tmp", 0o700)
        tmp = Path(tempfile.mkdtemp(prefix="wipe-show-", dir=self.p.vault / "tmp"))
        try:
            with extract.temp_root(self.p.vault / "tmp"):
                ex = extract.extract(candidates.copy_out(self.p, original, tmp))
            return [t for _, part in _intake._walk(ex, file_id) for t in (part.text, part.detect_text) if t]
        except Exception:  # noqa: BLE001 - a file the readers cannot open again shows no line, the value still shows
            return None
        finally:
            shutil.rmtree(tmp, ignore_errors=True)

    def line(self, customer: str, file_id: str, value: str) -> str | None:
        """The line of the original around `value`, None when the original or the value in it is not found."""
        for text in self.texts(customer, file_id) or ():
            line = _mark_line(text, value)
            if line:
                return line
        return None


def row_view(p: config.Paths, row: list[str], originals: Originals) -> tuple[str | None, str | None]:
    """(value, line of the original around it) of one review row; None for what is not found. The owner's terminal
    (`show`) and the owner console (awb/tcp/web/wipe_review.py) use it. Nothing is written."""
    value = originals.reports.value(row)
    if value is None:
        return None, None
    return value, originals.line(row[2], row[3], value) if row[3] != "-" else None


def show(p: config.Paths, ids=(), tty: bool | None = None) -> list[str]:
    """`awb wipe-learn show [ID...]`: per waiting row (or per row named) its id, its value read from the private
    report (digest check, as `accept` does) and the line of the original around it. For the owner's own terminal
    only: refused as the work user, inside an assistant session and when stdout is no terminal (`tty` is for the
    tests). The lines are returned for printing, nothing is written anywhere."""
    from awb import vault

    if tty is None:
        tty = sys.stdout.isatty()
    if config.is_work_user() or vault.in_assistant_session() or not tty:
        raise wipelearn.LearnError(SHOW_REFUSED.split(": ", 1)[1])
    rows = wipelearn._read_rows(wipelearn.review_file(p), wipelearn._RW)
    if ids:
        by_id = {r[0]: r for r in rows}
        chosen = [(i, by_id.get(i)) for i in ids]
    else:
        chosen = [(r[0], r) for r in rows if r[1] == wipelearn.WAITING]
    originals = Originals(p)
    out = []
    for i, row in chosen:
        if row is None:
            out.append("%s: no such review row" % i)
            continue
        value, line = row_view(p, row, originals)
        if value is None:
            out.append("%s: the value is no longer in the private report" % i)
            continue
        out.append("%s %s \"%s\"\n    %s" % (i, row[1], value, line or "(no line of the original found)"))
    return out or ["no review row waits"]
