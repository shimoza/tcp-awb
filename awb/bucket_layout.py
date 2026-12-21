"""The layout and the limits of the owner bucket, in one place for every side (F1 step 9): `awb bucket`, the key
service (`awb/tcp/keys_exchange.py`), the exchange (`awb/tcp/xchg.py`) and the materials service of the console.

One layout for both buckets (the owner's yes of 2026-12-05, docs/bucket-layout.md): one working folder per
project, `<YYYY-MM>/<project-code>/`, the month the project was created. Results lie flat in it, what the owner sends
or opens at the top and the source and working copies in `src/` (`place_of`, 2026-12-09); `in/` holds the owner's
originals before the intake and `emails/` the project's correspondence (the owner's word of 2026-12-11: what he asks
and the mail of customers or partners), both read only through the intake; `_archive/` keeps older versions and older issues of a name. Files that belong to no
project lie under `shared/` (`shared/inbox/`, `shared/images/`). The older forms (`out/` of the owner bucket,
`<code>/from-session/<date>/<kind>/` and `inbox/` of the lab bucket) are still read while `awb bucket relayout`
moves them. The gateway imports no module of awb and keeps its own copy of `MAX_UPLOAD`; tests/test_bucket_layout.py
holds the two equal. Standard library only, no setting and no call: `awb/bucket.py` reads the settings and talks to
the bucket.
"""
from __future__ import annotations

import re

IN = "in/"
EMAILS = "emails/"
"""The correspondence of a project folder (the owner's word of 2026-12-11): what the owner asks and the mail that comes
from customers or partners. Originals as in/: they enter the project through the intake and its anonymisation alone,
never read raw by a session. The layout grows only by the owner's word."""
ORIGINALS = (IN, EMAILS)
"""The folders of the originals of a project folder, in/ first: `awb import CODE` and the take of the exchange read
both and keep the folder of each file in what they report."""
OUT = "out/"
"""The results folder of the old layout: written no more, still read until the move (`awb bucket relayout`)."""
SHARED = "shared/"
SHARED_INBOX = SHARED + "inbox/"
SHARED_IMAGES = SHARED + "images/"
OLD_INBOX = "inbox/"
"""The inbox of the old layout, still read until the move."""
INBOXES = (SHARED_INBOX, OLD_INBOX)
"""Every inbox prefix a reader looks at, the new one first."""
ARCHIVE = "_archive"
SRC = "src/"
"""Source and working copies of a project folder (PROPOSAL of 2026-12-09, accepted): every Markdown file, every
Russian reading copy and the text evidence. What the owner sends or opens lies at the top (`place_of`)."""
SRC_SUFFIXES = frozenset((".md", ".markdown", ".json", ".txt", ".log", ".csv", ".tsv", ".yaml", ".yml", ".ps1",
                          ".sh", ".tf", ".pem", ""))
