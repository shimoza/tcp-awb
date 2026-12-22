"""The names of a talk: the transcript of a meeting or a call, typed or made by a speech recognition (the polish of
2026-12-14, measured on 60 invented transcripts in German, English, Russian and mixed).

A talk names people and companies by one word that no list holds, without a title and without a legal form (der
Vrelkam, bei Zrbltech, от Врелкама). In a document a capitalised word nobody knows is often a product or a term, so
the rules of `proposed.py` ask for more; in a talk it is nearly always a name, and a name that stays costs more than a
word that goes. The rules of this module read a talk only (`is_talk`), except the legend of initials, the lower-case
title, the spoken domain and the speaker a tool wraps at the start of a line, which carry their own proof.

Fix 6 of the UX review of 2026-12-18 (the shapes a speech to text gives a name, calibration/redteam/wipe/
cases_speech.py): a short call counts as a recording, a recording gives up a surname with a possessive, with a hyphen
or of four letters where only a person stands, a talk with capitals a name the tool left in lower case after a cue,
a Russian talk a German name in Cyrillic at the start of a sentence, in Latin letters and with a Russian ending."""

from __future__ import annotations

import functools
import re

from awb import words
from awb.intake.wipe.basic import _opening
from awb.intake.wipe.lexicon import (_COMMON_WORDS, _COMPOUND_HEADS, _FIRST_NAMES, _FUNCTION_WORDS, _GERMAN_FUNCTION,
                                     _GERMAN_KNOWN, _GERMAN_LOCAL, _NAME_TAILS, _NEUTRAL_LABELS, _ROLE_WORDS,
                                     _TITLE_WORDS, _dictionary_word, _german_text, _known_word, _role_shape, _speech_shaped,
                                     _technical_word)

TALK_WORDS = words.talk_words()
"""The everyday words of rules/talk-words.txt."""
_LINKS = ("", "s", "es", "n", "en", "er", "e")
_RU_ENDINGS = ("ами", "ями", "ого", "его", "ому", "ему", "ой", "ей", "ом", "ем", "ам", "ям", "ах", "ях", "ов", "ев", "ую",
               "ые", "ие", "ых", "их", "а", "я", "у", "ю", "е", "ы", "и", "о")

_STAMP_LINE_RE = re.compile(r"(?m)^[^\n]{0,60}?(?<!\d)\d{1,2}:\d{2}(?::\d{2})?(?:[.,]\d{1,3})?(?!\d)"
                            r"|^[^\n]{0,60}?\d{1,3} (?:Minuten?|minutes?) \d{1,2} (?:Sekunden?|seconds?)[ \t]*$")
_SPOKEN_WORDS = frozenset("""ich wir du ihr ja nein also okay ok genau halt mal ne nee ach äh ähm hm mhm naja moin danke
bitte haha gut stimmt eh i you we yeah yes no okay so um uh right well sure thanks hi hello fine let's i'm it's that's
don't да нет ну так я мы вы ты вот угу ага ладно хорошо спасибо понял понятно нам вам это есть ха алло слушайте
окей""".split())
_MINUTES_RE = re.compile(r"(?im)^[ \t*#_|-]*(?:tn|teilnehmer(?:innen)?|teilnehmende|anwesend|attendees|present|participants|"
                         r"участники|присутствовали|были|кто|dabei|in[ ]the[ ]room)[*_ \t]*(?::|$)")
_WORD_RE = re.compile(r"[^\W\d_]+(?:['’][^\W\d_]+)?")
_TALK_MIN_WORDS, _TALK_KINDS = 40, 4
_TALK_STAMPED, _TALK_PLAIN = 0.015, 0.05


@functools.lru_cache(maxsize=64)
def is_talk(text: str) -> bool:
    """The words of people who speak to each other (ich, wir, ja, also, yeah, we, ну, вот) are 15 in 1000 of a text
    with four time stamps at its lines or more, 5 in 100 of any other text. Minutes that name who was there are a talk too."""
    if _recording(text):
        return True
    if _MINUTES_RE.search(text[:2000]):
        return True
    words = [w.casefold().replace("’", "'") for w in _WORD_RE.findall(text[:200_000])]
    if len(words) < _TALK_MIN_WORDS:
        return False
    share = sum(w in _SPOKEN_WORDS for w in words) / len(words)
    kinds = len({w for w in words if w in _SPOKEN_WORDS})
    stamped = sum(1 for _ in zip(_STAMP_LINE_RE.finditer(text), range(4))) == 4
    if stamped:
        return share >= _TALK_STAMPED and kinds >= 2
    return share >= _TALK_PLAIN and kinds >= _TALK_KINDS


_UPPER = "A-ZÄÖÜÀÂÁÃÇÉÈÊËÍÎÏÑÓÔÕÚÛÝĄĆĘŁŃŚŹŻČĎŇŘŠŤŮŽĞİŞŐŰ"
_LOWER = "a-zäöüßàâáãçéèêëíîïñóôõúûýąćęłńśźżčďěňřšťůžğışőű"
_CAP_RE = re.compile(r"(?<![\w.@/\\&+#-])(?P<v>[%s][%s'’]{2,}(?:-[%s][%s]{2,})*)(?![\w@/\\+#]|\.\w|-\w)"
                     % (_UPPER, _LOWER, _UPPER, _LOWER))
_CAP_RU_RE = re.compile(r"(?<![\w.@/\\&+#-])(?P<v>[А-ЯЁ][а-яё]{2,}(?:-[А-ЯЁа-яё][а-яё]+)*)(?![\w@/\\+#]|\.\w|-\w)")


