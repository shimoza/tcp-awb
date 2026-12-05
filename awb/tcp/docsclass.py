"""What a draft of `awb docs report` states up front: its category, the type and section of the document, the
issue form of the repository that fits the category and the address of that form with every field filled.

Everything here is a pure function of the page path and the texts: no file is read, nothing is fetched.

- The category is one of CATEGORIES. The drafter gives it and the owner may change it. `unclear` is the drafter's
  honest "it cannot be seen from outside which side is wrong"; a draft with it is never approved.
- The document type and the section come from the page path of the docs mirror
  (`<repository>/<document>/source/<folders>/<page>.rst`): `umn` is the user guide, `api-ref` the API reference.
  A folder `out-of-date_apis` gives the flag `out-of-date-apis` (the owner decides whether such a page is worth an
  issue), a folder or a page that starts with `faq` the flag `faq`.
- FORM_OF maps a category to the issue form of the repository: Bug Report for an error, Feature Demand for a gap.
- `form_address` is the address of the new-issue page of GitHub with the fields of the form filled by their ids
  (GitHub fills a field of an issue form from the query parameter that carries its id).
"""
from __future__ import annotations

import re
import urllib.parse

CATEGORIES = ("documentation bug", "software bug", "feature gap", "outdated page", "unclear")
DEFAULT_CATEGORY = "documentation bug"
"""A candidate is a fact that records an error of the documentation, so a draft without a word of its drafter is
one."""
UNCLEAR = "unclear"
BUG, DEMAND = "bug", "demand"
FORM_OF = {"documentation bug": BUG, "software bug": BUG, "outdated page": BUG, "feature gap": DEMAND, UNCLEAR: ""}
FORM_NAMES = {BUG: ("Bug Report",), DEMAND: ("Feature Demand", "Feature Request")}
"""The names a repository gives the form of each kind; the first one found is taken."""
DOC_TYPES = {"umn": "User guide", "api-ref": "API reference", "dev-guide": "Developer guide", "dev": "Developer guide",
             "best-practice": "Best practices", "sdk-ref": "SDK reference", "tool-ref": "Tool reference"}
OUT_OF_DATE, FAQ = "out-of-date-apis", "faq"
FLAGS = (OUT_OF_DATE, FAQ)
FLAG_WORDS = {OUT_OF_DATE: "Out-of-date APIs", FAQ: "FAQ"}
TOP = "Top level"
ADDRESS_MAX = 6000
"""GitHub answers 414 for a too long address and names no number; a filled form above this is not offered."""
_UPPER = {"api": "API", "apis": "APIs", "faq": "FAQ", "faqs": "FAQs", "sdk": "SDK", "tls": "TLS", "vpc": "VPC",
          "pci": "PCI", "dss": "DSS", "cli": "CLI", "iam": "IAM", "url": "URL"}
_PAGE_RE = re.compile(r"(?P<repo>[^/]+)/(?P<doc>[^/]+)/source/(?P<rest>.+)\.rst")
_OUT_RE = re.compile(r"out[-_]of[-_]date")
_WHY_MAX = 200


def words(folder: str) -> str:
    """A folder name of the mirror as words: `out-of-date_apis` is "Out-of-date APIs"."""
    parts = [p for p in folder.split("_") if p]
    out = [_UPPER.get(p.lower(), p) for p in parts]
    if out and out[0] == parts[0]:
        out[0] = out[0][:1].upper() + out[0][1:]
    return " ".join(out)


def classify(page: str) -> dict:
    """{"doc": the document folder, "doc_type": its type in words, "section": the folders below source/ in words,
    "flags": the flags of FLAGS that hold} of a page path of the docs mirror. A path of another shape gives the
    folder names it has and no flag."""
    m = _PAGE_RE.fullmatch(page or "")
    if not m:
        return {"doc": "", "doc_type": "", "section": "", "flags": []}
    doc = m.group("doc")
    *folders, name = m.group("rest").split("/")
    flags = []
    if any(_OUT_RE.match(f.lower()) for f in folders):
        flags.append(OUT_OF_DATE)
    if any(f.lower().startswith("faq") for f in folders) or name.lower().startswith("faq"):
        flags.append(FAQ)
    return {"doc": doc, "doc_type": DOC_TYPES.get(doc, doc), "section": " / ".join(words(f) for f in folders) or TOP,
            "flags": flags}


def category(value) -> str:
    """The category as written in CATEGORIES; ValueError for another word. An empty value is the default."""
    if value in (None, ""):
        return DEFAULT_CATEGORY
    text = " ".join(str(value).lower().split())
    if text not in CATEGORIES:
        raise ValueError("category: one of %s" % ", ".join(CATEGORIES))
    return text


def why(value) -> str:
    """The drafter's one line on the category: one printable line of at most 200 characters; ValueError else."""
    text = " ".join(str(value or "").split())
    if len(text) > _WHY_MAX or not text.isprintable() and text:
        raise ValueError("category_why: one line of at most %d characters" % _WHY_MAX)
    return text


def terms(value) -> list[str]:
    """The key terms of the duplicate search from the drafter's `dup_terms` (terms split by `;`): at most three,
    each 3 to 60 characters of letters, digits, blanks and `._-`. ValueError for another shape."""
    out = []
    for raw in str(value or "").split(";"):
        term = " ".join(raw.split())
        if not term:
            continue
        if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9 ._-]{2,59}", term):
            raise ValueError("dup_terms: up to three terms of letters, digits, blanks and ._- split by ;")
        if term not in out:
            out.append(term)
    if len(out) > 3:
        raise ValueError("dup_terms: up to three terms of letters, digits, blanks and ._- split by ;")
    return out


def form_address(org: str, repo: str, form_file: str, title: str, values: dict[str, str]) -> str:
    """The address of the new-issue page of the repository with the form `form_file` and its fields filled: the
    title and one query parameter per field id. "" when the address would be longer than ADDRESS_MAX."""
    query = [("template", form_file), ("title", title)] + [(k, v) for k, v in values.items() if v]
    address = "https://github.com/%s/%s/issues/new?%s" % (
        urllib.parse.quote(org, safe=""), urllib.parse.quote(repo, safe=""),
        urllib.parse.urlencode(query, quote_via=urllib.parse.quote))
    return address if len(address) <= ADDRESS_MAX else ""


def form_kind(form_file: str) -> str:
    """The kind of an issue form from its file name: "demand" for a demand or feature form, "bug" for every
    other."""
    name = (form_file or "").lower()
    return DEMAND if "demand" in name or "feature" in name else BUG
