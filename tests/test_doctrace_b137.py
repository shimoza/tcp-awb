"""B-137 (owner's word 2026-12-11): files that leave under the owner's name carry no technical traces of tools, AI or
the customer. `awb doc clean` reports and fixes them, our own writers write clean properties, `awb write check` and
`awb xchg put` block on a tool name in a property and on a font named like a registered name.

Every file is built in the test; every name comes from tests/fixtures.py.
"""
from __future__ import annotations

import json
import re
import zipfile
from pathlib import Path

import pytest

from awb import doctrace, docx as awb_docx, pdf, writing, xlsxlite
from awb.tcp import xchg
from tests import fixtures

docx = pytest.importorskip("docx")
pptx = pytest.importorskip("pptx")
openpyxl = pytest.importorskip("openpyxl")

OWNER = fixtures.SECOND_PERSON
NAME_FONT = fixtures.CUSTOMER_FORMS[1] + " Sans"            # a house font named after the customer (registered)
OTHER_FONT = fixtures.CONTROL_UNREGISTERED + " Grotesk"     # outside the standard list, no registered name
LABEL_ID = "MSIP_Label_0000-1111_Enabled"
FMTID = "{" + "-".join(("D5CDD505", "2E9C", "101B", "9397", "08002B2CF9AE")) + "}"   # the custom property set


@pytest.fixture(autouse=True)
def env(tmp_path, monkeypatch):
    vault = tmp_path / "vault"
    vault.mkdir()
    (vault / "register.tsv").write_text("\n".join(fixtures.register_lines()) + "\n", encoding="utf-8")
    monkeypatch.setenv("AWB_VAULT", str(vault))
    conf = tmp_path / "paths.conf"
    conf.write_text("# no owner_name\n", encoding="utf-8")
    monkeypatch.setenv("AWB_CONF", str(conf))
    monkeypatch.setenv("AWB_OWNER_NAME", OWNER)
    doctrace.owner_name.cache_clear()
    yield
    doctrace.owner_name.cache_clear()


def _add_parts(path: Path, extra: dict[str, str], custom: str | None = None) -> None:
    """Rewrite a package with extra parts (and a custom.xml), as Office writes them."""
    with zipfile.ZipFile(path) as z:
        parts = {i.filename: z.read(i) for i in z.infolist()}
    parts.update({k: v.encode("utf-8") for k, v in extra.items()})
    if custom is not None:
        parts["docProps/custom.xml"] = custom.encode("utf-8")
        types = parts["[Content_Types].xml"].decode("utf-8")
        parts["[Content_Types].xml"] = types.replace("</Types>", '<Override PartName="/docProps/custom.xml" '
                                                     'ContentType="application/vnd.openxmlformats-officedocument.'
                                                     'custom-properties+xml"/></Types>').encode("utf-8")
        rels = parts["_rels/.rels"].decode("utf-8")
        parts["_rels/.rels"] = rels.replace("</Relationships>", '<Relationship' + ' Id="rIdC9" Type="http://schemas.'
                                            'openxmlformats.org/officeDocument/2006/relationships/custom-properties" '
                                            'Target="docProps/custom.xml"/></Relationships>').encode("utf-8")
    with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as z:
        for name, data in parts.items():
            z.writestr(name, data)


CUSTOM = ('<?xml version="1.0" encoding="UTF-8" standalone="yes"?>\n<Properties xmlns="http://schemas.openxmlformats.'
          'org/officeDocument/2006/custom-properties" xmlns:vt="http://schemas.openxmlformats.org/officeDocument/2006/'
          'docPropsVTypes"><property fmtid="%(f)s" pid="2" name="%(label)s"><vt:lpwstr>true'
          '</vt:lpwstr></property><property fmtid="%(f)s" pid="3" name="Project">'
          '<vt:lpwstr>x</vt:lpwstr></property></Properties>' % {"label": LABEL_ID, "f": FMTID})


def traced_docx(folder: Path) -> Path:
    d = docx.Document()
    d.core_properties.author = "Claude"
    d.core_properties.last_modified_by = "ChatGPT"
    p = d.add_paragraph()
    run = p.add_run("The plan​ is fine.")
    run.font.name = NAME_FONT
    other = d.add_paragraph().add_run("A second line.")
    other.font.name = OTHER_FONT
    f = folder / "offer.docx"
    d.save(f)
    _add_parts(f, {"docMetadata/LabelInfo.xml": "<clbl:labelList xmlns:clbl=\"http://schemas.microsoft.com/office/"
                   "2020/mipLabelMetadata\"/>"}, CUSTOM)
    return f


