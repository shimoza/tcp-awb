"""The writing checker, the fact keeper of the voice pass and the voice learner.

    awb write check FILE [--mode mail|doc|chat] [--scope tcp|hcs] [--request REQUEST] [--fix]
    awb write out FILE [--mode mail|doc] [--scope tcp|hcs] [--request REQUEST] [--verify]     (awb/writeout.py)
    awb write keep BEFORE AFTER [--explain]
    awb write translate FILE --to de|en|ru [--to ...] [--verify] [--explain]     (awb/translate.py)
    awb voice learn DRAFT SENT
    awb voice profile [--from DIR]

`check_text` reads a text the way he writes it (Markdown or plain text) and returns tells and metrics. A tell is
(line, class, blocking, hint). The hint names the rule and quotes at most one word. That word always comes from
the rule itself (a banned word, "and"), never from the checked text.

Blocking classes:

    em-dash          U+2014 and its look-alikes (U+2015, U+2E3A, U+2E3B, U+FE58, U+FE31) anywhere; U+2013 and
                     the other dash and minus forms (U+2010 to U+2012, U+2212, U+FE63, U+FF0D) used as a dash
                     between spaces (a range such as 10-20 written with U+2013 and no spaces is fine)
    comma-and-or     a comma directly before "and" or "or" (also the Arabic, ideographic, small and fullwidth
                     commas)
    banned-word      a word of rules/banned-words.txt (whole word, any case)
    banned-phrase    a phrase of rules/banned-phrases.txt (whole words, any case, any whitespace between words);
                     a banned word inside a banned phrase is reported once, as the phrase
    commitment       I will, I'll, we will, we'll, I am raising, I'm raising, will come back, I promise, I commit
    earlier-mail     as mentioned, as discussed, in my last mail, as per my previous, as I wrote
    vendor-name      scope tcp only: a name of rules/vendor-names.txt
    certification    BSI, ISO 27001, SOC 2, TISAX, KRITIS, C5, IT-Grundschutz
    bold-lead-list   a run of three or more bullets where more than one starts with bold
    bold-lead        a paragraph that opens with a bold label ending in a colon or a full stop
    invented-label   a quoted capitalised coinage next to option, approach, variant and the like
    weakness         admissions of weakness and hedges (to be honest, I am not sure, sorry for, hopefully) and
                     lines on what was not tested, verified or proven (also nicht geprüft, не проверено), on a
                     test or proof a step lacks (still lacks a proof, still to be tested) and on the state of a lab
                     run (the lab run is still open); a run named after while, when or if is a rule, not a state
                     and, in modes doc and mail, the marks of our own test state: no run or test on a tenant
                     (kein Lauf, liegt nicht vor), a status value of our lab in a table cell, list item, label or
                     legend (ran on TCP, check before production, auf TCP gelaufen, vor Produktion prüfen) and our
                     test or lab as the basis of a claim (in our test, in unserem Test); an instruction to the reader
                     ("Test the restore before you go live.") stays free
    sales-tone       praise instead of a fact (game changer, state-of-the-art, perfect fit, peace of mind)
    draft-history    the history of the draft (previous draft, updated version, based on your feedback) and a remark
                     of the session on its own work (the ledger entry was not written, because the command was
                     denied, the mapping is checked and committed, here is the finished text)
    source-trace     the trace of a source (tcp-bqxi, the owner's word of 2026-12-08): a fact or file id (KB-Q7M4,
                     F-Q7M4, F-Q7M4.1, the shapes of awb/codes.py, capitals only), a facts release or version
                     (tcp-facts-DATE, facts release, fact version, release N of the knowledge base, the stamps
                     grade live and level V3 of awb kb), a check date (checked, read, verified, retrieved, accessed
                     or looked up on DATE, as of the fact check, geprüft am DATE, проверено DATE) and a note
                     "(source: ...)", "(Quelle: ...)". A date alone in a sentence is no trace, nor is a check written as
                     an event after was, were, been, wurde ("the behaviour was checked on DATE in a live test",
                     the evidence line of a docs issue). `check_file` drops the class for a file under a
                     reviews/ folder and for STATE.md: sources belong there

The last six and bold-lead-list are reported, not blocking, in mode chat (CHAT_SOFT). All but source-trace come
from the work profile of 2026-10: what he struck out most in drafts.
So does the reported `extra-section`: one tell at the first
section the request did not ask for, its hint names every such heading (with the request: a heading that shares no
content word with it; without: a heading of EXTRA_HEADINGS such as Background or Next steps; the title never).

Rhythm (the owner's word of 2026-12-11, modes mail and doc; the targets are in rules/voice.txt). The sentences of
running prose count: list items, table cells, headings, code, greetings and sign-offs do not.

    long-sentence    blocking: a sentence of more than 25 words
    choppy           blocking: three or more sentences of 7 words or fewer in a row inside one paragraph; an order
                     to the reader ("Open the console.") is a step and does not count
    indirect-question  blocking (reported in chat): a heading, a table head or a lead line in the form of an indirect
                     question ("What you need:", "Where it is covered", "Good to know:"), in English, German and
                     Russian: a plain noun or an instruction instead
    closing-summary  blocking (reported in chat): the last heading is Conclusion, Summary, In summary or To sum up
    quota-sender     blocking (reported in chat): a text that asks for a quota increase (English or German) and does
                     not say that the request must come from an e-mail address registered in the TCP IAM (the
                     owner's word of 2026-12-16, KB-ILQR: support takes cases only from such addresses)
    sentence-length  reported on 8 or more sentences: the median outside 14 to 16 or the mean outside 16 to 18
                     words, or more than 10% of the sentences over 22 words
    flat-rhythm      reported on 8 or more sentences: stdev / mean of the sentence lengths under 0.45 (calibrate on
                     his sent mails)
    flat-paragraph   reported: a paragraph of 3 or more sentences and none of 18 words or more (steps excepted)
    rule-of-three    reported: two or more lists of three written inline in one text
    hedge-stack      reported: stacked hedges in one sentence (may potentially, could possibly, perhaps and maybe)
    no-concrete      reported: a paragraph with a technical claim (a claim verb and a technical word or an acronym)
                     and no number, version, date or region

Banned phrases with a gap (not just X but Y, despite its X it faces, it's not X, it's Y) are BANNED_PATTERNS and
block as banned-phrase. Additionally, moreover and furthermore are banned words, so as an opener they block already.

Reported, not blocking: the tell `list-of-three` for every list of exactly three items (a bullet list with three
top-level items or three items inline such as "fast, cheap and simple").
Also reported, each with its line (T-52, T-53):

    fragment         a sentence of running prose (not a bullet item) of at most 12 words that ends with . ! or ?
                     and holds no finite verb ("No downtime." "The catch?"); a one-word answer such as "Yes." is
                     not counted
    comma-splice     two clauses with a verb each joined by a comma alone ("The quota is fine, it is the flavor")
    verdict-heading  a heading that states a conclusion ("CCE is the right choice", "Why CCE wins",
                     "Recommendation: CCE") instead of naming a topic
    connector        a connector of `other_connectors` in rules/voice.txt (his set is and, so, then, but, also,
                     because; the connectors that are banned words already block as banned words)

A finite verb is found by rule, without a tagger (see the comment above `_finite`), so the three structural counts
are a signal for a look and never a gate.
The metrics carry the sentence count (all and of running prose), the words, the median, mean, variation and p90 of
words per sentence of running prose (p90 by nearest rank), the share of sentences over 22 words,
the words longer than nine letters, the lists of three, the fragments and their share of the sentences, the comma
splices and the headings written as verdicts (of all headings). Per 1000 words they carry the commas before and/or,
the dashes, his connectors and the other connectors.

What is not prose. Fenced code blocks (``` or ~~~, closed by a matching fence) and inline code are skipped: a banned
word inside code is a literal, not his voice. So are URLs, mail addresses and link targets. A fence that is never
closed is not code, so the rest of the file is still checked. Indented code blocks are checked as prose. A word glued
into an identifier (next to / \\ _ @ or with a dot or colon between it and a letter or digit: a path, a package or
a host name) is a literal too and gives no tell. Headings and table rows are checked like any other line; they do
not count as sentences in the metrics.

What the reader sees. The classes are checked twice: in the prose as written and in its rendered view
(`rendered`): inline HTML tags, entities, emphasis marks (* and ~), invisible format characters, fullwidth forms,
accents and look-alike letters of other scripts are taken out or folded, so that a banned word or a vendor name
split by markup or spelled with look-alike letters is still found. A hit found in both counts once.

Line numbers count from 1. Line 0 is the file name: `check_file` also checks the name of the file (its suffix
dropped, - _ and . read as spaces) for the same classes.

Modes: doc (default), mail and chat (the tells of CHAT_SOFT are reported and not blocking: a chat answer is for
him and bold helps scanning there). Scopes: tcp (vendor names
block) and hcs (vendor names are fine).

Facts before voice (V-15, T-56). For a text in his name the facts are checked first and the voice pass comes
second. `awb write keep BEFORE AFTER` compares the text before the voice pass with the text after it: the numbers
(the number words two to ninety count as digits), the identifiers (tokens with digits and letters or with . / : +
_ inside, regions such as eu-de, words in capitals, CamelCase words, inline code, URLs, mail addresses), the
negations (not, no, never, n't, without, unavailable and the like, by their count) and the fenced code blocks. Any
difference blocks (exit 1). The report names kinds, counts and line numbers, never a value. A voice pass that
rewrites "not supported" as "unsupported" or "2" as "two" changes nothing here; one that turns "not" into nothing
or "eu-de" into "eu-nl" does. Plain capitalised words (a product name such as a tool name) are not compared: at the
start of a sentence they cannot be told from any other word. Across languages (`awb write translate`) the number
words of the source in English, German and Russian count as their value (`number_word`) and the comparison runs
paragraph by paragraph when both texts have as many paragraphs.

The fix (UX review 2026-12-21, fix 5: 109 checks for 18 files, the top class the comma before "and"). `awb write
check FILE --fix` repairs the classes of FIXABLE in the file before it checks it (`fix_text`): the comma before
"and" or "or" goes and a dash between two words becomes a comma. A quote, a heading, a table row, code and a dash
next to a digit are never touched and `keep` proves the result: an edit that would change a number, an identifier,
a negation or a code block or add a tell of another blocking class, is not made. Every other class needs a choice
of words and stays with the writer. Without `--fix` the check says how many of its blocking tells the flag would
repair.

The two lists (`explain`). `awb write keep --explain` and `awb write translate --explain` print, for every
paragraph or line whose numbers differ, the numbers of both texts as the comparison reads them and those without a
partner. Numbers are the one value a message of this module prints and only on request. Across languages a
thousands group with a plain space pairs with the joined number of the other text (1 000 and 1,000), an ordinal in
digits is its number (2nd, 2-й), a factor is its number (3x, в 3 раза), the adjective of a time unit is the unit
(12-month, 12-месячный, 12-monatig) and a number glued to its rate is the number and the rate (0.05/hour).

Voice learning. `awb voice learn DRAFT SENT` reads both files as UTF-8 text and runs no content check on them
(B-089: no registered name, structured data, secret or blocklist check inside; the checks stay at the entry and at
the exit). The pair goes to `<shared>/voice/pairs/<date>-<n>/draft.md` and `sent.md`. The report
`<shared>/voice/suggestions-<date>.md` is written again for every pair of that date: the words and phrases he
removed (in the draft, not in the sent text), the words he added and the change in sentence length and in the
rate of commas before and/or. It also lists candidates for the banned lists: a removed word or phrase that occurs
in two or more pairs and is not banned yet. Nothing is ever added to the rules: he edits them himself.

Owner side. `awb voice learn DRAFT - [--project CODE]` takes the sent text from standard input, never from a file.
It is refused for the work user, inside an assistant session and when standard input is a terminal (one fixed line
each, exit 2). The project is `--project` or the project folder DRAFT lies in. The text runs through `intake.run_text`
in wipe mode for the customer of the project (the project code for a project without a customer), as `awb import
CODE --paste` does: the customer forms become its code, every other name a token, and a secret refuses the whole call
with its class. The original is written nowhere. The wiped copy is the sent text of the pair.

Voice profile. `awb voice profile [--from DIR]` builds `<shared>/voice/profile.json` from the sent texts of the
stored pairs and the text files of DIR (his sent mails): the sentence length mean and stdev, the shares over 22 and
under 8 words, the rates of and, but, so, because, also and then and per text mean and stdev of his 100 most frequent
function words. It holds numbers and function words, no text. With a profile `awb write check` prints the Burrows
Delta of the draft against it and the three words that differ most, as info lines that never block.

Messages carry classes, counts and line numbers. They never carry a file name, a matched name or a register line.
The sent text of `awb voice learn DRAFT -` is customer material and still enters through the wipe of the intake.
"""
from __future__ import annotations

import difflib
import html
import math
import os
import re
import shutil
import statistics
import sys
import tempfile
import unicodedata
from bisect import bisect_right
from collections import Counter
from dataclasses import dataclass, field
from datetime import date
from pathlib import Path

from awb import oserr
from awb import rulesdir
from awb import codes, config

EXIT_OK = 0
EXIT_FINDINGS = 1
EXIT_ERROR = 2

MODES = ("mail", "doc", "chat")
SCOPES = ("tcp", "hcs")

RULES_DIR = rulesdir.RULES_DIR
WORDS_FILE = "banned-words.txt"
PHRASES_FILE = "banned-phrases.txt"
ALLOWED_FILE = "allowed-terms.txt"
"""Technical and product terms that hold a banned word; inside them the banned word is not reported."""
VENDORS_FILE = "vendor-names.txt"
VOICE_FILE = "voice.txt"

BLOCKING = ("em-dash", "comma-and-or", "banned-word", "banned-phrase", "commitment",
            "earlier-mail", "vendor-name", "certification", "bold-lead-list", "bold-lead",
            "invented-label", "weakness", "sales-tone", "draft-history", "source-trace", "long-sentence",
            "choppy", "closing-summary", "indirect-question", "quota-sender")
REPORTED = ("list-of-three", "sentence-length", "fragment", "comma-splice", "verdict-heading", "connector",
            "extra-section", "flat-rhythm", "flat-paragraph", "rule-of-three", "hedge-stack", "no-concrete")
CHAT_SOFT = ("bold-lead-list", "bold-lead", "invented-label", "weakness", "sales-tone", "draft-history",
             "source-trace", "closing-summary", "indirect-question", "quota-sender")
"""Blocking in mode mail and doc, reported only in mode chat: a chat answer is for him, not a draft for others."""
CLASSES = BLOCKING + REPORTED

FILE_NAME_LINE = 0
"""The line number of a tell found in the file name."""

DEFAULT_TARGETS = {
    "median_sentence_words_min": 14.0,
    "median_sentence_words_max": 16.0,
    "mean_sentence_words_min": 16.0,
    "mean_sentence_words_max": 18.0,
    "rhythm_min_sentences": 8.0,
    "max_sentence_words": 25.0,
    "long_sentence_words": 22.0,
    "long_sentence_share_max": 10.0,
    "sentence_cv_min": 0.45,
    "short_sentence_words": 7.0,
    "choppy_run": 3.0,
    "paragraph_min_sentences": 3.0,
    "paragraph_long_words": 18.0,
    "comma_before_and_or_per_1000": 0.0,
    "em_dash_per_1000": 0.0,
    "other_connectors_per_1000": 0.0,
}
LONG_WORD_LETTERS = 9
"""A word with more letters than this counts as long."""
FRAGMENT_MAX_WORDS = 12
"""A sentence without a finite verb counts as a fragment up to this many words (longer ones are more likely a verb
the list does not know)."""
HIS_CONNECTORS = ("and", "so", "then", "but", "also", "because")

MAX_FILE_BYTES = 20_000_000
MAX_VOICE_CHARS = 1_000_000
"""Characters of one voice file (the vault daemon takes check requests up to 4 MB)."""
MAX_DIFF_WORDS = 20_000
"""Above this many words per side the phrase diff of a voice pair is skipped (removed words are still listed)."""
LIST_LIMIT = 60
"""Words or phrases shown per list of the suggestions report."""
MIN_PAIRS = 2
"""A removed word or phrase is a candidate for the banned lists when it was removed in this many pairs."""

VOICE_DIR = "voice"
PAIRS_DIR = "pairs"
DRAFT_NAME = "draft.md"
SENT_NAME = "sent.md"


class WritingError(Exception):
    """A usage, rule file or read problem. Also a check that cannot run. The message carries no value. Exit 2."""


class Held(WritingError):
    """The command is not for this caller. The message is the one fixed line, printed as it is. Exit 2."""


class Refused(WritingError):
    """A voice file carries a hit of the name check or of a gate detector. Exit 1."""


@dataclass
class Tell:
    line: int
    cls: str
    blocking: bool
    hint: str   # names the rule, never quotes more than one word


# --------------------------------------------------------------------------- rules


@dataclass(frozen=True)
class Rules:
    banned_words: tuple[str, ...]
    banned_phrases: tuple[str, ...]
    vendor_names: tuple[str, ...]
    allowed_terms: tuple[str, ...] = ()
    targets: dict = field(default_factory=dict, hash=False, compare=False)
    connectors: tuple[str, ...] = HIS_CONNECTORS
    other_connectors: tuple[str, ...] = ()


def _read_list(path: Path) -> tuple[str, ...]:
    """One entry per line, whitespace runs collapsed, # starts a comment line, repeats dropped."""
    try:
        text = path.read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError):
        raise WritingError("the rule file rules/%s cannot be read" % path.name) from None
    out: list[str] = []
    seen: set[str] = set()
    for line in text.splitlines():
        item = " ".join(line.split())
        if not item or item.startswith("#") or item.lower() in seen:
            continue
        seen.add(item.lower())
        out.append(item)
    return tuple(out)


def _read_targets(path: Path) -> dict:
    """The numeric targets of rules/voice.txt ("key = value" lines). Missing keys keep their defaults."""
    targets = dict(DEFAULT_TARGETS)
    try:
        text = path.read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError):
        return targets
    for line in text.splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = (s.strip() for s in line.split("=", 1))
        if key not in DEFAULT_TARGETS:
            continue
        try:
            targets[key] = float(value)
        except ValueError:
            continue
    return targets


def _read_voice_lists(path: Path) -> dict[str, tuple[str, ...]]:
    """The list keys of rules/voice.txt ("key = a, b, c" lines): `connectors` (his set) and `other_connectors`
    (connectors outside his set that are not banned words already). Lower case, repeats dropped."""
    out: dict[str, tuple[str, ...]] = {}
    try:
        text = path.read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError):
        return out
    for line in text.splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = (x.strip() for x in line.split("=", 1))
        if key not in ("connectors", "other_connectors"):
            continue
        items: list[str] = []
        for item in value.split(","):
            item = " ".join(item.split()).lower()
            if item and item not in items:
                items.append(item)
        out[key] = tuple(items)
    return out


_RULES_CACHE: dict = {}


def _stamp(path: Path):
    try:
        st = path.stat()
        return st.st_mtime_ns, st.st_size
    except OSError:
        return None


def load_rules(rules_dir: Path | None = None) -> Rules:
    """The rules of `rules_dir` (default: rules/ of the repository), read again when a file changed."""
    folder = Path(rules_dir) if rules_dir is not None else RULES_DIR
    files = [folder / n for n in (WORDS_FILE, PHRASES_FILE, VENDORS_FILE, VOICE_FILE, ALLOWED_FILE)]
    key = (str(folder), tuple(_stamp(f) for f in files))
    cached = _RULES_CACHE.get(str(folder))
    if cached is not None and cached[0] == key:
        return cached[1]
    lists = _read_voice_lists(files[3])
    rules = Rules(
        banned_words=tuple(w.lower() for w in _read_list(files[0])),
        banned_phrases=tuple(p.lower() for p in _read_list(files[1])),
        vendor_names=_read_list(files[2]),
        allowed_terms=_read_list(files[4]) if files[4].exists() else (),
        targets=_read_targets(files[3]),
        connectors=lists.get("connectors", HIS_CONNECTORS),
        other_connectors=lists.get("other_connectors", ()),
    )
    _RULES_CACHE[str(folder)] = (key, rules)
    _COMPILED.pop(str(folder), None)
    return rules


# --------------------------------------------------------------------------- patterns

_GAP = r"[^.!?;\n]{1,80}?"
BANNED_PATTERNS = (
    ("just", r"not\s+just\b" + _GAP + r"\bbut"),
    ("despite", r"despite\s+(?:its|their|the)\b" + _GAP + r"\b(?:it|they)\s+(?:still\s+)?faces?"),
    ("not", r"(?:it[\'\u2019]s|it\s+is)\s+not\s+[^.!?;\n]{1,60}?[,;]\s*(?:it[\'\u2019]s|it\s+is)(?!\w)"),
)
"""Banned phrases with a gap (the owner's word of 2026-12-11): not just X but Y, despite its X it faces, it's not X,
it's Y. They block as class banned-phrase; the hint quotes the label word."""

_APOSTROPHES = "'\u2019"
_HYPHENS = "-\u2010\u2011"

