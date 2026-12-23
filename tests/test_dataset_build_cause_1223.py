"""`awb dataset build` said "the dataset build failed (KBError)" and nothing more (bug hunt of 2026-12-23): the
class of the error, no cause and no next step, while the knowledge base had said which entry or which file. The
text of a knowledge base, register or gate error carries no value by its own rule, so the line now holds it. An
operating system error says its cause the same way as every command (awb/oserr.py)."""
from __future__ import annotations

import errno
import os

import pytest

from awb import gate, kb
from awb import register as reg
from awb.tcp import dataset
from tests.test_dataset import TODAY, facts, live  # noqa: F401 (fixtures)


def _fails_with(monkeypatch, err) -> None:
    def broken(*a, **k):
        raise err
    monkeypatch.setattr(dataset, "_build", broken)


@pytest.mark.parametrize("err, said", [
    (kb.KBError("entry 2026-10-01-ab12 has no grade"), "KBError: entry 2026-10-01-ab12 has no grade"),
    (reg.RegisterError("line 4: three fields expected"), "RegisterError: line 4: three fields expected"),
    (gate.GateError("git diff failed"), "GateError: git diff failed"),
])
def test_the_build_says_what_the_knowledge_base_the_register_or_the_gate_said(home, facts, monkeypatch, tmp_path,  # noqa: F811
                                                                             err, said):
    _fails_with(monkeypatch, err)
    with pytest.raises(dataset.DatasetError) as caught:
        dataset.build(home, out=tmp_path / "out", today=TODAY, live=False)
    assert str(caught.value) == "the dataset build failed (%s); no replacement was published" % said


def test_an_operating_system_error_says_its_cause_and_no_file_name(home, facts, monkeypatch, tmp_path):  # noqa: F811
    _fails_with(monkeypatch, OSError(errno.ENOSPC, os.strerror(errno.ENOSPC), str(tmp_path / "a name.jsonl")))
    with pytest.raises(dataset.DatasetError) as caught:
        dataset.build(home, out=tmp_path / "out", today=TODAY, live=False)
    assert "OSError (operating system error): " in str(caught.value) and "the disk is full" in str(caught.value)
    assert "a name" not in str(caught.value)


def test_another_error_keeps_its_class_only(home, facts, monkeypatch, tmp_path):  # noqa: F811
    _fails_with(monkeypatch, ValueError("a value that was found"))
    with pytest.raises(dataset.DatasetError) as caught:
        dataset.build(home, out=tmp_path / "out", today=TODAY, live=False)
    assert str(caught.value) == "the dataset build failed (ValueError); no replacement was published"
