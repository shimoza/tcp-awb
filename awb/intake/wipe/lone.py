"""A name that stands alone in a document, and the login of a person (the blind second pack of 2026-12-23).

The rules of `proposed.py` ask a document for a reason to read a word as a name: a title, a legal form, a label, a
first name next to it. Material of a migration project names people, sites and suppliers without any of them: a
surname alone in a note or a table cell (requested by X, DBA X), a town (the data centre in X, Standort X), a
supplier (managed by X), a Russian surname in a case form. The blind pack, written without a view of the rules,
leaked in 86 of 150 cases, most of them of this class. In a talk the rules of `talk.py` take every capitalised word
no list knows; this module does the same for every other text, with a stricter reading of "no list knows", because
a document writes many more words with a capital than a talk does:

- a word of the lists, a form of one by its ending or its prefix (Resyncing, Reimage, Criticality) and a compound
  of two or three known words (Faserbruch, Richtfunk, Powerstate, Netzleittechnik) is known; the last part of a
  compound is never the tail of a surname or of a place name (Kundenberg, Thrackham stay names);
- a word next to a vendor or product word, or before a model number, is a product (Dell Latitude 7440);
- a Russian word is known when the Russian dictionary holds it in any case form.

A word found here is learned as a form of the run, so it also goes where it stands in capitals or inside a host,
zone or rule name later (CL-NAME-PROD, fw-name-01).

The second rule reads the login after a word that announces one (User x, username x, changed by x, duser=x,
sAMAccountName: x, <x> of a chat log) when the login is no system user and no word any list knows.
"""
from __future__ import annotations

import functools
import re

from awb.intake.wipe import talk
from awb.intake.wipe.lexicon import (_COMMON_WORDS, _COMPOUND_PARTS, _FIRST_NAMES, _MONTHS_DAYS, _NAME_TAILS, _SOURCE_PLATFORM_WORDS, _VENDOR_WORDS,
                                     _dictionary_word, _german_text, _known_word, _technical_word)

_LINKS = ("", "s", "es", "n", "en", "e", "er")
_ENGLISH_NAME_TAILS = frozenset((
    "ham", "ton", "ford", "by", "worth", "well", "son", "sen", "man", "ley", "leigh", "wood", "field", "brook", "land",
    "stone", "hurst", "wick", "wich", "dale", "hill", "shaw", "more", "moor", "croft", "thorpe", "combe", "mouth",
    "bury", "borough", "burgh", "bridge", "church", "cott", "cote", "den", "don", "ey", "gate", "grave", "holm",
    "holme", "ing", "ings", "kirk", "low", "marsh", "mere", "ness", "rick", "ridge", "side", "stead", "stock", "stow",
    "street", "thwaite", "toft", "tree", "wall", "ward", "water", "way", "win", "worthy", "yard", "ski", "sky", "ov",
    "ova", "ev", "eva", "enko", "witz", "itz", "ow", "au", "ke", "er", "ers", "le", "el", "in", "ins", "en", "us"))
"""The last part of an English or Slavic surname or place name: a word that ends in one is never read as a compound
of two known words (Thrackham, Quarnsby, Ashford)."""
_SUFFIXES = ("ings", "ing", "ed", "ers", "er", "es", "s", "ity", "ities", "ly", "able", "ment", "ments", "ness",
             "ation", "ations", "tion", "ize", "ized", "ise", "ised", "al", "ern", "en", "em", "e", "n", "st", "t",
             "te", "ten", "ung", "ungen", "bar", "lich", "isch", "ische", "ischen", "ell", "elle", "ellen")
_PREFIXES = ("re", "un", "pre", "non", "de", "sub", "multi", "inter", "over", "under", "auto", "anti", "co", "mis",
             "ver", "be", "ent", "zer", "über", "unter", "vor", "nach", "ab", "an", "auf", "aus", "ein", "um", "zu")


def _part(low: str) -> bool:
    """A word of the German or English lists in lower case (no first name)."""
    if len(low) < 3 or low in _FIRST_NAMES:
        return False
    return talk._german_part(low) or _dictionary_word(low) or _known_word(low) or low in _COMMON_WORDS