COMMITMENTS = (
    ("will", "I will"), ("I'll", "I'll"), ("will", "we will"), ("we'll", "we'll"),
    ("raising", "I am raising"), ("raising", "I'm raising"), ("will", "will come back"),
    ("promise", "I promise"), ("commit", "I commit"),
)
EARLIER_MAIL = (
    ("mentioned", "as mentioned"), ("discussed", "as discussed"), ("last", "in my last mail"),
    ("last", "in my last e-mail"), ("last", "in my last email"), ("previous", "as per my previous"),
    ("wrote", "as I wrote"),
)
COMMITMENTS_MORE = (
    ("guarantee", "I guarantee"), ("guarantee", "we guarantee"), ("assured", "rest assured"),
    ("count", "you can count on"), ("sure", "I make sure"), ("care", "I take care of"),
    ("werde", "ich werde"), ("werde", "werde ich"), ("werden", "wir werden"), ("werden", "werden wir"),
    ("verspreche", "ich verspreche"), ("garantiere", "ich garantiere"), ("garantieren", "wir garantieren"),
    ("melde", "ich melde mich"),
)
EARLIER_MAIL_MORE = (
    ("besprochen", "wie besprochen"), ("erw\u00e4hnt", "wie erw\u00e4hnt"), ("geschrieben", "wie geschrieben"),
    ("geschrieben", "wie bereits geschrieben"), ("letzten", "in meiner letzten Mail"),
)
# admissions of weakness and hedges: say what is known and what is open, without apology (14 of his deletions)
WEAKNESS = (
    ("honest", "to be honest"), ("honestly", "honestly"), ("admittedly", "admittedly"),
    ("admit", "I must admit"), ("admit", "I have to admit"), ("expert", "I'm not an expert"),
    ("expert", "I am not an expert"), ("expert", "I'm no expert"), ("expert", "I am no expert"),
    ("wrong", "I may be wrong"), ("wrong", "I might be wrong"), ("wrong", "I could be wrong"),
    ("sure", "I'm not sure"), ("sure", "I am not sure"), ("certain", "I'm not certain"),
    ("certain", "I am not certain"), ("afraid", "I'm afraid"), ("afraid", "I am afraid"),
    ("sorry", "sorry for"), ("sorry", "I'm sorry"), ("sorry", "I am sorry"), ("apologize", "I apologize"),
    ("apologise", "I apologise"), ("apologies", "my apologies"), ("mistake", "my mistake"), ("bad", "my bad"),
    ("hopefully", "hopefully"), ("understand", "if I understand correctly"), ("know", "as far as I know"),
    ("helps", "I hope this helps"), ("helps", "I hope that helps"),
    ("ehrlich", "ehrlich gesagt"), ("sicher", "ich bin mir nicht sicher"), ("sicher", "ich bin nicht sicher"),
    ("Experte", "ich bin kein Experte"), ("Entschuldigung", "Entschuldigung"), ("entschuldigen", "entschuldigen Sie"),
    ("hoffentlich", "hoffentlich"),
    # what was not tested: a document says what to do and what holds, never the state of an internal run; such a
    # line only marks a text as machine-written (his rule after the manual of tcp-bytg, 2026-11-08)
    ("tested", "not tested"), ("tested", "not yet tested"), ("tested", "not been tested"), ("untested", "untested"),
    ("verified", "not verified"), ("verified", "not yet verified"), ("verified", "not been verified"),
    ("proven", "not proven"), ("proven", "not yet proven"), ("checked", "not checked"), ("checked", "not yet checked"),
    ("gepr\u00fcft", "nicht gepr\u00fcft"), ("gepr\u00fcft", "noch nicht gepr\u00fcft"), ("getestet", "nicht getestet"),
    ("getestet", "noch nicht getestet"), ("ungetestet", "ungetestet"), ("verifiziert", "nicht verifiziert"),
    ("\u043f\u0440\u043e\u0432\u0435\u0440\u0435\u043d\u043e", "\u043d\u0435 \u043f\u0440\u043e\u0432\u0435\u0440\u0435\u043d\u043e"),
    ("\u043f\u0440\u043e\u0432\u0435\u0440\u0435\u043d", "\u043d\u0435 \u043f\u0440\u043e\u0432\u0435\u0440\u0435\u043d"),
    ("\u043f\u0440\u043e\u0432\u0435\u0440\u0435\u043d\u0430", "\u043d\u0435 \u043f\u0440\u043e\u0432\u0435\u0440\u0435\u043d\u0430"),
    ("\u043f\u0440\u043e\u0442\u0435\u0441\u0442\u0438\u0440\u043e\u0432\u0430\u043d\u043e", "\u043d\u0435 \u043f\u0440\u043e\u0442\u0435\u0441\u0442\u0438\u0440\u043e\u0432\u0430\u043d\u043e"),
)
# the same admission in other words: a step that still lacks a test or a proof, and the state of a lab run on the
# test tenant (tcp-bqxi, 2026-12-10). Written as patterns, by class: a lack word next to test, proof or verification
# as a noun, or a lab or test run with an open state. A product fact ("the API has no test endpoint", "a health
# check is missing") stays free: the noun must stand alone and check is not one of them.
_PROOF = r"(?:tests?|proofs?|verifications?|lab\s+(?:run|test)s?)"
_PROOF_END = r"(?=\s+(?:on|in|against|for|of|yet|so\s+far)\b|\s*[.,;:!?)]|\s*$)"
_LAB_RUN = r"(?:(?:lab|test)[\s-]+(?:runs?|tests?|checks?)|runs?\s+on\s+the\s+(?:lab|test)\s+tenant)"
_OPEN_STATE = (r"(?:(?:is|are|remains?|stays?)\s+(?:still\s+)?(?:open|pending|outstanding|planned|to\s+do"
               r"|not\s+(?:yet\s+)?(?:done|run|finished|complete[d]?))|(?:has|have)\s+not\s+(?:yet\s+)?(?:run|been\s+run))(?!\s+(?:to|for|with)\b)")
WEAKNESS_STATE = (
    ("lacks", r"(?:still\s+)?(?:lacks?|lacking|misses|is\s+missing|are\s+missing)\s+(?:a\s+|an\s+|any\s+|the\s+)?%s%s"
     % (_PROOF, _PROOF_END)),
    ("lacks", r"(?:has|have)\s+(?:still\s+)?no\s+%s(?:\s+yet)?%s" % (_PROOF, _PROOF_END)),
    ("open", r"%s(?:[^.!?\n]{0,80}?)\s+%s" % (_LAB_RUN, _OPEN_STATE)),
    ("tested", r"(?:still|yet)\s+to\s+be\s+(?:tested|verified|proven|checked|run)"),
    ("pending", r"(?:awaits?|awaiting|pending|waits?\s+for)\s+(?:a\s+|the\s+)?(?:test|proof|verification|lab\s+run)%s"
     % _PROOF_END),
    # a verb of testing under a negation, in English, German and Russian (the owner's word of 2026-12-18: a point of
    # the customer is tested with its result, or it cannot be tested for a named reason; never "we did not test it")
    ("tested", r"\b(?:we|I)\s+(?:did|do|could|can|have|had)\s*(?:n['\u2019]t|\s+not)\s+(?:yet\s+|been\s+able\s+to\s+|"
               r"manage\s+to\s+)?(?:test(?:ed)?|verif(?:y|ied)|check(?:ed)?|tr(?:y|ied))\b"),
    ("tested", r"\b(?:wir|ich)\b[^.!?\n]{0,40}?\bnicht\s+(?:\w+\s+){0,2}(?:testen|getestet|pr\u00fcfen|gepr\u00fcft|"
               r"verifizieren|ausprobiert)\b"),
    ("tested", r"\b\u043d\u0435\s+(?:\u0442\u0435\u0441\u0442\u0438\u0440\u043e\u0432\u0430\u043b|\u043f\u0440\u043e\u0442\u0435\u0441\u0442\u0438\u0440\u043e\u0432\u0430\u043b|"
               r"\u043f\u0440\u043e\u0432\u0435\u0440\u044f\u043b|\u043f\u0440\u043e\u0432\u0435\u0440\u0438\u043b)\w*"),
)
_CONDITION_RE = re.compile(r"(?i:\b(?:while|when|whenever|if|once|until|unless|whether|as\s+long\s+as|before|after)"
                           r"\s+(?:(?:a|an|the|this|that|its|their|every|each|any|no)\s+)?$)")
"""A lab run named after a condition word is the rule of a command ("works while a lab run is open"), not a state."""


def _conditional_state(text: str, m) -> bool:
    """A weakness hit on a run state that a condition word opens: a true statement of when something holds."""
    return m.lastgroup is not None and bool(_CONDITION_RE.search(text[max(0, m.start() - 40):m.start()])) \
        and text[m.start():m.end()].split()[0].lower() in ("lab", "test", "run", "runs")


# the marks of our own test state in a text for others: a statement that something has no run, test or proof on a
# tenant or in a lab, a status value of our lab ("ran on TCP", "check before production" as a table cell) and our
# test or lab as the basis of a claim. Such a mark is an obvious trace of AI work (tcp-bqxi, the owner's word of
# 2026-12-11, dev ask 2026-12-11-tcp-bqxi-15). Modes doc and mail only: a chat reply may speak of our runs.
_TARGET = (r"(?:(?:a|an|the|our|any|one|einem|dem|unserem|einer|der|unserer)\s+)?(?:(?:live|test|lab|real)[\s-]+)?"
           r"(?:tenants?|TCP|labs?|environments?|Tenant|Labor|Umgebung|Test-?Tenant)")
_STATUS_START = r"(?m:(?:^[ \t]*(?:[-*+]|\d{1,9}[.)])[ \t]+|(?<=[|(;=])[ \t]*|(?<=[:|(;=][ \t]))(?:[^\w\s|]+[ \t]*)?)"
_STATUS_END = (r"(?=[ \t]*[.!]?[ \t]*(?:$|[|);=:,]|\s[-\u2013]\s)"
               r"|\s+(?:means|stands\s+for|bedeutet|hei\u00dft)\b)")
_STATUS_VALUES = (
    r"(?:ran|run|tested|checked|verified|deployed)\s+on\s+TCP", r"lab[\s-]tested", r"ran", r"not\s+(?:yet\s+)?run",
    r"(?:check|test|verify|validate)\s+before\s+(?:production|go[\s-]live|going\s+live)",
    r"auf\s+TCP\s+(?:gelaufen|getestet|geprüft)", r"(?:noch\s+)?(?:nicht\s+)?gelaufen",
    r"vor\s+(?:der\s+|dem\s+)?(?:Produktion|Produktivbetrieb|Produktivnahme|Go-Live)\s+(?:prüfen|testen)",
)
OWN_STATE = (
    # nothing ran: there is no run on a tenant, not run on TCP, no live test, kein Lauf
    ("no run", r"no\s+(?:(?:live|lab|test|real)[\s-]+)*(?:runs?|tests?|proofs?|checks?|verifications?)\s+"
               r"(?:on|in|against)\s+%s" % _TARGET),
    ("no run", r"no\s+(?:(?:live|lab|real)[\s-]+|test\s+(?=runs?\b))+(?:runs?|tests?|proofs?|checks?)"),
    ("no run", r"(?:has|have|was|were|is|are)?\s*not\s+(?:yet\s+)?(?:been\s+)?(?:run|tested|verified|checked|"
               r"proven)\s+(?:on|in|against)\s+%s" % _TARGET),
    ("no run", r"not\s+(?:yet\s+)?(?:been\s+)?(?:run|tested|verified)\s+live"),
    ("kein Lauf", r"(?:kein|keine|keinen)\s+(?:(?:Live|Labor|Test)-?)?(?:Lauf|Läufe|Testlauf|Livetest|Live-Test)"),
    ("kein Lauf", r"(?:kein|keine|keinen)\s+(?:Test|Nachweis|Prüfung)\s+(?:auf|in|im|gegen)\s+%s" % _TARGET),
    ("kein Lauf", r"(?:Lauf|Test|Testlauf|Nachweis|Prüfung)\s+(?:auf|in|im)\s+%s[^.!?\n|]{0,40}?\s+liegt\b"
                  r"[^.!?\n|]{0,30}?\bnicht\s+vor" % _TARGET),
    ("kein Lauf", r"(?:noch\s+)?nicht\s+(?:auf|in|im)\s+%s\s+(?:gelaufen|getestet|geprüft)" % _TARGET),
    # our lab as the state or the basis of a claim: tested in our lab, ran on our test tenant, in unserem Test
    ("own lab", r"(?:ran|tested|checked|verified|proven|seen|confirmed|deployed)\s+(?:on|in)\s+"
                r"(?:our|the)\s+(?:own\s+)?(?:(?:test|lab)[\s-]+tenant|lab)"),
    ("own lab", r"(?:in|on|from|per|after)\s+our\s+(?:own\s+)?(?:tests?|lab(?:\s+runs?)?|test[\s-]+(?:runs?|tenant)|"
                r"lab[\s-]+tenant)"),
    ("unser Test", r"(?:in|auf|nach)\s+unser(?:em|en|er)\s+(?:eigenen\s+)?(?:Tests?|Labor|Test-?Tenant|Testlauf|"
                   r"Lauf)"),
    ("unser Test", r"(?:im|in\s+unserem)\s+Labor\s+(?:getestet|gelaufen|geprüft|bestätigt)"),
    # a status value of our lab state: a table cell, a list item, a label value, a parenthesis
    ("status", r"%s(?:(?:status|state|stand)\s*[:=]?\s*)?(?:%s)%s"
               % (_STATUS_START, "|".join(_STATUS_VALUES), _STATUS_END)),
)
_OWN_LABELS = frozenset(lab for lab, _ in OWN_STATE)
# sales tone: a fact instead of praise (7 of his deletions)
SALES_TONE = (
    "game changer", "game-changer", "cutting-edge", "cutting edge", "state-of-the-art", "state of the art",
    "world-class", "world class", "best-of-breed", "industry-leading", "market-leading", "next-generation",
    "unparalleled", "unmatched", "unrivalled", "unrivaled", "revolutionary", "revolutionize", "revolutionise",
    "empower", "empowers", "empowering", "excited to", "thrilled", "delighted to", "perfect fit",
    "perfect solution", "ideal solution", "ideal partner", "the best choice", "great opportunity", "amazing",
    "incredible", "awesome", "hassle-free", "effortless", "effortlessly", "peace of mind", "future-proof",
    "one-stop shop", "turnkey", "win-win", "erstklassig", "erstklassige", "einzigartig", "einzigartige",
    "bahnbrechend", "bahnbrechende",
)
_VERSION_WORDS = "(?:text|draft|mail|e-mail|email|wording|document|reply|answer|version)"
_CHANGED = "(?:updated|revised|rewritten|rewrote|reworded|shortened|corrected|reworked|changed|edited|polished)"
# the history of drafts: the reader gets the text, never its versions (6 of his deletions)
DRAFT_HISTORY = (
    ("draft", r"(?:previous|earlier|last|first|second|third|updated|revised|new|old|this)\s+draft"),
    ("version", r"(?:updated|revised|corrected|reworked|shortened|earlier|previous)\s+version"),
    ("feedback", r"(?:per|based\s+on|following|after)\s+your\s+(?:feedback|comments|edits|corrections)"),
    ("changed", r"I(?:\s+have|['\u2019]ve)?\s+%s\s+(?:the|this|my)\s+%s" % (_CHANGED, _VERSION_WORDS)),
    ("Entwurf", r"(?i:(?:vorherigen|letzten|ersten|neuen|\u00fcberarbeiteten)\s+Entwurf)"),
)
# a remark of the session on its own work inside a text for others (V22, the blind exam of 2026-12-23): the ledger
# entry, a denied command, a commit, the hand-over of the text. The subject is always named: a database that commits a
# transaction or a customer's ledger stays free. Class draft-history: the making of the text, never its content.
_OWN_TEXT = (r"(?:mapping|text|draft|slides?|deck|document|table|file|mail|e-mail|letter|answer|reply|offer|sheet|"
             r"report|summary)")
WORK_REMARK = (
    ("ledger entry", r"ledger\s+entry\s+(?:(?:is|was|has)\s+not|could\s+not\s+be)\s+(?:yet\s+)?(?:been\s+)?"
                     r"(?:written|recorded|added|drafted)"),
    ("denied", r"because\s+the\s+(?:command|tool\s+call)\s+was\s+(?:denied|refused|blocked)"),
    ("committed", r"(?:the|this)\s+%ss?\s+(?:is|are|was|were|has\s+been|have\s+been)\s+(?:now\s+)?(?:\w+\s+and\s+)?"
                  r"committed(?!\s+to\b)" % _OWN_TEXT),
    ("here is", r"here\s+(?:is|are)\s+the\s+(?:finished|corrected|checked)\s+(?:\w+\s+)?(?:text|draft|wording)"
                r"(?!\s+of\b)"),
    ("Ledger", r"Ledger-?Eintrag\s+(?:wurde|ist|konnte)\s+nicht\s+(?:geschrieben|erstellt|angelegt)"),
    ("hier ist", r"hier\s+ist\s+der\s+(?:fertige|korrigierte|geprüfte)\s+\w*text"),
)
_WORK_LABELS = frozenset(lab for lab, _ in WORK_REMARK)
# the trace of a source: a text for customers and meetings carries the fact, never the id, release or check date of
# its source; sources stay in reviews/ and STATE.md (tcp-bqxi, the owner's word of 2026-12-08). A date is ISO,
# dotted (8.12.2026) or written out (8 December 2026, December 8, 2026, 8. Dezember 2026, 8 декабря 2026).
_MONTHS = ("(?:Jan(?:uary)?|Feb(?:ruary)?|Mar(?:ch)?|Apr(?:il)?|May|June?|July?|Aug(?:ust)?|Sep(?:t(?:ember)?)?"
           "|Oct(?:ober)?|Nov(?:ember)?|Dec(?:ember)?|Januar|Februar|M\u00e4rz|Mai|Juni|Juli|Oktober|Dezember"
           "|\u044f\u043d\u0432\u0430\u0440\u044f|\u0444\u0435\u0432\u0440\u0430\u043b\u044f"
           "|\u043c\u0430\u0440\u0442\u0430|\u0430\u043f\u0440\u0435\u043b\u044f|\u043c\u0430\u044f"
           "|\u0438\u044e\u043d\u044f|\u0438\u044e\u043b\u044f|\u0430\u0432\u0433\u0443\u0441\u0442\u0430"
           "|\u0441\u0435\u043d\u0442\u044f\u0431\u0440\u044f|\u043e\u043a\u0442\u044f\u0431\u0440\u044f"
           "|\u043d\u043e\u044f\u0431\u0440\u044f|\u0434\u0435\u043a\u0430\u0431\u0440\u044f)")
_DATE = (r"(?:\d{4}-\d{2}-\d{2}|\d{1,2}\.\d{1,2}\.\d{2,4}|\d{1,2}\.?\s+%s\s+\d{4}|%s\s+\d{1,2},?\s+\d{4})"
         % (_MONTHS, _MONTHS))
_FACT_SOURCE = r"(?:facts?|TCP[\s-]+Facts|KB|knowledge\s+base|Fakten|fact\s+base)"
SOURCE_TRACE = (
    # the ids the knowledge base and the intake give: KB-Q7M4, F-Q7M4, F-Q7M4.1 (awb/codes.py), capitals only
    ("KB", r"(?<![\w-])%s(?![\w-])" % codes.KB),
    ("F", r"(?<![\w-])%s(?![\w-])" % codes.FILE_ID),
    # a release of the facts dataset (awb/tcp/dataset.py: tcp-facts-<date>) and a version or release of the facts
    ("release", r"(?i:tcp-facts-\d{4}-\d{2}-\d{2}(?:\.[a-z]+)*)"),
    ("release", r"(?i:%s\s+(?:release|version|dataset)s?)" % _FACT_SOURCE),
    ("release", r"(?i:(?:release|version)\s+v?\d[\w.-]*\s+of\s+(?:the\s+)?%s)" % _FACT_SOURCE),
    ("release", r"(?i:Faktenversion|Fakten-Release|Faktenstand)"),
    ("release", r"(?i:\u0432\u0435\u0440\u0441\w*\s+\u0444\u0430\u043a\u0442\u043e\u0432"
                r"|\u0440\u0435\u043b\u0438\u0437\w*\s+\u0444\u0430\u043a\u0442\u043e\u0432)"),
    # the stamps `awb kb` prints beside a fact: grade live, level V3
    ("grade", r"(?i:grade)\s+(?:live|contract|docs|said|assumed)"),
    ("level", r"(?i:level)\s+V[0-4]"),
    # when the source was read: checked on DATE, read 2026-12-08, geprüft am DATE, проверено DATE
    ("checked", r"(?i:(?:last\s+)?(?:read|checked|verified|retrieved|accessed|looked\s+up|rechecked)"
                r"(?:\s+on|\s+at|:)?)\s+%s" % _DATE),
    ("checked", r"(?i:as\s+of\s+(?:the\s+|our\s+)?(?:last\s+|latest\s+)?(?:%s\s+)?(?:fact\s+)?check)"
                % _FACT_SOURCE),
    ("checked", r"(?i:(?:gepr\u00fcft|gelesen|verifiziert|abgerufen|best\u00e4tigt)(?:\s+am|\s+zum)?)\s+%s" % _DATE),
    ("checked", r"(?i:(?:\u043f\u0440\u043e\u0432\u0435\u0440\u0435\u043d[\u043e\u0430]?|"
                r"\u043f\u0440\u043e\u0447\u0438\u0442\u0430\u043d[\u043e\u0430]?)"
                r"(?:\s+\u043d\u0430)?)\s+%s" % _DATE),
    # a source note in brackets: (source: ...), (Quelle: ...), (источник: ...)
    ("source", r"(?<=\()\s*(?i:sources?|Quellen?|\u0438\u0441\u0442\u043e\u0447\u043d\u0438\u043a\w*)\s*:"),
)
_REPORTED_CHECK_RE = re.compile(
    r"(?<!\w)(?:was|were|is|are|been|be|wurde|wurden|ist|sind|worden"
    r"|\u0431\u044b\u043b\u043e|\u0431\u044b\u043b|\u0431\u044b\u043b\u0430|\u0431\u044b\u043b\u0438)\s+$",
    re.IGNORECASE)
"""An auxiliary right before a check date: "the behaviour was checked on DATE in a live test" reports the check as
an event of the text (the evidence line of a docs issue, awb/tcp/docsreport.py), it is no note on a source."""


_CHECK_DATE_RE = re.compile(r"(?:last\s+)?(?:read|checked|verified|retrieved|accessed|looked|rechecked|gepr\u00fcft"
                            r"|gelesen|verifiziert|abgerufen|best\u00e4tigt|\u043f\u0440\u043e\u0432\u0435\u0440\u0435\u043d"
                            r"|\u043f\u0440\u043e\u0447\u0438\u0442\u0430\u043d)", re.IGNORECASE)


def _reported_check(text: str, m) -> bool:
    """True for a check date written as an event of the sentence (see _REPORTED_CHECK_RE)."""
    if not _CHECK_DATE_RE.match(m.group(0)):
        return False
    return bool(_REPORTED_CHECK_RE.search(text[max(0, m.start() - 24):m.start()]))


_LABEL_WORDS = ("option|options|approach|plan|pattern|model|variant|path|track|setup|strategy|design|scenario|route"
                "|playbook|Option|Variante|Ansatz|Modell")
_QUOTED_LABEL = r"[\"\u201c\u201e\u00ab]\s*[A-Z][\w-]*(?:\s+[A-Z][\w-]*){0,3}\s*[\"\u201d\u201c\u00bb]"
# an invented name for an option: a quoted capitalised coinage next to the word for the option (22 deletions of
# invented labels and jargon; the jargon itself is in rules/banned-words.txt and rules/banned-phrases.txt)
INVENTED_LABEL = (
    ("label", r"%s\s+(?i:%s)" % (_QUOTED_LABEL, _LABEL_WORDS)),
    ("label", r"(?i:%s)\s*:?\s*%s" % (_LABEL_WORDS, _QUOTED_LABEL)),
)
# (label, regular expression). Acronyms that are ordinary letters in lower case (BSI, C5) match in capitals only.
CERTIFICATIONS = (
    ("BSI", r"BSI"),
    ("ISO", r"(?i:ISO(?:/IEC)?[ \u00a0-]?27001)"),
    ("SOC", r"(?i:SOC[ \u00a0-]?2)"),
    ("TISAX", r"(?i:TISAX)"),
    ("KRITIS", r"(?i:KRITIS)"),
    # C5 is also an instance family of a public cloud: "C5 instances" is a flavor, not a certification claim
    ("C5", r"C5(?![ \u00a0]*(?i:instances?|instance[ \u00a0]+(?:family|type)|family|flavou?rs?|VMs?|nodes?)(?!\w))"),
    ("IT-Grundschutz", r"(?i:(?:IT[-\u2010\u2011 \u00a0]?)?Grundschutz)"),
)

