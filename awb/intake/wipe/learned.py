"""The learned forms: the forms of every wiped person and company, matched over every output of the run like a
registered form (`_Learned`), and the host and domain labels they come from. One family of the wipe rules (F1 step
8); the package text is awb/intake/wipe/__init__.py.
"""
from __future__ import annotations

import re

from awb import codes, patterns, register
from awb.intake.wipe import _REPORT_WORDS, _fold, skeleton
from awb.intake.wipe.lexicon import (_FIRST_NAMES, _GENERIC_ADDRESSEES, _GENERIC_COMPANY_WORDS, _GERMAN_ADJ,
                                     _GERMAN_FUNCTION, _LEGAL_WORDS, _NEUTRAL_LABELS, _PARTICLE_WORDS, _TITLE_WORDS,
                                     _NAME_WORDS, _dictionary_word, _known_word, _letters, _person_known,
                                     _product_term)
from awb.intake.wipe.basic import _ABBREVIATIONS
from awb.intake.wipe.talk import TALK_WORDS, everyday_word
from awb.intake.wipe.proposed import _SYSTEM_USERS, _name_shaped, numbered_label_spans
from awb.matcher import GLUE_AFFIXES, Matcher, Span


# --------------------------------------------------------------------------- learned forms (proposed)

_PUBLIC_PROVIDERS = frozenset((
    "gmail", "googlemail", "outlook", "hotmail", "live", "msn", "yahoo", "ymail", "icloud", "me", "mac", "aol",
    "gmx", "web", "t-online", "tonline", "freenet", "arcor", "posteo", "mailbox", "protonmail", "proton", "tutanota",
    "yandex", "mail", "rambler", "bk", "list", "inbox", "example", "test", "localhost", "invalid", "github", "gitlab",
    "bitbucket", "microsoft", "google", "amazon", "apple", "facebook", "linkedin", "twitter", "xing", "slack",
    "zoom", "teams", "webex", "atlassian", "notion", "dropbox", "box", "wetransfer", "telekom", "t-systems",
    "otc", "open-telekom-cloud", "opentelekomcloud", "huaweicloud", "huawei", "docs", "wiki", "www", "t-cloud",
    "tcloud", "t-systems", "tsystems", "telekom", "magentacloud", "cloudflare", "cloudflareaccess",
))


def _host_labels(value: str) -> list[str]:
    """The other labels of a host (srv-pomblet-01.nrgtz.example: pomblet), split at dots and hyphens, without
    digits, affixes, known words and short pieces: a surname in a host name."""
    host = value
    if "@" in host:
        host = host.rsplit("@", 1)[1]
    host = re.sub(r"^[a-z]+://", "", host, flags=re.I).split("/")[0].split(":")[0].strip("[]<>.").casefold()
    labels = [l for l in host.split(".") if l]
    if len(labels) < 3 or patterns._allowed_host(host) or labels[-1] in patterns._FILE_SUFFIX_TLDS:
        return []
    out = []
    from awb.matcher import GLUE_AFFIXES
    for label in labels[:-2]:
        for piece in re.split(r"[-_]", label):
            if (_letters(piece) >= 4 and piece.isalpha() and piece not in GLUE_AFFIXES and piece not in _PUBLIC_PROVIDERS
                    and not _known_word(piece) and piece not in _SYSTEM_USERS):
                out.append(piece)
    return out


