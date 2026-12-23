"""Ask 2026-12-23-tcp-x7k2-1: `awb images release` said only that the manifest cannot be read. A machine without a vault
(his laptop, where awb clean is on the PATH) gave the same line as a damaged manifest."""
from __future__ import annotations

import shutil

import pytest

from awb import images
from tests import fixtures as fx

CUST, FID = fx.CUSTOMER_CODE, "F-AB2C"


def _release(capsys):
    code = images.main(["release", CUST, FID, "--all"])
    return code, capsys.readouterr().err


def test_a_machine_without_a_vault_says_where_the_command_runs(home, capsys):
    shutil.rmtree(home.vault)
    for argv in (["release", CUST, FID, "--all"], ["list"]):
        assert images.main(argv) == 1
        err = capsys.readouterr().err
        assert "this machine holds no vault" in err and "Workbench host" in err and str(home.vault) not in err


def test_each_cause_has_its_own_line_with_the_file_id_and_no_path(home, capsys, monkeypatch):
    where = images.folder(home, CUST, FID)
    assert _release(capsys) == (1, "awb images: no picture of %s is held under this customer code\n" % FID)
    where.mkdir(parents=True)
    (where / images.MANIFEST).write_text("{ cut", encoding="utf-8")
    assert _release(capsys) == (1, "awb images: the manifest of the pictures of %s is damaged (no valid JSON)\n" % FID)
    for err, text in ((PermissionError(13, "x"), "is not readable for this user"), (OSError(5, "x"), "(OSError)")):
        def refuse(self, *a, _err=err, **k):
            raise _err
        with monkeypatch.context() as m:
            m.setattr(type(where), "read_text", refuse)
            with pytest.raises(images.ImageError) as got:
                images.load_manifest(where)
        assert text in str(got.value) and FID in str(got.value) and str(where) not in str(got.value)