# a dash used as a pause: the em dash and its look-alikes anywhere (horizontal bar, two- and three-em dash, the
# small and vertical forms), the en dash, figure dash, minus sign, hyphen and the small and fullwidth hyphen-minus
# when they stand between spaces (a range such as 10-20 is fine)
_EM_DASH_RE = re.compile(r"[\u2014\u2015\u2e3a\u2e3b\ufe58\ufe31]"
                         r"|(?<!\S)[\u2010-\u2013\u2212\ufe63\uff0d\ufe32](?!\S)")
# a comma directly before "and" or "or", also the comma look-alikes (Arabic, ideographic, small, fullwidth and the
# low single quotation mark)
_COMMA_AND_OR_RE = re.compile(r"[,\u060c\u3001\ufe50\ufe51\uff0c\u201a]\s*(?:(?P<g0>and)|(?P<g1>or))(?!\w)",
                              re.IGNORECASE)
_COMMA_LABELS = ["and", "or"]


def _phrase_source(phrase: str) -> str:
    """A rule phrase as a regular expression: any whitespace run between words, both apostrophes, all hyphens."""
    out: list[str] = []
    for i, word in enumerate(phrase.split()):
        if i:
            out.append(r"\s+")
        for ch in word:
            if ch in _APOSTROPHES:
                out.append("[%s]" % _APOSTROPHES)
            elif ch in _HYPHENS:
                out.append("[%s]" % _HYPHENS)
            else:
                out.append(re.escape(ch))
    return "".join(out)


def _named(items, flags=0):
    """One pattern over (label, source) items, longest source first, whole words. (pattern, labels) or None."""
    items = sorted(((lab, src) for lab, src in items if src), key=lambda it: -len(it[1]))
    if not items:
        return None
    body = "|".join("(?P<g%d>%s)" % (i, src) for i, (_, src) in enumerate(items))
    return re.compile(r"(?<!\w)(?:%s)(?!\w)" % body, flags), [lab for lab, _ in items]


def _label_word(phrase: str) -> str:
    """The word a hint quotes for a phrase: its longest word (the first of equals)."""
    words = phrase.split()
    return max(words, key=lambda w: (sum(c.isalnum() for c in w), -words.index(w)))


@dataclass
class _Compiled:
    words: tuple | None
    phrases: tuple | None
    vendors: tuple | None
    commitments: tuple | None
    earlier: tuple | None
    certifications: tuple | None
    allowed: tuple | None = None
    others: tuple | None = None
    his: tuple | None = None
    weakness: tuple | None = None
    own_state: tuple | None = None
    sales: tuple | None = None
    history: tuple | None = None
    labels: tuple | None = None
    traces: tuple | None = None


_COMPILED: dict = {}


def _compiled(rules: Rules, rules_dir: Path | None = None) -> _Compiled:
    key = str(Path(rules_dir) if rules_dir is not None else RULES_DIR)
    cached = _COMPILED.get(key)
    if cached is not None and cached[0] is rules:
        return cached[1]
    ci = re.IGNORECASE
    comp = _Compiled(
        words=_named([(w, _phrase_source(w)) for w in rules.banned_words], ci),
        phrases=_named([(_label_word(p), _phrase_source(p)) for p in rules.banned_phrases]
                       + list(BANNED_PATTERNS), ci),
        vendors=_named([("", _phrase_source(v)) for v in rules.vendor_names], ci),
        commitments=_named([(lab, _phrase_source(p)) for lab, p in COMMITMENTS + COMMITMENTS_MORE], ci),
        earlier=_named([(lab, _phrase_source(p)) for lab, p in EARLIER_MAIL + EARLIER_MAIL_MORE], ci),
        certifications=_named(CERTIFICATIONS),
        allowed=_named([("", _phrase_source(t)) for t in rules.allowed_terms], ci),
        others=_named([(_label_word(c), _phrase_source(c)) for c in rules.other_connectors
                       if c not in rules.banned_words], ci),
        his=_named([(c, _phrase_source(c)) for c in rules.connectors], ci),
        weakness=_named([(lab, _phrase_source(p)) for lab, p in WEAKNESS] + list(WEAKNESS_STATE), ci),
        own_state=_named(OWN_STATE, ci),
        sales=_named([(_label_word(p), _phrase_source(p)) for p in SALES_TONE], ci),
        history=_named(DRAFT_HISTORY + WORK_REMARK, ci),
        labels=_named(INVENTED_LABEL),
        traces=_named(SOURCE_TRACE),
    )
    _COMPILED[key] = (rules, comp)
    return comp


# --------------------------------------------------------------------------- what is prose

_FENCE_RE = re.compile(r"^ {0,3}(`{3,}|~{3,})(.*)$")
_URL_RE = re.compile(r"(?i:\b(?:https?|ftp)://|\bwww\.)[^\s<>()\[\]\"'`]+")
_MAIL_RE = re.compile(r"[\w.+-]+@[\w-]+(?:\.[\w-]+)+")
_LINK_TARGET_RE = re.compile(r"(?<=\])\([^()\s]*(?:\s+\"[^\"]*\")?\)")
_TRAILING = ".,;:!?"


def _placeholder(n: int) -> str:
    """What a literal becomes: one neutral word, padded to the same length."""
    return "x" + " " * (n - 1) if n > 0 else ""


def _code_spans(line: str) -> list[tuple[int, int]]:
    """(start, end) of every inline code span of a line, backticks included."""
    spans: list[tuple[int, int]] = []
    i, n = 0, len(line)
    while i < n:
        if line[i] != "`":
            i += 1
            continue
        j = i
        while j < n and line[j] == "`":
            j += 1
        width = j - i
        k, end = j, -1
        while k < n:
            if line[k] != "`":
                k += 1
                continue
            e = k
            while e < n and line[e] == "`":
                e += 1
            if e - k == width:
                end = e
                break
            k = e
        if end < 0:
            i = j
        else:
            spans.append((i, end))
            i = end
    return spans


def _mask_code_spans(line: str) -> str:
    out: list[str] = []
    last = 0
    for a, b in _code_spans(line):
        out.append(line[last:a])
        out.append(_placeholder(b - a))
        last = b
    out.append(line[last:])
    return "".join(out)


def _mask_urls(line: str) -> str:
    def url(m: re.Match) -> str:
        s = m.group(0)
        keep = len(s) - len(s.rstrip(_TRAILING))
        return _placeholder(len(s) - keep) + s[len(s) - keep:]

    line = _LINK_TARGET_RE.sub(lambda m: " " * len(m.group(0)), line)
    line = _URL_RE.sub(url, line)
    return _MAIL_RE.sub(lambda m: _placeholder(len(m.group(0))), line)


def _mask_line(line: str) -> str:
    return _mask_urls(_mask_code_spans(line))


def prose(text: str) -> str:
    """`text` with line breaks normalised and every literal (code blocks, inline code, URLs, mail addresses, link
    targets) taken out. The lines stay where they are, so line numbers are those of the text."""
    lines = text.replace("\r\n", "\n").replace("\r", "\n").split("\n")
    out = list(lines)
    i = 0
    while i < len(lines):
        m = _FENCE_RE.match(lines[i])
        if m and not (m.group(1)[0] == "`" and "`" in m.group(2)):
            fence = m.group(1)
            close = re.compile(r"^ {0,3}%s{%d,}[ \t]*$" % (re.escape(fence[0]), len(fence)))
            end = next((k for k in range(i + 1, len(lines)) if close.match(lines[k])), None)
            if end is not None:
                for k in range(i, end + 1):
                    out[k] = ""
                i = end + 1
                continue
        out[i] = _mask_line(lines[i])
        i += 1
    return "\n".join(out)


OWNER_BLOCK = "For you, not part of the text"
OWNER_BLOCK_LINES = 5
OWNER_BLOCK_RE = re.compile(r"(?i)^[ \t>*_#]*(?:for you, not part of the (?:text|mail)|f\u00fcr dich, nicht teil "
                            r"(?:des textes|der mail)|для тебя, не часть (?:текста|письма))\b")
"""The head of the block below a mail draft with the sources and dates for the owner (2026-12-23)."""


def without_owner_block(text: str) -> str:
    """`text` with the head of such a block and its next OWNER_BLOCK_LINES lines emptied, up to a rule; the line numbers
    stay. A longer block is read as text again, so nothing much can hide in it."""
    lines = text.replace("\r\n", "\n").replace("\r", "\n").split("\n")
    left = 0
    for i, line in enumerate(lines):
        if OWNER_BLOCK_RE.match(line):
            left = OWNER_BLOCK_LINES + 1
        elif _RULE_RE.match(line):
            left = 0
        if left and line.strip():
            lines[i] = ""
            left -= 1
    return "\n".join(lines)


# --------------------------------------------------------------------------- the checks


@dataclass
class _Hit:
    start: int
    end: int
    cls: str
    label: str = ""


def _glued(text: str, start: int, end: int) -> bool:
    """True when the match is part of an identifier: a path, a package, a host or file name."""
    before = text[start - 1] if start > 0 else ""
    after = text[end] if end < len(text) else ""
    if (before and before in "/\\_@") or (after and after in "/\\_@"):
        return True
    if before in (".", ":") and start >= 2 and text[start - 2].isalnum():
        return True
    if after in (".", ":") and end + 1 < len(text) and text[end + 1].isalnum():
        return True
    return False


def _find(text: str, compiled, cls: str, skip=None) -> list[_Hit]:
    if compiled is None:
        return []
    pattern, labels = compiled
    out = []
    for m in pattern.finditer(text):
        if _glued(text, m.start(), m.end()):
            continue
        if skip is not None and skip(text, m):
            continue
        out.append(_Hit(m.start(), m.end(), cls, labels[int(m.lastgroup[1:])]))
    return out


def _merge(hits: list[_Hit]) -> list[_Hit]:
    """Overlapping hits of one class count once (the first)."""
    out: list[_Hit] = []
    last_end: dict[str, int] = {}
    for h in sorted(hits, key=lambda h: (h.start, -h.end)):
        if h.start < last_end.get(h.cls, -1):
            continue
        out.append(h)
        last_end[h.cls] = max(h.end, last_end.get(h.cls, -1))
    return out


_TAG_RE = re.compile(r"""</?[A-Za-z][A-Za-z0-9]*(?:\s(?:(?>"[^"<\n]*")|(?>'[^'<\n]*')|[^<>\n])*+)?/?>""")
"""An inline tag, its quoted attribute values read whole (a > inside one does not end the tag)."""
_MARKS = str.maketrans("", "", "*~")


def rendered(text: str) -> str:
    """The prose as a reader sees it once it is rendered, line by line (the line count stays): inline HTML tags
    dropped, entities decoded, emphasis and strike marks (* ~) dropped, invisible format characters dropped,
    fullwidth forms, ligatures, accents and look-alike letters of other scripts folded to plain letters. So
    le*ver*age, lev<b>er</b>age, lev&#101;rage and a Cyrillic look-alike all read as the banned word."""
    from awb.matcher import fold_text

    out: list[str] = []
    for line in text.split("\n"):
        v = _TAG_RE.sub("", line)
        if "&" in v:
            v = html.unescape(v)
        v = v.translate(_MARKS)
        v = "".join(c for c in v if unicodedata.category(c) != "Cf")
        v = fold_text(v)
        out.append(v.replace("\r", " ").replace("\n", " "))
    return "\n".join(out)


def _line_starts(text: str) -> list[int]:
    return [0] + [i + 1 for i, c in enumerate(text) if c == "\n"]


def _lined_hits(masked: str, mode: str, scope: str, comp: _Compiled) -> list[tuple[int, _Hit]]:
    """(line, hit) of the word and punctuation classes, found in the prose as written and in its rendered view.
    Per line, class and label the larger count wins, so a hit found in both counts once."""
    groups: list[dict] = []
    for text in (masked, rendered(masked)):
        starts = _line_starts(text)
        found: dict = {}
        for h in _prose_hits(text, mode, scope, comp):
            line = bisect_right(starts, h.start)
            found.setdefault((line, h.cls, h.label), []).append((line, h))
        groups.append(found)
    out: list[tuple[int, _Hit]] = []
    for key in set(groups[0]) | set(groups[1]):
        a, b = groups[0].get(key, []), groups[1].get(key, [])
        out.extend(a if len(a) >= len(b) else b)
    out.sort(key=lambda t: (t[0], t[1].start))
    return out


def _prose_hits(text: str, mode: str, scope: str, comp: _Compiled) -> list[_Hit]:
    """Hits of the word and punctuation classes in a text that is already prose."""
    hits: list[_Hit] = [_Hit(m.start(), m.end(), "em-dash") for m in _EM_DASH_RE.finditer(text)]
    hits += [_Hit(m.start(), m.end(), "comma-and-or", _COMMA_LABELS[int(m.lastgroup[1:])])
             for m in _COMMA_AND_OR_RE.finditer(text)]
    allowed = _find(text, comp.allowed, "allowed") if comp.allowed else []

    def _in_allowed(h) -> bool:
        return any(a.start <= h.start and h.end <= a.end for a in allowed)

    phrases = [h for h in _find(text, comp.phrases, "banned-phrase") if not _in_allowed(h)]
    hits += phrases
    hits += [h for h in _find(text, comp.words, "banned-word")
             if not any(p.start <= h.start and h.end <= p.end for p in phrases) and not _in_allowed(h)]
    hits += _find(text, comp.commitments, "commitment")
    hits += _find(text, comp.earlier, "earlier-mail")
    hits += _find(text, comp.weakness, "weakness", skip=_conditional_state)
    if mode != "chat":
        hits += _find(text, comp.own_state, "weakness")
    hits += _find(text, comp.sales, "sales-tone")
    hits += _find(text, comp.history, "draft-history")
    hits += _find(text, comp.labels, "invented-label")
    if scope == "tcp":
        hits += _find(text, comp.vendors, "vendor-name")
    hits += _find(text, comp.certifications, "certification")
    hits += _find(text, comp.traces, "source-trace", skip=_reported_check)
    return _merge(hits)


def _hint(cls: str, label: str = "") -> str:
    if cls == "em-dash":
        return "a dash used as a pause: write a comma, a full stop or parentheses"
    if cls == "comma-and-or":
        return 'a comma directly before "%s": drop the comma' % label
    if cls == "banned-word":
        return 'banned word "%s" (rules/%s)' % (label, WORDS_FILE)
    if cls == "banned-phrase":
        return 'banned phrase with "%s" (rules/%s)' % (label, PHRASES_FILE)
    if cls == "weakness" and label in _OWN_LABELS:
        return ('our own test state (%s): state the fact without our test state, or move it into an internal file'
                % label)
    if cls == "weakness":
        return 'an admission of weakness with "%s": say what is known and what is open, without apology' % label
    if cls == "sales-tone":
        return 'sales tone with "%s": state the fact, not the praise' % label
    if cls == "draft-history" and label in _WORK_LABELS:
        return 'a remark on your own work with "%s": the reader gets the text alone, tell him in chat' % label
    if cls == "draft-history":
        return 'a pointer to an earlier version with "%s": write only what holds now' % label
    if cls == "invented-label":
        return "an invented name for an option: call it by what it is"
    if cls == "commitment":
        return 'a commitment with "%s": say what happens, not what you promise' % label
    if cls == "earlier-mail":
        return 'a pointer to an earlier mail with "%s": say the point again' % label
    if cls == "vendor-name":
        return "a vendor name in TCP prose (rules/%s): keep literal identifiers in code" % VENDORS_FILE
    if cls == "certification":
        return 'a certification claim with "%s": no fact of the knowledge base on TCP names it, add one (awb kb add) or leave the claim out' % label
    if cls == "closing-summary":
        return "a closing section that sums up: end with the last point or the ask"
    if cls == "indirect-question":
        return ("a %s in the form of an indirect question: a plain noun or an instruction (Prerequisites, Symptom, "
                "Enter these values)" % label)
    if cls == "source-trace":
        return ('a source trace (%s): give what holds, without its id, release or check date; sources stay in '
                'reviews/ and STATE.md' % label)
    return label


_QUOTA_RE = re.compile(
    r"(?i)\b(?:quota[s]?[\s-]+(?:increase|raise|extension|request|change)s?"
    r"|(?:increase|raise|extend|higher|more|additional)\b[^.\n]{0,40}?\bquota"
    r"|(?:kontingent|quoten?)[\s-]*(?:erh\u00f6hung|anhebung|erweiterung|anfrage|antrag)"
    r"|(?:erh\u00f6h|anheb|erweiter)\w*\b[^.\n]{0,40}?\b(?:kontingent|quote)\w*"
    r"|(?:kontingent|quote)\w*\b[^.\n]{0,40}?\b(?:erh\u00f6h|anheb|erweiter)\w*)")
_IAM_RE = re.compile(r"(?i)\bIAM\b|identity\s+(?:and|&)\s+access\s+management")


def _quota_without_iam(text: str) -> int | None:
    """The position of the first quota increase request in `text` when the text never names the IAM, else None (the
    owner's word of 2026-12-16: a quota mail template tells the customer to send it from an e-mail address that is
    registered in the TCP IAM, KB-ILQR)."""
    m = _QUOTA_RE.search(text)
    if m is None or _IAM_RE.search(text):
        return None
    return m.start()


# --------------------------------------------------------------------------- structure: lines, bullets, sentences

_HEADING_RE = re.compile(r"^ {0,3}#{1,6}(?:[ \t]|$)")
_RULE_RE = re.compile(r"^ {0,3}([-*_])(?:[ \t]*\1){2,}[ \t]*$")
_SETEXT_RE = re.compile(r"^ {0,3}(?:=+|-+)[ \t]*$")
_TABLE_RE = re.compile(r"^[ \t]*\|")
_TABLE_SEP_RE = re.compile(r"^[ \t]*\|?[ \t]*:?-+:?[ \t]*(?:\|[ \t]*:?-+:?[ \t]*)+\|?[ \t]*$")
_BULLET_RE = re.compile(r"^(?P<indent>[ \t]*)(?:[-*+]|\d{1,9}[.)])[ \t]+(?P<body>\S.*)$")
_BOLD_START_RE = re.compile(r"(?:\*\*|__)\S")

_WORD_RE = re.compile(r"[^\W_]+(?:['\u2019\-\u2010\u2011][^\W_]+)*")
_LETTERS_RE = re.compile(r"[^\W\d_]+")
_END_RE = re.compile(r"[.!?]+[\"')\]\u2019\u201d]*(?=\s|$)")
_ABBREV_BEFORE_RE = re.compile(r"(?<![^\W\d_])([^\W\d_]+(?:\.[^\W\d_]+)*)$")
_ABBREVIATIONS = frozenset("""
e.g i.e etc vs cf approx incl excl esp resp fig no nr ca z.b bzw d.h u.a usw ggf evtl inkl mr mrs ms dr prof
st jr sr inc ltd co corp dept min max sec p pp vol
""".split())


@dataclass
class _Line:
    start: int
    text: str
    kind: str   # blank, heading, rule, table, bullet, text


@dataclass
class _Sentence:
    start: int
    text: str
    words: int
    bullet: bool = False
    unit: int = -1      # the paragraph or bullet item it belongs to


FRONT_MATTER_LINES = 40
"""A block between two --- lines at the very top, at most this long, is front matter (YAML of a skill or a page)."""


def _front_matter(lines: list[_Line]) -> int:
    """The index of the closing --- of front matter at the top of a text, or -1."""
    if not lines or lines[0].text.rstrip() != "---":
        return -1
    for i in range(1, min(len(lines), FRONT_MATTER_LINES + 2)):
        if lines[i].text.rstrip() in ("---", "..."):
            return i
    return -1


def _lines(text: str) -> list[_Line]:
    out: list[_Line] = []
    pos = 0
    for raw in text.split("\n"):
        out.append(_Line(pos, raw, "text"))
        pos += len(raw) + 1
    close = _front_matter(out)
    for i, ln in enumerate(out):
        s = ln.text
        if i == 0 and close > 0 or i == close:
            ln.kind = "rule"      # the fences of front matter; its key lines stay text
        elif not s.strip():
            ln.kind = "blank"
        elif _HEADING_RE.match(s):
            ln.kind = "heading"
        elif _SETEXT_RE.match(s) and i and out[i - 1].kind == "text":
            ln.kind = "rule"
            out[i - 1].kind = "heading"
        elif _RULE_RE.match(s) or _TABLE_SEP_RE.match(s):
            ln.kind = "rule"
        elif _TABLE_RE.match(s):
            ln.kind = "table"
        elif _BULLET_RE.match(s):
            ln.kind = "bullet"
    return out


def _indent(s: str) -> int:
    return len(s.expandtabs(4)) - len(s.expandtabs(4).lstrip())


def _bullet_runs(lines: list[_Line]) -> list[list[int]]:
    """Runs of bullet lines (indexes). A blank line between bullets keeps the run, an indented line or a line
    right after an item continues it, any other line ends it."""
    runs: list[list[int]] = []
    cur: list[int] = []
    gap = False
    for i, ln in enumerate(lines):
        if ln.kind == "bullet":
            cur.append(i)
            gap = False
        elif ln.kind == "blank":
            gap = bool(cur)
        elif ln.kind == "text" and cur and (not gap or ln.text[:1] in (" ", "\t")):
            continue
        elif cur:
            runs.append(cur)
            cur, gap = [], False
    if cur:
        runs.append(cur)
    return runs


def _units(lines: list[_Line]) -> list[tuple[int, int, bool]]:
    """Paragraphs and bullet items as (start, end, is a bullet item). Headings, tables and rules are not units."""
    units: list[tuple[int, int, bool]] = []
    cur: list | None = None
    prev = None
    for ln in lines:
        if ln.kind == "bullet":
            if cur:
                units.append((cur[0], cur[1], cur[2]))
            m = _BULLET_RE.match(ln.text)
            cur = [ln.start + m.start("body"), ln.start + len(ln.text), True]
        elif ln.kind == "text":
            if cur is not None and prev in ("text", "bullet"):
                cur[1] = ln.start + len(ln.text)
            else:
                if cur:
                    units.append((cur[0], cur[1], cur[2]))
                cur = [ln.start, ln.start + len(ln.text), False]
        elif cur:
            units.append((cur[0], cur[1], cur[2]))
            cur = None
        prev = ln.kind
    if cur:
        units.append((cur[0], cur[1], cur[2]))
    return units


def _is_abbreviation(seg: str, pos: int) -> bool:
    m = _ABBREV_BEFORE_RE.search(seg, 0, pos)
    return bool(m) and m.group(1).lower() in _ABBREVIATIONS


def _sentences(text: str, units: list[tuple[int, int, bool]]) -> list[_Sentence]:
    out: list[_Sentence] = []

    def add(offset: int, piece: str, bullet: bool, unit: int) -> None:
        n = len(_WORD_RE.findall(piece))
        if n:
            lead = len(piece) - len(piece.lstrip())
            out.append(_Sentence(offset + lead, piece.strip(), n, bullet, unit))

    for k, (a, b, bullet) in enumerate(units):
        seg = text[a:b]
        start = 0
        for m in _END_RE.finditer(seg):
            if m.group(0).rstrip("\"')]\u2019\u201d") == "." and _is_abbreviation(seg, m.start()):
                continue
            add(a + start, seg[start:m.end()], bullet, k)
            start = m.end()
        add(a + start, seg[start:], bullet, k)
    return out