_SHORT_CALL_WORDS, _SHORT_CALL_SHARE, _SHORT_CALL_KINDS = 15, 0.15, 4


def _recording(text: str) -> bool:
    """The running text of a phone recorder: 60 words and more, hardly a capital and hardly a mark. A short call of
    15 words and more counts when 15 in 100 of its words are words of people who speak to each other, four of them
    or more (да привет слышно меня ... ну всё тогда пока; fix 6 of the UX review of 2026-12-18)."""
    words = len(re.findall(r"[^\W\d_]{2,}", text))
    if words < _SHORT_CALL_WORDS or not _small_letters(text) or len(re.findall(r"[^\w\s'’-]", text)) > 0.02 * words:
        return False
    if words >= 60:
        return True
    said = [w.casefold() for w in _WORD_RE.findall(text)]
    spoken = [w for w in said if w in _SPOKEN_WORDS]
    return len(spoken) >= _SHORT_CALL_SHARE * len(said) and len(set(spoken)) >= _SHORT_CALL_KINDS


@functools.lru_cache(maxsize=1)
def _german_forms() -> frozenset[str]:
    """Every form of the German dictionary the long list of this host or laptop carries for a talk."""
    from awb import dewords

    return dewords.load_talk()


@functools.lru_cache(maxsize=1)
def _russian_words():
    """The Russian dictionary of the same file (hunspell-ru), empty where it was built without one."""
    from awb import dewords

    return dewords.load_russian()


def _german_part(low: str) -> bool:
    return (low in _GERMAN_LOCAL or low in _GERMAN_KNOWN or low in TALK_WORDS or low in _COMPOUND_HEADS
            or low in _COMMON_WORDS or low in _german_forms())


@functools.lru_cache(maxsize=8192)
def _compound(low: str) -> bool:
    """A German compound of two words (glasfaser, kassenhersteller). The second one is never the tail of a surname or a
    place (erlenbrück, lindemann), which the German lists leave out for that reason."""
    for i in range(3, len(low) - 3):
        tail = low[i:]
        if tail in _NAME_TAILS or not _tail_word(tail):
            continue
        head = low[:i]
        if any(head.endswith(k) and len(head) - len(k) >= 3 and _german_part(head[:len(head) - len(k)]) for k in _LINKS):
            return True
        if len(head) >= 7 and _two_parts(head):
            return True   # notstrom + aggregat: the head is two words itself, its second one free (strom)
    return False


def _two_parts(low: str) -> bool:
    """Two German words in a row, as the head of a compound: the second one may be the tail of a surname there."""
    return any(_german_part(low[:i]) and _german_part(low[i:]) for i in range(3, len(low) - 2))


def _tail_word(tail: str) -> bool:
    """The last part of a compound: a word of the lists, also in a case form (Netzwerkabläufen, Betriebsabgleichs:
    the dative plural or the genitive of a word of the list, B-143), never in a form of the tail of a surname."""
    def listed(w: str) -> bool:
        return (w in _GERMAN_LOCAL or w in _GERMAN_KNOWN or w in TALK_WORDS or w in _COMPOUND_HEADS
                or w in _german_forms())

    if listed(tail):
        return True
    return any(tail.endswith(e) and len(tail) - len(e) >= 4 and listed(tail[:-len(e)]) and tail[:-len(e)] not in _NAME_TAILS
               for e in _CASE_ENDINGS)


_CASE_ENDINGS = ("ern", "en", "es", "er", "e", "n", "s")


def _plain_russian(low: str, dictionary: bool = False) -> bool:
    """A Russian word of the lists, in any case form; with `dictionary` also one of the Russian dictionary. A word
    with a capital is never asked there: a surname or a village is often a word too (Бондарь, Устье)."""
    if low in TALK_WORDS or _known_word(low) or dictionary and all(w in _russian_words() for w in low.split("-")):
        return True
    for e in _RU_ENDINGS:
        if low.endswith(e) and len(low) - len(e) >= 3:
            stem = low[:-len(e)]
            if any(stem + x in TALK_WORDS or _known_word(stem + x) for x in ("", "а", "я", "о", "е", "ь", "й", "ый", "ий")):
                return True
    return False


def everyday_word(low: str) -> bool:
    """A word of spoken language of the list, or a form of the German dictionary: learned from a name it stands in
    (Frau Anders), it is matched with a capital only."""
    return low in TALK_WORDS or low in _german_forms()


_ASKS_RE = re.compile(r"[ \t]+(?:you|we|i|they|he|she|it|anyone|somebody|someone|the|this|that)(?!\w)", re.I)


def trim_everyday(text: str, a: int, b: int) -> tuple[int, int] | None:
    """The span of a name without the everyday words of rules/talk-words.txt at its ends (Если Врелков, Vrelkam
    Latein); None when nothing else is in it, or for "Can" and "Will" before a pronoun (Can you hear me?)."""
    spans = [(a + m.start(), a + m.end()) for m in re.finditer(r"[^\W\d_][\w'’-]*\.?", text[a:b])]

    def word(i: int) -> str:
        return text[spans[i][0]:spans[i][1]].strip(".").casefold()

    def everyday(i: int) -> bool:
        return word(i) in TALK_WORDS and word(i) not in _FIRST_NAMES

    if not spans:
        return a, b
    i, j = 0, len(spans)
    while i < j and everyday(i):
        i += 1
    while i < j and everyday(j - 1):
        j -= 1
    if i == j or (j - i == 1 and word(i) in ("can", "will") and _ASKS_RE.match(text, spans[i][1])):
        return None
    return (a if i == 0 else spans[i][0]), (b if j == len(spans) else spans[j - 1][1])


