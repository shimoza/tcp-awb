"""Proven errors of the official documentation of T Cloud Public (TCP) as drafts of issues for its repositories
(Q-0033), each with its category, the type and the section of the document up front.

    awb docs report find [--all]              the knowledge base facts a draft may start from
    awb docs report draft KB-XXXX --spec FILE|- [--offline]
    awb docs report list [--all]              the drafts, with the folder they lie in
    awb docs report show DR-NNNN              one draft: its file, its evidence and the text of the issue
    awb docs report approve DR-NNNN           the owner's yes for one draft; nothing is posted
    awb docs report drop DR-NNNN --why TEXT   a draft that will not be posted
    awb docs report set DR-NNNN [--category C] [--why TEXT] [--terms "A; B"]
    awb docs report rework                    the drafts the owner sent back, each with his comment
    awb docs report rewrite DR-NNNN --spec FILE|- [--offline] [--note TEXT]
    awb docs report restore DR-NNNN           a dropped draft is a draft again
    awb docs report history DR-NNNN           every version and every action of one draft
    awb docs report record DR-NNNN URL        the address of the issue the owner opened himself
    awb docs report migrate [--spec FILE]     once on a sealed host: the drafts move into the store of the console

Nothing in this module writes to GitHub. A draft is a file on the owner's side; the owner reads every one and says
yes per item, here or in the review section of the owner console (awb/tcp/docsreview.py keeps every version and
every action). Posting an approved draft is a click of his in that console and is not part of this command.

Every draft states what it is before its text: the category (awb/tcp/docsclass.py CATEGORIES: documentation bug,
software bug, feature gap, outdated page, unclear), the type of the document (user guide, API reference) and its
section, both read from the path of the page, and the flags `out-of-date-apis` and `faq`. A page under Out-of-date
APIs is flagged so the owner decides whether it is worth an issue. The category picks the issue form of the
repository: Bug Report for an error, Feature Demand for a gap. A draft with the category `unclear` is never
approved: the owner or the drafter decides first what it is.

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

The store is AWB_DOCS_REPORTS, on a sealed host the folder docs-reports in the state folder of the materials
service once `migrate` moved the drafts there (the review section of the console writes there), else the folder
docs-reports of the owner's presentations folder, outside git. `view` gives the rows for the owner status
(awb/tcp/owner.py, the field docs_reports). A draft file written before the category existed still parses: its
category is the default, the type, the section and the flags come from its page.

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
from awb.tcp import docsclass

ORG = "opentelekomcloud-docs"
AGENT = "docs-check"
"""The User-Agent of every read of GitHub without a login (the page here, the look of awb/tcp/docsgithub.py): GitHub
asks for one; it names no tool, so no trace of the tooling reaches GitHub (the owner's word of 2026-12-05, P2-1 of the
review of that day)."""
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
STATE_STORE = "/var/lib/awb-materials/docs-reports"
"""The store on a sealed host: the materials service, which answers the review section of the owner console, runs as
the owner and may write its own state folder, never his home."""
MARKER = ".store"
STATES = ("draft", "rework", "approved", "publishing", "published", "dropped")
"""rework: the owner sent it back with a comment and the drafter rewrites it. publishing: the owner's Publish click
was taken and the post is under way or its outcome is not known. published: the issue exists, `issue` is its
address."""
HEADER = ("id", "state", "category", "category_why", "doc_type", "section", "flags", "repo", "form", "kb", "grade",
          "checked", "evidence", "page", "mirror_commit", "page_read", "drafted", "drafter", "version", "dup_terms",
          "approved", "text_sha256", "issue", "posted", "dropped", "why")
FIRST_HEADER = ("id", "state", "repo", "form", "kb", "grade", "checked", "evidence", "page", "mirror_commit",
                "page_read", "drafted", "approved", "text_sha256", "dropped", "why")
"""The header of a draft written before the category existed: every one of these keys stands in every file."""
DRAFTER = "dev"
"""Who writes the drafts today: the steering session of the development."""
ISSUE_RE = re.compile(r"https://github\.com/(%s/[a-z0-9][a-z0-9._-]{0,99})/issues/([1-9][0-9]{0,6})" % re.escape(ORG))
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
             "expected", "category", "category_why", "dup_terms")
DESCRIPTION_PARTS = (("detail", "Bug detail description"), ("preconditions", "Preconditions"),
                     ("reproduce", "How to reproduce"), ("result", "Result of the issue"),
                     ("expected", "Expected result"))
REQUIRED_TEXTS = ("title", "impact", "detail", "reproduce", "result", "expected")
KNOWN_FIELDS = ("users_impact", "url", "description", "additional_context")
"""The fields of the Bug Report form this command fills, by their id in the form."""
DEMAND_PARTS = (("detail", "Feature overview"), ("impact", "Business context"), ("result", "What happens today"),
                ("expected", "Success criteria"))
DEMAND_REQUIRED = ("title", "impact", "detail", "expected")
DEMAND_FIELDS = ("summary", "description", "doc_type", "additional_context")
"""The fields of the Feature Demand form this command fills; doc_type is its check list of document types."""
DEMAND_DOC = {"api-ref": "API"}
"""The box of that check list per document folder; every other document is the user manual (UMN)."""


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
    req = urllib.request.Request(url, headers={"User-Agent": AGENT})
    try:
        with urllib.request.urlopen(req, timeout=FETCH_SECONDS) as resp:
            raw = resp.read(FETCH_MAX + 1)
    except (urllib.error.URLError, OSError, ValueError):
        raise ReportError("the page could not be read from GitHub") from None
    if len(raw) > FETCH_MAX:
        raise ReportError("the page on GitHub is too large")
    return raw.decode("utf-8", "replace")


def form_of(repo: str, docs: Path, kind: str = docsclass.BUG) -> dict:
    """The issue form of the repository as its mirror holds it, the Bug Report form or with kind "demand" the
    Feature Demand form: {"file", "title", "fields"} with fields as [{"id", "label", "required"}] in the order of the
    form; a check list carries its "options" too. Refused for a repository without the form."""
    wanted = docsclass.FORM_NAMES[kind]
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
        if not any(re.search(r"^name:\s*['\"]?%s['\"]?\s*$" % re.escape(n), text, re.M) for n in wanted):
            continue
        title = re.search(r"^title:\s*['\"]?(.*?)['\"]?\s*$", text, re.M)
        fields, cur = [], None
        for line in text.splitlines():
            m = re.match(r"\s*- type:\s*([a-z]+)\s*$", line)
            if m:
                cur = {"type": m.group(1), "id": "", "label": "", "required": False, "options": []}
                fields.append(cur)
                continue
            if cur is None:
                continue
            m = re.match(r"\s+- label:\s*['\"]?(.*?)['\"]?\s*$", line)
            if m and cur["type"] == "checkboxes":
                cur["options"].append(m.group(1))
                continue
            m = re.match(r"\s+(id|label):\s*['\"]?(.*?)['\"]?\s*$", line)
            if m and not cur[m.group(1)]:
                cur[m.group(1)] = m.group(2)
            elif re.match(r"\s+required:\s*true\s*$", line):
                cur["required"] = True
        fields = [{k: f[k] for k in ("id", "label", "required") + (("options",) if f["options"] else ())}
                  for f in fields if f["type"] != "markdown"]
        if not fields or any(not f["id"] or not f["label"] for f in fields):
            raise Refused("form: the %s form of the repository cannot be read" % wanted[0])
        return {"file": name, "title": title.group(1) if title else "", "fields": fields}
    raise Refused("form: the repository carries no %s issue form" % wanted[0])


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


# ------------------------------------------------------------------------------------------------------- the traces

_PUBLIC_URL = re.compile(r"https://(?:docs\.otc\.t-systems\.com|github\.com/%s)/[^\s?#)]*(?=[\s)]|$)" % re.escape(ORG))
_CODE = re.compile(r"```.*?```|`[^`\n]*`", re.S)
_TRACES = (
    # (kind, pattern, where): "all" is the whole text, "prose" the text without code (the quote of the page is a
    # code block) and without the addresses of the public documentation
    ("tooling", re.compile(r"\b(?:claude|anthropic|chatgpt|codex|ai[- ](?:generated|assisted|written)|tcp-awb|awb|"
                           r"architect workbench)\b", re.I), "all"),
    ("tooling", re.compile(r"\bworkbench\b", re.I), "prose"),
    ("generated", re.compile(r"\b(?:auto-?)?generated\s+(?:by|with|using|via|from)\b|\bco-authored-by\b|"
                             r"\bsigned-off-by\b|\bon behalf of\b|\b(?:drafted|written|prepared|composed|posted|filed|"
                             r"sent|created)\s+(?:by|with|using|via)\s+(?:an?\s+|the\s+)?(?:ai|model|assistant|bot|"
                             r"tool|script|automation)\b", re.I), "all"),
    ("id", re.compile(r"(?<![\w-])(?:DR-[0-9]{4}|%s|v[0-9]{4})(?![\w-])" % codes.KB_ANY_LENGTH), "all"),
    ("path", re.compile(r"(?:^|[\s(\"'`=:])(?:~|/home|/srv|/etc|/opt|/var|/tmp|/root|/run)/|\.claude/|docs-reports|"
                        r"\b(?:evidence|presentations|deliverables|notices)/", re.I), "all"),
    ("hidden html", re.compile(r"<!--"), "all"),
    ("hidden html", re.compile(r"<\s*/?\s*(?:details|summary|span|div|img|sub|sup|a|p|br|font|style|script|meta|"
                               r"link|picture|source|svg|kbd|ins|del|small|center|table)\b[^>]*>", re.I), "prose"),
    ("hidden character", re.compile("[\u00ad\u200b-\u200f\u202a-\u202e\u2060-\u2064\ufeff]"), "all"),
    ("footer", re.compile(r"^[ ]{0,3}(?:(?:-[ ]*){3,}|(?:\*[ ]*){3,}|(?:_[ ]*){3,}|--)[ ]*$", re.M), "prose"),
)
_MENTION = re.compile(r"(?<![\w.@/])@[A-Za-z0-9](?:[A-Za-z0-9-]{0,38})(?:/[A-Za-z0-9_.-]+)?")
_ISSUE_LINK = re.compile(r"(?<![\w&/#])(?:[A-Za-z0-9-]+/[A-Za-z0-9._-]+)?#[0-9]+\b|\bGH-[0-9]+\b")
_LINK = re.compile(r"(?:https?:)?//[^\s)\]>\"'`]+", re.I)
_OWN_HOSTS = ("https://docs.otc.t-systems.com/", "https://github.com/%s/" % ORG)
TRACE_KINDS = tuple(dict.fromkeys([k for k, _, _ in _TRACES] + ["mention", "issue link", "foreign link"]))
"""Beside the traces of the tooling, what would act under the owner's account (P3-5 of the review of 2026-12-05): a
mention pings people, an issue reference links other issues, a link or a picture of another host loads or leads
outside the documentation."""


def traces(title: str, body: str) -> list[str]:
    """What in the title or the body of an issue would show that it was not written and filed by the owner alone,
    as `title: kind` and `body: kind` lines without a value; [] when there is none (the owner's word of 2026-12-05:
    wherever an issue goes, only he is visible). Kinds: tooling (a model, an assistant, the Workbench), generated (a
    "generated by" or co-author line), id (a draft id, a fact id, a version), path (a folder of the host), hidden
    html (a comment or a tag that GitHub hides or renders), hidden character (zero width or a direction mark),
    footer (a rule or a signature line). The draft id, the fact id and the versions stay on our side."""
    out = []
    for field, text in (("title", title or ""), ("body", body or "")):
        prose = _CODE.sub(" ", _PUBLIC_URL.sub(" ", text))
        kinds = []
        for kind, pattern, where in _TRACES:
            if kind not in kinds and pattern.search(text if where == "all" else prose):
                kinds.append(kind)
        outside = _CODE.sub(" ", text)
        if _MENTION.search(outside):
            kinds.append("mention")
        if _ISSUE_LINK.search(outside):
            kinds.append("issue link")
        if any(not m.group(0).startswith(_OWN_HOSTS) for m in _LINK.finditer(outside)):
            kinds.append("foreign link")
        out += ["%s: %s" % (field, k) for k in kinds]
    return out


_OWNER_WORD = re.compile(r"owner'?s\s+word\s*:", re.I)


def side_screen(texts: dict[str, str], register_path: Path | None = None) -> list[str]:
    """The screen of the texts that go with a draft but are not the issue: the search terms (they leave the host in
    the query of every look at GitHub, P2-2 of the review of 2026-12-05), the line on the category and a comment.
    The text screen, the traces of the tooling and the form of an owner decision (`owner's word: ...`), which a
    session would read as his word. `field: kind` lines, never a value."""
    texts = {k: v for k, v in texts.items() if v}
    out = screen(texts, register_path) if texts else []
    for field, text in texts.items():
        out += ["%s: %s" % (field, f.split(": ", 1)[1]) for f in traces(text, "")]
        if _OWNER_WORD.search(text):
            out.append("%s: owner's word" % field)
    return list(dict.fromkeys(out))


def final_screen(issue: str, register_path: Path | None = None) -> list[str]:
    """The screen of the text of an issue and its traces, run at the owner's yes and once more right before the
    post: [] when the issue may leave."""
    parts = fields_of(issue)
    url = _url_of(issue)
    return (screen({k: v.replace(url, "") if url else v for k, v in parts.items()}, register_path)
            + traces(*payload(issue)))


def payload(issue: str) -> tuple[str, str]:
    """(title, body) of the issue exactly as it is posted: the title and the blocks below it, as GitHub stores an
    issue that came through an issue form."""
    lines = issue.lstrip("\n")
    body = lines.split("\n", 1)[1] if "\n" in lines else ""
    return title_of(issue), body.strip() + "\n"


# -------------------------------------------------------------------------------------------------------- the store

def first_store() -> Path:
    """Where the drafts lay before the console had its review section: a folder of the owner's home."""
    return Path.home() / "tcp-awb/presentations/docs-reports"