def _form(low: str) -> bool:
    """A form of a known word by its ending (resyncing, criticality, spooler) or its prefix (reimage)."""
    if _part(low):
        return True
    for e in _SUFFIXES:
        if low.endswith(e) and len(low) - len(e) >= 4:
            stem = low[:-len(e)]
            if _part(stem) or _part(stem + "e") or _part(stem + "en") or (e == "ity" and _part(stem + "al")) \
                    or (len(stem) >= 5 and stem[-1] == stem[-2] and _part(stem[:-1])):
                return True
    return False


@functools.lru_cache(maxsize=16384)
def known_form(low: str) -> bool:
    """`low` is a word of the lists, a form of one or a compound of two or three of them."""
    if _form(low):
        return True
    for p in _PREFIXES:
        if low.startswith(p) and len(low) - len(p) >= 4 and _form(low[len(p):]):
            return True
    return _compound(low, 2)


_SHORT_TAILS = frozenset("day tag box job log key set net web app hub bus pad tab bar map amt rat weg art typ".split())
"""The words of three letters that close a compound (Patchday, Wartungstag, Spleißbox); any other tail has four."""


def _name_tail(tail: str) -> bool:
    return tail in _NAME_TAILS or tail in _ENGLISH_NAME_TAILS


def _compound(low: str, depth: int, any_tail: bool = False) -> bool:
    for i in range(3, len(low) - 2):
        tail = low[i:]
        if (_name_tail(tail) and not any_tail) or not _form(tail) or (
                len(tail) < 4 and tail not in _SHORT_TAILS and not (any_tail and _name_tail(tail))):
            continue
        head = low[:i]
        for k in _LINKS:
            if k and not head.endswith(k):
                continue
            h = head[:len(head) - len(k)] if k else head
            if len(h) >= 3 and (_part(h) or h in _COMPOUND_PARTS or depth > 1 and len(h) >= 7 and _compound_head(h)):
                return True
    return False


def _compound_head(low: str) -> bool:
    """The head of a compound that is two words itself (netzleit + technik); its own tail may be any word."""
    return any(_part(low[:i]) and (_part(low[i:]) or low[i:] in _COMPOUND_PARTS) for i in range(3, len(low) - 2))


def _product_word(word: str) -> bool:
    """A vendor or product name of the lists that is no ordinary word and no day (Dell, Cisco, Jenkins)."""
    low = word.casefold().strip(".,;:()[]\"'")
    if not low or low in _COMMON_WORDS or low in _MONTHS_DAYS or low in _FIRST_NAMES:
        return False
    return low in _VENDOR_WORDS or low in _SOURCE_PLATFORM_WORDS or low in _lower_tech()


@functools.lru_cache(maxsize=1)
def _lower_tech() -> frozenset[str]:
    from awb.intake.wipe.proposed import _LOWER_TECH

    return _LOWER_TECH


_PREV_WORD_RE = re.compile(r"([^\s|,;:()\[\]\"']+) $")
_NEXT_WORD_RE = re.compile(r" ([^\s|,;:()\[\]\"']+)")
_MODEL_RE = re.compile(r"(?:\d{3,5}[A-Za-z]{0,2}|\d+(?:\.\d+)+|[A-Za-z]{1,4}-?\d{2,}[A-Za-z0-9-]*)$")
_DATE_RE = re.compile(r"\d{1,2}\.\d{1,2}\.(?:\d{2,4})?$|\d{4}-\d{2}-\d{2}$|\d{1,2}:\d{2}")


def _product_place(text: str, a: int, b: int) -> bool:
    """The word stands as a product: after a vendor or product word of the lists (Dell Latitude, Cisco Catalyst) or
    before a model or version number that is no date (Latitude 7440, Fortigate 7.2.8)."""
    prev = _PREV_WORD_RE.search(text[max(0, a - 40):a])
    if prev and _product_word(prev.group(1)) and len(prev.group(1)) >= 2:
        return True
    nxt = _NEXT_WORD_RE.match(text[b:b + 40])
    if nxt:
        w = nxt.group(1).rstrip(".")
        if _MODEL_RE.match(w) and not _DATE_RE.match(nxt.group(1)):
            return True
    return False


