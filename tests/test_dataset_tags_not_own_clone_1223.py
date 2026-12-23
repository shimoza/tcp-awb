"""`awb dataset build` refuses when RELEASED.jsonl is missing although the clone holds release tags (2026-12-22).
The tags were asked from git through the pinned clone, which refuses a clone that is not this user's alone; the
refusal was read as "no clone", so for a build as the work user (the clone is the owner's) the guard never fired and
the build went through without its look back (bug hunt of 2026-12-23). The names of the tags are read from the
files of the clone then, with no git in a folder that is not one's own."""
from __future__ import annotations

import os
import subprocess
from datetime import date

import pytest

from awb import kbreview
from awb.tcp import dataset
from tests.test_dataset import S_OBS, facts, live, new  # noqa: F401

DAY = date(2026, 12, 21)
ENV = dict(os.environ, GIT_AUTHOR_NAME="box", GIT_AUTHOR_EMAIL="box@example.invalid",
           GIT_COMMITTER_NAME="box", GIT_COMMITTER_EMAIL="box@example.invalid",
           GIT_CONFIG_GLOBAL=os.devnull, GIT_CONFIG_SYSTEM=os.devnull)


def _clone(home, packed: bool = False):
    clone = dataset.clone_dir(home)
    clone.parent.mkdir(parents=True, exist_ok=True)
    subprocess.run(["git", "init", "-q", str(clone)], check=True, env=ENV)
    subprocess.run(["git", "-C", str(clone), "commit", "-q", "--allow-empty", "-m", "x"], check=True, env=ENV)
    for tag in ("2026-12-07", "2026-12-14", "not-a-date"):
        subprocess.run(["git", "-C", str(clone), "tag", tag], check=True, env=ENV)
    if packed:
        subprocess.run(["git", "-C", str(clone), "pack-refs", "--all"], check=True, env=ENV)
    return clone


def _not_mine(clone, monkeypatch) -> None:
    """The clone of the owner before the work user: another uid, written by nobody else. (A clone that others may
    write is no record at all: test_dataset_clone_pin.py.)"""
    for folder in (clone, clone / ".git"):
        os.chmod(folder, 0o755)
    other = os.geteuid() + 1
    monkeypatch.setattr(dataset.os, "geteuid", lambda: other)
    with pytest.raises(dataset.DatasetError):
        dataset._pin_clone(clone)


@pytest.mark.parametrize("packed", [False, True], ids=["loose refs", "packed refs"])
def test_the_release_dates_of_a_clone_that_is_not_ones_own_are_read_from_its_files(home, packed, monkeypatch):
    clone = _clone(home, packed)
    assert dataset.release_dates(home, "2026-12-21") == ["2026-12-07", "2026-12-14", "2026-12-21"]
    _not_mine(clone, monkeypatch)
    assert dataset.release_dates(home, "2026-12-21") == ["2026-12-07", "2026-12-14", "2026-12-21"]


def test_the_build_refuses_a_lost_record_also_before_a_clone_that_is_not_its_own(home, facts, monkeypatch):
    _not_mine(_clone(home), monkeypatch)
    with pytest.raises(dataset.DatasetError) as err:
        dataset.build(home, today=DAY)
    assert "%s is missing although 2 release(s) are public (the newest 2026-12-14)" % kbreview.RELEASED \
        in str(err.value)


def test_tags_that_cannot_be_read_at_all_stop_the_build_and_never_read_as_no_release(home, facts, monkeypatch):
    clone = _clone(home)
    _not_mine(clone, monkeypatch)
    assert not dataset.tags_unread(home)
    monkeypatch.setattr(dataset, "_tag_names", lambda clone: None)
    assert dataset.release_dates(home, "2026-12-21") is None            # the README names no count then
    assert dataset.tags_unread(home)
    with pytest.raises(dataset.DatasetError, match="release tags of the clone .* cannot be read"):
        dataset.build(home, today=DAY)


def test_no_clone_is_the_state_before_the_first_release(home):
    assert dataset.release_dates(home, "2026-12-21") is None and not dataset.tags_unread(home)
    assert dataset._tag_names(home.shared / "nothing-here") is None


def test_a_clone_others_may_write_names_no_release(home):
    clone = _clone(home)
    for folder in (clone, clone / ".git"):
        os.chmod(folder, 0o755)
    assert dataset._tag_names(clone) == ["2026-12-07", "2026-12-14", "not-a-date"]
    os.chmod(clone / ".git", 0o775)
    assert dataset._tag_names(clone) is None and dataset.release_dates(home, "2026-12-21") is None
    assert dataset.tags_unread(home)                                    # so a build says it and never reads "none"
