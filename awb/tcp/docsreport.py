"""Proven errors of the official documentation of T Cloud Public (TCP) as drafts of Bug Report issues (Q-0033).

    awb docs report find [--all]              the knowledge base facts a draft may start from
    awb docs report draft KB-XXXX --spec FILE|- [--offline]
    awb docs report list [--all]              the drafts, with the folder they lie in
    awb docs report show DR-NNNN              one draft: its file, its evidence and the text of the issue
    awb docs report approve DR-NNNN           the owner's yes for one draft; nothing is posted
    awb docs report drop DR-NNNN --why TEXT   a draft that will not be posted

Nothing here writes to GitHub. A draft is a file on the owner's side; the owner reads every one and says yes per
item. Posting an approved draft is a separate step of his and is not part of this command.

A candidate comes from one place only: an active fact of the knowledge base with the grade live (a dated live call,
the evidence of a lab run or the price API), inside its check period, whose source names that evidence and whose
statement itself records that the documentation says something else. A fact that only says a thing is undocumented
is a gap, not an error, and is no candidate. `find` lists these facts and counts what it left out and why.

`draft` takes such a fact and a specification (JSON): the page of the docs mirror (`<repository>/<document>/source/
....rst`), a quote from that page and the texts of the form. It refuses unless all of this holds:

- the fact is a candidate as above;
- the page is a file of the docs mirror, the mirror of its repository is at most MIRROR_MAX_DAYS old and the quote
  stands on the page as written (white space aside); with `"empty": true` instead of a quote the page carries
  nothing below its title;
- the same quote stands on the page as GitHub serves it now, read with one plain GET (`--offline` skips this and
  the draft says so);
- the repository carries the Bug Report issue form and every field the form requires is filled, and the form asks
  for no required field this command does not know;
- no text of the issue carries a registered name, a register or project code, a knowledge base or draft id, a
  tenant alias, an account or resource id, an address, an internal path, a lab run id, a secret or a word of the
  owner's blocklist. A refusal names the field and the kind, never the value.

The draft is `<store>/DR-NNNN.md`: a header for the owner (the fact, its check date, the page, the commit of the
mirror, how the page was read), a line `---` and below it the issue exactly as it would be posted: the title and one
`### Label` block per field of the form, as GitHub renders a form. The quote stands in a code block: it is the
text of the page as written and no check of the house style reads it. The document URL is built from the path of the
page and `otcdocs_doc_link` of the document's conf.py; the documentation website itself is never fetched (it blocks
robots). `approve` runs the screen again over the text as it stands then (the owner may have edited it), records the
date and the SHA-256 of the text and prints where the issue would be opened. An approved text that is edited later
is a draft again for `list`.

The store is AWB_DOCS_REPORTS or the folder docs-reports of the owner's presentations folder, outside git. `view`
gives the rows for the owner status (awb/tcp/owner.py, the field docs_reports), which the console shows.

Exit codes: 0 ok, 1 refused or nothing found, 2 usage or error.
"""
from __future__ import annotations

import datetime as dt
import fcntl
import hashlib
import json
import os
import re
import sys
import urllib.error
import urllib.request
from contextlib import contextmanager
from pathlib import Path
from typing import Callable

from awb import codes, config, gate, kb, normalize

ORG = "opentelekomcloud-docs"
SITE = "https://docs.otc.t-systems.com"
RAW = "https://raw.githubusercontent.com/%s/%s/%s/%s"
BLOB = "https://github.com/%s/%s/blob/%s/%s"
NEW_ISSUE = "https://github.com/%s/%s/issues/new?template=%s"
STORE_ENV = "AWB_DOCS_REPORTS"
FORM_FOLDER = ".github/ISSUE_TEMPLATE"
FORM_NAME = "Bug Report"
MIRROR_MAX_DAYS = 14
"""A page is quoted from a mirror of its repository that is at most this old; an older one is refreshed first."""
QUOTE_MIN, QUOTE_MAX = 12, 600
TEXT_MAX = 4000
TITLE_MAX = 120
FETCH_MAX = 4 * 1024 * 1024
FETCH_SECONDS = 30
ROWS_MAX = 200
STATES = ("draft", "approved", "dropped")
HEADER = ("id", "state", "repo", "form", "kb", "grade", "checked", "evidence", "page", "mirror_commit", "page_read",
          "drafted", "approved", "text_sha256", "dropped", "why")