_NOT_AN_ITEM_START = frozenset("""
i we you he she it they this that these those there if when while because since although though so then but
which who where
""".split())


def _first_word(s: str) -> str:
    m = _WORD_RE.search(s)
    return m.group(0).lower() if m else ""


def _triads(sentence: str) -> int:
    """Lists of exactly three items written inline such as "A, B and C" (with an Oxford comma too)."""
    count = 0
    for m in re.finditer(r"(?<!\w)(?:and|or)(?!\w)", sentence, re.IGNORECASE):
        before = sentence[:m.start()]
        cut = max(before.rfind(";"), before.rfind(":"), before.rfind("("))
        parts = before[cut + 1:].split(",")
        if len(parts) < 2:
            continue
        if not parts[-1].strip():
            parts = parts[:-1]
        if len(parts) < 2:
            continue
        items = 0
        ok = True
        for k, part in enumerate(reversed(parts)):
            n = len(_WORD_RE.findall(part))
            if n == 0:
                ok = False
                break
            first = k == len(parts) - 1 or n > 3
            if not first and _first_word(part) in _NOT_AN_ITEM_START:
                ok = False
                break
            items += 1
            if n > 3:
                break
        after = re.split(r"[,;:()]", sentence[m.end():], maxsplit=1)[0]
        n_after = len(_WORD_RE.findall(after))
        if not ok or not 1 <= n_after <= 4 or _first_word(after) in _NOT_AN_ITEM_START:
            continue
        if items + 1 == 3:
            count += 1
    return count


# --------------------------------------------------------------------------- his voice: fragments, comma splices,
# verdict headings. There is no tagger in the standard library, so a finite verb is found by rule: an auxiliary or
# a contraction, a subject pronoun with a word after it, a base verb at the start (an order), or a verb form of the
# list below after a word that is not a determiner or a preposition. The rule misses a verb it does not know and
# takes a noun such as "check" for a verb after an adjective. The numbers are reported, never blocking.

_AUXILIARIES = frozenset("""
am is are was were be been being has have had do does did can could will would shall should may might must ought
cannot
""".split())
_SUBJECT_CONTRACTIONS = frozenset("""
i'm you're we're they're he's she's it's that's there's here's what's who's i've you've we've they've i'll you'll
we'll they'll he'll she'll it'll that'll i'd you'd we'd they'd he'd she'd it'd let's
""".split())
_SUBJECTS = frozenset("i you he she it we they".split())
_DETERMINERS = frozenset("""
a an the this that these those my your our their its his her no each every any some all both either neither one
two three first second next last same other another such of for to in on at by with from into onto per via about
""".split())
_VERB_BASES = frozenset("""
accept add agree allow answer apply arrive ask attach avoid become begin believe belong block book break bring
build buy call cancel carry cause change charge check choose clean close come compare configure confirm connect
contain continue copy correct cost count cover create cut decide define delete deliver depend deploy describe
destroy differ disable do drop enable encrypt end enter exist expect expire explain fail fall feel fetch fill
find finish fit fix follow forget get give go grow happen hear help hide hit hold hope host include increase
install keep know last lead learn leave let lie like limit link list listen live load lock log look lose love
make match matter mean meet migrate mind miss mount move need offer open order own pass pay plan play point
prefer prepare prevent print promise protect prove provide publish pull push put reach read receive reduce refer
register reject release remain remember remove rename replace reply report request require reserve resize restart
restore return reuse review run save say scale see seem sell send serve set share show shut sign sit sleep sort
sound speak spend split stand start state stay stop store suggest supply support suppose sync take talk teach tell
test thank think throw track transfer try turn understand update upgrade upload use wait want warn watch win wish
work worry write
""".split())
_IRREGULAR_PAST = frozenset("""
became began bought brought built came chose did drew drove fell felt found forgot froze gave went got grew heard
held hid kept knew laid led left lost made meant met paid ran rose said saw sold sent shook shot showed sat slept
spoke spent stood stole stuck swore took taught tore told thought threw understood woke wore won wrote rebuilt
rewrote
""".split())


def _verb_forms(bases) -> frozenset:
    """The -s and past forms of the base verbs, generated by the regular rules (a few extra forms do no harm)."""
    forms: set[str] = set()
    for b in bases:
        forms.add(b + "s")
        if b.endswith(("s", "x", "z", "ch", "sh", "o")):
            forms.add(b + "es")
        if len(b) > 2 and b.endswith("y") and b[-2] not in "aeiou":
            forms.update((b[:-1] + "ies", b[:-1] + "ied"))
        elif b.endswith("e"):
            forms.add(b + "d")
        else:
            forms.add(b + "ed")
            if len(b) >= 3 and b[-1] not in "aeiouwxy" and b[-2] in "aeiou" and b[-3] not in "aeiou":
                forms.add(b + b[-1] + "ed")
    return frozenset(forms)


_VERB_FORMS = _verb_forms(_VERB_BASES) | _IRREGULAR_PAST
_ANSWER_WORDS = frozenset("yes no correct right true false done agreed sure ok okay thanks hi hello".split())
_SUBORDINATORS = frozenset("""
if when while because since although though as after before once unless until whereas whether where whenever
wherever even
""".split())
_SPLICE_SUBJECTS = frozenset("i you he she it we they there this that these those".split())
_TERMINAL = ".!?"
_CLOSERS = "\"')]’”*_"


def _lowered(text: str) -> list[str]:
    return [w.lower().replace("’", "'") for w in _WORD_RE.findall(text)]


def _finite(words: list[str]) -> bool:
    """True when the lower-cased words hold a finite verb by the rule above."""
    for i, w in enumerate(words):
        if w in _AUXILIARIES or w in _SUBJECT_CONTRACTIONS or w.endswith("n't"):
            return True
        if w in _SUBJECTS and i + 1 < len(words):
            return True
        prev = words[i - 1] if i else ""
        if i == 0 or (i == 1 and prev == "please"):
            if w in _VERB_BASES:
                return True
            continue
        if prev in _DETERMINERS:
            continue
        if w in _VERB_BASES or w in _VERB_FORMS:
            return True
    return False


def _is_fragment(s: _Sentence) -> bool:
    """A sentence of running prose (not a bullet item) that ends with . ! or ?, has at most FRAGMENT_MAX_WORDS
    words, is not a one-word answer or greeting and holds no finite verb: "No downtime." "The catch?"."""
    if s.bullet or s.words > FRAGMENT_MAX_WORDS:
        return False
    end = s.text.rstrip().rstrip(_CLOSERS)
    if not end or end[-1] not in _TERMINAL:
        return False
    words = _lowered(s.text)
    if len(words) == 1 and words[0] in _ANSWER_WORDS:
        return False
    return not _finite(words)


def _splices(sentence: str) -> int:
    """Comma splices: two clauses with a verb each, joined by a comma alone: "The quota is fine, it is the flavor
    that fails." Not counted: a clause that starts with if, when, because and the like, an opening word or phrase
    ("Yes, it works"), a comma before then, so or but, a short aside (", I think,") and a short tail (", I think.")."""
    count = 0
    for m in re.finditer(r",\s+", sentence):
        after = _lowered(sentence[m.end():])
        if len(after) < 3:
            continue
        w0, w1 = after[0], after[1]
        if not (w0 in _SUBJECT_CONTRACTIONS
                or (w0 in _SPLICE_SUBJECTS
                    and (w1 in _AUXILIARIES or w1.endswith("n't") or w1 in _VERB_FORMS
                         or (w1 in _VERB_BASES and w0 in ("i", "you", "we", "they"))))):
            continue
        rest = sentence[m.end():]
        comma = rest.find(",")
        if comma >= 0 and len(_WORD_RE.findall(rest[:comma])) <= 3:
            continue
        before = sentence[:m.start()]
        cut = max(before.rfind(","), before.rfind(";"), before.rfind(":"), before.rfind("("))
        clause = _lowered(before[cut + 1:])
        if len(clause) < 2 or clause[0] in _SUBORDINATORS or not _finite(clause):
            continue
        count += 1
    return count


# --------------------------------------------------------------------------- rhythm (the owner's word of 2026-12-11)
# His texts read choppy with a median target of 11 words. The rhythm rules count the sentences of running prose in
# modes mail and doc: a list item, a table cell, a heading, code, a greeting and a sign-off are no sentences.

_GREETING_WORDS = frozenset("""
hi hello hey dear hallo servus moin thanks thank regards best kind cheers br greetings viele beste mit lg vg
""".split())
GREETING_MAX_WORDS = 6
_ORDER_EXTRA = frozenset("click pick select press type tick paste download sign log go".split())
_HEDGES = frozenset("perhaps possibly potentially maybe arguably presumably conceivably somewhat".split())
_STACKED_HEDGE_RE = re.compile(r"(?i)(?<!\w)(?:may|might|could|would)\s+(?:perhaps|possibly|potentially|maybe"
                               r"|conceivably)(?!\w)")
_CLAIM_VERBS = frozenset("""
support supports provide provides offer offers handle handles scale scales enable enables allow allows deliver
delivers guarantee guarantees reduce reduces improve improves increase increases cost costs run runs need needs
require requires limit limits perform performs replicate replicates encrypt encrypts protect protects
""".split())
_TECH_WORDS = frozenset("""
cluster clusters database databases region regions flavor flavors instance instances bandwidth latency throughput
storage network backup backups quota quotas node nodes memory disk disks volume volumes subnet subnets server
servers vm vms gpu gpus cpu vcpu vcpus iops snapshot snapshots replica replicas
""".split())
_ACRONYM_RE = re.compile(r"(?<!\w)[A-Z]{2,6}(?!\w)")
_CONCRETE_RE = re.compile(r"\d|(?<![\w-])[a-z]{2}-[a-z]{2}(?:-[a-z0-9]+)*(?![\w-])")
SUMMARY_HEADINGS = frozenset(("conclusion", "conclusions", "summary", "in summary", "to sum up", "in conclusion",
                              "summing up", "wrap-up", "wrap up"))


def _rhythm_sentence(s: _Sentence) -> bool:
    """A sentence of running prose that counts for the rhythm: not a list item and not a greeting or sign-off."""
    if s.bullet:
        return False
    words = _lowered(s.text)
    return not (words and words[0] in _GREETING_WORDS and len(words) <= GREETING_MAX_WORDS)


def _is_order(s: _Sentence) -> bool:
    """An order to the reader ("Open the console.", "Please pick eu-de."): a short one is a step, not choppiness."""
    words = _lowered(s.text)
    if words and words[0] == "please":
        words = words[1:]
    return bool(words) and (words[0] in _VERB_BASES or words[0] in _ORDER_EXTRA)


def _choppy_runs(sentences: list[_Sentence], short: int, run: int) -> list[_Sentence]:
    """The first sentence of each run of `run` or more short sentences in a row inside one paragraph. A sentence
    of at most `short` words is short unless it is an order to the reader."""
    out: list[_Sentence] = []
    cur: list[_Sentence] = []
    for s in sentences + [None]:
        if s is not None and s.words <= short and not _is_order(s) and (not cur or cur[-1].unit == s.unit):
            cur.append(s)
            continue
        if len(cur) >= run:
            out.append(cur[0])
        cur = [s] if s is not None and s.words <= short and not _is_order(s) else []
    return out


def _hedge_stack(sentence: str) -> bool:
    words = set(_lowered(sentence))
    return bool(_STACKED_HEDGE_RE.search(sentence)) or len(words & _HEDGES) >= 2


def _vague_claim(paragraph: str) -> bool:
    """A paragraph that makes a technical claim (a claim verb and a technical word or an acronym) without a number,
    a version, a date or a region."""
    if _CONCRETE_RE.search(paragraph):
        return False
    words = set(_lowered(paragraph))
    if len(_WORD_RE.findall(paragraph)) < 8 or not words & _CLAIM_VERBS:
        return False
    return bool(words & _TECH_WORDS) or bool(_ACRONYM_RE.search(paragraph))


def _cv(counts: list[int]) -> float:
    if len(counts) < 2:
        return 0.0
    mean = statistics.fmean(counts)
    return statistics.pstdev(counts) / mean if mean else 0.0


_HEADING_MARKS_RE = re.compile(r"^ {0,3}#{1,6}[ \t]*|[ \t]+#+[ \t]*$")
_HEADING_NUMBER_RE = re.compile(r"^(?:\d+(?:\.\d+)*\.?|[A-Z]\.|(?i:step|part|phase)\s+\d+\s*[:.]?)\s+")
_VERDICT_RE = re.compile(
    r"(?i)(?<!\w)(?:verdict|bottom line|winners?|wins|takeaways?|tl;?dr|short answer|in a nutshell|no-brainer"
    r"|game[- ]changer|the way to go|the clear choice|the right choice|the better (?:choice|fit|option)"
    r"|pays off|makes sense|matters|beats)(?!\w)")
_VERDICT_LEAD_RE = re.compile(
    r"(?i)^(?:recommendation|decision|answer|result|conclusion|outcome|summary|bottom line)\s*:\s*\S+(?:\s+\S+)*")
_QUESTION_WORDS = frozenset("what how when where which who whom whose".split())


def heading_text(line: str) -> str:
    """The words of a heading line: the # marks, a numbering and emphasis marks taken off."""
    t = _HEADING_MARKS_RE.sub("", line).strip()
    t = t.replace("**", "").replace("__", "").strip()
    return _HEADING_NUMBER_RE.sub("", t).strip()


def _is_verdict(heading: str) -> bool:
    """A heading written as a verdict: it states a conclusion instead of naming a topic. "CCE is the right choice",
    "Why CCE wins", "Recommendation: CCE", "Costs stay low." A topic ("Network", "Next steps") and a question
    ("What is in scope") are not verdicts."""
    t = heading.strip()
    if not t:
        return False
    if _VERDICT_RE.search(t) or _VERDICT_LEAD_RE.match(t):
        return True
    words = _lowered(t)
    if not words or words[0] in _QUESTION_WORDS:
        return False
    if t.rstrip(_CLOSERS)[-1:] in (".", "!"):
        return True
    return len(words) >= 3 and any(w in _AUXILIARIES or w in _SUBJECT_CONTRACTIONS or w.endswith("n't")
                                   for w in words[1:])


_ASKS_ANY = r"(?:what|who|whose|whom|was|wer|wem|wen|что|кто|кому|чей)"
_ASKS_PLACE = r"(?:where|when|which|wo|wann|welche[rsnm]?|где|когда|какой|какая|какие|какое)"
_STOCK_LEAD = (r"(?:good to know|the following applies|gut zu wissen|es gilt folgendes|полезно знать"
               r"|действует следующее)")
_INDIRECT_HEAD_RE = re.compile(r"(?i)^(?:%s|%s)\s+\S|^%s\s*:?$" % (_ASKS_ANY, _ASKS_PLACE, _STOCK_LEAD))
_INDIRECT_LEAD_RE = re.compile(r"(?i)^(?:%s\s+[^:.!?,]{1,70}|%s)\s*:(?:\s|$)" % (_ASKS_ANY, _STOCK_LEAD))
"""The owner's word of 2026-12-14: "What you need:", "Where it is covered", "When to deviate", "Good to know:" read as
the mark of a machine text. A heading and a table head take every question word, a lead line only those that open no
ordinary clause ("When the run ends, ..." and "Where you use two zones:" stay). A heading with a question mark is a
real question (an FAQ) and stays, so does "How to ..."."""


def _indirect_questions(lines: list["_Line"]) -> list[tuple[int, str]]:
    """(line index, heading | table head | lead line) of every title written as an indirect question."""
    out = []
    for i, ln in enumerate(lines):
        if ln.kind == "heading":
            t = heading_text(ln.text)
            t = t.split(": ", 1)[1] if ": " in t and not _INDIRECT_HEAD_RE.match(t) else t
            if not t.endswith("?") and _INDIRECT_HEAD_RE.match(t):
                out.append((i, "heading"))
        elif ln.kind == "table" and i + 1 < len(lines) and _TABLE_SEP_RE.match(lines[i + 1].text):
            cells = [c.strip().strip("*_ ") for c in ln.text.strip().strip("|").split("|")]
            if any(_INDIRECT_HEAD_RE.match(c) and not c.endswith("?") for c in cells):
                out.append((i, "table head"))
        elif ln.kind == "text" and (i == 0 or lines[i - 1].kind != "text"):
            if _INDIRECT_LEAD_RE.match(ln.text.strip().lstrip("*_")):
                out.append((i, "lead line"))
    return out


_BOLD_LEAD_RE = re.compile(r"^ {0,3}(?:\*\*|__)[^*_\n]{1,60}?(?:[:.](?:\*\*|__)|(?:\*\*|__)[ \t]*[:.])")
"""A paragraph that opens with a bold label: **Network:** text, **Network**: text, **Note.** text."""
EXTRA_HEADINGS = frozenset("""
summary executive-summary overview background context introduction next-steps conclusion conclusions
key-takeaways takeaways benefits why-this-matters about about-me history changes change-log changelog appendix
tl;dr tldr notes final-notes closing-remarks disclaimer
""".split())
"""Headings of sections that drafts add on their own (43 of his deletions were whole sections). Without the
request a section with one of these headings is reported; words are joined by - here."""
_STEM_STOP = frozenset("""
with what when where which that this these those from into about your their there here have does will would
should could more most some than then them they were been also only each other such just like over under
""".split())


def _stems(text: str) -> set[str]:
    """Content words of a text, cut to their first five letters (a crude stem: migrate, migration, migrating)."""
    out = set()
    for w in _LETTERS_RE.findall((text or "").lower()):
        if len(w) >= 4 and w not in _STEM_STOP:
            out.add(w[:5])
    return out


def _extra_sections(lines: list[_Line], request: str | None) -> list[tuple[int, str]]:
    """(line, heading) of every section the request did not ask for. The first heading is the title when it is
    the first line with text and is never judged."""
    heads = [(i, heading_text(ln.text)) for i, ln in enumerate(lines) if ln.kind == "heading"]
    first_text = next((i for i, ln in enumerate(lines) if ln.kind not in ("blank", "rule")), None)
    if heads and heads[0][0] == first_text:
        heads = heads[1:]
    asked = _stems(request) if request is not None else None
    out = []
    for i, h in heads:
        if not h:
            continue
        if asked is None:
            key = re.sub(r"[\s:]+", "-", h.lower().strip(" .:")).strip("-")
            if key in EXTRA_HEADINGS:
                out.append((i + 1, h))
        elif not (_stems(h) & asked):
            out.append((i + 1, h))
    return out


def _p90(values: list[int]) -> int:
    """The 90th percentile by nearest rank."""
    if not values:
        return 0
    ordered = sorted(values)
    return ordered[max(0, math.ceil(0.9 * len(ordered)) - 1)]


def _num(x) -> str:
    x = float(x)
    return "%d" % x if x == int(x) else "%.1f" % x


def _per_1000(count: int, words: int) -> float:
    return round(count * 1000.0 / words, 1) if words else 0.0


def _structure(text: str) -> tuple[list[_Line], list[_Sentence]]:
    lines = _lines(text)
    return lines, _sentences(text, _units(lines))


# --------------------------------------------------------------------------- public checks


def _check_args(mode: str, scope: str) -> None:
    if mode not in MODES:
        raise WritingError("mode must be mail, doc or chat")
    if scope not in SCOPES:
        raise WritingError("scope must be tcp or hcs")


_CERTIFIED_RE = re.compile(r"(?i)\bcertified\b|\bcertificates?\b|\bcertification\b|\battest(?:ed|ation)\b")


def certification_facts() -> dict[str, str]:
    """label of CERTIFICATIONS -> the id of a fact on TCP that names it: scope tcp, in force, not expired, no
    negative, with the word certified, certificate or attested. A text for a customer carries no source (the class
    source-trace), so the source of a certification claim is the knowledge base. Empty when it cannot be read: then
    every claim blocks as before."""
    try:
        from awb import kb

        today = date.today().isoformat()
        out: dict[str, str] = {}
        for e in kb.load():
            if e.scope != "tcp" or e.is_retired or e.negative or (e.expires and e.expires < today):
                continue
            if not _CERTIFIED_RE.search(e.statement):
                continue
            for label, source in CERTIFICATIONS:
                if label not in out and re.search(r"(?<!\w)(?:%s)(?!\w)" % source, e.statement):
                    out[label] = e.id
        return out
    except Exception:
        return {}


