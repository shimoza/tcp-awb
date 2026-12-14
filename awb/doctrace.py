"""Technical traces in a file that leaves under the owner's name (B-137, owner's word 2026-12-11).

    awb doc clean FILE... [--fix [--in-place] [--accept-changes]] [--json]

A DOCX, PPTX, XLSX or PDF carries more than its text: who made it and with which program, comments, tracked
changes, hidden text, the fonts it uses or embeds (a customer's house font is named after the customer), a
sensitivity label of the customer's tenant, a thumbnail of the first page and invisible characters a model or a
copy left in the text. `report` lists them per file; `fix` writes a cleaned copy.

What a finding says: its class, the part of the file (`docProps/core.xml creator`, `word/styles.xml`) and a fixed
hint, never the value of a name. A tool word (`TOOL_WORDS`) is named, because it is a word of this list and not a
name. A font outside rules/standard-fonts.txt is class `font`; when the name check (the one of awb check) finds a
registered name in it, or in a property value, the class is `name`. A file whose names cannot be checked (a locked
vault, no daemon) gets one finding of class `name-check`, so a check that could not run is never called clean.

Blocking (what awb write check and awb xchg put refuse): a property, XMP field or app field that names a tool or
model (`tool`) and a font of class `name`. A property value of class `name` is reported, not blocking: a deliverable
may name its customer (B-089), and the fix sets the author fields anyway.

The fix of an office file (the zip is rewritten part by part, the text of every other part is kept byte for byte):
author and last modified by = the owner's display name (`owner_name`), Application, AppVersion, Company, Manager,
Template, the revision and every custom property cleared, the sensitivity label part, thumbnails and embedded fonts
removed with their relationships, a font outside the standard list replaced by Calibri, odd Unicode
(`ODD_CHARS`) removed or turned into a normal space. Comments and tracked changes are only reported; with
`accept_changes` the tracked changes of a DOCX are accepted and its comments removed (a PPTX or XLSX keeps them:
the report says to remove them in the office program). A PDF is reported only: awb/pdf.py writes its own PDFs
and cannot rewrite one of another program, so the hint says to build it again from its source with awb pdf.

Standard library plus the poppler tools (pdfinfo, pdffonts, pdftotext) only.
"""
from __future__ import annotations

import argparse
import functools
import html
import json
import os
import posixpath
import re
import shutil
import subprocess
import sys
import unicodedata
import zipfile
from dataclasses import asdict, dataclass, field
from pathlib import Path

from awb import rulesdir

KINDS = ("docx", "pptx", "xlsx", "pdf")
OFFICE = ("docx", "pptx", "xlsx")
REPLACEMENT_FONT = "Calibri"
FONTS_FILE = rulesdir.RULES_DIR / "standard-fonts.txt"
POPPLER_TIMEOUT = 60

TOOL_WORDS = ("Claude", "Anthropic", "ChatGPT", "OpenAI", "GPT-4", "GPT-5", "Copilot", "Gemini", "python-docx",
              "python-pptx", "openpyxl", "reportlab", "Architect Workbench", "awb")
"""Words of a tool or a model that block in a property: the file says how it was made."""
_TOOL_RE = re.compile(r"(?i)(?<![\w-])(%s)(?![\w-])" % "|".join(re.escape(w) for w in TOOL_WORDS))

ODD_CHARS = "​‌‍‎‏‪‫‬‭‮ ⁠﻿"
"""Zero-width characters, direction marks and overrides, the narrow no-break space, the word joiner and the byte order
mark inside a text. The narrow no-break space becomes a normal space, the others are removed."""
_ODD_RE = re.compile("[%s]" % ODD_CHARS)
_ODD_REF_RE = re.compile(r"&#(?:x(200[b-fB-F]|202[a-fA-F]|2060|[fF][eE][fF][fF])|(820[3-7]|823[4-9]|8288|65279));")

CORE_FIELDS = ("creator", "lastModifiedBy", "title", "subject", "keywords", "description", "category", "revision")
APP_CLEARED = ("Application", "AppVersion", "Company", "Manager", "Template")
NOTE_FIELDS = ("title", "subject", "keywords", "description", "category")
"""Fields that are content: reported as a note, never changed by the fix."""
PDF_FIELDS = ("Author", "Creator", "Producer", "Title", "Subject", "Keywords")
XMP_TOOL_FIELDS = ("xmp:CreatorTool", "pdf:Producer", "dc:creator", "xmpMM:DocumentID", "xmpMM:InstanceID")