SEPARATOR = "---"
ID_RE = re.compile(r"DR-[0-9]{4}")
_FILE_RE = re.compile(r"(DR-[0-9]{4})\.md")
_PAGE_RE = re.compile(r"(?P<repo>[a-z0-9][a-z0-9._-]{0,99})/(?P<doc>[a-z0-9][a-z0-9_-]{0,39})/source/"
                      r"(?P<rest>(?:[A-Za-z0-9_][A-Za-z0-9._-]{0,199}/)*[A-Za-z0-9_][A-Za-z0-9._-]{0,199}\.rst)")
_LINK_RE = re.compile(r"""^otcdocs_doc_link\s*=\s*['"](/[A-Za-z0-9._/-]{1,200}/)['"]\s*$""", re.M)
_DAY_RE = re.compile(r"[0-9]{4}-[0-9]{2}-[0-9]{2}")

# The statement of the fact itself says that the documentation states something else. A doc word and a word of
# contradiction in one sentence; "undocumented" alone is a gap and no error.
_DOC_WORD = (r"(?:documentation|docs|user guide|api reference|developer guide|umn|faq(?: page)?|help page|"
             r"docs mirror|reference)")
_SIGNALS = tuple(re.compile(p, re.I) for p in (
    r"\b(?:although|while|whereas|but|contrary to)\b[^.]{0,60}\b%s\b[^.]{0,120}\b(?:lists?|names?|states?|says?|"
    r"describes?|allows?|advertises?|shows?|documents?|calls?|gives?)\b" % _DOC_WORD,
    r"\b%s\b[^.]{0,80}\bstill (?:lists?|names?|states?|says?|shows?|advertises?|describes?)\b" % _DOC_WORD,
    r"\bnot the [^.]{0,60}\bnamed in the [^.]{0,40}\b%s\b" % _DOC_WORD,
    r"\bwhich the [^.]{0,40}\b%s\b[^.]{0,20}\bstill (?:lists?|names?|states?|says?|shows?)\b" % _DOC_WORD,
    r"\b%s\b[^.]{0,60}\b(?:is|are) (?:wrong|incorrect|outdated|empty)\b" % _DOC_WORD,
))
_EVIDENCE = (("lab run", re.compile(r"\blab run\b", re.I)),
             ("price API", re.compile(r"\bprice api\b", re.I)),
             ("live call", re.compile(r"\blive\b|\b(?:GET|POST|PUT|PATCH|DELETE|HEAD) /", re.I)))
"""What the source of a live fact must name, first match wins: the kind of evidence behind it."""
PROOF_WORDS = {"lab run": "in a live test", "price API": "against the public price API",
               "live call": "in a live test"}
"""How the issue names the kind of evidence."""

# What no text of an issue may carry, besides the name check, the codes and the gate classes (kind, pattern).
_SCREEN = (
    ("code", re.compile(r"(?<![\w-])(?:%s|%s|DR-[0-9]{4})(?![\w-])" % (codes.KB_ANY_LENGTH, codes.FILE_ID))),
    ("tenant", re.compile(r"(?<![\w-])(?:tcp|test|otc)-[0-9]{5,6}(?![\w-])", re.I)),
    ("tenant", re.compile(r"\bOTC-?EU-?(?:DE|NL|CH)-?[0-9]{8,}\b", re.I)),
    ("id", re.compile(r"(?<![0-9a-f])[0-9a-f]{32}(?![0-9a-f])", re.I)),
    ("id", re.compile(r"\b[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}\b", re.I)),
    ("address", re.compile(r"(?<![0-9.])(?:[0-9]{1,3}\.){3}[0-9]{1,3}(?![0-9])")),
    ("address", re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}")),
    ("path", re.compile(r"(?:^|[\s(\"'`=:])(?:~|/home|/srv|/etc|/opt|/var|/tmp|/root|/run)/")),
    ("path", re.compile(r"\b(?:evidence|presentations|deliverables|notices)/")),
    ("run", re.compile(r"\brun-[0-9]{8}-[0-9]{6}(?:-[a-z0-9]+)?\b")),
)
_GATE_CLASSES = ("homepath", "secret", "token", "private-key", "blocklist")
_DASH = "\u2014"

SPEC_KEYS = ("page", "quote", "empty", "title", "impact", "detail", "preconditions", "reproduce", "result",
             "expected")
