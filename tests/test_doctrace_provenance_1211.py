"""awb doc clean names provenance parts and parts outside the standard package layout, and keeps them (2026-12-11:
Office writes an unnamed XML part with a GUID into files that AI text touched)."""
from __future__ import annotations

import zipfile

import docx

from awb import doctrace


def _docx_with(tmp_path, extra: dict[str, str]):
    path = tmp_path / "plain.docx"
    docx.Document().save(path)
    with zipfile.ZipFile(path, "a") as z:
        for name, text in extra.items():
            z.writestr(name, text)
    return path


def test_a_c2pa_part_is_reported_as_provenance_and_does_not_block(tmp_path):
    path = _docx_with(tmp_path, {"c2pa/manifest.c2pa": "x"})
    rep = doctrace.report(path)
    prov = [f for f in rep.findings if f.cls == "provenance"]
    assert [f.place for f in prov] == ["c2pa/manifest.c2pa"]
    assert not prov[0].blocking and not prov[0].fixable


def test_a_part_outside_the_standard_layout_is_named(tmp_path):
    path = _docx_with(tmp_path, {"mso/marker7.xml": "<m>marker</m>"})
    rep = doctrace.report(path)
    assert [f.place for f in rep.findings if f.cls == "unknown-part"] == ["mso/marker7.xml"]


def test_a_plain_package_has_no_unknown_part(tmp_path):
    path = tmp_path / "plain.docx"
    docx.Document().save(path)
    assert not [f for f in doctrace.report(path).findings if f.cls in ("unknown-part", "provenance")]


def test_the_fix_keeps_a_provenance_part(tmp_path):
    path = _docx_with(tmp_path, {"c2pa/manifest.c2pa": "x"})
    out = doctrace.fix(path)
    with zipfile.ZipFile(out) as z:
        assert "c2pa/manifest.c2pa" in z.namelist()
