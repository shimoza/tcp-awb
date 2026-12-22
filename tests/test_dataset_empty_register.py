"""The exits that ask the register refuse one that holds no form (awb/kb.py, awb/tcp/dataset.py).

A register that loads and holds no active form checks no name: the exit of the facts, the scan of a dataset folder
and the dataset build say so and build nothing. Every name is invented (tests/fixtures.py)."""
from __future__ import annotations

import pytest

from awb import cli, kb
from awb import register as reg
from awb.tcp import dataset
from tests.test_dataset import S_OBS, facts, live, new  # noqa: F401 (fixtures)
from tests.test_dataset_lookback import release


def empty(home) -> None:
    reg.save(home.register, [])


def test_the_exit_of_the_facts_refuses_a_register_without_a_form(home, facts):  # noqa: F811
    entries = kb.load()
    assert entries and kb.exit_reasons(entries, home.register)[0]          # the fixture register: the exit runs
    empty(home)
    with pytest.raises(kb.KBError, match="the register holds no form, names cannot be checked"):
        kb.exit_reasons(entries, home.register)


def test_a_register_with_retired_forms_only_is_refused_too(home):
    rows = [reg.Entry(e.code, e.kind, e.form, e.added, "retired") for e in reg.load(home.register)]
    reg.save(home.register, rows)
    with pytest.raises(kb.KBError, match="holds no form"):
        kb._require_register(home.register)


def test_the_scan_of_a_dataset_folder_refuses_it(home, tmp_path):
    f = tmp_path / "facts.md"
    f.write_text("A clean line.\n", encoding="utf-8")
    assert dataset.scan_people([f], [], home.register) == []
    empty(home)
    with pytest.raises(dataset.DatasetError, match="the name check cannot run"):
        dataset.scan_people([f], [], home.register)


def test_the_build_fails_on_a_register_without_a_form(home, facts, tmp_path, capsys):  # noqa: F811
    release(home, tmp_path / "ds")
    empty(home)
    assert cli.main(["dataset", "build", "--out", str(tmp_path / "ds"), "--date", "2026-10-15"]) != 0
    said = "".join(capsys.readouterr())
    assert "the register holds no form" in said or "the name check cannot run" in said
    assert not (tmp_path / "ds" / "tcp-facts-2026-10-15").exists()