DESCRIPTION_PARTS = (("detail", "Bug detail description"), ("preconditions", "Preconditions"),
                     ("reproduce", "How to reproduce"), ("result", "Result of the issue"),
                     ("expected", "Expected result"))
REQUIRED_TEXTS = ("title", "impact", "detail", "reproduce", "result", "expected")
KNOWN_FIELDS = ("users_impact", "url", "description", "additional_context")
"""The fields of the Bug Report form this command fills, by their id in the form."""


class ReportError(Exception):
    """The command cannot run. Fixed words, ids and counts, never a value that was given or found."""


class Refused(ReportError):
    """A draft, an approval or a drop was refused; `reasons` name fields and kinds, never values."""

    def __init__(self, reasons):
        self.reasons = [reasons] if isinstance(reasons, str) else list(reasons)
        super().__init__("; ".join(self.reasons))


# ---------------------------------------------------------------------------------------------------- the candidates

def signal(statement: str) -> bool:
    """True when the statement itself records that the documentation says something else."""
    return any(p.search(statement) for p in _SIGNALS)


def evidence(source: str) -> str:
    """The kind of live evidence the source of a fact names: lab run, price API or live call; "" for none."""
    for kind, pattern in _EVIDENCE:
        if pattern.search(source):
            return kind
    return ""


def why_not(e: kb.Entry, today: dt.date | None = None) -> str:
    """Why the fact is no candidate, "" when it is one. The order is the order of `find`'s counts."""
    if e.scope != "tcp":
        return "another scope"
    if e.retired:
        return "retired"
    if not signal(e.statement):
        return "no documentation error in the statement"
    if e.grade != "live":
        return "not proven live"
    if kb.is_due(e, today):
        return "check date passed"
    if not evidence(e.source):
        return "no live evidence in the source"
    return ""


def candidates(where=None, today: dt.date | None = None) -> tuple[list[kb.Entry], dict[str, int]]:
    """(the candidate facts sorted by check date, newest first; the count per reason of the facts whose statement
    records a documentation error and that are left out all the same)."""
    out, left = [], {}
    for e in kb.load(where):
        reason = why_not(e, today)
        if not reason:
            out.append(e)
        elif reason not in ("another scope", "retired", "no documentation error in the statement"):
            left[reason] = left.get(reason, 0) + 1
    return sorted(out, key=lambda e: (e.checked, e.id), reverse=True), left


# ------------------------------------------------------------------------------------------------- the docs mirror

def mirror_docs() -> Path:
    from awb.tcp import mirror

    return mirror.root() / mirror.DOCS


def _small(path: Path, cap: int = FETCH_MAX) -> str:
    with open(path, "rb") as stream:
        raw = stream.read(cap + 1)
    if len(raw) > cap:
        raise ReportError("a file of the docs mirror is too large")
    return raw.decode("utf-8", "replace")


def flat(text: str) -> str:
    """The text with every run of white space as one blank."""
    return " ".join(text.split())


def page_of(rel: str, docs: Path, today: dt.date) -> dict:
    """The page REL of the docs mirror: repo, document, the path inside the repository, its text, the commit and the
    day of the mirror, the public address of the page. Refused for a path that is no page of a mirror in date."""
    m = _PAGE_RE.fullmatch(rel) if isinstance(rel, str) else None
    if not m or ".." in rel.split("/"):
        raise Refused("page: not a page of the docs mirror (<repository>/<document>/source/<path>.rst)")
    repo, doc = m.group("repo"), m.group("doc")
    try:
        manifest = json.loads(_small(docs / "MANIFEST.json"))
        row = manifest["repos"][repo]
        commit, at = row["commit"], row["at"]
        day = dt.date.fromisoformat(at[:10])
    except (OSError, ValueError, KeyError, TypeError):
        raise Refused("page: its repository is not in the manifest of the docs mirror") from None
    if not isinstance(commit, str) or not re.fullmatch(r"[0-9a-f]{40}", commit):
        raise Refused("page: the docs mirror names no commit for its repository")
    if (today - day).days > MIRROR_MAX_DAYS:
        raise Refused("page: the mirror of its repository is older than %d days, run awb mirror docs first"
                      % MIRROR_MAX_DAYS)
    path = docs / rel
    try:
        if path.is_symlink() or not path.is_file() or docs.resolve() not in path.resolve().parents:
            raise OSError
        text = _small(path)
        link = _LINK_RE.search(_small(docs / repo / doc / "source" / "conf.py", 256 * 1024))
    except OSError:
        raise Refused("page: no such page in the docs mirror") from None
    if not link:
        raise Refused("page: its document names no public address (otcdocs_doc_link)")
    return {"repo": repo, "doc": doc, "path": rel[len(repo) + 1:], "text": text, "commit": commit,
            "mirror_day": day.isoformat(),
            "url": SITE + link.group(1) + m.group("rest")[:-len(".rst")] + ".html"}