_ARTICLES = frozenset("der die das den dem des ein eine einen einem einer eines am im zum zur vom beim ans ins aufs "
                      "kein keine keinen unser unsere unserem unseren ihr ihre ihrem ihren the a an our their".split())


def _noun_place(text: str, a: int, word: str) -> bool:
    """A German compound of known words whose last part is also the tail of a surname (Bahnhof, Patchfeld,
    Faserbruch) stands after an article: a noun there. Without one it may be a name (Herr Kundenberg, in
    Lagerhausen), which the lists cannot tell from a noun."""
    prev = _PREV_WORD_RE.search(text[max(0, a - 20):a])
    return bool(prev) and prev.group(1).casefold() in _ARTICLES and _compound(word.casefold(), 2, any_tail=True)


_TOOL_BEFORE_RE = re.compile(r"(?i)(?:(?:tool|werkzeug|software|produkt|product|lösung|solution)[ \t]+(?:called|named|namens|genannt)|(?:nehmen|nutzen|verwenden|benutzen|setzen)[ \t]+wir|(?:we|they|i)[ \t]+use[sd]?|using|"
                             r"läuft[ \t]+(?:über|auf|mit|unter)|runs?[ \t]+(?:on|with|in)|powered[ \t]+by|"
                             r"(?:используем|работает[ \t]+на))[ \t]+$")
_TOOL_AFTER_RE = re.compile(r"(?i)[ \t]+(?:macht[ \t]+das|kann[ \t]+das|unterstützt|supports|does[ \t]+that|handles[ \t]+that)"
                            r"(?![\w-])")


def _tools(text: str, spans: list[tuple[int, int, str]]) -> set[str]:
    """The words of `spans` a text uses like a tool at least once (dafür nehmen wir X, X macht das automatisch, we
    use X, läuft über X): a product no list holds, kept everywhere in that text (ask 2026-11-30-tcp-bytg-15)."""
    out = set()
    for a, b, _ in spans:
        if _TOOL_BEFORE_RE.search(text[max(0, a - 30):a]) or _TOOL_AFTER_RE.match(text[b:b + 30]):
            out.add(text[a:b].casefold())
    return out


def _unknown(word: str, lows) -> bool:
    from awb.intake.wipe.proposed import _unknown_name

    low = word.casefold()
    return (_unknown_name(word, lows, least=4) and not talk._plain(word) and not known_form(low)
            and not _compound(low, 2, any_tail=True)   # a compound of known words with the tail of a surname
            and low not in _lower_tech() and low not in _FIRST_NAMES)


_RU_CAPS_RE = re.compile(r"(?<![\w.@/\\&+#-])(?P<v>[А-ЯЁ]{5,})(?![\w@/\\+#]|\.\w|-\w)")
_RU_STEM_ENDINGS = ("ого", "его", "ому", "ему", "ыми", "ими", "ами", "ями", "ой", "ей", "ом", "ем", "ым", "им", "ам",
                    "ям", "ах", "ях", "ов", "ев", "ую", "юю", "ые", "ие", "ых", "их", "а", "я", "у", "ю", "е", "ы", "и",
                    "о", "ь")


def _russian_known(low: str) -> bool:
    """A Russian word of the lists or of the dictionary, in any case form."""
    if talk._plain_russian(low, True):
        return True
    russian = talk._russian_words()
    if not russian:
        return True     # without the dictionary nothing can be said about a capitalised Russian word of a document
    for e in _RU_STEM_ENDINGS:
        if low.endswith(e) and len(low) - len(e) >= 3:
            stem = low[:-len(e)]
            if any(stem + x in russian for x in ("", "а", "я", "о", "е", "ь", "й", "ый", "ий", "ой", "ая", "ть", "ие")):
                return True
    return False


_AFTER_HYPHEN_RE = re.compile(r"(?<![\w.@/\\&+#-])(?P<h>[A-ZÄÖÜ][a-zäöüß]{2,})-(?P<v>[A-ZÄÖÜ][a-zäöüß]{3,})(?![\w@/\\+#-])")