def check_text(text: str, mode: str = "doc", scope: str = "tcp",
               request: str | None = None) -> tuple[list[Tell], dict]:
    """(tells, metrics) of a text. `request` is the text of the request the draft answers: with it a section
    whose heading shares no word with the request is reported as `extra-section`; without it the sections of
    EXTRA_HEADINGS are. In mode mail the block for the owner below the draft (OWNER_BLOCK) is no part of the text.
    Raises WritingError on an unknown mode or scope or an unreadable rule file."""
    _check_args(mode, scope)
    rules = load_rules()
    comp = _compiled(rules)
    text = text if isinstance(text, str) else ""
    masked = prose(without_owner_block(text) if mode == "mail" else text)
    starts = _line_starts(masked)

    def line_of(pos: int) -> int:
        return bisect_right(starts, pos)

    lined = _lined_hits(masked, mode, scope, comp)
    hits = [h for _, h in lined]
    facts = certification_facts() if any(h.cls == "certification" for h in hits) else {}
    tells = [Tell(line, h.cls, False, 'a certification claim with "%s": say no more than the fact %s says'
                  % (h.label, facts[h.label])) if h.cls == "certification" and h.label in facts
             else Tell(line, h.cls, not (mode == "chat" and h.cls in CHAT_SOFT), _hint(h.cls, h.label))
             for line, h in lined]

    lines, sentences = _structure(masked)
    for i, ln in enumerate(lines):
        if ln.kind == "text" and _BOLD_LEAD_RE.match(ln.text) and (i == 0 or lines[i - 1].kind != "text"):
            tells.append(Tell(i + 1, "bold-lead", mode != "chat",
                              "a paragraph that starts with a bold label: write the sentence without it"))
    extra = _extra_sections(lines, request)
    if extra:
        tells.append(Tell(extra[0][0], "extra-section", False,
                          "%s the request did not ask for: %s. Cut each one he did not ask for"
                          % ("a section" if len(extra) == 1 else "%d sections" % len(extra),
                             "; ".join(h for _, h in extra))))
    lists_of_three = 0
    for run in _bullet_runs(lines):
        first = run[0] + 1
        bold = sum(1 for i in run if _BOLD_START_RE.match(_BULLET_RE.match(lines[i].text).group("body")))
        if len(run) >= 3 and bold > 1:
            tells.append(Tell(first, "bold-lead-list", mode != "chat",
                              "a list of %d bullets where %d start with bold: write plain items" % (len(run), bold)))
        top = min(_indent(lines[i].text) for i in run)
        if sum(1 for i in run if _indent(lines[i].text) < top + 2) == 3:
            lists_of_three += 1
            tells.append(Tell(first, "list-of-three", False, "a list of exactly three items"))
    for s in sentences:
        n = _triads(s.text)
        if n:
            lists_of_three += n
            tells.extend(Tell(line_of(s.start), "list-of-three", False, "a list of exactly three items")
                         for _ in range(n))

    fragments = splices = 0
    for s in sentences:
        if _is_fragment(s):
            fragments += 1
            tells.append(Tell(line_of(s.start), "fragment", False,
                              "a sentence without a verb: write it as a full sentence or join it to the next"))
        n = _splices(s.text)
        if n:
            splices += n
            tells.extend(Tell(line_of(s.start), "comma-splice", False,
                              "two sentences joined by a comma: use a full stop or join them with and, so or but")
                         for _ in range(n))
    headings = verdicts = 0
    for i, ln in enumerate(lines):
        if ln.kind != "heading":
            continue
        headings += 1
        if _is_verdict(heading_text(ln.text)):
            verdicts += 1
            tells.append(Tell(i + 1, "verdict-heading", False,
                              "a heading that states a verdict: name the topic, the verdict goes in the text"))
    tells.extend(Tell(i + 1, "indirect-question", mode != "chat", _hint("indirect-question", where))
                 for i, where in _indirect_questions(lines))
    quota = _quota_without_iam(masked)
    if quota is not None:
        tells.append(Tell(line_of(quota), "quota-sender", mode != "chat",
                          "a quota increase request: say that the mail must be sent from an e-mail address that is "
                          "registered in the Identity and Access Management (IAM) of T Cloud Public (KB-ILQR)"))
    others = _find(masked, comp.others, "connector")
    tells.extend(Tell(line_of(h.start), "connector", False,
                      'a connector outside his set with "%s": use and, so, then, but, also or because' % h.label)
                 for h in others)
    his = len(_find(masked, comp.his, "his-connector"))

    counts = [s.words for s in sentences]
    words = sum(counts)
    targets = {key: value for key, value in rules.targets.items() if key in DEFAULT_TARGETS}
    rhythm = [s for s in sentences if _rhythm_sentence(s)]
    rcounts = [s.words for s in rhythm]
    median = float(statistics.median(rcounts)) if rcounts else 0.0
    mean = round(statistics.fmean(rcounts), 1) if rcounts else 0.0
    cv = round(_cv(rcounts), 2)
    p90 = _p90(rcounts)
    long_share = round(100.0 * sum(1 for n in rcounts if n > targets["long_sentence_words"]) / len(rcounts), 1) \
        if rcounts else 0.0
    triads = 0
    if mode != "chat":
        tells.extend(_rhythm_tells(rhythm, targets, median, mean, cv, long_share, line_of))
        for s in sentences:
            triads += _triads(s.text)
            if _hedge_stack(s.text):
                tells.append(Tell(line_of(s.start), "hedge-stack", False,
                                  "hedges stacked in one sentence: say it once, plainly"))
        if triads >= 2:
            tells.append(Tell(line_of(next(s.start for s in sentences if _triads(s.text))), "rule-of-three", False,
                              "%d lists of three written inline: keep one, write the others as they are" % triads))
        for a, b, bullet in _units(lines):
            if not bullet and _vague_claim(masked[a:b]):
                tells.append(Tell(line_of(a), "no-concrete", False,
                                  "a technical claim without a number, version, region or date: give the figure"))
        heads = [i for i, ln in enumerate(lines) if ln.kind == "heading"]
        if heads and heading_text(lines[heads[-1]].text).lower().strip(" .:") in SUMMARY_HEADINGS:
            tells.append(Tell(heads[-1] + 1, "closing-summary", True, _hint("closing-summary")))
    tokens = [w for s in sentences for w in _WORD_RE.findall(s.text)]
    long_words = sum(1 for w in tokens for part in _LETTERS_RE.findall(w) if len(part) > LONG_WORD_LETTERS)

    order = {c: i for i, c in enumerate(CLASSES)}
    tells.sort(key=lambda t: (t.line, order.get(t.cls, len(order))))
    metrics = {
        "mode": mode,
        "scope": scope,
        "sentences": len(counts),
        "words": words,
        "prose_sentences": len(rcounts),
        "median_sentence_words": median,
        "mean_sentence_words": mean,
        "sentence_cv": cv,
        "long_sentence_share": long_share,
        "p90_sentence_words": p90,
        "long_words": long_words,
        "lists_of_three": lists_of_three,
        "comma_before_and_or_per_1000": _per_1000(sum(1 for h in hits if h.cls == "comma-and-or"), words),
        "em_dash_per_1000": _per_1000(sum(1 for h in hits if h.cls == "em-dash"), words),
        "fragments": fragments,
        "fragment_share": round(100.0 * fragments / len(counts), 1) if counts else 0.0,
        "comma_splices": splices,
        "headings": headings,
        "verdict_headings": verdicts,
        "extra_sections": len(extra),
        "his_connectors_per_1000": _per_1000(his, words),
        "other_connectors_per_1000": _per_1000(len(others), words),
        "targets": dict(targets),
        "blocking": sum(1 for t in tells if t.blocking),
        "reported": sum(1 for t in tells if not t.blocking),
    }
    return tells, metrics


def _rhythm_tells(rhythm: list[_Sentence], t: dict, median: float, mean: float, cv: float, long_share: float,
                  line_of) -> list[Tell]:
    """The rhythm tells of modes mail and doc over the sentences of running prose (targets in rules/voice.txt)."""
    out: list[Tell] = []
    cap = int(t["max_sentence_words"])
    for s in rhythm:
        if s.words > cap:
            out.append(Tell(line_of(s.start), "long-sentence", True,
                            "a sentence of %d words, the cap is %d: split it" % (s.words, cap)))
    for s in _choppy_runs(rhythm, int(t["short_sentence_words"]), int(t["choppy_run"])):
        out.append(Tell(line_of(s.start), "choppy", True,
                        "%d or more sentences of %d words or fewer in a row: join two of them"
                        % (int(t["choppy_run"]), int(t["short_sentence_words"]))))
    paragraphs: dict[int, list[_Sentence]] = {}
    for s in rhythm:
        paragraphs.setdefault(s.unit, []).append(s)
    for group in paragraphs.values():
        if sum(1 for s in group if _is_order(s)) * 2 > len(group):
            continue        # steps for the reader
        if len(group) >= t["paragraph_min_sentences"] and max(s.words for s in group) < t["paragraph_long_words"]:
            out.append(Tell(line_of(group[0].start), "flat-paragraph", False,
                            "a paragraph of %d sentences and none of %d words or more: let one sentence carry "
                            "the reason or the detail" % (len(group), int(t["paragraph_long_words"]))))
    if len(rhythm) < t["rhythm_min_sentences"]:
        return out
    first = line_of(rhythm[0].start)
    lo_m, hi_m = t["median_sentence_words_min"], t["median_sentence_words_max"]
    lo_a, hi_a = t["mean_sentence_words_min"], t["mean_sentence_words_max"]
    if not (lo_m <= median <= hi_m and lo_a <= mean <= hi_a):
        out.append(Tell(first, "sentence-length", False,
                        "median %s and mean %s words per sentence, targets %s to %s and %s to %s"
                        % (_num(median), _num(mean), _num(lo_m), _num(hi_m), _num(lo_a), _num(hi_a))))
    if long_share > t["long_sentence_share_max"]:
        out.append(Tell(first, "sentence-length", False,
                        "%s%% of the sentences over %d words, at most %s%%"
                        % (_num(long_share), int(t["long_sentence_words"]), _num(t["long_sentence_share_max"]))))
    if cv < t["sentence_cv_min"]:
        out.append(Tell(first, "flat-rhythm", False,
                        "sentence lengths vary too little (variation %.2f, at least %.2f; calibrate on his sent "
                        "mails): mix short and longer sentences" % (cv, t["sentence_cv_min"])))
    return out


def name_as_text(name: str) -> str:
    """A file name as the words it reads as: the suffix dropped, - _ and . as spaces."""
    stem = name.strip()
    dot = stem.rfind(".")
    if dot > 0:
        stem = stem[:dot]
    return re.sub(r"[-_.\s]+", " ", stem).strip()


def check_name(name: str, mode: str = "doc", scope: str = "tcp") -> list[Tell]:
    """Tells of a file name, all on line 0."""
    _check_args(mode, scope)
    text = name_as_text(name).replace("\n", " ")
    hits = [h for _, h in _lined_hits(text, mode, scope, _compiled(load_rules()))]
    return [Tell(FILE_NAME_LINE, h.cls, True, "file name: %s" % _hint(h.cls, h.label)) for h in hits]


_BINARY_MAGIC = (b"%PDF", b"PK\x03\x04", b"PK\x05\x06", b"\xd0\xcf\x11\xe0", b"\x89PNG", b"\xff\xd8\xff",
                 b"GIF87a", b"GIF89a", b"\x1f\x8b")


def _decode(data: bytes) -> str | None:
    head = data[:8192]
    if head.startswith(_BINARY_MAGIC):
        return None
    if head.startswith((b"\xff\xfe", b"\xfe\xff")):
        try:
            return data.decode("utf-16")
        except UnicodeDecodeError:
            return None
    if b"\x00" in head:
        return None
    try:
        return data.decode("utf-8-sig")
    except UnicodeDecodeError:
        return None


def _extracted(path: Path) -> str | None:
    """The text of an office or pdf file through awb.extract, None when it cannot be read in full."""
    try:
        from awb import extract
    except ImportError:
        return None
    try:
        ex = extract.extract(path)
    except Exception:
        return None
    if getattr(ex, "state", "") != "ok" or not (getattr(ex, "text", "") or "").strip():
        return None
    return ex.text


