"""One placeholder grammar for the whole Workbench.

Every replaced thing, whether a registered name or a piece of structured data, is written as

    <KIND>-<ID>              e.g. CUST-Q7M4, MAIL-3K7A
    <KIND>-<ID>-<KIND>-<n>   e.g. CUST-Q7M4-PERS-2 (a person that belongs to a customer)

ID is four characters from the base32 alphabet (A-Z and 2-7), generated at random. A code is never derived
from a name, a contact, a date or an order of arrival. Project codes use the same ID shape in lowercase
with the platform prefix: tcp-q7m4.
"""
from __future__ import annotations

import re
import secrets
import unicodedata

ENTITY_KINDS = ("CUST", "PART", "ORG", "PERS", "DOM", "SITE", "REF")
"""customer, partner, other organisation, person, domain or host name, place or address, file or case number"""

DATA_KINDS = ("MAIL", "URL", "IP", "MAC", "IBAN", "BIC", "VAT", "PHONE", "HRB", "TAX")
"""structured data found by pattern, replaced with the same grammar"""

KINDS = ENTITY_KINDS + DATA_KINDS
ALPHABET = "ABCDEFGHIJKLMNOPQRSTUVWXYZ234567"

PLACEHOLDER_RE = re.compile(
    r"\b(?:%s)-[A-Z2-7]{4}(?:-(?:%s)-\d{1,3})?\b" % ("|".join(KINDS), "|".join(ENTITY_KINDS))
)

# The one spelling of each code shape. A module that needs anchors, a group or a route around a code builds it from
# the text below and never writes the character classes again (tests/test_codes.py greps the package for that).
PROJECT_ID = r"[a-z2-7]{4}"
"""the four characters of a project code after its platform prefix"""
PROJECT = r"(?:tcp|hcs)-" + PROJECT_ID
"""a project code of either platform: tcp-q7m4, hcs-q7m4"""
CUST = r"CUST-[A-Z2-7]{4}"
"""a customer code: CUST-Q7M4"""
KB = r"KB-[A-Z2-7]{4}"
"""a fact id of the knowledge base: KB-Q7M4"""
CALC = r"K-[1-9][0-9]{0,4}"
"""a calculation id: K-1 to K-99999"""

FILE_ID = r"F-[A-Z2-7]{4}(?:\.[0-9]+)*"
"""a file id of an imported copy: F-Q7M4, a member or attachment of it F-Q7M4.1"""
OWN_ID_RE = re.compile(r"(?<![\w-])(?:%s|%s)(?![\w-])" % (KB, FILE_ID))
"""an id the Workbench gives itself and that is never a name: a fact id (KB-Q7M4) or a file id (F-Q7M4.1); the
commit gate and the short text rules do not read one as a name (Q-0010)"""

CONSOLE = "tcp-read"
"""the sender of a desk ask that no project wrote: a reader of the console who reports a wrong fact (awb/deskask.py). It
has the shape of a project code, so every list of the asks shows it, and is never given to a project"""

PROJECT_RE = re.compile(r"\b%s\b" % PROJECT)
CUST_RE = re.compile(r"\b%s\b" % CUST)
KB_RE = re.compile(r"\b%s\b" % KB)
CALC_RE = re.compile(r"\b%s\b" % CALC)
PROJECT_CODE_RE = PROJECT_RE
"""the older name of PROJECT_RE"""

# Narrower or older shapes that a module keeps as it was. None of them is the rule for a new place.
TCP_PROJECT = r"tcp-" + PROJECT_ID
"""a project code of the tcp platform only"""
TCP_PROJECT_WIDE = r"tcp-[a-z0-9]{4}"
"""a tcp project code with the older alphabet of lowercase letters and every digit (the web services, the grants,
the keys and the tenants); new codes are base32 only (new_project_code)"""
TENANT = r"tcp-[0-9]{5,6}"
"""a tenant alias: tcp- and the five or six digits of the tenant. Never a project code (tcp- and four characters):
the two shapes differ in length, so a pattern that anchors its code (fullmatch, a word boundary) never takes one for the
other; a project code of four digits is not a tenant."""
NOT_A_PROJECT = r"(?!(?:%s|%s)\n?\Z)" % (PROJECT, "tcp-[a-z0-9]{4}")
"""a lookahead at the start of a tenant alias pattern: a project code is no tenant alias (tcp-q7m4, also tcp-1049)"""
TENANT_OLD = r"test-[0-9]{5,6}"
"""the older name of a tenant alias, a synonym of TENANT with the same digits for a window (tenants.window_end)"""
ANY_PROJECT = r"[a-z]{3}-" + PROJECT_ID
"""a project code with any three letter platform prefix (the hooks name a project folder by it)"""
KB_WIDE = r"KB-[A-Z0-9]{4}"
"""a fact id with every digit (the evidence of a review)"""
KB_ANY_LENGTH = r"KB-[A-Z0-9]+"
"""a fact id of any length (the Ask answer of the web contract)"""
CALC_WIDE = r"K-[0-9]+"
"""a calculation id with any digits (the notes a migration reads)"""


def _id() -> str:
    return "".join(secrets.choice(ALPHABET) for _ in range(4))


def new_code(kind: str, existing: set[str] | frozenset[str] = frozenset()) -> str:
    """A fresh code of the given kind that is not in `existing`."""
    if kind not in KINDS:
        raise ValueError("unknown kind: %s" % kind)
    for _ in range(1000):
        c = "%s-%s" % (kind, _id())
        if c not in existing:
            return c
    raise RuntimeError("could not find a free code")


