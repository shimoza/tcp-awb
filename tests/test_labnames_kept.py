"""The owner's side keeps a copy of the list of resource names and notices a list that lost names
(labnames.load_kept). The list lies in the shared folder, where every session reads and adds; rows are only added,
so a shorter list is a lost input, not a clean answer."""
from __future__ import annotations

import os
import stat

import pytest

from awb import config, kb, labnames

NAME = "Qwxzv-Summit-Host"
OTHER = "Qwxzv-Harbor-Node"


@pytest.fixture
def listed(home):
    (home.shared / "tenants").mkdir(parents=True, exist_ok=True)
    assert labnames.add([(NAME, "test-1", "tcp-q7m4", "2026-12-01"), (OTHER, "test-1", "tcp-q7m4", "2026-12-02")],
                        home) == 2
    return home


def test_the_first_load_keeps_a_copy_for_the_owner_alone(listed):
    names = labnames.load_kept(listed)
    assert names.count("the server %s answered" % NAME) == 1
    kept = listed.vault / labnames.KEPT
    assert stat.S_IMODE(os.stat(kept).st_mode) == 0o600
    assert NAME in kept.read_text(encoding="utf-8") and OTHER in kept.read_text(encoding="utf-8")


@pytest.mark.parametrize("loss", ["gone", "empty", "one row"])
def test_a_list_that_lost_names_stops_once_and_gets_them_back(listed, loss):
    labnames.load_kept(listed)
    path = labnames.path_of(listed)
    if loss == "gone":
        path.unlink()
    elif loss == "empty":
        path.write_text("", encoding="utf-8")
    else:
        path.write_text(path.read_text(encoding="utf-8").splitlines()[1] + "\n", encoding="utf-8")
    with pytest.raises(labnames.LabNamesError) as err:
        labnames.load_kept(listed)
    assert "lost %d name(s)" % (1 if loss == "one row" else 2) in str(err.value)
    assert NAME not in str(err.value) and OTHER not in str(err.value)
    names = labnames.load_kept(listed)                      # the next run has the whole list again
    assert names.count(NAME) == 1 and names.count(OTHER) == 1


def test_new_names_grow_the_copy_and_raise_nothing(listed):
    labnames.load_kept(listed)
    labnames.add([("Qwxzv-Delta-Gate", "test-1", "tcp-q7m4", "2026-12-03")], listed)
    assert len(labnames.load_kept(listed)) == 3
    assert "Qwxzv-Delta-Gate" in (listed.vault / labnames.KEPT).read_text(encoding="utf-8")


def test_the_work_side_reads_the_list_as_before_and_keeps_no_copy(listed, monkeypatch):
    monkeypatch.setattr(config, "is_work_user", lambda: True)
    assert len(labnames.load_kept(listed)) == 2
    assert not (listed.vault / labnames.KEPT).exists()


def test_a_copy_that_cannot_be_written_is_no_clean_answer(listed):
    (listed.vault / labnames.KEPT).mkdir()
    with pytest.raises(labnames.LabNamesError):
        labnames.load_kept(listed)


def test_the_check_of_a_fact_reads_through_the_kept_copy(listed, monkeypatch):
    monkeypatch.setattr(config, "paths", lambda: listed)
    assert kb.resource_name_problems("the name %s works" % NAME, "live call")
    labnames.path_of(listed).unlink()
    with pytest.raises(kb.KBError) as err:
        kb.resource_name_problems("the name %s works" % NAME, "live call")
    assert "lost 2 name(s)" in str(err.value)