def classes(rep) -> list[str]:
    return [f.cls for f in rep.findings]


# --------------------------------------------------------------------------- report

def test_a_traced_docx_reports_every_kind_by_class_and_place_never_the_font_name(tmp_path, capsys):
    f = traced_docx(tmp_path)
    rep = doctrace.report(f)
    got = classes(rep)
    for cls in ("tool", "label", "custom-property", "thumbnail", "font", "name", "unicode"):
        assert cls in got, cls
    assert {f.cls for f in rep.blocking} == {"tool", "name"}
    assert any(x.cls == "tool" and x.place == "docProps/core.xml creator" and "Claude" in x.hint for x in rep.findings)
    assert any(x.cls == "label" and x.place == "docMetadata/LabelInfo.xml" for x in rep.findings)
    assert doctrace.main([str(f)]) == 1
    out = capsys.readouterr().out
    assert fixtures.CUSTOMER_FORMS[1] not in out and fixtures.CONTROL_UNREGISTERED not in out
    assert "name  word/" in out and "a registered name" in out
    assert doctrace.main([str(f), "--json"]) == 1
    row = json.loads(capsys.readouterr().out.splitlines()[0])
    assert row["kind"] == "docx" and row["blocking"] == 4 and fixtures.CUSTOMER_FORMS[1] not in json.dumps(row)


def test_standard_fonts_pass_in_every_spelling():
    for name in ("Calibri", "Calibri_Light", "ABCDEF+Calibri-Bold", "TimesNewRomanPSMT", "Arial,Bold", "+mn-lt",
                 "ＭＳ_明朝", "DejaVu_Sans", "Helvetica-BoldOblique", "Segoe_UI_Semibold"):
        name = name.replace("_", " ")     # full-width MS Mincho as Office themes write it
        assert doctrace.is_standard_font(name), name
    assert not doctrace.is_standard_font(NAME_FONT) and not doctrace.is_standard_font(OTHER_FONT)


def test_comments_tracked_changes_and_hidden_text_are_reported_and_left_without_accept(tmp_path):
    f = tmp_path / "draft.docx"
    docx.Document().save(f)
    with zipfile.ZipFile(f) as z:
        body = z.read("word/document.xml").decode("utf-8")
    body = body.replace("<w:body>", '<w:body><w:p><w:ins w:id="1" w:author="x"><w:r><w:t>kept</w:t></w:r></w:ins>'
                        '<w:del w:id="2" w:author="x"><w:r><w:delText>gone</w:delText></w:r></w:del>'
                        '<w:r><w:rPr><w:vanish/></w:rPr><w:t>hidden</w:t></w:r>'
                        '<w:commentRangeStart w:id="0"/><w:r><w:t>said</w:t></w:r><w:commentRangeEnd w:id="0"/>'
                        '<w:r><w:commentReference w:id="0"/></w:r></w:p>', 1)
    _add_parts(f, {"word/document.xml": body, "word/comments.xml": '<w:comments xmlns:w="http://schemas.openxml'
                   'formats.org/wordprocessingml/2006/main"><w:comment w:id="0"><w:p><w:r><w:t>note</w:t></w:r>'
                   '</w:p></w:comment></w:comments>'})
    rep = doctrace.report(f)
    assert {"comment", "tracked-change", "hidden-text"} <= set(classes(rep))
    plain = doctrace.fix(f)
    with zipfile.ZipFile(plain) as z:
        kept = z.read("word/document.xml").decode("utf-8")
        assert "<w:del " in kept and "word/comments.xml" in z.namelist()
    accepted = doctrace.fix(f, tmp_path / "accepted.docx", accept_changes=True)
    with zipfile.ZipFile(accepted) as z:
        text = z.read("word/document.xml").decode("utf-8")
        assert "word/comments.xml" not in z.namelist()
    assert "kept" in text and "gone" not in text and "<w:ins" not in text and "commentReference" not in text
    after = doctrace.report(accepted)
    assert not {"comment", "tracked-change"} & set(classes(after)) and "hidden-text" in classes(after)


