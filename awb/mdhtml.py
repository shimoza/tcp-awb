"""Markdown to HTML that pastes into a mail (task DN, 2026-10-27): headings, paragraphs, bold, italic, inline code,
links as text with the address in brackets, bullet and numbered lists (one level of nesting), tables with borders and
fenced code blocks; one inline style block, no asset, no script, no image.

`awb bucket put` makes the HTML page next to a deliverable with it, the console (awb/tcp/web/texts.py) shows a text with
it. A module of its own, so that the web service does not load the bucket code."""
from __future__ import annotations

import html
import re

MD_CSS = ("body{font-family:Calibri,Arial,sans-serif;font-size:11pt;line-height:1.4;color:#000;max-width:60rem;"
          "margin:1rem}"
          "h1{font-size:16pt}h2{font-size:14pt}h3{font-size:12pt}h4{font-size:11pt}"
          "table{border-collapse:collapse;margin:.5rem 0}"
          "th,td{border:1px solid #808080;padding:3px 6px;text-align:left;vertical-align:top}"
          "th{background:#e7e6e6;font-weight:bold}"
          "code{font-family:Consolas,monospace;background:#f2f2f2}"
          "pre{font-family:Consolas,monospace;background:#f2f2f2;border:1px solid #d0d0d0;padding:6px;"
          "white-space:pre-wrap}")

_MD_LINK_RE = re.compile(r"\[([^\]]+)\]\(([^)\s]+)\)")
_MD_IMAGE_RE = re.compile(r"!\[([^\]]*)\]\(([^)\s]+)\)")
_MD_HEAD_RE = re.compile(r"^(#{1,6})\s+(.*?)\s*#*\s*$")
_MD_OL_RE = re.compile(r"^(\s*)(\d{1,4})[.)]\s+(.*)$")
_MD_UL_RE = re.compile(r"^(\s*)[-*+]\s+(.*)$")
_MD_FENCE_RE = re.compile(r"^\s*(```|~~~)")
_MD_RULE_RE = re.compile(r"^\s*([-*_])(\s*\1){2,}\s*$")
_MD_SEP_RE = re.compile(r"^\s*\|?\s*:?-{2,}:?\s*(\|\s*:?-{2,}:?\s*)*\|?\s*$")


def md_inline(text: str, picture=None) -> str:
    """One line of markdown as escaped HTML: code first (its content stays literal), then links as text, bold and
    italic. `picture(alt, link)` gives the HTML of a picture; without it a picture is a link like any other."""
    out = []
    if picture is not None:
        at = 0
        spans = [m.span() for m in re.finditer(r"`[^`]+`", text)]
        for m in _MD_IMAGE_RE.finditer(text):
            if any(a < m.end() and m.start() < b for a, b in spans):
                continue                            # inside code it stays as written
            out += [md_inline(text[at:m.start()]), picture(m.group(1), m.group(2))]
            at = m.end()
        return "".join(out) + md_inline(text[at:])
    for i, part in enumerate(re.split(r"`([^`]+)`", text)):
        if i % 2:
            out.append("<code>%s</code>" % html.escape(part, quote=False))
            continue
        part = _MD_LINK_RE.sub(lambda m: m.group(1) if m.group(1) == m.group(2) else "%s (%s)" % m.groups(), part)
        part = html.escape(part, quote=False)
        part = re.sub(r"\*\*([^*]+)\*\*|__([^_]+)__", lambda m: "<strong>%s</strong>" % (m.group(1) or m.group(2)),
                      part)
        part = re.sub(r"(?<![*\w])\*([^*\s][^*]*)\*(?!\w)", r"<em>\1</em>", part)
        part = re.sub(r"(?<![_\w])_([^_\s][^_]*)_(?!\w)", r"<em>\1</em>", part)
        out.append(part)
    return "".join(out)


def _md_cells(line: str) -> list[str]:
    s = line.strip()
    if s.startswith("|"):
        s = s[1:]
    if s.endswith("|") and not s.endswith("\\|"):
        s = s[:-1]
    return [c.strip().replace("\\|", "|") for c in re.split(r"(?<!\\)\|", s)]