def body_text(rst: str) -> str:
    """What a page carries below its title: every line that is not blank, a label, a field line or the underline of
    the title. A directive (a table of contents, an include, a picture) counts as content."""
    lines = [ln for ln in rst.splitlines()
             if ln.strip() and not re.fullmatch(r"\.\. _[^:]+:\s*", ln) and not re.fullmatch(r":[a-z_-]+:.*", ln)
             and not re.fullmatch(r"\s*([=\-~^\"'#*+`])\1{2,}\s*", ln)]
    return flat(" ".join(lines[1:]))


def fetch_page(url: str) -> str:
    """One plain GET of a public source file; ReportError when it cannot be read."""
    req = urllib.request.Request(url, headers={"User-Agent": "awb-docs-report (Architect Workbench)"})
    try:
        with urllib.request.urlopen(req, timeout=FETCH_SECONDS) as resp:
            raw = resp.read(FETCH_MAX + 1)
    except (urllib.error.URLError, OSError, ValueError):
        raise ReportError("the page could not be read from GitHub") from None
    if len(raw) > FETCH_MAX:
        raise ReportError("the page on GitHub is too large")
    return raw.decode("utf-8", "replace")


def form_of(repo: str, docs: Path) -> dict:
    """The Bug Report issue form of the repository as its mirror holds it: {"file", "title", "fields"} with fields
    as [{"id", "label", "required"}] in the order of the form. Refused for a repository without the form."""
    folder = docs / repo / FORM_FOLDER
    try:
        names = sorted(n for n in os.listdir(folder) if n.endswith((".yml", ".yaml")) and n != "config.yml")
    except OSError:
        names = []
    for name in names:
        try:
            text = _small(folder / name, 256 * 1024)
        except OSError:
            continue
        if not re.search(r"^name:\s*['\"]?%s['\"]?\s*$" % re.escape(FORM_NAME), text, re.M):
            continue
        title = re.search(r"^title:\s*['\"]?(.*?)['\"]?\s*$", text, re.M)
        fields, cur = [], None
        for line in text.splitlines():
            m = re.match(r"\s*- type:\s*([a-z]+)\s*$", line)
            if m:
                cur = {"type": m.group(1), "id": "", "label": "", "required": False}
                fields.append(cur)
                continue
            if cur is None:
                continue
            m = re.match(r"\s+(id|label):\s*['\"]?(.*?)['\"]?\s*$", line)
            if m and not cur[m.group(1)]:
                cur[m.group(1)] = m.group(2)
            elif re.match(r"\s+required:\s*true\s*$", line):
                cur["required"] = True
        fields = [{k: f[k] for k in ("id", "label", "required")} for f in fields if f["type"] != "markdown"]
        if not fields or any(not f["id"] or not f["label"] for f in fields):
            raise Refused("form: the Bug Report form of the repository cannot be read")
        return {"file": name, "title": title.group(1) if title else "", "fields": fields}
    raise Refused("form: the repository carries no Bug Report issue form")


# ------------------------------------------------------------------------------------------------------- the screen

def screen(texts: dict[str, str], register_path: Path | None = None) -> list[str]:
    """What stops the texts of an issue from leaving, as `field: kind` lines without a value; [] when all are clean.
    Raises ReportError when the name check cannot run: the screen fails closed."""
    out = []
    reg = kb.register_of(register_path)
    try:
        kb._require_register(reg)
    except kb.KBError as err:
        raise ReportError(str(err)) from None
    for field, text in texts.items():
        kinds = []
        norm = normalize.normalize(text).text
        try:
            hits = kb._name_hits(text, reg)
        except kb.KBError as err:
            raise ReportError(str(err)) from None
        if any(isinstance(h, dict) and h.get("cls") == "name" for h in hits):
            kinds.append("name")
        if max(sum(codes.count_codes(text)), sum(codes.count_codes(norm))) or codes.PROJECT_RE.search(text):
            kinds.append("code")
        for kind, pattern in _SCREEN:
            if kind not in kinds and (pattern.search(text) or pattern.search(norm)):
                kinds.append(kind)
        for cls in _GATE_CLASSES:
            if cls in gate.DETECTORS and kb._count(text, norm, gate.DETECTORS[cls]) and cls not in kinds:
                kinds.append(cls)
        if _DASH in text:
            kinds.append("em-dash")
        if any(ord(c) < 32 and c not in "\n\t" for c in text):
            kinds.append("control character")
        out += ["%s: %s" % (field, k) for k in kinds]
    return out