_RUN_BEFORE_RE = re.compile(r"(?<![\w-])([A-ZÄÖÜ][\w'’-]{2,}) $")
_RUN_AFTER_RE = re.compile(r" ([A-ZÄÖÜ][\w'’-]{2,})(?![\w-])")


def _in_run(text: str, a: int, b: int, lows) -> bool:
    """The word stands next to another capitalised word that no list knows either."""
    for m in (_RUN_BEFORE_RE.search(text[max(0, a - 40):a]), _RUN_AFTER_RE.match(text[b:b + 40])):
        if m and all(_unknown(w, lows) for w in m.group(1).split("-")):
            return True
    return False


_START_RE = re.compile(r"(?:^|\n)[ \t]*(?:[-*>•–]+[ \t]*|\d{1,2}[.)][ \t]+)?$|[.!?][\"'»“)]?[ \t]+$")
_VERB_AFTER_RE = re.compile(r"[ \t]+[a-zäöüßа-яё]{2,}(?![\w-])")
_GLUED_BEFORE_RE = re.compile(r"\w[:,;=]$")
_GLUED_AFTER_RE = re.compile(r"[,;=]\w")


_SPEAKER_LINE_RE = re.compile(r"(?m)^(?:ME|SPEAKER[ _]?\d+|Sprecher[ _]?\d+|Speaker[ _]?\d+):[ \t]")
"""The line of a speaker in a transcript: the rules of the talks (talk.py) read such a text, however short."""


def _sentence_start(text: str, a: int, b: int) -> bool:
    """The first word of a sentence or a line with a lower-case word after it (NAME macht das, NAME will do it): its
    capital says nothing there, and a nickname or a product no list holds reads the same. Left to the rules that
    know more and to the local model; the same word in the middle of a sentence is taken and then goes here too."""
    return bool(_START_RE.search(text[max(0, a - 40):a])) and bool(_VERB_AFTER_RE.match(text[b:b + 40]))


def unknown_words(text: str, blocked, latin: bool = True, cyrillic: bool = True) -> list[tuple[int, int, str]]:
    """A capitalised word of a document that no list knows in any form: a surname, a place or a supplier that
    stands alone. Latin words in the shape of a name (also the first part of X-Known), Russian words the dictionary
    does not hold, in ordinary writing and all in capitals."""
    from awb.intake.wipe.proposed import _text_lows

    out = []
    lows = _text_lows(text)
    for m in talk._CAP_RE.finditer(text) if latin else ():
        a, b = m.span("v")
        if blocked.hit(a, b) or not all(_unknown(w, lows) for w in m.group("v").split("-")):
            continue
        if _product_place(text, a, b) or _noun_place(text, a, m.group("v")) or _sentence_start(text, a, b):
            continue
        if _in_run(text, a, b, lows):
            continue   # NAME NAME NAME: a run of such words is read by the rules of the runs, with their conditions
        if _GLUED_BEFORE_RE.search(text[max(0, a - 2):a]) or _GLUED_AFTER_RE.match(text[b:b + 2]):
            continue   # font-family:Calibri,Arial: an item of a list written without a space is code
        out.append((a, b, "unknown"))
    for m in talk._BEFORE_HYPHEN_RE.finditer(text) if latin else ():
        a, b = m.span("v")
        if not blocked.hit(a, b) and _unknown(m.group("v"), lows) and (
                _known_word(m.group("h")) or known_form(m.group("h").casefold())):
            out.append((a, b, "unknown"))
    for m in _AFTER_HYPHEN_RE.finditer(text) if latin else ():       # Drucker-NAME, Test-NAME: a known word, a hyphen, the name
        a, b = m.span("v")
        if not blocked.hit(a, b) and _unknown(m.group("v"), lows) and (
                _known_word(m.group("h")) or known_form(m.group("h").casefold())):
            out.append((a, b, "unknown"))
    small = set(re.findall(r"(?<!\w)[а-яё]{3,}(?!\w)", text))
    for rx in (talk._CAP_RU_RE, _RU_CAPS_RE) if cyrillic else ():
        for m in rx.finditer(text):
            a, b = m.span("v")
            low = m.group("v").casefold()
            if blocked.hit(a, b) or low in small or len(low) < 4:
                continue
            if all(_russian_known(p) for p in low.split("-")):
                continue
            if _sentence_start(text, a, b):
                continue
            tail = re.match(r"-([а-яё]{4,})(?![\w-])", text[b:b + 30])
            parts = m.group("v").split("-")
            if len(parts) == 2 and parts[1].islower() and _russian_known(parts[1]):
                continue
            if tail and "-" not in low and _russian_known(tail.group(1)):
                continue   # Патч-панель, Кросс-коммутация: a loan word before the hyphen of a Russian compound
            out.append((a, b, "unknown"))
    tools = _tools(text, out)
    return [(a, b, cls) for a, b, cls in out if text[a:b].casefold() not in tools]