def _md_table(rows: list[str], picture=None) -> str:
    head, rows_ = _md_cells(rows[0]), [_md_cells(r) for r in rows[2:]]
    width = len(head)
    out = ["<table border=\"1\" cellspacing=\"0\" cellpadding=\"4\">", "<thead><tr>%s</tr></thead>"
           % "".join("<th>%s</th>" % md_inline(c, picture) for c in head), "<tbody>"]
    for cells in rows_:
        cells = (cells + [""] * width)[:width]
        out.append("<tr>%s</tr>" % "".join("<td>%s</td>" % md_inline(c, picture) for c in cells))
    out.append("</tbody></table>")
    return "\n".join(out)


def md_body(markdown: str, picture=None) -> str:
    """The HTML of the blocks of `markdown`, without the page around it. `picture`: see md_inline."""
    lines = markdown.replace("\r\n", "\n").replace("\r", "\n").split("\n")
    out: list[str] = []
    para: list[str] = []
    stack: list[tuple[str, int]] = []          # open lists: (tag, indent)

    def flush() -> None:
        if para:
            out.append("<p>%s</p>" % md_inline(" ".join(para), picture))
            para.clear()

    def close(to: int = 0) -> None:
        while len(stack) > to:
            out.append("</li></%s>" % stack.pop()[0])

    i = 0
    while i < len(lines):
        line = lines[i].rstrip()
        fence = _MD_FENCE_RE.match(line)
        if fence:
            flush()
            close()
            code = []
            i += 1
            while i < len(lines) and not lines[i].strip().startswith(fence.group(1)):
                code.append(lines[i])
                i += 1
            out.append("<pre><code>%s</code></pre>" % html.escape("\n".join(code), quote=False))
            i += 1
            continue
        if "|" in line and i + 1 < len(lines) and _MD_SEP_RE.match(lines[i + 1]) and "|" in lines[i + 1]:
            flush()
            close()
            rows = [line, lines[i + 1]]
            i += 2
            while i < len(lines) and "|" in lines[i] and lines[i].strip():
                rows.append(lines[i].rstrip())
                i += 1
            out.append(_md_table(rows, picture))
            continue
        h = _MD_HEAD_RE.match(line)
        ol = _MD_OL_RE.match(line)
        ul = None if ol else _MD_UL_RE.match(line)
        if h:
            flush()
            close()
            n = len(h.group(1))
            out.append("<h%d>%s</h%d>" % (n, md_inline(h.group(2), picture), n))
        elif _MD_RULE_RE.match(line):
            flush()
            close()
            out.append("<hr>")
        elif ol or ul:
            flush()
            tag = "ol" if ol else "ul"
            indent = len((ol or ul).group(1).expandtabs(4))
            item = ol.group(3) if ol else ul.group(2)
            while stack and indent < stack[-1][1]:
                close(len(stack) - 1)
            if stack and indent > stack[-1][1] and len(stack) < 2:
                out.append("<%s>" % tag)
                stack.append((tag, indent))
            elif stack and stack[-1][0] != tag:
                close(len(stack) - 1)
                out.append("<%s>" % tag)
                stack.append((tag, indent))
            elif stack:
                out.append("</li>")
            else:
                out.append("<%s>" % tag)
                stack.append((tag, indent))
            out.append("<li>%s" % md_inline(item, picture))
        elif not line.strip():
            flush()
            if stack and not (i + 1 < len(lines) and (_MD_OL_RE.match(lines[i + 1]) or _MD_UL_RE.match(lines[i + 1]))):
                close()
        elif stack and lines[i][:1] in " \t":
            out.append("<br>%s" % md_inline(line.strip(), picture))
        else:
            close()
            para.append(line.strip())
        i += 1
    flush()
    close()
    return "\n".join(x for x in out if x)


def md_title(markdown: str, default: str = "Document") -> str:
    for line in markdown.splitlines():
        h = _MD_HEAD_RE.match(line.rstrip())
        if h:
            return re.sub(r"[*_`]", "", _MD_LINK_RE.sub(r"\1", h.group(2))).strip() or default
    return default


def md_to_html(markdown: str, title: str | None = None) -> str:
    """One self-contained HTML page of `markdown`."""
    name = title or md_title(markdown)
    return ('<!doctype html>\n<html><head><meta charset="utf-8"><title>%s</title>\n<style>%s</style></head>\n'
            '<body>\n%s\n</body></html>\n') % (html.escape(name), MD_CSS, md_body(markdown))
