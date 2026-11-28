"""C-31: a Markdown image whose title or file name carries parentheses or a blank is one figure and leaves no text;
an image kept as its alt text (bold, a list item, a heading, a table) is counted in one stderr line."""
from __future__ import annotations

import shutil

from awb import docx, pdf
from tests.test_bj3o_md_images import png, project, source  # noqa: F401


def _texts(blocks) -> str:
    return " ".join(pdf._plain_text(b.runs) for b in blocks if b.runs)


def test_a_title_or_file_name_with_parentheses_is_one_figure_and_leaves_no_text(project):
    img = project / "deliverables" / "img"
    shutil.copy(img / "flow.png", img / "flow (1).png")
    shutil.copy(img / "flow.png", img / "my flow.png")
    body = ('# T\n\n![a](img/flow.png "Fig (1)")\n\n![b](img/flow (1).png)\n\n![c](img/my flow.png)\n\n'
            "![d](<img/my flow.png> 'tip')\n")
    src = source(project, body)
    blocks, _ = pdf.from_markdown(body, src.parent)
    assert [b.kind for b in blocks] == ["h1"] + ["figure", "caption"] * 4
    assert '")' not in _texts(blocks) and "Fig" not in _texts(blocks)


def test_an_image_left_as_text_is_counted_on_stderr(project, capsys):
    body = ("# T\n\n**![a](img/flow.png)**\n\n1. step ![b](img/flow.png)\n\n| x |\n|---|\n| ![c](img/flow.png) |\n\n"
            "![d](img/flow.png)\n\n`![e](img/none.png)`\n")
    src = source(project, body)
    skipped: dict = {}
    pdf.from_markdown(body, src.parent, None, skipped)
    assert skipped == {pdf.IMAGES_AS_TEXT: 3}
    assert pdf.main([str(src)]) == 0
    err = capsys.readouterr().err
    assert err.count("\n") == 1 and "3 Markdown image(s) kept as their alt text" in err
    assert docx.main([str(src)]) == 0
    err = capsys.readouterr().err
    assert err.count("\n") == 1 and "3 Markdown image(s) kept as their alt text" in err


def test_a_document_where_every_image_is_a_figure_has_no_line(project, capsys):
    src = source(project, "# T\n\n![d](img/flow.png)\n")
    assert pdf.main([str(src)]) == 0
    assert capsys.readouterr().err == ""