CLEAN_SUFFIX = ".clean"


class DocTraceError(Exception):
    """A file that is no DOCX, PPTX, XLSX or PDF, or one that cannot be read."""


@dataclass
class Finding:
    cls: str
    place: str
    hint: str
    blocking: bool = False
    fixable: bool = False


@dataclass
class Report:
    file: str
    kind: str
    findings: list[Finding] = field(default_factory=list)
    fixed: str | None = None
    notes: list[str] = field(default_factory=list)

    @property
    def blocking(self) -> list[Finding]:
        return [f for f in self.findings if f.blocking]

    def as_dict(self) -> dict:
        return {"file": self.file, "kind": self.kind, "findings": [asdict(f) for f in self.findings],
                "blocking": len(self.blocking), "fixed": self.fixed, "notes": list(self.notes)}


# --------------------------------------------------------------------------- the owner and the font list

@functools.lru_cache(maxsize=1)
def owner_name() -> str:
    """The owner's display name for author fields: `owner_name` of the host file, else AWB_OWNER_NAME (not for the
    work user, whose environment a session can change), else the user.name of this repository's git config (the
    name the owner's commits carry) when it is no Workbench identity, else "" (an empty author: no name is better
    than a tool name)."""
    name = _owner_name_raw()
    if not name:
        top = Path(__file__).resolve().parent.parent
        try:
            r = subprocess.run(["git", "-C", str(top), "config", "--get", "user.name"], capture_output=True,
                               text=True, timeout=10, check=False)
            got = r.stdout.strip() if r.returncode == 0 else ""
        except (OSError, subprocess.SubprocessError):
            got = ""
        if got and not _TOOL_RE.search(got) and "build" not in got.lower():
            name = got
    return name if name and not _TOOL_RE.search(name) and len(name) <= 120 else ""


def _owner_name_raw() -> str:
    from awb import config

    name = (config.host_conf().get("owner_name") or "").strip()
    if not name and not config.is_work_user():
        name = (os.environ.get("AWB_OWNER_NAME") or "").strip()
    return name


def owner_name_set() -> str:
    """The owner's display name as he set it: `owner_name` of the host file, else AWB_OWNER_NAME (not for the work
    user); "" without both. Never the git name: the wipe keeps this name recognisable as [owner] (B-142), and
    `awb clean` on a laptop without the variable changes nothing."""
    name = _owner_name_raw()
    return name if name and not _TOOL_RE.search(name) and len(name) <= 120 else ""


def _norm_font(name: str) -> str:
    return re.sub(r"[\s_]+", "", unicodedata.normalize("NFKC", name)).lower()


@functools.lru_cache(maxsize=1)
def standard_fonts() -> frozenset:
    out = set()
    for line in FONTS_FILE.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if line and not line.startswith("#"):
            out.add(_norm_font(line))
    return frozenset(out)


_STYLE_WORDS = ("light", "semilight", "bold", "semibold", "demibold", "italic", "oblique", "regular", "medium",
                "black", "heavy", "thin", "condensed", "narrow", "extralight", "extrabold", "book", "roman", "mt",
                "psmt", "ps", "display", "text")


def is_standard_font(name: str) -> bool:
    """True for a font of rules/standard-fonts.txt, a theme reference (+mn-lt) or an empty name. A PDF font loses its
    subset prefix (ABCDEF+) and its style after a comma or hyphen (Arial-BoldMT, Calibri,Bold)."""
    name = (name or "").strip()
    if not name or name.startswith("+"):
        return True
    fonts = standard_fonts()
    name = re.sub(r"^[A-Z]{6}\+", "", name)
    candidates = [name, re.split(r"[,]", name)[0]]
    if "-" in name:
        candidates.append(name.split("-")[0])
    for c in candidates:
        n = _norm_font(c)
        while n:
            if n in fonts:
                return True
            for w in sorted(_STYLE_WORDS, key=len, reverse=True):
                if n.endswith(w) and len(n) > len(w):
                    n = n[: -len(w)]
                    break
            else:
                break
    return False


# --------------------------------------------------------------------------- the name check

