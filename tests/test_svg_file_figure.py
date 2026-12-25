"""An SVG file linked from a Markdown or HTML deliverable is a figure of the PDF and of the Word file (2026-12-25: the
projects drew their figures as SVG files and `awb pdf` refused the link)."""
from __future__ import annotations

import subprocess
import zipfile
from pathlib import Path

import pytest

from awb import docx, pdf

SVG = ('<?xml version="1.0" encoding="UTF-8"?>\n<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 1600 400">'
       '<style>.b{fill:#ff0000}</style><rect class="b" x="40" y="40" width="400" height="120"/>'
       '<text x="60" y="110" font-size="30">subnet eu-de-01</text>%s</svg>\n')


@pytest.fixture
def folder(tmp_path, monkeypatch):
    p = tmp_path / "tcp-q7m4"
    (p / "deliverables" / "pictures").mkdir(parents=True)
    (p / "SCOPE.md").write_text("- code: tcp-q7m4\n", encoding="utf-8")
    monkeypatch.chdir(p)
    monkeypatch.setattr(pdf, "SCRATCH", str(tmp_path / "scratch-%d"))
    (p / "deliverables" / "pictures" / "net.svg").write_text(SVG % "", encoding="utf-8")
    return p / "deliverables"


def words(path: Path) -> str:
    return subprocess.run(["pdftotext", "-layout", str(path), "-"], capture_output=True, text=True, check=True).stdout


def test_a_linked_svg_file_is_drawn_in_the_pdf_of_a_markdown_file(folder):
    md = folder / "guide.md"
    md.write_text("# Guide\n\n![The network](pictures/net.svg)\n", encoding="utf-8")
    assert pdf.main([str(md)]) == 0
    text = words(md.with_suffix(".pdf"))
    assert "subnet eu-de-01" in text and "The network" in text and "<svg" not in text
    block = next(b for b in pdf.from_markdown(md.read_text(), folder)[0] if b.kind == "figure")
    # the rule of the file's own style element counts: the box is red
    assert any((1.0, 0.0, 0.0) == tuple(getattr(i[2], "fill", None) or ()) for i in block.figure.items
               if i[0] == "path" or len(i) > 2)


def test_a_linked_svg_file_is_a_picture_of_the_word_file(folder):
    md = folder / "guide.md"
    md.write_text("# Guide\n\n![The network](pictures/net.svg)\n", encoding="utf-8")
    assert docx.main([str(md)]) == 0
    with zipfile.ZipFile(md.with_suffix(".docx")) as z:
        svgs = [n for n in z.namelist() if n.endswith(".svg")]
        assert len(svgs) == 1 and b"subnet eu-de-01" in z.read(svgs[0])


def test_an_img_of_an_svg_file_takes_the_width_the_page_gives(folder):
    page = '<h1>Guide</h1><img src="pictures/net.svg" width="400" alt="The network">'
    blocks = pdf._parse_html(page, folder).blocks
    fig = next(b for b in blocks if b.kind == "figure").figure
    assert (round(fig.width), round(fig.height)) == (300, 75)


def test_a_file_that_is_no_svg_refuses_the_document(folder, capsys):
    (folder / "pictures" / "net.svg").write_text("<p>no picture</p>", encoding="utf-8")
    md = folder / "guide.md"
    md.write_text("# Guide\n\n![The network](pictures/net.svg)\n", encoding="utf-8")
    assert pdf.main([str(md)]) != 0
    assert "pictures/net.svg" in capsys.readouterr().err and not md.with_suffix(".pdf").exists()


def test_what_an_svg_file_cannot_show_is_named(folder, capsys):
    (folder / "pictures" / "net.svg").write_text(
        SVG % '<foreignObject width="9" height="9"><p>lost words</p></foreignObject>', encoding="utf-8")
    md = folder / "guide.md"
    md.write_text("# Guide\n\n![The network](pictures/net.svg)\n", encoding="utf-8")
    assert pdf.main([str(md)]) == 0
    assert "foreignobject" in capsys.readouterr().err.lower()