def _domain_label(value: str) -> str | None:
    """The second-level label of the host of a mail address or URL when it is not a known word, a public
    provider or a platform host; the label without its hyphens is what a company is called in identifiers."""
    host = value
    if "@" in host:
        host = host.rsplit("@", 1)[1]
    host = re.sub(r"^[a-z]+://", "", host, flags=re.I).split("/")[0].split(":")[0].strip("[]<>.")
    labels = [l for l in re.split(r"\.", host.casefold()) if l]
    if len(labels) < 2 or patterns._allowed_host(host) or labels[-1] in patterns._FILE_SUFFIX_TLDS:
        return None   # the platform's own hosts, the documentation hosts and file names name no customer
    # the label before the public suffix (two labels for co.uk, com.au and the like)
    idx = -2
    if len(labels) >= 3 and labels[-2] in ("co", "com", "org", "net", "ac", "gov", "edu") and len(labels[-1]) == 2:
        idx = -3
    label = labels[idx]
    if label in _PUBLIC_PROVIDERS or _letters(label) < 4 or label.startswith("xn--") or "_" in label:
        return None
    if _known_word(label) or all(_known_word(p) or len(p) < 3 for p in label.split("-")):
        return None
    return label


_LATIN_ENDINGS = ("s", "es", "n", "en", "ns", "'s", "’s", "sche", "schen", "scher", "sches", "'sche", "’sche", "in")
_CYRILLIC_RE = re.compile(r"^[А-ЯЁа-яё-]+$")
_LOWER_WORD_BOUND = r"(?<![\w.@/-])%s(?![\w.@/-])"
_ESCAPES = ("\\n", "\\r", "\\t")
"""A backslash and a letter in front of a form is a line break or a tab written out (an ics or a json string), no word."""
_WORD_BEFORE = r"(?<![^\W_])(?<!-)"
_WORD_AFTER = r"(?![^\W_])(?!-)"
"""A learned form is a whole word: no letter of any script, digit or hyphen stands next to it (B-090). A form of
`_Learned.glue` is the exception (G8)."""
MIN_GLUE_LETTERS = 5
"""A learned form of this many letters, of a person or company seed, that no list knows and that the run never writes
as a lower-case word, is also found next to a hyphen, a digit or a change of case (G8)."""


def _glued_in_a_word(text: str, a: int, b: int, glue: bool) -> bool:
    """A letter, a digit or a hyphen next to text[a:b] makes it part of a word (B-090). For a form that may glue
    (G8) a hyphen, a digit and a change of case are a border of the name: NAME-Umgebung, srv-name-01, NameNet,
    name01. A letter of the same case next to it stays part of a word (Namestraße)."""
    left = text[a - 1] if a > 0 else " "
    right = text[b] if b < len(text) else " "
    if left.isalnum() and text[a - 2:a] in _ESCAPES:
        left = " "
    if not glue:
        return left.isalnum() or right.isalnum() or "-" in (left, right)
    if left.isalpha() and not (left.islower() and text[a].isupper()):
        return True
    if right.isalpha() and not (text[b - 1].islower() and right.isupper()):
        return True
    return False


_GERMAN_ASCII = {"ä": "ae", "ö": "oe", "ü": "ue", "ß": "ss"}
_PLAIN_ASCII = {"ß": "ss", "ı": "i", "ł": "l", "ø": "o", "đ": "d", "æ": "ae", "œ": "oe"}
_TRANSLIT = {"а": "a", "б": "b", "в": "v", "г": "g", "д": "d", "е": "e", "ё": "e", "ж": "zh", "з": "z", "и": "i",
             "й": "y", "к": "k", "л": "l", "м": "m", "н": "n", "о": "o", "п": "p", "р": "r", "с": "s", "т": "t",
             "у": "u", "ф": "f", "х": "kh", "ц": "ts", "ч": "ch", "ш": "sh", "щ": "shch", "ъ": "", "ы": "y", "ь": "",
             "э": "e", "ю": "yu", "я": "ya"}
_TRANSLIT_OTHER = dict(_TRANSLIT, **{"й": "i", "х": "h", "ц": "c", "ю": "iu", "я": "ia", "щ": "sch", "ё": "yo"})
MIN_LOGIN_LETTERS = 5


