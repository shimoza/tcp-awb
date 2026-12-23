"""The candidate rules of the intake and the forms they teach (wipe mode, T4 of 2026-10-08).

The intake replaces every registered form by its code (the matcher) and every piece of structured data by its
token (the patterns; at the entry not an address, a host name or a web address, DMZ 1). The rules here find what
neither knows: strings shaped like the name of a person, a company or a place. In wipe mode every string they recognise becomes a neutral token of its class, without a stop:

    person    [person 1]   a title, a salutation, a sign-off, a mail header, a speaker label, a person label or
                           column, a by-line, an initial, "Last, First", a login, a first name of the list, a first
                           name as a piece of a host name, a name in lower case (a first name or a common surname
                           that is no word, a first name with its surname, a word after a title, a name glued to
                           a machine word: henrik qwendt, herr qwendt, svenjapc), a first name of the list
                           next to a word of a spoken sentence, a word no list knows in a sentence about a
                           person (mein Kollege X, mit X telefoniert, X's script), a mail address said in
                           words, @first.last, a speaker who says his name (ich bin X Y, my name is X Y), the rest
                           of a name a speech to text cut off after a comma (mit [person 4], Xxxxxx, dass), a
                           surname after its cue (my last name is X, Nachname X) with the token of the person of
                           its sentence, an ordinary word in three places of address and nowhere else (thanks, X;
                           X, can you), the words after Herr or Frau up to the clause end (Frau x y; B-143), the
                           speaker a tool wraps ([X] text, <x> text, (x, 00:09) text, X - text, Speaker 2 (X):) and
                           the speaker field of a JSON export, a word of three or four letters no list knows where
                           only a person stands in a recording (das hat der x gesagt; fix 6 of 2026-12-18) ...
    owner     [owner]      every mention of the owner of the host (`owner_name` of the host file, AWB_OWNER_NAME on a
                           laptop): his full name, his surname, his first name while no other person of the text
                           carries it, in their case forms and letter cases; one token, never a number (B-142)
    company   [company 1]  a legal form, a company label or column, "Firma X", a Russian legal form, the domain of a
                           mail address whose local part names a person, a company in lower case (a word no list
                           knows before a company word, after firma, any word but an article or an adjective before
                           a legal form: drovnik telecom, lantern gmbh), one or two words no list knows
                           before IT, one to three words after arbeitet bei, works at or I am with, the domain
                           label of an internal host name (srv01.X.local) and the domain of a Windows account
    place     [place 1]    a street and number, a postcode and town, a place label or column, the place of a
                           site (das Rechenzentrum in X), the name of a hotel
    unknown   [name 1]     a run of capitalised words that no list knows, an identifier, a lone word in a heading,
                           the account of a code-host address, in a talk a word no list knows (in a recording
                           without capitals also with a possessive or a hyphen, in a talk with capitals in lower
                           case after an article or a preposition, a Latin word with a Russian ending)

A technical word is never a candidate of any class (`_technical_word`): an acronym of up to four capitals or its
plural (VMs, IPs, ECSs), a hyphen compound in lower case (pre-shared-key), a word of the section intake-seed of
rules/allowed-terms.txt and a product word of the rules files with an English or German ending (EIPs, EIP's,
Gateways: `_product_inflection`). Such a product form is never learned and is cut off the ends of a name value
(`_trim_product_words`); Max or Min before a product word, a number or a quantity noun is a maximum, no person
(`_quantity_abbreviation`, dev ask 2026-12-09-tcp-x7k2-1).

The numbers count per class within one import run and restart with the next one: they tell two persons of one mail
chain apart and link nothing across imports. One person keeps one number in every letter case, with or without a
German genitive s and as a speaker label; two persons who only share a first name get two (`same_person`, B-143). `collect` gives the spans of a text with their class and the rule that
found them (`WipeSpan`); `WipeState` holds what one run learned: the forms of every wiped person and company, matched
over every output of the run (whole words only: a letter, a digit or a hyphen next to a form makes it part of a word;
with German and Russian endings; never a word of the dictionary lists or a product or vendor name; a known word
that is a name here, such as Max or Klein, only capitalised and only where it stands as a name, B-117), the tokens
issued and the product-label words of the run. In a German text the run of capitalised words needs a first name of
rules/first-names.txt in it (B-090).

The lists that keep a text readable are rules files: the public corpus (rules/known-words.txt and
rules/known-phrases.txt, written by `awb words update`), rules/known-words-de.txt, rules/known-words-ru.txt,
rules/first-names.txt, rules/common-words.txt (plain English words: no candidate on its own), rules/name-words.txt
(plain English words that are also names: words in lower case), rules/tech-terms.txt (vendor and technical terms), rules/source-platforms.txt, rules/standards.txt, the section german-function of
rules/sentence-openers.txt and the section intake-seed of rules/allowed-terms.txt. A list of first names that is
missing or holds no entry stops the package at its import with `RulesMissing` (the file name, no value): a missing
list of known words only wipes more (fewer exemptions, never more) and reads as empty, as does the long German list
of the host (awb/dewords.py), but a missing list that finds names finds nothing and says nothing.

A German compound noun is no name where a rule reads a name from its place or its capitals alone (`_noun_compound`,
`_noun_value`, `_NOUN_RULES`; wipe-learn 2026-11-28): Lieferantenportal under Name:, ## Mengenübersicht,
Lagerleitstand, Schichtführung around a comma. Its parts are words of rules/known-words-de.txt and of its section
compound-parts (parts that are no safe word alone: Zoll, Platz, leit), its last part is no part of a surname or a
place name (Kundenberg, Lagerhausen) and a place-name opener (Nord, Ober, Neu) never opens it. A title, a
salutation, a sign-off, a mail header, a legal form, an initial, a login and a host name are not judged by it. Every
candidate a check keeps as written is remembered with its reason and without its value (`WipeState.spared`).

The rules of the first release (the legal form, the company label, the mail local part, First von Last, the run, Last
First, the title, the initial, the spaced heading) live here too; `unknown_candidates` with `rules` runs them alone,
the way the goal check of `awb spawn` does. The reference for every rule of wipe mode is the prototype of the red team
of 2026-10-07 (presentations/names/proto/wipe_proto.py, not shipped); presentations/names/REDTEAM.md names the case
behind each one. Nothing in this package prints, logs or raises with a value.

The rules live in five families, one module each (F1 step 8): `basic` (the rules of the first release), `lexicon`
(the word lists), `proposed` (the rules of proposed mode and the rule sets), `learned` (the learned forms) and
`runstate` (the vocabulary, one run and the interface of the intake). They load in that order: a family imports the
names of the ones above it at its top and the names of the ones below it, which import it, at its end. This module
holds what they all read (`_list`, `_fold`, `skeleton`) and is their door: every name of a family is reached here
(awb/parts.py), and the old path `awb.wipe` is this module itself (awb/wipe.py).
"""
from __future__ import annotations