"""The suffixes that go to src/ whatever the language: Markdown, text evidence and scripts, a file without one."""
INPUT = "input/"
"""The sanitised copies of the intake in a project folder of the lab bucket (the owner's yes of 2026-12-09): each
copy the intake wrote for the project, under `<YYYY-MM-DD>-<words>.md` (`input_name`), put by the key service alone
after every intake (awb/tcp/keys_exchange.py `put_input_copy`). Never an original and never a held file. No result:
`is_result` leaves it out, `awb fetch` never takes it, a session reads it and never deletes it."""
INPUT_WORDS_MAX = 40
"""The most characters of the words of an input copy's name."""
FRONT, SOURCE = "front", "src"
MAIL = "mail"
"""The place of `awb xchg put --mail` (the owner's word of 2026-12-18): a mail draft and its page go into `emails/`
of the project's folder of the lab bucket. The intake reads in/ and emails/ of the owner bucket only, never the lab
bucket, so a draft is never taken back as material."""
ISSUE_DAYS = 3
"""An older issue of a name moves to _archive/ once a newer issue of the name is this many days old (the owner's
yes of 2026-12-09: two letters of the same kind he has not sent yet stay side by side)."""
LAB_INDEX = "INDEX.md"
"""The list of what a project put, beside its files in the lab bucket (written by the key service)."""
KEEP = ".keep"
KEEP_TEXT = b"keeps this folder visible in S3 clients; ignored by awb\n"
"""The small file in in/ and out/ of every project folder: some S3 clients cannot open an empty folder. Every
reader of in/ and out/ ignores it (`is_keep`)."""
OWNER_BUCKET = "awb"
"""The owner bucket when no setting names one: `awb bucket` (`settings()`) and keys.conf (owner_bucket)."""
REGION = "eu-de"
DATASET_PREFIX = "datasets/tcp-facts/"
"""Where `awb dataset put` writes in the owner bucket: <date>/<file> and LATEST."""
REPORTS_PREFIX = "reports/"
"""Where `awb report --codes --put` writes in the owner bucket: owner calls only, a session's calls never reach it."""
REPORT_KEYS = frozenset(REPORTS_PREFIX + n for n in ("projects.csv", "projects.meta.json", "projects-kpi.csv",
                                                     "projects-kpi.meta.json"))
"""The files of reports/ the owner's CLI may put: the codes file of his report workbook, the KPI file
(awb/reportkpi.py) and their sidecars."""
INVENTORY_PREFIX = REPORTS_PREFIX + "inventory/"
"""Where the coded inventories of the move plan lie (awb/inventory.py): the laptop's of `awb clean inventory --put`
with his own key, the host's and the buckets' of `awb files inventory`."""
PLAN_PREFIX = REPORTS_PREFIX + "plan/"
"""Where `awb files plan --put` writes the laptop part of the move plan: <stamp>/PLAN.tsv, the one file there."""
PLAN_FILE = "PLAN.tsv"


def plan_key(stamp: str) -> str:
    """reports/plan/<stamp>/PLAN.tsv, the key of the laptop part of a move plan (`awb files plan --put`)."""
    return "%s%s/%s" % (PLAN_PREFIX, stamp, PLAN_FILE)


TIDY_PREFIX = REPORTS_PREFIX + "tidy/"
"""Where `awb files tidy` puts the row log of a run that carried out the bucket rows of a plan: <stamp>/LOG.tsv."""
TIDY_FILE = "LOG.tsv"


def tidy_key(stamp: str) -> str:
    """reports/tidy/<stamp>/LOG.tsv, the key of the row log of `awb files tidy` (task BK3)."""
    return "%s%s/%s" % (TIDY_PREFIX, stamp, TIDY_FILE)


MONTH = r"[0-9]{4}-(?:0[1-9]|1[0-2])"
"""A month folder of the top of the owner bucket, <YYYY-MM>, without its slash (`awb bucket`)."""
WEB_MONTH = r"\d{4}-(?:0[1-9]|1[0-2])"
"""The month as the web mode of the key service spells it (`keys_exchange.WEB_MONTH_RE`, `_WEB_FOLDER_RE`): its
\\d also takes the digits of other scripts. Kept as it was (F1 step 9 changes no behaviour)."""
MAX_UPLOAD = 25 * 1024 * 1024
"""One file of the owner's console into a project's in/ and the most the materials service reads of one object."""
MAX_MB = 100
"""The default of max_mb in keys.conf: the most the key service moves in one object."""
CONSOLE_SUFFIXES = frozenset((".md", ".txt", ".csv", ".tsv", ".json", ".yaml", ".yml", ".pdf", ".docx", ".xlsx",
                              ".pptx", ".odt", ".ods", ".odp"))
"""The files the owner's console puts into in/ and imports from a bucket (the materials service)."""
TEXT_SUFFIXES = (".md", ".txt", ".csv", ".tsv", ".json", ".yaml", ".yml", ".log", ".tf", ".py", ".sh", ".xml",
                 ".html", ".htm", ".ini", ".conf", ".cfg", ".toml", ".sql", ".ps1", ".rst")
