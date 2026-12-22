"""`awb gate --selftest` proves that the register of the host holds a form (awb/gate.py).

A register that loads and holds no active form checks no name: the selftest fails on it with one fixed line. The
fixture register and invented names only."""
from __future__ import annotations

from awb import gate, register
from tests import fixtures


def test_a_register_with_its_header_and_no_form_fails_the_selftest(tmp_path, capsys):
    reg = tmp_path / "register.tsv"
    register.save(reg, [])
    assert gate.selftest(reg) == [gate.NO_FORM]
    assert gate.main(["--selftest", "--register", str(reg)]) == 1
    assert capsys.readouterr().out == "selftest failed: %s\n" % gate.NO_FORM


def test_a_register_with_retired_forms_only_fails_it_too(tmp_path):
    reg = tmp_path / "register.tsv"
    register.save(reg, [register.Entry(fixtures.ORG_CODE, "ORG", fixtures.SELFTEST_FORM, "2026-09-22",
                                       "retired")])
    assert gate.selftest(reg) == [gate.NO_FORM]


def test_a_register_with_one_form_passes(tmp_path, register_path):
    reg = tmp_path / "register.tsv"
    register.save(reg, [register.Entry(fixtures.ORG_CODE, "ORG", fixtures.SELFTEST_FORM, "2026-09-22",
                                       "active")])
    assert gate.selftest(reg) == []
    assert gate.selftest(register_path) == []
    assert gate.selftest(None) == []
    assert gate.selftest(tmp_path / "none" / "register.tsv") == []      # no register here: the daemon's question