def new_project_code(platform: str, existing: set[str] | frozenset[str] = frozenset()) -> str:
    if platform not in ("tcp", "hcs"):
        raise ValueError("unknown platform: %s" % platform)
    for _ in range(1000):
        c = "%s-%s" % (platform, _id().lower())
        if c not in existing and c != CONSOLE:
            return c
    raise RuntimeError("could not find a free project code")


def sub_code(parent: str, kind: str, n: int) -> str:
    """CUST-Q7M4 + PERS + 2 -> CUST-Q7M4-PERS-2"""
    if not is_code(parent) or parent.count("-") != 1:
        raise ValueError("parent must be a top-level code")
    if kind not in ENTITY_KINDS:
        raise ValueError("unknown kind: %s" % kind)
    return "%s-%s-%d" % (parent, kind, n)


def is_code(s: str) -> bool:
    return bool(PLACEHOLDER_RE.fullmatch(s or ""))


HOLD_LINE = "held: run awb import %s as the owner in your own terminal"
"""The one line of a hold for a project code: what the owner runs, in his own terminal (awb import and awb.tcp.xchg)."""
HOLD_CLASSES = ("grant", "size", "unreadable", "folder")
"""The class word of a hold (P2 of F3): it names the kind of refusal, never a value, a file or a name."""
CLASS_HOLD_LINE = "held (%s): run awb import %s as the owner in your own terminal"
"""The one line of a hold of a class: the file too large, unreadable or in the wrong folder of the owner inbox."""
GRANT_HOLD_LINE = "held (grant): run awb projects kind %s %s as the owner in your own terminal"
"""The one line of a hold for a missing grant: the import does not cure it, the owner's grant does."""
HOLD_LINE_RE = re.compile(r"^held(?: \((?:grant|size|unreadable|folder)\))?: ")
"""The start of every hold line, plain or with its class word: printed as it is, never behind a prefix."""
PASTE_HOLD_LINE = "held: a pasted mail or transcript goes in through awb import %s --paste in your own terminal"
"""The one line of a hold for pasted text: a session that is handed a mail, a transcript or a table as text points the
owner at the paste door of the intake (awb import --paste)."""


def is_project_code(s: str) -> bool:
    return bool(PROJECT_RE.fullmatch(s or ""))


TENANT_RE = re.compile(r"(?<![\w-])(?:%s|%s)(?![\w-])" % (TENANT, TENANT_OLD))
"""a tenant alias in a text, in either form, as a whole word"""


def is_tenant_alias(s: str) -> bool:
    """A tenant alias of the new form (tcp-10491) or the old one (test-10491), never a project code."""
    return bool(re.fullmatch("%s|%s" % (TENANT, TENANT_OLD), s or ""))


def kind_of(code: str) -> str:
    return code.split("-")[0]


def project_platform(folder) -> str:
    """The platform of a project folder by the prefix of its project code (the folder name): hcs for an hcs-
    project, tcp for every other folder. What a project writes into its own files cannot change it."""
    name = str(folder).rstrip("/").rsplit("/", 1)[-1]
    return "hcs" if is_project_code(name) and name.startswith("hcs-") else "tcp"


# Characters that read as a hyphen: the Unicode dashes (category Pd), the minus signs and the fullwidth and small
# forms. A code written with one of them is still the code (CUST<U+2011>Q7M4 reads as CUST-Q7M4).
_DASH_LIKE = re.compile(r"[\u2010-\u2015\u2043\u2212\u2e3a\u2e3b\ufe58\ufe63\uff0d\u058a\u05be\u1806\u2e17"
                        r"\u2e1a\u301c\u3030\u30a0\ufe31\ufe32]")


def fold_for_codes(text: str) -> str:
    """`text` the way a reader sees a code in it: NFKC (fullwidth letters and digits become ASCII), every
    invisible format character removed and every dash-like character read as an ASCII hyphen."""
    text = unicodedata.normalize("NFKC", text or "")
    text = "".join(c for c in text if unicodedata.category(c) != "Cf")
    return _DASH_LIKE.sub("-", text)


def code_parts(text: str, ids) -> int:
    """How often one of `ids` (the four characters of a live project code, projects.tsv) stands in `text` as a part of
    a token: q7m4-key, ecs-q7m4-game, tcpq7m4-g1, tcp_q7m4. The four characters alone are no finding, and four letters
    that are no known code never are (S7 and S8 of the leak analysis of 2026-12-22)."""
    if not ids:
        return 0
    one = "(?:%s)" % "|".join(sorted(re.escape(i) for i in ids))
    return len(re.findall(r"(?i)(?<![a-z0-9])(?:tcp[-_.]?%s(?![a-z0-9])|(?<=[a-z0-9][-_.])(?<!kb-)%s(?![a-z0-9])|%s(?=[-_][a-z0-9]))"
                          % (one, one, one), fold_for_codes(text)))


def count_codes(text: str) -> tuple[int, int]:
    """(register codes, project codes) in `text`, also when a code is written with a look-alike dash, fullwidth
    characters or invisible characters inside."""
    folded = fold_for_codes(text)
    n_reg = max(len(PLACEHOLDER_RE.findall(text or "")), len(PLACEHOLDER_RE.findall(folded)))
    n_proj = max(len(PROJECT_RE.findall(text or "")), len(PROJECT_RE.findall(folded)))
    return n_reg, n_proj