def read_text(path: Path) -> str:
    """The text of a file: UTF-8 (or UTF-16 with a BOM) directly, an office or pdf file through awb.extract.
    Raises OSError from the read and WritingError when there is no text to check."""
    path = Path(path)
    data = path.read_bytes()
    if len(data) > MAX_FILE_BYTES:
        raise WritingError("the file is larger than the writing check reads (%d MB)" % (MAX_FILE_BYTES // 1_000_000))
    text = _decode(data)
    if text is None:
        text = _extracted(path)
    if text is None:
        raise WritingError("the file cannot be read as text")
    return text


def source_exempt(path: Path) -> bool:
    """True for a file where sources belong: one under a `reviews/` folder, or STATE.md."""
    path = Path(path)
    return path.name == "STATE.md" or "reviews" in path.parts[:-1]


def check_file(path: Path, mode: str = "doc", scope: str = "tcp",
               request: Path | None = None) -> tuple[list[Tell], dict]:
    """(tells, metrics) of a file, the tells of its name first (line 0). `request` is a file with the request
    the draft answers (see `check_text`)."""
    _check_args(mode, scope)
    path = Path(path)
    asked = read_text(Path(request)) if request is not None else None
    tells, metrics = check_text(read_text(path), mode, scope, request=asked)
    if source_exempt(path):
        kept = [t for t in tells if t.cls != "source-trace"]
        metrics["blocking"] -= sum(1 for t in tells if t.blocking and t.cls == "source-trace")
        metrics["reported"] -= sum(1 for t in tells if not t.blocking and t.cls == "source-trace")
        tells = kept
    named = [t for t in check_name(path.name, mode, scope)
             if not (t.cls == "source-trace" and source_exempt(path))]
    if named:
        metrics["blocking"] += sum(1 for t in named if t.blocking)
    return named + tells, metrics


# --------------------------------------------------------------------------- facts before voice (V-15)

KEEP_KINDS = ("number", "identifier", "negation", "code block")
KEEP_LINES_SHOWN = 12
"""Line numbers shown per side and kind in `awb write keep`."""

_NUMBER_WORDS = {w: str(i) for i, w in enumerate(
    "zero _ two three four five six seven eight nine ten eleven twelve thirteen fourteen fifteen sixteen seventeen "
    "eighteen nineteen twenty".split()) if w != "_"}
_NUMBER_WORDS.update({w: str(10 * i) for i, w in enumerate("thirty forty fifty sixty seventy eighty ninety".split(), 3)})
_NEGATIONS = frozenset("not no never none nothing nobody nowhere neither nor without cannot".split())
_NEGATED = frozenset("""
unavailable unsupported unable unencrypted unlimited unknown unused unchanged unreachable unnecessary unclear unsafe
unstable unmanaged unpaid unassigned unattached unlisted invalid incorrect impossible inactive incompatible
insufficient incomplete inconsistent nonexistent non-existent
""".split())
_NOT_IDENTIFIERS = frozenset("ok ps fyi asap cc bcc".split())
_KEEP_TOKEN_RE = re.compile(r"[^\W_](?:[\w./:+'’-]*[^\W_])?")
_KEEP_MARKER_RE = re.compile(r"^(?: {0,3}#{1,6}[ \t]+(?:\d+(?:\.\d+)*\.?[ \t]+)?|[ \t]*(?:[-*+]|\d{1,9}[.)])[ \t]+)")
_REGION_RE = re.compile(r"^[a-z]{2}-[a-z]{2}(?:-[a-z0-9]+)*$")
_PLAIN_NUMBER_RE = re.compile(r"^\d+(?:[.,]\d+)*$")
_DOTTED_ABBREV_RE = re.compile(r"^(?:[a-z]\.)+[a-z]$")
_CAMEL_RE = re.compile(r"[a-z][A-Z]|^[A-Z][a-z]+[A-Z]")


@dataclass
class Kept:
    """One kind of fact in the text before and after a voice pass. `before` and `after` count distinct numbers and
    identifiers, every negation and every code block. The lines are those of what differs: of a number, identifier
    or code block the other text lacks, of every negation when the two counts differ."""
    kind: str
    before: int
    after: int
    lines_before: list[int]
    lines_after: list[int]

    @property
    def same(self) -> bool:
        return self.before == self.after and not self.lines_before and not self.lines_after


def _fact_kind(token: str) -> tuple[str, str] | None:
    """(kind, value) of one token of prose, None for a plain word."""
    tok = re.sub(r"['’]s$", "", token)
    low = tok.lower().replace("’", "'")
    if low in _NEGATIONS or low.endswith("n't") or low in _NEGATED:
        return "negation", "not"
    if low in _NUMBER_WORDS:
        return "number", _NUMBER_WORDS[low]
    if _PLAIN_NUMBER_RE.match(tok):
        return "number", tok
    if not tok:
        return None
    if any(c.isdigit() for c in tok) and any(c.isalpha() for c in tok):
        return "identifier", tok
    if any(c in "./:+_" for c in tok[1:-1]):
        if _DOTTED_ABBREV_RE.match(low) or low in _ABBREVIATIONS:
            return None
        return "identifier", tok
    if "'" in low:
        return None
    if _REGION_RE.match(tok):
        return "identifier", tok
    letters = [c for c in tok if c.isalpha()]
    if len(letters) >= 2 and all(c.isupper() for c in letters) and low not in _NOT_IDENTIFIERS:
        return "identifier", tok
    if _CAMEL_RE.search(tok):
        return "identifier", tok
    return None


_ACROSS_NUM = (r"\d{1,3}(?:[  ]\d{3})+(?:[.,]\d+)?|\d{1,3}(?: \d{3})+[.,]\d+|\d+(?:[.,]\d+)*")
_ACROSS_NUM_RE = re.compile(
    r"(?<![\w.,/:+])(?<!\w-)(?P<num>%s)(?:(?P<sep>[  -]?)(?P<unit>[^\W\d_]+(?:/[^\W\d_]+)?\.?))?" % _ACROSS_NUM)
_ACROSS_ISO_RE = re.compile(r"(?<![\w.,/:+-])(\d{4})-(\d{2})-(\d{2})(?!\d|[.,-]\d)(?![^\W\d_])")
_ACROSS_DMY_RE = re.compile(r"(?<![\w.,/:+-])(\d{1,2})\.(\d{1,2})\.(\d{4}|\d{2})(?!\d|[.,]\d)(?![^\W\d_])")
_ACROSS_ORDINAL_RE = re.compile(
    r"(?<![\w.,/:+-])(\d{1,4})(?:(?:st|nd|rd|th)|-(?:й|я|е|го|му|м|х|ю|ми|ой|ый|ий|ая|ое|ые|ых|ом|ую))(?![\w-])")
"""An ordinal written with digits: 2nd and 2-й (German writes 2., which reads as 2 already)."""
_ACROSS_FACTOR_RE = re.compile(r"(?<![\w.,/:+-])(\d+(?:[.,]\d+)?)[x\u00d7](?![\w\u00d7]|[.,/:+-]\w)")
"""A factor: 3x, 1.5x. The other language writes the number and a word (в 3 раза, 3-fach)."""
_ACROSS_RATE_RE = re.compile(r"(?<![\w.,/:+-])(%s)/([^\W\d_]{1,8}\.?)(?![^\W\d_]|/)" % _ACROSS_NUM)
"""A number glued to its rate: 0.05/hour and 0,05/час."""
_ACROSS_PER_RE = re.compile(r"(?<![\w/])([^\W\d_]{1,6})/([^\W\d_]{1,8}\.?)(?![^\W\d_])")
_UNIT_ADJ = (r"(?:{ru})(?:ый|ий|ой|ого|ому|ым|им|ом|ем|ая|яя|ую|юю|ей|ое|ее|ые|ие|ых|их|ыми|ими)"
             r"|(?:{de})(?:e[rnms]?)?")
"""The adjective of a time unit after a number and a hyphen: a 12-month term, 12-месячный срок, 12-monatige
Laufzeit are one length of time."""
_UNIT_RULES = (
    ("month", r"months?|mo|monat(?:e|en|s)?|мес(?:яц(?:ами|ам|ах|ем|ев|а|ы|е|у)?)?|%s" % _UNIT_ADJ.format(
        ru="месячн", de="monatig")),
    ("week", r"weeks?|wo|woche|wochen|нед(?:ел(?:ями|ям|ях|ей|я|и|ь|ю|е))?|%s" % _UNIT_ADJ.format(
        ru="недельн", de="wöchig|woechig")),
    ("day", r"days?|tag(?:e|en|es)?|д(?:ень|нями|ням|нях|нём|нем|ня|ней|ню|ни|н)|%s" % _UNIT_ADJ.format(
        ru="дневн", de="tägig|taegig")),
    ("hour", r"hours?|hrs?|h|std|stunden?|час(?:ами|ам|ах|ом|а|ов|у|е)?|ч|%s" % _UNIT_ADJ.format(
        ru="часов", de="stündig|stuendig")),
    ("year", r"years?|yrs?|jahr(?:e|en|es)?|год(?:ами|ам|ах|ом|а|у|е)?|лет|%s" % _UNIT_ADJ.format(
        ru="летн|годичн", de="jährig|jaehrig")),
    ("gb", r"gb|гб"), ("tb", r"tb|тб"), ("mb", r"mb|мб"), ("gib", r"gib|гиб"), ("tib", r"tib|тиб"),
    ("mib", r"mib|миб"),
    ("vcpu", r"vcpus?"), ("mbit/s", r"mbit/s|mbps|мбит/с"), ("gbit/s", r"gbit/s|gbps|гбит/с"),
)
_CALENDAR_YEAR_RE = re.compile(r"(?:19|20|21)\d{2}")
"""A four-digit number from 1900 to 2199 before a year word is a calendar year, not a number of years."""
_UNIT_RES = tuple((name, re.compile(r"(?:%s)$" % pat)) for name, pat in _UNIT_RULES)
_PER_UNITS = frozenset(("month", "week", "day", "hour", "year"))


def _unit_of(word: str) -> str | None:
    """The one name of a unit word in English, German or Russian (12 months, 12 Monate, 12 месяцев), None for a
    word that is no unit of the list."""
    low = word.lower().rstrip(".")
    for name, rx in _UNIT_RES:
        if rx.match(low):
            return name
    return None


def _number_of(text: str) -> str:
    """One value of a number in any of the written forms: 1,340.15 and 1.340,15 and 1 340,15 are 1340.15, and
    2,5 and 2.5 are 2.5. One separator that stands before exactly three digits after one to three (not 0) is a
    thousands mark (1.000 and 1,000), a number with several points that are no thousands marks is a version and
    stays as written."""
    s = re.sub(r"[   ]", "", text)
    seps = [c for c in s if c in ".,"]
    if not seps:
        return s
    kinds = set(seps)
    if len(kinds) == 2:
        dec = seps[-1]
        thousands = next(iter(kinds - {dec}))
        if seps.count(dec) != 1 or s.rindex(dec) < s.rindex(thousands):
            return s
        return s.replace(thousands, "").replace(dec, ".")
    sep = seps[0]
    parts = s.split(sep)
    if len(seps) > 1:
        return "".join(parts) if all(len(p) == 3 for p in parts[1:]) and len(parts[0]) <= 3 else s
    if len(parts[1]) == 3 and 1 <= len(parts[0]) <= 3 and parts[0] != "0":
        return "".join(parts)
    return "%s.%s" % (parts[0], parts[1])


def _across_scan(line: str) -> tuple[list[tuple[str, str]], str]:
    """The dates, the numbers with their unit and the per-unit forms (EUR/month) of one line in the form the
    languages share, and the line with these blanked out. 2026-10-21, 21.10.2026 and 21.10.26 are one date (the
    day, month and year are read in the fixed order of each form), 12-month, 12 months and 12 Monate one length
    of time, EUR/month and EUR/Monat one rate, and a number is read by `_number_of`."""
    facts: list[tuple[str, str]] = []

    def blank(m, start=0, end=None):
        nonlocal line
        a, b = m.start(start), m.end(start) if end is None else end
        line = line[:a] + " " * (b - a) + line[b:]

    def date(y: str, mo: str, d: str) -> str | None:
        if len(y) == 2:
            y = "20" + y
        if 1 <= int(mo) <= 12 and 1 <= int(d) <= 31:
            return "%s-%02d-%02d" % (y, int(mo), int(d))
        return None

    for m in list(_ACROSS_ISO_RE.finditer(line)):
        got = date(m.group(1), m.group(2), m.group(3))
        if got:
            facts.append(("number", got))
            blank(m, 0)
    for m in list(_ACROSS_DMY_RE.finditer(line)):
        got = date(m.group(3), m.group(2), m.group(1))
        if got:
            facts.append(("number", got))
            blank(m, 0)
    for m in list(_ACROSS_ORDINAL_RE.finditer(line)):
        facts.append(("number", m.group(1)))
        blank(m, 0)
    for m in list(_ACROSS_FACTOR_RE.finditer(line)):
        facts.append(("number", _number_of(m.group(1))))
        blank(m, 0)
    for m in list(_ACROSS_RATE_RE.finditer(line)):
        if _unit_of(m.group(2)) in _PER_UNITS:
            facts.append(("number", _number_of(m.group(1))))
            facts.append(("identifier", "/" + _unit_of(m.group(2))))
            blank(m, 0)
    for m in list(_ACROSS_PER_RE.finditer(line)):
        unit = _unit_of(m.group(2))
        if unit in _PER_UNITS:
            facts.append(("identifier", "/" + unit))
            if m.group(1).isascii() or m.group(1).isupper():
                got = _fact_kind(m.group(1))
                if got and got[0] == "identifier":
                    facts.append(got)
            blank(m, 0)
    for m in list(_ACROSS_NUM_RE.finditer(line)):
        value = _number_of(m.group("num"))
        unit = _unit_of(m.group("unit")) if m.group("unit") else None
        if unit == "year" and _CALENDAR_YEAR_RE.fullmatch(m.group("num")):
            # "в 2028 году", "im Jahr 2028": a calendar year, which English writes without the word (in 2028);
            # the year word is no unit then (ask 2026-12-19-tcp-q4zj-3)
            unit = None
        end = m.end()
        if unit:
            facts.append(("number", "%s %s" % (value, unit)))
        else:
            end = m.end("num")
            if re.match(r"[^\W_]|[.,/:+][^\W_]", line[end:end + 2]):
                continue
            facts.append(("number", value))
        line = line[:m.start()] + " " * (end - m.start()) + line[end:]
    return facts, line


def _across(found: tuple[str, str] | None, token: str) -> list[tuple[str, str]]:
    """The facts of one token when the two texts are in different languages. An identifier needs a Latin letter or
    a digit (a Cyrillic abbreviation is a word of the translation). A hyphenated word gives the facts of its parts
    (g7v-Host holds g7v, CAD-Session-Hosts holds CAD, NVIDIA-Lizenz holds NVIDIA), a region such as eu-de stays
    whole."""
    if found is not None and (found[0] == "negation" or "-" not in token or _REGION_RE.match(token)):
        if found[0] == "identifier" and not re.search(r"[A-Za-z0-9]", found[1]):
            return []
        return [found]
    out: list[tuple[str, str]] = []
    if "-" in token:
        for part in token.split("-"):
            got = _fact_kind(part) if part else None
            if got is not None and got[0] != "negation":
                out.extend(_across(got, part))
    return out


_RU_ENDINGS = ("и", "ью")


def _ru_forms(base: str, value: int, extra: str = "") -> dict[str, int]:
    """A Russian number word ending in -ь with its genitive and instrumental (пять, пяти, пятью) and the extra
    forms given."""
    out = {base: value}
    if base.endswith("ь"):
        out.update({base[:-1] + e: value for e in _RU_ENDINGS})
    out.update({w: value for w in extra.split()})
    return out


_RU_WORDS: dict[str, int] = {}
for _base, _value, _extra in (
        ("ноль", 0, "нуль ноля нуля нолю нулю нолем нулем нулём"),
        ("два", 2, "две двух двум двумя"), ("три", 3, "трех трёх трем трём тремя"),
        ("четыре", 4, "четырех четырёх четырем четырём четырьмя"), ("пять", 5, ""), ("шесть", 6, ""),
        ("семь", 7, ""), ("восемь", 8, "восьми"), ("девять", 9, ""), ("десять", 10, ""),
        ("одиннадцать", 11, ""), ("двенадцать", 12, ""), ("тринадцать", 13, ""), ("четырнадцать", 14, ""),
        ("пятнадцать", 15, ""), ("шестнадцать", 16, ""), ("семнадцать", 17, ""), ("восемнадцать", 18, ""),
        ("девятнадцать", 19, ""), ("двадцать", 20, ""), ("тридцать", 30, ""), ("сорок", 40, "сорока"),
        ("пятьдесят", 50, "пятидесяти пятьюдесятью"), ("шестьдесят", 60, "шестидесяти шестьюдесятью"),
        ("семьдесят", 70, "семидесяти семьюдесятью"), ("восемьдесят", 80, "восьмидесяти восемьюдесятью"),
        ("девяносто", 90, "девяноста"), ("сто", 100, "ста"), ("двести", 200, "двухсот"),
        ("триста", 300, "трехсот трёхсот"), ("четыреста", 400, "четырехсот четырёхсот"), ("пятьсот", 500, "пятисот"),
        ("шестьсот", 600, "шестисот"), ("семьсот", 700, "семисот"), ("восемьсот", 800, "восьмисот"),
        ("девятьсот", 900, "девятисот"),
        ("тысяча", 1000, "тысячи тысяч тысячу тысячей тысячью тысяче тысячам тысячами тысячах")):
    _RU_WORDS.update(_ru_forms(_base, _value, _extra))
_RU_WORDS.pop("семью", None)            # also the accusative of семья (family): seven in the instrumental is rare
_RU_ONE = frozenset("один одна одно одни одного одной одному одним одном одну одною".split())
_DE_ONE = frozenset("ein eine einen einem einer eines".split())
"""Articles that may count something: a 1 of the other text in the same paragraph pairs with them, nothing more."""
_DE_U = {"ein": 1, "zwei": 2, "drei": 3, "vier": 4, "fünf": 5, "fuenf": 5, "sechs": 6, "sieben": 7, "acht": 8,
         "neun": 9}
_DE_X = {"zehn": 10, "elf": 11, "zwölf": 12, "zwoelf": 12, "dreizehn": 13, "vierzehn": 14, "fünfzehn": 15,
         "fuenfzehn": 15, "sechzehn": 16, "siebzehn": 17, "achtzehn": 18, "neunzehn": 19}
_DE_T = {"zwanzig": 20, "dreißig": 30, "dreissig": 30, "vierzig": 40, "fünfzig": 50, "fuenfzig": 50,
         "sechzig": 60, "siebzig": 70, "achtzig": 80, "neunzig": 90}
_DE_CASES = {"zweien": 2, "dreien": 3, "vieren": 4, "eins": 1, "null": 0}


def _alt(d) -> str:
    return "|".join(sorted(d, key=len, reverse=True))


_DE_NUMBER_RE = re.compile(
    r"(?:(?P<th>(?P<thn>{u})?tausend))?(?:(?P<hu>(?P<hun>{u})?hundert))?"
    r"(?:(?:(?P<uu>{u})und)?(?P<t>{t})|(?P<x>{x})|(?P<eins>eins)|(?P<u>{u}))?".format(
        u=_alt(_DE_U), t=_alt(_DE_T), x=_alt(_DE_X)))
_EN_BIG = {"hundred": 100, "thousand": 1000}


def _de_value(low: str) -> int | None:
    """The value of a German number word written as one word (null, drei, einundzwanzig, zweihundert,
    dreitausendfünfhundert), None for any other word."""
    if low in _DE_CASES:
        return _DE_CASES[low]
    m = _DE_NUMBER_RE.fullmatch(low)
    if not m or not low:
        return None
    total = 0
    if m.group("th"):
        total += 1000 * (_DE_U[m.group("thn")] if m.group("thn") else 1)
    if m.group("hu"):
        total += 100 * (_DE_U[m.group("hun")] if m.group("hun") else 1)
    if m.group("t"):
        total += _DE_T[m.group("t")] + (_DE_U[m.group("uu")] if m.group("uu") else 0)
    elif m.group("x"):
        total += _DE_X[m.group("x")]
    elif m.group("eins"):
        total += 1
    elif m.group("u"):
        if m.group("u") == "ein" and not (m.group("th") or m.group("hu")):
            return None
        total += _DE_U[m.group("u")]
    return total


def number_word(token: str) -> tuple[int, bool] | None:
    """(value, soft) of a number word of English, German or Russian, None for any other word. Zero to twenty, the
    tens, hundred and thousand count, in Russian with their case forms (двух, трём, пяти, тысячи), in German also
    as one compound word (einundzwanzig, zweihundert). Soft is a word that may count something or may be an article
    (one, ein, eine, einen, один, одна): it never asks for a 1, it only pairs with a 1 of the other text."""
    low = token.lower()
    if low == "one" or low in _DE_ONE or low in _RU_ONE:
        return 1, True
    if low in _NUMBER_WORDS:
        return int(_NUMBER_WORDS[low]), False
    if low in _EN_BIG:
        return _EN_BIG[low], False
    if low in _RU_WORDS:
        return _RU_WORDS[low], False
    if low.isascii() or any(c in low for c in "äöüß"):
        got = _de_value(low)
        if got is not None:
            return got, False
    return None


def _run_value(values: list[int]) -> int:
    """The value of number words that stand one after the other: двадцать три is 23, две тысячи пятьсот 2500,
    zwei hundert 200."""
    total = cur = 0
    for v in values:
        if v == 1000:
            total += (cur or 1) * 1000
            cur = 0
        elif v == 100 and 0 < cur < 10:
            cur *= 100
        else:
            cur += v
    return total + cur


_SOFT_ONES = frozenset({"one"}) | _DE_ONE | _RU_ONE
_WORD_RUN_RE = re.compile(r"[^\W\d_]+(?:[ \t]+[^\W\d_]+)*")
_PLAIN_WORD_RE = re.compile(r"[^\W\d_]+")


def spell_out(line: str) -> str:
    """The line with every number word, and every run of number words one after the other, written as digits
    (drei Tage gives 3 Tage, двадцать три узла 23 узла, zweihundert GB 200 GB), so that a unit after it is read as
    after a digit. A soft word alone (ein, eine, один, one) stays a word."""
    def run(m) -> str:
        words = list(_PLAIN_WORD_RE.finditer(m.group(0)))
        parts: list[str] = []
        pos = 0
        i = 0
        text = m.group(0)
        while i < len(words):
            got = number_word(words[i].group(0))
            if got is None:
                i += 1
                continue
            j = i
            values = []
            while j < len(words):
                g = number_word(words[j].group(0))
                if g is None:
                    break
                values.append(g)
                j += 1
            if not (len(values) == 1 and values[0][1]):
                parts.append(text[pos:words[i].start()])
                parts.append(str(_run_value([v for v, _ in values])))
                pos = words[j - 1].end()
            i = j
        parts.append(text[pos:])
        return "".join(parts)

    return _WORD_RUN_RE.sub(run, line)


def _fences(lines: list[str]) -> list[tuple[int, int]]:
    """(first, last) line indexes of every closed fenced code block."""
    out = []
    i = 0
    while i < len(lines):
        m = _FENCE_RE.match(lines[i])
        if m and not (m.group(1)[0] == "`" and "`" in m.group(2)):
            fence = m.group(1)
            close = re.compile(r"^ {0,3}%s{%d,}[ \t]*$" % (re.escape(fence[0]), len(fence)))
            end = next((k for k in range(i + 1, len(lines)) if close.match(lines[k])), None)
            if end is not None:
                out.append((i, end))
                i = end + 1
                continue
        i += 1
    return out


def _split_lines(text: str) -> list[str]:
    return text.replace("\r\n", "\n").replace("\r", "\n").split("\n")


def paragraphs(text: str) -> dict[int, int]:
    """The paragraph of every line (line number from 1 to paragraph number from 1): lines between blank lines are
    one paragraph, a fenced code block is one paragraph with its blank lines. Blank lines have none."""
    lines = _split_lines(text)
    inside = {}
    for a, b in _fences(lines):
        for k in range(a, b + 1):
            inside[k] = a
    out: dict[int, int] = {}
    n = 0
    prev_blank = True
    prev_fence = None
    for i, line in enumerate(lines):
        fence = inside.get(i)
        if fence is not None:
            if fence != prev_fence:
                n += 1
            out[i + 1] = n
            prev_fence, prev_blank = fence, False
            continue
        if not line.strip():
            prev_blank, prev_fence = True, None
            continue
        if prev_blank or prev_fence is not None:
            n += 1
        out[i + 1] = n
        prev_blank, prev_fence = False, None
    return out


def paragraph_counts(before: str, after: str) -> tuple[int, int]:
    """The number of paragraphs of both texts: `keep` across languages compares them one by one when the two are
    equal."""
    return max(paragraphs(before).values(), default=0), max(paragraphs(after).values(), default=0)


def facts_of(text: str, across: bool = False, words: bool = False) -> dict[str, list[tuple[str, int]]]:
    """(value, line) of every fact of a text by kind: numbers (digits, and the number words two to ninety as
    digits), identifiers (a token with digits and letters or with . / : + _ inside, a region such as eu-de, a word
    in capitals, a CamelCase word, an inline code span, a URL, a mail address), negations (not, no, never, n't,
    without, unavailable and the like, all as one value) and fenced code blocks. List and heading numbers are
    structure, not facts, and are left out. The word "one" is counted apart (see `keep`). With `words` (the source
    of a translation) the number words of German and Russian count too (`number_word`), number words one after the
    other as one value, and a soft word (ein, eine, один) is counted apart like "one"."""
    lines = _split_lines(text)
    out: dict[str, list[tuple[str, int]]] = {k: [] for k in KEEP_KINDS}
    out["one"] = []
    body = list(lines)
    for i, end in _fences(lines):
        block = "\n".join(x.rstrip() for x in lines[i + 1:end]).strip("\n")
        out["code block"].append((block, i + 1))
        for k in range(i, end + 1):
            body[k] = ""
    for n, line in enumerate(body, 1):
        chars = list(line)
        for a, b in _code_spans(line):
            out["identifier"].append((line[a:b].strip("`").strip(), n))
            chars[a:b] = " " * (b - a)
        rest = "".join(chars)
        for pattern in (_URL_RE, _MAIL_RE):
            for m in pattern.finditer(rest):
                out["identifier"].append((m.group(0).rstrip(_TRAILING), n))
            rest = pattern.sub(lambda m: " " * len(m.group(0)), rest)
        marker = _KEEP_MARKER_RE.match(rest)
        if marker:
            rest = " " * marker.end() + rest[marker.end():]
        if words:
            rest = spell_out(rest)
        if across:
            shared, rest = _across_scan(rest)
            for kind, value in shared:
                out[kind].append((value, n))
            rest = re.sub(r"(?<=\d),(?=\d)", ".", rest)
        for m in _KEEP_TOKEN_RE.finditer(rest):
            low = m.group(0).lower()
            if low == "one" or (words and low in _SOFT_ONES):
                out["one"].append(("1", n))
                continue
            found = _fact_kind(m.group(0))
            if across:
                for kind, value in _across(found, m.group(0)):
                    out[kind].append((value, n))
            elif found:
                out[found[0]].append((found[1], n))
    return out


def _lines_of(items: list[tuple[str, int]], values) -> list[int]:
    return sorted({line for value, line in items if value in values})


KEEP_ACROSS = ("number", "identifier", "code block")
"""What `keep` compares between two languages: negations are words of each language and are left to the reader."""


def _pair_groups(a: dict, b: dict, kind: str, pa: dict[int, int] | None, pb: dict[int, int] | None):
    """(key, items before, items after, values before, values after, only before, only after) of numbers or
    identifiers, per paragraph with `pb` (the key is the paragraph), else once for the whole text (key 0)."""
    def groups(items, par):
        out: dict[int, list[tuple[str, int]]] = {}
        for value, line in items:
            out.setdefault(par.get(line, 0) if par is not None else 0, []).append((value, line))
        return out

    ga, gb = groups(a[kind], pa if pb is not None else None), groups(b[kind], pb)
    oa, ob = groups(a["one"], pa if pb is not None else None), groups(b["one"], pb)
    for key in sorted(set(ga) | set(gb)):
        items_a, items_b = ga.get(key, []), gb.get(key, [])
        va, vb = {v for v, _ in items_a}, {v for v, _ in items_b}
        only_a, only_b = va - vb, vb - va
        if kind == "number":
            if "1" in only_a and ob.get(key):
                only_a.discard("1")
                va.discard("1")
            if "1" in only_b and oa.get(key):
                only_b.discard("1")
                vb.discard("1")
        yield key, items_a, items_b, va, vb, only_a, only_b


def _paired_sets(a: dict, b: dict, kind: str, pa: dict[int, int], pb: dict[int, int] | None):
    """(count before, count after, lines before, lines after) of numbers or identifiers. With `pb` the values are
    compared paragraph by paragraph (`pa` and `pb` give the paragraph of a line), else as one set per text."""
    n_a = n_b = 0
    lines_a: set[int] = set()
    lines_b: set[int] = set()
    for _, items_a, items_b, va, vb, only_a, only_b in _pair_groups(a, b, kind, pa, pb):
        n_a, n_b = n_a + len(va), n_b + len(vb)
        lines_a.update(_lines_of(items_a, only_a))
        lines_b.update(_lines_of(items_b, only_b))
    return n_a, n_b, sorted(lines_a), sorted(lines_b)


def _numbers_as_words(source, lines: list[str], spelled, pa: dict[int, int], pb: dict[int, int] | None
                      ) -> list[tuple[str, int]]:
    """The numbers the translation writes as words (zwei, четыре) where the source spells them as words too, in the
    same paragraph when the two are compared by paragraph: two tenants and zwei Tenants are the same fact (ask
    2026-12-14-tcp-bqxi-8). A digit of the source stays a digit: 3 steps are never drei Schritte."""
    have = {(pa.get(n, 0) if pb is not None else 0, v) for v, n in source
            if not re.search(r"(?<!\d)%s(?!\d)" % re.escape(v), lines[n - 1])}
    return [(v, n) for v, n in spelled if (pb.get(n, 0) if pb is not None else 0, v) in have]


def _plurals(text: str, other, par: dict[int, int], par_other: dict[int, int] | None) -> list[tuple[str, int]]:
    """The acronyms of `text` with a plural s (VPCs) whose singular the other text names in the same paragraph: five
    VPCs and 5 VPC are the same fact, and VMs may still become virtuelle Maschinen."""
    split = par_other is not None
    have = {(par_other.get(n, 0) if split else 0, v) for v, n in other}
    return [(m.group(1), n) for n, line in enumerate(_split_lines(prose(text)), 1)
            for m in re.finditer(r"\b([A-Z]{2,})s\b", line)
            if (par.get(n, 0) if split else 0, m.group(1)) in have]


_SPACED_THOUSANDS_RE = re.compile(r"(?<![\w.,/:+-])(?<!\d )\d{1,3}(?: \d{3})+(?! \d|\d|[.,/:+-]\d)")


def _join_thousands(text: str, other: str, par: dict[int, int], par_other: dict[int, int] | None) -> str:
    """`text` with the plain space of a thousands group made a no-break space where the other text holds the joined
    number in the same paragraph and not the groups: 1 000 next to 1,000 or 1.000 is 1000 and 20 120 next to
    20 and 120 stays two numbers."""
    if not _SPACED_THOUSANDS_RE.search(text):
        return text
    split = par_other is not None
    have = {(par_other.get(n, 0) if split else 0, v.split(" ")[0]) for v, n in facts_of(other, True, words=True)["number"]}
    lines = _split_lines(text)
    for i, line in enumerate(lines):
        key = par.get(i + 1, 0) if split else 0

        def join(m, key=key):
            groups = m.group(0).split(" ")
            if (key, "".join(groups)) in have and not all((key, g) in have for g in groups):
                return m.group(0).replace(" ", "\u00a0")
            return m.group(0)

        lines[i] = _SPACED_THOUSANDS_RE.sub(join, line)
    return "\n".join(lines)


def _keep_facts(before: str, after: str, across: bool):
    """(facts before, facts after, paragraphs before, paragraphs after) as `keep` compares them; the paragraphs
    after are None when the two texts are compared as one set each."""
    pa = pb = None
    if across:
        pa, pb = paragraphs(before), paragraphs(after)
        if max(pa.values(), default=0) != max(pb.values(), default=0):
            pb = None
        before, after = (_join_thousands(before, after, pa, pb),
                         _join_thousands(after, before, pb or {}, pa if pb is not None else None))
    a, b = facts_of(before, across, words=across), facts_of(after, across)
    if across:
        b["number"] = b["number"] + _numbers_as_words(a["number"], _split_lines(before),
                                                     facts_of(after, across, words=True)["number"], pa, pb)
        more_a = _plurals(before, b["identifier"], pa, pb)
        more_b = _plurals(after, a["identifier"], pb or {}, pa if pb is not None else None)
        a["identifier"], b["identifier"] = a["identifier"] + more_a, b["identifier"] + more_b
    return a, b, pa, pb


EXPLAIN_SHOWN = 20
"""Paragraphs or lines `explain` prints per run."""


def explain(before: str, after: str, across: bool = False) -> list[str]:
    """`--explain`: the two number lists behind a refusal on numbers, so that the one who wrote AFTER sees which
    value has no partner and need not guess the shape. Compared by paragraph: the numbers of the paragraph in both
    texts, in the order they are read. Compared over the whole file: the numbers of every line that holds a value
    the other text lacks. A value is printed as `keep` reads it (1.340,15 as 1340.15, 12 Monate as 12 month, a
    number word of the source as its digits). Numbers only: an identifier, a negation and a code block keep to
    kinds, counts and lines."""
    a, b, pa, pb = _keep_facts(before, after, across)
    out: list[str] = []
    shown = left = 0

    def listed(items) -> str:
        return " | ".join(dict.fromkeys(v for v, _ in sorted(items, key=lambda t: t[1]))) or "none"

    def lines_of(items) -> str:
        nums = sorted({n for _, n in items})
        return "line%s %s" % ("" if len(nums) == 1 else "s", _shown(nums)) if nums else "no line"

    for key, items_a, items_b, _, _, only_a, only_b in _pair_groups(a, b, "number", pa, pb):
        if not only_a and not only_b:
            continue
        if pb is not None:
            if shown >= EXPLAIN_SHOWN:
                left += 1
                continue
            shown += 1
            out.append("numbers of paragraph %d, BEFORE %s: %s" % (key, lines_of(items_a), listed(items_a)))
            out.append("numbers of paragraph %d, AFTER %s: %s" % (key, lines_of(items_b), listed(items_b)))
            for side, other, only in (("BEFORE", "AFTER", only_a), ("AFTER", "BEFORE", only_b)):
                if only:
                    out.append("  only in %s: %s" % (side, " | ".join(sorted(only))))
            continue
        for side, other, items, only in (("BEFORE", "AFTER", items_a, only_a), ("AFTER", "BEFORE", items_b, only_b)):
            for n in _lines_of(items, only):
                if shown >= EXPLAIN_SHOWN:
                    left += 1
                    continue
                shown += 1
                here = [(v, k) for v, k in items if k == n]
                out.append("numbers of %s line %d: %s" % (side, n, listed(here)))
                out.append("  not in %s: %s" % (other, " | ".join(sorted({v for v, _ in here if v in only}))))
    if left:
        out.append("and %d more" % left)
    return out


def keep(before: str, after: str, across: bool = False) -> list[Kept]:
    """V-15: the facts of the text before a voice pass against the text after it, one `Kept` per kind in the order
    of KEEP_KINDS. Numbers and identifiers are compared as sets of values (a repeat that the pass merged is not a
    change), negations by their count, code blocks by their content. The word "one" pairs with a 1 that the other
    text has and lacks there: "one node" and "1 node" are the same fact.

    Across languages (`across`, BEFORE is the source of a translation) the number words of the source count as
    their value (`number_word`: drei Schritte and 3 steps are one fact; the translation writes digits, so a number
    word there is no number), and when both texts have the same number of paragraphs the numbers and identifiers
    are compared paragraph by paragraph: a 1 that stands for an ein of another paragraph is a difference. With a
    different number of paragraphs they are compared as one set per text (`paragraph_counts` says which)."""
    a, b, pa, pb = _keep_facts(before, after, across)
    out: list[Kept] = []
    for kind in (KEEP_ACROSS if across else KEEP_KINDS):
        if kind == "negation":
            n_a, n_b = len(a[kind]), len(b[kind])
            differ = n_a != n_b
            out.append(Kept(kind, n_a, n_b, sorted({x for _, x in a[kind]}) if differ else [],
                            sorted({x for _, x in b[kind]}) if differ else []))
            continue
        if kind == "code block":
            ca, cb = Counter(v for v, _ in a[kind]), Counter(v for v, _ in b[kind])
            out.append(Kept(kind, sum(ca.values()), sum(cb.values()), _lines_of(a[kind], set(ca - cb)),
                            _lines_of(b[kind], set(cb - ca))))
            continue
        out.append(Kept(kind, *_paired_sets(a, b, kind, pa, pb)))
    return out


def keep_files(before: Path, after: Path) -> list[Kept]:
    """`keep` over two files, read like `check_file` reads them."""
    return keep(read_text(Path(before)), read_text(Path(after)))


def _shown(lines: list[int]) -> str:
    head = ", ".join(str(n) for n in lines[:KEEP_LINES_SHOWN])
    more = len(lines) - KEEP_LINES_SHOWN
    return head + (" and %d more" % more if more > 0 else "")


def keep_lines(results: list[Kept]) -> list[str]:
    """The report of `awb write keep`: kinds, counts and line numbers, never a value."""
    out = []
    for k in results:
        label = k.kind + "s"
        if k.same:
            out.append("%s  same, %d in both" % (label, k.before))
            continue
        parts = ["%d before, %d after" % (k.before, k.after)]
        if k.lines_before:
            parts.append("see BEFORE line%s %s" % ("" if len(k.lines_before) == 1 else "s", _shown(k.lines_before)))
        if k.lines_after:
            parts.append("see AFTER line%s %s" % ("" if len(k.lines_after) == 1 else "s", _shown(k.lines_after)))
        out.append("%s  differ: %s" % (label, "; ".join(parts)))
    return out


# --------------------------------------------------------------------------- the fix of the mechanical classes

FIXABLE = ("comma-and-or", "em-dash")
"""The classes `awb write check --fix` repairs by rule: nothing in them needs a choice of words."""
_FILL = "\x00"
_QUOTE_CLOSERS = {'"': '"', "\u201c": "\u201d", "\u201e": "\u201c\u201d", "\u00ab": "\u00bb", "\u2018": "\u2019"}
_BLOCKQUOTE_RE = re.compile(r"^ {0,3}>")
_SINGLE_QUOTED_RE = re.compile(r"(?<!\w)'(?:[^'\n]|(?<=\w)'(?=\w))+'(?!\w)")
"""A quote in straight single marks on one line; an apostrophe inside a word does not end it."""
_AND_OR_START_RE = re.compile(r"(?i)(?:and|or)(?!\w)")
_DASH_LEFT = ")*_\"\u201d\u201c\u00bb\u2019"
_DASH_RIGHT = "(*_\"\u201c\u201e\u00ab\u2018"


@dataclass
class Fix:
    """One place of a fixable class: its class, its line and whether the rule changed it. A place that stays is
    inside a quote, a heading or a table row, stands next to a number or the edge of a line or its change would
    not pass the proof."""
    cls: str
    line: int
    done: bool
    start: int = 0
    end: int = 0
    new: str = ""


def _quoted(masked: str) -> list[bool]:
    """True for every character of the prose that is quoted: between quotation marks (straight, curly, low and
    angle; an open quote ends with its paragraph at the latest; straight single marks on one line) and on a block
    quote line."""
    out = [False] * len(masked)
    closers = ""
    pos = 0
    for line in masked.split("\n"):
        end = pos + len(line)
        if not line.strip(" \t" + _FILL):
            closers = ""
        elif _BLOCKQUOTE_RE.match(line):
            out[pos:end] = [True] * (end - pos)
        else:
            for i in range(pos, end):
                c = masked[i]
                if closers:
                    out[i] = True
                    if c in closers:
                        closers = ""
                elif c in _QUOTE_CLOSERS and (c != "\u2018" or "\u2019" in masked[i:end]):
                    closers = _QUOTE_CLOSERS[c]
                    out[i] = True
        for m in _SINGLE_QUOTED_RE.finditer(line):
            out[pos + m.start():pos + m.end()] = [True] * (m.end() - m.start())
        pos = end + 1
    return out


def _fix_places(masked: str, plain: str | None = None) -> list[Fix]:
    """Every place of a fixable class in the prose (literals masked, the lines as long as in the text), with the
    edit of the rule where it applies. `plain` is the text itself: whether a blank stands before a comma is read
    there, since the mask shows a blank where inline code or a link ends."""
    plain = masked if plain is None else plain
    quoted = _quoted(masked)
    starts = _line_starts(masked)
    lines = masked.split("\n")
    out: list[Fix] = []
    for m in _COMMA_AND_OR_RE.finditer(masked):
        comma = m.start()
        word = m.start(m.lastgroup)
        fix = Fix("comma-and-or", bisect_right(starts, comma), False)
        out.append(fix)
        if any(quoted[comma:m.end()]) or _FILL in masked[comma:m.end()]:
            continue
        gap = masked[comma + 1:word]
        fix.done, fix.start = True, comma
        if not gap:
            fix.end, fix.new = comma + 1, "" if comma and plain[comma - 1] in " \t" else " "
        elif comma and plain[comma - 1] in " \t" and gap[0] in " \t":
            fix.end = comma + 2
        else:
            fix.end = comma + 1
    for m in _EM_DASH_RE.finditer(masked):
        at = m.start()
        n = bisect_right(starts, at)
        fix = Fix("em-dash", n, False)
        out.append(fix)
        line, col = lines[n - 1], at - starts[n - 1]
        left, right = line[:col].rstrip(" \t"), line[col + 1:].lstrip(" \t")
        if quoted[at] or not left or not right or _HEADING_RE.match(line) or _TABLE_RE.match(line):
            continue
        if not (left[-1].isalpha() or left[-1] in _DASH_LEFT) or not (right[0].isalpha() or right[0] in _DASH_RIGHT):
            continue
        fix.done = True
        fix.start, fix.end = starts[n - 1] + len(left), starts[n - 1] + len(line) - len(right)
        fix.new = " " if _AND_OR_START_RE.match(right) else ", "
    # two dashes of one line set words apart ("did not, and will not, pay" in dashes): when one of them stands
    # before "and" or "or" it would go without a comma and the other would close a clause that never opened, so
    # the pair stays for the writer
    by_line: dict[int, list[Fix]] = {}
    for f in out:
        if f.cls == "em-dash":
            by_line.setdefault(f.line, []).append(f)
    for pair in by_line.values():
        if len(pair) > 1 and any(f.done and f.new == " " for f in pair):
            for f in pair:
                f.done = False
    out.sort(key=lambda f: (f.start if f.done else starts[f.line - 1], f.line))
    last = -1
    for f in out:
        if f.done and f.start < last:
            f.done = False
        elif f.done:
            last = f.end
    return out


def _applied(text: str, fixes: list[Fix]) -> str:
    for f in sorted((f for f in fixes if f.done), key=lambda f: f.start, reverse=True):
        text = text[:f.start] + f.new + text[f.end:]
    return text


def fix_text(text: str, mode: str = "doc", scope: str = "tcp") -> tuple[str, list[Fix]]:
    """(the text with its mechanical tells repaired, every place of a fixable class). The rules:

        comma-and-or   the comma goes ("fast, cheap and simple" gives "fast, cheap and simple")
        em-dash        a dash between two words becomes a comma, before "and" or "or" a space

    Never touched: code blocks, inline code, URLs, mail addresses and link targets, a quote (between quotation
    marks or on a block quote line), a heading, a table row and a dash next to a digit or at the edge of a line.
    The proof is `keep`: every number, identifier, negation and code block of the result is that of the text, and
    no other blocking class gains a tell. When the whole set of edits fails the proof, each edit is tried alone
    and one that fails stays as it was (`done` False). Line breaks are kept as they are."""
    fixed, fixes = _fix_pass(text, mode, scope)
    first, done = fixes, [f for f in fixes if f.done]
    for _ in range(3):
        # an edit can uncover a place of the other rule (a dash, a comma, then "and": the comma goes, then the
        # dash stands before "and"): the rules run again on the result, so a second run of the command finds
        # nothing
        if not any(f.done for f in fixes) or fixed == text:
            break
        text = fixed
        fixed, fixes = _fix_pass(text, mode, scope)
        done += [f for f in fixes if f.done]
    if fixes is first:
        return fixed, fixes
    return fixed, sorted(done + [f for f in fixes if not f.done], key=lambda f: f.line)


def _fix_pass(text: str, mode: str, scope: str) -> tuple[str, list[Fix]]:
    """One pass of `fix_text` over the text."""
    _check_args(mode, scope)
    seps = re.findall(r"\r\n|\r|\n", text)
    plain = "\n".join(_split_lines(text))
    lines = plain.split("\n")
    masked = "\n".join(m if len(m) == len(o) else _FILL * len(o) for m, o in zip(prose(plain).split("\n"), lines))
    fixes = _fix_places(masked, plain)
    if not any(f.done for f in fixes):
        return text, fixes

    def others(t: str) -> Counter:
        return Counter(x.cls for x in check_text(t, mode, scope)[0] if x.blocking and x.cls not in FIXABLE)

    base = others(plain)

    def proven(candidate: str) -> bool:
        return (all(k.same for k in keep(plain, candidate)) and candidate.count("\n") == plain.count("\n")
                and not others(candidate) - base)

    result = _applied(plain, fixes)
    if not proven(result):
        good: list[Fix] = []
        for f in [f for f in fixes if f.done]:
            if proven(_applied(plain, good + [f])):
                good.append(f)
            else:
                f.done = False
        result = _applied(plain, good)
    out = result.split("\n")
    return "".join(x + sep for x, sep in zip(out, seps + [""])), fixes


def fix_lines(fixes: list[Fix]) -> list[str]:
    """The report of `--fix`: classes, counts and lines, never a value."""
    def part(cls: str, done: bool) -> list[int]:
        return sorted(f.line for f in fixes if f.cls == cls and f.done is done)

    def at(lines: list[int]) -> str:
        return "line%s %s" % ("" if len(set(lines)) == 1 else "s", _shown(sorted(set(lines))))

    out = []
    commas, dashes = part("comma-and-or", True), part("em-dash", True)
    if commas:
        out.append("fix: %s before and/or dropped, %s" % (_plural(len(commas), "comma"), at(commas)))
    if dashes:
        out.append("fix: %s written as a comma, %s: read %s, a full stop or parentheses may fit better"
                   % (_plural(len(dashes), "dash").replace("dashs", "dashes"), at(dashes),
                      "it" if len(dashes) == 1 else "them"))
    left = sorted(f.line for f in fixes if not f.done)
    if left:
        out.append("fix: %d left for you (a quote, a heading, a table row, a number next to it or a fact that would "
                   "change), %s" % (len(left), at(left)))
    if commas or dashes:
        out.append("fix: every number, identifier, negation and code block is kept")
    elif not left:
        out.append("fix: nothing to repair by rule")
    return out


def fixable_count(path: Path, mode: str = "doc", scope: str = "tcp") -> int:
    """How many places `--fix` would repair in the file; 0 for a file it does not write (a link, no UTF-8 text)."""
    path = Path(path)
    try:
        if path.is_symlink():
            return 0
        data = path.read_bytes()
        if len(data) > MAX_FILE_BYTES or b"\x00" in data or any(data.startswith(m) for m in _BINARY_MAGIC):
            return 0
        return sum(1 for f in fix_text(data.decode("utf-8"), mode, scope)[1] if f.done)
    except (OSError, ValueError, WritingError):
        return 0


def fix_file(path: Path, mode: str = "doc", scope: str = "tcp") -> list[Fix]:
    """`awb write check FILE --fix`: repair the file in place (`fix_text`) and return the places. Only a UTF-8 text
    file that is no link is written, with its mode kept; a file without a change is not written."""
    path = Path(path)
    if path.is_symlink():
        raise WritingError("--fix does not write through a link: name the file itself")
    data = path.read_bytes()
    if len(data) > MAX_FILE_BYTES:
        raise WritingError("the file is larger than the writing check reads (%d MB)" % (MAX_FILE_BYTES // 1_000_000))
    try:
        if any(data.startswith(magic) for magic in _BINARY_MAGIC) or b"\x00" in data:
            raise ValueError
        text = data.decode("utf-8")
    except ValueError:
        raise WritingError("--fix repairs a UTF-8 text file: fix the source of this one") from None
    fixed, fixes = fix_text(text, mode, scope)
    if fixed != text:
        if not os.access(path, os.W_OK):
            # the new file replaces the old one, which needs the folder alone: a file the user may not write
            # was rewritten without a word
            raise WritingError("--fix writes no file that is read-only for this user: nothing was changed (make it "
                               "writable or run the check without --fix)")
        mode_bits = path.stat().st_mode & 0o777
        try:
            fd, tmp = tempfile.mkstemp(prefix=".%s." % path.name, suffix=".tmp", dir=path.parent)
        except PermissionError:
            raise WritingError("--fix could not write the repaired file: its folder is read-only for this user; "
                               "nothing was changed (run the check without --fix)") from None
        try:
            os.fchmod(fd, mode_bits)
            with os.fdopen(fd, "wb") as fh:
                fh.write(fixed.encode("utf-8"))
            os.replace(tmp, path)
        except BaseException:
            try:
                os.unlink(tmp)
            except OSError:
                pass
            raise
    return fixes


# --------------------------------------------------------------------------- the language of a text

LANGUAGES = ("en", "de", "ru")
_CYRILLIC_RE = re.compile(r"[\u0400-\u04ff]")
_LATIN_RE = re.compile(r"[A-Za-z\u00c0-\u024f]")
_DE_WORDS = frozenset("der die das und ist nicht mit für ich sie wir ein eine einen dem den des auf auch wird "
                      "werden bei oder sind zu von im nach über wie kein keine".split())
_EN_WORDS = frozenset("the and is not with for you are this that of to in on it be by an or as at from have "
                      "has will can".split())


def language_of(text: str) -> str:
    """en, de or ru: ru when at least 30 % of the letters of the prose are Cyrillic, else de when German function
    words outnumber English ones, else en. Code blocks, inline code and URLs are not read."""
    body = prose(text or "")
    cyr = len(_CYRILLIC_RE.findall(body))
    lat = len(_LATIN_RE.findall(body))
    if cyr and cyr >= 0.3 * (cyr + lat):
        return "ru"
    words = [w.lower() for w in _WORD_RE.findall(body)]
    de = sum(1 for w in words if w in _DE_WORDS)
    en = sum(1 for w in words if w in _EN_WORDS)
    return "de" if de > en else "en"


# --------------------------------------------------------------------------- voice learning


def today() -> date:
    """The date of today. Tests replace it."""
    return date.today()


_FUNCTION_WORDS = frozenset("""
a an the and or but nor so yet to of in on at by for with from into onto over under about as than then that this
these those it its is are was were be been being am do does did done have has had having i me my we us our you your
he him his she her they them their there here what which who whom whose when where why how if not no yes all any
some each both either neither can could will would shall should may might must also too up down out off
""".split())


def _learn_words(text: str) -> list[str]:
    return [w.lower().replace("\u2019", "'") for w in _WORD_RE.findall(prose(text)) if _LETTERS_RE.search(w)]


@dataclass
class PairStats:
    words: int
    sentences: int
    median: float
    p90: int
    comma_and_or_per_1000: float


def _stats(text: str) -> PairStats:
    masked = prose(text)
    _, sentences = _structure(masked)
    counts = [s.words for s in sentences]
    words = sum(counts)
    commas = sum(1 for _ in _COMMA_AND_OR_RE.finditer(masked))
    return PairStats(words=words, sentences=len(counts),
                     median=float(statistics.median(counts)) if counts else 0.0, p90=_p90(counts),
                     comma_and_or_per_1000=_per_1000(commas, words))


@dataclass
class PairDiff:
    removed_words: list[str]
    added_words: list[str]
    removed_phrases: list[str]
    draft: PairStats
    sent: PairStats
    phrases_skipped: bool = False


def compare(draft: str, sent: str) -> PairDiff:
    """What changed from the draft to the sent text."""
    dw, sw = _learn_words(draft), _learn_words(sent)
    dset, sset = set(dw), set(sw)
    dcount, scount = Counter(dw), Counter(sw)
    removed = sorted((w for w in dcount if w not in sset), key=lambda w: (-dcount[w], w))
    added = sorted((w for w in scount if w not in dset), key=lambda w: (-scount[w], w))
    phrases: list[str] = []
    skipped = len(dw) > MAX_DIFF_WORDS or len(sw) > MAX_DIFF_WORDS
    if not skipped:
        sm = difflib.SequenceMatcher(None, dw, sw, autojunk=False)
        for tag, i1, i2, _, _ in sm.get_opcodes():
            if tag in ("delete", "replace") and 2 <= i2 - i1 <= 8:
                phrase = " ".join(dw[i1:i2])
                if phrase not in phrases:
                    phrases.append(phrase)
    return PairDiff(removed, added, phrases, _stats(draft), _stats(sent), skipped)


@dataclass
class Learned:
    pair: str                  # <date>-<n>
    pair_dir: Path
    report: Path
    removed_words: int
    added_words: int
    removed_phrases: int
    candidates: int


def _voice_root(p: config.Paths) -> Path:
    return p.shared / VOICE_DIR


def _mkdir(path: Path) -> None:
    """A folder of the voice store on the shared side: `config.make_dir` refuses a link in place of the folder or on
    the way to it, so a planted link is never chmodded or written through."""
    try:
        config.make_dir(path, 0o750, shared=True)
    except OSError as err:
        raise WritingError("the voice folder cannot be made (%s)" % type(err).__name__) from None


def _write(path: Path, text: str) -> None:
    """Write `text` atomically, mode 640."""
    fd, tmp = tempfile.mkstemp(prefix=".%s." % path.name, suffix=".tmp", dir=path.parent)
    try:
        os.fchmod(fd, 0o640)
        with os.fdopen(fd, "w", encoding="utf-8") as fh:
            fh.write(text)
        os.replace(tmp, path)
    except BaseException:
        try:
            os.unlink(tmp)
        except OSError:
            pass
        raise


def _read_voice_file(path: Path, what: str) -> str:
    try:                        # a link in place of the file is refused: a session plants links
        fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW)
        with os.fdopen(fd, "rb") as fh:
            data = fh.read()
    except OSError as err:
        raise WritingError("the %s cannot be read (%s)" % (what, type(err).__name__)) from None
    text = _decode(data)
    if text is None:
        raise WritingError("the %s is not a UTF-8 text file" % what)
    if len(text) > MAX_VOICE_CHARS:
        raise WritingError("the %s is longer than %d characters" % (what, MAX_VOICE_CHARS))
    if not text.strip():
        raise WritingError("the %s is empty" % what)
    return text


_PAIR_RE = re.compile(r"(?P<date>[0-9]{4}-[0-9]{2}-[0-9]{2})-(?P<n>[0-9]{1,6})")


def _pairs(root: Path) -> list[tuple[str, int, Path]]:
    """Every stored pair as (date, n, folder), oldest first."""
    folder = root / PAIRS_DIR
    try:
        names = os.listdir(folder)
    except OSError:
        return []
    out = []
    for name in names:
        m = _PAIR_RE.fullmatch(name)
        if m and (folder / name).is_dir():
            out.append((m.group("date"), int(m.group("n")), folder / name))
    return sorted(out, key=lambda t: (t[0], t[1]))


def _new_pair_dir(root: Path, day: str) -> tuple[str, Path]:
    folder = root / PAIRS_DIR
    _mkdir(folder)
    n = 1 + max((k for d, k, _ in _pairs(root) if d == day), default=0)
    while True:
        name = "%s-%d" % (day, n)
        try:
            os.mkdir(folder / name, 0o750)
        except FileExistsError:
            n += 1
            continue
        os.chmod(folder / name, 0o750)
        return name, folder / name


def _load_pair(folder: Path) -> tuple[str, str] | None:
    try:
        return ((folder / DRAFT_NAME).read_text(encoding="utf-8"),
                (folder / SENT_NAME).read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError):
        return None


def candidates(root: Path, rules: Rules) -> tuple[list[tuple[str, int]], list[tuple[str, int]]]:
    """Words and phrases removed in at least MIN_PAIRS stored pairs that no banned list has yet."""
    words: Counter = Counter()
    phrases: Counter = Counter()
    banned_words = set(rules.banned_words)
    banned_phrases = {" ".join(p.split()) for p in rules.banned_phrases}
    for _, _, folder in _pairs(root):
        pair = _load_pair(folder)
        if pair is None:
            continue
        diff = compare(*pair)
        words.update({w for w in diff.removed_words
                      if w not in banned_words and w not in _FUNCTION_WORDS
                      and sum(c.isalpha() for c in w) >= 3})
        phrases.update({p for p in diff.removed_phrases if len(p.split()) <= 4 and p not in banned_phrases
                        and not all(w in _FUNCTION_WORDS for w in p.split())})
    pick = lambda c: sorted(((k, n) for k, n in c.items() if n >= MIN_PAIRS), key=lambda kv: (-kv[1], kv[0]))
    return pick(words), pick(phrases)


def _bullets(items: list[str]) -> list[str]:
    if not items:
        return ["- none"]
    out = ["- %s" % i for i in items[:LIST_LIMIT]]
    if len(items) > LIST_LIMIT:
        out.append("- and %d more" % (len(items) - LIST_LIMIT))
    return out


def _change(a: float, b: float) -> str:
    d = round(b - a, 1)
    return ("+%s" % _num(d)) if d > 0 else _num(d)


def render_report(day: str, pairs: list[tuple[str, PairDiff]], words: list[tuple[str, int]],
                  phrases: list[tuple[str, int]]) -> str:
    lines = ["# Voice suggestions of %s" % day, "",
             "Pairs learned on this date: %d. This report changes no rule. When you agree with a candidate, add it "
             "to rules/%s or rules/%s yourself." % (len(pairs), WORDS_FILE, PHRASES_FILE), ""]
    for name, diff in pairs:
        d, s = diff.draft, diff.sent
        lines += ["## Pair %s" % name, "",
                  "- words per sentence, median: %s in the draft, %s as sent (change %s)"
                  % (_num(d.median), _num(s.median), _change(d.median, s.median)),
                  "- words per sentence, p90: %s in the draft, %s as sent (change %s)"
                  % (_num(d.p90), _num(s.p90), _change(d.p90, s.p90)),
                  "- sentences: %d in the draft, %d as sent" % (d.sentences, s.sentences),
                  "- commas before and/or per 1000 words: %s in the draft, %s as sent (change %s)"
                  % (_num(d.comma_and_or_per_1000), _num(s.comma_and_or_per_1000),
                     _change(d.comma_and_or_per_1000, s.comma_and_or_per_1000)),
                  "", "### Words removed (in the draft, not in the sent text)", ""]
        lines += _bullets(diff.removed_words)
        lines += ["", "### Phrases removed", ""]
        if diff.phrases_skipped:
            lines.append("- not compared: the texts are too long for the phrase diff")
        else:
            lines += _bullets(diff.removed_phrases)
        lines += ["", "### Words added", ""]
        lines += _bullets(diff.added_words)
        lines.append("")
    lines += ["## Candidates for the banned lists", "",
              "Removed in %d or more pairs and not banned yet." % MIN_PAIRS, "", "### Words", ""]
    lines += _bullets(["%s (%d pairs)" % kv for kv in words])
    lines += ["", "### Phrases", ""]
    lines += _bullets(["%s (%d pairs)" % kv for kv in phrases])
    return "\n".join(lines) + "\n"


def learn(draft: Path, sent: Path, p: config.Paths | None = None, day=None) -> Learned:
    """Store the pair and write the suggestions report of the day. No content check runs on the two files (B-089).
    Raises WritingError when a file cannot be read as UTF-8 text."""
    p = p or config.paths()
    run = day if isinstance(day, date) else (date.fromisoformat(day) if day else today())
    stamp = run.isoformat()
    texts = [(_read_voice_file(draft, "draft"), "draft"), (_read_voice_file(sent, "sent text"), "sent text")]
    rules = load_rules()
    root = _voice_root(p)
    _mkdir(root)
    name, folder = _new_pair_dir(root, stamp)
    try:
        _write(folder / DRAFT_NAME, texts[0][0])
        _write(folder / SENT_NAME, texts[1][0])
    except BaseException:
        for f in (folder / DRAFT_NAME, folder / SENT_NAME):
            try:
                f.unlink()
            except OSError:
                pass
        try:
            folder.rmdir()
        except OSError:
            pass
        raise
    this = compare(texts[0][0], texts[1][0])
    of_day = []
    for d, k, f in _pairs(root):
        if d != stamp:
            continue
        pair = (texts[0][0], texts[1][0]) if f == folder else _load_pair(f)
        if pair is not None:
            of_day.append(("%s-%d" % (d, k), this if f == folder else compare(*pair)))
    words, phrases = candidates(root, rules)
    text = render_report(stamp, of_day, words, phrases)
    report = root / ("suggestions-%s.md" % stamp)
    _write(report, text)
    return Learned(pair=name, pair_dir=folder, report=report, removed_words=len(this.removed_words),
                   added_words=len(this.added_words), removed_phrases=len(this.removed_phrases),
                   candidates=len(words) + len(phrases))


# --------------------------------------------------------------------------- command line


# --------------------------------------------------------------------------- his voice profile (2026-12-11)
# `awb voice profile [--from DIR]` measures his rhythm and his function words on the sent sides of the stored pairs
# and on a folder of his sent mails. `awb write check` then prints the Burrows Delta of a draft against it: the mean
# over the function words of |f - mean| / stdev, f per 1000 words, mean and stdev over his texts. Info lines only.

PROFILE_NAME = "profile.json"
PROFILE_CONNECTORS = ("and", "but", "so", "because", "also", "then")
PROFILE_WORDS = 100
PROFILE_MIN_TEXTS = 2
PROFILE_SUFFIXES = (".md", ".txt", ".eml", ".text")
PROFILE_MAX_FILES = 5000
LONG_PROFILE_WORDS = 22
SHORT_PROFILE_WORDS = 8


def _profile_parts(text: str) -> tuple[list[int], list[str]]:
    """The lengths of the prose sentences and the lower-cased words of a text."""
    masked = prose(text)
    _, sentences = _structure(masked)
    return [s.words for s in sentences if _rhythm_sentence(s)], _learn_words(text)


def _rate(words: list[str], word: str) -> float:
    return 1000.0 * words.count(word) / len(words) if words else 0.0


def build_profile(texts: list[str]) -> dict:
    """His profile from his own texts: sentence length mean, stdev, shares over 22 and under 8 words, his connector
    rates and mean and stdev per text of the PROFILE_WORDS most frequent function words (per 1000 words)."""
    parts = [_profile_parts(x) for x in texts]
    parts = [(c, w) for c, w in parts if w]
    if len(parts) < PROFILE_MIN_TEXTS:
        raise WritingError("a profile needs at least %d texts with words" % PROFILE_MIN_TEXTS)
    lengths = [n for c, _ in parts for n in c]
    pooled: Counter = Counter(w for _, ws in parts for w in ws)
    total = sum(pooled.values())
    function = sorted((w for w in pooled if w in _FUNCTION_WORDS), key=lambda w: (-pooled[w], w))[:PROFILE_WORDS]
    features = list(dict.fromkeys(function + list(PROFILE_CONNECTORS)))
    stats = {}
    for w in features:
        rates = [_rate(ws, w) for _, ws in parts]
        stats[w] = {"mean": round(statistics.fmean(rates), 3), "stdev": round(statistics.pstdev(rates), 3)}
    n = len(lengths)
    return {
        "version": 1,
        "texts": len(parts),
        "words": total,
        "sentences": n,
        "sentence_mean": round(statistics.fmean(lengths), 2) if lengths else 0.0,
        "sentence_stdev": round(statistics.pstdev(lengths), 2) if lengths else 0.0,
        "share_over_22": round(100.0 * sum(1 for x in lengths if x > LONG_PROFILE_WORDS) / n, 1) if n else 0.0,
        "share_under_8": round(100.0 * sum(1 for x in lengths if x < SHORT_PROFILE_WORDS) / n, 1) if n else 0.0,
        "connectors_per_1000": {c: round(1000.0 * pooled[c] / total, 1) for c in PROFILE_CONNECTORS},
        "function_words": stats,
    }


def burrows_delta(text: str, profile: dict) -> tuple[float, list[tuple[str, float]]] | None:
    """(Delta, the three features with the largest |z| as (word, z)) of a text against a profile, or None when the
    text has no words or the profile no feature with a spread."""
    _, words = _profile_parts(text)
    if not words:
        return None
    zs: list[tuple[str, float]] = []
    for w, st in (profile.get("function_words") or {}).items():
        try:
            mean, sd = float(st["mean"]), float(st["stdev"])
        except (KeyError, TypeError, ValueError):
            continue
        if sd > 0:
            zs.append((w, (_rate(words, w) - mean) / sd))
    if not zs:
        return None
    delta = sum(abs(z) for _, z in zs) / len(zs)
    top = sorted(zs, key=lambda wz: (-abs(wz[1]), wz[0]))[:3]
    return round(delta, 2), [(w, round(z, 1)) for w, z in top]


def _profile_texts(folder: Path) -> list[str]:
    """The text files of a folder of his sent mails (recursive, PROFILE_SUFFIXES, links not followed)."""
    out: list[str] = []
    files = sorted(f for f in Path(folder).rglob("*")
                   if f.suffix.lower() in PROFILE_SUFFIXES and f.is_file() and not f.is_symlink())
    for f in files[:PROFILE_MAX_FILES]:
        try:
            out.append(_read_voice_file(f, "mail"))
        except WritingError:
            continue
    return out


def make_profile(p: config.Paths | None = None, source: Path | None = None) -> tuple[Path, dict]:
    """Build and write `<shared>/voice/profile.json` from the sent sides of the stored pairs and the folder
    `source`. Holds numbers and function words only."""
    import json

    p = p or config.paths()
    root = _voice_root(p)
    texts = []
    for _, _, folder in _pairs(root):
        pair = _load_pair(folder)
        if pair is not None and pair[1].strip():
            texts.append(pair[1])
    if source is not None:
        if not Path(source).is_dir():
            raise WritingError("--from takes a folder of sent mails")
        texts += _profile_texts(Path(source))
    profile = build_profile(texts)
    _mkdir(root)
    out = root / PROFILE_NAME
    _write(out, json.dumps(profile, indent=1, sort_keys=True) + "\n")
    return out, profile


def load_profile(p: config.Paths | None = None) -> dict | None:
    """His profile, or None when there is none or it cannot be read."""
    import json

    try:
        p = p or config.paths()
        data = json.loads((_voice_root(p) / PROFILE_NAME).read_text(encoding="utf-8"))
    except Exception:       # no profile is no error: the lines are info only
        return None
    return data if isinstance(data, dict) else None


def profile_lines(text: str, profile: dict | None) -> list[str]:
    """The info lines of `awb write check` against his profile; empty without a profile."""
    if not profile:
        return []
    res = burrows_delta(text, profile)
    if res is None:
        return []
    delta, top = res
    lines = ["voice profile: delta %.2f against his profile of %d texts (Burrows, lower is closer, info only)"
             % (delta, int(profile.get("texts", 0)))]
    if top:
        lines.append("voice profile: most different: " + ", ".join(
            '"%s" %s (z %+.1f)' % (w, "more" if z > 0 else "less", z) for w, z in top))
    return lines


def _exit_code(exc: SystemExit) -> int:
    if exc.code is None:
        return EXIT_OK
    return exc.code if isinstance(exc.code, int) else EXIT_ERROR


def _plural(n: int, word: str) -> str:
    return "%d %s%s" % (n, word, "" if n == 1 else "s")


def _fail(prog: str, err: Exception) -> int:
    if isinstance(err, OSError):
        print("%s: %s" % (prog, oserr.line(err)), file=sys.stderr)
        return EXIT_ERROR
    print(str(err) if isinstance(err, Held) else "%s: %s" % (prog, err), file=sys.stderr)
    return EXIT_FINDINGS if isinstance(err, Refused) else EXIT_ERROR


def metric_lines(metrics: dict) -> list[str]:
    t = metrics.get("targets", {})

    def target(key: str) -> str:
        return " (target %s)" % _num(t[key]) if key in t else ""

    def span(key: str) -> str:
        lo, hi = key + "_min", key + "_max"
        return " (target %s to %s)" % (_num(t[lo]), _num(t[hi])) if lo in t and hi in t else ""

    return [
        "sentences  %d (%d of running prose)" % (metrics["sentences"], metrics.get("prose_sentences", 0)),
        "words  %d" % metrics["words"],
        "median words per sentence  %s%s" % (_num(metrics["median_sentence_words"]), span("median_sentence_words")),
        "mean words per sentence  %s%s" % (_num(metrics.get("mean_sentence_words", 0)), span("mean_sentence_words")),
        "variation of sentence length  %.2f%s" % (metrics.get("sentence_cv", 0.0),
                                                  " (at least %.2f)" % t["sentence_cv_min"]
                                                  if "sentence_cv_min" in t else ""),
        "sentences over %s words  %s%%%s" % (_num(t.get("long_sentence_words", 22)),
                                            _num(metrics.get("long_sentence_share", 0)),
                                            " (at most %s%%)" % _num(t["long_sentence_share_max"])
                                            if "long_sentence_share_max" in t else ""),
        "p90 words per sentence  %s" % _num(metrics["p90_sentence_words"]),
        "words longer than nine letters  %d" % metrics["long_words"],
        "lists of exactly three  %d" % metrics["lists_of_three"],
        "commas before and/or per 1000 words  %s%s" % (_num(metrics["comma_before_and_or_per_1000"]),
                                                       target("comma_before_and_or_per_1000")),
        "dashes per 1000 words  %s%s" % (_num(metrics["em_dash_per_1000"]), target("em_dash_per_1000")),
        "fragments  %d (%s%% of sentences)" % (metrics["fragments"], _num(metrics["fragment_share"])),
        "comma splices  %d" % metrics["comma_splices"],
        "headings written as verdicts  %d of %d" % (metrics["verdict_headings"], metrics["headings"]),
        "sections not asked for  %d" % metrics.get("extra_sections", 0),
        "his connectors per 1000 words  %s" % _num(metrics["his_connectors_per_1000"]),
        "other connectors per 1000 words  %s%s" % (_num(metrics["other_connectors_per_1000"]),
                                                   target("other_connectors_per_1000")),
    ]


def _main_write(argv: list[str]) -> int:
    from awb.cli import SafeParser

    prog = "awb write"
    if argv and argv[0] == "translate":
        from awb import translate

        return translate.main(argv[1:])
    if argv and argv[0] == "out":
        from awb import writeout

        return writeout.main(argv[1:])
    ap = SafeParser(prog=prog, description="Check a text against the house style. Prints class, line and hint.")
    sub = ap.add_subparsers(dest="command", parser_class=SafeParser)
    s = sub.add_parser("check", help="check one file")
    s.add_argument("file", type=Path)
    s.add_argument("--mode", choices=MODES, default="doc")
    s.add_argument("--scope", choices=SCOPES, default="tcp")
    s.add_argument("--request", type=Path, default=None,
                   help="a file with the request: a section it did not ask for is reported")
    s.add_argument("--fix", action="store_true",
                   help="first repair the mechanical classes in the file (a comma before and/or, a dash between two "
                        "words), every number, identifier, negation, quote and code block kept; then check it")
    sub.add_parser("out", help="the last step of a text that leaves: check, Russian copy, both files in one folder")
    sub.add_parser("translate", help="the German, English or Russian version of an accepted draft, facts kept")
    k = sub.add_parser("keep", help="the facts of a text before and after the voice pass must be the same")
    k.add_argument("before", type=Path)
    k.add_argument("after", type=Path)
    k.add_argument("--explain", action="store_true",
                   help="on a difference in numbers: both number lists of each place, as the comparison reads them")
    try:
        args = ap.parse_args(argv)
    except SystemExit as exc:
        return _exit_code(exc)
    if args.command == "keep":
        return _main_keep(prog, args.before, args.after, args.explain)
    if args.command != "check":
        ap.print_usage(sys.stderr)
        return EXIT_ERROR
    try:
        fixes = fix_file(args.file, args.mode, args.scope) if args.fix else None
        tells, metrics = check_file(args.file, args.mode, args.scope, request=args.request)
    except (WritingError, OSError) as err:
        return _fail(prog, err)
    for line in fix_lines(fixes) if fixes is not None else ():
        print(line)
    tells = tells + file_trace_tells(args.file)
    for t in tells:
        print("%s  %d  %s%s" % (t.cls, t.line, t.hint, "" if t.blocking else " (not blocking)"))
    print("metrics:")
    for line in metric_lines(metrics):
        print("  " + line)
    profile = load_profile()
    if profile:
        try:
            for line in profile_lines(read_text(args.file), profile):
                print(line)
        except (WritingError, OSError):
            pass
    blocking = sum(1 for t in tells if t.blocking)
    if fixes is None and any(t.blocking and t.cls in FIXABLE for t in tells):
        n = fixable_count(args.file, args.mode, args.scope)
        if n:
            print("fix: %d of the blocking tells %s mechanical (a comma before and/or, a dash between two words): run "
                  "the same command with --fix" % (n, "is" if n == 1 else "are"))
    print("result: %d blocking, %d reported" % (blocking, len(tells) - blocking))
    return EXIT_FINDINGS if blocking else EXIT_OK


def file_trace_tells(path: Path) -> list[Tell]:
    """The technical traces of a DOCX, PPTX, XLSX or PDF (awb/doctrace.py, B-137) as tells of class `file-trace` on
    line 0: a tool or model named in a property and a font or property of class name block, the rest is reported.
    A blocking tell names the fix command. Empty for any other file."""
    from awb import doctrace

    path = Path(path)
    if path.suffix.lower().lstrip(".") not in doctrace.KINDS:
        return []
    try:
        rep = doctrace.report(path)
    except (doctrace.DocTraceError, OSError) as err:
        return [Tell(0, "file-trace", False, "the file traces were not checked: %s" % err)]
    return [Tell(0, "file-trace", f.blocking, "%s in %s: %s%s" % (f.cls, f.place, f.hint, (
        ", fix: %s" % doctrace.fix_command(path) if f.fixable and path.suffix.lower() != ".pdf" else "")
        if f.blocking else "")) for f in rep.findings]


def _main_keep(prog: str, before: Path, after: Path, explained: bool = False) -> int:
    try:
        results = keep_files(before, after)
        more = explain(read_text(Path(before)), read_text(Path(after))) if explained else []
    except (WritingError, OSError) as err:
        return _fail(prog, err)
    for line in keep_lines(results) + more:
        print(line)
    differ = [k for k in results if not k.same]
    if differ:
        print("result: %s changed by the voice pass, put the facts of BEFORE back into AFTER"
              % _plural(len(differ), "kind"))
        return EXIT_FINDINGS
    print("result: every number, identifier, negation and code block is kept")
    return EXIT_OK


HOLD_WORK_USER = "held: awb voice learn DRAFT - is for the owner, a session learns from two files"
HOLD_SESSION = "held: awb voice learn DRAFT - takes the sent text in your own terminal, not in a session"
HOLD_TERMINAL = "held: awb voice learn DRAFT - reads the sent text from a pipe, nothing is piped in"
STDIN_ARG = "-"


def learn_owner(draft: Path, project: str | None = None, p: config.Paths | None = None, stdin=None,
                day=None) -> Learned:
    """`awb voice learn DRAFT -`: the sent text on standard input, wiped by `intake.run_text` for the customer of
    the project, is the sent text of `learn`. The original is never written. The paste is customer material, so
    the entry check stays: Refused for a secret or a text the final check withholds, WritingError for the
    rest."""
    import importlib

    from awb import codes, intake, projects, vault
    # by name: only this owner command uses them and no unit runs it (awb/deploy.py DYNAMIC)
    importcmd = importlib.import_module("awb.importcmd")
    pastein = importlib.import_module("awb.pastein")
    stdin = stdin if stdin is not None else sys.stdin
    if config.is_work_user():
        raise Held(HOLD_WORK_USER)
    if vault.in_assistant_session():
        raise Held(HOLD_SESSION)
    if getattr(stdin, "isatty", lambda: False)():
        raise Held(HOLD_TERMINAL)
    p = p or config.paths()
    where = Path(draft).expanduser().resolve()
    rows = projects.load(p)
    if project is None:
        for pr in rows:
            try:
                where.relative_to(Path(pr.path).resolve())
            except ValueError:
                continue
            project = pr.code
            break
        if project is None:
            raise WritingError("the draft lies in no project folder: name the project with --project")
    if not codes.is_project_code(project):
        raise WritingError("a project code reads tcp-xxxx")
    pr = next((r for r in rows if r.code == project), None)
    if pr is None or pr.state not in projects.LIVE_STATES:
        raise WritingError("%s is not an active project" % project)
    folder = Path(pr.path)       # a draft that lies in the project folder by its own path has no link on the way
    try:
        rel = Path(os.path.abspath(Path(draft).expanduser())).relative_to(os.path.abspath(folder))
    except ValueError:
        rel = None
    if rel is not None and where != folder.resolve() / rel:
        raise WritingError("the draft is reached through a link inside the folder of %s" % project)
    own = pr.customer if pr.customer != projects.NO_CUSTOMER else None
    if own and importcmd._active_forms(p, own) == 0:
        raise WritingError("%s has no form in the register: run awb import %s once, it asks for the written forms"
                           % (own, project))
    cust = own or project
    # the draft is read by `learn`; read it here too so that a bad draft stops before the intake runs
    _read_voice_file(draft, "draft")
    try:
        text = pastein.read_text(importcmd.read_stdin(stdin))
    except pastein.PasteRefused as err:
        raise WritingError(str(err).replace("paste", "sent text")) from None

    def screen(raw: str):
        found = pastein.secret_findings(raw)
        if found:
            raise Refused(pastein.secret_message(found).replace("the paste", "the sent text")
                          .replace("paste again", "run again"))
        return None

    def shape(engine, _):
        return pastein._shape(engine, text, None, None)

    def held(found: str) -> Refused:
        return Refused("the final check withheld the sent text (%s left in it): nothing was written" % found)

    tmp = Path(tempfile.mkdtemp(prefix="awb-voice-"))
    try:
        def write(_outdir: Path, body: str) -> Path:
            out = tmp / "sent.md"
            _write(out, body)
            return out

        try:
            intake.run_text(text, cust, p, shape, write, label="sent text (voice)", kind="voice-sent",
                            screen=screen, held=held)
        except intake.IntakeError as err:
            raise WritingError(str(err)) from None
        return learn(draft, tmp / "sent.md", p, day)
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


def _main_voice(argv: list[str]) -> int:
    from awb.cli import SafeParser

    prog = "awb voice"
    ap = SafeParser(prog=prog, description="Learn from a draft and the version that was sent, build his voice profile.")
    sub = ap.add_subparsers(dest="command", parser_class=SafeParser)
    s = sub.add_parser("learn", help="store a pair and write the suggestions report")
    s.add_argument("draft", type=Path)
    s.add_argument("sent", type=Path, help="the sent text as a file, or - for the owner: the text on standard input")
    s.add_argument("--project", default=None, help="with SENT as -: the project (default: the folder DRAFT lies in)")
    pr = sub.add_parser("profile", help="build his voice profile from the sent texts of the pairs (and --from DIR)")
    pr.add_argument("--from", dest="source", type=Path, default=None,
                    help="a folder of his sent mails (.md, .txt, .eml)")
    try:
        args = ap.parse_args(argv)
    except SystemExit as exc:
        return _exit_code(exc)
    if args.command == "profile":
        try:
            _, prof = make_profile(source=args.source)
        except (WritingError, OSError) as err:
            return _fail(prog, err)
        print("voice: profile of %d texts, %d sentences, %d words written to %s/%s"
              % (prof["texts"], prof["sentences"], prof["words"], VOICE_DIR, PROFILE_NAME))
        print("voice: sentence length mean %s, stdev %s, %s%% over 22 words, %s%% under 8"
              % (prof["sentence_mean"], prof["sentence_stdev"], prof["share_over_22"], prof["share_under_8"]))
        print("voice: connectors per 1000 words " + ", ".join(
            "%s %s" % (c, prof["connectors_per_1000"][c]) for c in PROFILE_CONNECTORS))
        return EXIT_OK
    if args.command != "learn":
        ap.print_usage(sys.stderr)
        return EXIT_ERROR
    if args.project and str(args.sent) != STDIN_ARG:
        print("%s: --project goes with SENT as -" % prog, file=sys.stderr)
        return EXIT_ERROR
    try:
        if str(args.sent) == STDIN_ARG:
            res = learn_owner(args.draft, args.project)
        else:
            res = learn(args.draft, args.sent)
    except (WritingError, OSError) as err:
        return _fail(prog, err)
    print("voice: pair %s stored under %s/%s" % (res.pair, VOICE_DIR, PAIRS_DIR))
    print("voice: removed %s and %s, added %s, %s for the banned lists"
          % (_plural(res.removed_words, "word"), _plural(res.removed_phrases, "phrase"),
             _plural(res.added_words, "word"), _plural(res.candidates, "candidate")))
    print("voice: report %s/%s" % (VOICE_DIR, res.report.name))
    return EXIT_OK


def main(argv: list[str] | None = None) -> int:
    """`awb write check ...` (argv without "write") and `awb voice learn|profile ...` when argv[0] is "voice"."""
    argv = list(sys.argv[1:] if argv is None else argv)
    if argv and argv[0] == "voice":
        return _main_voice(argv[1:])
    return _main_write(argv)


if __name__ == "__main__":
    sys.exit(main())
