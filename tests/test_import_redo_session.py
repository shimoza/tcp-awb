"""His word of 2026-11-28 (Q-A of the UX review of 2026-11-28): an assistant session of the owner user, the desk,
may run `awb import CODE --redo [STAMP|N]` and `--redo-list`. No name is typed and the originals stay in the vault.
The work user stays refused; a redo with a file, a customer or the review stays refused in a session."""
from __future__ import annotations

import pytest

from awb import cli, config, importcmd
from tests.test_import import _copies, _files, owner_terminal, project  # noqa: F401  (fixtures)


def _two(home, project):  # noqa: F811
    _files(home.inbox, 2)
    assert importcmd.run(home, project.code, []) == 0
    return sorted(_copies(home))


def test_session_may_names_a_plain_redo_and_nothing_wider():
    may = importcmd.session_may
    assert may([], customer=None, review=False, redo=True, trusted=False) is True
    assert may([], customer=None, review=False, redo="2026-11-27-101500", trusted=False) is True
    assert may([], customer=None, review=False, redo=2, trusted=False) is True
    assert may(["a.md"], customer=None, review=False, redo=True, trusted=True) is False
    assert may([], customer=None, review=False, redo=True, trusted=True) is False
    assert may([], customer="new", review=False, redo=True, trusted=False) is False
    assert may([], customer=None, review=True, redo=True, trusted=False) is False
    assert may([], customer=None, review=False, redo=True, trusted=False, auto=True) is False


def test_the_desk_runs_a_redo_and_the_redo_list(home, project, monkeypatch, capsys):  # noqa: F811
    before = _two(home, project)
    monkeypatch.setenv("CLAUDECODE", "1")
    capsys.readouterr()
    assert cli.main(["import", project.code, "--redo-list"]) == 0
    listed = capsys.readouterr().out
    assert listed.startswith("1  ") and "2 file(s)" in listed
    assert cli.main(["import", project.code, "--redo"]) == 0
    out = capsys.readouterr().out
    assert "files taken: 2" in out and "replacing the earlier ones" in out
    assert sorted(_copies(home)) == before
    assert cli.main(["import", project.code, "--redo", "1"]) == 0


def test_the_work_user_stays_refused_for_both(home, project, monkeypatch, capsys):  # noqa: F811
    _two(home, project)
    monkeypatch.setattr(config, "is_work_user", lambda: True)
    capsys.readouterr()
    for argv in (["import", project.code, "--redo"], ["import", project.code, "--redo-list"]):
        assert cli.main(argv) == 2
        out, err = capsys.readouterr()
        assert (out + err).strip() == importcmd.hold_line(project.code)


@pytest.mark.parametrize("extra", [["--redo", "--review"], ["--redo", "--customer", "new"]])
def test_a_redo_with_the_review_or_a_customer_stays_refused_in_a_session(home, project, monkeypatch, capsys,  # noqa: F811
                                                                         extra):
    _two(home, project)
    monkeypatch.setenv("CLAUDECODE", "1")
    capsys.readouterr()
    assert cli.main(["import", project.code, *extra]) == 2
    out, err = capsys.readouterr()
    assert (out + err).strip() == importcmd.hold_line(project.code)
