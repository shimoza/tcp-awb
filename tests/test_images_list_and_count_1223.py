"""Two faults of `awb images` (bug hunt of 2026-12-23).

1. `awb images list` left a file whose record (manifest.json) is damaged out without a word, so the list read as
   complete and "1 file(s) with pictures" hid the second one; `awb images release` of it names the damage.
2. `awb images release CUST F-1 F-2 --all` wrote the count of the last file id into the owner-run log, so
   `awb owner last` showed released=1 after two pictures."""
from __future__ import annotations

from awb import cli, images, ownerrun
from tests import fixtures as fx
from tests.test_images import deck, png


def _two(home, tmp_path):
    images.hold(home, fx.CUSTOMER_CODE, "f01", deck(tmp_path / "plan.docx", [png((10, 20, 30))]), "docx")
    images.hold(home, fx.CUSTOMER_CODE, "f02", deck(tmp_path / "more.docx", [png((30, 20, 10)), png((1, 2, 3))]),
                "docx")


def test_a_file_with_a_damaged_record_is_listed_as_that(home, tmp_path, capsys):
    _two(home, tmp_path)
    (images.folder(home, fx.CUSTOMER_CODE, "f02") / images.MANIFEST).write_text('{"images": [', encoding="utf-8")
    assert cli.main(["images", "list"]) == 0
    out = capsys.readouterr().out
    assert any("  f01  docx  held " in x for x in out.splitlines())
    line = next(x for x in out.splitlines() if "  f02  " in x)
    assert "the record of its pictures (manifest.json) is damaged" in line
    assert out.strip().splitlines()[-1] == "awb images: 1 file(s) with pictures, 1 with a damaged record"


def test_a_folder_without_a_record_is_no_held_file(home, tmp_path, capsys):
    _two(home, tmp_path)
    (images.folder(home, fx.CUSTOMER_CODE, "f02") / images.MANIFEST).unlink()
    assert cli.main(["images", "list"]) == 0
    assert capsys.readouterr().out.strip().splitlines()[-1] == "awb images: 1 file(s) with pictures"


def test_the_owner_log_gets_the_pictures_of_every_file_id(home, tmp_path, capsys, monkeypatch):
    _two(home, tmp_path)
    noted = []
    monkeypatch.setattr(ownerrun, "note", lambda code=None, **counts: noted.append(counts))
    assert cli.main(["images", "release", fx.CUSTOMER_CODE, "f01", "f02", "--all"]) == 0
    out = capsys.readouterr().out
    assert "2 picture(s) of f01 released" in out and "3 picture(s) of f02 released" in out
    assert noted[-1] == {"released": 5}                  # the last note is what the log keeps