# --------------------------------------------------------------------------- the login after its cue

_KEY = (r"(?:[\w.-]*(?:user|login|account|owner|author|contact|maintainer|responsible|assignee|reporter|requester|"
        r"creator|approver|uid|dba|admin|benutzer|anmeldename|konto|besitzer|verantwortlich|ersteller|bearbeiter)"
        r"[\w.-]*)")
_BY = (r"(?:(?:changed|modified|created|reviewed|built|requested|approved|updated|edited|added|removed|deployed|"
       r"committed|signed[- ]off)[ \t]+by|(?:angelegt|geändert|erstellt|freigegeben|geprüft|bearbeitet|gelöscht)"
       r"[ \t]+(?:von|durch)|durch|(?:изменил|создал|добавил|удалил|согласовал)[аи]?)")
_VALUE = r"(?:[A-Za-z][A-Za-z0-9]{0,14}\\)?(?:[a-z]{2,5}[-._])?(?P<v>[a-z][a-z0-9]{4,}(?:[-._][a-z][a-z0-9]{2,})?)"
_LOGIN_CUE_RES = (
    re.compile(r"(?i:(?<![\w-])" + _KEY + r")[ \t]*[\"']?[ \t]*[:=][ \t]*[\"']?" + _VALUE + r"(?![\w@])"),
    re.compile(r"(?i:(?<![\w-])" + _BY + r")[ \t]+" + _VALUE + r"(?![\w@])"),
    re.compile(r"(?m)^[ \t]*(?:User|user|username|Username|login|Login)[ \t]+" + _VALUE + r"(?![\w@])"),
    re.compile(r"(?m)^[^\n<>]{0,24}[<*][ \t]?" + _VALUE + r"(?:>|[ \t]+has[ \t](?:joined|left|quit))"),
    re.compile(r"\[~" + _VALUE + r"\]"),
    re.compile(r"(?<![\w.@/\\-])(?:ext|adm|admin|extern)[._-]" + _VALUE + r"(?![\w@.-])"),
    re.compile(r"(?m)^[ \t]*\d{4}-\d{2}-\d{2}(?:[ T]\d{2}:\d{2}(?::\d{2})?)?[ \t]+" + _VALUE + r"(?=[ \t]{2,}|\t)"),
    re.compile(r"(?i:(?<![\w-])(?:anmeldename|benutzername|username|login[ \t]name|account[ \t]name|kontoname|логин|"
               r"учётная[ \t]запись|учетная[ \t]запись))[ \t]*[:=]?[ \t]+[\"']?" + _VALUE + r"(?![\w@])"),
)


def _login_word(low: str) -> bool:
    """A login that names a person: no system user and no piece that any list knows as a word."""
    from awb.intake.wipe.proposed import _login_value

    if _login_value(low.replace("-", ".")) is None:
        return False
    if re.search(r"(?:svc|srv|service|user|admin|agent|daemon|bot|app|job|sync|backup)\d*$|^(?:svc|srv|sys|app)", low):
        return False   # tndrsvc, svcbackup: the account of a service
    pieces = [p for p in re.split(r"[-._]", low) if p]
    if any(sum(c.isalpha() for c in p) < 3 for p in pieces):
        return False
    letters = [re.sub(r"\d+$", "", p) for p in pieces]
    if all(x in _FIRST_NAMES for x in letters):
        return True
    return not any(known_form(x) or x in _lower_tech() or _technical_word(x) for x in letters
                   if x not in _FIRST_NAMES)


