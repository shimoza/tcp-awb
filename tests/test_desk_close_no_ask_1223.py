"""`awb desk close` of a handle that names no ask said "the development answer cannot be stored" (bug hunt of
2026-12-23): a fault of the storage, of the wrong kind of ask, for a mistyped handle. It now says that there is no
such desk ask and which command lists them."""
from __future__ import annotations

from awb import cli
from tests.test_desk_ask import ask, world  # noqa: F401 (fixture)


def test_a_handle_that_is_no_ask_is_said_as_that(world, capsys, monkeypatch):  # noqa: F811
    from awb import config

    first = ask(world)
    handle = first.name[:-3]
    missing = handle[:-1] + ("9" if handle[-1] != "9" else "8")
    capsys.readouterr()
    monkeypatch.setattr(config, "is_work_user", lambda: False)
    assert cli.main(["desk", "close", missing, "--note", "both records are in"]) == 2
    err = capsys.readouterr().err
    assert "no desk ask %s: awb desk list lists the asks" % missing in err
    assert "cannot be stored" not in err and first.exists()