"""Text files of the exchange (`xchg.TEXT_SUFFIXES`)."""
IMAGE_SUFFIXES = (".png", ".jpg", ".jpeg", ".gif", ".webp", ".svg")
"""Pictures of the exchange: one crosses into from-session/ only with --image and a reason."""


def is_keep(key: str) -> bool:
    """True for the .keep file of a layout folder (by its last segment)."""
    return key.rsplit("/", 1)[-1] == KEEP


def original_folder(folder: str, key: str) -> str | None:
    """The folder of the originals (in/ or emails/) `key` lies in below the project folder `folder`, None outside
    both."""
    if isinstance(key, str) and key.startswith(folder):
        for sub in ORIGINALS:
            if key.startswith(folder + sub):
                return sub
    return None


def folder_of(month: str, code: str) -> str:
    """The folder of a project under a month (<YYYY-MM> without its slash): <YYYY-MM>/<code>/."""
    return "%s/%s/" % (month, code)


# --------------------------------------------------------------------------- names (docs/bucket-layout.md)

VERSION_PART = r"[0-9]{1,3}\.[0-9]{1,3}"
"""The version MAJOR.MINOR of a deliverable as one word of a name (`lz-guide-de-1.3`, awb/deliverables.py): the one
place a dot stands inside a stem (the owner's word of 2026-12-15)."""
NAME_RE = r"[a-z0-9]+(?:-(?:%s|[a-z0-9]+))*(?:\.[a-z0-9]{1,5})?" % VERSION_PART
"""A file name of the layout: lowercase words by meaning joined by hyphens, a version MAJOR.MINOR as one of them
(`lz-guide-de-1.3.pdf`), a plain extension."""
NAME_MAX = 80
LANG_SUFFIXES = ("de", "ru")
"""The language suffixes a name carries; English carries none."""


def plain_words(text: str, limit: int = 60) -> str:
    """`text` as lowercase words joined by hyphens: every character outside a-z and 0-9 parts words (ä, ö, ü and ß
    are spelled out), at most `limit` characters cut at a word. Empty when no word is left."""
    import unicodedata

    text = (text or "").lower().replace("ä", "ae").replace("ö", "oe").replace("ü", "ue").replace("ß", "ss")
    text = unicodedata.normalize("NFKD", text).encode("ascii", "ignore").decode("ascii")
    words = [w for w in "".join(c if c.isalnum() else " " for c in text).split() if w]
    out = ""
    for w in words:
        nxt = w if not out else out + "-" + w
        if len(nxt) > limit:
            break
        out = nxt
    return out


def with_lang(words: str, lang: str | None) -> str:
    """`words` with -de or -ru at the end for a German or Russian document; English and an unknown language add
    nothing, nor does a name that already ends with the suffix."""
    if lang in LANG_SUFFIXES and not words.endswith("-" + lang):
        return "%s-%s" % (words, lang) if words else lang
    return words


def stamp(t=None) -> str:
    """`2026-12-05-1815`: the German minute (Europe/Berlin) a name carries when its document is issued again. A
    naive `t` is UTC; without `t`, now. (The same zone as awb/when.py; this module imports no module of awb.)"""
    import datetime as dt

    try:
        from zoneinfo import ZoneInfo

        zone = ZoneInfo("Europe/Berlin")
    except Exception:
        zone = dt.timezone.utc
    t = t or dt.datetime.now(dt.timezone.utc)
    if t.tzinfo is None:
        t = t.replace(tzinfo=dt.timezone.utc)
    return t.astimezone(zone).strftime("%Y-%m-%d-%H%M")