def _plain(word: str) -> bool:
    low = word.casefold()
    return low in TALK_WORDS or low in _german_forms() or _compound(low)


def _open(text: str, a: int) -> bool:
    """The word opens a line, a sentence, a quotation or what a speaker says: its capital tells nothing."""
    before = text[max(0, a - 40):a].rstrip(" \t\"'«„“”»*_([")
    return not before or before[-1] in "\n.!?:;…|>]-–—" or _opening(text, a)


def _unknown_words(text: str, blocked) -> list[tuple[int, int, str]]:
    """A capitalised word inside a sentence that no list knows. A Russian text capitalises names only."""
    from awb.intake.wipe.proposed import _text_lows, _unknown_name

    out = []
    lows = _text_lows(text)
    german = _german_text(text)
    for m in _CAP_RE.finditer(text):
        a, b = m.span("v")
        if blocked.hit(a, b) or not all(_unknown_name(w, lows, least=3) and not _plain(w) for w in m.group("v").split("-")):
            continue
        if _open(text, a) and (len(m.group("v")) < 5 or german and (not _GERMAN_LOCAL or _inflected(m.group("v").casefold()))
                               or not german and _inflected(m.group("v").casefold())):
            continue   # the capital of a sentence: only a word that is no form of a known one either
        out.append((a, b, "unknown"))
    for m in _BEFORE_HYPHEN_RE.finditer(text):
        a, b = m.span("v")
        if (not blocked.hit(a, b) and _unknown_name(m.group("v"), lows) and not _plain(m.group("v"))
                and (_known_word(m.group("h")) or _plain(m.group("h")))):
            out.append((a, b, "unknown"))
    for m in _LATIN_RU_ENDING_RE.finditer(text):   # у Vrelkamа, напишем Kwiddelу
        a, b = m.span("v")
        if not blocked.hit(a, b) and _unknown_name(m.group("v"), lows, least=3) and not _plain(m.group("v")):
            out.append((a, b, "unknown"))
    small = set(re.findall(r"(?<!\w)[а-яё]{3,}(?!\w)", text))
    stems, opening = set(), []
    for m in _CAP_RU_RE.finditer(text):
        a, b = m.span("v")
        low = m.group("v").casefold()
        if blocked.hit(a, b) or low in small or _plain_russian(low):
            continue
        if _open(text, a):
            opening.append((a, b, low))
        else:
            out.append((a, b, "unknown"))
            stems.add(_stem(low))
    russian = _russian_words()
    out += [(a, b, "unknown") for a, b, low in opening if _stem(low) in stems or _RU_SURNAME_RE.search(low)
            or russian and len(low) >= 4 and not _plain_russian(low, True)]
    # Врелков пишет: у Врелкова inside, or the shape of a surname, or a word the Russian dictionary does not hold
    # (Йонас сказал, Квиддель не пришёл)
    return out


_LATIN_RU_ENDING_RE = re.compile(r"(?<![\w.@/\\&+#-])(?P<v>[A-ZÄÖÜ][a-zäöüß]{2,})(?=(?:ами|ом|ем|ой|ов|ам|а|у|е|ы|и|ю|я)(?![\w-]))")
"""A name in Latin letters with a Russian case ending written onto it (notes of a Russian speaker)."""
_BEFORE_HYPHEN_RE = re.compile(r"(?<![\w.@/\\&+#-])(?P<v>[A-ZÄÖÜ][a-zäöüß]{3,})(?=-(?P<h>[A-ZÄÖÜ][a-zäöüß]{3,})(?![\w-]))")


_RU_SURNAME_RE = re.compile(r"(?:[а-яё]{3,}(?:ов|ев|ёв|ова|ева|ёва|ский|ская|цкий|цкая|енко|швили|дзе)|[а-яё]{4,}(?:ин|ина|ян|чук))$")


def _stem(low: str) -> str:
    """A Russian word without its case ending; a short one stays whole."""
    for e in _RU_ENDINGS:
        if low.endswith(e) and len(low) - len(e) >= 4 and e not in ("ов", "ев"):
            return low[:-len(e)]
    return low


def _inflected(low: str) -> bool:
    """A form of a word of the lists, by its ending or its prefix: no name because it opens a sentence."""
    for e in ("s", "n", "en", "e", "er", "es", "em", "ing", "ed", "t", "st", "te", "ten", "est", "ly", "d"):
        if low.endswith(e) and len(low) - len(e) >= 3 and (
                _german_part(low[:-len(e)]) or _german_part(low[:-len(e)] + "en") or _german_part(low[:-len(e)] + "e")):
            return True
    return low.startswith(("ge", "un", "ver", "be", "zer", "ent", "über", "unter", "auf", "ab", "an", "aus", "ein"))


_PERSON_LEAD_RE = re.compile(r"(?<![\w-])(?:Herrn?|Frau|Hr\.|Fr\.|Dr\.|Prof\.|Pfarrer|Pfr\.|Schwester|Doktor|Opa|Mr\.?|Mrs\.?|"
                             r"Ms\.?|Mister|Miss|Доктор)[ \t\n]+(?:(?:Dr|Prof)\.[ \t]*)*"
                             r"(?P<v>(?:(?:von[ \t]+der|von|van|de)[ \t]+)?[A-ZÄÖÜА-ЯЁ][\w'’-]{2,})")


_PAIR_RE = re.compile(r"(?<![\w-])(?P<f>[A-ZÄÖÜА-ЯЁ][^\W\d_]{2,})[ \t\n](?=(?P<v>[A-ZÄÖÜА-ЯЁ][a-zäöüßа-яё]{2,})(?![\w-]))")