class _Names:
    """The name check of awb check on short values. None as the result means the names could not be checked."""

    def __init__(self, register_path: Path | None) -> None:
        self.register_path = register_path
        self.failed: str | None = None

    def hit(self, value: str) -> bool | None:
        if not value.strip() or self.failed:
            return None if self.failed else False
        from awb import check, config, register

        path = self.register_path
        if path is None:
            try:
                path = config.paths().register
            except Exception:
                path = None
        try:
            hits = check.check_text(value, path)
        except register.RegisterError as err:
            self.failed = str(err) or "name check unavailable"
            return None
        except Exception:
            self.failed = "name check unavailable"
            return None
        return any(h.get("cls") == "name" for h in hits)


# --------------------------------------------------------------------------- office files

_CORE_RE = re.compile(r"<(dc|cp):(%s)\b[^>]*?(?:/>|>(.*?)</\1:\2>)" % "|".join(
    ("creator", "lastModifiedBy", "title", "subject", "keywords", "description", "category", "revision")), re.S)
_APP_RE = re.compile(r"<(\w+)\b[^>]*?(?:/>|>([^<]*)</\1>)")
_CUSTOM_RE = re.compile(r'<property\b[^>]*\bname="([^"]*)"[^>]*>(.*?)</property>', re.S)
_TAG_TEXT_RE = re.compile(r"<[^>]+>")
_RFONTS_RE = re.compile(r"<w:rFonts\b[^>]*>")
_RFONTS_ATTR_RE = re.compile(r'(\bw:(?:ascii|hAnsi|cs|eastAsia)=")([^"]*)(")')
_WFONT_RE = re.compile(r'(<w:(?:font|altName)\b[^>]*?\bw:(?:name|val)=")([^"]*)(")')
_A_FONT_RE = re.compile(r'(<a:(?:latin|ea|cs|sym|buFont)\b[^>]*?\btypeface=")([^"]*)(")')
_X_FONT_RE = re.compile(r'(<(?:\w+:)?(?:name|rFont)\s+val=")([^"]*)(")')
_LPSTR_RE = re.compile(r"(<vt:lpstr>)([^<]*)(</vt:lpstr>)")
_VANISH_RE = re.compile(r'<w:vanish\b(?![^>]*w:val="(?:0|false|off)")[^>]*/>')
_TRACK_RE = re.compile(r"<w:(?:ins|del|moveFrom|moveTo|rPrChange|pPrChange|sectPrChange|tblPrChange|trPrChange|"
                       r"tcPrChange|tblGridChange|numberingChange)\b")
_EMBED_FONT_PART = re.compile(r"(?i)^(?:word|ppt|xl)/fonts/|\.(?:odttf|fntdata)$")
_THUMB_PART = re.compile(r"(?i)^docProps/thumbnail\.\w+$")
_PROVENANCE_PART = re.compile(r"(?i)c2pa|provenance|contentcredential")
"""A part that carries provenance (C2PA manifest, the Office marker of AI text since 2026-11). Reported, never removed:
provenance is kept on purpose (the owner's word of 2026-12-11)."""
_STANDARD_PART = re.compile(r"(?i)^(?:\[Content_Types\]\.xml|_rels/|docProps/|word/|xl/|ppt/|customXml/)")
"""The folders of a standard DOCX, XLSX or PPTX package. Any other member is named as unknown-part."""
_LABEL_PARTS = ("docMetadata/LabelInfo.xml",)
_CUSTOM_PART = "docProps/custom.xml"
_DOCX_COMMENT_PARTS = re.compile(r"^word/(?:comments|commentsExtended|commentsIds|commentsExtensible|people)\.xml$")


def _kind(path: Path) -> str:
    kind = path.suffix.lower().lstrip(".")
    if kind not in KINDS:
        raise DocTraceError("%s: not a DOCX, PPTX, XLSX or PDF file" % path.name)
    return kind


def _text_of(xml_value: str) -> str:
    return html.unescape(_TAG_TEXT_RE.sub("", xml_value or "")).strip()


def _font_places(name: str, text: str) -> list[tuple[str, str]]:
    """(regex kind, font name) of every font use in one XML part."""
    out: list[str] = []
    for tag in _RFONTS_RE.findall(text):
        out += [m.group(2) for m in _RFONTS_ATTR_RE.finditer(tag)]
    out += [m.group(2) for m in _WFONT_RE.finditer(text)]
    out += [m.group(2) for m in _A_FONT_RE.finditer(text)]
    if name.startswith("xl/") and re.search(r"(?:styles|sharedStrings|comments\d*)\.xml$", name):
        out += [m.group(2) for m in _X_FONT_RE.finditer(text)]
    return [html.unescape(v) for v in out]