def layout_name(name: str, lang: str | None = None) -> str:
    """A file name in the layout: its stem as plain words (`plain_words`), the language suffix, its extension in
    lower case when it is a plain one. `file` when no word is left."""
    import os

    stem, ext = os.path.splitext(name or "")
    ext = ext.lower() if 2 <= len(ext) <= 6 and ext[1:].isalnum() and ext[1:].isascii() else ""
    words = with_lang(plain_words(stem) or "file", lang)
    return words + ext


def stamped(name: str, t=None) -> str:
    """`name` with the German stamp before its extension: the name of a document issued more than once."""
    import os

    stem, ext = os.path.splitext(name)
    return "%s-%s%s" % (stem, stamp(t), ext)


_ISSUE_RE = re.compile(r"^(.+?)-(\d{4}-\d{2}-\d{2}-\d{4})(?:-\d{1,2})?$")


def issue_of(stem: str) -> tuple[str, str | None]:
    """(the words of a name without its issue stamp, the stamp `2026-12-05-1815` or None): `reply-de-2026-12-05-1815-2`
    gives `reply-de` and `2026-12-05-1815`, `reply-de` gives itself and None."""
    m = _ISSUE_RE.match(stem or "")
    return (m.group(1), m.group(2)) if m else (stem, None)


MAIL_WORDS = frozenset(("mail", "email", "emails", "mails", "reply", "replies", "letter", "letters", "antwort"))
"""The words of a kind or a name that make a put a mail (the owner's word of 2026-12-21: a mail lies in emails/ and
nowhere else, whatever the session asked)."""


def is_mail(words: str, kind: str | None = None) -> bool:
    """True when the kind or one word of the name (split at - and _) is one of MAIL_WORDS: reply-ru, mail,
    calico-mail-2026-12-19, --kind reply."""
    parts = {w for w in re.split(r"[-_.\s]+", (words or "").lower()) if w}
    return bool(parts & MAIL_WORDS) or (kind or "").lower() in MAIL_WORDS


def place_of(name: str, lang: str | None = None) -> str:
    """FRONT or SOURCE for a file `name` of a project folder, by its suffix and its language alone (never the
    session's choice): every Markdown file, text evidence, a script, a file without a suffix and every Russian file
    (`lang` ru or a name whose words end with -ru) go to src/; the HTML page, pdf, docx, xlsx, pptx, pictures and
    every other deliverable stay at the top."""
    import os

    stem, ext = os.path.splitext(name or "")
    words = re.sub(r"-%s$" % VERSION_PART, "", issue_of(stem)[0])
    if ext.lower() in SRC_SUFFIXES or lang == "ru" or words == "ru" or words.endswith("-ru"):
        return SOURCE
    return FRONT


def is_result(folder: str, key: str) -> bool:
    """A result of a project folder: a file at its top or in its src/, or one of out/ of the old layout. Never in/,
    emails/, input/ (the sanitised copies of the intake), _archive/, a .keep, the lab INDEX.md or a folder mark."""
    if not key.startswith(folder) or key.endswith("/"):
        return False
    rest = key[len(folder):]
    if rest.startswith(ORIGINALS + (INPUT,)):
        return False
    if rest.startswith(OUT):
        rest = rest[len(OUT):]
    elif rest.startswith(SRC):
        rest = rest[len(SRC):]
    return bool(rest) and "/" not in rest and rest not in (KEEP, LAB_INDEX)


def inbox_rel(key: str) -> str | None:
    """The path of `key` under an inbox (shared/inbox/ or the old inbox/), None outside both."""
    for prefix in INBOXES:
        if key.startswith(prefix):
            return key[len(prefix):]
    return None


# --------------------------------------------------------------------------- input/ (sanitised copies of the intake)

KIND_WORDS = {"docx": "document", "odt": "document", "pdf": "document", "html": "page", "xlsx": "sheet",
              "ods": "sheet", "csv": "table", "pptx": "slides", "odp": "slides", "eml": "mail", "mbox": "mails",
              "msg": "mail", "text": "notes", "json": "data", "svg": "drawing", "zip": "archive", "tar": "archive",
              "image": "picture"}
