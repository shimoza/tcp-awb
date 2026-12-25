"""The finished reports and letters on the console, to read and to copy at the work computer (the owner's word of
2026-12-25: the bucket behind the company VPN fails every two or three days).

Two sources, both read only:

- the desk's folder `presentations/console/` of the owner's repository (not in git): `shared/` holds the reports every
  login may read, `reports/` and `letters/` are the owner's alone. A file gets there because someone put it there; a
  subfolder may carry the project code.
- `deliverables/` of every project folder: the owner's alone.

Served by the materials service (awb/tcp/web/materials_api.py) behind the gateway:

    GET /api/reports             every login: the texts of shared/, nothing else
    GET /api/reports/item?id=    one of them
    GET /api/owner/texts         owner host only: every text of both sources
    GET /api/owner/texts/item?id=
    GET /api/owner/texts/mail?id=    the same text as a mail file (.eml) with its pictures, to open and send

A text goes out only after the name and secret check of the doors (`check.screen`): a name is masked, a text with a
secret is withheld as a whole with the kind of the hit, never its value. When the check cannot run nothing goes out.
The owner sees the pictures of a text (awb/tcp/web/letter_pictures.py); a reader of the shared reports gets their words
alone. An id is a hash of the place of the file and is looked up in the listing: no path ever comes from a request.
"""
from __future__ import annotations

import hashlib
import os
import re
import stat
from datetime import datetime, timezone
from email.message import EmailMessage
from email.policy import SMTP
from pathlib import Path

from awb import check, codes, config, mdhtml, ownerwait, register
from awb.tcp.web import letter_pictures

READER_ROWS = "/api/reports"
READER_ITEM = READER_ROWS + "/item"
OWNER_ROWS = "/api/owner/texts"
OWNER_ITEM = OWNER_ROWS + "/item"
READER_PATHS = (READER_ROWS, READER_ITEM)
OWNER_MAIL = OWNER_ROWS + "/mail"
OWNER_TEXT_PATHS = (OWNER_ROWS, OWNER_ITEM, OWNER_MAIL)
PATHS = READER_PATHS + OWNER_TEXT_PATHS

FOLDER_ENV = "AWB_CONSOLE_TEXTS"
SHARED, REPORTS, LETTERS = "shared", "reports", "letters"
MAX_BYTES = 512 * 1024
MAX_FILES = 5000
WITHHELD_TITLE = "Title withheld"
DOWN = "The texts cannot be checked for names right now. Nothing is shown."
WITHHELD = "This text is withheld: open the file in its project."
GONE = "This text is no longer there. Read the list again."

_ID = re.compile(r"^[0-9a-f]{16}$")
_LANG = re.compile(r"^(?P<stem>.+)[.-](?P<lang>en|de|ru)$")
_LETTER = re.compile(r"(?:^|[-_.])(?:mail|email|letter|reply|answer|cover|antwort|brief|anschreiben|costmail)(?:[-_.]|$)")
_CODE = re.compile(codes.TCP_PROJECT)
_SUBJECT = re.compile(r"^\s*(?:\*\*)?(?:Subject|Betreff|Тема)\s*:\s*(?:\*\*)?\s*(?P<text>\S.*?)\s*(?:\*\*)?\s*$")

_CLOSING = re.compile(r"^((?:Best|Kind|Warm|Many|Viele|Beste|Mit|Freundliche|Schöne|С уважением|Best wishes|Regards|Thanks)"
                      r"[^\n.:|]{0,30},?)[ \t]*\n(?=\S)", re.M)


class Refused(Exception):
    def __init__(self, status: int, message: str):
        super().__init__(message)
        self.status = status


def folder() -> Path:
    """The desk's folder, beside the build diary of the owner's repository."""
    named = os.environ.get(FOLDER_ENV)
    return Path(named) if named else ownerwait.build_open_file().parents[1] / "presentations" / "console"


def _files(root: Path):
    """(path, stat) of every markdown file under `root`; no link is followed, a hidden or prompt file is left out."""
    for top, dirs, names in os.walk(root, followlinks=False):
        dirs[:] = sorted(d for d in dirs if not d.startswith("."))
        for name in sorted(names):
            if name.startswith(".") or not name.endswith(".md") or name.endswith(".prompt.md"):
                continue
            path = Path(top) / name
            try:
                st = os.lstat(path)
            except OSError:
                continue
            if stat.S_ISREG(st.st_mode) and 0 < st.st_size <= MAX_BYTES:
                yield path, st


