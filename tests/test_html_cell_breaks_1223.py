"""A break inside a table cell of an HTML source joined its words (bug hunt of 2026-12-23): `<td>10<br>20</td>` read
"1020" and `<td>ECS<br/>4 vCPU</td>` "ECS4 vCPU" in the PDF and, through the same parser, in the DOCX. A wrong
number in a deliverable. A break, a paragraph, a block or a list item now parts the words of the cell."""
from __future__ import annotations

from awb import pdf

HTML = ("<html><body><table><tr><th>what</th><th>n</th></tr>"
        "<tr><td>ECS<br/>4 vCPU</td><td>10<br>20</td></tr>"
        "<tr><td><p>para a</p><p>para b</p></td><td><div>x</div>y<ul><li>one</li><li>two</li></ul></td></tr>"
        "<tr><td>plain <b>bold</b>text</td><td>3<sup>2</sup></td></tr>"
        "</table></body></html>")


def _rows(html: str) -> list[list[str]]:
    (table,) = [b for b in pdf._parse_html(html).blocks if b.kind == "table"]
    return table.lines


def test_a_break_in_a_cell_parts_its_words():
    rows = _rows(HTML)
    assert rows[1] == ["ECS 4 vCPU", "10 20"]
    assert rows[2] == ["para a para b", "x y one two"]


def test_an_inline_tag_in_a_cell_still_joins():
    assert _rows(HTML)[3] == ["plain boldtext", "32"]


def test_the_pdf_and_the_docx_carry_the_parted_numbers(tmp_path):
    from awb import docx as awb_docx

    blocks = pdf._parse_html(HTML).blocks
    data = pdf.render(blocks, "Sizing", "")
    assert data.startswith(b"%PDF")
    out, _counts = awb_docx.render(blocks, "Sizing", "", "", False)
    import io
    import zipfile

    body = zipfile.ZipFile(io.BytesIO(out)).read("word/document.xml").decode("utf-8")
    assert "10 20" in body and "1020" not in body and "ECS 4 vCPU" in body