# -------------------------------------------------------------------------------------------------------- the store

def store() -> Path:
    return Path(os.environ.get(STORE_ENV) or Path.home() / "tcp-awb/presentations/docs-reports")


def owner_side() -> None:
    if config.is_work_user():
        raise ReportError("the drafts lie on the owner's side; the work user never runs awb docs report")


@contextmanager
def _locked(folder: Path):
    folder.mkdir(parents=True, exist_ok=True, mode=0o700)
    fd = os.open(folder / ".lock", os.O_RDWR | os.O_CREAT | os.O_NOFOLLOW, 0o600)
    try:
        fcntl.flock(fd, fcntl.LOCK_EX)
        yield
    finally:
        os.close(fd)


def _write(path: Path, text: str) -> None:
    tmp = path.with_name(".%s.tmp" % path.name)
    fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC | os.O_NOFOLLOW, 0o600)
    with os.fdopen(fd, "w", encoding="utf-8") as stream:
        stream.write(text)
    os.replace(tmp, path)


def render(head: dict, issue: str) -> str:
    return "".join("%s: %s\n" % (k, head.get(k, "")) for k in HEADER) + SEPARATOR + "\n" + issue


def parse(text: str) -> tuple[dict, str]:
    """(header, the issue text below the line ---) of a draft file; ReportError for another shape."""
    head, sep, issue = text.partition("\n" + SEPARATOR + "\n")
    out = {}
    for line in head.splitlines():
        key, colon, value = line.partition(":")
        if not colon or key not in HEADER or key in out:
            raise ReportError("a draft file has an unexpected header")
        out[key] = value.strip()
    if not sep or set(out) != set(HEADER) or not ID_RE.fullmatch(out["id"]) or out["state"] not in STATES:
        raise ReportError("a draft file has an unexpected header")
    return out, issue


def text_hash(issue: str) -> str:
    return hashlib.sha256(issue.strip().encode("utf-8")).hexdigest()


def state_of(head: dict, issue: str) -> str:
    """The state `list` shows: an approved draft whose text changed after the yes is a draft again."""
    if head["state"] == "approved" and head["text_sha256"] != text_hash(issue):
        return "draft"
    return head["state"]


def load(folder: Path | None = None) -> list[tuple[dict, str]]:
    """Every draft of the store, sorted by id. A missing store is an empty list."""
    folder = folder or store()
    try:
        names = sorted(n for n in os.listdir(folder) if _FILE_RE.fullmatch(n))
    except FileNotFoundError:
        return []
    out = []
    for name in names:
        head, issue = parse(_small(folder / name, 256 * 1024))
        if head["id"] + ".md" != name:
            raise ReportError("a draft file does not carry its own id")
        out.append((head, issue))
    return out


def get(draft_id: str, folder: Path | None = None) -> tuple[dict, str]:
    if not isinstance(draft_id, str) or not ID_RE.fullmatch(draft_id):
        raise ReportError("the argument is not a draft id (DR-NNNN)")
    try:
        return parse(_small((folder or store()) / (draft_id + ".md"), 256 * 1024))
    except FileNotFoundError:
        raise ReportError("no draft %s" % draft_id) from None


def title_of(issue: str) -> str:
    first = issue.lstrip("\n").split("\n", 1)[0]
    return first[len("title:"):].strip() if first.startswith("title:") else ""


def fields_of(issue: str) -> dict[str, str]:
    """{"title": ..., label: text} of the issue text of a draft."""
    out = {"title": title_of(issue)}
    for block in re.split(r"(?m)^### ", issue)[1:]:
        label, _, text = block.partition("\n")
        out[label.strip()] = text.strip()
    return out