def _xml_parts(z: zipfile.ZipFile) -> dict[str, str]:
    out = {}
    for info in z.infolist():
        if info.filename.endswith((".xml", ".rels")) and info.file_size <= 64_000_000:
            out[info.filename] = z.read(info).decode("utf-8", "replace")
    return out


def _value_findings(place: str, value: str, names: _Names, fixable: bool, note: bool) -> list[Finding]:
    tool = _TOOL_RE.search(value)
    if tool:
        # a content field that names a tool ("generated by python-docx") is a trace, not content: the fix of an
        # office file empties it
        return [Finding("tool", place, "names %s" % tool.group(1), True, fixable or (note and place.startswith("docProps")))]
    if names.hit(value):
        # reported, not blocking: a deliverable may name its customer (B-089); only a font of class name blocks
        return [Finding("name", place, "a registered name", False, fixable)]
    if note:
        return [Finding("property", place, "set (content, left as it is)", False, False)]
    return [Finding("property", place, "set", False, fixable)]


def _office_report(path: Path, kind: str, names: _Names) -> Report:
    rep = Report(str(path), kind)
    owner = owner_name()
    try:
        with zipfile.ZipFile(path) as z:
            members = z.namelist()
            parts = _xml_parts(z)
    except (zipfile.BadZipFile, OSError, RuntimeError) as err:
        raise DocTraceError("%s: cannot be read as an office file (%s)" % (path.name, type(err).__name__)) from None
    f = rep.findings
    core = parts.get("docProps/core.xml", "")
    for m in _CORE_RE.finditer(core):
        tag, value = m.group(2), _text_of(m.group(3) or "")
        if tag not in CORE_FIELDS or not value:
            continue
        place = "docProps/core.xml %s" % tag
        if tag in ("creator", "lastModifiedBy"):
            if value == owner:
                continue
            got = _value_findings(place, value, names, True, False)
            if got[0].cls == "property":
                got = [Finding("author", place, "not the owner", False, True)]
            f += got
        elif tag == "revision":
            f.append(Finding("property", place, "set", False, True))
        else:
            f += _value_findings(place, value, names, False, True)
    app = parts.get("docProps/app.xml", "")
    for m in _APP_RE.finditer(app):
        tag, value = m.group(1), _text_of(m.group(2) or "")
        if tag in APP_CLEARED and value:
            f += _value_findings("docProps/app.xml %s" % tag, value, names, True, False)
    custom = parts.get(_CUSTOM_PART, "")
    for m in _CUSTOM_RE.finditer(custom):
        pname, value = html.unescape(m.group(1)), _text_of(m.group(2))
        if pname.startswith("MSIP_Label"):
            if not any(x.cls == "label" and x.place == _CUSTOM_PART for x in f):
                f.append(Finding("label", _CUSTOM_PART, "a sensitivity label (MSIP_Label)", False, True))
            continue
        got = _value_findings("%s property" % _CUSTOM_PART, pname + " " + value, names, True, False)
        if got[0].cls == "property":
            got = [Finding("custom-property", "%s property" % _CUSTOM_PART, "set", False, True)]
        f += got
    for label in _LABEL_PARTS:
        if label in members:
            f.append(Finding("label", label, "a sensitivity label part", False, True))
    for m in members:
        if _PROVENANCE_PART.search(m):
            f.append(Finding("provenance", m, "a provenance or content credential part: reported and kept, "
                             "say yourself whether the file leaves with it", False, False))
        elif m.endswith("/") or _STANDARD_PART.match(m):
            continue
        else:
            f.append(Finding("unknown-part", m, "a part outside the standard layout (an AI provenance marker of "
                             "Office has no published name): look at it before the file leaves", False, False))
    for m in members:
        if _THUMB_PART.match(m):
            f.append(Finding("thumbnail", m, "a picture of the first page", False, True))
        if _EMBED_FONT_PART.search(m):
            f.append(Finding("embedded-font", m, "an embedded font", False, True))
    # comments, tracked changes, hidden text
    comments = 0
    for name, text in parts.items():
        if kind == "docx" and name == "word/comments.xml":
            comments += len(re.findall(r"<w:comment\b", text))
        elif kind == "pptx" and name.startswith("ppt/comments/"):
            comments += len(re.findall(r"<(?:p|p188):cm\b", text))
        elif kind == "xlsx" and re.match(r"xl/(?:comments\d*|threadedComments/.*)\.xml$", name):
            comments += len(re.findall(r"<(?:comment|threadedComment)\b", text))
    if comments:
        f.append(Finding("comment", "comments", "%d comment(s): read them, then --accept-changes%s" % (
            comments, "" if kind == "docx" else " is for DOCX, remove them in the office program"), False, False))
    for name, text in sorted(parts.items()):
        if kind != "docx" or not name.startswith("word/"):
            continue
        n = len(_TRACK_RE.findall(text))
        if n:
            f.append(Finding("tracked-change", name, "%d tracked change(s): accept or reject them, or "
                             "--accept-changes" % n, False, False))
        if name != "word/styles.xml":
            v = len(_VANISH_RE.findall(text))
            if v:
                f.append(Finding("hidden-text", name, "%d run(s) of hidden text (w:vanish)" % v, False, False))
    # fonts
    fonts: dict[str, list[str]] = {}
    for name, text in sorted(parts.items()):
        for font in _font_places(name, text):
            if not is_standard_font(font):
                fonts.setdefault(font, [])
                if name not in fonts[font]:
                    fonts[font].append(name)
    for i, (font, where) in enumerate(sorted(fonts.items()), 1):
        is_name = names.hit(font)
        f.append(Finding("name" if is_name else "font", ", ".join(where[:4]) + (" and more" if len(where) > 4 else ""),
                         "font %d: %s, --fix sets %s" % (i, "a registered name" if is_name else
                                                         "outside rules/standard-fonts.txt", REPLACEMENT_FONT),
                         bool(is_name), True))
    # odd unicode
    for name, text in sorted(parts.items()):
        body = text[1:] if text.startswith("﻿") else text
        n = len(_ODD_RE.findall(body)) + len(_ODD_REF_RE.findall(body))
        if n:
            f.append(Finding("unicode", name, "%d invisible or direction character(s)" % n, False, True))
    if names.failed:
        f.append(Finding("name-check", "fonts and properties", "names not checked: %s" % names.failed, False, False))
    return rep