def login_spellings(word: str) -> set[str]:
    """The spellings a login, a host name or a path gives a name, in lower case: the word itself, a German name with
    ae, oe, ue and ss, any name without its accents, a Russian name in Latin letters (two common tables)."""
    low = word.casefold()
    out = {low}
    if _CYRILLIC_RE.match(low):
        for table in (_TRANSLIT, _TRANSLIT_OTHER):
            out.add("".join(table.get(c, c) for c in low))
    else:
        out.add("".join(_GERMAN_ASCII.get(c, c) for c in low))
        out.add(_fold("".join(_PLAIN_ASCII.get(c, c) for c in low)))
    return {v for v in out if v.isascii() or v == low}


class _Learned:
    """The run-local register: words of wiped persons and companies, matched like registered forms."""

    def __init__(self):
        self.words: dict[str, tuple[str, tuple[str, str]]] = {}   # casefold word -> (word as seen, token key)
        self.strong: dict[str, bool] = {}   # learned from a person or company shape, never a common word
        self.caps_only: dict[str, bool] = {}   # a dictionary word that is a surname: only when capitalised
        self.weak: dict[str, bool] = {}   # learned only from one value of a weak rule (label, Last-First, ...)
        self.guarded: dict[str, bool] = {}   # a known word: capitalised only and only where it stands as a name
        self.glue: dict[str, bool] = {}   # also found next to a hyphen, a digit or a change of case (G8)
        self.short: dict[str, tuple[str, str]] = {}   # the abbreviation of a wiped company, as written -> token key
        self.version = 0
        self.matcher: Matcher | None = None
        self.short_res: list[tuple[re.Pattern, tuple[str, str], bool, str]] = []
        self.cyr_res: list[tuple[re.Pattern, tuple[str, str]]] = []
        self.login_rx: re.Pattern | None = None   # the login spellings of the forms that may glue
        self.login_keys: dict[str, tuple[tuple[str, str], str]] = {}   # spelling -> (token key, learned word)
        self.built = -1
        self.texts: list[str] = []

    def learn(self, cls: str, value: str, key: tuple[str, str], unknown_only: bool = False,
              weak: bool = False, strong: bool = False) -> None:
        """Learn the words of one wiped value. `weak`: the value comes from a rule that reads one word after a label,
        a "Last, First" pair, a speaker label or a lone line (B-117); a known word of it (Grundpreis, Bedingungen,
        That's) is no name and is not learned, and a word of it that the run writes in lower case is dropped in
        `build`."""
        strong = strong or cls in ("person", "company")   # `strong`: a lone word no list knows (lone.py)
        for raw in re.split(r"[\s/&+]+", value):
            for part in {raw} | set(re.split(r"[-'’.]", raw)):
                part = part.strip(".,;:!?()[]\"'«»„“”`")
                if _letters(part) < 3 or not part[0].isalpha() or not _name_shaped(part):
                    continue
                if part.isupper() and (len(part) <= 3 or cls != "person" and len(part) <= 5) and not value.isupper():
                    continue   # an acronym (3 capitals, 5 outside a person) is not learned unless the whole value is in capitals; a longer surname in capitals (ZRBL, QWERTZUIO) is
                if codes.is_code(part) or codes.is_project_code(part):
                    continue
                if "-" in part and all(_known_word(x) or _letters(x) < 3 for x in part.split("-")):
                    continue   # T-Systems, t-cloud: known words with a hyphen
                low = part.casefold()
                if low in self.words:
                    if not weak:
                        self.weak[low] = False   # a strong seed confirms a word a weak one taught
                    continue
                if _dictionary_word(low):
                    continue   # a word of the German or English lists or a product or vendor name is never learned (B-090)
                if _product_term(part) or _product_term(raw):
                    continue   # EIPs, EIP's, Gateways: a product word in the plural or with a case ending is never
                    # learned from a value it stands in (- Max EIPs: 20 read as a speaker label, tcp-x7k2 2026-12-09)
                if low in _TITLE_WORDS or low in _PARTICLE_WORDS or low in _NEUTRAL_LABELS or low in _GENERIC_ADDRESSEES:
                    continue
                if low in _REPORT_WORDS or low in _runstate._RUN_EXEMPT or low in _GERMAN_FUNCTION:
                    continue   # the words of the reports' own text and the values under product labels are never learned
                caps_only = False
                everyday = low not in _FIRST_NAMES and everyday_word(low)
                if everyday and (_CYRILLIC_RE.match(low) or cls != "person") and (cls != "company" or low in TALK_WORDS):
                    continue   # Если Врелков: the word before the name is no name (the talks of 2026-12-14)
                if cls == "company" and _known_word(part, suffix=False):
                    continue
                if cls != "company" and (everyday or _person_known(part) or low in _NAME_WORDS):
                    if cls == "person" and part[:1].isupper() and not unknown_only and len(value.split()) <= 2:
                        caps_only = True   # Herr Lang, Frau Klein (a person of one or two words): learned, matched capitalised only and where it stands as a name
                    else:
                        continue
                if unknown_only and (part[:1].islower() or _letters(part) < 4):
                    continue
                if cls == "company" and low in _GENERIC_COMPANY_WORDS:
                    continue
                if weak and low not in _FIRST_NAMES and _known_word(part):
                    continue   # Preise, Tarife, Grundpreis: a noun under a label is no surname (B-117)
                self.words[low] = (part, key)
                self.weak[low] = weak
                self.strong[low] = strong
                self.caps_only[low] = caps_only
                self.version += 1

    def learn_short(self, value: str, key: tuple[str, str], after: str = "") -> None:
        """Learn the abbreviation of a wiped company (ask 2026-11-29-tcp-s5i3-1: the full name went, its
        abbreviation stayed in three headings): the initials of its three words or more, with and without the legal
        form, and a short form in capitals that stands in brackets right after it (`after`, the text behind the
        value). Never a known word, a word of the dictionary, vendor or technical lists or a code; matched as
        written, in capitals, as a word of its own (`find`)."""
        words = re.findall(r"[^\W\d_]+", value)
        core = [w for w in words if w.casefold() not in _LEGAL_WORDS]
        found = {"".join(w[0] for w in ws).upper() for ws in (words, core) if len(ws) >= 3}
        m = _BRACKET_SHORT_RE.match(after)
        if m:
            found.add(m.group(1))
        for short in found:
            if (not _SHORT_MIN <= len(short) <= _SHORT_MAX or short in self.short or _known_word(short)
                    or _dictionary_word(short) or codes.is_code(short) or short.casefold() in _FIRST_NAMES):
                continue
            self.short[short] = key
            self.version += 1

    def _common(self, low: str) -> bool:
        """A Latin word that stands in lower case somewhere in the run's prose is a common word, not a name: not
        a first name of the list, not a word learned in lower case (a chat nick), and not an occurrence after a
        greeting or thanks ("danke tobias") or before a colon (a chat label)."""
        if _CYRILLIC_RE.match(low) or low in _FIRST_NAMES:
            return False
        if self.words.get(low, ("",))[0] == low:
            return False
        rx = re.compile(_LOWER_WORD_BOUND % re.escape(low))
        for t in self.texts:
            for m in rx.finditer(t):
                before = t[max(0, m.start() - 12):m.start()].casefold()
                if re.search(r"(?:hallo|hi|hey|danke|thanks|thx|dear|liebe|lieber|moin|servus|cc|@|an|to|привет|спасибо)[ ,]*$", before):
                    continue
                if t[m.end():m.end() + 1] == ":":
                    continue
                if m.start() >= 2 and t[m.start() - 1] == "(" and t[m.start() - 2].isalnum() and t[m.end():m.end() + 1] == ")":
                    continue   # TODO(pomblet), owner(pomblet): a tag argument, not prose
                return True
        return False

    def build(self) -> None:
        if self.built == self.version:
            return
        self.built = self.version
        pairs: list[tuple[str, str]] = []
        self.short_res, self.cyr_res = [], []
        self.guarded = {}
        self.glue = {}
        for low, (word, key) in self.words.items():
            common = self._common(low)
            if common:
                if not self.strong.get(low) or self.weak.get(low):
                    continue   # a word the run writes in lower case, taught by a weak rule alone: a common word
                if _known_word(word, suffix=False) or low in _CORPUS or low in _GERMAN_ADJ:
                    self.caps_only[low] = True   # Frau Klein is learned; "zu klein" in the same text stays
                # an unknown strong word (a surname no dictionary knows) matches in any case: "ask pomblet first"
            # a known word that is a name here (Max, Klein, Lang) is matched only capitalised and only where it
            # stands as a name: not at a sentence, line or cell start and not before the dot of an abbreviation,
            # unless a title or another wiped name stands next to it (B-117)
            self.guarded[low] = bool(self.caps_only.get(low)) or _known_word(word) or low in _NAME_WORDS \
                or key[0] == "person" and low not in _FIRST_NAMES and everyday_word(low)
            # a name no list knows and the run never writes as a lower-case word: German glues it into compounds
            # and admins into host names; every false hit B-117 fixed was a known or a lower-case word (G8)
            self.glue[low] = (bool(self.strong.get(low)) and not self.weak.get(low) and not common
                              and not self.guarded[low] and _letters(word) >= MIN_GLUE_LETTERS
                              and not _dictionary_word(low))
            code = "L:%s:%s" % key
            if _CYRILLIC_RE.match(word):
                low = word.casefold()
                if low.endswith(("ский", "цкий", "ская", "цкая", "ской", "цкой", "ского", "цкого")):
                    stem = word[:-4] if low.endswith(("ского", "цкого")) else word[:-3]
                    ending = r"[а-яё]{2,4}"
                elif len(word) >= 4 and low[-1] in "аеиоуыэюяй":
                    stem = word[:-2] if low.endswith("ия") else word[:-1]
                    ending = r"[а-яё]{0,3}"
                elif len(word) >= 6 and low.endswith(("ом", "ем", "ым")):
                    stem, ending = word[:-2], r"[а-яё]{0,3}"   # learned in the instrumental: с Врзлбрмом, у Врзлбрма
                else:
                    stem, ending = word, r"[а-яё]{0,3}"
                if len(stem) >= 3:
                    self.cyr_res.append((re.compile(_WORD_BEFORE + r"%s%s" % (re.escape(stem), ending) + _WORD_AFTER,
                                                    re.IGNORECASE), key))
                continue
            if _letters(word) >= 5:
                for v in register._variants(word):
                    pairs.append((v, code))
                for ending in _LATIN_ENDINGS:
                    pairs.append((word + ending, code))
            else:
                # after a written-out line break (\\n, \\r, \\t in a JSON value or an ics line) a word starts, as
                # for the long forms in `_glued_in_a_word` (C-38)
                rx = re.compile(r"(?:(?<=\\[nrt])|%s)(?P<initial>)(?:%s)(?:s|'s|’s)?" % (_WORD_BEFORE, re.escape(word))
                                + _WORD_AFTER, re.IGNORECASE)
                self.short_res.append((rx, key, word[:1].islower() and not self.guarded[low], low))
        self.matcher = Matcher(pairs) if pairs else None
        # the login of a person and the host of a site: the form in the spelling of a login (droeppke, zhurbakenko),
        # alone or after one initial (tquarnsby), with no other letter next to it (the blind pack of 2026-12-23)
        self.login_keys = {}
        from awb.intake.wipe import lone as _lone

        for low, (word, key) in self.words.items() if _lone.german_ready() else ():   # only with the long list
            if (self.weak.get(low) or self.guarded.get(low) or _letters(word) < MIN_LOGIN_LETTERS
                    or _dictionary_word(low) or (not self.glue.get(low) and self._common(low))):
                continue
            for v in login_spellings(word):
                if _letters(v) >= MIN_LOGIN_LETTERS and not _dictionary_word(v) and v not in _FIRST_NAMES:
                    self.login_keys.setdefault(v, (key, low))
        self.login_rx = re.compile(
            r"(?<![^\W\d_])(?P<i>[A-Za-z])?(?P<v>%s)(?![^\W\d_])"
            % "|".join(re.escape(v) for v in sorted(self.login_keys, key=lambda v: (-len(v), v))),
            re.IGNORECASE) if self.login_keys else None

    def find(self, text: str, taken, keep=()) -> list[Span]:
        """Every learned form in `text` that `taken` leaves free and no phrase of `keep` covers."""
        self.build()
        if keep:
            kept = [(m.start(), m.end()) for k in keep if keep_key(k)
                    for m in re.finditer(r"(?<![\w])" + r"\s+".join(re.escape(w) for w in keep_key(k).split())
                                         + r"(?![\w])", text, re.IGNORECASE)]
            if kept:
                inner = taken

                def taken(a: int, b: int) -> bool:
                    return inner(a, b) or any(x <= a and b <= y for x, y in kept)
        out: list[Span] = []
        guarded: list[Span] = []
        if self.matcher is not None:
            for s in self.matcher.find(text):
                key = s.code.split(":", 2)[1:]
                a, b = s.start, s.end
                matched = text[a:b]
                low_key = re.sub(r"[^\w]", "", matched.casefold())
                word = self._word_of(low_key)
                if (self.caps_only.get(word) or self.guarded.get(word)) and not matched[:1].isupper():
                    continue   # klein the adjective stays, Klein the surname goes
                if low_key != word and _dictionary_word(matched):
                    continue   # a learned form with an ending that makes a word of the lists is that word
                letters = sum(c.isalpha() for c in matched)
                letter_spaced = letters >= 5 and re.fullmatch(r"(?:[^\W\d_][ \t.·-]{1,4}){4,}[^\W\d_]", matched)
                strong = any(self.strong.get(w) for w in (low_key, low_key.rstrip("s")))
                if not re.fullmatch(r"[^\W\d_]+(?:['’-][^\W\d_]+)*", matched) and letters < 8 \
                        and not (letter_spaced and strong):
                    continue   # spread out or broken by marks: only a long or a strong learned form is read that way
                glue = bool(self.glue.get(word))
                if _glued_in_a_word(text, a, b, glue):
                    # never inside a word; a strong form no list knows also at a hyphen, digit or case change. An
                    # ending that took the first letter of the next piece (NameNet read as Namen) is given back
                    base = a + len(word)
                    if not (glue and base < b and text[a:base].casefold() == word
                            and not _glued_in_a_word(text, a, base, True)):
                        continue
                    b = base
                if text[b:b + 1].isdigit() and (a, b) in numbered_label_spans(text):
                    continue   # Name1 .. Name4 on lines of their own: speaker labels (ask 2026-12-07-tcp-7zmx-1)
                if not taken(a, b):
                    (guarded if self.guarded.get(word) else out).append(
                        Span(a, b, key[0], "L:%s:%s" % (key[0], key[1])))
        for rx, key, any_case, low in self.short_res:
            for m in rx.finditer(text):
                initial = bool(m.group("initial"))
                if not any_case and not initial and not m.group(0)[:1].isupper():
                    # inside an identifier (a hyphen, an underscore or a digit next to it) any case counts
                    around = text[max(0, m.start() - 1):m.end() + 1]
                    if not re.search(r"[-_\d]", around):
                        continue
                if initial and m.group(0)[:1].isupper() and m.group(0)[1:2].islower():
                    continue   # "Azrbl" capitalised with an initial is another word, not initial plus surname
                if self.guarded.get(low) and not m.group(0)[:1].isupper():
                    continue   # max_cu, max in prose: a known word in lower case is that word
                if m.group(0).casefold() != low and _dictionary_word(m.group(0)):
                    continue   # a short form and an s that make a word of the lists (This) are that word
                if not taken(m.start(), m.end()):
                    (guarded if self.guarded.get(low) else out).append(
                        Span(m.start(), m.end(), key[0], "L:%s:%s" % key))
        for rx, key in self.cyr_res:
            for m in rx.finditer(text):
                if not taken(m.start(), m.end()):
                    out.append(Span(m.start(), m.end(), key[0], "L:%s:%s" % key))
        if self.login_rx is not None:
            have = [(s.start, s.end) for s in out + guarded]
            for m in self.login_rx.finditer(text):
                key, low = self.login_keys[m.group("v").casefold()]
                a, b = m.start(), m.end()
                if m.group("i"):
                    if not (m.group(0).islower() or m.group(0).isupper()):
                        continue   # Azrbl with a capital is another word, not an initial and a surname
                elif m.group("v").casefold() == low and (self.glue.get(low) or _CYRILLIC_RE.match(low)
                                                         or not _glued_in_a_word(text, a, b, False)):
                    continue   # the form as learned: the matcher above has it, or the Russian endings do
                if any(a < y and x < b for x, y in have) or taken(a, b):
                    continue
                out.append(Span(a, b, key[0], "L:%s:%s" % key))
        for short, key in self.short.items():
            # as written and as a word of its own: a hyphen or a digit may follow (NAME-APP01), a letter never
            for m in re.finditer(r"(?<![^\W_])%s(?![^\W\d_])" % re.escape(short), text):
                if text[m.end():m.end() + 1].isdigit() and (m.start(), m.end()) in numbered_label_spans(text):
                    continue   # ABC1 .. ABC4 on lines of their own: labels, not the company (ask 2026-12-07-tcp-7zmx-1)
                if not taken(m.start(), m.end()):
                    out.append(Span(m.start(), m.end(), key[0], "L:%s:%s" % key))
        if guarded:
            names = sorted(out + guarded, key=lambda s: s.start)
            for s in guarded:
                if not _opening_position(text, s.start, s.end) or _stands_as_name(text, s, names, taken):
                    out.append(s)
        return out

    def key_of_word(self, word: str) -> tuple[str, str] | None:
        """The token key of one word that stands alone, with no text around it (a piece of a path, G6): the learned
        form it is, with or without an ending, in any case; a known word that is a name here (Klein) only
        capitalised. No neighbour rule: the caller has cut the word out at its borders."""
        self.build()
        low = self._word_of(word.casefold())
        if low not in self.guarded:   # never learned, or a common word of the run that `build` dropped
            return None
        if self.guarded[low] and not word[:1].isupper():
            return None
        if low != word.casefold() and _dictionary_word(word):
            return None
        return self.words[low][1]

    def _word_of(self, low_key: str) -> str:
        """The learned word a matched form (with its ending) comes from."""
        if low_key in self.words:
            return low_key
        for ending in sorted(_LATIN_ENDINGS, key=len, reverse=True):
            e = re.sub(r"[^\w]", "", ending)
            if e and low_key.endswith(e) and low_key[:-len(e)] in self.words:
                return low_key[:-len(e)]
        return low_key

    def skeletons(self) -> set[str]:
        return {skeleton(w) for w, _ in self.words.values() if _letters(w) >= 5 and not self._common(w.casefold())}


