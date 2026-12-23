"""`awb dev settle HANDLE` said "the development ask cannot be settled" for a handle that names no ask, the same
text as for a file that cannot be written: a mistyped number looked like a fault of the Workbench (bug hunt of
2026-12-23)."""
from __future__ import annotations

from awb import cli, devask
from tests.test_close_the_loops import asks, new_ask  # noqa: F401


def test_a_handle_that_names_no_ask_says_so_and_names_the_list(asks, capsys):
    _, pr = asks
    real = new_ask(asks)
    missing = real.stem.rsplit("-", 1)[0] + "-77"
    capsys.readouterr()
    assert cli.main(["dev", "settle", missing]) == 2
    err = capsys.readouterr().err
    assert "no development ask %s" % missing in err and "awb dev status --all" in err
    assert "cannot be settled" not in err
    assert devask.read(real)["state"] == "open"
    assert cli.main(["dev", "status", "--all"]) == 0 and real.stem in capsys.readouterr().out