# --------------------------------------------------------------------------- fix

def test_fix_writes_a_clean_copy_beside_the_file_that_word_readers_still_open(tmp_path, capsys):
    f = traced_docx(tmp_path)
    before = f.read_bytes()
    assert doctrace.main([str(f), "--fix"]) == 0
    clean = tmp_path / "offer.clean.docx"
    assert f.read_bytes() == before and clean.is_file()
    rep = doctrace.report(clean)
    assert not rep.blocking
    assert not {"tool", "label", "custom-property", "thumbnail", "font", "name", "unicode"} & set(classes(rep))
    d = docx.Document(str(clean))
    assert d.core_properties.author == OWNER and d.core_properties.last_modified_by == OWNER
    assert d.paragraphs[0].text == "The plan is fine." and d.paragraphs[0].runs[0].font.name == "Calibri"
    with zipfile.ZipFile(clean) as z:
        names = z.namelist()
        app = z.read("docProps/app.xml").decode("utf-8")
        types = z.read("[Content_Types].xml").decode("utf-8")
        rels = z.read("_rels/.rels").decode("utf-8")
    assert "docProps/custom.xml" not in names and "docMetadata/LabelInfo.xml" not in names
    assert not any(n.startswith("docProps/thumbnail") for n in names)
    assert "<Application>" not in app and "<AppVersion>" not in app and "<Template>" not in app
    assert "custom.xml" not in types and "custom.xml" not in rels and "thumbnail" not in rels
    assert "cleaned copy:" in capsys.readouterr().out


def test_in_place_replaces_the_file(tmp_path):
    f = traced_docx(tmp_path)
    assert doctrace.main([str(f), "--fix", "--in-place"]) == 0
    assert not (tmp_path / "offer.clean.docx").exists() and not doctrace.report(f).blocking


def test_a_pptx_with_an_embedded_house_font_is_cleaned(tmp_path):
    p = pptx.Presentation()
    slide = p.slides.add_slide(p.slide_layouts[5])
    slide.shapes.title.text = "Scope"
    slide.shapes.title.text_frame.paragraphs[0].runs[0].font.name = NAME_FONT
    f = tmp_path / "slides.pptx"
    p.save(f)
    with zipfile.ZipFile(f) as z:
        pres = z.read("ppt/presentation.xml").decode("utf-8")
        prels = z.read("ppt/_rels/presentation.xml.rels").decode("utf-8")
    pres = re.sub(r"(<p:notesSz[^>]*/>)", r'\1<p:embeddedFontLst><p:embeddedFont><p:font typeface="%s"/>'
                  r'<p:regular r:id="rIdF1"/></p:embeddedFont></p:embeddedFontLst>' % NAME_FONT, pres, count=1)
    prels = prels.replace("</Relationships>", '<Relationship' + ' Id="rIdF1" Type="http://schemas.openxmlformats.org/'
                          'officeDocument/2006/relationships/font" Target="fonts/font1.fntdata"/></Relationships>')
    _add_parts(f, {"ppt/presentation.xml": pres, "ppt/_rels/presentation.xml.rels": prels,
                   "ppt/fonts/font1.fntdata": "not a font"})
    rep = doctrace.report(f)
    assert {"embedded-font", "name", "tool"} <= set(classes(rep))
    clean = doctrace.fix(f)
    with zipfile.ZipFile(clean) as z:
        assert "ppt/fonts/font1.fntdata" not in z.namelist()
        assert "embeddedFontLst" not in z.read("ppt/presentation.xml").decode("utf-8")
        assert "fntdata" not in z.read("ppt/_rels/presentation.xml.rels").decode("utf-8")
    after = pptx.Presentation(str(clean))
    assert after.core_properties.author == OWNER
    assert after.slides[0].shapes.title.text_frame.paragraphs[0].runs[0].font.name == "Calibri"
    assert not doctrace.report(clean).blocking