def _split(name: str) -> tuple[str, str]:
    """(the name without its language, the language or ""): mail-de.md and mail.de.md belong to mail.md."""
    stem, lang = name[:-3], ""
    while (m := _LANG.match(stem)) is not None:
        stem, lang = m["stem"], lang or m["lang"]
    return stem, lang


def _read(path: Path) -> str:
    fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_CLOEXEC)
    with os.fdopen(fd, "rb") as f:
        return f.read(MAX_BYTES).decode("utf-8", "replace")


class _Text:
    """One file: where it lies, whom it is for and what its name says."""

    def __init__(self, path: Path, st: os.stat_result, root: Path, group: str, project: str | None):
        rel = path.relative_to(root)
        self.path, self.changed, self.size = path, st.st_mtime, st.st_size
        self.stamp = (str(path), st.st_mtime_ns, st.st_size)
        self.id = hashlib.sha256(("%s\0%s\0%s" % (group, project or "", rel)).encode()).hexdigest()[:16]
        self.shared = group == SHARED
        self.stem, self.lang = _split(path.name)
        code = _CODE.search(str(rel))
        self.project = project or (code[0] if code else None)
        self.letter = group == LETTERS or (group == "project" and bool(_LETTER.search(self.stem.lower())))
        self.key = (group, project or "", str(rel.parent), self.stem)


class Texts:
    """`owner` False: the shared reports alone."""

    _titles: dict = {}

    def __init__(self, p: config.Paths | None = None, owner: bool = False, root: Path | None = None):
        self.p, self.owner, self.root = p or config.paths(), owner, root or folder()

    def _all(self) -> list[_Text]:
        out = []
        for group in (SHARED, REPORTS, LETTERS) if self.owner else (SHARED,):
            top = self.root / group
            if not top.is_symlink():
                out += [_Text(f, st, top, group, None) for f, st in _files(top)]
        if self.owner:
            try:
                homes = sorted(self.p.projects_root.iterdir())
            except OSError:
                raise Refused(503, "The project folders cannot be read.") from None
            for home in homes:
                top = home / "deliverables"
                if codes.is_project_code(home.name) and not home.is_symlink() and not top.is_symlink():
                    out += [_Text(f, st, top, "project", home.name) for f, st in _files(top)]
        out.sort(key=lambda t: t.changed, reverse=True)
        return out[:MAX_FILES]

    def _screen(self, text: str) -> check.Screened:
        try:
            return check.screen(text, check.checker(self.p.register), mask=True, allow=check.patterns.ENTRY_KEPT)
        except (register.RegisterError, OSError):
            raise Refused(503, DOWN) from None

    def _name(self, all_: list[_Text]) -> dict:
        """{stamp: title}: the first heading of every text, checked like the text and kept until the file changes. The
        new ones are checked in one pass; only when that finds something each is checked on its own."""
        new = {}
        for t in all_:
            if t.stamp not in self._titles:
                try:
                    text = _read(t.path)
                except OSError:
                    text = ""
                new[t.stamp] = (mdhtml.md_title(text, "") or _subject(text) or t.stem.replace("-", " "))[:200]
        if new:
            clean = not self._screen("\n\n".join(new.values())).found
            if len(self._titles) > 2 * MAX_FILES:
                self._titles.clear()
            for stamp, title in new.items():
                self._titles[stamp] = title if clean or not self._screen(title).found else WITHHELD_TITLE
        return self._titles

    def rows(self) -> dict:
        """One row per text, its language versions together, the newest first."""
        groups: dict[tuple, list[_Text]] = {}
        for t in self._all():
            group = groups.setdefault(t.key, [])
            if any(o.lang == t.lang for o in group):        # two files of one language are two texts
                groups[t.key + (t.path.name,)] = [t]
            else:
                group.append(t)
        for group in groups.values():
            group.sort(key=lambda t: ("", "en", "de", "ru").index(t.lang))
        titles, rows = self._name([group[0] for group in groups.values()]), []
        for group in groups.values():
            first = group[0]
            rows.append({"id": first.id, "kind": "letter" if first.letter else "report", "project": first.project,
                         "title": titles.get(first.stamp, WITHHELD_TITLE), "shared": first.shared,
                         "changed": _when(max(t.changed for t in group)),
                         "versions": [{"id": t.id, "lang": t.lang or "original"} for t in group]})
        rows.sort(key=lambda r: r["changed"], reverse=True)
        return {"rows": rows}

    def _open(self, ident: str) -> tuple[_Text, check.Screened, str]:
        """(the text, what the check found, its words with every name blanked) of one id."""
        if not _ID.fullmatch(ident or ""):
            raise Refused(400, "Invalid request.")
        t = next((t for t in self._all() if t.id == ident), None)
        if t is None:
            raise Refused(404, GONE)
        try:
            text = _read(t.path)
        except OSError:
            raise Refused(404, GONE) from None
        seen = self._screen(text)
        return t, seen, seen.text if seen.found else text

    def _body(self, shown: str, picture) -> str:
        try:
            return mdhtml.md_body(_closing(_without_subject(shown)), picture)
        except register.RegisterError:
            raise Refused(503, DOWN) from None

    def item(self, ident: str) -> dict:
        t, seen, shown = self._open(ident)
        out = {"id": t.id, "changed": _when(t.changed), "lang": t.lang or "original", "found": list(seen.found),
               "withheld": seen.text is None, "subject": "", "html": "", "pictures": 0, "missing": []}
        if seen.text is not None:
            out["subject"] = _subject(shown)
            if not self.owner:
                out["html"] = self._body(shown, letter_pictures.alt_only)
                return out
            pics = letter_pictures.Pictures(self.p, t.path.parent)
            out["html"] = self._body(shown, pics.html_of)
            out["pictures"], out["missing"] = len(pics.shown), pics.missing
        return out

    def mail(self, ident: str) -> dict:
        """The text as a mail file: opened in a mail program it is a new mail with its pictures inside, to be sent
        after a look (X-Unsent)."""
        t, seen, shown = self._open(ident)
        if seen.text is None:
            raise Refused(409, WITHHELD)
        pics = letter_pictures.Pictures(self.p, t.path.parent, cid=True)
        body = self._body(shown, pics.html_of)
        msg = EmailMessage(policy=SMTP)
        msg["Subject"] = _subject(shown)
        msg["X-Unsent"] = "1"
        msg.set_content(_plain(shown), cte="base64")
        msg.add_alternative("<html><body>%s</body></html>" % mail_html(body), subtype="html", cte="base64")
        for n, (fmt, raw) in enumerate(pics.shown, start=1):
            msg.get_payload()[1].add_related(raw, "image", letter_pictures.TYPES[fmt].split("/")[1],
                                             cid="<%s>" % letter_pictures.content_id(n), disposition="inline",
                                             filename="picture-%d.%s" % (n, fmt))
        return {"id": t.id, "mail": msg.as_bytes().decode("ascii"), "pictures": len(pics.shown),
                "missing": pics.missing}