# --------------------------------------------------------------------------- PDF

def _poppler(tool: str, *args: str) -> str | None:
    exe = shutil.which(tool)
    if not exe:
        return None
    try:
        r = subprocess.run([exe, *args], capture_output=True, timeout=POPPLER_TIMEOUT, check=False)
    except (OSError, subprocess.SubprocessError):
        return None
    if r.returncode != 0:
        return None
    return r.stdout.decode("utf-8", "replace")


def _pdf_report(path: Path, names: _Names) -> Report:
    rep = Report(str(path), "pdf")
    f = rep.findings
    info = _poppler("pdfinfo", "-enc", "UTF-8", str(path))
    if info is None:
        if not shutil.which("pdfinfo"):
            raise DocTraceError("the poppler tools are missing, install poppler-utils")
        raise DocTraceError("%s: pdfinfo cannot read it" % path.name)
    owner = owner_name()
    for line in info.splitlines():
        key, _, value = line.partition(":")
        key, value = key.strip(), value.strip()
        if key not in PDF_FIELDS or not value:
            continue
        place = "Info %s" % key
        if key == "Author" and value == owner:
            continue
        if key in ("Title", "Subject", "Keywords"):
            f += _value_findings(place, value, names, False, True)
        else:
            got = _value_findings(place, value, names, False, False)
            if key == "Author" and got[0].cls == "property":
                got = [Finding("author", place, "not the owner", False, False)]
            f += got
    meta = _poppler("pdfinfo", "-meta", str(path)) or ""
    for tag in XMP_TOOL_FIELDS:
        m = re.search(r"<%s\b[^>]*>(.*?)</%s>" % (re.escape(tag), re.escape(tag)), meta, re.S)
        value = _text_of(m.group(1)) if m else ""
        if value:
            got = _value_findings("XMP %s" % tag, value, names, False, False)
            if got[0].cls == "property":
                got = [Finding("xmp", "XMP %s" % tag, "a tool or id field", False, False)]
            f += got
    fonts = _poppler("pdffonts", str(path)) or ""
    seen: dict[str, None] = {}
    for line in fonts.splitlines()[2:]:
        parts = line.split()
        if parts and not is_standard_font(parts[0]):
            seen.setdefault(re.sub(r"^[A-Z]{6}\+", "", parts[0]), None)
    for i, font in enumerate(seen, 1):
        is_name = names.hit(re.sub(r"[-,]", " ", font))
        f.append(Finding("name" if is_name else "font", "pdffonts", "font %d: %s" % (
            i, "a registered name" if is_name else "outside rules/standard-fonts.txt"), bool(is_name), False))
    text = _poppler("pdftotext", "-enc", "UTF-8", str(path), "-") or ""
    n = len(_ODD_RE.findall(text))
    if n:
        f.append(Finding("unicode", "text", "%d invisible or direction character(s)" % n, False, False))
    if names.failed:
        f.append(Finding("name-check", "fonts and properties", "names not checked: %s" % names.failed, False, False))
    if any(x.cls not in ("property", "name-check") for x in f):
        rep.notes.append("a PDF is reported only: build it again from its source with awb pdf (or awb docx and "
                         "export) after the source is clean")
    return rep