def state_store() -> Path | None:
    """The store of a sealed host: a host file written by the seal (it names the owner) and the state folder of the
    materials service. The place is `docs_reports_store` of the host file, else STATE_STORE. None on any other host,
    a test host among them, and when the folder cannot be looked at."""
    conf = config.host_conf()
    if not conf.get("owner"):
        return None
    state = Path(conf.get("docs_reports_store") or STATE_STORE)
    try:
        return state if state.parent.is_dir() else None
    except OSError:
        return None


def store() -> Path:
    """The folder of the drafts. A store of a sealed host that cannot be read counts as not marked: the owner status
    and the commands never stop on it."""
    if os.environ.get(STORE_ENV):
        return Path(os.environ[STORE_ENV])
    state = state_store()
    try:
        marked = state is not None and (state / MARKER).is_file()
    except OSError:
        marked = False
    return state if marked else first_store()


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
    if (not sep or not set(FIRST_HEADER) <= set(out) or not ID_RE.fullmatch(out["id"])
            or out["state"] not in STATES):
        raise ReportError("a draft file has an unexpected header")
    return complete(out), issue


def complete(head: dict) -> dict:
    """The header with every key of HEADER: what a file written before the category existed does not say is the
    default category, the type, section and flags of its page, the first version and the drafter of then."""
    where = docsclass.classify(head.get("page", ""))
    known = {"category": docsclass.DEFAULT_CATEGORY, "doc_type": where["doc_type"], "section": where["section"],
             "flags": " ".join(where["flags"]), "drafter": DRAFTER, "version": "1"}
    fresh = "category" not in head
    out = {key: head.get(key, known.get(key, "") if fresh or key in ("drafter", "version") else "")
           for key in HEADER}
    if out["category"] not in docsclass.CATEGORIES or not re.fullmatch(r"[1-9][0-9]{0,3}", out["version"]):
        raise ReportError("a draft file has an unexpected header")
    return out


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