def view(folder: Path | None = None) -> dict:
    """{"readable", "folder", "rows"} for the owner status: the drafts that are not dropped, newest first, each with
    its id, state, repository, fact, check date, title, page address, day and file name."""
    folder = folder or store()
    try:
        drafts = load(folder)
    except (ReportError, OSError):
        return {"readable": False, "folder": str(folder), "rows": []}
    rows = [{"id": h["id"], "state": state_of(h, issue), "repo": h["repo"], "kb": h["kb"], "checked": h["checked"],
             "title": title_of(issue)[:TITLE_MAX + 20], "url": _url_of(issue), "drafted": h["drafted"],
             "file": h["id"] + ".md"} for h, issue in reversed(drafts) if h["state"] != "dropped"]
    return {"readable": True, "folder": str(folder), "rows": rows[:ROWS_MAX]}


def _url_of(issue: str) -> str:
    m = re.search(r"%s/[A-Za-z0-9._/-]+\.html" % re.escape(SITE), issue)
    return m.group(0) if m else ""


# -------------------------------------------------------------------------------------------------------- the draft

def _spec(raw: str) -> dict:
    try:
        spec = json.loads(raw)
    except ValueError:
        raise Refused("the specification is not JSON") from None
    if not isinstance(spec, dict) or not set(spec) <= set(SPEC_KEYS):
        raise Refused("the specification takes these keys only: %s" % ", ".join(SPEC_KEYS))
    reasons = []
    for key in SPEC_KEYS:
        if key == "empty":
            if not isinstance(spec.get(key, False), bool):
                reasons.append("empty: true or false")
            continue
        value = spec.get(key, "")
        if not isinstance(value, str) or len(value) > TEXT_MAX:
            reasons.append("%s: a text of at most %d characters" % (key, TEXT_MAX))
        else:
            spec[key] = value.strip()
    if reasons:
        raise Refused(reasons)
    missing = [k for k in REQUIRED_TEXTS if not spec[k]]
    if missing:
        raise Refused(["%s: missing" % k for k in missing])
    if len(spec["title"]) > TITLE_MAX or "\n" in spec["title"]:
        raise Refused("title: one line of at most %d characters" % TITLE_MAX)
    if spec.get("empty") and spec["quote"]:
        raise Refused("quote: an empty page has no quote")
    if not spec.get("empty") and not QUOTE_MIN <= len(flat(spec["quote"])) <= QUOTE_MAX:
        raise Refused("quote: between %d and %d characters of the page as written" % (QUOTE_MIN, QUOTE_MAX))
    return spec


def _next_id(folder: Path) -> str:
    used = [int(m.group(1)[3:]) for m in (_FILE_RE.fullmatch(n) for n in os.listdir(folder)) if m]
    n = max(used, default=0) + 1
    if n > 9999:
        raise ReportError("the store is full")
    return "DR-%04d" % n