def _known_surnames(text: str, blocked) -> list[tuple[int, int, str]]:
    """The surname of a person the text names with a title or as a speaker with two names (Herr Schäfer, Jens Schäfer
    0:09), wherever it stands with a capital, also when it is a word of the language; and a common German surname that
    is no noun. A word of the language counts inside a sentence only."""
    from awb.dewords import SURNAMES
    from awb.intake.wipe.proposed import _LOWER_SURNAME_WORDS

    names, alone = set(), set()
    for m in _PERSON_LEAD_RE.finditer(text):
        last = m.group("v").split()[-1]
        if last.casefold() not in TALK_WORDS and not _role_shape(last.casefold()) and last.casefold() not in _TITLE_WORDS:
            names.add(last)
    for label in _labels(text):
        words = label.split()
        if len(words) >= 2:
            names.update(w.strip(",") for w in words if len(w.strip(",.")) >= 3 and not w.endswith("."))
        elif words and words[0].casefold() not in _FUNCTION_WORDS:
            alone.add(words[0])
    for m in _PAIR_RE.finditer(text):
        f, w = m.group("f"), m.group("v")
        if f.casefold() in _FIRST_NAMES and f.casefold() not in TALK_WORDS and not (
                w.casefold() in TALK_WORDS or _known_word(w) and _german_part(w.casefold()) or w.casefold() in _FUNCTION_WORDS):
            names.add(w)
    out = []
    for m in re.finditer(r"(?<![\w.@/\\&+#-])[A-ZÄÖÜА-ЯЁ][^\W\d_]{2,}(?![\w@/\\+#-]|\.\w)", text):
        w, (a, b) = m.group(0), m.span()
        low = w.casefold()
        common = low in SURNAMES and low not in _LOWER_SURNAME_WORDS and low not in TALK_WORDS
        if not (w in names or w in alone or common) or blocked.hit(a, b) or low in _TITLE_WORDS or low in _ROLE_WORDS:
            continue
        if _open(text, a) and w not in alone and (_dictionary_word(w) or _plain(w)):
            continue
        out.append((a, b, "person"))
    return out


def _lower_word(low: str) -> bool:
    """A word in lower case that some list knows, or a form of one."""
    return (_known_word(low) or _dictionary_word(low) or _technical_word(low) or low in _COMMON_WORDS or _plain(low)
            or _inflected(low) or _borrowed_verb(low))


def _borrowed_verb(low: str) -> bool:
    """An English verb with a German ending (deployen, mergen, gepusht is a form by its prefix already): its stem is
    a known word and no first name (jensen)."""
    for e in ("en", "n", "t", "st", "te", "ten", "et", "e"):
        stem = low[:-len(e)]
        if low.endswith(e) and len(stem) >= 4 and stem not in _FIRST_NAMES and (_known_word(stem) or _known_word(stem + "e")):
            return True
    return False


_LOWER_LONG_RE = re.compile(r"(?<![\w.@/'’-])(?P<v>[a-zäöüß]{5,})(?:(?=['’]s(?![\w'’-]))|(?![\w@/'’-]))")
_LOWER_HYPHEN_RE = re.compile(r"(?<![\w.@/'’-])(?P<v>[a-zäöüß]{4,}(?:-[a-zäöüß]{4,}){1,2})(?![\w@/'’-])")
_SAYS = (r"sagt|sagte|meint|meinte|weiß|wusste|kennt|fragt|fragte|schreibt|schrieb|schickt|said|says|told|asked|knows|"
         r"thinks|wrote|mentioned")
_DONE = (r"gesagt|gemeint|gefragt|geschrieben|geschickt|bestätigt|freigegeben|entschieden|erzählt|angerufen|gebaut|"
         r"geprüft|versprochen|zugesagt|abgesagt")
_SHORT = r"(?P<v>[a-zäöüß]{3,4})"
_REST = r"(?:[ \t]+[a-zäöüß]{2,5})?"
_SHORT_FRAMES = tuple(re.compile(r"(?<![\w.@/'’-])" + p + r"(?![\w@/'’-])") for p in (
    r"(?:der|die)[ \t]+%s%s[ \t]+(?:%s)" % (_SHORT, _REST, _DONE),                                 # hat der vrel kam gesagt
    r"(?:der|die)[ \t]+%s[ \t]+(?:hat|hatte)(?:[ \t]+[a-zäöüß]+){0,3}[ \t]+(?:%s)" % (_SHORT, _DONE),  # die zrbl hat das ...
    r"%s%s[ \t]+(?:who[ \t]+)?(?:%s)" % (_SHORT, _REST, _SAYS),                                    # vrel kam who said
    r"(?:frag|fragt|fragen|ask|tell)(?:[ \t]+(?:mal|da|doch|bitte|den|die|dem))*[ \t]+%s" % _SHORT,
))
"""The places of a person in a recording without capitals, for a surname of three or four letters or the first piece
of one a speech to text split (zrbl, vrel kam): a word that short reads like an acronym everywhere else (vpn, elb)."""


def _lower_unknown_words(text: str, blocked) -> list[tuple[int, int, str]]:
    """In a talk without capitals: a word of five letters or more that no list knows, also with a possessive s
    (vrelkam's script), in German only where the long German list is there; two or three such words of four letters
    or more with a hyphen (ostrund-wenzmar); and a word of three or four letters no list knows where only a person
    stands (`_SHORT_FRAMES`). In a talk with capitals: `_lower_after_cue`."""
    if not _small_letters(text):
        return _lower_after_cue(text, blocked)
    letters = [c for c in text[:100_000] if c.isalpha()]
    if sum("а" <= c.lower() <= "я" for c in letters) > 0.8 * len(letters):
        return _lower_unknown_russian(text, blocked)
    german = _german_text(text)
    if german and not _german_forms():
        return []
    if not german and sum(c.isascii() for c in letters) < 0.95 * len(letters):
        return []
    return _lower_unknown_latin(text, blocked)