def report(path: Path, register_path: Path | None = None) -> Report:
    """The findings of one file. Raises DocTraceError for another kind or a file that cannot be read."""
    path = Path(path)
    kind = _kind(path)
    names = _Names(register_path)
    if kind == "pdf":
        return _pdf_report(path, names)
    return _office_report(path, kind, names)


# --------------------------------------------------------------------------- the fix of an office file

_NS = {"dc": "http://purl.org/dc/elements/1.1/",
       "cp": "http://schemas.openxmlformats.org/package/2006/metadata/core-properties"}


def _set_core(text: str, owner: str) -> str:
    esc = html.escape(owner, quote=False)
    for tag, prefix in (("creator", "dc"), ("lastModifiedBy", "cp")):
        pat = re.compile(r"<%s:%s\b[^>]*?(?:/>|>.*?</%s:%s>)" % (prefix, tag, prefix, tag), re.S)
        new = '<%s:%s xmlns:%s="%s">%s</%s:%s>' % (prefix, tag, prefix, _NS[prefix], esc, prefix, tag)
        m = pat.search(text)
        if m:
            # the first one carries the owner, a second one (if a writer left two) goes
            text = text[:m.start()] + new + pat.sub("", text[m.end():])
        else:
            text = text.replace("</cp:coreProperties>", new + "</cp:coreProperties>", 1)
    for tag, prefix in (("title", "dc"), ("subject", "dc"), ("description", "dc"), ("keywords", "cp"),
                        ("category", "cp")):
        text = re.sub(r"<%s:%s\b([^>]*?)>(.*?)</%s:%s>" % (prefix, tag, prefix, tag),
                      lambda m: "<%s:%s%s/>" % (prefix, tag, m.group(1)) if _TOOL_RE.search(_text_of(m.group(2)))
                      else m.group(0), text, flags=re.S)
    return re.sub(r"<cp:revision\b[^>]*?(?:/>|>.*?</cp:revision>)", "", text, flags=re.S)


def _clear_app(text: str) -> str:
    for tag in APP_CLEARED:
        text = re.sub(r"<%s\b[^>]*?(?:/>|>[^<]*</%s>)" % (tag, tag), "", text)
    return text


def _accept_docx(text: str) -> str:
    for tag in ("rPrChange", "pPrChange", "sectPrChange", "tblPrChange", "trPrChange", "tcPrChange",
                "tblGridChange", "numberingChange"):
        text = re.sub(r"<w:%s\b[^>]*/>" % tag, "", text)
        text = re.sub(r"<w:%s\b[^>]*>.*?</w:%s>" % (tag, tag), "", text, flags=re.S)
    text = re.sub(r"<w:(?:moveFromRange|moveToRange)(?:Start|End)\b[^>]*/>", "", text)
    for tag in ("del", "moveFrom"):
        text = re.sub(r"<w:%s\b[^>]*/>" % tag, "", text)
        text = re.sub(r"<w:%s\b[^>]*>.*?</w:%s>" % (tag, tag), "", text, flags=re.S)
    for tag in ("ins", "moveTo"):
        text = re.sub(r"<w:%s\b[^>]*/>" % tag, "", text)
        text = re.sub(r"<w:%s\b[^>]*>|</w:%s>" % (tag, tag), "", text)
    text = re.sub(r"<w:comment(?:RangeStart|RangeEnd|Reference)\b[^>]*/>", "", text)
    return text