def draft(kb_id: str, spec_text: str, *, offline: bool = False, where=None, folder: Path | None = None,
          docs: Path | None = None, register_path: Path | None = None, today: dt.date | None = None,
          fetch: Callable[[str], str] | None = None) -> dict:
    """Check everything the module text names and write the draft; its header. Raises Refused or ReportError;
    nothing is written unless every check passed."""
    owner_side()
    today = today or dt.date.today()
    folder, docs = folder or store(), docs or mirror_docs()
    try:
        e = kb.get(kb_id, where)
    except kb.KBError as err:
        raise ReportError(str(err)) from None
    reason = why_not(e, today)
    if reason:
        raise Refused("%s is no candidate: %s" % (e.id, reason))
    spec = _spec(spec_text)
    page = page_of(spec["page"], docs, today)
    empty = bool(spec.get("empty"))
    quote = flat(spec["quote"])

    def carries(text: str) -> bool:
        return not body_text(text) if empty else quote in flat(text)

    if "```" in quote:
        raise Refused("quote: it carries a code fence, take a part of the page without one")
    if not carries(page["text"]):
        raise Refused("page: it carries text below its title" if empty
                      else "quote: the page of the docs mirror does not carry it as written")
    if offline:
        read = "mirror of %s, not read on GitHub" % page["mirror_day"]
    else:
        if not carries((fetch or fetch_page)(RAW % (ORG, page["repo"], "HEAD", page["path"]))):
            raise Refused("page: GitHub serves another text now (%s), the error may be fixed"
                          % ("the page is no longer empty" if empty else "the quote is gone"))
        read = "mirror of %s and GitHub on %s" % (page["mirror_day"], today.isoformat())
    form = form_of(page["repo"], docs)
    unknown = [f["id"] for f in form["fields"] if f["required"] and f["id"] not in KNOWN_FIELDS]
    if unknown:
        raise Refused("form: it requires %d field(s) this command does not fill" % len(unknown))

    description = "\n\n".join("%s:\n%s" % (label, spec[key]) for key, label in DESCRIPTION_PARTS if spec[key])
    source = BLOB % (ORG, page["repo"], page["commit"], page["path"])
    context = ["Source file of the page: %s" % source]
    context.append("The page carries no text below its title." if empty
                   else "Text of the page as it stands there:\n\n```\n%s\n```" % quote)
    context.append("The behaviour was checked on %s %s." % (e.checked, PROOF_WORDS[evidence(e.source)]))
    values = {"users_impact": spec["impact"], "url": page["url"], "description": description,
              "additional_context": "\n\n".join(context)}
    prefix = form["title"].strip()
    title = spec["title"] if not prefix or spec["title"].startswith(prefix) else "%s %s" % (prefix, spec["title"])
    texts = {"title": title, **{f["id"]: values[f["id"]] for f in form["fields"] if f["id"] in values}}
    found = screen({k: v for k, v in texts.items() if k != "url"}, register_path)
    if found:
        raise Refused(found)
    issue = "title: %s\n\n" % title + "".join(
        "### %s\n\n%s\n\n" % (f["label"], values[f["id"]]) for f in form["fields"] if f["id"] in values)

    with _locked(folder):
        for head, _ in load(folder):
            if head["state"] != "dropped" and head["kb"] == e.id and head["page"] == spec["page"]:
                raise Refused("%s already reports this fact for this page" % head["id"])
        head = dict.fromkeys(HEADER, "")
        head.update(id=_next_id(folder), state="draft", repo="%s/%s" % (ORG, page["repo"]), form=form["file"],
                    kb=e.id, grade=e.grade, checked=e.checked, evidence=evidence(e.source), page=spec["page"],
                    mirror_commit=page["commit"], page_read=read, drafted=today.isoformat())
        _write(folder / (head["id"] + ".md"), render(head, issue))
    return head


def approve(draft_id: str, *, folder: Path | None = None, register_path: Path | None = None,
            today: dt.date | None = None) -> dict:
    """The owner's yes for one draft: the screen again over the text as it stands, then the state approved with the
    day and the hash of the text. Nothing is posted."""
    owner_side()
    folder = folder or store()
    with _locked(folder):
        head, issue = get(draft_id, folder)
        if head["state"] == "dropped":
            raise Refused("%s was dropped" % head["id"])
        parts = fields_of(issue)
        if len(parts) < 2 or not all(parts.values()):
            raise Refused("%s: a field of the issue is empty" % head["id"])
        url = _url_of(issue)
        found = screen({k: v.replace(url, "") if url else v for k, v in parts.items()}, register_path)
        if found:
            raise Refused(found)
        head.update(state="approved", approved=(today or dt.date.today()).isoformat(), text_sha256=text_hash(issue))
        _write(folder / (head["id"] + ".md"), render(head, issue))
    return head


def drop(draft_id: str, why: str, *, folder: Path | None = None, today: dt.date | None = None) -> dict:
    owner_side()
    folder = folder or store()
    why = flat(why or "")
    if not why or len(why) > 300 or not why.isprintable():
        raise Refused("why: one line of at most 300 characters")
    with _locked(folder):
        head, issue = get(draft_id, folder)
        head.update(state="dropped", dropped=(today or dt.date.today()).isoformat(), why=why)
        _write(folder / (head["id"] + ".md"), render(head, issue))
    return head


# ---------------------------------------------------------------------------------------------------- the command

def _where(head: dict, folder: Path) -> str:
    return str(folder / (head["id"] + ".md"))


def _post_hint(head: dict) -> list[str]:
    org, repo = head["repo"].split("/", 1)
    return ["Nothing was posted. Posting is a separate step of the owner:",
            "  the form: %s" % (NEW_ISSUE % (org, repo, head["form"])),
            "  the title and each field are the blocks below the line --- of the draft file"]


