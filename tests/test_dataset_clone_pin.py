"""Every git and gh call of the dataset publish stands in the folder that was checked (dataset._pin_clone).

The clone of the public repository lies in a folder the work user may write. The call opens the clone without
following a link, checks owner and mode on the descriptor and runs the program there, so the name may point
elsewhere by then and the program still stands in the checked folder."""
from __future__ import annotations

import os
import shutil
import subprocess

import pytest

from awb.tcp import dataset


def repo(path, marker: str):
    subprocess.run(["git", "init", "-q", str(path)], check=True)
    subprocess.run(["git", "-C", str(path), "config", "marker.name", marker], check=True)
    os.chmod(path, 0o755)
    os.chmod(path / ".git", 0o755)
    return path


def marker(clone) -> str:
    return dataset._run(dataset._git(clone, "config", "--get", "marker.name"), cwd=clone).stdout.strip()


def test_a_call_reads_the_clone(tmp_path):
    assert marker(repo(tmp_path / "tcp-facts.git", "first")) == "first"


def test_the_program_stands_in_the_checked_folder_when_the_name_moves(tmp_path, monkeypatch):
    clone = repo(tmp_path / "tcp-facts.git", "first")
    other = repo(tmp_path / "other", "second")
    real = subprocess.run

    def moved(args, **kw):
        os.rename(clone, tmp_path / "away")
        os.rename(other, clone)
        return real(args, **kw)

    monkeypatch.setattr(dataset.subprocess, "run", moved)
    assert marker(clone) == "first"


@pytest.mark.parametrize("spoil", ["link", "group-writable", "git-writable", "no-git", "git-link"])
def test_a_clone_that_is_not_the_users_alone_is_refused_at_every_call(tmp_path, spoil):
    clone = repo(tmp_path / "tcp-facts.git", "first")
    if spoil == "link":
        os.rename(clone, tmp_path / "real")
        clone.symlink_to(tmp_path / "real")
    elif spoil == "group-writable":
        os.chmod(clone, 0o775)
    elif spoil == "git-writable":
        os.chmod(clone / ".git", 0o757)
    elif spoil == "no-git":
        shutil.rmtree(clone / ".git")
    else:
        os.rename(clone / ".git", tmp_path / "git")
        (clone / ".git").symlink_to(tmp_path / "git")
    with pytest.raises(dataset.DatasetError) as err:
        marker(clone)
    assert str(tmp_path) not in str(err.value)
    assert ("not yours alone" in str(err.value)) == (spoil != "no-git")     # no repository: git says so itself


def test_a_folder_without_a_repository_never_reads_one_above_it(tmp_path):
    above = repo(tmp_path / "above", "above")
    inner = above / "tcp-facts.git"
    inner.mkdir(mode=0o755)
    with pytest.raises(dataset.DatasetError) as err:
        marker(inner)
    assert "failed (exit" in str(err.value)


def test_another_users_folder_is_refused(tmp_path, monkeypatch):
    clone = repo(tmp_path / "tcp-facts.git", "first")
    monkeypatch.setattr(dataset.os, "geteuid", lambda: os.getuid() + 1)
    with pytest.raises(dataset.DatasetError):
        marker(clone)


def test_release_dates_reads_no_folder_that_fails_the_check(tmp_path, monkeypatch):
    clone = repo(tmp_path / "tcp-facts.git", "first")
    os.chmod(clone, 0o777)
    monkeypatch.setattr(dataset, "clone_dir", lambda p: clone)
    assert dataset.release_dates(None, "2026-12-22") is None