def _lower_unknown_latin(text: str, blocked) -> list[tuple[int, int, str]]:
    out = [(*m.span("v"), "unknown") for m in _LOWER_LONG_RE.finditer(text)
           if not _lower_word(m.group("v")) and not blocked.hit(*m.span("v"))]
    out += [(*m.span("v"), "unknown") for m in _LOWER_HYPHEN_RE.finditer(text)
            if not any(_lower_word(w) or w in _FIRST_NAMES for w in m.group("v").split("-")) and not blocked.hit(*m.span("v"))]
    for rx in _SHORT_FRAMES:
        for m in rx.finditer(text):
            v = m.group("v")
            if not _lower_word(v) and v not in _SPOKEN_WORDS and v not in _FUNCTION_WORDS and not blocked.hit(*m.span("v")):
                out.append((*m.span("v"), "person"))
    return out


_CUE_DE_RE = re.compile(r"(?<![\w-])(?i:der|die|den|dem|vom|beim|mit|von|bei|für|und|oder|mal|doch|auch)[ \t]+"
                        r"(?P<v>[a-zäöüß]{5,})(?![\w@/'’-])(?![ \t]+[A-ZÄÖÜ])")
_CUE_EN_RE = re.compile(r"(?<![\w-])(?i:ask|tell|told|with|to|from|by|and|thanks)[ \t]+(?P<v>[a-z]{5,})"
                        r"(?:(?=['’]s(?![\w'’-]))|(?![\w@/'’-]))")


def _lower_after_cue(text: str, blocked) -> list[tuple[int, int, str]]:
    """In a talk with capitals: a word in lower case that no list knows, in German after an article, a preposition or
    a filler and not before a noun (das hat der vrelkam gesagt, mit vrelkam gesprochen, frag doch mal zdravimir), in
    English after a word that leads to a person (ask vrelkam, we talk to brinkhove): a speech to text gives a name it
    does not know no capital. In German only where the long German list is there."""
    if _german_text(text):
        rx = _CUE_DE_RE if _german_forms() else None
    else:
        letters = [c for c in text[:100_000] if c.isalpha()]
        rx = _CUE_EN_RE if sum(c.isascii() for c in letters) >= 0.95 * len(letters) else None
    if rx is None:
        return []
    return [(*m.span("v"), "unknown") for m in rx.finditer(text)
            if not _lower_word(m.group("v")) and not blocked.hit(*m.span("v"))]


_RU_LATIN_RE = re.compile(r"(?<![\w.@/'’-])(?P<v>[a-zäöüß]{5,})(?![\w@/'’-])")


def _lower_unknown_russian(text: str, blocked) -> list[tuple[int, int, str]]:
    """The same in a Russian recording (лицензии надо у врелкова спросить), only with the Russian dictionary; and a
    word in Latin letters that no list knows (спросим у wenzmar)."""
    out = [(*m.span("v"), "unknown") for m in _RU_LATIN_RE.finditer(text)
           if not _lower_word(m.group("v")) and not blocked.hit(*m.span("v"))]
    if not _russian_words():
        return out
    return out + [(*m.span("v"), "unknown") for m in re.finditer(r"(?<![\w.@/'’-])(?P<v>[а-яё]{4,}(?:-[а-яё]+)?)(?![\w@/'’-])", text)
                  if not _plain_russian(m.group("v"), True) and not _technical_word(m.group("v")) and not blocked.hit(*m.span("v"))]


_MONTH_NAMES = frozenset(("june", "april", "may", "august", "march", "juni", "juli", "jan"))


def _named_words(text: str, blocked) -> list[tuple[int, int, str]]:
    """A first name that is also a word (Will, Art), with a capital inside an English sentence."""
    if _german_text(text):
        return []
    return [(*m.span("v"), "person") for m in _CAP_RE.finditer(text)
            if m.group("v").casefold() in _FIRST_NAMES and m.group("v").casefold() not in ("can", "guy") and m.group("v").casefold() not in _MONTH_NAMES
            and not blocked.hit(*m.span("v")) and not _open(text, m.start("v"))]


_ADJECTIVE_NAMES = r"Lang|Lange|Klein|Gross|Groß|Kurz|Jung|Stark|Braun|Schwarz|Weiß|Weiss|Roth|Krug"
_ARTICLE_NAME_RE = re.compile(r"(?<![\w-])(?:der|den|dem|die|vom|beim|zum)[ \t]+(?P<v>(?i:%s))(?=[ \t]+[a-zäöüß]|[ \t]*"
                              r"[,.?!])(?<=[a-zß])" % _ADJECTIVE_NAMES)


def _article_names(text: str, blocked) -> list[tuple[int, int, str]]:
    """"der Lang kommt später": an adjective with a capital after an article and before a word in lower case."""
    return [(*m.span("v"), "person") for m in _ARTICLE_NAME_RE.finditer(text)
            if m.group("v")[:1].isupper() and not blocked.hit(*m.span("v"))]