_SHORT_MIN, _SHORT_MAX = 3, 6
_BRACKET_SHORT_RE = re.compile(r"[ \t]*\((?:(?:kurz|im Folgenden|nachfolgend|hereinafter|in short)[:,]?[ \t]*)?"
                               r"[\"„“”'‚‘’]?([A-ZÄÖÜ][A-ZÄÖÜ0-9]{2,5})[\"„“”'‚‘’]?\)")
"""A short form in capitals in brackets right after a company: Company Name GmbH (CNG), (kurz: CNG)."""

_OPENING_MARKS = " \t*_#>\"'“„«([-–•"


_ABBREVIATION_WORDS = _ABBREVIATIONS | frozenset(("max", "min", "mind", "gem", "lt", "geb", "verh", "jun", "sen"))
"""A known word that a dot after it makes an abbreviation (Max. Output, Min. Laufzeit); any other word before a dot
ends a sentence (C-37)."""


def _opening_position(text: str, a: int, b: int) -> bool:
    """A place where a known word stands capitalised as a word, not as a name (B-117): before the dot of an
    abbreviation of the list (Max. Output TPM), inside an identifier (Max_concurrency), at the start of the text, a line, a
    sentence or a table cell (a pipe, a tab or the wide gap of a pdftotext column before it), markup, bullets and
    quotes aside."""
    if text[b:b + 1] == "_" or text[a - 1:a] == "_":
        return True   # Max_concurrency: a piece of an identifier
    if text[b:b + 1] == "." and text[a:b].casefold() in _ABBREVIATION_WORDS:
        return True   # Max. Output TPM: an abbreviation; "Wir warten auf Klein." ends a sentence (C-37)
    before = text[max(0, a - 200):a]
    if before.endswith(("\t", "  ")):
        return True
    rest = before.rstrip(_OPENING_MARKS)
    return not rest or rest[-1] in "\n|.!?:;"