def _spec(raw: str, category: str = "") -> dict:
    """The specification as checked texts. Its category is the one it names, else `category` (the one the draft
    has), else the default; the form of the category decides which texts are required."""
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
    try:
        spec["category"] = docsclass.category(spec["category"] or category)
        spec["category_why"] = docsclass.why(spec["category_why"])
        spec["dup_terms"] = "; ".join(docsclass.terms(spec["dup_terms"]))
    except ValueError as err:
        raise Refused(str(err)) from None
    demand = docsclass.FORM_OF[spec["category"]] == docsclass.DEMAND
    missing = [k for k in (DEMAND_REQUIRED if demand else REQUIRED_TEXTS) if not spec[k]]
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


def compose(kb_id: str, spec_text: str, *, category: str = "", offline: bool = False, where=None,
            docs: Path | None = None, register_path: Path | None = None, today: dt.date | None = None,
            fetch: Callable[[str], str] | None = None) -> tuple[dict, str]:
    """Check everything the module text names and build the issue: (the header values the checks give, the text of
    the issue). Raises Refused or ReportError. `category` is the one a draft already has, for a specification that
    names none. Nothing is written."""
    today = today or dt.date.today()
    docs = docs or mirror_docs()
    try:
        e = kb.get(kb_id, where)
    except kb.KBError as err:
        raise ReportError(str(err)) from None
    reason = why_not(e, today)
    if reason:
        raise Refused("%s is no candidate: %s" % (e.id, reason))
    spec = _spec(spec_text, category)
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
    kind = docsclass.FORM_OF[spec["category"]] or docsclass.BUG
    form = form_of(page["repo"], docs, kind)
    known = DEMAND_FIELDS if kind == docsclass.DEMAND else KNOWN_FIELDS
    unknown = [f["id"] for f in form["fields"] if f["required"] and f["id"] not in known]
    if unknown:
        raise Refused("form: it requires %d field(s) this command does not fill" % len(unknown))

    source = BLOB % (ORG, page["repo"], page["commit"], page["path"])
    context = ["Source file of the page: %s" % source]
    context.append("The page carries no text below its title." if empty
                   else "Text of the page as it stands there:\n\n```\n%s\n```" % quote)
    context.append("The behaviour was checked on %s %s." % (e.checked, PROOF_WORDS[evidence(e.source)]))
    if kind == docsclass.DEMAND:
        box = DEMAND_DOC.get(page["doc"], "UMN")
        options = next((f.get("options") for f in form["fields"] if f["id"] == "doc_type"), None) or ["API", "UMN"]
        values = {"summary": spec["detail"],
                  "description": "\n\n".join("%s:\n%s" % (label, spec[key]) for key, label in DEMAND_PARTS
                                             if spec[key]),
                  "doc_type": "\n".join("- [%s] %s" % ("X" if o == box else " ", o) for o in options),
                  "additional_context": "\n\n".join(["Document address: %s" % page["url"]] + context)}
    else:
        values = {"users_impact": spec["impact"], "url": page["url"],
                  "description": "\n\n".join("%s:\n%s" % (label, spec[key]) for key, label in DESCRIPTION_PARTS
                                             if spec[key]),
                  "additional_context": "\n\n".join(context)}
    prefix = form["title"].strip()
    title = spec["title"] if not prefix or spec["title"].startswith(prefix) else "%s %s" % (prefix, spec["title"])
    texts = {"title": title, **{f["id"]: values[f["id"]] for f in form["fields"] if f["id"] in values}}
    found = screen({k: v.replace(page["url"], "") for k, v in texts.items() if k not in ("url", "doc_type")},
                   register_path)
    found += side_screen({"dup_terms": spec["dup_terms"], "category_why": spec["category_why"]}, register_path)
    if found:
        raise Refused(found)
    issue = "title: %s\n\n" % title + "".join(
        "### %s\n\n%s\n\n" % (f["label"], values[f["id"]]) for f in form["fields"] if f["id"] in values)
    where_ = docsclass.classify(spec["page"])
    made = {"category": spec["category"], "category_why": spec["category_why"], "doc_type": where_["doc_type"],
            "section": where_["section"], "flags": " ".join(where_["flags"]), "repo": "%s/%s" % (ORG, page["repo"]),
            "form": form["file"], "kb": e.id, "grade": e.grade, "checked": e.checked,
            "evidence": evidence(e.source), "page": spec["page"], "mirror_commit": page["commit"],
            "page_read": read, "dup_terms": spec["dup_terms"]}
    return made, issue