_LABEL_LINE_RE = re.compile(
    r"(?m)^[ \t*_]*(?:(?:\d{1,2}:)?\d{1,2}:\d{2}[ \t]+(?P<v>[^\W\d_][^\n:\t\d<>\[\]]{1,50}?)"
    r"|(?P<w>[^\W\d_][^\n:\t\d<>\[\]]{1,50}?)[*_]*[ \t]+(?:\d{1,2}:)?\d{1,2}:\d{2})[ \t*_]*\r?$")


def _labels(text: str) -> list[str]:
    """The speakers of the lines that hold a name and a time only."""
    return [m.group("v") or m.group("w") for m in _LABEL_LINE_RE.finditer(text)
            if all(w[:1].isupper() for w in _WORD_RE.findall(m.group("v") or m.group("w")))
            and not any(w.casefold() in _NEUTRAL_LABELS or w.casefold() in _ROLE_WORDS
                        for w in _WORD_RE.findall(m.group("v") or m.group("w")))]


def _label_lines(text: str, blocked) -> list[tuple[int, int, str]]:
    """The speaker of a line that holds a name and a time only, when the same label stands on two such lines: also a
    name whose words are known (Summer) and a surname in front (Lang, Dieter)."""
    found: dict[str, list[tuple[int, int]]] = {}
    for m in _LABEL_LINE_RE.finditer(text):
        g = "v" if m.group("v") else "w"
        words = _WORD_RE.findall(m.group(g))
        lows = [w.casefold() for w in words]
        if (not 1 <= len(words) <= 4 or not all(w[:1].isupper() for w in words) or any(w in _NEUTRAL_LABELS for w in lows)
                or any(w in _ROLE_WORDS or _role_shape(w) for w in lows)):
            continue
        found.setdefault(" ".join(lows), []).append(m.span(g))
    return [(a, b, "person") for spans in found.values() if len(spans) >= 2 for a, b in spans if not blocked.hit(a, b)]


_SHORT_CALLS = r"Кать|Серёж|Сереж|Саш|Тань|Лен|Дим|Вась|Петь|Маш|Наташ|Юль|Оль|Андрюш|Вань|Коль|Толь|Миш|Паш|Лёш|Леш|" \
               r"Надь|Насть|Свет|Вик|Галь|Вов|Жень|Ром|Ань|Ир|Лёнь|Гош|Борь"
_SHORT_CALL_RE = re.compile(r"(?<![\w-])(?P<v>%s)(?=[ \t]*[,!?]|[ \t]+(?:ты|а|запиши|скажи|смотри|слушай|можешь)(?!\w))"
                            % _SHORT_CALLS)


def _short_calls(text: str, blocked) -> list[tuple[int, int, str]]:
    """The short form a Russian calls somebody by (Кать, ты здесь?)."""
    return [(*m.span("v"), "person") for m in _SHORT_CALL_RE.finditer(text) if not blocked.hit(*m.span("v"))]


_LOWER_TITLE_RE = re.compile(r"(?<![\w-])(?:herr|herrn|frau|doktor|pfarrer|schwester|opa|mister|mr|mrs|ms|miss)[ \t]+"
                             r"(?P<v>(?:(?:von[ \t]+der|von[ \t]+dem|von|van|zu|de)[ \t]+)?[a-zäöüß]{3,}(?:-[a-zäöüß]{3,})?)(?![\w-])")
_NO_NAME_AFTER_TITLE = frozenset("""doktor professor kollege kollegin und oder die der das den dem wie was wer ist war hat
hatte sagt sagte meint meinte macht kommt geht wird will kann soll muss heute morgen gestern immer auch noch schon aber
dann also hier dort dazu bitte danke nicht kein keine mein meine dein ihre ihr sein seine direkt selbst selber ruft
schreibt schickt weiß kennt möchte wollte konnte sollte musste braucht bekommt leitet chairman chairwoman president
speaker""".split())


def _lower_titles(text: str, blocked) -> list[tuple[int, int, str]]:
    """A word after a title in a text without capitals, also a word of the language (frau schatz, herr bäcker, frau
    von der heide)."""
    out = []
    for m in _LOWER_TITLE_RE.finditer(text):
        last = m.group("v").split()[-1]
        if last in _FIRST_NAMES:
            continue   # herr jonas vrelkam: the rule of names in lower case takes the surname too
        if (last in _NO_NAME_AFTER_TITLE or last in _FUNCTION_WORDS or last in _GERMAN_FUNCTION or last in _TITLE_WORDS
                or last in _ROLE_WORDS or _role_shape(last) or blocked.hit(*m.span("v"))):
            continue
        out.append((*m.span("v"), "person"))
    return out


_SPOKEN_DOMAIN_RE = re.compile(r"(?i)(?<![\w-])(?:at|ät|bei|klammeraffe|собака|эт)[ \t\n]+(?P<v>[^\W\d_][\w-]{2,})[ \t\n]+"
                               r"(?:dot|punkt|точка)[ \t\n]+(?:de|com|net|org|eu|io|example|ru|ру|ком|рф)(?![\w-])")
_SPOKEN_LOCAL_RE = re.compile(r"(?i)(?<![\w-])(?P<v>[^\W\d_]{1,20}[ \t\n]+(?:dot|punkt|точка)[ \t\n]+[^\W\d_]{3,}|"
                              r"[a-z][a-z.]{3,})[ \t\n,]+(?:at|ät|klammeraffe|собака)[ \t\n]+(?=[^\W\d_][\w-]+[ \t\n]+"
                              r"(?:dot|punkt|точка)[ \t\n])")
_MAILBOXES = frozenset("info kontakt mail post office support service admin vertrieb einkauf bewerbung rechnung buchhaltung "
                       "look works working arbeitet".split())