def main(argv: list[str] | None = None) -> int:
    from awb.cli import SafeParser

    ap = SafeParser(prog="awb docs", description="Proven errors of the TCP documentation as drafts of Bug Report "
                                                 "issues. Nothing is posted.")
    top = ap.add_subparsers(dest="group")
    rp = top.add_parser("report", help="find, draft, list, show, approve, drop")
    sub = rp.add_subparsers(dest="command")
    s = sub.add_parser("find", help="the live facts of the knowledge base that record an error of the documentation")
    s.add_argument("--all", action="store_true", help="the facts that already have a draft too")
    s = sub.add_parser("draft", help="a draft from a fact and a specification (JSON); refused unless proven")
    s.add_argument("kb", metavar="KB-XXXX")
    s.add_argument("--spec", required=True, metavar="FILE|-", help="JSON with %s" % ", ".join(SPEC_KEYS))
    s.add_argument("--offline", action="store_true", help="do not read the page on GitHub; the draft says so")
    s = sub.add_parser("list", help="the drafts and the folder they lie in")
    s.add_argument("--all", action="store_true", help="the dropped ones too")
    s = sub.add_parser("show", help="one draft: its file, its evidence and the text of the issue")
    s.add_argument("id", metavar="DR-NNNN")
    s = sub.add_parser("approve", help="the owner's yes for one draft; nothing is posted")
    s.add_argument("id", metavar="DR-NNNN")
    s = sub.add_parser("drop", help="a draft that will not be posted")
    s.add_argument("id", metavar="DR-NNNN")
    s.add_argument("--why", required=True, metavar="TEXT")
    try:
        args = ap.parse_args(argv)
    except SystemExit as exc:
        return 0 if exc.code in (0, None) else 2
    if args.group != "report" or not args.command:
        (rp if args.group == "report" else ap).print_usage(sys.stderr)
        return 2
    try:
        return _run(args)
    except Refused as err:
        for reason in err.reasons:
            print("awb docs report: refused: %s" % reason, file=sys.stderr)
        return 1
    except (ReportError, kb.KBError) as err:
        print("awb docs report: %s" % err, file=sys.stderr)
        return 2


def _run(args) -> int:
    owner_side()
    folder = store()
    if args.command == "find":
        found, left = candidates()
        drafted = {h["kb"]: h["id"] for h, _ in load(folder) if h["state"] != "dropped"}
        shown = [e for e in found if args.all or e.id not in drafted]
        for e in shown:
            print("%s  checked %s  %s  %s%s" % (e.id, e.checked, evidence(e.source), ", ".join(e.tags),
                                                 "  [%s]" % drafted[e.id] if e.id in drafted else ""))
            print("    %s" % flat(e.statement)[:400])
        print("%d candidate(s)%s. A candidate is a fact proven live, inside its check period, whose statement "
              "records what the documentation says instead." % (
                  len(shown), "" if args.all else ", %d more with a draft" % (len(found) - len(shown))))
        if left:
            print("Left out although the statement records a documentation error: %s."
                  % ", ".join("%s %d" % (k, v) for k, v in sorted(left.items())))
        return 0 if shown else 1
    if args.command == "draft":
        raw = sys.stdin.read() if args.spec == "-" else _small(Path(args.spec), 256 * 1024)
        head = draft(args.kb, raw, offline=args.offline)
        print("%s drafted for %s from %s (page read: %s)" % (head["id"], head["repo"], head["kb"], head["page_read"]))
        print("The draft lies here: %s" % _where(head, folder))
        print("The owner reads it and says yes with: awb docs report approve %s" % head["id"])
        return 0
    if args.command == "list":
        rows = [(h, issue) for h, issue in load(folder) if args.all or h["state"] != "dropped"]
        for h, issue in rows:
            print("%s  %-8s  %s  %s  %s" % (h["id"], state_of(h, issue), h["repo"].split("/", 1)[1], h["kb"],
                                            title_of(issue)))
        waiting = sum(1 for h, issue in rows if state_of(h, issue) == "draft")
        print("%d draft(s) in %s, %d wait for the owner's yes (awb docs report approve DR-NNNN). Nothing is posted "
              "from here." % (len(rows), folder, waiting))
        return 0
    if args.command == "show":
        head, issue = get(args.id, folder)
        print("file: %s" % _where(head, folder))
        for key in HEADER:
            if head[key] and key != "id":
                print("%s: %s" % (key, state_of(head, issue) if key == "state" else head[key]))
        print(SEPARATOR)
        print(issue, end="" if issue.endswith("\n") else "\n")
        return 0
    if args.command == "approve":
        head = approve(args.id, folder=folder)
        print("%s approved on %s: %s" % (head["id"], head["approved"], _where(head, folder)))
        print("\n".join(_post_hint(head)))
        return 0
    head = drop(args.id, args.why, folder=folder)
    print("%s dropped" % head["id"])
    return 0