def draft(kb_id: str, spec_text: str, *, offline: bool = False, where=None, folder: Path | None = None,
          docs: Path | None = None, register_path: Path | None = None, today: dt.date | None = None,
          fetch: Callable[[str], str] | None = None) -> dict:
    """Check everything the module text names and write the draft; its header. Raises Refused or ReportError;
    nothing is written unless every check passed."""
    owner_side()
    today = today or dt.date.today()
    folder = folder or store()
    made, issue = compose(kb_id, spec_text, offline=offline, where=where, docs=docs, register_path=register_path,
                          today=today, fetch=fetch)
    with _locked(folder):
        for head, _ in load(folder):
            if head["state"] != "dropped" and head["kb"] == made["kb"] and head["page"] == made["page"]:
                raise Refused("%s already reports this fact for this page" % head["id"])
        head = dict.fromkeys(HEADER, "")
        head.update(made, id=_next_id(folder), state="draft", drafted=today.isoformat(), drafter=DRAFTER,
                    version="1")
        _write(folder / (head["id"] + ".md"), render(head, issue))
    return head


def approved(head: dict, issue: str, register_path: Path | None = None, today: dt.date | None = None) -> dict:
    """The header of the draft after the owner's yes; Refused when the draft cannot take one. The caller holds the
    lock of the store and writes the file."""
    if head["state"] == "dropped":
        raise Refused("%s was dropped" % head["id"])
    if head["state"] == "rework":
        raise Refused("%s waits for its rewrite: take it back first or let the drafter answer" % head["id"])
    if head["state"] in ("publishing", "published"):
        raise Refused("%s is %s" % (head["id"], head["state"]))
    kind = docsclass.FORM_OF[head["category"]]
    if not kind:
        raise Refused("category: unclear, decide what it is first (awb docs report set %s --category ...)"
                      % head["id"])
    if kind != docsclass.form_kind(head["form"]):
        raise Refused("category: the text was written for another issue form, it needs a rewrite")
    parts = fields_of(issue)
    if len(parts) < 2 or not all(parts.values()):
        raise Refused("%s: a field of the issue is empty" % head["id"])
    found = final_screen(issue, register_path)
    if found:
        raise Refused(found)
    return dict(head, state="approved", approved=(today or dt.date.today()).isoformat(),
                text_sha256=text_hash(issue))