"""The words of an input copy whose content gives no title: by the kind the intake read (awb/extract KINDS)."""
_GENERIC_RE = re.compile(r"^(?:slide|sheet|page|table|part|section|tab|f)(?: ?\d+)?$")
_TOKEN_RE = re.compile(r"\[[^\]\n]{0,40}\]|<[^>\n]{0,80}>|\bF-[A-Z0-9]{4}(?:\.\d+)*\b")
_REPLY_WORDS = frozenset(("re", "aw", "fw", "fwd", "wg", "sv"))
_LOOSE_WORDS = frozenset(("a", "an", "the", "and", "or", "of", "for", "with", "to", "on", "in", "at", "by", "from",
                          "und", "oder", "mit", "fuer", "von", "der", "die", "das", "zu", "im", "am"))
_HEADING_RE = re.compile(r"^#{1,6}\s+(.+?)\s*#*\s*$")
_SUBJECT_RE = re.compile(r"^subject:\s*(.+)$", re.IGNORECASE)
_META_RE = re.compile(r"^- (file id|kind|path|state|notes): ?(.*)$")
_HEADER_LINE_RE = re.compile(r"^[A-Za-z][A-Za-z -]{0,20}:\s")


def _title_words(line: str) -> str:
    """The plain words of one title line: wipe tokens ([person 1]), angle brackets and file ids left out; empty for a
    generic heading (Slide 2, Sheet1) or a line of no letter."""
    words = plain_words(_TOKEN_RE.sub(" ", line), INPUT_WORDS_MAX).split("-")
    while words and words[0] in _REPLY_WORDS:
        words = words[1:]
    while words and words[-1] in _LOOSE_WORDS:
        words = words[:-1]
    words = "-".join(words)
    if not words or not re.search(r"[a-z]", words) or _GENERIC_RE.fullmatch(words.replace("-", " ")):
        return ""
    return words


def input_words(text: str, kind: str | None = None) -> str:
    """The words of the name of an input copy, from its content and never from the owner's file name: the subject of
    a mail, else the first heading of the copy's body, else its first short line that reads as a title (at most 60
    characters, no sentence, no header or list line), else the words of its kind (`KIND_WORDS`, `copy` when unknown).
    Plain words (`plain_words`), at most INPUT_WORDS_MAX characters. `text` is the copy as the intake wrote it: its
    `# F-XXXX` line and its list of file id, kind, path, state and notes come first and are no title."""
    lines = (text or "").splitlines()
    body, i = [], 0
    while i < len(lines) and (not lines[i].strip() or lines[i].startswith("# F-") or _META_RE.match(lines[i])):
        m = _META_RE.match(lines[i])
        if m and m.group(1) == "kind" and not kind:
            kind = m.group(2).strip()
        i += 1
    body = [x.strip() for x in lines[i:]]
    for line in body[:40]:
        m = _SUBJECT_RE.match(line)
        if m and _title_words(m.group(1)):
            return _title_words(m.group(1))
    for line in body:
        m = _HEADING_RE.match(line)
        if m and _title_words(m.group(1)):
            return _title_words(m.group(1))
    for line in body[:20]:
        if not line:
            continue
        if len(line) <= 60 and not line.endswith((".", ":", ",", ";", "?", "!")) and not _HEADER_LINE_RE.match(line) \
                and not line.startswith(("|", "-", "*", ">", "+", "`", "{", "[", "<")) and _title_words(line):
            return _title_words(line)
        break
    return KIND_WORDS.get((kind or "").strip().lower(), "copy")


def input_name(date: str, text: str, kind: str | None = None) -> str:
    """`2026-12-09-call-notes.md`: the German date of the import (`YYYY-MM-DD`) and the words of the copy
    (`input_words`). A name taken in input/ gets the German minute at the end, as a put does (the key service)."""
    return "%s-%s.md" % (date, input_words(text, kind))