def mail_html(body: str) -> str:
    """The style at the elements themselves, a mail program keeps no other (the page does the same in mailHtml)."""
    body = re.sub(r"<table\b[^>]*>", '<table style="border-collapse:collapse">', body)
    body = re.sub(r"<(th|td)>", r'<\1 style="border:1px solid #999;padding:4px 8px;text-align:left;vertical-align:top;'
                                r'font-size:11pt">', body)
    body = re.sub(r"<(pre|code)>", r'<\1 style="font-family:Consolas,monospace;font-size:10pt">', body)
    return '<div style="font-family:Calibri,Arial,sans-serif;font-size:11pt">%s</div>' % body


def _plain(text: str) -> str:
    """The words of a text for a mail program that shows no HTML."""
    text = mdhtml._MD_IMAGE_RE.sub(lambda m: "[%s]" % (m[1] or "Picture"), _without_subject(text))
    return re.sub(r"\*\*|`", "", text).strip() + "\n"


def _subject(text: str) -> str:
    """The subject line of a letter: one of its first lines that are not empty."""
    for line in [x for x in text.splitlines() if x.strip()][:6]:
        if m := _SUBJECT.match(line):
            return m["text"]
    return ""


def _without_subject(text: str) -> str:
    """The text without its subject line: that one is copied on its own."""
    lines = text.splitlines()
    for i, line in enumerate(lines[:20]):
        if _SUBJECT.match(line) and _subject(text):
            return "\n".join(lines[:i] + lines[i + 1:])
    return text


def _closing(text: str) -> str:
    """The name under a closing line stays on a line of its own: markdown would join the two."""
    return _CLOSING.sub(lambda m: m[1] + "\n\n", text)


def _when(stamp: float) -> str:
    return datetime.fromtimestamp(stamp, timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