def login_cues(text: str, blocked) -> list[tuple[int, int, str]]:
    """The login a line announces (User x, owner: x, changed by x, duser=x, <x> of a chat log, [~x] of a ticket):
    a person, when it is no system user and no word of any list. Read inside a code span too."""
    inner = getattr(blocked, "inner", blocked)
    out = []
    for rx in _LOGIN_CUE_RES:
        for m in rx.finditer(text):
            a, b = m.span("v")
            if inner.hit(a, b) or not _login_word(m.group("v")):
                continue
            out.append((a, b, "person"))
    return out


# --------------------------------------------------------------------------- a name as a piece of an identifier

_IDENTIFIER_RE = re.compile(r"(?<![\w.@-])[A-Za-z0-9]+(?:-[A-Za-z0-9]+)+(?![\w@-])")
_PIECE_RE = re.compile(r"(?<![A-Za-z])([A-Za-z]{5,})(?=\d*(?:-|$))")
MIN_PIECE_LETTERS = 5


def identifier_pieces(text: str, blocked) -> list[tuple[int, int, str]]:
    """A piece of a host, zone, rule or resource name written with hyphens (fw-NAME-edge-01, CL-NAME-PROD,
    sg-name-app, nb-name-07): five letters or more, all in one case or capitalised, that no list knows in any
    form. Admins name machines after sites, customers and people; the pieces around it (fw, edge, prod) are words
    of the lists and stay."""
    out = []
    for m in _IDENTIFIER_RE.finditer(text):
        if (blocked.hit(m.start(), m.end()) or text[max(0, m.start() - 1):m.start()] == "%"
                or re.match(r"\.[A-Za-z0-9]{1,5}(?![\w-])", text[m.end():m.end() + 7])):
            continue   # %LINK-3-UPDOWN: the mnemonic of a syslog line; deploy-x.py: a file name is no host
        if m.group(0).count("-") < 2 and not re.search(r"\d", m.group(0)):
            continue   # NAME-B, Word-Word: two pieces without a number are no host, zone or rule name
        for p in _PIECE_RE.finditer(m.group(0)):
            piece = p.group(1)
            if not (piece.islower() or piece.isupper() or piece.istitle()):
                continue
            low = piece.casefold()
            if (known_form(low) or low in _lower_tech() or _technical_word(piece) or _known_word(piece)
                    or _dictionary_word(low) or _login_known(low)):
                continue
            a = m.start() + p.start(1)
            out.append((a, a + len(piece), "unknown"))
    return out


def _login_known(low: str) -> bool:
    """A system user or a service name (postgres, svc, backup): no name."""
    from awb.intake.wipe.proposed import _SYSTEM_USERS, _service_name

    return low in _SYSTEM_USERS or bool(_service_name(low))


def german_ready() -> bool:
    """The long German list of this machine (awb/dewords.py) was read. Without it every noun the hand list does not
    hold is a word no list knows (Viele Grüße, | Welle | Kandidat |): the lone words, the pieces of an identifier
    and the logins of Latin letters are not searched then, and the finder works as it did before them."""
    from awb.intake.wipe import lexicon

    return bool(lexicon._GERMAN_LOCAL)


def russian_ready() -> bool:
    """The Russian dictionary of this machine was read; without it no lone Cyrillic word is searched."""
    return bool(talk._russian_words())


def candidates(text: str, blocked) -> list[tuple[int, int, str]]:
    """The lone names of a text that is no talk (the talk rules take theirs) and the logins after a cue, each
    alphabet only with its dictionary (`german_ready`, `russian_ready`)."""
    latin, cyrillic = german_ready(), russian_ready()
    out = login_cues(text, blocked) + identifier_pieces(text, blocked) if latin else []
    if (latin or cyrillic) and not talk.is_talk(text) and not _SPEAKER_LINE_RE.search(text):
        out += unknown_words(text, blocked, latin=latin, cyrillic=cyrillic)
    return out