def _stands_as_name(text: str, span: Span, names: list[Span], taken) -> bool:
    """A title before the form, or another wiped name (a learned form or a candidate) right before or after it."""
    prev = re.search(r"([^\s]+)[ \t]+$", text[max(0, span.start - 40):span.start])
    if prev and prev.group(1).casefold().strip(".,:;") in _TITLE_WORDS | _TITLES_EXTRA:
        return True
    left = re.search(r"[ \t]+$", text[max(0, span.start - 40):span.start])
    right = re.match(r"[ \t]+", text[span.end:span.end + 40])
    for s in names:
        if s is span:
            continue
        if left and s.end == span.start - len(left.group(0)) or right and s.start == span.end + len(right.group(0)):
            return True
    if left:
        e = span.start - len(left.group(0))
        if e > 0 and taken(e - 1, e):
            return True
    if right:
        st = span.end + len(right.group(0))
        if st < len(text) and taken(st, st + 1):
            return True
    return False


_RU_TITLES = frozenset(("г-н", "г-на", "г-ну", "г-ном", "г-не", "г-жа", "г-жи", "г-же", "г-жу", "г-жой", "господин",
                        "господина", "господину", "господином", "господине", "господа", "госпожа", "госпожи", "госпоже",
                        "госпожу", "госпожой", "уважаемый", "уважаемая", "уважаемые", "уважаемого", "уважаемому",
                        "уважаемым", "уважаемой", "уважаемую", "товарищ", "товарища", "тов", "коллега", "коллеге"))
_TITLES_EXTRA = _RU_TITLES | frozenset(("ing", "mag", "dipl-ing", "mx", "sir", "hr", "hrn",
                           "fr", "frl", "fam", "herren", "damen", "med", "rer", "nat", "jur", "phil", "oec", "pol",
                           "habil", "kfm", "kffr", "inform", "wirt", "päd", "theol", "vet", "dent", "pharm", "psych",
                           "ba", "ma", "msc", "bsc", "mba", "llm", "phd", "dipl-kfm", "dipl-inf", "dipl-wirt"))


# the names of the later families this one calls; they import this module, so these come after its own
from awb.intake.wipe.runstate import _CORPUS, keep_key  # noqa: E402
from awb.intake.wipe import runstate as _runstate  # noqa: E402  (bind rebinds _RUN_EXEMPT there)