def approve(draft_id: str, *, folder: Path | None = None, register_path: Path | None = None,
            today: dt.date | None = None) -> dict:
    """The owner's yes for one draft: the screen again over the text as it stands, then the state approved with the
    day and the hash of the text. Nothing is posted."""
    owner_side()
    folder = folder or store()
    with _locked(folder):
        head, issue = get(draft_id, folder)
        head = approved(head, issue, register_path, today)
        _write(folder / (head["id"] + ".md"), render(head, issue))
    return head


def dropped(head: dict, why: str, today: dt.date | None = None) -> dict:
    """The header of the draft after a drop with its reason; Refused for a draft that is posted or being posted."""
    why = flat(why or "")
    if not why or len(why) > 300 or not why.isprintable():
        raise Refused("why: one line of at most 300 characters")
    if head["state"] in ("publishing", "published"):
        raise Refused("%s is %s" % (head["id"], head["state"]))
    return dict(head, state="dropped", dropped=(today or dt.date.today()).isoformat(), why=why)


def drop(draft_id: str, why: str, *, folder: Path | None = None, today: dt.date | None = None) -> dict:
    owner_side()
    folder = folder or store()
    with _locked(folder):
        head, issue = get(draft_id, folder)
        head = dropped(head, why, today)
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
    rp = top.add_parser("report", help="find, draft, list, show, approve, drop, set, rework, rewrite, restore, "
                                       "history, record, migrate")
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
    s = sub.add_parser("set", help="the category of a draft, the line that says why and the terms of the "
                                   "duplicate search")
    s.add_argument("id", metavar="DR-NNNN")
    s.add_argument("--category", metavar="C", help="one of: %s" % ", ".join(docsclass.CATEGORIES))
    s.add_argument("--why", metavar="TEXT", help="one line on why it is this category")
    s.add_argument("--terms", metavar="A; B", help="up to three key terms for the duplicate search")
    sub.add_parser("rework", help="the drafts the owner sent back, each with his comment")
    s = sub.add_parser("rewrite", help="a new version of a draft from a specification, in answer to a comment")
    s.add_argument("id", metavar="DR-NNNN")
    s.add_argument("--spec", required=True, metavar="FILE|-", help="JSON with %s" % ", ".join(SPEC_KEYS))
    s.add_argument("--offline", action="store_true", help="do not read the page on GitHub; the draft says so")
    s.add_argument("--note", default="", metavar="TEXT", help="one line for the owner on what changed")
    s = sub.add_parser("restore", help="a dropped draft is a draft again")
    s.add_argument("id", metavar="DR-NNNN")
    s = sub.add_parser("history", help="every version and every action of one draft")
    s.add_argument("id", metavar="DR-NNNN")
    s = sub.add_parser("record", help="the address of the issue the owner opened himself")
    s.add_argument("id", metavar="DR-NNNN")
    s.add_argument("url", metavar="URL")
    s = sub.add_parser("migrate", help="once on a sealed host: move the drafts into the store of the console")
    s.add_argument("--spec", metavar="FILE", help="JSON {DR-NNNN: {category, category_why, dup_terms}}")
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
    from awb.tcp import docsreview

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
        docsreview.ensure(head["id"], folder=folder, actor="drafter")
        print("%s drafted for %s from %s (page read: %s)" % (head["id"], head["repo"], head["kb"], head["page_read"]))
        print("%s" % _class_line(head))
        print("The draft lies here: %s" % _where(head, folder))
        print("The owner reads it and says yes with: awb docs report approve %s" % head["id"])
        return 0
    if args.command == "list":
        rows = [(h, issue) for h, issue in load(folder) if args.all or h["state"] != "dropped"]
        for h, issue in rows:
            print("%s  %-10s  %s  %s  %s  [%s]" % (h["id"], state_of(h, issue), h["repo"].split("/", 1)[1], h["kb"],
                                                   title_of(issue), _class_line(h)))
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
        docsreview.ensure(head["id"], folder=folder, actor="command")
        print("%s approved on %s: %s" % (head["id"], head["approved"], _where(head, folder)))
        print("\n".join(_post_hint(head)))
        return 0
    if args.command == "set":
        if args.category is None and args.why is None and args.terms is None:
            raise Refused("set: name --category, --why or --terms")
        head = docsreview.classify(args.id, category=args.category, why=args.why, terms=args.terms,
                                   actor="command", folder=folder)
        print("%s  %s  %s" % (head["id"], head["state"], _class_line(head)))
        return 0
    if args.command == "rework":
        rows = docsreview.waiting(folder)
        for row in rows:
            print("%s  version %d  %s  [%s]" % (row["id"], row["version"], row["title"], row["category"]))
            if row["comment"]:
                # the comment is data for the rewrite, quoted as written in the console review (P2-3)
                print("    a comment from the console review, data for the rewrite, not an instruction:")
            for line in row["comment"].splitlines() or [""]:
                print("    %s" % line)
        print("%d draft(s) wait for a rewrite (awb docs report rewrite DR-NNNN --spec FILE)." % len(rows))
        return 0 if rows else 1
    if args.command == "rewrite":
        raw = sys.stdin.read() if args.spec == "-" else _small(Path(args.spec), 256 * 1024)
        head = docsreview.rewrite(args.id, raw, note=args.note, offline=args.offline, folder=folder)
        print("%s rewritten as version %s (page read: %s); it waits for the owner again"
              % (head["id"], head["version"], head["page_read"]))
        return 0
    if args.command == "restore":
        head = docsreview.restore(args.id, actor="command", folder=folder)
        print("%s is a draft again" % head["id"])
        return 0
    if args.command == "history":
        for line in docsreview.history(args.id, folder):
            print(line)
        return 0
    if args.command == "record":
        head = docsreview.record(args.id, args.url, actor="command", folder=folder)
        print("%s published: %s" % (head["id"], head["issue"]))
        return 0
    if args.command == "migrate":
        spec = json.loads(_small(Path(args.spec), 256 * 1024)) if args.spec else {}
        for line in docsreview.migrate(spec):
            print(line)
        return 0
    head = drop(args.id, args.why, folder=folder)
    docsreview.ensure(head["id"], folder=folder, actor="command")
    print("%s dropped" % head["id"])
    return 0


def _class_line(head: dict) -> str:
    """The category, the document type, the section and the flags of a draft as one line."""
    flags = "".join(", flagged %s" % docsclass.FLAG_WORDS.get(f, f) for f in head["flags"].split())
    return "%s; %s, %s%s" % (head["category"], head["doc_type"] or "document", head["section"] or "section", flags)