def _replace_fonts(name: str, text: str, bad: set[str]) -> str:
    def sub(m: re.Match) -> str:
        return m.group(1) + (REPLACEMENT_FONT if html.unescape(m.group(2)) in bad else m.group(2)) + m.group(3)

    text = _RFONTS_RE.sub(lambda t: _RFONTS_ATTR_RE.sub(sub, t.group(0)), text)
    text = _WFONT_RE.sub(sub, text)
    text = _A_FONT_RE.sub(sub, text)
    if name.startswith("xl/") and re.search(r"(?:styles|sharedStrings|comments\d*)\.xml$", name):
        text = _X_FONT_RE.sub(sub, text)
    if name == "docProps/app.xml":
        text = _LPSTR_RE.sub(sub, text)
    return text


def _odd(text: str) -> str:
    head = "﻿" if text.startswith("﻿") else ""
    body = text[len(head):]
    body = body.replace(" ", " ")
    body = _ODD_REF_RE.sub(lambda m: " " if (m.group(1) or "").lower() == "202f" or m.group(2) == "8239" else "", body)
    return head + _ODD_RE.sub("", body)


def _rel_base(rels_name: str) -> str:
    folder = posixpath.dirname(posixpath.dirname(rels_name))
    return folder


def _drop_rels(rels_name: str, text: str, dropped: set[str]) -> str:
    base = _rel_base(rels_name)

    def keep(m: re.Match) -> str:
        target = re.search(r'\bTarget="([^"]*)"', m.group(0))
        if not target or 'TargetMode="External"' in m.group(0):
            return m.group(0)
        t = html.unescape(target.group(1))
        full = posixpath.normpath(t.lstrip("/") if t.startswith("/") else posixpath.join(base, t))
        return "" if full in dropped else m.group(0)

    return re.sub(r"<Relationship\b[^>]*?(?:/>|>.*?</Relationship>)", keep, text, flags=re.S)


def fix(path: Path, out: Path | None = None, accept_changes: bool = False,
        register_path: Path | None = None) -> Path:
    """Write the cleaned copy of an office file to `out` (default FILE.clean.ext) and return its path. The copy is
    written beside and renamed into place, so `out` may be the file itself (--in-place)."""
    path = Path(path)
    kind = _kind(path)
    if kind not in OFFICE:
        raise DocTraceError("%s: a PDF is reported only, build it again from its source with awb pdf" % path.name)
    out = Path(out) if out is not None else path.with_name(path.stem + CLEAN_SUFFIX + path.suffix)
    owner = owner_name()
    with zipfile.ZipFile(path) as z:
        infos = z.infolist()
        data = {i.filename: z.read(i) for i in infos}
    parts = {n: d.decode("utf-8", "replace") for n, d in data.items() if n.endswith((".xml", ".rels"))}
    bad = set()
    for name, text in parts.items():
        bad.update(x for x in _font_places(name, text) if not is_standard_font(x))
    dropped = {n for n in data if _THUMB_PART.match(n) or _EMBED_FONT_PART.search(n)
               or n in _LABEL_PARTS or n == _CUSTOM_PART}
    if accept_changes and kind == "docx":
        dropped |= {n for n in data if _DOCX_COMMENT_PARTS.match(n)}
    new: dict[str, bytes] = {}
    for name, raw in data.items():
        if name in dropped:
            continue
        if name not in parts:
            new[name] = raw
            continue
        text = parts[name]
        before = text
        if name == "docProps/core.xml":
            text = _set_core(text, owner)
        elif name == "docProps/app.xml":
            text = _clear_app(text)
        elif name.endswith(".rels"):
            text = _drop_rels(name, text, dropped)
        elif name == "[Content_Types].xml":
            text = re.sub(r'<Override\b[^>]*\bPartName="/([^"]*)"[^>]*/>',
                          lambda m: "" if m.group(1) in dropped else m.group(0), text)
        if kind == "docx" and name == "word/fontTable.xml":
            text = re.sub(r"<w:embed(?:Regular|Bold|Italic|BoldItalic)\b[^>]*/>", "", text)
        if kind == "docx" and name == "word/settings.xml":
            text = re.sub(r"<w:(?:embedTrueTypeFonts|embedSystemFonts|saveSubsetFonts)\b[^>]*/>", "", text)
        if kind == "pptx" and name == "ppt/presentation.xml":
            text = re.sub(r"<p:embeddedFontLst\b.*?</p:embeddedFontLst>", "", text, flags=re.S)
            text = re.sub(r'\s(?:embedTrueTypeFonts|saveSubsetFonts)="[^"]*"', "", text)
        if accept_changes and kind == "docx" and name.startswith("word/"):
            text = _accept_docx(text)
        if bad:
            text = _replace_fonts(name, text, bad)
        text = _odd(text)
        new[name] = raw if text == before else text.encode("utf-8")
    tmp = out.with_name(".%s.tmp" % out.name)
    with zipfile.ZipFile(tmp, "w", zipfile.ZIP_DEFLATED) as z:
        for info in infos:
            if info.filename in new:
                zi = zipfile.ZipInfo(info.filename, info.date_time)
                zi.compress_type = zipfile.ZIP_DEFLATED
                zi.external_attr = info.external_attr
                z.writestr(zi, new[info.filename])
    os.replace(tmp, out)
    return out


