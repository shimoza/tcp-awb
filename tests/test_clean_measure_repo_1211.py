"""awb clean measure on an install by pip finds the wipe pack in an unpacked copy of the repository named by AWB_REPO
(2026-12-11): the wheel carries no calibration/ and no tests/fixtures.py."""
from pathlib import Path

import pytest

from awb import cleanlm


def test_awb_repo_names_the_folder_of_the_pack(tmp_path, monkeypatch):
    monkeypatch.setenv(cleanlm.REPO_ENV, str(tmp_path))
    assert cleanlm.pack_dir() == tmp_path / "calibration" / "redteam" / "wipe"


def test_without_awb_repo_the_pack_is_the_one_beside_the_rules(monkeypatch):
    monkeypatch.delenv(cleanlm.REPO_ENV, raising=False)
    assert cleanlm.pack_dir() == Path(__file__).resolve().parent.parent / "calibration" / "redteam" / "wipe"


def test_a_missing_pack_names_the_zip_and_the_variable(tmp_path, monkeypatch):
    monkeypatch.setenv(cleanlm.REPO_ENV, str(tmp_path))
    with pytest.raises(cleanlm.LLMError) as err:
        cleanlm.measure(say=lambda *_: None)
    assert "AWB_REPO" in str(err.value) and "main.zip" in str(err.value)