import inspect
import re
import unicodedata

from awb import normalize, parts, patterns
from awb import report as _awb_report


class RulesMissing(RuntimeError):
    """A list that finds names (FINDER_LISTS) is not there or holds no entry. The message names the file, never a
    value."""


FINDER_LISTS = ("first-names.txt",)
"""The lists that find names: without one of them a rule finds nothing and says nothing (P3 of the review of
2026-12-22). They must hold entries."""


def _list(name: str, section: str | None = None, single: bool = False) -> frozenset[str]:
    """The entries of rules/<name>, case folded; with `section` only the lines after "# section: <section>" up to
    the next section line; with `single` only entries of one word. A missing list of exemptions reads as empty
    (fewer exemptions, never more). A list of FINDER_LISTS that is missing or holds no entry is RulesMissing: these
    lists find names, and an install without them must not run as if it had found none."""
    try:
        lines = (patterns.RULES_DIR / name).read_text(encoding="utf-8").splitlines()
    except OSError:
        if name not in FINDER_LISTS:
            return frozenset()
        raise RulesMissing("rules/%s cannot be read: the name finder does not run without its first names"
                           % name) from None
    if name in FINDER_LISTS and not any(ln.strip() and not ln.lstrip().startswith("#") for ln in lines):
        raise RulesMissing("rules/%s holds no entry: the name finder does not run without its first names" % name)
    out: set[str] = set()
    inside = section is None
    for line in lines:
        line = line.strip()
        if line.startswith("# section:"):
            inside = section is not None and line[len("# section:"):].strip() == section
            continue
        if not line or line.startswith("#") or not inside:
            continue
        if single and len(line.split()) != 1:
            continue
        out.add(line.casefold())
    return frozenset(out)


def _fold(word: str) -> str:
    """Case folded, accents dropped: the letters a reader would still read as the same word."""
    decomposed = unicodedata.normalize("NFKD", word)
    return "".join(c for c in decomposed if not unicodedata.combining(c)).casefold()


_SKELETON_WORD_RE = re.compile(r"[^\W_]+")


def skeleton(text: str) -> str:
    """The letters and digits of `text`, normalised, folded and joined: the same for every way of writing it."""
    return "".join(_fold(w) for w in _SKELETON_WORD_RE.findall(normalize.normalize(text).text))


_REPORT_WORDS = frozenset(w.casefold() for w in re.findall(r"[A-Za-z]{4,}", inspect.getsource(_awb_report)))
"""Every word of the report module's source: a learned form may never be one of them, or the public report fails
its own check (Candidates, Files, Outputs, Notes)."""


# --------------------------------------------------------------------------- the families (F1 step 8)

from awb.intake.wipe import basic, lexicon, proposed, learned, runstate  # noqa: E402,F401 (loaded in this order)

parts.join(__name__, "awb.intake.wipe.basic", "awb.intake.wipe.lexicon", "awb.intake.wipe.proposed",
           "awb.intake.wipe.learned", "awb.intake.wipe.runstate", classes=True)