def test_an_xlsx_of_openpyxl_is_blocked_and_cleaned(tmp_path):
    wb = openpyxl.Workbook()
    wb.active["A1"] = "Sizing"
    wb.active["A1"].font = openpyxl.styles.Font(name=OTHER_FONT)
    f = tmp_path / "sizing.xlsx"
    wb.save(f)
    rep = doctrace.report(f)
    assert any(x.cls == "tool" and "openpyxl" in x.hint.lower() for x in rep.blocking) and "font" in classes(rep)
    clean = doctrace.fix(f)
    after = openpyxl.load_workbook(clean)
    assert after.properties.creator == OWNER and after.active["A1"].font.name == "Calibri"
    assert not doctrace.report(clean).blocking and "font" not in classes(doctrace.report(clean))


def test_a_foreign_pdf_is_reported_only(tmp_path, capsys):
    canvas = pytest.importorskip("reportlab.pdfgen.canvas")
    f = tmp_path / "sheet.pdf"
    c = canvas.Canvas(str(f))
    c.drawString(72, 720, "Sizing sheet")
    c.save()
    rep = doctrace.report(f)
    assert any(x.cls == "tool" and x.place.startswith("Info ") for x in rep.blocking)
    assert doctrace.main([str(f), "--fix"]) == 1
    assert not (tmp_path / "sheet.clean.pdf").exists()
    assert "reported only" in capsys.readouterr().out
    with pytest.raises(doctrace.DocTraceError):
        doctrace.fix(f)


# --------------------------------------------------------------------------- our own writers

def test_our_writers_write_clean_properties(tmp_path):
    md = tmp_path / "guide.md"
    md.write_text("# Guide\n\nThe plan is fine.\n", encoding="utf-8")
    blocks = pdf.from_markdown(md.read_text(encoding="utf-8"))[0]
    out_pdf = tmp_path / "guide.pdf"
    out_pdf.write_bytes(pdf.render(blocks, "Guide"))
    rep = doctrace.report(out_pdf)
    assert not rep.blocking and not any(x.place.replace(" ", "_") in ("Info_Producer", "Info_Creator") for x in rep.findings)
    data, _ = awb_docx.render(blocks, "Guide")
    (tmp_path / "guide.docx").write_bytes(data)
    rep = doctrace.report(tmp_path / "guide.docx")
    assert not rep.blocking and not [x for x in rep.findings if x.cls != "property"]
    assert docx.Document(str(tmp_path / "guide.docx")).core_properties.author == OWNER
    sheet = xlsxlite.Sheet("Lines")
    sheet.put(1, 1, "x")
    (tmp_path / "book.xlsx").write_bytes(xlsxlite.build([sheet], title="Book"))
    rep = doctrace.report(tmp_path / "book.xlsx")
    assert not rep.blocking and not [x for x in rep.findings if x.cls != "property"]
    assert openpyxl.load_workbook(tmp_path / "book.xlsx").properties.creator == OWNER


def test_no_owner_name_gives_an_empty_author_never_a_tool(monkeypatch):
    monkeypatch.setenv("AWB_OWNER_NAME", "python-docx")
    doctrace.owner_name.cache_clear()
    got = doctrace.owner_name()
    assert "python-docx" not in got


# --------------------------------------------------------------------------- the gates

def test_write_check_blocks_a_tool_name_and_passes_the_cleaned_file(tmp_path, capsys):
    f = traced_docx(tmp_path)
    assert writing.main(["check", str(f)]) == writing.EXIT_FINDINGS
    out = capsys.readouterr().out
    assert "file-trace  0  tool in docProps/core.xml creator" in out and "awb doc clean" in out
    assert fixtures.CUSTOMER_FORMS[1] not in out
    clean = doctrace.fix(f)
    assert writing.main(["check", str(clean)]) == writing.EXIT_OK
    assert "file-trace  0  tool" not in capsys.readouterr().out


def test_xchg_put_refuses_a_traced_file_with_the_fix_command(tmp_path):
    f = traced_docx(tmp_path)
    with pytest.raises(xchg.XchgError) as err:
        xchg._refuse_traces(f, f)
    text = str(err.value)
    assert "awb doc clean offer.docx --fix --in-place" in text and fixtures.CUSTOMER_FORMS[1] not in text
    xchg._refuse_traces(doctrace.fix(f), f)              # the cleaned copy passes
    md = tmp_path / "note.md"
    md.write_text("text\n", encoding="utf-8")
    xchg._refuse_traces(md, md)                           # no other kind is looked at