_PROVIDERS = frozenset("gmail gmx web outlook hotmail yahoo icloud mail yandex posteo джимейл яндекс мейл".split())


def _spoken_addresses(text: str, blocked) -> list[tuple[int, int, str]]:
    """The two sides of a mail address said in words (b punkt X at Y punkt de, a собака Y точка ру)."""
    out = [(*m.span("v"), "company") for m in _SPOKEN_DOMAIN_RE.finditer(text)
           if m.group("v").casefold() not in _PROVIDERS and not blocked.hit(*m.span("v"))]
    out += [(*m.span("v"), "person") for m in _SPOKEN_LOCAL_RE.finditer(text) if not blocked.hit(*m.span("v"))
            and (not _known_word(_WORD_RE.findall(m.group("v"))[-1]) or " " in m.group("v").strip()
                 or _german_text(text) and m.group("v").casefold() not in _MAILBOXES)]
    return out


_LEGEND_RE = re.compile(r"(?<![\w-])(?P<k>[A-ZÄÖÜ]{2,3})[ \t]*=[ \t]*(?P<v>[A-ZÄÖÜ][a-zäöüß]+(?:[ \t]+[A-ZÄÖÜ][a-zäöüß-]+){1,2})"
                        r"(?=[ \t]*(?:[,;)\n]|$))")


def _initials_legend(text: str, blocked) -> list[tuple[int, int, str]]:
    """"Kürzel: AV = Anna Vrelkam, ...": the initials fit the name, so both are the person wherever they stand."""
    out, keys = [], []
    for m in _LEGEND_RE.finditer(text):
        k, words = m.group("k"), m.group("v").split()
        if k[0] == words[0][0] and k[-1] in {words[-1][0], *words[-1][:2].upper()}:
            keys.append(k)
            if not blocked.hit(*m.span("v")):
                out.append((*m.span("v"), "person"))
    if len(keys) >= 2:
        for m in re.finditer(r"(?<![\w-])(?:%s)(?![\w-])" % "|".join(sorted(set(keys))), text):
            if not (getattr(blocked, "inner", None) or blocked).hit(*m.span()):   # AK is a vendor word too
                out.append((*m.span(), "person"))
    return out


_INITIALS_LINE_RE = re.compile(r"(?m)^[ \t]*(?P<v>[A-ZÄÖÜА-ЯЁ]{2,3}):[ \t]+(?P<said>\S[^\n]*)$")


def _initials_dialogue(text: str, blocked) -> list[tuple[int, int, str]]:
    """Two pairs of initials or more that speak in turn (TQ: ... TB: ...), each twice or more, on most lines of the
    text: persons, also a pair that is a unit elsewhere (TB)."""
    found: dict[str, list[tuple[int, int]]] = {}
    said: dict[str, bool] = {}
    for m in _INITIALS_LINE_RE.finditer(text):
        found.setdefault(m.group("v"), []).append(m.span("v"))
        said[m.group("v")] = said.get(m.group("v"), False) or _speech_shaped(m.group("said"))
    good = [k for k, v in found.items() if len(v) >= 2 and said[k]]
    lines = sum(1 for line in text.splitlines() if line.strip())
    if not good or not is_talk(text) and (len(good) < 2 or sum(len(found[k]) for k in good) * 2 < lines):
        return []
    inner = getattr(blocked, "inner", None) or blocked
    return [(a, b, "person") for k in good for a, b in found[k] if not inner.hit(a, b)]


_CALLED_RE = re.compile(r"(?i)(?<![\w-])(?:(?:calls?|called|call)[ \t]+(?:her|him|me|them)|nennen|nennt|genannt|"
                        r"höre?t?[ \t]+(?:auch[ \t]+)?auf|spitzname(?:[ \t]+ist)?|nickname(?:[ \t]+is)?|зовут|прозвали|зовём)"
                        r"(?:[ \t]+(?:hier|alle|alles|ihn|sie|mich|den|die|uns|just|its?|его|её|меня|все|у|нас|просто)){0,3}[ \t]+"
                        r"(?-i:(?P<v>[A-ZÄÖÜА-ЯЁ][^\W\d_]{1,}))(?![\w-])")


_WORD_FIRST_NAMES = frozenset(("will", "mark", "grace", "faith", "hope", "bill", "jack", "rob", "pat", "sue", "dawn", "rose",
                               "april", "june", "may", "max", "can", "ernst", "dev", "penny", "drew", "chase"))
"""First names that are words of a language: names after an introduction only (I'm Will, ich bin Can)."""
_INTRODUCED_RE = re.compile(r"(?i)(?<![\w'’-])(?:i['’]m|i am|this is|my name is|name['’]s|ich bin|hier ist|hier spricht|mein name ist|это)"
                            r"[ \t]+(?-i:(?P<v>[A-ZÄÖÜА-ЯЁ][^\W\d_]+))(?=[ \t]*(?:[,.;!?]|$|(?:from|von|из|here|speaking)\b))", re.M)


def _called(text: str, blocked) -> list[tuple[int, int, str]]:
    """What people call somebody (everyone calls her Marge, den nennen hier alle Hollo)."""
    return [(*m.span("v"), "person") for m in _CALLED_RE.finditer(text)
            if not blocked.hit(*m.span("v")) and m.group("v").casefold() not in TALK_WORDS and not m.group("v").isupper()
            and not _technical_word(m.group("v")) and m.group("v").casefold() not in _FUNCTION_WORDS] + [
        (*m.span("v"), "person") for m in _INTRODUCED_RE.finditer(text)   # I'm Will, I run the platform
        if m.group("v").casefold() in _FIRST_NAMES | _WORD_FIRST_NAMES and not m.group("v").isupper()]