# --------------------------------------------------------------------------- lines and the command

def lines(rep: Report, name: str | None = None) -> list[str]:
    shown = name or rep.file
    out = ["%s: %s, %d finding(s), %d blocking" % (shown, rep.kind, len(rep.findings), len(rep.blocking))]
    for f in rep.findings:
        out.append("  %s  %s  %s%s" % (f.cls, f.place, f.hint, " (blocking)" if f.blocking else ""))
    out += ["  note: %s" % n for n in rep.notes]
    if rep.fixed:
        out.append("  cleaned copy: %s" % rep.fixed)
    return out


def fix_command(path: Path) -> str:
    return "awb doc clean %s --fix --in-place" % path


def blocking_summary(rep: Report) -> str:
    """One line for a refusal: the classes and places of the blocking findings, never a value."""
    return "; ".join("%s in %s" % (f.cls, f.place) for f in rep.blocking)


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="awb doc clean", description="technical traces of tools, AI or the customer "
                                 "in a DOCX, PPTX, XLSX or PDF: properties, comments, tracked changes, hidden text, "
                                 "fonts, labels, thumbnails and invisible characters; class and place, never a name")
    add_arguments(ap)
    args = ap.parse_args(argv)
    return run(args)


def add_arguments(ap: argparse.ArgumentParser) -> None:
    ap.add_argument("files", metavar="FILE", nargs="+", type=Path, help="a .docx, .pptx, .xlsx or .pdf file")
    ap.add_argument("--fix", action="store_true", help="write a cleaned copy FILE.clean.ext beside the file: author "
                    "= the owner, tool fields, custom properties, labels, thumbnails and embedded fonts removed, "
                    "other fonts Calibri, invisible characters out (a PDF is reported only)")
    ap.add_argument("--in-place", action="store_true", help="with --fix: replace the file itself")
    ap.add_argument("--accept-changes", action="store_true", help="with --fix: accept the tracked changes of a DOCX "
                    "and remove its comments")
    ap.add_argument("--json", action="store_true", help="one JSON object per file")


def run(args: argparse.Namespace) -> int:
    if (args.in_place or args.accept_changes) and not args.fix:
        print("awb doc clean: --in-place and --accept-changes go with --fix", file=sys.stderr)
        return 2
    worst = 0
    for path in args.files:
        try:
            rep = report(path)
            if args.fix and rep.kind in OFFICE:
                done = fix(path, path if args.in_place else None, accept_changes=args.accept_changes)
                after = report(done)
                after.fixed = str(done)
                rep = after
        except (DocTraceError, OSError, zipfile.BadZipFile) as err:
            print("awb doc clean: %s" % (err if isinstance(err, DocTraceError) else
                                         "%s: cannot be read (%s)" % (Path(path).name, type(err).__name__)),
                  file=sys.stderr)
            worst = 2
            continue
        if args.json:
            print(json.dumps(rep.as_dict(), ensure_ascii=False))
        else:
            print("\n".join(lines(rep)))
        if rep.blocking and worst == 0:
            worst = 1
    return worst


if __name__ == "__main__":
    sys.exit(main())
