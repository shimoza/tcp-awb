"""One stamp per import (bug hunt of 2026-12-23, I1). Two imports of one customer in the same second (the clean
group and the plain group of `awb import --auto` run back to back) got the private reports STAMP.md and STAMP-2.md,
while the intake log, the kept public report, the board step and the retry all carried the plain STAMP: `--redo
STAMP` took the other import and `--redo STAMP-2` was refused by the parser. The second import now takes the next
free second, so the report, the log and `--redo` name one import by one stamp. A report an older release named
STAMP-2.md stays readable and can be named in --redo."""
from __future__ import annotations

from datetime import datetime

import pytest

from awb import importcmd, importfail, intake
from tests import fixtures as fx

AT = datetime(2026, 12, 23, 16, 29, 42)
STAMP = "2026-12-23-162942"


class _Frozen(datetime):
    @classmethod
    def now(cls, tz=None):
        return AT


def _two_imports(home, monkeypatch):
    monkeypatch.setattr(intake, "datetime", _Frozen)
    home.inbox.mkdir(parents=True, exist_ok=True)
    out = []
    for name in ("first.txt", "second.txt"):
        f = home.inbox / name
        f.write_text("A note about the %s cluster.\n" % name[:-4], encoding="utf-8")
        out.append(intake.run([f], fx.CUSTOMER_CODE, home, trusted=True))
    return out


def test_two_imports_of_one_second_get_two_stamps_shared_by_report_log_and_redo(home, register_path, monkeypatch):
    a, b = _two_imports(home, monkeypatch)
    assert (a.stamp, b.stamp) == (STAMP, "2026-12-23-162943")
    names = sorted(f.name.split(".", 1)[0] for f in (home.private_reports / fx.CUSTOMER_CODE).iterdir())
    assert names == [a.stamp, b.stamp]                                   # no STAMP-2 any more
    logged = {r["file"]: r["stamp"] for r in importfail.read(home, fx.CUSTOMER_CODE)}
    assert sorted(set(logged.values())) == [a.stamp, b.stamp]
    for res in (a, b):
        rows, _paths = importcmd._last_report(home, fx.CUSTOMER_CODE, res.stamp)
        assert [fid for fid, _ in rows] == sorted(res.states)
        assert all(logged[fid] == res.stamp for fid, _ in rows)
        assert (home.outbox / fx.CUSTOMER_CODE / (importfail.REPORT_STAMPED % res.stamp)).is_file()


def test_a_report_named_with_a_number_by_an_older_release_can_still_be_redone(home, register_path, monkeypatch):
    a, _b = _two_imports(home, monkeypatch)
    folder = home.private_reports / fx.CUSTOMER_CODE
    newest = max(folder.iterdir())
    old_name = folder / newest.name.replace("2026-12-23-162943", STAMP + "-2")
    newest.rename(old_name)
    assert importcmd.redo_choice(STAMP + "-2") == STAMP + "-2"
    rows, _ = importcmd._last_report(home, fx.CUSTOMER_CODE, STAMP + "-2")
    assert len(rows) == 1 and rows != importcmd._last_report(home, fx.CUSTOMER_CODE, STAMP)[0]
    assert any("  %s-2  " % STAMP in line for line in importcmd.redo_list(home, fx.CUSTOMER_CODE))
    with pytest.raises(ValueError):
        importcmd.redo_choice(STAMP + "-x")