_LOWER_AFTER_RE = re.compile(r"(?<![\w-])(?:der|die|den|dem|mit|von|vom|an|with|from|to|told|ask|and|und)[ \t]+"
                             r"(?P<v>[a-zäöüß]{3,})(?![\w-])")
_QUARTER_RE = re.compile(r"(?<![\w-])(?P<v>[a-zäöüß]{4,}-(?:süd|nord|ost|west|mitte)|"
                         r"[а-яё]{4,}-(?:северн|южн|восточн|западн)[а-яё]{2,3})(?![\w-])")


def _lower_places_and_firsts(text: str, blocked) -> list[tuple[int, int, str]]:
    """In a talk without capitals: a first name after an article or a preposition (der, mit, von) and a place with its
    quarter."""
    if not _small_letters(text):
        return []
    from awb.intake.wipe.proposed import _LOWER_NAME_WORDS

    out = [(*m.span("v"), "person") for m in _LOWER_AFTER_RE.finditer(text) if m.group("v") in _FIRST_NAMES
           and m.group("v") not in _LOWER_NAME_WORDS and m.group("v") not in TALK_WORDS and not blocked.hit(*m.span("v"))]
    return out + [(*m.span("v"), "unknown") for m in _QUARTER_RE.finditer(text) if not blocked.hit(*m.span("v"))
                  and not _known_word(m.group("v").split("-")[0])]


_WRAPPED_LABEL_RES = tuple(re.compile(r"(?m)^[ \t]*" + p + r"[ \t]+(?P<said>\S[^\n]*)$") for p in (
    r"\[(?P<l>[^\W\d_][^\]\[\n\d:<>/=]{1,40})\]",                                       # [Zdravimir] Gut so.
    r"<(?P<l>[^\W\d_][^<>\n\d:/=\[\]]{1,40})>",                                         # <jvrelkam> gut so
    r"\((?P<l>[^\W\d_][^()\n\d:,]{1,40}),?[ \t]+\d{1,2}:\d{2}(?::\d{2})?\)",            # (zdravimir, 00:09) gut so
    r"(?P<l>[A-ZÄÖÜА-ЯЁ][^\W\d_]+(?:[ \t][A-ZÄÖÜА-ЯЁ][^\W\d_]+){0,2})[ \t]+[-–—]",      # Zdravimir - Gut so.
))


def _wrapped_labels(text: str, blocked) -> list[tuple[int, int, str]]:
    """The speaker a tool wraps at the start of a line ([Zdravimir] Gut so., <jvrelkam> gut so, (zdravimir, 00:09)
    gut so, Zdravimir - Gut so.), when the label stands on two such lines and speaks: one to three capitalised
    words, one of them a first name or a word no list knows, or one word in lower case that no list knows.
    [Applause], [INFO], [main], <div> and Backup - are none."""
    from awb.intake.wipe.proposed import _SYSTEM_USERS, _name_shaped, _service_name
    from awb.intake.wipe.lexicon import _person_known

    found: dict[str, list[tuple[int, int]]] = {}
    said: dict[str, bool] = {}
    for rx in _WRAPPED_LABEL_RES:
        for m in rx.finditer(text):
            label = m.group("l").strip()
            words = label.split()
            lows = [w.casefold() for w in words]
            if (not 1 <= len(words) <= 3 or not all(_name_shaped(w) for w in words) or label.casefold() in _NEUTRAL_LABELS
                    or any(w in _NEUTRAL_LABELS or w in _ROLE_WORDS or _role_shape(w) for w in lows)):
                continue
            if all(w[:1].isupper() for w in words):
                if all(_person_known(w) or _dictionary_word(w) or _plain(w) or w.isupper() and len(w) <= 4 for w in words):
                    continue
            elif (len(words) != 1 or not label.islower() or len(label) < 4 or _known_word(label) or _dictionary_word(label)
                  or _technical_word(label) or label in _SYSTEM_USERS or _service_name(label) or _plain(label)):
                continue
            a = m.start("l") + len(m.group("l")) - len(m.group("l").lstrip())
            found.setdefault(" ".join(lows), []).append((a, a + len(label)))
            said[" ".join(lows)] = said.get(" ".join(lows), False) or _speech_shaped(m.group("said"))
    return [(a, b, "person") for k, spans in found.items() if len(spans) >= 2 and said[k]
            for a, b in spans if not blocked.hit(a, b)]


def _small_letters(text: str) -> bool:
    letters = [c for c in text[:100_000] if c.isalpha()]
    return bool(letters) and sum(c.isupper() for c in letters) <= 0.02 * len(letters)


def sure_candidates(text: str, blocked) -> list[tuple[int, int, str]]:
    """The names that carry their own proof: a legend of initials, a title, a spelled address, the label of a speaker
    that comes back."""
    out = _initials_legend(text, blocked) + _lower_titles(text, blocked) + _spoken_addresses(text, blocked)
    out += _initials_dialogue(text, blocked) + _wrapped_labels(text, blocked)
    return out + (_label_lines(text, blocked) + _called(text, blocked) if is_talk(text) else [])


def candidates(text: str, blocked) -> list[tuple[int, int, str]]:
    """The names the words of a talk give away, after every other rule."""
    if not is_talk(text):
        return []
    return (_named_words(text, blocked) + _article_names(text, blocked) + _known_surnames(text, blocked)
            + _short_calls(text, blocked) + _unknown_words(text, blocked) + _lower_unknown_words(text, blocked) + _lower_places_and_firsts(text, blocked))
