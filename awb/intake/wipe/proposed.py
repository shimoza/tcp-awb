"""The rules of proposed mode (DESIGN.md section 2 of presentations/names): labels, table columns, mail headers,
salutations, sign-offs, speakers, addresses, titles, initials, by-lines, identifiers, logins ... and the rule sets
that order them (PROPOSED_RULES). One family of the wipe rules (F1 step 8); the package text is
awb/intake/wipe/__init__.py.
"""
from __future__ import annotations

import functools
import re
from collections import Counter

from awb import codes, patterns
from awb import words as _word_lists
from awb.dewords import SURNAMES as _SURNAMES
from awb.intake.wipe.basic import (_ABBREVIATIONS, _ADJECTIVE_ENDINGS, _COMPANY_RE, _FORM_ALT, _FUNCTION_WORDS,
                                   _LOWER_SKIP, _MAIL_RE, _PERSON_LOCAL_RE,
                                   _SPACED_RE, _STOP_SINGLES, _TOKEN_RE, _WORD_RE, _company_candidates,
                                   _initial_candidates, _inverted_candidates, _label_candidates, _particle_candidates,
                                   _opening, _run_candidates, _spaced_candidates, _title_candidates)
from awb.intake.wipe.lexicon import WordAlternation, _quantity_abbreviation
from awb.intake.wipe.lexicon import _PRODUCT_FIRST_NAMES, _section_number_before
from awb.intake.wipe.lexicon import _GERMAN_ADJ, _GERMAN_KNOWN, _NAME_WORDS, _ORG_WORDS, _VENDOR_WORDS
from awb.intake.wipe.lexicon import (_FIRST_NAMES, _GENERIC_ADDRESSEES, _GENERIC_COMPANY_WORDS, _GERMAN_FUNCTION,
                                     _LEGAL_WORDS, _MONTHS_DAYS, _NEUTRAL_LABELS, _PARTICLE_WORDS, _ROLE_WORDS,
                                     _SECTION_WORDS, _SOURCE_PLATFORM_WORDS, _STANDARD_WORDS, _TITLE_WORDS, _UNIT_WORDS,
                                     _common_word, _compound_known, _dictionary_word, _generic_word, _known_word,
                                     _lettered_list, _letters, _noun_compound, _plain_value,
                                     _german_text, _org_word, _person_known, _role_shape, _speech_shaped,
                                     _product_inflection, _technical_word)
from awb.matcher import GLUE_AFFIXES, Span


# --------------------------------------------------------------------------- the rules of proposed mode

_TOKEN_RE = _TOKEN_RE
_WORD_RE = _WORD_RE
_CODE_RES = (
    codes.PLACEHOLDER_RE, codes.PROJECT_RE,
    re.compile(r"(?<![\w-])F-[A-Z2-7]{4}(?:\.\d+)*(?![\w-])"),
    re.compile(r"\[(?:(?:person|company|place|name)(?: \d+)?|owner)\]"),
)


def _token_spans(text: str) -> list[Span]:
    return [Span(m.start(), m.end(), "token") for rx in _CODE_RES for m in rx.finditer(text)]


def _value_words(text: str, a: int, b: int) -> list[tuple[int, int, str]]:
    return [(a + m.start(), a + m.end(), m.group(0)) for m in _TOKEN_RE.finditer(text[a:b])]


def _trim_generic(words: list[tuple[int, int, str]], extra=frozenset(), months: bool = True) -> list[tuple[int, int, str]]:
    """Drop titles, generic addressees, role words, function words and `extra` at both ends."""
    def drop(w: str) -> bool:
        low = w.casefold().strip(".,;:!?()[]\"'")
        if low in _FIRST_NAMES:
            return False
        return (low in _TITLE_WORDS or low in _GENERIC_ADDRESSEES or low in _FUNCTION_WORDS
                or low in _ROLE_WORDS or _role_shape(low) or low in extra or (months and low in _MONTHS_DAYS))
    while words and drop(words[0][2]):
        words = words[1:]
    while words and drop(words[-1][2]):
        words = words[:-1]
    return words


def _person_value(text: str, a: int, b: int, blocked, *, allow_lower: bool = False,
                  max_words: int = 4, vocabulary: bool = False, months: bool = True) -> tuple[int, int] | None:
    """The span of a person name inside text[a:b]: the words after titles, roles and generic addressees, at most
    `max_words`, blocked words (a registered form) and a parenthesised part cut off at the edges, none of the rest a
    generic word (or, with `vocabulary`, a known word that is no first name), a lower-case word only with
    allow_lower."""
    cut = re.search(r"[(\[<|]", text[a:b])
    if cut:
        b = a + cut.start()
    words = _trim_generic(_value_words(text, a, b), months=months)
    if any(_CAMEL_RE.search(w[2]) for w in words):
        return None
    while words and blocked.hit(words[0][0], words[0][1]):
        words = words[1:]
    while words and blocked.hit(words[-1][0], words[-1][1]):
        words = words[:-1]
    if not allow_lower:
        while words and not words[0][2][:1].isupper():
            words = words[1:]
        while words and not words[-1][2][:1].isupper():
            words = words[:-1]
        if any(not w[2][:1].isupper() for w in words):
            return None
    words = words[:max_words]
    if not words:
        return None
    if any(blocked.hit(w[0], w[1]) for w in words):
        return None
    known = _person_known if vocabulary else (lambda w: _generic_word(w, months=months))
    if vocabulary:
        n0 = len(words)
        while words and known(words[0][2]):
            words = words[1:]
        while words and known(words[-1][2]):
            words = words[:-1]
        if not words:
            return None
        if len(words) < n0 and len(words) == 1 and not (words[0][2].casefold() in _FIRST_NAMES
                                                       or (_name_shaped(words[0][2]) and not _known_word(words[0][2]))):
            return None   # "Fachbereich Logistik" minus the known words leaves no name
    if all(known(w[2]) for w in words):
        return None
    if any(c.isdigit() for w in words for c in w[2]):
        return None
    if all(known(w[2]) or w[2][:1].islower() and w[2].casefold() not in _FIRST_NAMES
           and (_letters(w[2]) < 3 or _dictionary_word(w[2])) for w in words):
        return None   # "That's it", "You're familiar": the words left in lower case are prose (B-117)
    if len(words) == 1 and (words[0][2].isupper() and len(words[0][2]) <= 5 or codes.is_code(words[0][2])):
        return None   # an acronym or a code is no one-word name
    return words[0][0], words[-1][1]


_GREETING = (r"(?:(?:sehr[ \t]+)?geehrte[rs]?|liebe[rs]?|hallo|hi|hey|hello|dear|moin|servus|grüß[ \t]+gott|"
             r"guten[ \t]+(?:morgen|tag|abend)|привет|здравствуйте|добрый[ \t]+(?:день|вечер)|доброе[ \t]+утро|"
             r"уважаем(?:ый|ая|ые)|доброго[ \t]+(?:времени[ \t]+суток|дня|утра|вечера)|приветствую|"
             r"bonjour|ciao|hola|good[ \t]+(?:morning|afternoon|evening))")
_SALUTATION_RE = re.compile(
    r"(?im)(?:^[ \t>*_-]*|,[ \t]*|\b(?:und|and)[ \t]+)" + _GREETING + r"[ \t,]+(?P<v>[^\n,!:;]{1,60}?)[ \t]*(?=[,!:;.]|[ \t]*$)")
_NAME_FIRST_GREETING_RE = re.compile(
    r"(?im)^[ \t>*_-]*(?P<v>[^\W\d_][\w'’-]*(?:[ \t]+[^\W\d_][\w'’-]*){0,2}),[ \t]*" + _GREETING + r"[ \t]*[,!.]*[ \t]*$")


def _salutation_candidates(text: str, blocked) -> list[tuple[int, int, str]]:
    out = []
    for rx in (_SALUTATION_RE, _NAME_FIRST_GREETING_RE):
        for m in rx.finditer(text):
            comma_form = rx is _SALUTATION_RE and text[m.start("v") - 2:m.start("v")].strip().endswith(",")
            value = text[m.start("v"):m.end("v")]
            if comma_form and not all(w[:1].isupper() for w in value.split()):
                continue   # "Привет, Veeam поставил": a sentence after the comma, not an addressee
            span = _person_value(text, m.start("v"), m.end("v"), blocked, allow_lower=not comma_form, max_words=3,
                                 months=False)
            if span:
                sw = text[span[0]:span[1]].split()
                if not any(w.casefold().strip(".,") in _TITLE_WORDS for w in value.split()) \
                        and all(_person_known(w) or _generic_word(w) or _org_word(w) for w in sw):
                    continue   # Hallo Netzwerkteam, Hallo Einkauf: a group, not a person
                out.append((span[0], span[1], "person"))
    return out


_CLOSING = (r"(?:mit[ \t]+(?:freundlichen|besten|herzlichen|lieben|sonnigen|freundlichem|bestem|herzlichem|liebem)[ \t]+gr(?:ü|ue|u)(?:ß|ss)(?:en|e)?|"
            r"(?:viele|beste|liebe|herzliche|freundliche|schöne|sonnige|sportliche|kollegiale)[ \t]+gr(?:ü|ue)(?:ß|ss)e|"
            r"(?:schönen|lieben|besten)[ \t]+gru(?:ß|ss)|gru(?:ß|ss)|gr(?:ü|ue)(?:ß|ss)e|lg|vg|mfg|hg|bg|vlg|glg|"
            r"best[ \t]+regards|kind[ \t]+regards|warm[ \t]+regards|warmest[ \t]+regards|regards|rgds|br|kr|best|"
            r"best[ \t]+wishes|all[ \t]+the[ \t]+best|take[ \t]+care|cheers|thanks|thx|thank[ \t]+you|many[ \t]+thanks|"
            r"thanks[ \t]+and[ \t]+regards|sincerely|yours[ \t]+(?:sincerely|faithfully|truly)|с[ \t]+уважением|"
            r"всего[ \t]+доброго|всего[ \t]+хорошего|всего[ \t]+наилучшего|с[ \t]+наилучшими[ \t]+пожеланиями|удачи|"
            r"хорошего[ \t]+(?:дня|вечера)|с[ \t]+благодарностью|искренне[ \t]+ваш(?:а)?|до[ \t]+связи|до[ \t]+встречи|"
            r"заранее[ \t]+спасибо|с[ \t]+уважением[ \t]+и[ \t]+наилучшими[ \t]+пожеланиями|cordialement|"
            r"bien[ \t]+à[ \t]+vous|saludos|un[ \t]+saludo|cordiali[ \t]+saluti)")
_CLOSING_RE = re.compile(
    r"(?im)^[ \t>*_-]*(?:(?:vielen[ \t]+dank|danke|thanks|thank[ \t]+you|спасибо)[ \t]*(?:und|and|,|и)?[ \t]*)?" + _CLOSING +
    r"(?![^\W\d_])(?:[ \t]*[/|,-][ \t]*" + _CLOSING + r"(?![^\W\d_]))?"
    r"(?:[ \t]+(?:aus|from|nach|из)[ \t]+(?P<place>[^\W\d_][\w'’-]*(?:[ \t]+[^\W\d_][\w'’-]*){0,2}))?"
    r"[ \t]*[,.!:]*[ \t]*(?P<same>[^\n]{0,80}?)[ \t]*$")
_SIGNER_PREFIX_RE = re.compile(r"(?i)^[ \t>*_-]*(?:i\.[ \t]?A\.|i\.[ \t]?V\.|ppa\.|gez\.|--|—)?[ \t]*")


def _signoff_candidates(text: str, blocked) -> list[tuple[int, int, str]]:
    out = []
    for m in _CLOSING_RE.finditer(text):
        if m.group("place"):
            a, b = m.start("place"), m.end("place")
            if not blocked.hit(a, b) and not all(_known_word(w) for w in text[a:b].split()):
                out.append((a, b, "place"))
        same = m.group("same")
        if same and same.strip():
            # the signer on the closing's line: capitalised words only (LG Tobias), never "und ein schönes Wochenende"
            if all(w[:1].isupper() or w.casefold() in _PARTICLE_WORDS for w in same.split()) and len(same.split()) <= 4:
                span = _person_value(text, m.start("same"), m.end("same"), blocked, allow_lower=False, max_words=4)
                if span and not any(c.isdigit() for c in text[span[0]:span[1]]):
                    out.append((span[0], span[1], "person"))
                continue
            if not re.search(r"[^\W\d_]", same.strip(" ,.!")):
                pass
            else:
                continue
        pos = m.end()
        seen = 0
        while pos < len(text) and seen < 4:
            nl = text.find("\n", pos)
            line_end = len(text) if nl < 0 else nl
            line = text[pos:line_end]
            nxt = line_end + 1
            if line.strip(" \t>*_-—") == "":
                pos = nxt
                seen += 1
                continue
            if re.fullmatch(r"[ \t>*_-]*\[(?:person|company|place|name)(?: \d+)?\][ \t,.]*", line):
                break   # the signer was wiped in an earlier pass; the role line below it stays
            seen += 1
            p = _SIGNER_PREFIX_RE.match(line)
            start = pos + (p.end() if p else 0)
            cut = len(line)
            for sep in ("|", ",", " / ", " - ", " – ", "(", "<", "@"):
                i = line.find(sep, p.end() if p else 0)
                if i >= 0:
                    cut = min(cut, i)
            # a company line (a legal form or a registered form) is not the signer: look one line further
            if _COMPANY_RE.search(line):
                pos = nxt
                continue
            line_words = text[start:pos + cut].split()
            lower_line = bool(line_words) and line_words[0][:1].islower()
            if lower_line and not (len(line_words) <= 2 and line_words[0].casefold().strip(".,") in _FIRST_NAMES):
                break   # "stage two of the plan": prose after a closing, no signer
            span = _person_value(text, start, pos + cut, blocked, allow_lower=lower_line, max_words=4)
            if span and not any(w.casefold().strip(".,") in _TITLE_WORDS for w in line_words) \
                    and all(_person_known(w) or _generic_word(w) or _org_word(w) for w in text[span[0]:span[1]].split()):
                span = None   # Das Projektteam, TCP Architekturteam: a team signs, not a person
            if span and not any(c.isdigit() for c in text[span[0]:span[1]]):
                out.append((span[0], span[1], "person"))
                break
            if blocked.hit(start, pos + cut):
                pos = nxt
                continue
            break
    return out


_HEADER_RE = re.compile(
    r"(?im)^[ \t>*_]*(?:from|von|to|an|cc|bcc|sender|absender|reply-to|antwort[ \t]+an|от[ \t]+кого|от|кому|копия|"
    r"скрытая[ \t]+копия|получатель|адресат|отправитель)"
    r"[ \t]*:[ \t]*[*_]*[ \t]*(?P<v>.+?)[ \t]*$(?P<cont>(?:\n[ \t]+[^\n]*)*"
    r"(?:\n(?![ \t>*_]*(?:from|von|to|an|cc|bcc|gesendet|sent|betreff|subject|date|datum|тема|дата)[ \t]*:)"
    r"[ \t]*[^\W\d_][\w'’.-]*(?:[ \t]+[^\W\d_][\w'’.-]*){0,2}[ \t]*$)?)")
_ON_BEHALF_RE = re.compile(r"(?i)[ \t]+(?:im[ \t]+auftrag[ \t]+von|on[ \t]+behalf[ \t]+of|via)[ \t]+")
_ADDRESS_IN_HEADER_RE = re.compile(r"<[^<>\n]*>|(?<![\w.%+-])[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}")
_INVERTED_ITEM_RE = re.compile(r"^\s*([^\W\d_][\w'’-]*)\s*,\s*([^\W\d_][\w'’-]*(?:\s+[^\W\d_]\.)?)\s*$")


def _header_items(value: str, offset: int) -> list[tuple[int, int]]:
    """(start, end) of every display name of a header value, positions in the text."""
    items: list[tuple[int, int]] = []
    pieces: list[tuple[int, int]] = []
    if _ADDRESS_IN_HEADER_RE.search(value):
        last = 0
        for m in _ADDRESS_IN_HEADER_RE.finditer(value):
            pieces.append((last, m.start()))
            last = m.end()
            # a separator after the address
            while last < len(value) and value[last] in ",; \t":
                last += 1
        if last < len(value):
            pieces.append((last, len(value)))
    else:
        parts = value.split(";") if ";" in value else [value]
        pos = 0
        for part in parts:
            a, b = pos, pos + len(part)
            pos = b + 1
            if _INVERTED_ITEM_RE.match(part):
                pieces.append((a, b))
            else:
                sub = 0
                for item in part.split(","):
                    pieces.append((a + sub, a + sub + len(item)))
                    sub += len(item) + 1
    for a, b in pieces:
        seg = value[a:b]
        lead = len(seg) - len(seg.lstrip(" \t\"'“”„‚‘’"))
        trail = len(seg) - len(seg.rstrip(" \t\"'“”„‚‘’,;"))
        if b - trail > a + lead:
            items.append((offset + a + lead, offset + b - trail))
    return items


def _header_candidates(text: str, blocked) -> list[tuple[int, int, str]]:
    out = []
    for m in _HEADER_RE.finditer(text):
        a0, b0 = m.start("v"), m.end("cont") if m.group("cont") else m.end("v")
        value = text[a0:b0]
        pieces = []
        last = 0
        for sep in _ON_BEHALF_RE.finditer(value):
            pieces.append((last, sep.start()))
            last = sep.end()
        pieces.append((last, len(value)))
        for pa, pb in pieces:
            for a, b in _header_items(value[pa:pb], a0 + pa):
                seg = text[a:b]
                cut = len(seg)
                for sep in ("(", "|", " via "):
                    i = seg.find(sep)
                    if i > 0:
                        cut = min(cut, i)
                seg_end = a + len(seg[:cut].rstrip())
                if seg_end <= a:
                    continue
                words = _value_words(text, a, seg_end)
                if _COMPANY_RE.search(seg[:cut]) or any(w.casefold() in _LEGAL_WORDS for w in seg[:cut].split()):
                    if words and not any(blocked.hit(w[0], w[1]) for w in words):
                        out.append((words[0][0], words[-1][1], "company"))
                    continue
                # a notification service as the sender (Elastic Cloud Server Alerts) is no person: every word known
                if words and all(_person_known(w[2]) for w in words):
                    continue
                span = _person_value(text, a, seg_end, blocked, allow_lower=True, max_words=4)
                if span:
                    out.append((span[0], span[1], "person"))
    return out


_NAME_RUN = r"(?:[^\W\d_][\w'’.-]*[ \t]+){0,3}[^\W\d_][\w'’.-]*"
_VERB = r"(?:schrieb|schreibt|wrote|writes|написал(?:а)?|пишет|писал(?:а)?|a[ \t]+écrit|escribió|ha[ \t]+scritto)"
_REPLY_DE_RE = re.compile(r"(?im)^[ \t>]*am[ \t]+.{4,60}?[ \t]+schrieb[ \t]+(?P<v>[^<:\n]{2,80}?)[ \t]*(?:<[^>\n]*>)?[ \t]*:?[ \t]*$")
_REPLY_EN_RE = re.compile(r"(?im)^[ \t>]*on[ \t]+.{4,80}?[ \t](?P<v>" + _NAME_RUN + r")[ \t]*(?:<[^>\n]*>)?[ \t\n>]+wrote:[ \t]*$")
_REPLY_RU_RE = re.compile(r"(?im)^[ \t>]*(?:.{4,80}?[ \t])?(?P<v>" + _NAME_RUN + r")[ \t]*(?:<[^>\n]*>)?[ \t]+(?:написал(?:а)?|пишет|писал(?:а)?)[ \t]*(?:\(а\))?:[ \t]*$")
_QUOTE_HEAD_RE = re.compile(r"(?im)^[ \t>]*(?P<v>" + _NAME_RUN + r")[ \t]*(?:<[^>\n]*>)?[ \t]+" + _VERB + r"(?:[ \t]+[^\n]{0,80})?:[ \t]*$")
_REPLY_NOVERB_RE = re.compile(r"(?im)^[ \t>]*(?:[^\n<]{4,80}?,[ \t]*)(?P<v>" + _NAME_RUN + r")[ \t]*<[^>\n]*>[ \t]*:[ \t]*$")


_REPLY_NEEDLES = ((_REPLY_DE_RE, re.compile(r"(?i)schrieb")), (_REPLY_EN_RE, re.compile(r"(?i)wrote:")),
                  (_REPLY_RU_RE, re.compile(r"(?i)написал|пишет|писал")), (_QUOTE_HEAD_RE, re.compile("(?i)" + _VERB)),
                  (_REPLY_NOVERB_RE, re.compile(r"<")))
"""Each reply pattern with the word every match of it holds: a text without that word is not read with the pattern
(B-141). The patterns begin with blanks and a run of any characters, and on a long line of blanks (a code file as the
rules read it) each of them took a second per 100000 characters."""


def _reply_candidates(text: str, blocked) -> list[tuple[int, int, str]]:
    out = []
    for rx, needle in _REPLY_NEEDLES:
        if not needle.search(text):
            continue
        for m in rx.finditer(text):
            a, b = m.start("v"), m.end("v")
            words = _value_words(text, a, b)
            # the date and time words in front of the name are known words or digits
            while words and (_known_word(words[0][2]) and words[0][2].casefold() not in _FIRST_NAMES
                             or words[0][2].casefold() in ("am", "pm", "uhr", "um", "at", "г")):
                words = words[1:]
            if not words:
                continue
            span = _person_value(text, words[0][0], b, blocked, allow_lower=True, max_words=4)
            if span:
                out.append((span[0], span[1], "person"))
    return out


_NAME_SHAPE_RE = re.compile(r"[^\W\d_]+(?:[-'’][^\W\d_]+)*\.?")
"""A word of a name: letters of any script, an inner hyphen or apostrophe, an initial's dot."""
_CAMEL_RE = re.compile(r"[a-zäöüß][A-ZÄÖÜ]")


def _name_shaped(w: str) -> bool:
    """Letters with an inner hyphen or apostrophe, no inner capital after a small letter (RegisterError, vSphere)."""
    return bool(_NAME_SHAPE_RE.fullmatch(w)) and not _CAMEL_RE.search(w)
_STAMP = r"(?:\[?\(?(?:[\d./-]{6,10}[,\s]+)?\d{1,2}:\d{2}(?::\d{2})?(?:[ \t]*(?:AM|PM|am|pm))?\)?\]?[ \t]*[-–]?[ \t]*)"
_SPEAKER_RE = re.compile(
    r"(?m)^[ \t>*_-]*" + _STAMP + r"?(?P<label>[^\s:\[\]|<>(){}\"'#*_-][^:\n\[\]|<>{}]{0,40}?)"
    r"(?:[ \t]*\((?P<paren>[^()\n]{1,30})\))?[*_]*[ \t]*(?:\(\d{1,2}:\d{2}(?::\d{2})?\)|\[\d{1,2}:\d{2}(?::\d{2})?\])?"
    r"[ \t]*:[*_]*(?:[ \t]+(?=\S)|[ \t]*$)")
_SPEAKER_PIPE_RE = re.compile(r"(?m)^[ \t>*_-]*" + _STAMP + r"?(?P<label>[^\s:\[\]|<>(){}\"'#*_-][^:\n\[\]|<>{}]{0,40}?)[ \t]*\|[ \t]*(?P<company>[^:\n|]{1,40}?)[ \t]*:[ \t]+(?=\S)")
_STAMP_ONLY_RE = re.compile(r"(?m)^[ \t>*_-]*" + _STAMP + r"(?P<label>[^\W\d_][\w'’.-]*(?:[ \t]+[^\W\d_][\w'’.-]*){0,3})[ \t]*(?:\([^()\n]{1,30}\))?[ \t]*$")
_TEAMS_RE = re.compile(r"(?m)^[ \t]*(?P<label>[^\n\t]{2,60}?)(?:[ \t]{2,}|\t+)\d{1,2}:\d{2}(?::\d{2})?(?:[ \t]*(?:AM|PM|am|pm))?[ \t]*$")
_ZOOM_RE = re.compile(r"(?m)^[ \t]*\d{1,2}:\d{2}(?::\d{2})?[ \t]+From[ \t]+(?P<label>[^\n:]{1,60}?)[ \t]+to[ \t]+[^\n:]{1,40}?[ \t]*:")
_QA_PAREN_RE = re.compile(r"(?m)^[ \t>*_-]*(?:[A-Za-z]{1,2}|Frage|Antwort|Question|Answer)[ \t]*\((?P<label>[^()\n]{2,40})\)[ \t]*:")
_LEGEND_RE = re.compile(r"(?im)^[ \t>*_-]*(?:speaker|sprecher|teilnehmer|participant)[ \t]*\d{1,2}[ \t]*[=:][ \t]*(?P<label>[^\n,;(]{2,60})")
_NOUN_VON_RE = re.compile(r"(?m)^[ \t>*_-]*(?:[A-ZÄÖÜ][\wäöüß-]+)[ \t]+(?:von|from|by|of)[ \t]+(?P<label>[^\W\d_][\w'’.-]*(?:[ \t]+[^\W\d_][\w'’.-]*){0,2})[ \t]*:")
_VTT_V_RE = re.compile(r"<v[ \t]+(?P<label>[^>\n]{1,40})>")
_LABEL_AFTER_VON_RE = re.compile(r"[ \t]+(?:von|van|de|vom|aus|from)[ \t]+(?P<company>[^\W\d_][\w'’.-]*(?:[ \t]+[^\W\d_][\w'’.-]*){0,2})[ \t]*$")


_TEAMS_TAIL_RE = re.compile(r"(?m)\d:\d{2}(?::\d{2})?(?:[ \t]*(?:AM|PM|am|pm))?[ \t]*$")
"""The end of every line `_TEAMS_RE` matches: a time, blanks to the end of the line."""


def _teams_matches(text: str):
    """The matches of `_TEAMS_RE.finditer(text)` in one pass over the lines (B-141): the pattern is tried only at the
    start of a line that ends in a time. Tried at every line, its lazy label and its run of blanks backtrack against
    each other on a long line of blanks (a code file as the rules read it, its words blanked) and took seconds."""
    last = -1
    for tail in _TEAMS_TAIL_RE.finditer(text):
        start = text.rfind("\n", 0, tail.start()) + 1
        if start == last:
            continue
        last = start
        m = _TEAMS_RE.match(text, start)
        if m:
            yield m


def _legend_number(text: str, m: re.Match) -> str:
    """The numbered speaker of a legend line (sprecher 1), case folded and without its blanks."""
    return re.sub(r"[\s=:>*_-]+", "", text[m.start():m.start("label")]).casefold()


def _neutral_label(label: str) -> bool:
    """A speaker nobody named: Conference Room 4, Unbekannter Sprecher, Голос А, Raum Ahorn."""
    low = re.sub(r"(?:[\s\d]+|[ \t]+[^\W\d_])$", "", label.strip()).casefold()
    return low in _NEUTRAL_LABELS or low.split(" ")[0] in ("raum", "besprechungsraum", "konferenzraum", "переговорная")


def _speaker_candidates(text: str, blocked) -> list[tuple[int, int, str]]:
    counts: Counter = Counter()
    speech: dict[str, bool] = {}
    fields: set[str] = set()
    found: list[tuple[int, int, str, str]] = []   # (start, end, key, company after von or "")
    out_named: list[tuple[int, int, str]] = []
    for m in _SPEAKER_RE.finditer(text):
        label = m.group("label").strip()
        company = ""
        von = _LABEL_AFTER_VON_RE.search(label)
        if von:
            company = von.group("company")
            label = label[:von.start()].strip()
        if not company and m.group("paren") and _paren_company(m.group("paren")):
            company = m.group("paren")
        key = " ".join(label.split()).casefold()
        if not label or _neutral_label(label) or any(c.isdigit() for c in label) or len(key) < 2:
            if label and m.group("paren") and _numbered_speaker(label):
                named = _paren_name(text, m.start("paren"), m.end("paren"), blocked)
                if named:
                    out_named.append((*named, "person"))   # Sprecher 2 (Kwiddel): the legend stands in the label
            tail = _NUMBERED_THEN_NAME_RE.fullmatch(m.group("label")) if label else None
            if tail:
                named = _paren_name(text, m.start("label") + tail.start("n"), m.start("label") + tail.end("n"), blocked)
                if named:
                    out_named.append((*named, "person"))   # Speaker 2 - Zdravimir: the same after a dash
            continue
        words = label.split()
        if not 1 <= len(words) <= 4 or len(label) > 40:
            continue
        if not all(_name_shaped(w) for w in words):
            continue   # "def check(text", "`check`", "Places (x)", "class VaultError" are code, never a speaker
        if len(words) >= 2 and not all(w[:1].isupper() or w.casefold() in _PARTICLE_WORDS for w in words):
            continue   # "check socket ops:", "file alone:" are fragments of prose, not a speaker
        if key.endswith(("s",)) and key[:-1] in _NEUTRAL_LABELS:
            continue
        rest = [w for w in words if w.casefold().strip(".") not in _TITLE_WORDS and not _role_word(w)]
        if not rest or len(rest) > 3:
            continue
        lead = len(rest) < len(words) and words[0] not in rest   # Architekt Zrbl: the role stands before the name
        rkey = " ".join(rest).casefold()
        if rkey in _NEUTRAL_LABELS or rkey in _COMPANY_LABELS:
            continue
        if any(w.casefold() in _PARTICLE_WORDS for w in rest) and not any(w.casefold() in _FIRST_NAMES for w in rest):
            counts[rkey] -= 1   # "Breite der Anbindung:" is a field; a name with a particle must repeat to count
        # a speaker is named by words nobody knows, or by a first name; "file id", "Note", "Status" are labels
        if re.search(r"\S[ \t]{3,}\S", label) and rest[0].isupper() and len(rest[0]) <= 3:
            continue   # **AK** Personal: ...: the initials of the speaker in bold, then what AK says
        if len(rest) == 1 and _person_known(rest[0]) and not (rest[0].isupper() and len(rest[0]) <= 3):
            continue
        if len(rest) == 1 and rest[0].isupper() and len(rest[0]) <= 3:
            ikey = "initials:" + rest[0]
            counts[ikey] += 1
            line_end = text.find("\n", m.end())
            speech[ikey] = speech.get(ikey, False) or _speech_shaped(text[m.end():line_end if line_end >= 0 else len(text)])
            a = m.start("label") + m.group("label").find(rest[0])
            found.append((a, a + len(rest[0]), ikey, company))
            continue
        if len(rest) >= 2 and all(_person_known(w) for w in rest):
            continue
        unknown = [w for w in rest if not _person_known(w) and w.casefold() not in _FIRST_NAMES]
        if len(unknown) == 1 and not lead and not any(w.casefold() in _FIRST_NAMES for w in rest):
            # Zammad:, Bareos Director:, Bareos Storage Daemon: one unknown word, the rest product words or a
            # trailing role word: a speaker only when the label speaks somewhere, else a field of a list
            line_end = text.find("\n", m.end())
            value = text[m.end():line_end if line_end >= 0 else len(text)]
            speech[rkey] = speech.get(rkey, False) or _speech_shaped(value)
            fields.add(rkey)
        counts[rkey] += 1
        if lead:
            counts[rkey] += 1   # a title or a role before the name is a strong signal (Architekt Zrbl:)
        a = m.start("label") + m.group("label").find(rest[0])
        run = re.compile(r"\s+".join(re.escape(w) for w in rest)).match(text, a)   # blanked marks leave wide gaps
        found.append((a, run.end() if run else a + len(" ".join(rest)), rkey, company))
    out = out_named
    # a dialogue: two labels or more that are speakers on their own, or one that speaks twice (a subtitle file with
    # two people, fix 6 of 2026-12-18); there a label of one unknown word that speaks once is a speaker too (a
    # participant with one line whose first name no list holds, tcp-xjg4)
    speakers = {k for _, _, k, _ in found if not k.startswith("initials:")
                and (len(k.split()) >= 2 or counts[k] >= 2 or k in _FIRST_NAMES)
                and not (k in fields and not speech.get(k))}
    dialogue = len(speakers) >= 2 or any(counts[k] >= 2 and len(k.split()) >= 2 for k in speakers)
    for a, b, key, company in found:
        words = key.split()
        if key.startswith("initials:"):
            if counts[key] >= 2 and not blocked.hit(a, b) and (not _known_word(key[9:]) or speech.get(key)):
                out.append((a, b, "person"))   # "TB:" that repeats and speaks is a person's initials, not a unit
            continue
        strong = len(words) >= 2 or counts[key] >= 2 or key in _FIRST_NAMES
        if (not strong and dialogue and len(words) == 1 and key in fields and speech.get(key)
                and text[a:a + 1].isupper() and not _dictionary_word(key) and not _compound_known(key)):
            strong = True
        if key in fields and not speech.get(key):
            continue   # a product or a field name: its values are data, nobody speaks
        if strong and not blocked.hit(a, b):
            out.append((a, b, "person"))
            if company and not all(_known_word(w) for w in company.split()):
                i = text.find(company, b, b + 60)
                if i >= 0 and not blocked.hit(i, i + len(company)):
                    out.append((i, i + len(company), "company"))
    for m in _SPEAKER_PIPE_RE.finditer(text):
        span = _person_value(text, m.start("label"), m.end("label"), blocked, allow_lower=True, max_words=4)
        if not span:
            continue
        out.append((span[0], span[1], "person"))
        a, b = m.start("company"), m.end("company")
        if not blocked.hit(a, b) and not all(_known_word(w) for w in text[a:b].split()):
            out.append((a, b, "company"))
    # "Sprecher 1: Guten Morgen zusammen. NAME, kannst du" is a line of a transcript of numbered speakers, no legend
    # (Sprecher 1: NAME): a number that speaks twice, or a value that speaks, names nobody
    said: dict[str, set[str]] = {}
    legends = list(_LEGEND_RE.finditer(text))
    for m in legends:
        if text[m.start("label") - 1:m.start("label")] != "=" and ":" in text[m.start():m.start("label")]:
            said.setdefault(_legend_number(text, m), set()).add(m.group("label").strip().casefold())
    transcript = any(len(v) >= 2 for v in said.values())
    for rx in (_STAMP_ONLY_RE, _TEAMS_RE, _ZOOM_RE, _QA_PAREN_RE, _LEGEND_RE, _NOUN_VON_RE, _VTT_V_RE):
        hits = _teams_matches(text) if rx is _TEAMS_RE else legends if rx is _LEGEND_RE else rx.finditer(text)
        for m in hits:
            if rx is _LEGEND_RE and ":" in text[m.start():m.start("label")]:
                line_end = text.find("\n", m.start("label"))
                if transcript or _speech_shaped(text[m.start("label"):line_end if line_end >= 0 else len(text)]):
                    continue
            if _neutral_label(m.group("label")):
                continue   # Conference Room 4  0:02, Unbekannter Sprecher  00:06
            span = _person_value(text, m.start("label"), m.end("label"), blocked, allow_lower=True, max_words=4,
                                 vocabulary=(rx is _STAMP_ONLY_RE or rx is _NOUN_VON_RE))
            if span:
                out.append((span[0], span[1], "person"))
    return out


_NUMBERED_SPEAKER = (r"(?:speaker|sprecher|sprecherin|teilnehmer|teilnehmerin|participant|stimme|voice|"
                     r"спикер|голос|участник)[ \t_]*(?:\d{1,2}|[A-ZА-Я])")
_NUMBERED_SPEAKER_RE = re.compile(r"(?i)" + _NUMBERED_SPEAKER)


_NUMBERED_THEN_NAME_RE = re.compile(r"(?i)[ \t]*%s[ \t]*[-–—,/][ \t]*(?P<n>\S.*?)[ \t]*" % _NUMBERED_SPEAKER)


def _numbered_speaker(label: str) -> bool:
    return bool(_NUMBERED_SPEAKER_RE.fullmatch(label.strip()))


def _paren_name(text: str, a: int, b: int, blocked) -> tuple[int, int] | None:
    """The name a tool wrote in brackets after a numbered speaker (Sprecher 2 (Kwiddel):): one to three capitalised
    words in the shape of a name, one of them a first name or a word no list knows, none a role."""
    words = text[a:b].split()
    if (not 1 <= len(words) <= 3 or blocked.hit(a, b) or not all(_name_shaped(w) and w[:1].isupper() for w in words)
            or any(_role_word(w) or w.casefold() in _NEUTRAL_LABELS or w.casefold() in _COMPANY_LABELS for w in words)
            or all(_person_known(w) for w in words)):
        return None
    return a, b


def _paren_company(value: str) -> bool:
    """The brackets after a speaker hold one or two capitalised words, one of them a word no list knows (Kwiddel
    (Oxtrel):): the company of the speaker. A role, a team or a note in lower case is none (Anna (Netzwerk), (lacht))."""
    words = value.split()
    return (1 <= len(words) <= 2 and all(_name_shaped(w) and w[:1].isupper() and not w.isupper() for w in words)
            and not all(_known_word(w) or _dictionary_word(w) for w in words)
            and not any(_role_word(w) or w.casefold() in _FIRST_NAMES or codes.is_code(w) for w in words))


def _role_word(w: str) -> bool:
    low = w.casefold().strip(".,;:")
    return low in _ROLE_WORDS or _role_shape(low)


def _proposed_name_shape(word: str) -> bool:
    """A single capitalised word that is not known could be a first name (a speaker label)."""
    return word[:1].isupper() and not _known_word(word)


_PERSON_LABELS = (
    "name", "vorname", "nachname", "familienname", "ansprechpartner", "ansprechpartnerin", "kontakt", "contact",
    "contact person", "autor", "author", "authors", "verfasser", "ersteller", "erstellt von", "prepared by",
    "bearbeiter", "bearbeiterin", "sachbearbeiter", "sachbearbeiterin", "projektleiter", "projektleiterin",
    "project lead", "project manager", "owner", "besitzer", "verantwortlich", "verantwortlicher", "responsible",
    "teilnehmer", "teilnehmende", "participants", "attendees", "anwesend", "interviewer", "interviewee", "speaker",
    "sprecher", "presenter", "referent", "trainer", "dozent", "approved by", "freigegeben von", "geprüft von",
    "reviewed by", "signed", "unterschrift", "signature", "имя", "фамилия", "фио", "автор", "контакт",
    "ответственный", "участники", "докладчик", "manager", "lead", "reporter", "assignee", "requester", "requested by",
    "submitted by", "created by", "modified by", "last modified by", "geändert von", "zuletzt geändert von",
    "генеральный директор", "главный бухгалтер", "технический директор", "коммерческий директор", "финансовый директор",
    "исполнительный директор", "директор", "руководитель проекта", "руководитель", "начальник отдела", "начальник",
    "ответственный исполнитель", "контактное лицо", "подписант", "от исполнителя", "от заказчика", "представитель",
    "gesprächspartner", "ansprechperson", "ansprechpersonen", "kontaktperson", "key account", "account manager",
    "technischer ansprechpartner", "kaufmännischer ansprechpartner", "geschäftsführer", "geschäftsführerin",
    "geschäftsführung", "vorstand", "vorstandsvorsitzender", "vorstandsvorsitzende", "aufsichtsratsvorsitzender",
    "inhaber", "inhaberin", "managing director", "managing directors", "ceo", "cto", "cio", "cfo", "director",
    "directors", "real_name", "full_name", "display_name", "user_name", "username", "author_name", "owner_name",
    "contact_name", "fullname", "realname", "displayname", "sender_name", "from_name", "to_name", "cn",
    "unterzeichner", "unterzeichnet", "gez", "sachbearbeitung", "bearbeitung", "ihr ansprechpartner",
    "ihre ansprechpartnerin", "ihr gesprächspartner", "zuständig", "betreuer", "betreuerin", "kundenbetreuer",
    "kundenbetreuerin", "vertriebsbeauftragter", "vertriebsmitarbeiter", "berater", "beraterin",
    "first name", "last name", "surname", "given name", "family name", "middle name", "vor- und nachname",
    "vorname nachname", "vorname und nachname", "vor- und zuname", "zuname", "full name", "fullname", "person",
    "personen", "people", "mitarbeiter", "mitarbeiterin", "mitarbeitende", "kollege", "kollegin", "kollegen",
    "accountable", "consulted", "informed", "отчество", "patronymic", "сотрудник", "сотрудники", "участник",
    "ответственное лицо", "контактное лицо", "руководитель", "менеджер", "инженер", "architect", "engineer",
    "last_modified_by", "lastmodifiedby", "modified_by", "modifiedby", "created_by", "createdby", "maintainer",
    "maintainers", "maintained by", "initial-creator", "initial_creator", "creator", "comment author",
    "last modified by", "author_name", "ownername", "owner_name", "nick", "nickname", "handle", "login", "user",
    "ansible_user", "remote_user", "become_user", "ssh_user", "db_user", "git_user", "sender", "recipient",
    "empfänger", "absender", "vorgelegt von", "genehmigt von", "erstellt von", "verfasst von", "präsentiert von",
)
_LOGIN_LABELS = frozenset(("name", "login", "user", "username", "user_name", "nick", "nickname", "handle", "display_name",
                           "displayname", "real_name", "realname", "ansible_user", "remote_user", "become_user",
                           "ssh_user", "db_user", "git_user", "owner", "assignee", "reporter", "maintainer",
                           "created_by", "createdby", "modified_by", "modifiedby", "last_modified_by", "speaker",
                           "sprecher"))
"""Labels whose value may be a login in lower case (tpomblet, t.pomblet): one token of letters, dots and digits."""
_COMPANY_LABELS = (
    "firma", "company", "unternehmen", "organisation", "organization", "kunde", "kundin", "customer", "client",
    "auftraggeber", "auftraggeberin", "auftragnehmer", "mandant", "mandantin", "partner", "lieferant", "supplier",
    "vendor", "hersteller", "anbieter", "dienstleister", "reseller", "arbeitgeber", "employer", "компания",
    "заказчик", "клиент", "организация", "фирма", "партнёр", "партнер", "поставщик", "исполнитель", "подрядчик",
    "субподрядчик", "покупатель", "продавец", "арендатор", "арендодатель", "лицензиар", "лицензиат", "сторона",
    "стороны", "контрагент", "оператор", "провайдер", "интегратор", "вендор", "производитель",
)
_HOST_LABELS = ("hostname", "host", "hosts", "server", "servername", "fqdn", "node", "nodename", "vm", "instance",
                "rechner", "maschine", "hostnames", "servers", "nodes")
_TECH_HEADERS = frozenset(("ip", "typ", "type", "host", "hostname", "port", "os", "version", "status", "cpu", "ram",
                           "disk", "size", "größe", "flavor", "image", "region", "zone", "az", "vpc", "subnet", "mac",
                           "id", "uuid", "tag", "tags", "env", "environment", "umgebung", "cluster", "namespace", "pod",
                           "service", "dienst", "anwendung", "application", "app", "url", "endpoint", "path", "pfad",
                           "kategorie", "category", "preis", "price", "kosten", "cost", "menge", "quantity", "anzahl",
                           "modell", "model", "hersteller", "vendor", "lizenz", "license", "ablauf", "expiry"))
"""Headers that make a table technical: a Name column next to them holds resources, not people."""
_PLACE_LABELS = ("site", "sites", "datacenter", "data center", "rechenzentrum", "rz", "campus", "werk", "filiale",
                 "region", "ort", "standort", "city", "stadt", "location", "adresse", "address", "anschrift", "sitz",
                 "sitz der gesellschaft", "registergericht", "amtsgericht", "handelsregister", "firmensitz",
                 "hauptsitz", "niederlassung", "büro", "office", "lieferadresse", "rechnungsadresse", "postanschrift",
                 "город", "адрес", "место", "юридический адрес")
_LABEL_VALUE_RE = WordAlternation(
    sorted(_PERSON_LABELS + _COMPANY_LABELS + _PLACE_LABELS, key=len, reverse=True), r"(?<![A-Za-zÀ-ÿА-Яа-я-])", "_*",
    "(?P<label>%s)", r"_*[\"']?[ \t]*[:=][ \t]*(?P<q>[\"']?)(?P<v>[^\n|\"]{1,160})", re.I | re.M)
_ITEM_SPLIT_RE = re.compile(r"[ \t]*(?:;|,|/|&| und | and | и |\+)[ \t]*")


def _label_class(label: str) -> str:
    low = label.casefold()
    if low in _PERSON_LABELS:
        return "person"
    if low in _COMPANY_LABELS:
        return "company"
    return "place"


_WEAK_PERSON_LABELS = frozenset(("name", "owner", "besitzer", "manager", "lead", "contact", "kontakt", "reporter",
                                 "assignee", "requester", "responsible", "verantwortlich", "verantwortlicher",
                                 "key account", "account manager", "speaker", "sprecher", "presenter", "signed"))


_LOGIN_RE = re.compile(r"^[ \t]*(?P<v>[a-z][a-z0-9]{2,}(?:[._][a-z0-9]{2,}){0,2})[ \t]*$")
_SYSTEM_USERS = frozenset(("root", "admin", "administrator", "ubuntu", "ec2-user", "centos", "debian", "nginx", "www-data",
                           "apache", "postgres", "mysql", "redis", "docker", "jenkins", "gitlab", "git", "ansible",
                           "terraform", "vagrant", "nobody", "daemon", "sshd", "systemd", "nobody", "guest", "test",
                           "service", "svc", "app", "application", "backup", "monitoring", "deploy", "deployer",
                           "operator", "support", "unassigned", "none", "null", "true", "false", "default", "system",
                           "localhost", "server", "client", "user", "users", "bot", "cron", "mail", "postfix", "ftp",
                           "tomcat", "elastic", "kibana", "grafana", "prometheus", "node", "nodejs", "python", "java",
                           "netops", "devops", "secops", "dataops", "mlops", "finops", "gitops", "infra", "platform",
                           "network", "security", "dba", "dbas", "sre", "ops", "it", "itsm", "helpdesk", "servicedesk",
                           "cloudops", "team", "teams", "group", "groups", "squad", "tribe", "staff", "sales", "hr",
                           "finance", "legal", "marketing", "product", "engineering", "research", "qa", "test", "tester",
                           "automation", "pipeline", "ci", "cd", "build", "release", "stage", "staging", "prod", "dev",
                           "oncall", "pager", "alerts", "alert", "noreply", "info", "contact", "office", "noc", "soc"))


_SERVICE_PARTS = frozenset((
    "sql", "db", "disk", "reader", "writer", "backup", "restore", "app", "web", "api", "svc", "service", "user",
    "admin", "build", "deploy", "sync", "mail", "ftp", "sftp", "ssh", "vpn", "proxy", "cache", "queue", "worker",
    "runner", "agent", "bot", "scan", "scanner", "file", "files", "share", "print", "printer", "report", "batch",
    "job", "cron", "task", "log", "logs", "monitor", "data", "net", "sys", "ops", "srv", "server", "host", "client",
    "test", "prod", "dev", "stage", "cloud", "storage", "import", "export", "loader", "importer", "exporter",
    "collector", "scheduler", "manager", "node", "cluster", "kube", "docker", "git", "ci"))
"""Machine words a service or its account is named by, two of them glued (diskreader, sqlbackup, dbadmin)."""


def _service_name(v: str) -> bool:
    """A lower-case value of letters that is two machine words glued (diskreader, sqlbackup, appuser, dbadmin): the
    name of a service, a script or its account, no login of a person (the sweep of 2026-12-05: a docstring with
    {"name": "diskreader"} turned the module into a person in every file of the import)."""
    if not v.isalpha():
        return False
    return any((v[:i] in _SERVICE_PARTS or v[:i] in _SYSTEM_USERS) and (v[i:] in _SERVICE_PARTS or v[i:] in _SYSTEM_USERS)
               for i in range(2, len(v) - 1))


def _login_value(item: str) -> tuple[int, int] | None:
    """A lower-case login of letters, digits, dots and underscores (tpomblet, t.pomblet, pomblet_t) that is no
    system user, no known word and no two machine words glued: (start, end) inside `item`."""
    m = _LOGIN_RE.match(item)
    if not m:
        return None
    v = m.group("v")
    parts = [x for x in re.split(r"[._]", v) if x]
    if v in _SYSTEM_USERS or all(x in _SYSTEM_USERS or (x.isalpha() and _known_word(x)) or x.isdigit()
                                 or _service_name(x) for x in parts):
        return None
    if not any(sum(c.isalpha() for c in x) >= 4 for x in parts):
        return None
    return m.start("v"), m.end("v")


def _classed_items(text: str, a: int, b: int, cls: str, blocked, weak: bool = False,
                   quoted: bool = False, login_ok: bool = False) -> list[tuple[int, int, str]]:
    """Each item of a value (split at commas, semicolons, slashes, and, und) as a candidate of `cls`. A weak person
    label (Name:, Owner: ...) takes one word only when it is a first name or an unknown name-shaped word; a company
    value starts with a capital, has at most six words and no sentence in it."""
    out = []
    value = text[a:b]
    pos = 0
    for item in _ITEM_SPLIT_RE.split(value):
        start = value.find(item, pos)
        if start < 0:
            continue
        pos = start + len(item)
        if not item.strip():
            continue
        cut = re.search(r"[<(\[]", item)
        paren = None
        if cut:
            inner = re.match(r"\(([^()\n]{2,60})\)", item[cut.start():])
            if inner and cls == "person":
                paren = (a + start + cut.start() + 1, a + start + cut.start() + 1 + len(inner.group(1)))
            item = item[:cut.start()].rstrip()   # Author: First Last <mail>, Ansprechpartner: X (Company GmbH)
            if not item.strip():
                continue
        if re.search(r"[=>)\]{}`]|->", item):
            continue
        if cls == "person":
            login = _login_value(item) if (login_ok or quoted) else None
            if login is not None:
                span = (a + start + login[0], a + start + login[1])
            else:
                span = _person_value(text, a + start, a + start + len(item), blocked, allow_lower=False, max_words=4,
                                     vocabulary=True)
            if span and not login and re.search(r"[-_\d]", text[span[0]:span[1]]) \
                    and not all(w[:1].isupper() for w in re.split(r"[-\s]", text[span[0]:span[1]])):
                span = None   # svc-nrgtz-prod is an identifier; Müller-Lüdenscheidt a name
            if span and not login and weak and len(_value_words(text, span[0], span[1])) < 2:
                w = text[span[0]:span[1]]
                if not (w.casefold() in _FIRST_NAMES or (_name_shaped(w) and not _known_word(w))):
                    span = None
        else:
            words = _value_words(text, a + start, a + start + len(item))
            if not words or len(words) > 6 or any(blocked.hit(w[0], w[1]) for w in words):
                span = None
            elif not words[0][2][:1].isupper():
                span = None
            elif cls == "company" and len(words) == 1 and (words[0][2].casefold() in _GENERIC_COMPANY_WORDS
                                                           or words[0][2].casefold() in _ROLE_WORDS
                                                           or _known_word(words[0][2])):
                span = None   # "Partner", "intern", "Hersteller" under a company header are no company
            elif cls == "company" and (all(_known_word(w[2]) and w[2].casefold() not in _GENERIC_COMPANY_WORDS
                                           for w in words)
                                       or sum(1 for w in words if not w[2][:1].isupper()
                                              and w[2].casefold() not in ("und", "and", "&", "von", "de", "of", "for",
                                                                          "the", "la", "le", "del", "der", "des", "di",
                                                                          "en", "e", "y")) >= 1):
                span = None
            elif cls == "place" and all(_known_word(w[2]) for w in words):
                span = None
            else:
                if cls == "place":
                    while len(words) > 1 and _known_word(words[0][2]):
                        words = words[1:]   # Amtsgericht Musterhausen: the court word stays
                span = (words[0][0], words[-1][1])
        if span:
            out.append((span[0], span[1], cls))
            if paren and not blocked.hit(*paren):
                pw = text[paren[0]:paren[1]].split()
                if pw and not all(_known_word(w) for w in pw) and not any(codes.is_code(w) for w in pw):
                    out.append((paren[0], paren[1], "company"))   # Teilnehmer: Surname (Company)
    return out


def _dialogue_labels(text: str) -> set[str]:
    """Labels that open three lines or more are the roles of a dialogue (Kunde:, Berater:, Partner:), not fields."""
    counts: Counter = Counter()
    for m in re.finditer(r"(?m)^[ \t>*_-]*([^\W\d_][\w'’ -]{0,30}?)[ \t]*:[ \t]+\S", text):
        counts[m.group(1).strip().casefold()] += 1
    return {k for k, n in counts.items() if n >= 3}


_LETTER_RE = re.compile(r"[^\W\d_]")


def _after_word(text: str, i: int) -> bool:
    """Whether a letter and blanks stand right before position i on its line ("service name: x"). Looks back from i
    only, so a label on a long one-line file (minified JSON) costs no scan of the line."""
    j = i
    while j > 0 and text[j - 1] in " \t":
        j -= 1
    return 0 < j < i and _LETTER_RE.match(text, j - 1) is not None


def _label_value_candidates(text: str, blocked) -> list[tuple[int, int, str]]:
    out = []
    dialogue = _dialogue_labels(text)
    for m in _LABEL_VALUE_RE.finditer(text):
        label = m.group("label").casefold()
        cls = _label_class(m.group("label"))
        if cls != "person" and label in dialogue:
            continue
        value = m.group("v")
        # the value ends at the next label on the same line ("Name: X Firma: Y")
        nxt = _LABEL_VALUE_RE.search(value, 1)
        b = m.start("v") + (nxt.start() if nxt else len(value))
        # a login label is a field only where a field stands: "the form of a service name: lower case, plural"
        # is a sentence, and its lower-case words are no logins (the sweep of 2026-12-05, a docstring)
        field = not _after_word(text, m.start())
        login = label in _LOGIN_LABELS and field
        out.extend(_classed_items(text, m.start("v"), b, cls, blocked, weak=label in _WEAK_PERSON_LABELS,
                                  quoted=bool(m.group("q")) and login, login_ok=login))
    return out


_TABLE_ROW_RE = re.compile(r"(?m)^[ \t]*\|(.*)\|[ \t]*$")
_TABLE_SEP_RE = re.compile(r"^[ \t]*\|?[ \t:]*-{2,}[ \t:]*(?:\|[ \t:]*-{2,}[ \t:]*)*\|?[ \t]*$")


def _table_sep(line: str) -> bool:
    """Whether `line` is the separator line of a Markdown table (`_TABLE_SEP_RE`). A line without two dashes is none,
    and the pattern is not tried on it (B-141): its two runs of blanks backtrack against each other on a long line of
    blanks (a minified JSON file as the rules read it) and took minutes."""
    return "--" in line and _TABLE_SEP_RE.match(line) is not None


def _table_cells(line_start: int, body: str) -> list[tuple[int, int]]:
    """(start, end) in the text of every cell of one Markdown row body (between its outer pipes)."""
    cells = []
    pos = 0
    for part in body.split("|"):
        a = line_start + pos
        b = a + len(part)
        pos += len(part) + 1
        lead = len(part) - len(part.lstrip())
        trail = len(part) - len(part.rstrip())
        if b - trail > a + lead:
            cells.append((a + lead, b - trail))
    return cells


_PIPE_ROW_RE = re.compile(r"(?m)^[ \t]*\|?(?P<body>[^\n|]*(?:\|[^\n|]*)+?)\|?[ \t]*$")
_LEGAL_ONLY_RE = re.compile(r"^(?:%s)$" % _FORM_ALT)


def _row_cells(text: str, start: int, line: str) -> list[tuple[int, int]] | None:
    """The cells of a pipe row, with or without outer pipes; None for a line without a pipe."""
    if "|" not in line or _table_sep(line):
        return None
    body = line
    lead = 0
    stripped = line.lstrip()
    if stripped.startswith("|"):
        lead = len(line) - len(stripped) + 1
        body = stripped[1:]
    if body.rstrip().endswith("|"):
        body = body.rstrip()[:-1]
    return _table_cells(start + lead, body)


def _header_class(label: str) -> str | None:
    label = " ".join(label.split()).casefold().strip("*_ :")
    if label in _PERSON_LABELS + _COMPANY_LABELS + _PLACE_LABELS:
        return _label_class(label)
    if label in _HOST_LABELS:
        return "host"
    first = label.split()[0] if label else ""
    if first in _PERSON_LABELS or first in _COMPANY_LABELS or first in _PLACE_LABELS:
        return _label_class(first)   # "Ansprechpartner Kunde", "Ansprechpartner technisch"
    return None


_DASH_LINE_RE = re.compile(r"(?m)^[ \t]*(?:-{3,}[ \t]+)+-{3,}[ \t]*$|^[ \t]*-{6,}[ \t]*$")


def _fixed_table_candidates(text: str, blocked) -> list[tuple[int, int, str]]:
    """A fixed-width text table (pandoc, a console listing): the line over a dashed line is the header, the words
    of a column with a person, company or place header are values; columns are separated by two spaces or more."""
    out = []
    lines = text.split("\n")
    starts, pos = [], 0
    for line in lines:
        starts.append(pos)
        pos += len(line) + 1
    for i, line in enumerate(lines):
        if not _DASH_LINE_RE.match(line) or i == 0:
            continue
        header = lines[i - 1]
        cols = [(m.start(), m.end()) for m in re.finditer(r"\S+(?:[ \t]\S+)*", header)]
        if len(cols) < 2:
            continue
        classes = [_header_class(header[a:b]) for a, b in cols]
        if not any(classes):
            continue
        j = i + 1
        while j < len(lines) and lines[j].strip() and not _DASH_LINE_RE.match(lines[j]):
            row = lines[j]
            for (a, b), cls in zip(cols, classes):
                if not cls or cls == "host":
                    continue
                # the cell under the header column: from this column start to the next column start
                k = cols.index((a, b))
                cb = cols[k + 1][0] if k + 1 < len(cols) else len(row)
                cell = row[a:cb] if a < len(row) else ""
                if cell.strip():
                    x = starts[j] + a + (len(cell) - len(cell.lstrip()))
                    y = starts[j] + a + len(cell.rstrip())
                    out.extend(_classed_items(text, x, y, cls, blocked, weak=False))
            j += 1
    return out


def _table_candidates(text: str, blocked) -> list[tuple[int, int, str]]:
    """Cells of a table column whose header is a person, company, place or host label; a cell that holds only a
    legal form makes the cell before it a company; a two-column table of label cells classes its second column.
    Tables with or without outer pipes, with a separator line or two rows of the same width, a caption row above
    the header."""
    out = []
    lines = text.split("\n")
    starts = []
    pos = 0
    for line in lines:
        starts.append(pos)
        pos += len(line) + 1
    rows = [(_row_cells(text, starts[i], lines[i]), _table_sep(lines[i])) for i in range(len(lines))]
    # the key-value pass: label cells in the first column class the second column (never the header row)
    all_labels = _PERSON_LABELS + _COMPANY_LABELS + _PLACE_LABELS
    for i, (cells, sep) in enumerate(rows):
        if not cells or len(cells) < 2 or sep:
            continue
        if i + 1 < len(rows) and rows[i + 1][1]:
            continue   # the header row of a table
        label = " ".join(text[cells[0][0]:cells[0][1]].split()).casefold().strip("*_ :")
        second = " ".join(text[cells[1][0]:cells[1][1]].split()).casefold().strip("*_ :")
        if label in all_labels and second not in all_labels:
            out.extend(_classed_items(text, cells[1][0], cells[1][1], _label_class(label), blocked,
                                      weak=label in _WEAK_PERSON_LABELS, login_ok=label in _LOGIN_LABELS))
    # the column pass
    i = 0
    while i < len(lines):
        cells, sep = rows[i]
        if not cells or sep:
            i += 1
            continue
        # a table starts here when a separator or a row of the same width follows
        nxt_sep = i + 1 < len(rows) and rows[i + 1][1]
        same_width = i + 1 < len(rows) and rows[i + 1][0] is not None and len(rows[i + 1][0]) == len(cells)
        if not (nxt_sep or same_width):
            i += 1
            continue
        if text[cells[0][0]:cells[0][1]].strip().endswith(":"):
            i += 1
            continue   # "Owner: | value": a key-value row, the key-value pass has it, never a header
        header_i = i
        header = cells
        j = i + 2 if nxt_sep else i + 1
        # a caption row (one non-empty cell) or a header without any label: try the next row as the header
        if (len(header) == 1 or not any(_header_class(text[a:b]) for a, b in header)) and j < len(rows) \
                and rows[j][0] and len(rows[j][0]) >= 2 and any(_header_class(text[a:b]) for a, b in rows[j][0]):
            header_i, header = j, rows[j][0]
            j = j + 2 if (j + 1 < len(rows) and rows[j + 1][1]) else j + 1
        if any(_LEGAL_ONLY_RE.match(text[a:b].strip()) for a, b in header):
            j = header_i   # "| Brand | GmbH |" as the first row: a table without a header, every row is data
            header = []
        labels = [" ".join(text[a:b].split()).casefold().strip("*_ :") for a, b in header]
        classes = [_header_class(text[a:b]) for a, b in header]
        technical = any(l in _TECH_HEADERS for l in labels)
        # a header cell of two or three unknown name-shaped words is a person (a RACI with names as columns)
        for (a, b), cls in zip(header, classes):
            words = text[a:b].split()
            if cls is None and 2 <= len(words) <= 3 and all(_name_shaped(w) and w[:1].isupper() for w in words) \
                    and not any(_person_known(w) for w in words) and not blocked.hit(a, b):
                out.append((a, b, "person"))
        while j < len(rows):
            rc, rsep = rows[j]
            if rc is None:
                break
            if rsep:
                j += 1
                continue
            for k, (a, b) in enumerate(rc):
                cell = text[a:b].strip()
                cls = classes[k] if k < len(classes) else None
                label = labels[k] if k < len(labels) else ""
                # a cell that is only a legal form: the cell before it is the company
                if _LEGAL_ONLY_RE.match(cell) and k >= 1:
                    pa, pb = rc[k - 1]
                    if not blocked.hit(pa, pb) and text[pa:pb].strip() and not _table_sep(text[pa:pb]):
                        out.append((pa, pb, "company"))
                    continue
                if cls == "host":
                    out.extend(_host_piece_spans(text, a, b, blocked))
                elif cls == "person" and technical and label in _WEAK_PERSON_LABELS:
                    if label in _LOGIN_LABELS:
                        lv = _login_value(text[a:b])
                        if lv is not None and not blocked.hit(a + lv[0], a + lv[1]):
                            out.append((a + lv[0], a + lv[1], "person"))   # the owner login of a host inventory
                    continue   # a Name column of hosts or applications next to Typ, IP, Version
                elif cls == "person" and len(cell.split()) == 1 and (_person_known(cell) or _compound_known(cell.casefold())):
                    continue   # Zeiterfassung, Netzwerkbetrieb: a one-word application or department; never by a suffix alone
                elif cls:
                    out.extend(_classed_items(text, a, b, cls, blocked, weak=False, login_ok=label in _LOGIN_LABELS))
            j += 1
        i = j
    return out


_STREET_RE = re.compile(
    r"(?<![\w-])(?P<v>[A-ZÄÖÜ][\wäöüß.-]*(?:[ \t][A-ZÄÖÜ][\wäöüß.-]*){0,2}(?:[ \t-]?)(?:[Ss]traße|[Ss]trasse|[Ss]tr\.|"
    r"weg|[Ww]eg|allee|[Aa]llee|platz|[Pp]latz|gasse|[Gg]asse|ring|[Rr]ing|damm|[Dd]amm|ufer|[Uu]fer|chaussee|"
    r"[Cc]haussee|steig|markt|[Mm]arkt|promenade)[ \t]+\d{1,4}[ \t]?[a-z]?(?:[-/]\d{1,4})?)(?![\w-])")
_STREET2_RE = re.compile(r"(?<![\w-])(?P<v>(?:Am|An der|Auf dem|Im|In der|Zum|Zur)[ \t]+[A-ZÄÖÜ][\wäöüß-]+[ \t]+\d{1,4}[a-z]?)(?![\w-])")
_PLZ_CITY_RE = re.compile(r"(?<![\w.-])(?:D-\d{5}|(?:A-|CH-)\d{4}|\d{5})[ \t]+(?P<v>[^\W\d_a-zäöüß](?:[^\W\d_A-ZÄÖÜ]+|[^\W\d_a-zäöüß]{2,})(?:(?:[ \t](?:am|an|im|der|bei|ob)[ \t]|[ \t-])[^\W\d_a-zäöüß](?:[^\W\d_A-ZÄÖÜ]+|[^\W\d_a-zäöüß]{2,})){0,2})(?![\w-])")
_EN_STREET_RE = re.compile(r"(?<![\w-])(?P<v>\d{1,5}[ \t]+[A-Z][a-z]+(?:[ \t][A-Z][a-z]+){0,2}[ \t]+(?:Street|St\.|Road|Rd\.|Avenue|Ave\.|Lane|Drive|Dr\.|Boulevard|Blvd\.|Square|Way|Place))(?![\w-])")
_RU_STREET_RE = re.compile(r"(?<![\w-])(?<!и[ \t])(?<!т\.[ \t])(?<!т\.)(?P<v>(?:ул\.|улица|пр\.|проспект|пер\.|переулок|наб\.|набережная|пл\.|площадь|б-р|бульвар|ш\.|шоссе)[ \t]*[А-ЯЁ][а-яё-]+(?:[ \t][А-ЯЁ][а-яё-]+){0,2}(?:,?[ \t]*(?:д\.|дом)?[ \t]*\d{1,4}[а-я]?)?)(?![\w-])")
_RU_CITY_RE = re.compile(r"(?<![\w\d-])(?<!\d[ \t])(?<!\d)(?:г\.|город)[ \t]*(?P<v>[А-ЯЁ][а-яё-]+(?:[ \t][А-ЯЁ][а-яё-]+)?)(?![\w-])")
_PLACE_DATE_RE = re.compile(r"(?m)^[ \t]*(?P<v>[^\W\d_a-zäöüß][^\W\d_A-ZÄÖÜ-]+(?:[ \t][^\W\d_][^\W\d_A-ZÄÖÜ-]+){0,2}),[ \t]+(?:den|am|im|il|le|)[ \t]*\d{1,2}\.?[ \t]*(?:[^\W\d_a-zäöüß][^\W\d_A-ZÄÖÜ]+|[а-яё]{3,8}|\d{1,2}\.)[ \t]*\d{2,4}")
_POSTFACH_RE = re.compile(r"(?<![\w-])(?P<v>(?:Postfach|P\.?O\.? Box|PO Box)[ \t]+\d{1,8})(?![\w-])")


def _address_candidates(text: str, blocked) -> list[tuple[int, int, str]]:
    out = []
    for rx in (_STREET_RE, _STREET2_RE, _EN_STREET_RE, _RU_STREET_RE, _RU_CITY_RE, _POSTFACH_RE, _PLZ_CITY_RE, _PLACE_DATE_RE):
        for m in rx.finditer(text):
            a, b = m.start("v"), m.end("v")
            if blocked.hit(a, b):
                continue
            if rx is _PLACE_DATE_RE and all(_known_word(w) for w in m.group("v").split()):
                continue
            if rx is _RU_STREET_RE and not re.search(r"\d|,", m.group("v")) and not re.match(r"[ \t]*(?:,|д\.|дом|\d|$)", text[m.end():m.end() + 6]):
                continue   # "и пр. Миграция данных": the abbreviation of "и прочее", no street without a number
            if rx is _STREET2_RE:
                noun = m.group("v").split()[-2]
                if _known_word(noun) and not re.search(r"\b\d{5}\b", text[m.end():m.end() + 80]):
                    continue   # Am Standort 2 laufen 40 VMs: a known noun and no postcode nearby is no street
            if rx is _PLZ_CITY_RE:
                city = m.group("v")
                before = text[max(0, m.start() - 16):m.start()]
                if _known_word(city) or re.search(r"[\d.]$", before.rstrip()):
                    continue
                if re.search(r"(?i)(?:\b(?:rund|etwa|ca|circa|über|unter|knapp|als|zu|mindestens|maximal|insgesamt|weitere|"
                             r"nur|noch|dazu|gibt|sind|haben|hat|von|mit|auf|about|around|over|under|roughly|nearly|almost|"
                             r"some|than|to|approx)\.?)[ \t]*$", before):
                    continue   # rund 30000 Postfächer: a quantity, not a postcode
            out.append((a, b, "place"))
    return out


_RU_COMPANY_NOUN = (r"(?:компани(?:я|и|ей|ею|ю|ях|ям|ями)|фирм(?:а|ы|е|у|ой|ою|ах|ам|ами)|заказчик(?:а|у|ом|е|и|ов|ам)?|"
                    r"клиент(?:а|у|ом|е|ы|ов|ам)?|партн[её]р(?:а|у|ом|е|ы|ов|ам)?|"
                    r"банк(?:а|у|ом|е)?|холдинг(?:а|у|ом|е)?|фонд(?:а|у|ом|е)?|гк|группа[ \t]+компаний|группы[ \t]+компаний|"
                    r"группе[ \t]+компаний|группой[ \t]+компаний|корпораци[яиейю]|концерн(?:а|у|ом|е)?|поставщик(?:а|у|ом|е)?|"
                    r"подрядчик(?:а|у|ом|е)?|исполнител[ьяюем]|оператор(?:а|у|ом|е)?|провайдер(?:а|у|ом|е)?|интегратор(?:а|у|ом|е)?)")
_FIRMA_RE = re.compile(
    r"(?i)(?<![\w-])(?:Firma|Fa\.|company|%s)"
    r"[ \t]+(?P<v>(?-i:[A-ZÄÖÜА-ЯЁ])[\w'’-]*(?:[ \t]+(?-i:[A-ZÄÖÜА-ЯЁ])[\w'’-]*){0,3})(?![\w-])" % _RU_COMPANY_NOUN)
_RU_QUOTED_RE = re.compile(
    r"(?i)(?<![\w-])(?:%s|ООО|ОАО|ЗАО|ПАО|АО|НКО|ГУП|ФГУП|ТОО|ИП|АНО|МУП|ГБУ|ФГБУ|OOO|ZAO|PAO|OAO|TOO)"
    r"[ \t]*[«\"„“](?P<v>[^»\"“”\n]{2,60}?)[»\"“”]" % _RU_COMPANY_NOUN)
_RU_COMPANY_RE = re.compile(
    r"(?<![\w-])(?:ООО|ОАО|ЗАО|ПАО|АО|НКО|ГУП|ФГУП|ТОО|ИП|АНО|МУП|ГБУ|ФГБУ|OOO|ZAO|PAO|OAO|TOO)"
    r"[ \t]+(?P<v>[A-ZÄÖÜА-ЯЁ][\w'’-]*(?:[ \t]+[A-ZÄÖÜА-ЯЁ][\w'’-]*){0,3})(?![\w-])")
_CYR_COMPANY_RE = re.compile(
    r"(?<![\w&.-])(?P<v>[А-ЯЁ][\w'’-]*(?:[ \t]+[А-ЯЁ][\w'’-]*){0,4})[ \t]*,?[ \t]+(?:%s)(?![\w])" % _FORM_ALT)
_RU_IP_RE = re.compile(r"(?<![\w-])ИП[ \t]+(?P<v>[А-ЯЁ][а-яё]+(?:[ \t]+[А-ЯЁ]\.){0,2})(?![\w-])")
_NAME_INITIAL_RE = re.compile(r"(?<![\w.-])(?P<v>[A-ZÄÖÜА-ЯЁ][a-zäöüßа-яё]{2,}[ \t]+[A-ZÄÖÜА-ЯЁ]\.)(?![\w-])")


_LOWER_LEGAL_RE = re.compile(r"(?<![\w-])(?P<v>[a-zäöüß][\w'’-]{2,}(?:[ \t][a-zäöüß][\w'’-]{2,}){0,3})[ \t]+(?:gmbh|ag|kg|ug|ohg|gbr|ltd|inc|llc|mbh)(?![\w-])")


def _lower_company_candidates(text: str, blocked) -> list[tuple[int, int, str]]:
    """A company typed in lower case with its legal form (nrgtz beratung gmbh in a chat): the unknown words before
    the form, known words at the edges trimmed."""
    out = []
    for m in _LOWER_LEGAL_RE.finditer(text):
        words = _value_words(text, m.start("v"), m.end("v"))
        # the brand stands after the last function word: "reden mit nrgtz gmbh" is nrgtz
        cut = max((i for i, w in enumerate(words) if w[2].casefold() in _GERMAN_FUNCTION
                   or w[2].casefold() in _FUNCTION_WORDS), default=-1)
        words = words[cut + 1:]
        while words and (_known_word(words[0][2]) or _generic_word(words[0][2]) or words[0][2].casefold() in _PRONOUNS):
            words = words[1:]
        while words and (_known_word(words[-1][2]) and words[-1][2].casefold() not in _GENERIC_COMPANY_WORDS):
            words = words[:-1]
        if not words or any(blocked.hit(w[0], w[1]) for w in words):
            continue
        if all(_known_word(w[2]) for w in words):
            continue
        if _plain_value(text[words[0][0]:words[-1][1]]):
            continue   # lantern gmbh: a plain word before the form, the company rule of lower case takes it whole
        out.append((words[0][0], words[-1][1], "unknown"))
    return out


def _firma_candidates(text: str, blocked) -> list[tuple[int, int, str]]:
    out = []
    for m in _FIRMA_RE.finditer(text):
        a, b = m.start("v"), m.end("v")
        words = _value_words(text, a, b)
        if not words or blocked.hit(a, b) or all(_known_word(w[2]) for w in words):
            continue
        out.append((words[0][0], words[-1][1], "company"))
    for rx in (_RU_QUOTED_RE, _RU_COMPANY_RE, _RU_IP_RE, _CYR_COMPANY_RE):
        for m in rx.finditer(text):
            a, b = m.start("v"), m.end("v")
            if rx is _CYR_COMPANY_RE:
                words = _value_words(text, a, b)
                while words and (_known_word(words[0][2]) or _generic_word(words[0][2])):
                    words = words[1:]
                if not words:
                    continue
                a = words[0][0]
            if not blocked.hit(a, b) and text[a:b].strip() and not all(_known_word(w) for w in text[a:b].split()):
                out.append((a, b, "company"))
    for m in _NAME_INITIAL_RE.finditer(text):
        a, b = m.start("v"), m.end("v")
        first = text[a:b].split()[0]
        if blocked.hit(a, b) or _known_word(first) or first.casefold() in _SECTION_WORDS:
            continue   # Szenario B., Exhibit B.: a section letter, not an initial
        out.append((a, b, "person"))
    return out


_SENTENCE_END_IN_RE = re.compile(r"[^\W\d_]\.(?=\s)")


def _spaced_after_title_candidates(text: str, blocked) -> list[tuple[int, int, str]]:
    """A title (Herr, Frau, Dr ...) before a letter spaced stretch: the stretch is a person."""
    out = []
    for m in _SPACED_RE.finditer(text):
        if blocked.hit(m.start(), m.end()):
            continue
        before = text[max(0, m.start() - 12):m.start()].rstrip(" \t.")
        raw_title = re.split(r"[\s.-]+", before)[-1] if before else ""
        title = raw_title.casefold()
        if (title in _TITLE_WORDS or title in _TITLES_EXTRA) and not (len(raw_title) >= 2 and raw_title.isupper()):
            out.append((m.start(), m.end(), "person"))
    return out


def _title_candidates_cut(text: str, blocked) -> list[tuple[int, int, str]]:
    """The title rule of the intake, cut at a full stop that ends a sentence between two name words ("Herr X.
    Tobias Y" is two sentences, not one person); a dot right after a title word (Dr.) is not a sentence end."""
    out = []
    for a, b in _title_candidates(text, blocked, titles=_TITLES_WIPE):
        before = text[:a].rstrip(" \t.")
        title = (re.split(r"[\s.]+", before)[-1] if before else "").lstrip("-")
        if title and not title[:1].isupper() and title.casefold() not in _TITLES_EXTRA:
            continue   # "ms Submillis": a unit, not a title; господин and г-ну are titles
        if len(title) >= 2 and title.isupper() and title.casefold() not in _RU_TITLES:
            continue   # DR Konzept, MS Teams, HR Portal, NAT Regel: an all-caps abbreviation is no title
        parts = re.split(r"[\s.]+", before)
        prev = parts[-2].casefold().strip(",;:") if len(parts) >= 2 else ""
        prev2 = parts[-3].casefold().strip(",;:") if len(parts) >= 3 else ""
        weekdays = ("mo", "di", "mi", "do", "fr", "sa", "so")
        if title.casefold() in ("fr", "hr", "mo", "di", "mi", "do", "sa", "so") and (
                prev in weekdays or (prev in ("bis", "und", "and", "to", "von") and prev2 in weekdays)
                or re.search(r"(?i)\b(?:mo|di|mi|do|fr|sa|so)\.?[-–/][ \t]*%s$" % re.escape(title), text[:a].rstrip(" \t."))):
            continue   # Mo bis Fr Supportzeiten, Mo.-Fr. Wartungsfenster: a weekday, not Frau; "Hr. X und Fr. Y" stays
        m = _SENTENCE_END_IN_RE.search(text, a, b)
        while m and text[a:m.end()].rstrip(".").split()[-1].casefold().rstrip(".") in _TITLE_WORDS:
            m = _SENTENCE_END_IN_RE.search(text, m.end(), b)
        end = m.end() - 1 if m else b
        # a role word after the title stays: Frau Projektleiterin Pomblet
        words = _value_words(text, a, end)
        while words and _role_word(words[0][2]):
            words = words[1:]
        if not words:
            continue
        out.append((words[0][0], end, "person"))
    return out


# --------------------------------------------------------------------------- the rule sets

def _wrap(rule, cls: str):
    def run(text: str, blocked):
        return [(a, b, cls) for a, b in rule(text, blocked)]
    run.__name__ = rule.__name__
    return run


_CN_RE = re.compile(r"(?im)(?<![\w-])CN=(?P<v>[^:;\n\"]{2,80})")
_DC_RE = re.compile(r"(?i)(?:DC=([^,\n]+),?)+")
_BY_VERBS_DE = ("erstellt", "vorgelegt", "genehmigt", "geprüft", "freigegeben", "präsentiert", "verfasst", "bearbeitet",
                "erarbeitet", "zusammengestellt", "gezeichnet", "unterschrieben", "eingereicht", "geändert", "überprüft",
                "reviewt", "vorbereitet", "moderiert", "protokolliert", "aufgenommen", "notiert", "gehalten")
_BY_VERBS_EN = ("prepared", "presented", "reviewed", "approved", "created", "written", "submitted", "authored",
                "compiled", "drafted", "edited", "modified", "updated", "signed", "owned", "maintained", "comment",
                "revision", "revised", "checked", "verified", "delivered", "hosted", "moderated", "recorded")
_BYLINE_RE = re.compile(
    r"(?im)(?<![\w-])(?:(?:%s)[ \t]+von|(?:%s)[ \t]+by)[ \t]+(?P<v>[^\W\d_][\w'’.-]*(?:[ \t]+[^\W\d_][\w'’.-]*){0,3})"
    % ("|".join(_BY_VERBS_DE), "|".join(_BY_VERBS_EN)))


_INITIALS_RE = re.compile(r"(?<![\w.])(?P<v>(?:[A-ZÄÖÜА-ЯЁ]\.[ \t]?){1,3}[A-ZÄÖÜА-ЯЁ][^\W\d_]{2,})(?![^\W\d_])")


def _initial_candidates_known(text: str, blocked) -> list[tuple[int, int, str]]:
    """The initial rule of the intake (X. Surname), not for a list letter: at a line start before a known word, in
    a lettered list (A. B. C. on neighbouring lines) or after a section word (Teil V. Betrieb)."""
    out = []
    for a, b in _initial_candidates(text, blocked):
        words = text[a:b].split()
        last = words[-1] if words else ""
        line_start = text.rfind("\n", 0, a) + 1
        at_line_start = not text[line_start:a].strip(" \t>*_-#|")
        head = text[:a].rstrip(" \t")
        prev = re.split(r"[\s.]+", head)[-1].casefold().strip(",;:") if head.strip() else ""
        if prev in _SECTION_WORDS or ((_known_word(last) or _common_word(last)) and at_line_start):
            continue   # Szenario B. Lift and Shift, Teil V. Betrieb, A. Einleitung: a section letter
        if at_line_start and _lettered_list(text, line_start):
            continue
        out.append((a, b, "person"))
    return out


def _initials_candidates(text: str, blocked) -> list[tuple[int, int, str]]:
    """Initials with dots before a surname, Latin or Cyrillic, one to three of them (Т. Surname, Т.И. Surname)."""
    out = []
    for m in _INITIALS_RE.finditer(text):
        a, b = m.start("v"), m.end("v")
        last = re.split(r"[. \t]+", text[a:b])[-1]
        if blocked.hit(a, b) or _known_word(last) or _generic_word(last):
            continue
        before = text[max(0, a - 3):a]
        if re.search(r"[^\W\d_]\.\s?$", before):
            continue   # z. B., u. a.
        head = text[:a].rstrip(" \t")
        prev = re.split(r"[\s.]+", head)[-1].casefold().strip(",;:") if head.strip() else ""
        line_start = text.rfind("\n", 0, a) + 1
        if prev in _SECTION_WORDS or (not text[line_start:a].strip(" \t>*_-#|") and _lettered_list(text, line_start)):
            continue   # Szenario B. Lift and Shift, a lettered list: a section letter, not an initial
        out.append((a, b, "person"))
    return out


def _byline_candidates(text: str, blocked) -> list[tuple[int, int, str]]:
    """Erstellt von X, Vorgelegt von X, Prepared by X, comment by X: the words after the verb and the particle."""
    out = []
    for m in _BYLINE_RE.finditer(text):
        span = _person_value(text, m.start("v"), m.end("v"), blocked, allow_lower=False, max_words=4, vocabulary=True)
        if span and any(_org_word(w) for w in m.group("v").split()):
            continue   # Reviewed by Architecture Board, Erstellt von Abteilung Netze: a body, not a person
        if span:
            out.append((span[0], span[1], "person"))
    return out
_SYSLOG_RE = re.compile(r"(?m)^(?:[A-Z][a-z]{2}[ \t]+\d{1,2}[ \t]+\d\d:\d\d:\d\d|\d{4}-\d\d-\d\dT[\d:.+Z-]+)[ \t]+(?P<host>[a-z][a-z0-9.-]*)[ \t]+\S+(?:\[\d+\])?:[ \t](?P<rest>.*)$")
_SYSLOG_USER_RE = re.compile(r"(?:\bfor(?:[ \t]+invalid[ \t]+user)?|\buser|\bsudo:|USER=|\bby|\bsession opened for user)[ \t]+(?P<v>[a-z][a-z0-9._-]{2,})(?![\w.-])")
_SUBJECT_RE = re.compile(r"(?im)^[ \t>*_]*(?:subject|betreff|тема)[ \t]*:[ \t]*(?:(?:aw|re|fw|fwd|wg|sv|antw|ответ|antwort)[ \t]*:[ \t]*)*(?P<v>[^\n]{1,120})")
_LONE_WORD_RE = re.compile(r"(?<![^\W\d_])(?P<v>[A-ZÄÖÜА-ЯЁ][^\W\d_]{2,})(?![^\W\d_])")


_IDENT_RE = re.compile(r"(?<![\w-])[^\W_]+(?:[_-][^\W_]+)+(?![\w-])|(?<![\w-])[^\W\d_a-z][^\W\d_A-Z]+(?:[^\W\d_a-z][^\W\d_A-Z]*)+(?![\w-])")
_COMPANY_PART_WORDS = frozenset(("gmbh", "ag", "kg", "ug", "ohg", "gbr", "ltd", "inc", "llc", "corp", "ev",
                                 "beratung", "consulting", "systemhaus", "holding", "group", "gruppe", "partner",
                                 "partners", "industries", "logistik", "logistics", "handel", "verlag", "versicherung",
                                 "immobilien", "spedition", "technik", "elektrotechnik", "maschinenbau"))


def _identifier_run_candidates(text: str, blocked) -> list[tuple[int, int, str]]:
    """Capitalised parts of an identifier or file name joined by underscores or hyphens (Angebot_Nrgtz_Beratung,
    Nrgtz-Beratung-Angebot): two or more in a row with an unknown word among them are a name inside the identifier;
    the parts alone are replaced, the rest of the identifier stays."""
    out = []
    for m in _IDENT_RE.finditer(text):
        token = m.group(0)
        if blocked.hit(m.start(), m.end()) or not any(c.isalpha() for c in token):
            continue
        if "_" not in token and "-" in token and token.count("-") < 2:
            # Soll-Konzept, Go-Live, Ist-Situation: a hyphenated compound of two known parts is a word; with an
            # unknown name-shaped first part (Nrgtz-Lösung, Nrgtz-seitig, Pomblet-Konzept) the first part is a name
            first, second = token.split("-", 1)
            if (first[:1].isupper() and _letters(first) >= 4 and _name_shaped(first) and not _known_word(first)
                    and not _generic_word(first) and (_known_word(second) or _generic_word(second) or second.islower())
                    and not any(c.isdigit() for c in first)):
                if not blocked.hit(m.start(), m.start() + len(first)):
                    out.append((m.start(), m.start() + len(first), "unknown"))
            continue
        if "_" not in token and "-" not in token:
            core = token
            for form in ("GmbH", "GMBH", "AG", "KG", "UG", "SE", "Ltd", "Inc", "LLC", "GbR", "OHG"):
                if core.endswith(form) and len(core) > len(form) + 3:
                    core = core[:-len(form)]   # NrgtzBeratungGmbH: the legal form closes the name
                    break
            parts = [(m.start() + x.start(), m.start() + x.end(), x.group(0)) for x in re.finditer(r"[^\W\d_a-z][^\W\d_A-Z]*", core)]
            parts = [x for x in parts if _letters(x[2]) >= 2]
            if core != token and parts and not all(_known_word(x[2]) and x[2].casefold() not in _GENERIC_COMPANY_WORDS
                                                   for x in parts) and not blocked.hit(m.start(), m.end()):
                out.append((m.start(), m.end(), "company"))   # NrgtzBeratungGmbH
                continue
            if not (parts and parts[0][2].casefold() in _FIRST_NAMES) and any(_known_word(x[2]) for x in parts):
                continue   # IntakeResult, RevealError: a known part makes a code identifier
        else:
            parts = [(m.start() + x.start(), m.start() + x.end(), x.group(0)) for x in re.finditer(r"[^_-]+", token)]
            lows = [x[2].casefold() for x in parts]
            if any(l in _COMPANY_PART_WORDS for l in lows):
                # angebot_nrgtz_beratung_gmbh, nrgtz-beratung-angebot: an unknown lower-case part next to a company
                # word is the brand
                for x in parts:
                    low = x[2].casefold()
                    if (_letters(x[2]) >= 4 and x[2].isalpha() and low not in _COMPANY_PART_WORDS
                            and not _known_word(x[2]) and not _generic_word(x[2]) and not blocked.hit(x[0], x[1])):
                        out.append((x[0], x[1], "unknown"))
        run: list[tuple[int, int, str]] = []
        for part in parts + [(0, 0, "")]:
            w = part[2]
            if w and w[:1].isupper() and w[1:].islower() and _letters(w) >= 2 and not any(c.isdigit() for c in w):
                run.append(part)
                continue
            if (len(run) >= 2 and any(not _person_known(x[2]) and not _generic_word(x[2]) for x in run)
                    and not any(x[2].casefold() in _FUNCTION_WORDS for x in run)):
                if not blocked.hit(run[0][0], run[-1][1]):
                    out.append((run[0][0], run[-1][1], "unknown"))
            run = []
    return out


_BARE_USER_HOST_RE = re.compile(r"(?<![\w.@-])(?P<local>[a-z][a-z0-9._-]{2,})@(?P<host>[a-z][a-z0-9-]{1,}(?:\.[a-z0-9-]+)*)(?::(?P<owner>[a-z][\w-]{2,})/)?(?![\w.@-])")
_DECORATORS = frozenset(("dataclass", "property", "staticmethod", "classmethod", "abstractmethod", "cached_property",
                         "wraps", "lru_cache", "contextmanager", "override", "overload", "pytest", "mock", "patch",
                         "task", "dag", "route", "app", "router", "bp", "api", "login_required", "receiver", "signal",
                         "command", "group", "option", "argument", "click", "cli", "fixture", "parametrize", "mark",
                         "skip", "skipif", "xfail", "timeout", "retry", "singledispatch", "total_ordering", "unique",
                         "verify", "validator", "field_validator", "model_validator", "root_validator", "pydantic",
                         "cache", "memoize", "profile", "deprecated", "experimental", "beta", "internal", "export",
                         "component", "injectable", "input", "output", "override", "test", "before", "after", "setup",
                         "teardown", "given", "when", "then", "step", "scenario", "feature", "tag", "media", "import",
                         "extends", "implements", "interface", "param", "return", "returns", "throws", "see", "since",
                         "author", "version", "deprecated", "link", "code", "value", "example", "brief", "file"))
_HANDLE_RE = re.compile(r"(?<![\w.@/-])@(?P<v>[a-z][\w-]{2,})(?P<slash>/)?")


def _host_piece_spans(text: str, a: int, b: int, blocked) -> list[tuple[int, int, str]]:
    """The unknown pieces of a host or inventory name (srv-pomblet-02: pomblet), four letters or more, no affix."""
    from awb.matcher import GLUE_AFFIXES
    out = []
    first = text[a:b].split(".")[0]
    for m in re.finditer(r"[a-z]{4,}", first.casefold()):
        piece = m.group(0)
        if piece in GLUE_AFFIXES or piece in _SYSTEM_USERS or _known_word(piece) or piece in _PUBLIC_PROVIDERS:
            continue
        x, y = a + m.start(), a + m.end()
        if not blocked.hit(x, y):
            out.append((x, y, "unknown"))
    return out


_INVENTORY_HOST_RE = re.compile(r"(?m)^[ \t]*(?P<host>[a-z][a-z0-9.-]{3,})[ \t]+(?=ansible_|[a-z_]+=)")
_USERS_LIST_RE = re.compile(r"(?i)\"(?:users|members|admins|logins|owners|assignees|reviewers|approvers|maintainers|accounts)\"[ \t]*:[ \t]*\[(?P<v>[^\]]*)\]")


def _inventory_candidates(text: str, blocked) -> list[tuple[int, int, str]]:
    """Hosts of an Ansible inventory line (pomblet-web01 ansible_host=...) and the logins of a JSON users list."""
    out = []
    for m in _INVENTORY_HOST_RE.finditer(text):
        out.extend(_host_piece_spans(text, m.start("host"), m.end("host"), blocked))
    for m in _USERS_LIST_RE.finditer(text):
        for item in re.finditer(r"\"([^\"]{3,40})\"", m.group("v")):
            v = item.group(1)
            if _login_value(v.lower()) is not None:
                a = m.start("v") + item.start(1)
                if not blocked.hit(a, a + len(v)):
                    out.append((a, a + len(v), "person"))
    return out


def _login_candidates(text: str, blocked) -> list[tuple[int, int, str]]:
    """ssh login@host without a domain, git@host:owner/repo, @handle of a code owners file: the login, the owner
    and the handle are wiped when they are no system user and no known word; the host labels are learned."""
    out = []
    for m in _BARE_USER_HOST_RE.finditer(text):
        if blocked.hit(m.start(), m.end()):
            continue
        local = m.group("local")
        if "." in m.group("host") and _MAIL_RE.match(text, m.start()):
            continue   # a real address, the MAIL token has it
        if _login_value(local) is not None or _PERSON_LOCAL_RE.fullmatch(local):
            out.append((m.start("local"), m.end("local"), "person"))
        if m.group("owner") and _login_value(m.group("owner")) is not None:
            out.append((m.start("owner"), m.end("owner"), "unknown"))
        out.extend(_host_piece_spans(text, m.start("host"), m.end("host"), blocked))
    for m in _HANDLE_RE.finditer(text):
        if blocked.hit(m.start("v"), m.end("v")) or _login_value(m.group("v")) is None:
            continue
        # @first.last of a chat: the surname after the dot goes with a first name of the list (the sweep of
        # 2026-12-05; @pytest.mark and @app.route open with no first name and stay decorators)
        tail = re.match(r"\.[a-z][a-z-]{2,}(?![\w.(-])", text[m.end("v"):]) if not m.group("slash") else None
        if tail and m.group("v") in _FIRST_NAMES and not blocked.hit(m.end("v"), m.end("v") + tail.end()):
            out.append((m.start("v"), m.end("v") + tail.end(), "person"))
            continue
        line_start = text.rfind("\n", 0, m.start()) + 1
        after = text[m.end():m.end() + 1]
        if text[line_start:m.start()].strip() == "" and (after in ("(", ".", "", "\n") or m.group("v") in _DECORATORS):
            continue   # @dataclass, @property, @pytest.mark: a decorator, not a mention
        out.append((m.start("v"), m.end("v"), "unknown" if m.group("slash") else "person"))
    # the owner segment of an scp-style git remote (git@host:owner/repo.git); the address part is a MAIL token
    for m in re.finditer(r"@[\w.-]+:(?P<owner>[a-z][\w-]{2,})/[\w.-]+", text):
        if not blocked.hit(m.start("owner"), m.end("owner")) and _login_value(m.group("owner")) is not None:
            out.append((m.start("owner"), m.end("owner"), "unknown"))
    return out


_HEADING_RE = re.compile(r"(?m)^#{1,6}[ \t]+(?P<v>[^\n]{2,60})[ \t]*$")


def _subject_candidates(text: str, blocked) -> list[tuple[int, int, str]]:
    """A subject line or a Markdown heading (a sheet name): a lone unknown name-shaped word in it (AW: Pomblet,
    ## Pomblet) is a name or a product, [name]."""
    out = []
    for m in list(_SUBJECT_RE.finditer(text)) + list(_HEADING_RE.finditer(text)):
        words = _value_words(text, m.start("v"), m.end("v"))
        if len(words) != 1:
            continue
        a, b, w = words[0]
        if blocked.hit(a, b) or not _NAME_SHAPE_RE.fullmatch(w) or not w[:1].isupper() or w.isupper() \
                or _known_word(w) or codes.is_code(w) or text[b:b + 1].isdigit() or re.match(r"[ \t]+\d", text[b:b + 4]):
            continue   # Лист1, Sheet2, Slide 1, Welle 2: a word with a number is a label, no name
        out.append((a, b, "person" if w.casefold() in _FIRST_NAMES else "unknown"))
    return out


_LONE_LINE_RE = re.compile(r"(?m)^[ \t]*(?P<v>[^\W\d_][\w'’-]{2,})[ \t]*\n[ \t]*(?P<next>[^\n]{3,80})$")


def _syslog_candidates(text: str, blocked) -> list[tuple[int, int, str]]:
    """The host field and the user of a syslog line (sshd: Accepted password for tpomblet, sudo: tpomblet)."""
    out = []
    for m in _SYSLOG_RE.finditer(text):
        host = m.group("host")
        for part in re.finditer(r"[a-z]{4,}", host.split(".")[0]):
            w = part.group(0)
            if not _known_word(w) and w not in _SYSTEM_USERS:
                a = m.start("host") + part.start()
                if not blocked.hit(a, a + len(w)):
                    out.append((a, a + len(w), "unknown"))
        for u in _SYSLOG_USER_RE.finditer(m.group("rest")):
            v = u.group("v")
            if _login_value(v) is not None:
                a = m.start("rest") + u.start("v")
                if not blocked.hit(a, a + len(v)):
                    out.append((a, a + len(v), "person"))
    return out


_HYPHEN_BREAK_RE = re.compile(r"(?m)^[ \t]*(?P<v>[^\W\d_][\w'’]{2,})-[ \t]*\n[ \t]*(?P<next>[^\n]{3,80})$")


def _hyphen_break_candidates(text: str, blocked) -> list[tuple[int, int, str]]:
    """A word that ends in a hyphen at a line end before a company line: the brand of a hyphenated company broken
    at its hyphen (Nrgtz-\\nBeratung GmbH)."""
    out = []
    for m in _HYPHEN_BREAK_RE.finditer(text):
        w, nxt = m.group("v"), m.group("next")
        if not w[:1].isupper() or _known_word(w) or _generic_word(w) or blocked.hit(m.start("v"), m.end("v")):
            continue
        if _COMPANY_RE.search(nxt):
            out.append((m.start("v"), m.end("v"), "company"))
    return out


def _lone_line_candidates(text: str, blocked) -> list[tuple[int, int, str]]:
    """A lone unknown capitalised word on a line of its own, followed by a company line (a legal form) or a role
    line: the signer of a mail without a closing phrase."""
    out = []
    for m in _LONE_LINE_RE.finditer(text):
        w, nxt = m.group("v"), m.group("next")
        if not w[:1].isupper() or _person_known(w) or _generic_word(w) or blocked.hit(m.start("v"), m.end("v")):
            continue
        words = nxt.split()
        if _COMPANY_RE.search(nxt) or (words and all(_role_word(x) or _known_word(x) for x in words)
                                             and any(_role_word(x) for x in words)):
            out.append((m.start("v"), m.end("v"), "person"))
    return out


_TWO_LINE_NAME_RE = re.compile(r"(?m)^[ \t]*(?P<first>[^\W\d_][\w'’-]{1,})[ \t]*\n(?=[ \t]*(?P<last>[^\W\d_][\w'’-]{2,})[ \t]*$)")
"""The second line is a lookahead, so a heading over the first name does not swallow the pair below it."""


def _two_line_name_candidates(text: str, blocked) -> list[tuple[int, int, str]]:
    """A first name of the list on a line of its own, an unknown capitalised word on the next line: the boxes of
    an org chart, a contact slide, a signature laid out in two paragraphs."""
    out = []
    for m in _TWO_LINE_NAME_RE.finditer(text):
        first, last = m.group("first"), m.group("last")
        if not last[:1].isupper() or _person_known(last) or _generic_word(last) or not _name_shaped(last):
            continue
        if first.casefold() not in _FIRST_NAMES:
            # an unknown capitalised word over another unknown one, a role or company line below: a name box
            nxt = text[m.end():m.end() + 80].split("\n")[1] if text[m.end():m.end() + 80].count("\n") >= 1 else ""
            words = nxt.split()
            if not (first[:1].isupper() and _name_shaped(first) and not _person_known(first) and not _generic_word(first)
                    and words and (_COMPANY_RE.search(nxt) or (all(_role_word(x) or _known_word(x) for x in words)
                                                                      and any(_role_word(x) for x in words)))):
                continue
        if blocked.hit(m.start("first"), m.end("last")):
            continue
        out.append((m.start("first"), m.end("first"), "person"))
        out.append((m.start("last"), m.end("last"), "person"))
    return out


def _sent_to_after_slash(text: str, m: re.Match, glued: re.Match, word: str) -> bool:
    """support/NAME, team/NAME: a first name after a slash that is the name of a person (C-40). Only when the piece
    before the slash is one lower-case team or role word (support, team, helpdesk, vertrieb ...) after a blank, nothing of a path goes on after the name (a
    slash, a dot or a hyphen) and the name is no word of the lists (Max, Iris). A metric pair (avg/Max, p95/Max) and
    a path (src/NAME/main.py, images/NAME) keep the slash as glue (R-4)."""
    before = glued.group(1)
    start = m.start() - len(glued.group(0))
    return (glued.group(2) == "/" and before.islower() and before in _ORG_WORDS
            and (start == 0 or text[start - 1] in " \t\n") and text[m.end():m.end() + 1] not in ("/", ".", "-")
            and not _known_word(word) and not _dictionary_word(word))


_SENTENCE_LEADS = frozenset("""der die den dem und oder aber also dann danke weil dass wenn ob mit von vom für bei
an auf nach ja nein okay ok gut genau and but then thanks with ask so da doch nur auch noch""".split())
"""A word that stands capitalised before a first name only because it opens the sentence (Der Ralf hat, Und Katrin
macht, Danke Henrik): it makes no run of names with it."""


def _plain_noun(word: str) -> bool:
    """A capitalised word after a first name that is a weekday or a month (kommt Lena Montag): a word of the
    sentence, no surname the run rule would read. A dictionary word is not enough: Grace Period is a term."""
    low = word.casefold()
    return low not in _FIRST_NAMES and low in _MONTHS_DAYS


_PERSON_VERBS = (r"sagt|sagte|meint|meinte|weiß|wusste|fragt|fragte|kennt|schreibt|schrieb|schickt|klärt|prüft|"
                 r"entscheidet|bestellt|kümmert|glaubt|denkt|erklärt|antwortet|says|said|knows|asked|thinks|wrote")
_SPOKEN_BEFORE_RE = re.compile(r"(?<![\w-])(?P<v>[A-ZÄÖÜ][^\W\d_]{3,})[ \t]+(?:%s)(?![\w-])" % _PERSON_VERBS)
_SPOKEN_ASK_RE = re.compile(r"(?i:(?<![\w-])(?:frag|frage|fragt|fragen|ask)(?:[ \t]+(?:ich|wir|du|mal|doch|bitte|dann|"
                            r"noch|einfach))*(?:[ \t]+(?:den|die|dem|der))?)[ \t]+(?P<v>[A-ZÄÖÜ][^\W\d_]{3,})(?![\w-])")


def _spoken_name_candidates(text: str, blocked) -> list[tuple[int, int, str]]:
    """A person of a spoken sentence whose first name no list holds (ask 2026-11-30-tcp-xjg4-1): one capitalised
    word no list knows right before a verb only a person does (X sagt, X meint, X weiß) or right after a request to
    ask (frag ich den X). The learned forms carry it to the other places of the import (mit X nächste Woche). A
    known word, a product, a technical term and a word the text writes in lower case are never taken."""
    out = []
    lows = None
    for rx in (_SPOKEN_BEFORE_RE, _SPOKEN_ASK_RE):
        for m in rx.finditer(text):
            v = m.group("v")
            a, b = m.start("v"), m.end("v")
            if (blocked.hit(a, b) or v.isupper() or not _name_shaped(v) or _known_word(v) or _dictionary_word(v)
                    or _generic_word(v) or codes.is_code(v) or _compound_known(v.casefold())):
                continue
            if lows is None:
                lows = set(x.casefold() for x in re.findall(r"(?<![\w.@/-])[a-zäöüß]{3,}(?![\w.@/-])", text))
            if v.casefold() in lows:
                continue
            out.append((a, b, "person"))
    return out


_HEAD_LINE_RE = re.compile(r"(?m)^[ \t]{0,3}(?:#{1,6}[ \t]+(?P<h>[^\n]+?)[ \t#]*$|\*\*(?P<b>[^*\n]{2,80})\*\*[ \t]*$"
                         r"|(?P<s>[^\n|]{2,80})\n[ \t]*(?:={3,}|-{3,})[ \t]*$)"
                           r"|(?:(?<=\n\n)|\A)[ \t]*(?P<l>[^\n|.:;,!?]{2,50})[ \t]*(?=\n[ \t]*\n)"
                           r"|(?:(?<=\n\n)|\A)[ \t]*(?P<k>[^\n|.:;,!?]{2,50}):?[ \t]*(?=\n[ \t]*(?:[-*•–]|\d{1,2}[.)])[ \t])")
_HEADING_WORD_RE = re.compile(r"(?<![\w./@\\-])[A-ZÄÖÜ][^\W\d_]{3,}(?![\w./@\\]|-\d)")
_HEADING_MIN_WORDS = 30
_HEADING_GLUED_RE = re.compile(r"(?<![\w./@\\-])(?P<v>[A-ZÄÖÜ][a-zäöüß]{3,})(?P<t>[A-ZÄÖÜ][^\W\d_]+|\d{1,4})"
                               r"(?![\w./@\\])")
"""A name glued to a product word or a number in a heading (NAMECloud, NAMENet, NAME2): its letters before the
capital or the digits."""
_COMPANY_TAILS = _GENERIC_COMPANY_WORDS | frozenset(("systemhaus", "gruppe", "group", "holding", "werke", "stadtwerke"))


def _heading_name_candidates(text: str, blocked) -> list[tuple[int, int, str]]:
    """A word no list knows in a heading of a document (# ..., a bold line, an underlined title): a name of the
    customer or of a third party (ask 2026-11-29-tcp-s5i3-1: a company with no legal form stood only in headings,
    where the run rule reads the capitals of a German text as nouns). Only in a text of a document's length (a
    comment of a code file is none), only a capitalised word of four letters or more that is no known word, no
    dictionary, vendor or technical word, no compound of known nouns, no code and that the text never writes in
    lower case. A company word right after it (Systemhaus, Consulting, Gruppe) goes with it as a company."""
    if len(_WORD_RE.findall(text[:20_000])) < _HEADING_MIN_WORDS:
        return []
    out = []
    lows = None
    for h in _HEAD_LINE_RE.finditer(text):
        group = next(g for g in "hbslk" if h.group(g) is not None)
        if group in "lk" and len(h.group(group).split()) > 4:
            continue   # a lone line of up to four words between blank lines or right above a list (the name over a
            # block of action items, ask 2026-11-30-tcp-bytg-15): a heading of a text without marks
        base = h.start(group)
        line = h.group(group)
        for m in _HEADING_WORD_RE.finditer(line):
            w = m.group(0)
            a, b = base + m.start(), base + m.end()
            if (blocked.hit(a, b) or not _name_shaped(w) or _known_word(w) or _dictionary_word(w) or _generic_word(w)
                    or codes.is_code(w) or codes.is_project_code(w) or _compound_known(w.casefold())
                    or _noun_compound(w) or w.casefold() in _FIRST_NAMES or (w.isupper() and len(w) <= 4)):
                continue
            if lows is None:
                lows = set(x.casefold() for x in re.findall(r"(?<![\w.@/-])[a-zäöüß]{3,}(?![\w.@/-])", text))
            if w.casefold() in lows:
                continue
            cls = "unknown"
            tail = re.match(r"[ \t]+([^\W\d_]{3,})(?![\w-])", line[m.end():])
            if tail and tail.group(1).casefold() in _COMPANY_TAILS:
                b = base + m.end() + tail.end()
                cls = "company"
            out.append((a, b, cls))
        for m in _HEADING_GLUED_RE.finditer(line):
            w, t = m.group("v"), m.group("t")
            a, b = base + m.start("v"), base + m.end("v")
            whole = m.group(0)
            if (blocked.hit(a, b) or not (t.isdigit() or _product_word(t) or t.casefold() in _COMPANY_TAILS)
                    or _technical_word(whole) or _known_word(whole) or _dictionary_word(whole)
                    or _product_inflection(whole) or not _name_shaped(w) or _known_word(w) or _dictionary_word(w)
                    or _generic_word(w) or _technical_word(w) or _compound_known(w.casefold()) or _noun_compound(w)
                    or w.casefold() in _FIRST_NAMES):
                continue
            if lows is None:
                lows = set(x.casefold() for x in re.findall(r"(?<![\w.@/-])[a-zäöüß]{3,}(?![\w.@/-])", text))
            if w.casefold() in lows or whole.casefold() in lows:
                continue
            out.append((a, b, "unknown"))
    return out


_NUMBERED_LABEL_RE = re.compile(r"(?m)^[ \t]*(?P<v>[^\W\d_]{2,})(?P<n>\d{1,3})[ \t]*:?[ \t]*"
                                r"(?:\d{1,2}:\d{2}(?::\d{2})?[ \t]*)?\r?$")


@functools.lru_cache(maxsize=16)
def numbered_label_spans(text: str) -> frozenset[tuple[int, int]]:
    """The letters of every numbered label on a line of its own (Lea1, User2, Trainee3; a colon or a time after it
    may follow) whose letters stand on such lines with two different numbers or more: a speaker or an account label of
    a transcript or a log, no name (ask 2026-12-07-tcp-7zmx-1, four trainees became [person 1]1 .. [person 1]4). A
    name glued to a digit anywhere else (srv-name-01, a lone name01) is not such a label."""
    seen: dict[str, set[str]] = {}
    spans: dict[str, list[tuple[int, int]]] = {}
    for m in _NUMBERED_LABEL_RE.finditer(text):
        low = m.group("v").casefold()
        seen.setdefault(low, set()).add(m.group("n").lstrip("0") or "0")
        spans.setdefault(low, []).append((m.start("v"), m.end("v")))
    return frozenset(s for low, nums in seen.items() if len(nums) >= 2 for s in spans[low])


def _lone_first_name_candidates(text: str, blocked) -> list[tuple[int, int, str]]:
    """A first name of the list standing alone in prose (Markus hat die Firewall gebaut), capitalised, not a word
    of the public corpus and not written in lower case elsewhere in the text."""
    out = []
    lows = None
    for m in _LONE_WORD_RE.finditer(text):
        w = m.group("v")
        if not w[:1].isupper() or w.isupper() or w.casefold() not in _FIRST_NAMES or blocked.hit(m.start(), m.end()):
            continue
        if text[m.end():m.end() + 1].isdigit() and (m.start("v"), m.end("v")) in numbered_label_spans(text):
            continue   # Lea1 .. Lea4 on lines of their own: speaker labels (ask 2026-12-07-tcp-7zmx-1)
        if w.casefold() in _UNIT_WORDS or w.casefold() in _ABBREVIATIONS:
            continue   # Max. Bandbreite is an abbreviation
        if _quantity_abbreviation(text, m.start("v"), m.end("v")):
            continue   # Max size 1000 Mbit/s, Max EIPs: maximum (tcp-x7k2 2026-12-09)
        if text[m.end():m.end() + 1] == "." and (len(w) <= 3 or w.casefold() in _MONTHS_DAYS
                                                 or text[m.end() + 1:m.end() + 2].strip()):
            continue   # Jan. 2026, Jonas.Vrelkam: a dot that ends no sentence; "Das macht Henrik." ends one
        glued = re.search(r"([^\W_]+)([-_/.])\Z", text[max(0, m.start() - 40):m.start()])
        # \Z, not $: $ also matches before a line break, and "fertig.\n" before a name that opens the next line is
        # no identifier (follow-up of ask 2026-12-07-tcp-7zmx-1)
        if glued and _sent_to_after_slash(text, m, glued, w):
            glued = None   # support/NAME: a name sent to (C-40)
        if glued and glued.group(1).casefold() not in _FIRST_NAMES or text[m.end():m.end() + 1] == "_":
            continue   # QwenVL-Max, Max_concurrency: a piece of a product name or an identifier (B-117)
        prev =re.search(r"([^\W\d_][\w'’-]*)[ \t]+$", text[max(0, m.start() - 40):m.start()])
        nxt = re.match(r"[ \t]+([^\W\d_][\w'’-]*)", text[m.end():m.end() + 40])
        if prev and prev.group(1)[:1].isupper() and prev.group(1).casefold() not in _SENTENCE_LEADS:
            continue   # part of a run of capitalised words, the run rule's business
        if nxt and nxt.group(1)[:1].isupper() and not _plain_noun(nxt.group(1)):
            continue   # the same; "Der Ralf hat", "Und Katrin macht", "kommt Lena Montag" are no run (tcp-xjg4)
        if re.match(r"[ \t]+\d", text[m.end():m.end() + 4]):
            continue   # Julia 1.9 is a language, not a person
        if nxt and nxt.group(1).casefold() in _PARTICLE_WORDS | {"of", "del", "da"}:
            continue   # Bill of Materials, Thomas von X: the particle rule decides
        if lows is None:
            lows = set(x.casefold() for x in re.findall(r"(?<![\w.@/-])[a-zäöüß]{3,}(?![\w.@/-])", text))
        if w.casefold() in lows:
            continue
        if _product_list_item(text, m.start("v"), m.end("v")):
            continue   # Kafka, ClickHouse, NAME, Impala: a product that shares a first name (ask 2026-12-08-tcp-7zmx-1)
        if w.casefold() in _PRODUCT_FIRST_NAMES and _section_number_before(text, m.start("v")):
            continue   # | 5.3 | Julia |: a product of the lists that shares a first name, where a requirement names its
            # term (B-143, ask 2026-12-16-tcp-bqxi-10)
        out.append((m.start("v"), m.end("v"), "person"))
    return out


_LIST_ITEM_MIN = 4
"""The other items a comma list needs, all of them products or terms, before a first name in it reads as a product."""
_LIST_BOUNDS = "\n:;()[]"
_LIST_AND_RE = re.compile(r"[ \t]+(?:and|or|und|oder|with|mit)[ \t]+")


def _product_word(word: str) -> bool:
    """A capitalised word of a product list: a technical word, a product, vendor or platform name of the lists or a
    known word, and never a first name (Spark, HBase, ClickHouse, ZooKeeper, HDFS)."""
    word = word.strip(".,;:!?()[]\"'")
    if not word[:1].isupper() or word.casefold() in _FIRST_NAMES:
        return False
    return _technical_word(word) or _known_word(word) or _dictionary_word(word)


def _product_list_item(text: str, a: int, b: int) -> bool:
    """A first name that is a whole item of a comma list of products on its line (Hive, Presto, ClickHouse, NAME,
    Impala, Kudu and more): both neighbours and at least `_LIST_ITEM_MIN` other items are product words, every other
    item opens with one and no other item opens with a first name. A first name with a surname is no item of its own
    and a list of persons has first names in it: both stay candidates."""
    start = max(text.rfind(c, 0, a) for c in _LIST_BOUNDS) + 1
    ends = [i for i in (text.find(c, b) for c in _LIST_BOUNDS) if i >= 0]
    end = min(ends) if ends else len(text)
    items: list[tuple[int, int]] = []
    pos = start
    for piece in re.split(r"(,)", text[start:end]):
        if piece != ",":
            items.append((pos, pos + len(piece)))
        pos += len(piece)
    index = next((i for i, (x, y) in enumerate(items) if x <= a and b <= y), None)
    if index is None or text[a:b] != text[items[index][0]:items[index][1]].strip().rstrip("."):
        return False   # the first name is not the whole item: "NAME Vrelkam", "with NAME"
    others = []
    for i, (x, y) in enumerate(items):
        if i == index:
            continue
        piece = _LIST_AND_RE.split(text[x:y].strip())
        piece = piece[-1] if i == 0 else piece[0]   # "Managed: Kafka" opens late, "ZooKeeper and more" ends early
        words = piece.split()
        if not words or words[0].strip(".").casefold() in _FIRST_NAMES:
            return False
        others.append(_product_word(words[0]))
    if len(others) < _LIST_ITEM_MIN or not all(others):
        return False
    return index > 0 and index < len(items) - 1


# --------------------------------------------------------------------------- names in lower case (ask 2026-12-04-tcp-qg4v-1)

_LOWER_COMMON = frozenset(_word_lists.load_plain(_word_lists.COMMON_FILE))
_TALK_WORDS = _word_lists.talk_words() - _FIRST_NAMES
"""The everyday words of rules/talk-words.txt (siebenhundert, wochenende): never a surname after a first name."""
_LOWER_TECH = frozenset(t.casefold() for t in _word_lists.load_plain(_word_lists.TECH_FILE, fold=False))
"""The plain English words and the technical terms with the first names in them (rules/common-words.txt,
rules/tech-terms.txt): a lower-case word on them is a word, even when a person carries it as a name (hugo, nova)."""
_LOWER_NAME_WORDS = frozenset("""wolf rob till iris kai mason carol dirk ruth charlie victor oscar mike malte matt nick
horst jasmin marina nadir will may can art bill mark max frank grace rosa ernst august jan june april anders lasse""".split())
"""First names of rules/first-names.txt that a lower-case text writes as an ordinary word (the wolf, till, malte, matt,
nick a name, iris the dataset) or as a letter of the spelling alphabet (charlie, victor, oscar, mike): never a name
alone in lower case; a surname right after one still makes the pair a name (frank mölkert)."""
_LOWER_SURNAME_WORDS = frozenset("""bauer koch fischer richter keller kaiser könig jäger vogel engel horn busch winter
sommer stein hahn hirsch herzog graf wolf fuchs bach sauer schuster schreiber metzger maurer gärtner fleischer kellner
brenner krämer kramer becker weber schneider braun klein lang lange jung kurz stark roth schwarz weiß weiss groß gross
fink frank franke ernst peters thomas martin otto paul simon ludwig walter werner arnold lorenz friedrich heinrich
dietrich albrecht kraus krause vetter marx kunz busse pohl haas hess hesse sander wendt kolb hauser""".split())
"""Common German surnames of awb.dewords.SURNAMES that are also a German noun, adjective or first name (der koch, im
winter, klein): in lower case only after a first name or a title."""
_LOWER_TITLES = frozenset(("herr", "herrn", "frau", "mr", "mrs", "ms", "dr", "prof", "kollege", "kollegin"))
_DEVICE_WORDS = frozenset(("pc", "laptop", "notebook", "nb", "desktop", "macbook", "mac", "rechner", "workstation",
                           "ws", "client", "handy", "phone", "iphone", "tablet", "dev", "vm", "srv", "server", "box",
                           "lab", "test", "build", "jump", "wsl", "win", "linux", "home"))
"""The other part of a personal machine name (svenjapc, srv-svenja, zdravimir-laptop)."""
_PERSONAL_DEVICES = frozenset(("pc", "laptop", "notebook", "nb", "desktop", "macbook", "rechner", "workstation",
                               "handy", "phone", "iphone", "tablet"))
"""The device words next to which a word no list knows is the owner of the machine (zdravimir-laptop)."""
_LOWER_TOKEN_RE = re.compile(r"(?<![\w@/\\.%$&=#:-])(?P<v>[a-zäöüß][a-zäöüß'’]*(?:-[a-zäöüß0-9]+)*[a-z0-9äöüß]*)"
                             r"(?![\w@/\\(=-]|\.[\w])")
_GLUED_RE = re.compile(r"(?<![\w@/\\.-])(?P<v>[a-z][a-z0-9]{4,}(?:-[a-z0-9]+)*)(?![\w@/\\(=-]|\.[\w])")
_LOWER_COMPANY_WORDS = frozenset(("consulting", "consultants", "systems", "systeme", "solutions", "software",
                                  "logistik", "logistics", "technologies", "technology", "group", "gruppe", "holding",
                                  "partners", "bank", "versicherung", "industries", "engineering", "networks",
                                  "telecom", "telekom", "telco", "mobile", "mobil", "mobilfunk", "wireless",
                                  "communications", "kommunikation", "media", "medien", "energie", "energy",
                                  "spedition", "immobilien", "verlag", "werke", "labs", "agentur", "agency",
                                  "systemhaus", "stadtwerke", "netz", "netze", "informatik", "beratung"))
"""Words that end a company name (oxtrel telecom, plozmar consulting): after a word no list knows, a company even in
lower case."""
_LOWER_FIRMA_RE = re.compile(r"(?<![\w-])(?:firma|fa\.|company|unternehmen|arbeitgeber)[ \t]+(?P<v>[a-zäöüß][\w'’-]{2,})"
                             r"(?![\w-])")
_LOWER_FORM_RE = re.compile(r"(?<![\w-])(?P<v>[a-zäöüß][\w'’-]{2,})[ \t]+(?:gmbh|ltd|inc|llc|ohg|gbr|plc|mbh)\.?(?![\w-])")


def _lower_word(word: str) -> bool:
    """A lower-case word that is a word of some list (known, plain English, German, technical, vendor, standard):
    never a name alone in lower case. A first name of the list counts as a word only when it is one of
    `_LOWER_NAME_WORDS` or on a word list besides the first names."""
    low = word.casefold().strip(".,;:!?()[]\"'’")
    if not low or low in _LOWER_NAME_WORDS:
        return True
    if low in _LOWER_COMMON or low in _LOWER_TECH or low in _VENDOR_WORDS or low in _SOURCE_PLATFORM_WORDS \
            or low in _STANDARD_WORDS or low in _GERMAN_KNOWN or low in _CORPUS or low in _TALK_WORDS:
        return True
    if low in _FIRST_NAMES:
        return False
    if low in _NAME_WORDS:
        return True   # amend, born, care: a plain word that is also a surname or a place (ask 2026-12-08-tcp-7zmx-1)
    return _known_word(low) or _dictionary_word(low) or low in _PRONOUNS or low in _GENERIC_COMPANY_WORDS


def _lower_first(word: str) -> bool:
    """A first name of the list that is no word in lower case (markus, svenja): a person alone."""
    low = word.casefold()
    return low in _FIRST_NAMES and low.isalpha() and len(low) >= 3 and not _lower_word(low)


def _lower_surname(word: str) -> bool:
    """A common German surname that is no word (müller, schmidt, zimmermann): a person alone."""
    low = word.casefold()
    return low in _SURNAMES and low not in _LOWER_SURNAME_WORDS and not _lower_word(low)


_SPOKEN_VERBS = frozenset("""macht machte kommt kam geht ging gibt gab sieht sah nimmt nahm baut baute braucht brauchte
schaut schaute findet fand arbeitet läuft lief bringt brachte zeigt zeigte steht stand heißt hieß bleibt blieb sitzt saß
ruft rief schickt schickte meldet meldete kennt kannte hilft half spricht sprach erzählt erzählte fragt fragte
antwortet antwortete erklärt erklärte plant plante testet testete prüft prüfte checkt checkte schreibt schrieb liest
las denkt dachte glaubt glaubte hört hörte holt holte legt legte setzt setzte stellt stellte sucht suchte versucht
versuchte übernimmt übernahm kümmert kümmerte klärt klärte bestellt bestellte entscheidet entschied sagt sagte meint
meinte weiß wusste muss musste darf durfte mag mochte möchte hätte wäre würde könnte sollte wollte tut tat redet
redete telefoniert telefonierte schaltet schaltete""".split())
"""Finite German verbs a transcript puts right after a first name (svenja macht, markus kam): no surname."""
_VERB_SHAPE_RE = re.compile(r"ge[a-zäöüß]{2,}(?:t|en)|[a-zäöüß]{3,}ier(?:t|te|ten|en)")


def _verb_shaped(word: str) -> bool:
    """A German verb form by its shape or the list: a participle (gesagt, gegangen), a verb in -ieren (installiert)
    or a finite verb of `_SPOKEN_VERBS`."""
    low = word.casefold()
    return low in _SPOKEN_VERBS or bool(_VERB_SHAPE_RE.fullmatch(low))


def _lower_unknown(word: str) -> bool:
    """A lower-case word of three letters or more that no list knows (vrelkam, zrbl): a surname after a first name."""
    low = word.casefold()
    return (low.isalpha() and _letters(low) >= 3 and not _lower_word(low) and not _verb_shaped(low)
            and low not in _SYSTEM_USERS
            and low not in _FUNCTION_WORDS and low not in _GERMAN_FUNCTION and low not in _STOP_SINGLES)


def _lower_tokens(text: str, blocked) -> list[tuple[int, int, str]]:
    """The lower-case words of a text that stand as words (not a piece of a path, an address, a file name or code),
    with what lies between two of them: only a blank joins a pair."""
    return [(m.start("v"), m.end("v"), m.group("v")) for m in _LOWER_TOKEN_RE.finditer(text)
            if not blocked.hit(m.start("v"), m.end("v"))]


def _lower_name_candidates(text: str, blocked) -> list[tuple[int, int, str]]:
    """A person a speech recognition writes in lower case (ask 2026-12-04-tcp-qg4v-1): a first name of the list that
    is no word (markus, svenja, also with a genitive s: svenjas laptop), a common surname that is no word (müller,
    schmidt), a first name with the surname after it (markus vrelkam, frank mölkert: a word no list knows or a common
    surname), a word after a title in lower case (herr zrbl, frau müller) and a word no list knows before a verb only
    a person does (zrbl sagt). A word of a list stays: the wolf, till, iris, charlie of the spelling alphabet, der
    koch, im winter."""
    out: list[tuple[int, int, str]] = []
    toks = _lower_tokens(text, blocked)
    i = 0
    while i < len(toks):
        a, b, w = toks[i]
        low = w.casefold()
        if "-" in low or not low.isalpha():
            i += 1
            continue

        def joined(j: int) -> bool:
            return j < len(toks) and re.fullmatch(r"[ \t]+", text[toks[j - 1][1]:toks[j][0]]) is not None

        if low in _LOWER_TITLES and joined(i + 1):
            _, nb, nw = toks[i + 1]
            nl = nw.casefold()
            if nl.isalpha() and (nl in _FIRST_NAMES or nl in _SURNAMES or _lower_unknown(nl)) \
                    and nl not in _FUNCTION_WORDS and nl not in _GERMAN_FUNCTION:
                start, end, nxt = toks[i + 1][0], nb, i + 2
                if nl in _FIRST_NAMES and joined(i + 2) and (_lower_unknown(toks[i + 2][2])
                                                             or toks[i + 2][2].casefold() in _SURNAMES):
                    end, nxt = toks[i + 2][1], i + 3   # frau anna zrbl
                out.append((start, end, "person"))
                i = nxt
                continue
        first = low in _FIRST_NAMES and len(low) >= 3 and low not in _FUNCTION_WORDS and low not in _GERMAN_FUNCTION \
            and low not in _STOP_SINGLES
        if first:
            j = i + 1
            while joined(j) and toks[j][2].casefold() in _FIRST_NAMES and _lower_first(toks[j][2]):
                j += 1   # anna maria vrelkam
            tail = None
            if joined(j):
                nl = toks[j][2].casefold()
                surname = nl in _SURNAMES and (nl not in _LOWER_SURNAME_WORDS or _lower_first(low) or j > i + 1)
                if nl.isalpha() and (_lower_unknown(nl) or surname) and nl not in _FIRST_NAMES:
                    tail = j   # matt schwarz, will braun: a word before a word is no name
            if tail is not None:
                out.append((a, toks[tail][1], "person"))
                i = tail + 1
                continue
            if _lower_first(low) or j > i + 1:
                out.append((a, toks[j - 1][1], "person"))
                i = j
                continue
        if low.endswith("s") and _lower_first(low[:-1]) and not _lower_word(low):
            out.append((a, b - 1, "person"))   # svenjas laptop: the name without its genitive s
        elif low.endswith(("'s", "’s")) and _lower_first(low[:-2]):
            out.append((a, b - 2, "person"))
        elif _lower_surname(low):
            out.append((a, b, "person"))
        i += 1
    for m in _LOWER_SPOKEN_RE.finditer(text):
        w = m.group("v")
        if not blocked.hit(m.start("v"), m.end("v")) and _lower_unknown(w) and len(w) >= 4:
            out.append((m.start("v"), m.end("v"), "person"))
    for m in _GLUED_RE.finditer(text):
        if blocked.hit(m.start("v"), m.end("v")):
            continue
        out.extend(_glued_name_pieces(m.group("v"), m.start("v")))
    return out


_LOWER_SPOKEN_RE = re.compile(r"(?<![\w-])(?P<v>[a-zäöüß][^\W\d_]{3,})[ \t]+(?:%s)(?![\w-])" % _PERSON_VERBS)


_SAID = ("said", "says", "told", "asked", "mentioned", "sagt", "sagte", "meint", "meinte", "fragte", "erzählte")
_SAID_RE = re.compile(r"(?<![\w.@/-])(?P<v>[a-zäöüß]{3,})[ \t]+(?:%s|(?:hat|hatte)[ \t]+(?:gesagt|gemeint|gefragt|"
                      r"erzählt))(?![\w-])" % "|".join(_SAID))


def _spoken_first_name_candidates(text: str, blocked) -> list[tuple[int, int, str]]:
    """A first name in lower case that is also a plain word, before a verb only a person does (peter said, mark hat
    gesagt): a speech recognition without capitals (transcripts of 2026-12-14)."""
    return [(m.start("v"), m.end("v"), "person") for m in _SAID_RE.finditer(text)
            if m.group("v") in _FIRST_NAMES and m.group("v") not in _FUNCTION_WORDS
            and m.group("v") not in _GERMAN_FUNCTION and not blocked.hit(m.start("v"), m.end("v"))]


_RU_ALSO_WORDS = frozenset("""вера надежда любовь лев роман марк света слава рома вика костя гена майя рая роза тома
мила поля мартин ян яна влад лена аня ира""".split())
"""Russian first names that are also a word, or a case of which is one (веры, романа, марки, света, кости): only with a
capital inside a sentence."""
_RU_TOKEN_RE = re.compile(r"(?<![\w.@/-])[А-Яа-яЁё]{3,}(?![\w@/-])")


_RU_NEXT_RE = re.compile(r"[ \t]+([А-ЯЁ][а-яё]{2,}(?:-[А-ЯЁ][а-яё]+)?)(?![\w-])")
_RU_PREVIOUS_RE = re.compile(r"(?<![\w.@/-])([А-ЯЁ][а-яё]{2,}(?:-[А-ЯЁ][а-яё]+)?)[ \t]+\Z")


@functools.lru_cache(maxsize=1)
def _russian_first_names() -> dict[str, str]:
    """Every form of the Cyrillic first names of the list, the name itself and its cases, with its name."""
    from awb import register

    out: dict[str, str] = {}
    for name in sorted(n for n in _FIRST_NAMES if _RU_TOKEN_RE.fullmatch(n)):
        for form in (name, *register.russian_cases(name)):
            out.setdefault(form, name)
    return out


def _russian_case_candidates(text: str, blocked) -> list[tuple[int, int, str]]:
    """A Russian first name in any case, with or without a capital (с Сергеем, сказал петру), with the capitalised
    patronymic and surname next to it. A name that is also a word counts only with a capital inside a sentence."""
    out = []
    forms = _russian_first_names()
    for m in _RU_TOKEN_RE.finditer(text):
        w, a, b = m.group(0), m.start(), m.end()
        name = forms.get(w.casefold())
        if name is None or blocked.hit(a, b):
            continue
        capital = w[:1].isupper()
        if name in _RU_ALSO_WORDS and (not capital or _opening(text, a)):
            continue
        if capital:
            for _ in range(2):                          # Сергею Петровичу Врзлбрму
                nxt = _RU_NEXT_RE.match(text, b)
                if not nxt or _known_word(nxt.group(1)) or blocked.hit(nxt.start(1), nxt.end(1)):
                    break
                b = nxt.end(1)
            prev = _RU_PREVIOUS_RE.search(text, max(0, a - 60), a)
            if prev and not _known_word(prev.group(1)) and not blocked.hit(prev.start(1), prev.end(1)):
                a = prev.start(1)                       # Врзлбрма Сергея: the surname first
        out.append((a, b, "person"))
    return out


def _glued_name_pieces(token: str, pos: int) -> list[tuple[int, int, str]]:
    """A first name glued to a machine word or a number (svenjapc, pcsvenja, svenja01, laptopsvenja) and a word no
    list knows next to a personal device word in a host name (zdravimir-laptop): the name piece as a person. The
    token itself is never a word of a list."""
    out: list[tuple[int, int, str]] = []
    if _lower_word(token):
        return out
    ppos = pos
    for part in token.split("-"):
        pl = part.casefold()
        if not _lower_word(pl):
            for x in range(len(pl)):
                for y in range(len(pl), x + 2, -1):
                    name, pre, post = pl[x:y], pl[:x], pl[y:]
                    if not (pre or post) or name not in _FIRST_NAMES or name in _SYSTEM_USERS:
                        continue
                    if pre and pre not in _DEVICE_WORDS or post and not (post in _DEVICE_WORDS or (
                            post.isdigit() and len(post) <= 3)):
                        continue
                    if _lower_word(name) and not (pre or post in _DEVICE_WORDS):
                        continue   # max01 is a value, maxpc a machine
                    out.append((ppos + x, ppos + y, "person"))
                    break
                else:
                    continue
                break
        ppos += len(part) + 1
    parts = token.split("-")
    if len(parts) == 2 and any(p in _PERSONAL_DEVICES for p in parts):
        other = parts[1] if parts[0] in _PERSONAL_DEVICES else parts[0]
        start = pos if other is parts[0] else pos + len(parts[0]) + 1
        if other.isalpha() and len(other) >= 4 and _lower_unknown(other) and other not in _FIRST_NAMES:
            out.append((start, start + len(other), "person"))
    return out


_LOWER_BRAND_RE = re.compile(r"(?<![\w-])(?P<v>[a-zäöüß][\w'’]{2,})(?=[ \t]+(?P<w>[a-zäöü]+)"
                             r"(?:[ \t]+(?P<f>gmbh|ag|kg|se|ltd|inc|llc|ohg|gbr|plc|mbh)\.?)?(?![\w-]))")
# the company word stands in a lookahead: every word is tried as the brand, also the second word of a pair before it
# ("das macht die x telecom": read in pairs, "die x" swallowed the brand; the sweep of 2026-12-05)


def _german_adjective(low: str) -> bool:
    """A German adjective with its ending (kleine, eigenen, großer): its stem is an adjective or a German word."""
    for ending in sorted(_ADJECTIVE_ENDINGS, key=len, reverse=True):
        stem = low[:-len(ending)]
        if low.endswith(ending) and len(stem) >= 3 and (stem in _GERMAN_ADJ or stem in _GERMAN_KNOWN
                                                        or low in _GERMAN_KNOWN):
            return True
    return False


_COMMAND_REST_RE = re.compile(r"(?:^|[ \t])(?:--?[A-Za-z]|\[|<[A-Za-z]|\|[ \t]|[A-Z][A-Z0-9_]{2,}(?![a-z]))")


def _command_line(text: str, a: int, b: int) -> bool:
    """A lower-case word and the word after it that are a command with its subcommand (the usage lines of a
    docstring or a manual: `tool solutions build NAME [--major]`), no company a speech recognition wrote in lower
    case: the pair opens its line (after a prompt sign at most) and the line is indented or goes on with an option,
    a bracket, a pipe or a placeholder in capitals. The sweep of 2026-12-05 found the name of a command line tool
    learned as a company from its own usage text and replaced in 48 of 52 files of a code tree."""
    start = text.rfind("\n", 0, a) + 1
    head = text[start:a]
    if head.strip(" \t$>#`*-") != "":
        return False
    end = text.find("\n", b)
    rest = text[b:end if end != -1 else len(text)]
    return head[:1] in (" ", "\t") and len(head) - len(head.lstrip(" \t")) >= 2 or bool(_COMMAND_REST_RE.search(rest))


def _lower_company_word_candidates(text: str, blocked) -> list[tuple[int, int, str]]:
    """A company a speech recognition writes in lower case (ask 2026-12-04-tcp-qg4v-1): a word no list knows before
    a company word (oxtrel telecom, plozmar consulting), a word after firma or company (firma oxtrel) and a word right
    before a legal form even when a list knows it (a brand named like a font or a product: arial gmbh). A function
    word, a pronoun, an adjective and a generic company word before the form stay (eine gmbh, die neue gmbh)."""
    out: list[tuple[int, int, str]] = []
    for m in _LOWER_BRAND_RE.finditer(text):
        if m.group("w") not in _LOWER_COMPANY_WORDS or blocked.hit(m.start("v"), m.end("w")):
            continue
        if _command_line(text, m.start("v"), m.end("w")):
            continue   # "tool solutions build NAME [--major]": a command and its subcommand, no company
        brand = m.group("v")
        if _lower_unknown(brand) and brand.casefold() not in _FIRST_NAMES:
            out.append((m.start("v"), m.end("f") if m.group("f") else m.end("w"), "company"))
    for m in _LOWER_FIRMA_RE.finditer(text):
        w = m.group("v")
        if not blocked.hit(m.start("v"), m.end("v")) and _lower_unknown(w):
            out.append((m.start("v"), m.end("v"), "company"))
    for m in _LOWER_FORM_RE.finditer(text):
        w = m.group("v")
        low = w.casefold()
        if (blocked.hit(m.start(), m.end()) or low in _FUNCTION_WORDS or low in _GERMAN_FUNCTION or low in _PRONOUNS
                or low in _STOP_SINGLES or low in _LOWER_SKIP or low in _GENERIC_COMPANY_WORDS or low in _LEGAL_WORDS
                or low in _FIRST_NAMES or low in _GERMAN_ADJ or _german_adjective(low) or _letters(low) < 3):
            continue
        out.append((m.start("v"), m.end(), "company"))
    return out


_HOST_LABEL = r"[A-Za-z0-9](?:[A-Za-z0-9-]*[A-Za-z0-9])?"
_HOSTISH_RE = re.compile(r"(?:(?<=://)|(?<=@)|(?<![\w.@/:-]))(?P<host>" + _HOST_LABEL + r"(?:\." + _HOST_LABEL
                         + r")*)(?![\w-])(?:(?P<sep>[/:])~?(?P<owner>[A-Za-z0-9][\w.-]*))?")
_CODE_HOSTS = frozenset(("github.com", "gist.github.com", "raw.githubusercontent.com", "gitlab.com", "bitbucket.org",
                         "codeberg.org", "gitee.com", "sr.ht", "git.sr.ht", "dev.azure.com", "huggingface.co",
                         "sourceforge.net", "gitea.com", "framagit.org", "salsa.debian.org", "launchpad.net"))
"""The public code hosts whose first path segment (github.com/OWNER/repo, git@gitlab.com:OWNER/repo) is an account."""
_CODE_HOST_PAGES = frozenset((
    "about", "features", "pricing", "login", "logout", "join", "signup", "sign_in", "users", "orgs", "organizations",
    "settings", "topics", "explore", "marketplace", "sponsors", "apps", "enterprise", "security", "notifications",
    "new", "search", "site", "contact", "collections", "trending", "readme", "pulls", "issues", "codespaces",
    "dashboard", "help", "docs", "groups", "projects", "api", "blog", "events", "customer-stories", "team", "home",
    "models", "datasets", "spaces", "p", "u", "_git", "-", "downloads", "releases", "raw"))
"""Pages of a code host, never an account."""
_PUBLIC_CODE_OWNERS = frozenset((
    "hashicorp", "opentelekomcloud", "opentelekomcloud-community", "opentelekomcloud-infra", "huaweicloud",
    "terraform-providers", "terraform-aws-modules", "kubernetes", "kubernetes-sigs", "helm", "ansible",
    "ansible-collections", "docker", "moby", "prometheus", "grafana", "golang", "python", "nodejs", "microsoft",
    "azure", "aws", "awslabs", "aws-samples", "google", "googleapis", "googlecloudplatform", "openstack", "cloudflare",
    "actions", "github", "gitlab-org", "torvalds", "apache", "cncf", "istio", "argoproj", "fluxcd", "openshift",
    "redhat", "canonical", "ubuntu", "debian", "rancher", "traefik", "nginx", "elastic", "jenkinsci", "mozilla",
    "rust-lang", "npm", "pypa", "psf", "anthropics", "openai", "meta-llama", "huggingface", "mistralai", "qwenlm",
    "deepseek-ai", "minio", "hashicorp-education", "vmware", "veeam", "fortinet", "paloaltonetworks", "netbox-community",
    "kubernetes-csi", "containerd", "opencontainers", "etcd-io", "coredns", "projectcalico", "cilium", "jetstack",
    "cert-manager", "bitnami", "zabbix", "postgres", "mysql", "mariadb", "redis", "mongodb", "keycloak", "vault",
))
"""Public organisations of the platforms and tools the material is about: their account is no name."""
_HOST_ROLE_WORDS = frozenset((
    "dev", "prod", "test", "stage", "staging", "qa", "uat", "int", "lab", "vm", "srv", "server", "pc", "laptop",
    "notebook", "nb", "desktop", "ws", "box", "home", "build", "ci", "jump", "bastion", "mac", "macbook", "win",
    "linux", "wsl", "tmp", "sandbox", "demo", "play", "local"))
"""The other part of a personal host name (anna-dev, laptop-anna): next to one of them a first name that is also a
word of the corpus (Anna, Max) is the person the host belongs to."""


def _host_name_candidates(text: str, blocked) -> list[tuple[int, int, str]]:
    """A first name of the list as one label or one dash part of a host name (svenja-dev, build.svenja.example.org,
    https://svenja-01.example.org/x) and the account of a code-host address (github.com/OWNER/repo,
    git@gitlab.com:OWNER/repo.git), also inside a web address and a backtick span, which give no other candidate
    (ask 2026-11-27-tcp-7c7b-3). A first name that is also a known word (Anna, Max) counts only next to a host role
    word or a host number (anna-dev, max-01), so max-age, max-width and jan-2026 stay; the top-level label, a file
    suffix and the platform's own hosts are never read. The account is no page of the host, no public organisation and no known
    word."""
    inner = getattr(blocked, "inner", blocked)
    out: list[tuple[int, int, str]] = []
    for m in _HOSTISH_RE.finditer(text):
        host = m.group("host")
        if "-" not in host and "." not in host:
            continue
        a = m.start("host")
        labels = host.split(".")
        low = host.casefold()
        if len(labels) > 1 and (not labels[-1].isalpha() or labels[-1].casefold() in patterns._FILE_SUFFIX_TLDS):
            if m.group("sep") is None:
                continue   # a file name (deploy-svenja.py) or a version: no host
        bare = low[4:] if low.startswith("www.") else low
        owner = m.group("owner")
        if owner and bare in _CODE_HOSTS and (m.group("sep") == "/" or text[m.end():m.end() + 1] == "/"):
            o = owner.rstrip(".")
            if o.endswith(".git"):
                o = o[:-4]
            ol = o.casefold()
            if (ol not in _CODE_HOST_PAGES and ol not in _PUBLIC_CODE_OWNERS and ol not in _PUBLIC_PROVIDERS
                    and _letters(o) >= 2 and not _known_word(o)
                    and not all(_known_word(x) or len(x) < 3 for x in re.split(r"[-_.]", o) if x)):
                x = m.start("owner")
                x += len(owner) - len(owner.lstrip("~"))
                if not inner.hit(x, x + len(o)):
                    out.append((x, x + len(o), "unknown"))
        if patterns._allowed_host(host) or bare in _CODE_HOSTS:
            continue
        pos = a
        last = len(labels) - 1 if len(labels) > 1 else len(labels)
        for i, label in enumerate(labels):
            if i < last:
                parts = label.split("-")
                ppos = pos
                for j, part in enumerate(parts):
                    pl = part.casefold()
                    if part.isalpha() and len(part) >= 3 and pl in _FIRST_NAMES and pl not in _SYSTEM_USERS:
                        others = [q.casefold() for k, q in enumerate(parts) if k != j]
                        strong = not _known_word(part) or any(q in _HOST_ROLE_WORDS or (q.isdigit() and len(q) <= 3)
                                                              for q in others)
                        if strong and not inner.hit(ppos, ppos + len(part)):
                            out.append((ppos, ppos + len(part), "person"))
                    ppos += len(part) + 1
            pos += len(label) + 1
    return out


_DOTTED_LOGIN_RE = re.compile(r"(?<![\w.@/\\-])(?P<v>(?P<first>[A-Za-z][a-z]+)[._](?P<last>[A-Za-z][a-z]{2,}))"
                              r"(?![\w-]|\.[A-Za-z]|\()")
_OPTION_LOGIN_RE = re.compile(r"(?:(?<=\s)|^)(?:-u|-U|--user(?:name)?|--login|--owner|/user:)(?:[ \t]+|=|(?<=:))"
                              r"(?:[A-Za-z][\w-]{0,14}\\)?(?P<v>[A-Za-z][\w.-]{2,})", re.M)
_DOMAIN_LOGIN_RE = re.compile(r"(?<![\w\\])[A-Z][A-Z0-9-]{1,14}\\(?P<v>[A-Za-z][\w.-]{2,})")
_HOME_LOGIN_RE = re.compile(r"(?i)(?:(?<![\w/])/home/|(?<![\w/])/Users/|[A-Z]:\\Users\\)(?P<v>[A-Za-z][\w.-]{2,})")
_HOME_SKIP = frozenset(("public", "default", "all users", "shared", "admin", "administrator", "guest"))
_INSTANCE_CONTEXT_RE = re.compile(r"(?i)(?<![\w-])(?:server|data[ \t]+source|instance|instanz|connect[ \t]+to|"
                                  r"verbinden[ \t]+mit|sqlcmd|-S)(?![\w-])")
"""A word of a line that makes HOST\\name a SQL Server instance, not a Windows account (C-39, R-1)."""
_NOT_A_DOMAIN = frozenset(("apppool", "nt authority", "nt service", "builtin", "iis apppool"))
"""The prefixes of Windows built-in identities: IIS APPPOOL\\DefaultAppPool and NT SERVICE\\MSSQLSERVER name no person."""


def _builtin_identity(text: str, m: re.Match) -> bool:
    """DOMAIN\\name with the prefix of a Windows built-in identity (IIS APPPOOL, NT SERVICE, BUILTIN)."""
    head = text[text.rfind("\n", 0, m.start()) + 1:m.start()]
    domain = m.group(0)[:m.group(0).index("\\")]
    return domain.casefold() in _NOT_A_DOMAIN or bool(re.search(r"(?i)(?<![\w-])(?:IIS|NT)[ \t]+$", head))


def _sql_instance(text: str, m: re.Match, value: str) -> bool:
    """HOST\\name that names no person (C-39, R-1): a value in capitals and digits only (SQLSRV01\\SALESDB) or an
    instance word on its line (Server=, Data Source=, sqlcmd -S, Instance, Connect to). A word of the tech terms
    (SQLEXPRESS, DefaultAppPool) is a known word and no login anyway. Any other DOMAIN\\login is an account, also
    with no login word on its line (an icacls line, a member list, a CSV row)."""
    if re.fullmatch(r"[A-Z0-9_$-]+", value):
        return True
    line_start = text.rfind("\n", 0, m.start()) + 1
    line_end = text.find("\n", m.end())
    return bool(_INSTANCE_CONTEXT_RE.search(text[line_start:len(text) if line_end < 0 else line_end]))


def _login_shape_candidates(text: str, blocked) -> list[tuple[int, int, str]]:
    """The logins of customer persons (ask 2026-11-27-tcp-j5sy): first.last or first_last with a first name of the list
    and an unknown surname; a Windows account (DOMAIN\\login, no SQL Server instance: C-39) and a Windows or Mac profile folder (the folder of the
    user under Users) when it is no system user and no known word; the value of a login option (sudo -u, psql -U, --user,
    runas /user:) and of a server home folder only when it starts with a first name of the list, so a
    service user (sudo -u appsvc) stays. Read inside a code span too; a call or an attribute of code (felix.items(),
    self.config) is none."""
    inner = getattr(blocked, "inner", blocked)
    out: list[tuple[int, int, str]] = []
    for m in _DOTTED_LOGIN_RE.finditer(text):
        first, last = m.group("first"), m.group("last")
        if (first.casefold() in _FIRST_NAMES and not _known_word(last) and last.casefold() not in _FIRST_NAMES
                and last.casefold() not in patterns._FILE_SUFFIX_TLDS and not inner.hit(m.start("v"), m.end("v"))):
            out.append((m.start("v"), m.end("v"), "person"))
    for rx in (_OPTION_LOGIN_RE, _DOMAIN_LOGIN_RE, _HOME_LOGIN_RE):
        for m in rx.finditer(text):
            v = m.group("v").rstrip(".-")
            a = m.start("v")
            if v.casefold() in _HOME_SKIP or v.casefold() in _SYSTEM_USERS or inner.hit(a, a + len(v)):
                continue
            if rx is _DOMAIN_LOGIN_RE and _builtin_identity(text, m):
                continue   # IIS APPPOOL\\DefaultAppPool, NT SERVICE\\MSSQLSERVER: no person (C-39)
            pieces = [x.casefold() for x in re.split(r"[._-]", v) if x]
            person = bool(pieces) and pieces[0] in _FIRST_NAMES and not _known_word(pieces[0]) or (
                len(pieces) >= 2 and pieces[0] in _FIRST_NAMES)
            # a service user of a server (sudo -u appsvc, its home folder) is no person: an option and a server home
            # folder take a first name of the list only; a Windows account and a Windows profile folder name a person
            personal = (rx is _DOMAIN_LOGIN_RE and not _sql_instance(text, m, v)) or (
                rx is _HOME_LOGIN_RE and "/home/" not in m.group(0).lower())
            if not person and not (personal and _login_value(v.casefold()) is not None):
                continue
            out.append((a, a + len(v), "person"))
    return out


def _cn_candidates(text: str, blocked) -> list[tuple[int, int, str]]:
    """The common-name parameter of a calendar attendee or organiser (ATTENDEE;CN=Name:mailto:...)."""
    out = []
    for m in _CN_RE.finditer(text):
        span = _person_value(text, m.start("v"), m.end("v"), blocked, allow_lower=True, max_words=4)
        if span:
            out.append((span[0], span[1], "person"))
    return out


_VON_UNKNOWN_RE = re.compile(r"(?<![\w-])(?P<first>[A-ZÄÖÜ][\wäöüß-]{3,})[ \t]+(?:von|vom)[ \t]+(?P<v>[A-ZÄÖÜ][\wäöüß'’-]{3,})(?![\w-])(?![ \t]+[A-ZÄÖÜ])")


def _von_unknown_candidates(text: str, blocked) -> list[tuple[int, int, str]]:
    """"Firewall von Nrgtz", "Ablösung von Qwertz": a known noun, von, then exactly one unknown name-shaped word
    (no vendor, no corpus or list word, no first name, no capitalised word after it): the word is [name]."""
    out = []
    for m in _VON_UNKNOWN_RE.finditer(text):
        first, v = m.group("first"), m.group("v")
        a, b = m.start("v"), m.end("v")
        if not _known_word(first) or blocked.hit(a, b) or _known_word(v) or _generic_word(v) or codes.is_code(v):
            continue
        if v.casefold() in _FIRST_NAMES or not _name_shaped(v) or v.isupper():
            continue
        out.append((a, b, "unknown"))
    return out


def _everyday_german(low: str) -> bool:
    from awb.intake.wipe import talk

    return low in _GERMAN_KNOWN or talk.everyday_word(low)


_VOCATIVE_RE = re.compile(r"(?im)(?<![\w-])(?:danke|hallo|hi|hey|moin|servus|thanks|thx|merci|спасибо|привет)[ \t]+"
                          r"(?P<v>[A-ZÄÖÜА-ЯЁ][\wäöüßа-яё'’-]{2,})(?=[ \t]*(?:[,.!?;:]|$))")


def _vocative_candidates(text: str, blocked) -> list[tuple[int, int, str]]:
    """"Danke Tobi, dann teste ich": a capitalised unknown word right after thanks or a greeting inside a line,
    before a comma, a full stop or the line end, is the person spoken to (a nickname the learned forms miss)."""
    out = []
    for m in _VOCATIVE_RE.finditer(text):
        v = m.group("v")
        a, b = m.start("v"), m.end("v")
        if blocked.hit(a, b) or _person_known(v) or _generic_word(v) or codes.is_code(v) or v.isupper():
            continue
        if v[:1].islower() and v.casefold() not in _FIRST_NAMES and (_dictionary_word(v) or v.casefold() in _NAME_WORDS):
            continue   # hi pebble: an ordinary word in lower case is a name in three such places only (B-143)
        if v[:1].islower() and v.casefold() not in _FIRST_NAMES and _everyday_german(v.casefold()):
            continue   # hallo allerseits, danke vielmals: a German word of the long list in lower case
        out.append((a, b, "person"))
    return out


_GREETED_RE = re.compile(
    r"(?i)(?<![^\W_])(?:good[ \t]+(?:morning|afternoon|evening|day)|morning|hello|hallo|hi|hey|moin|servus|"
    r"guten[ \t]+(?:morgen|tag|abend)|grüß[ \t]+dich|welcome|willkommen|bye|tschüss|ciao|cheers|"
    r"(?:many[ \t]+)?thanks(?:[ \t]+a[ \t]+lot)?|thank[ \t]+you(?:[ \t]+(?:very[ \t]+much|so[ \t]+much))?|"
    r"(?:vielen[ \t]+)?dank|danke(?:[ \t]+(?:schön|sehr))?|привет|спасибо)"
    r"[ \t]*,[ \t]*(?-i:(?P<v>[A-ZÄÖÜА-ЯЁ][^\W\d_]{2,}))(?=[ \t]*(?:[.!?,]|$))", re.MULTILINE)


def _greeted_name_candidates(text: str, blocked) -> list[tuple[int, int, str]]:
    """"Good morning, NAME." anywhere in a line (after a time stamp, a speaker label or a short word too): one
    capitalised word right after a greeting or thanks and a comma, that ends the clause, is the person spoken to,
    also a first name no list holds (after the redo of ask 2026-12-07-tcp-7zmx-1). Never a known word, a word of the
    dictionary, vendor or technical lists, a generic addressee (Team, everyone, zusammen), a code or an acronym."""
    out = []
    for m in _GREETED_RE.finditer(text):
        v = m.group("v")
        a, b = m.start("v"), m.end("v")
        low = v.casefold()
        if blocked.hit(a, b) or v.isupper() or codes.is_code(v) or codes.is_project_code(v):
            continue
        if low not in _FIRST_NAMES and (_person_known(v) or _known_word(v) or _dictionary_word(v) or _generic_word(v)
                                        or low in _VENDOR_WORDS or low in _LOWER_TECH or low in _GREETING_WORDS):
            continue
        out.append((a, b, "person"))
    return out


_ASKED_RE = re.compile(r"(?<=[^\W\d_]),[ \t]*(?P<v>[A-ZÄÖÜА-ЯЁ][^\W\d_]{2,})[ \t]*\?", re.MULTILINE)


def _asked_name_candidates(text: str, blocked) -> list[tuple[int, int, str]]:
    """"Anything from your end, NAME?" (ask 2026-12-21-tcp-bqxi-1): one capitalised word after a comma that closes a
    question is the person asked, also a nickname no list holds. Never a known word, a word of the dictionary, vendor
    or technical lists, a generic addressee (Team, everyone, zusammen), a code or an acronym."""
    out = []
    for m in _ASKED_RE.finditer(text):
        v = m.group("v")
        a, b = m.start("v"), m.end("v")
        low = v.casefold()
        if blocked.hit(a, b) or v.isupper() or codes.is_code(v) or codes.is_project_code(v):
            continue
        if low not in _FIRST_NAMES and (_person_known(v) or _known_word(v) or _dictionary_word(v) or _generic_word(v)
                                        or low in _VENDOR_WORDS or low in _LOWER_TECH or low in _GREETING_WORDS):
            continue
        out.append((a, b, "person"))
    return out


def _particle_candidates_known(text: str, blocked) -> list[tuple[int, int, str]]:
    """First von Last of the intake, not when the first word is a known word that is no first name (Freigabe von X)
    or the last word is a known word (Jonas von Klein stays a limit)."""
    out = []
    for a, b in _particle_candidates(text, blocked):
        words = [w for _, _, w in _value_words(text, a, b)]
        if words and (_person_known(words[0]) or _generic_word(words[0]) or _known_word(words[-1])
                      or words[0].casefold() in _BY_VERBS_DE or words[0].casefold() in _BY_VERBS_EN):
            continue   # Erstellt von Tobias: the by-line rule takes the person after the particle
        out.append((a, b, "person"))
    return out


# --------------------------------------------------------------------------- names a spoken sentence gives away by its words
# (the sweep of 2026-12-05: asks 2026-11-30-tcp-xjg4-1, 2026-12-02-tcp-xjg4-1, 2026-11-30-tcp-bytg-15 and -17)

_CAP = r"[A-ZÄÖÜ][^\W\d_]{2,}"
_FOREIGN_PARTICLES = frozenset(("of", "del", "da", "de", "la", "le", "du", "della", "di", "dos", "el", "al", "bin", "ibn",
                                "ben", "af", "av", "ter", "van"))


def _text_lows(text: str) -> set[str]:
    """The words a text writes in lower case: a word that is also written so is no name by its capital alone."""
    return set(x.casefold() for x in re.findall(r"(?<![\w.@/-])[a-zäöüß]{3,}(?![\w.@/-])", text))


def _unknown_name(word: str, lows, least: int = 4) -> bool:
    """A capitalised word in the shape of a name that no list knows and the text never writes in lower case: what a
    first name, a surname or a brand no list holds looks like. Alone it proves nothing; the rules below ask for
    the words of the sentence around it."""
    return (word[:1].isupper() and not word.isupper() and _name_shaped(word) and _letters(word) >= least
            and not _CAMEL_RE.search(word) and not _known_word(word) and not _dictionary_word(word)
            and not _generic_word(word) and not codes.is_code(word) and not codes.is_project_code(word)
            and not _compound_known(word.casefold()) and not _technical_word(word) and word.casefold() not in lows)


def _plain_before(word: str) -> bool:
    """A capitalised word before a first name that is a word of the sentence and no part of the name: a noun, a
    role or a word that only opens the sentence (Kollege Henrik, Vom Kollegen Henrik, Wie Katrin, Laut Lena). A
    first name, a title (the title rule's business) and a vendor or product word (a product named like a person
    follows it) are none."""
    low = word.casefold().strip(".,;:!?()[]\"'")
    if (not low or low in _FIRST_NAMES or low in _TITLE_WORDS or low in _VENDOR_WORDS or low in _SOURCE_PLATFORM_WORDS
            or low in _LOWER_TECH or word.isupper()):
        return False
    return (low in _FUNCTION_WORDS or low in _GERMAN_FUNCTION or low in _STOP_SINGLES or low in _GENERIC_ADDRESSEES
            or low in _ROLE_WORDS or _role_shape(low) or low in _GERMAN_KNOWN or low in _LOWER_COMMON
            or low in _PERSON_NOUNS or _known_word(word))


def _first_name_in_sentence_candidates(text: str, blocked) -> list[tuple[int, int, str]]:
    """A first name of the list where the lone first name rule passes it by (ask 2026-12-02-tcp-xjg4-1, a colleague
    named in a sentence of a transcript): after a capitalised word of the sentence that is no name (der Kollege
    Henrik, Vom Kollegen Henrik kam, Wie Katrin gestern gesagt hat, Laut Lena), before a German particle that opens
    no surname (Jonas vom Netzwerkteam, gibt Ralf den Schlüssel) and with a genitive s (Henriks Skript). A first
    name that is also a word (Max, Iris, Mark) is taken only after a noun of a person; a first name the text also
    writes in lower case never."""
    out = []
    lows = None
    for m in _LONE_WORD_RE.finditer(text):
        w = m.group("v")
        a, b = m.start("v"), m.end("v")
        low = w.casefold()
        if w.isupper() or blocked.hit(a, b):
            continue
        if text[b:b + 1].isdigit() and (a, b) in numbered_label_spans(text):
            continue   # a numbered speaker label (ask 2026-12-07-tcp-7zmx-1)
        genitive = False
        if low not in _FIRST_NAMES:
            if not (low.endswith("s") and _lower_first(low[:-1]) and not _lower_word(low) and not _known_word(w)
                    and not _dictionary_word(w)):
                continue
            genitive = True
        elif low in _UNIT_WORDS or low in _ABBREVIATIONS:
            continue
        after = text[b:b + 1]
        if after == "_" or (after == "." and (len(w) <= 3 or low in _MONTHS_DAYS or text[b + 1:b + 2].strip())):
            continue
        if re.search(r"[^\W_][-_/.]$", text[max(0, a - 2):a]) or re.match(r"[ \t]+\d", text[b:b + 4]):
            continue   # a piece of a product name, an identifier or a path; Julia 1.9 is a language
        prev = re.search(r"([^\W\d_][\w'’-]*)[ \t]+$", text[max(0, a - 40):a])
        nxt = re.match(r"[ \t]+([^\W\d_][\w'’-]*)", text[b:b + 40])
        prev_w = prev.group(1) if prev else ""
        nxt_w = nxt.group(1) if nxt else ""
        prev_cap = prev_w[:1].isupper() and prev_w.casefold() not in _SENTENCE_LEADS
        if lows is None:
            lows = _text_lows(text)
        if low in lows:
            continue
        if genitive:
            if not prev_cap or _plain_before(prev_w):
                out.append((a, b - 1, "person"))   # the name without its genitive s
            continue
        person_noun = prev_w.casefold() in _PERSON_NOUNS
        if not _lower_first(low) and not person_noun:
            continue   # Max, Iris, Mark: a word, taken only after a noun of a person
        if prev_cap and not _plain_before(prev_w):
            continue   # a run of names or a product: the run rule's business
        particle = nxt_w.casefold() in _PARTICLE_WORDS | {"of", "del", "da"}
        if not prev_cap and not particle:
            continue   # the lone first name rule has it
        if nxt_w[:1].isupper() and not _plain_noun(nxt_w) and not (_known_word(nxt_w) or _dictionary_word(nxt_w)):
            continue   # Kollege Henrik Qwendt: a surname follows, the run rule's business
        if particle:
            if nxt_w.casefold() in _FOREIGN_PARTICLES:
                continue   # Bill of Materials, Maria del Mar: the particle rule decides
            third = re.match(r"[ \t]+[^\W\d_][\w'’-]*[ \t]+([^\W\d_][\w'’-]*)", text[b:b + 80])
            tw = third.group(1) if third else ""
            if tw[:1].isupper() and not _known_word(tw) and not _dictionary_word(tw) and not _generic_word(tw):
                continue   # Thomas von Qwertz: the particle rule decides
        out.append((a, b, "person"))
    return out


_PERSON_NOUNS = frozenset("""kollege kollegen kollegin chef chefin chefs vorgänger vorgängerin nachfolger nachfolgerin
praktikant praktikantin azubi werkstudent werkstudentin ansprechpartner ansprechpartnerin geschäftsführer
geschäftsführerin mitarbeiter mitarbeiterin vorgesetzter vorgesetzte vertretung stellvertreter stellvertreterin
colleague coworker co-worker boss teammate""".split())
_PERSON_NOUN_ALT = "|".join(sorted((re.escape(w) for w in _PERSON_NOUNS), key=len, reverse=True))
_ROLE_NAME_RE = re.compile(r"(?<![\w-])(?P<role>(?i:%s)|[A-ZÄÖÜ][a-zäöüß]{3,}(?:leiter|leiterin|manager|managerin))"
                           r"(?:,?[ \t]+(?:der|die|den|dem))?[ \t]+(?P<v>%s)(?:[ \t]+(?P<l>%s))?(?![\w-])"
                           % (_PERSON_NOUN_ALT, _CAP, _CAP))
_FILL_DE = r"(?:(?:bei[ \t]+uns|dafür|dazu|da|dann|hier|dort|jetzt|aktuell|heute|morgen|gestern|gerade|noch|leider|" \
           r"diese[ \t]+woche|nächste[ \t]+woche|mal|kurz|bitte|einfach|auch|schon|there|here|now|today|currently|" \
           r"this[ \t]+week|next[ \t]+week)[ \t]+){0,3}"
_PERSON_STATE = (r"zuständig|verantwortlich|im[ \t]+Urlaub|krank|nicht[ \t]+da|nicht[ \t]+mehr[ \t]+da|unterwegs|"
                 r"on[ \t]+vacation|on[ \t]+holiday|on[ \t]+leave|out[ \t]+of[ \t]+office|sick|responsible")
_TALKED = (r"gesprochen|telefoniert|geredet|abgestimmt|abgesprochen|geschrieben|gemailt|gechattet|vereinbart|"
           r"ausgemacht")
_SAID = (r"gesagt|gemeint|geschrieben|gefragt|geantwortet|geschickt|entschieden|bestätigt|erklärt|erzählt|"
         r"versprochen|said|written|asked|confirmed|decided|promised")
_INVITE = r"einladen|fragen|anrufen|anschreiben|ansprechen|informieren|dazuholen|mitnehmen|einbinden"
_OWNED = (r"script|scripts|laptop|notebook|machine|pc|desk|team|mail|email|idea|call|turn|job|ticket|question|comment|"
          r"proposal|notes|account|decision|vacation|holiday|birthday|boss|manager|colleague|review|slides|talk")
_WHO_DOES = r"kennt|weiß|schickt|kümmert|sitzt|arbeitet|betreut|macht|meldet|ist|hat|war|kann|will|soll|muss"
_PERSON_CONTEXT_RES = tuple(re.compile(p) for p in (
    # Ansprechpartner ist bei uns X, zuständig ist X, the contact is X
    r"(?<![\w-])(?i:ansprechpartner(?:in)?|zuständig|verantwortlich|contact(?:[ \t]+person)?|responsible)[ \t]+"
    r"(?i:ist|sind|wäre|war|is|was)[ \t]+(?i:%s)(?:(?i:der|die)[ \t]+)?(?P<v>%s)(?![\w-])" % (_FILL_DE, _CAP),
    # X ist dafür zuständig, X ist im Urlaub, X is on vacation
    r"(?<![\w-])(?P<v>%s)[ \t]+(?:ist|war|is|was)[ \t]+(?i:%s)(?i:%s)(?![\w-])" % (_CAP, _FILL_DE, _PERSON_STATE),
    # mit X gesprochen, mit dem X gestern telefoniert
    r"(?<![\w-])(?i:mit)[ \t]+(?:(?:dem|der)[ \t]+)?(?P<v>%s)[ \t]+(?:[a-zäöüß]+[ \t]+){0,3}(?:%s)(?![\w-])"
    % (_CAP, _TALKED),
    # talked to X, spoke with X, checked with X, call X, told X
    r"(?<![\w-])(?i:talk(?:ed|ing)?|spoke|spoken|speak|chatted|checked|check|met|sync(?:ed)?)[ \t]+(?:to|with)[ \t]+"
    r"(?P<v>%s)(?![\w-])" % _CAP,
    r"(?<![\w-])(?i:call|email(?:ed)?|ping(?:ed)?|tell|told)[ \t]+(?P<v>%s)(?=[ \t]*(?:[,.!?;]|$)|[ \t]+(?:about|and|"
    r"to|if|when|whether|that|for|tomorrow|today|next|on|again|later)(?![\w-]))" % _CAP,
    # den X mal einladen, die X dazu fragen
    r"(?<![\w-])(?:den|die)[ \t]+(?P<v>%s)[ \t]+(?i:%s)(?:%s)(?![\w-])" % (_CAP, _FILL_DE, _INVITE),
    # X, der schickt die Liste; mit X telefoniert, der kennt das
    r"(?<![\w-])(?P<v>%s)(?:[ \t]+[a-zäöüß]+)?,[ \t]+(?:der|die)[ \t]+(?:%s)(?![\w-])" % (_CAP, _WHO_DOES),
    # hat X dazu gesagt, was hat X gemeint
    r"(?<![\w-])(?i:hat|hatte|has|had)[ \t]+(?:(?:der|die)[ \t]+)?(?P<v>%s)[ \t]+(?:[a-zäöüß]+[ \t]+){0,3}(?:%s)(?![\w-])"
    % (_CAP, _SAID),
    # X's script, X's laptop (an English possessive of a word no list knows before a thing a person has)
    r"(?<![\w-])(?P<v>%s)['’]s[ \t]+(?i:%s)(?![\w-])" % (_CAP, _OWNED),
))


def _person_context_candidates(text: str, blocked) -> list[tuple[int, int, str]]:
    """A person whose first name no list holds, read from the words of the sentence (ask 2026-11-30-tcp-xjg4-1 and
    what the sweep of 2026-12-02 left: an unlisted first name after a preposition): after a noun of a person (mein
    Kollege X, unser Chef, der X, my colleague X, unser Teamleiter X), as the contact or the one in charge
    (Ansprechpartner ist X, X ist dafür zuständig, X ist im Urlaub), in a sentence about talking to somebody (mit X
    telefoniert, talked to X, den X mal einladen), before a relative clause about a person (X, der kennt das), as
    the subject of a perfect of saying (hat X dazu gesagt) and with an English possessive before a thing a person
    has (X's script). Only a capitalised word no list knows; a first name of the list is taken in the same places.
    The learned forms carry the name to every other place of the import. A nickname that only answers a question
    of who (Wer schaut auf den Job? X macht das.) is not read: the pass of the local model is measured on that
    sentence (tests/test_lm_clean_llm.py, the cases en-nickname and de-spitzname of the meetings pack)."""
    out = []
    lows = None

    def name(word: str) -> bool:
        nonlocal lows
        if lows is None:
            lows = _text_lows(text)
        if word.casefold() in _FIRST_NAMES:
            return word[:1].isupper() and not word.isupper() and word.casefold() not in lows and _lower_first(word)
        return _unknown_name(word, lows)

    for m in _ROLE_NAME_RE.finditer(text):
        v = m.group("v")
        a, b = m.start("v"), m.end("v")
        if blocked.hit(a, b) or not (name(v) or (v.casefold() in _FIRST_NAMES and v.casefold() not in _text_lows(text))):
            continue
        last = m.group("l")
        if last and (_unknown_name(last, lows or _text_lows(text), least=3) or last.casefold() in _SURNAMES) \
                and not blocked.hit(m.start("l"), m.end("l")):
            b = m.end("l")   # mein Kollege X Y: the surname goes with the first name
        out.append((a, b, "person"))
    for rx in _PERSON_CONTEXT_RES:
        for m in rx.finditer(text):
            v = m.group("v")
            a, b = m.start("v"), m.end("v")
            if blocked.hit(a, b) or not name(v):
                continue
            out.append((a, b, "person"))
    return out


def _unlisted_word(word: str, lows) -> bool:
    """A capitalised word in the shape of a name that is in no word list: no known, dictionary, technical or product
    word, no first name of the list, no plain word that is also a name and no word the text writes in lower case."""
    low = word.casefold()
    return _unknown_name(word, lows, least=3) and low not in _FIRST_NAMES and low not in _NAME_WORDS


_INTRO_WORD = r"[A-ZÄÖÜА-ЯЁ][^\W\d_]+(?:['’-][^\W\d_]+)*"
_INTRO_RE = re.compile(r"(?<![\w-])(?i:ich[ \t]+bin|mein[ \t]+name[ \t]+ist|ich[ \t]+hei(?:ß|ss)e|i[ \t]+am|"
                       r"my[ \t]+name[ \t]+is|меня[ \t]+зовут)[ \t]+(?P<x>%s)[ \t]+(?P<y>%s)(?![\w'’-])"
                       % (_INTRO_WORD, _INTRO_WORD))


def _introduction_candidates(text: str, blocked) -> list[tuple[int, int, str]]:
    """A speaker who says his name (B-142, dev ask 2026-12-14-tcp-bqxi-2, a misheard name of a speech to text): two
    capitalised words after ich bin, mein Name ist, ich heiße, I am, my name is or меня зовут, at least one of them in
    no word list (`_unlisted_word`). A role, a product or a place stays: ich bin Architekt, ich bin Product Owner,
    I am Cloud Architect; so does a word of a company (Consulting) or a legal form."""
    out = []
    lows = None
    for m in _INTRO_RE.finditer(text):
        a, b = m.start("x"), m.end("y")
        if blocked.hit(a, b):
            continue
        words = (m.group("x"), m.group("y"))
        if any(w.isupper() or not _name_shaped(w) or _generic_word(w) or w.casefold() in _GENERIC_COMPANY_WORDS
               or codes.is_code(w) for w in words):
            continue
        if lows is None:
            lows = _text_lows(text)
        if any(_unlisted_word(w, lows) for w in words):
            out.append((a, b, "person"))
    return out


# --------------------------------------------------------------------------- names a transcript left (B-143, ask
# 2026-12-17-tcp-bqxi-1: a mixed English and German meeting transcript of a speech to text)

_CUE_WORD = r"[A-ZÄÖÜА-ЯЁ][^\W\d_]+(?:-[A-ZÄÖÜА-ЯЁ][^\W\d_]+)?"
_SURNAME_CUE_RE = re.compile(
    r"(?<![\w-])(?:(?i:(?:my[ \t]+)?(?:last|family)[ \t]+name|(?:my[ \t]+)?surname)[ \t]+(?i:is)"
    r"|(?i:(?:mein[ \t]+)?(?:nachname|familienname))(?:[ \t]+(?i:ist|lautet))?"
    r"|(?i:(?:моя[ \t]+)?фамилия))[ \t]*[:–-]?[ \t]+(?P<v>%s)(?![\w'’-])" % _CUE_WORD)
_SELF_NAME_RE = re.compile(r"(?<![\w-])(?i:ich[ \t]+bin|i[ \t]+am|i['’]m|my[ \t]+name[ \t]+is|mein[ \t]+name[ \t]+ist|"
                           r"ich[ \t]+hei(?:ß|ss)e|this[ \t]+is|hier[ \t]+ist|меня[ \t]+зовут|я)[ \t]+(?P<v>%s)"
                           r"(?=[ \t]*[,;]|[ \t]+(?i:and|und|и)[ \t])" % _CUE_WORD)


def _sentence_bounds(text: str, a: int, b: int) -> tuple[int, int]:
    """The sentence around a span: from the mark or line break before it to the one after it."""
    start = max(text.rfind(c, 0, a) for c in ".!?\n") + 1
    ends = [i for i in (text.find(c, b) for c in ".!?\n") if i >= 0]
    return start, (min(ends) if ends else len(text))


def _surname_cue_candidates(text: str, blocked) -> list[tuple[int, int, str]]:
    """A surname said after its cue (my last name is X, last name is X, mein Nachname ist X, Nachname X, моя фамилия
    X): one capitalised word in no word list (`_unlisted_word`). A first name the speaker gives in the same sentence
    (I am X, ich bin X, my name is X) goes with it; `surname_cue_links` gives the surname the token of the person of
    its sentence."""
    out = []
    lows = None
    for m in _SURNAME_CUE_RE.finditer(text):
        a, b = m.span("v")
        if blocked.hit(a, b):
            continue
        if lows is None:
            lows = _text_lows(text)
        if not all(_unlisted_word(w, lows) for w in m.group("v").split("-")):
            continue
        out.append((a, b, "person"))
        start, _ = _sentence_bounds(text, a, b)
        for s in _SELF_NAME_RE.finditer(text, start, m.start()):
            w = s.group("v")
            if not blocked.hit(*s.span("v")) and (_unlisted_word(w, lows) or w.casefold() in _FIRST_NAMES):
                out.append((*s.span("v"), "person"))
    return out


def surname_cue_links(text: str, spans: list) -> list:
    """The spans of `text` with every surname of `_surname_cue_candidates` tied to the person named in its sentence
    (the nearest person span before it, else after it): its code carries that person's key, so both get one token
    and the learned form of the surname too. A surname alone in its sentence keeps a token of its own."""
    label = _RULE_LABEL_OF_CUE
    out = list(spans)
    cued = {m.span("v") for m in _SURNAME_CUE_RE.finditer(text)} if any(s.form == label for s in out) else set()
    for i, s in enumerate(out):
        if s.form != label or s.code or (s.start, s.end) not in cued:
            continue
        start, end = _sentence_bounds(text, s.start, s.end)
        near = [x for x in out if x is not s and x.cls == "person" and not x.code and start <= x.start and x.end <= end
                and (x.start, x.end) not in cued]
        if not near:
            continue
        before = [x for x in near if x.end <= s.start]
        anchor = before[-1] if before else near[0]
        canon = re.sub(r"\s+", " ", text[anchor.start:anchor.end]).strip().casefold()
        out[i] = Span(s.start, s.end, s.cls, "R:person:%s" % canon, s.form)
    return out


_RULE_LABEL_OF_CUE = "surname after its cue"
_COMPANY_CUE_WORDS = r"%s(?:[ \t]+%s){0,2}" % (_CUE_WORD, _CUE_WORD)
_COMPANY_CUE_RE = re.compile(r"(?<![\w-])(?i:i[ \t]+am|i['’]m|we[ \t]+are|we['’]re)[ \t]+with[ \t]+"
                             r"(?P<v>%s)(?![\w'’-])" % _COMPANY_CUE_WORDS)


def _company_cue_words(text: str, a: int, value: str, blocked, lows) -> tuple[int, int] | None:
    """The words of a company after its cue: from the first word on, as long as each one is a capitalised word in no
    word list and no first name, up to three; a registered form ends them (it keeps its code)."""
    end = a
    pos = a
    for w in value.split():
        start = text.index(w, pos)
        if blocked.hit(start, start + len(w)) or not _unknown_name(w, lows, least=3) or w.casefold() in _FIRST_NAMES:
            break
        end = start + len(w)
        pos = end
    return (a, end) if end > a else None


_ADDRESS_WORD = r"[^\W\d_]{3,}"
_ADDRESS_RES = (
    # thanks, X. / hi X, / danke X / good morning, X!
    re.compile(r"(?<![\w-])(?i:good[ \t]+morning|guten[ \t]+morgen|thank[ \t]+you|danke[ \t]+schön|hi|hey|hello|hallo|"
               r"moin|servus|thanks|thx|danke|cheers|bye|tschüss|ciao|morning|welcome)[ \t]*,?[ \t]*"
               r"(?P<v>%s)(?=[ \t]*(?:[,.!?;:]|$))" % _ADDRESS_WORD, re.M),
    # X, can you ... / X, kannst du ... at the start of a turn or a sentence
    re.compile(r"(?:^|[.!?][ \t]+|^[^\n:]{1,40}:[ \t]+)(?P<v>%s)[ \t]*,[ \t]*(?i:(?:can|could|would|will|do|did|are|have)"
               r"[ \t]+you|(?:kannst|könntest|würdest|hast|bist|machst|schickst|willst|magst|siehst|hörst)[ \t]+du)"
               r"(?![\w-])" % _ADDRESS_WORD, re.M),
    # ..., X?
    re.compile(r",[ \t]*(?P<v>%s)[ \t]*\?" % _ADDRESS_WORD),
)
_ADDRESS_MIN = 3
_NOT_ADDRESSED = frozenset("""right okay ok yes yeah yep no nope sure please bitte thanks thank danke again too also then
now today tomorrow though anyway actually maybe correct true fine good great cool nice perfect super exactly genau oder
gell nicht doch wirklich really indeed agreed done deal noted everyone everybody all team guys folks there here sir
madam alle zusammen leute both beide well so right yet still once first later soon mate man dude buddy friend friends
colleagues kollegen""".split())


def _addressed_word_candidates(text: str, blocked) -> list[tuple[int, int, str]]:
    """A first name the speech to text heard as an ordinary English word (thanks, X. / hi X, / danke X / X, can you /
    X, kannst du / ..., X?): where the same word stands at least three times in such a place of one text and nowhere
    else, every one of those places is the person spoken to. One or two places change nothing; a first name of the
    list, a greeting, an addressee of a group (team, everyone) and a word of assent (right, okay) are no such word."""
    places: dict[str, set[tuple[int, int]]] = {}
    for rx in _ADDRESS_RES:
        for m in rx.finditer(text):
            low = m.group("v").casefold()
            if (low in _FIRST_NAMES or low in _NOT_ADDRESSED or low in _GREETING_WORDS or _generic_word(low)
                    or low in _TALK_WORDS or not (_dictionary_word(low) or low in _NAME_WORDS)):
                continue
            places.setdefault(low, set()).add(m.span("v"))
    out = []
    for low, spans in places.items():
        if len(spans) < _ADDRESS_MIN:
            continue
        every = re.findall(r"(?<![^\W_])%s(?![^\W_])" % re.escape(low), text, re.IGNORECASE)
        if len(every) != len(spans) or any(blocked.hit(a, b) for a, b in spans):
            continue
        out += [(a, b, "person") for a, b in sorted(spans)]
    return out


_HERR_FRAU_RE = re.compile(r"(?<![\w-])(?P<t>Herrn?|Frau)[ \t]+(?P<v>[^\W\d_]{2,}(?:[ \t]+[^\W\d_]{2,}){0,4})"
                           r"(?=[ \t]*(?:[,.;:!?]|$))", re.M)
_PARTICIPLE_END_RE = re.compile(r"(?:ab|an|auf|aus|ein|mit|nach|vor|zu|zurück|weg|her|hin|durch|um)?ge[a-zäöüß]{2,}(?:t|en)"
                                r"|(?:be|ver|er|ent|zer|über|unter)[a-zäöüß]{2,}t")
"""A participle that closes the clause after a name (gesagt, abgestimmt, bestätigt): no word of the name."""
_NAME_PARTICLES = frozenset(("von", "van", "de", "zu", "vom", "zur", "der", "den", "dem", "ter", "ten"))
"""The particles of a German or Dutch surname (Frau von der heide): they stand before a word of the name only."""
_VERB_AFTER_NAME = frozenset("""passt geht steht sieht gibt nimmt bringt findet braucht fragt meint hat ist war wird kann
soll muss will darf mag weiß kennt schreibt ruft schickt antwortet prüft testet baut plant zahlt liefert übernimmt
bestätigt entscheidet erklärt zeigt bleibt fehlt hilft läuft arbeitet spricht erzählt versteht glaubt denkt sitzt
wartet lacht lädt holt bucht""".split())
"""The finite verbs that follow a person in a short German clause (Herrn van X passt das): no word of a name."""
_NOT_AFTER_TITLE = frozenset("""der die das den dem des ein eine einer einem einen mein meine meiner meinem meinen dein
deine seine seiner seinem ihre ihrer ihrem ihren unsere unserer unserem eure jede jeder jedem keine keiner diese dieser
jene welche""".split())


def _herr_frau_phrase_candidates(text: str, blocked) -> list[tuple[int, int, str]]:
    """Herr X Y, Frau X Y with X or Y in lower case: a surname the speech to text made into words of the language
    (Frau kalt wasser, Herr schön berger). The words after Herr or Frau up to the end of the clause, three at most, are
    the person. Not after an article or a possessive (die Frau, meine Frau), never a word of a sentence (Frau ist
    krank, Herr im Haus, Frau Doktor) and a phrase of capitalised words only stays the title rule's business."""
    from awb.intake.wipe.talk import _NO_NAME_AFTER_TITLE

    out = []
    for m in _HERR_FRAU_RE.finditer(text):
        a, b = m.span("v")
        words = m.group("v").split()
        if len(words) > 1 and _PARTICIPLE_END_RE.fullmatch(words[-1]):
            words = words[:-1]   # Herr schön berger gesagt: the participle that ends the clause is no word of the name
            b = a + len(m.group("v")[:m.group("v").rindex(" ")].rstrip())
        lows = [w.casefold() for w in words]
        if all(w[:1].isupper() for w in words) or blocked.hit(a, b):
            continue   # Herrn X, Herrn X abgestimmt: the title rule has the name
        if sum(w not in _NAME_PARTICLES for w in lows) > 3 or lows[-1] in _NAME_PARTICLES or lows[0] in ("der", "den", "dem"):
            continue   # up to three words of a name (a particle aside) before the end of the clause; Herr der Lage
        before = re.search(r"([^\W\d_]+)[ \t]+$", text[max(0, m.start() - 30):m.start()])
        if before and before.group(1).casefold() in _NOT_AFTER_TITLE:
            continue   # die Frau von nebenan, meine Frau
        if any(w not in _NAME_PARTICLES and (w in _NO_NAME_AFTER_TITLE or w in _GERMAN_FUNCTION or w in _TITLE_WORDS
                                             or w in _ROLE_WORDS or _role_shape(w) or w in _FUNCTION_WORDS
                                             or w in _VERB_AFTER_NAME or re.fullmatch(r"[a-zäöüß]+ier(?:t|te|en)", w))
               for w in lows):
            continue   # Frau ist krank, Herr im Haus, Herrn van X passt das: a word of the sentence
        out.append((a, b, "person"))
    return out


_SPELLED_MAIL_RE = re.compile(r"(?i)(?<![\w.@-])(?P<a>[^\W\d_]{2,})[ \t]+(?:dot|punkt)[ \t]+(?P<b>[^\W\d_]{2,})[ \t]+"
                              r"(?:at|ät|et|klammeraffe)[ \t]+(?P<c>[^\W\d_][\w-]{1,})[ \t]+(?:dot|punkt)[ \t]+"
                              r"(?P<t>[a-z]{2,10})(?![\w-])")


def _spelled_mail_candidates(text: str, blocked) -> list[tuple[int, int, str]]:
    """A mail address said in words (first dot last at company dot de, vorname punkt nachname at firma punkt de):
    the two words of the local part are a person and the word of the domain a company, unless it is a public mail
    provider."""
    out = []
    for m in _SPELLED_MAIL_RE.finditer(text):
        if blocked.hit(m.start("a"), m.end("b")):
            continue
        out.append((m.start("a"), m.end("b"), "person"))
        c = m.group("c")
        if c.casefold() not in _PUBLIC_PROVIDERS and not blocked.hit(m.start("c"), m.end("c")):
            out.append((m.start("c"), m.end("c"), "company"))
    return out


_IT_COMPANY_RE = re.compile(r"(?<![\w-])(?P<v>%s(?:[ \t]%s)?)(?:[ \t]|-)(?:IT|I[ \t]T)(?![\w])" % (_CAP, _CAP))
_LOWER_IT_RE = re.compile(r"(?<![\w-])(?P<v>[a-zäöüß][^\W\d_]{3,})[ \t]+it(?![\w-])")
_WORKS_AT_RE = re.compile(r"(?<![\w-])(?:(?i:arbeite|arbeitet|arbeiten|gearbeitet|leite|leitet)[^.!?,\n]{0,40}?[ \t]"
                          r"bei[ \t]+(?:der[ \t]+|dem[ \t]+)?|(?i:work|works|worked|working)[ \t]+(?:at|for)[ \t]+|"
                          r"(?i:lead|leads|run|runs|head)[ \t]+[^.!?,\n]{1,30}?[ \t]at[ \t]+)(?P<v>%s(?:[ \t]+%s){0,2})(?![\w-])"
                          % (_CAP, _CAP))


_IT_GENERIC = frozenset((
    "konzern schatten gruppen zentral zentrale fach kunden firmen haus standort büro werks verwaltungs schul klinik "
    "krankenhaus bank banken behörden bundes landes stadt kommunal hochschul unternehmens abteilungs partner dienstleister "
    "shadow corporate central group enterprise business global local legacy hybrid green office campus hospital "
    "school retail").split())


def _company_context_candidates(text: str, blocked) -> list[tuple[int, int, str]]:
    """A company no list and no legal form gives away, read from the words around it (asks 2026-11-30-tcp-bytg-15
    and -17: the IT service company of a customer in a transcript, in every spelling the speech recognition gave
    it): one or two capitalised words no list knows right before IT (X IT, X-IT, X Y IT; Konzern-IT and Gruppen-IT
    are words and stay) and in a German text also in lower case (die x it: no German word is "it"). The words after
    "arbeitet bei", "works at" or "lead ... at" are `_company_cue_candidates`' (ich leite die IT bei X, I lead
    infrastructure at X)."""
    out = []
    lows = _text_lows(text)
    for m in _IT_COMPANY_RE.finditer(text):
        a, b = m.start("v"), m.end("v")
        words = m.group("v").split()
        if blocked.hit(a, b):
            continue
        unknown = [_unknown_name(w, lows, least=3) and w.casefold() not in _FIRST_NAMES
                   and w.casefold() not in _IT_GENERIC for w in words]
        if len(words) == 2 and unknown[0] and not unknown[1]:
            if _letters(words[1]) > 3:
                b = a + len(words[0])   # X Konzern IT: the name alone
                words = words[:1]
            # X Yz IT: a name the recognition split in two (its short second half reads as a word)
        elif not unknown[-1]:
            continue
        elif len(words) == 2 and not unknown[0]:
            a += len(words[0]) + 1
            words = words[1:]
        if sum(_letters(w) for w in words) < 4:
            continue
        out.append((a, b, "company"))
    if _german_text(text):
        for m in _LOWER_IT_RE.finditer(text):
            v = m.group("v")
            if not blocked.hit(m.start("v"), m.end("v")) and _lower_unknown(v) and v.casefold() not in _FIRST_NAMES \
                    and v.casefold() not in _IT_GENERIC:
                out.append((m.start("v"), m.end("v"), "company"))
    return out


def _company_cue_candidates(text: str, blocked) -> list[tuple[int, int, str]]:
    """A company named after its cue (B-143): one to three capitalised words in no word list and no first name after
    "arbeitet bei", "works at", "I work for", "lead ... at" or "I am with" (ich arbeite bei X, I work at X Y, I am
    with X; "wie ist das bei X" asks about a product and stays). A registered form ends the words and keeps its code;
    "bei der Firma X" and "von der Firma X" are the Firma rule's."""
    out = []
    lows = None
    for rx in (_WORKS_AT_RE, _COMPANY_CUE_RE):
        for m in rx.finditer(text):
            if lows is None:
                lows = _text_lows(text)
            words = _company_cue_words(text, m.start("v"), m.group("v"), blocked, lows)
            if words:
                out.append((*words, "company"))
    return out


_SITE_WORDS = (r"Rechenzentrum|Rechenzentren|Standort|Standorte|Niederlassung|Werk|Büro|Filiale|Lager|Zentrale|Hauptsitz|"
               r"Sitz|Außenstelle|Hotel|data[ \t]+cent(?:er|re)|datacenter|site|office|plant|branch|warehouse|"
               r"headquarters|hotel")
_SITE_IN_RE = re.compile(r"(?<![\w-])(?:%s)[ \t]+(?:in|bei|nahe|near|at)[ \t]+(?P<v>%s)(?![\w-])" % (_SITE_WORDS, _CAP))
_SITE_NAME_RE = re.compile(r"(?<![\w-])(?:Standort|Niederlassung|Werk|Filiale|Außenstelle|Zentrale|site|branch|plant|филиал[а-я]{0,2})"
                           r"[ \t]+(?P<v>%s)(?=[ \t]*(?:[,.;:)]|$|und\b|and\b|и\b))" % _CAP, re.M)
_HOTEL_AFTER_RE = re.compile(r"(?<![\w-])Hotel[ \t]+(?P<v>%s(?:[ \t]%s)?)(?![\w-])" % (_CAP, _CAP))
_HOTEL_BEFORE_RE = re.compile(r"(?<![\w-])(?P<v>%s(?:[ \t]%s)?)[ \t]+(?:Hotel|Hotels|Inn|Gasthof|Gasthaus|Pension|"
                              r"Hostel|Resort|Suites)(?![\w-])" % (_CAP, _CAP))


def _site_name_candidates(text: str, blocked) -> list[tuple[int, int, str]]:
    """The place of a site and the name of a hotel (ask 2026-11-30-tcp-bytg-17, a hotel with its brand in a
    transcript): a capitalised word no list knows after a site word and in, bei or near (das Rechenzentrum in X, the
    data centre in X, im Hotel in X) or right after a site word before a mark (Filiale X, site X) and one or two such words right after Hotel or right before Hotel, Inn, Gasthof,
    Pension, Hostel or Resort (Hotel X, im X Hotel, X Inn)."""
    out = []
    lows = _text_lows(text)
    for rx in (_SITE_IN_RE, _SITE_NAME_RE, _HOTEL_AFTER_RE, _HOTEL_BEFORE_RE):
        for m in rx.finditer(text):
            a, b = m.start("v"), m.end("v")
            words = m.group("v").split()
            if rx is _HOTEL_AFTER_RE:
                while len(words) > 1 and not _unknown_name(words[-1], lows):
                    b -= len(words[-1]) + 1
                    words.pop()
            else:
                while len(words) > 1 and not _unknown_name(words[0], lows):
                    a += len(words[0]) + 1
                    words.pop(0)
            if blocked.hit(a, b) or not all(_unknown_name(w, lows) for w in words):
                continue
            out.append((a, b, "place"))
    return out


_INTERNAL_TLDS = frozenset(("local", "intern", "internal", "lan", "corp"))
_INTERNAL_TLDS_WEAK = frozenset(("ad", "priv", "private", "home", "loc", "dom", "domain", "int"))
"""Top-level labels that are also attribute names of code (df.loc, user.home, cfg.domain): read only in a host of
three labels or more whose first label carries a digit or a hyphen (fs01.NAME.ad, srv-app.NAME.int)."""
_ATTRIBUTE_OWNERS = frozenset(("self", "this", "cls", "threading", "thread", "args", "config", "conf", "cfg", "opts",
                               "options", "settings", "ctx", "context", "env", "state", "data", "params", "var",
                               "vars", "module", "each", "path", "obj", "item", "node", "tz", "time", "datetime",
                               "date", "git", "net", "socket", "request", "response", "user", "app", "api", "db"))
_INTERNAL_GENERIC = frozenset(("cluster", "svc", "pod", "example", "test", "lab", "labs", "dev", "prod", "stage",
                               "staging", "demo", "local", "localdomain", "intern", "internal", "corp", "home", "lan",
                               "office", "firma", "company", "domain", "windows", "contoso", "fabrikam", "adatum",
                               "mshome", "workgroup", "invalid", "localhost", "kube", "consul", "docker", "node",
                               "service", "default", "mgmt", "management", "infra", "cloud", "site", "net", "dmz"))
_INTERNAL_HOST_RE = re.compile(r"(?i)(?<![\w.@-])(?P<host>" + _HOST_LABEL + r"(?:\." + _HOST_LABEL + r")+)(?![\w-])"
                               r"(?!\.[\w])")


_WINDOWS_DOMAIN_RE = re.compile(r"(?<![\w\\:.$-])(?P<d>[A-Z]{3,15})\\(?P<v>[A-Za-z][\w.$-]{2,})")
_WINDOWS_GENERIC = frozenset(("hklm", "hkcu", "hkcr", "hku", "hkcc", "builtin", "workgroup", "azuread", "ntds",
                              "sysvol", "netlogon", "system", "temp", "tmp", "users", "windows", "program", "data",
                              "backup", "share", "public", "admin", "root", "home", "local", "localhost", "domain",
                              "domäne", "corp", "intern", "appdata", "env", "cert", "wsman", "variable", "function"))


def _internal_domain_candidates(text: str, blocked) -> list[tuple[int, int, str]]:
    """The domain of an internal host name (ask 2026-11-30-tcp-bytg-15: a server with an internal Active Directory
    domain that reads like a short form of the customer): in srv01.NAME.local, fs01.ad.NAME.intern or NAME.local the
    label an organisation chose for itself, right before an internal top-level label (local, intern, internal, lan,
    corp; ad, priv, home, int only in a host whose first label carries a digit or a hyphen), a generic label skipped
    (ad, corp, int); an attribute of code (threading.local(), self.internal) is no host. The host label, the top-level label and a
    label that is a word, a technical term or generic (cluster.local, example.local, lab.local) stay. The same for
    the domain of a Windows account (NAME\\svc_backup: capitals only, no computer name with a digit, no registry
    hive, no folder word, no SQL Server instance, no built-in identity). Also inside a kept host name, a web address
    or a backtick span, as the first name of a host is (`blocked.inner`)."""
    inner = getattr(blocked, "inner", blocked)
    out = []
    for m in _INTERNAL_HOST_RE.finditer(text):
        labels = m.group("host").split(".")
        top = labels[-1].casefold()
        machine = len(labels) >= 3 and re.search(r"[\d-]", labels[0]) is not None
        if top not in _INTERNAL_TLDS and not (top in _INTERNAL_TLDS_WEAK and machine):
            continue
        if text[m.end():m.end() + 1] in ("(", "[", "=") or (not machine and any(
                x.casefold() in _ATTRIBUTE_OWNERS or "_" in x for x in labels[:-1])):
            continue   # threading.local(), self.internal, cfg.local = ...: an attribute of code, no host
        i = len(labels) - 2
        while i >= 0 and labels[i].casefold() in _INTERNAL_TLDS | _INTERNAL_TLDS_WEAK:
            i -= 1   # fs01.NAME.ad.local, fs01.NAME.corp.local: the organisation stands before the generic part
        if i < 0:
            continue
        label = labels[i]
        low = label.casefold()
        if (not label.isalpha() or _letters(label) < 3 or low in _INTERNAL_GENERIC or low in _HOST_ROLE_WORDS
                or low in _SYSTEM_USERS or low in _PUBLIC_PROVIDERS or low in _FIRST_NAMES or low in GLUE_AFFIXES
                or _known_word(label) or _dictionary_word(label) or low in _LOWER_TECH):
            continue
        a = m.start("host") + sum(len(x) + 1 for x in labels[:i])
        if not inner.hit(a, a + len(label)):
            out.append((a, a + len(label), "company"))
    for m in _WINDOWS_DOMAIN_RE.finditer(text):
        d = m.group("d")
        low = d.casefold()
        if re.match(r"x[0-9A-Fa-f]{2}|u[0-9A-Fa-f]{4}", m.group("v")):
            continue   # b"QFI\xfb": an escape of a byte string, no account
        if (inner.hit(m.start("d"), m.end("d")) or low in _WINDOWS_GENERIC or low in _INTERNAL_GENERIC
                or low in _NOT_A_DOMAIN or low in _SYSTEM_USERS or _builtin_identity(text, m)
                or _sql_instance(text, m, m.group("v")) or _known_word(d) or _dictionary_word(d) or low in _LOWER_TECH):
            continue
        out.append((m.start("d"), m.end("d"), "company"))
    return out


def _talk_candidates(text: str, blocked) -> list[tuple[int, int, str]]:
    """The names of a transcript of people who talk (awb/intake/wipe/talk.py, which reads the helpers of this file)."""
    from awb.intake.wipe import talk

    return talk.candidates(text, blocked)


def _talk_sure_candidates(text: str, blocked) -> list[tuple[int, int, str]]:
    """The names of a talk that carry their own proof, before every other rule (awb/intake/wipe/talk.py)."""
    from awb.intake.wipe import talk

    return talk.sure_candidates(text, blocked)


def _lone_candidates(text: str, blocked) -> list[tuple[int, int, str]]:
    """The names that stand alone in a document and the logins after their cue (awb/intake/wipe/lone.py, which reads
    the helpers of this file)."""
    from awb.intake.wipe import lone

    return lone.candidates(text, blocked)


PROPOSED_RULES = (
    _talk_sure_candidates,
    _firma_candidates,
    _wrap(_company_candidates, "company"),
    _lower_company_candidates,
    _lower_company_word_candidates,
    _wrap(_label_candidates, "company"),
    _label_value_candidates,
    _table_candidates,
    _fixed_table_candidates,
    _header_candidates,
    _reply_candidates,
    _salutation_candidates,
    _signoff_candidates,
    _speaker_candidates,
    _introduction_candidates,
    _surname_cue_candidates,
    _company_cue_candidates,
    _address_candidates,
    _herr_frau_phrase_candidates,
    _spaced_after_title_candidates,
    _title_candidates_cut,
    _particle_candidates_known,
    _von_unknown_candidates,
    _addressed_word_candidates,
    _vocative_candidates,
    _greeted_name_candidates,
    _asked_name_candidates,
    _initial_candidates_known,
    _initials_candidates,
    _cn_candidates,
    _byline_candidates,
    _subject_candidates,
    _russian_case_candidates,
    _wrap(_run_candidates, "unknown"),
    _wrap(_inverted_candidates, "person"),
    _wrap(_spaced_candidates, "unknown"),
    _identifier_run_candidates,
    _two_line_name_candidates,
    _syslog_candidates,
    _inventory_candidates,
    _hyphen_break_candidates,
    _lone_line_candidates,
    _lone_first_name_candidates,
    _first_name_in_sentence_candidates,
    _spoken_name_candidates,
    _person_context_candidates,
    _spelled_mail_candidates,
    _company_context_candidates,
    _site_name_candidates,
    _internal_domain_candidates,
    _heading_name_candidates,
    _login_candidates,
    _login_shape_candidates,
    _host_name_candidates,
    _lower_name_candidates,
    _spoken_first_name_candidates,
    _talk_candidates,
    _lone_candidates,
)




_LOWER_RULES = frozenset(("_lower_company_word_candidates", "_lower_name_candidates", "_russian_case_candidates",
                          "_spoken_first_name_candidates", "_company_context_candidates",
                          "_internal_domain_candidates", "_spelled_mail_candidates", "_talk_candidates",
                          "_talk_sure_candidates", "_lone_candidates"))
"""The rules of names in lower case (and of a company a host name or a spelled address writes in lower case): their
company needs no capital."""


def _plausible(text: str, a: int, b: int, cls: str, rule: str = "") -> bool:
    """Proposed: a candidate carries a letter; a company label value carries a capitalised word; a "Last, First"
    pair is no person when both halves are known words or one is an acronym."""
    value = text[a:b]
    if not any(c.isalpha() for c in value):
        return False
    words = [w for _, _, w in _value_words(text, a, b)]
    if cls == "company" and not any(w[:1].isupper() for w in words) and rule not in _LOWER_RULES:
        return False
    if cls == "person" and "," in value and len(words) == 2:
        if _person_known(words[0]) or _generic_word(words[0]) or words[0].casefold() in _GREETING_WORDS \
                or all(w.isupper() and len(w) <= 5 for w in words):
            return False
        if any(w.isupper() and len(w) <= 5 for w in words) and not any(w.casefold() in _FIRST_NAMES for w in words):
            return False
        if any(w.casefold() in _TALK_WORDS for w in words):
            return False   # "13:00 Uhr, Videokonferenz", "Kein Problem, Anna"
    if cls == "company" and len(words) >= 2 and rule not in _LOWER_RULES and sum(
            1 for w in words if not w[:1].isupper() and w.casefold() not in _COMPANY_JOINERS) >= 1:
        return False   # "Wir wollen eine Landing Zone bis": a sentence after a label is no company
    if cls == "company" and words and words[-1].casefold().strip(".") in _AMBIGUOUS_LEGAL \
            and all(_known_word(w) for w in words[:-1]):
        return False   # "TiB SAS", "Standard SE": a unit or a known word before a form that is also a word
    before = text[:a].rstrip()
    prev = re.split(r"[\s|]+", before)[-1].strip(".,") if before and "\n" not in text[len(before):a] else ""
    # only a capitalised word in front names the entity (T-Systems International GmbH); "from" and "into" are SQL
    # words of the stop list, and "from Nrgtz Beratung GmbH" is a company like any other
    prev = prev.casefold() if prev[:1].isupper() else ""
    if cls == "company" and words and (words[0].casefold().strip(".,") in _SOURCE_PLATFORM_WORDS
                                       or words[0].casefold().strip(".,") in _STOP_SINGLES
                                       or prev in _SOURCE_PLATFORM_WORDS or prev in _STOP_SINGLES):
        return False   # T-Systems International GmbH, Microsoft Deutschland GmbH: the vendor names the entity
    return True


_COMPANY_JOINERS = frozenset(("und", "and", "&", "von", "de", "of", "for", "the", "la", "le", "del", "der", "des",
                              "di", "en", "e", "y", "für", "im", "am", "zu", "zur", "zum", "und", "co", "mbh", "gmbh"))
_GREETING_WORDS = frozenset(("hallo", "hi", "hey", "hello", "dear", "moin", "servus", "привет", "здравствуйте", "danke",
                             "thanks", "thx", "спасибо", "grüße", "gruß", "regards", "cheers", "ciao", "hola", "bonjour",
                             "guten", "good", "liebe", "lieber", "sehr", "geehrte", "geehrter", "уважаемый", "уважаемая"))
_AMBIGUOUS_LEGAL = frozenset(("sas", "se", "ag", "kg", "sa", "oy", "ug", "co", "inc", "plc", "ltd", "mbh"))


_ROLE_GENERIC = frozenset(("data", "cloud", "security", "product", "produkt", "service", "services", "customer", "kunde",
                           "kunden", "technical", "technischer", "technische", "solutions", "solution", "business",
                           "development", "enterprise", "global", "regional", "digital", "program", "programme", "project",
                           "projekt", "portfolio", "strategy", "strategie", "transformation", "migration", "governance",
                           "compliance", "risk", "quality", "qualität", "testing", "test", "support", "key", "account",
                           "sales", "delivery", "operations", "infrastructure", "platform", "plattform", "intern",
                           "internal", "external", "extern", "guest", "gast", "desk", "hotline", "helpdesk", "servicedesk",
                           "center", "centre", "zentrale", "leitstelle", "betrieb", "team", "office", "backoffice",
                           "frontoffice", "member", "mitglied", "staff", "vice", "executive", "senior", "junior",
                           "principal", "associate", "partner", "abteilung", "bereich"))
"""Role words that are also ordinary words of a product or a department: they trim a run but do not make a person."""
_PRONOUNS = frozenset(("my", "mine", "me", "we", "you", "us", "our", "your", "their", "its", "his", "her", "them",
                       "mein", "meine", "dein", "deine", "unser", "unsere", "euer", "eure", "ihr", "ihre", "sein", "seine"))


def _trim_run(text: str, a: int, b: int) -> tuple:
    """A run of capitalised words minus the known words at both ends (a first name of the list stays): "Protokoll
    Abstimmung Nrgtz" leaves Nrgtz, "Projektleiter Pomblet" leaves Pomblet as a person. (start, end, class) or
    (None, None, None) when nothing is left."""
    words = _value_words(text, a, b)
    role = company = False
    left = right = 0
    # a first name of the list in front makes the rest a person's words: the German noun suffix says nothing of a
    # surname (Max_Qwertzung_export, tf-ident-known-first-suffix-surname)
    person = bool(words) and words[0][2].casefold().strip(".,;:") in _FIRST_NAMES and not words[0][2].isupper()

    def known(w: str) -> bool:
        low = w.casefold().strip(".,;:")
        if low in _FIRST_NAMES and not w.isupper():
            return False
        if person:
            # schickt Felix Zugangsdaten: a German compound noun after a first name is a word of the sentence
            return _person_known(w) or _generic_word(w) or low in _PRONOUNS or _noun_compound(w)
        return _known_word(w) or _generic_word(w) or low in _PRONOUNS

    while words and known(words[0][2]):
        low = words[0][2].casefold().strip(".,;:")
        role = role or _role_shape(low) or (low in _ROLE_WORDS and low not in _ROLE_GENERIC)
        company = company or low in _GENERIC_COMPANY_WORDS or low in _COMPANY_PART_WORDS
        words = words[1:]
        left += 1
    while words and known(words[-1][2]):
        low = words[-1][2].casefold().strip(".,;:")
        company = company or low in _GENERIC_COMPANY_WORDS or low in _COMPANY_PART_WORDS
        words = words[:-1]
        right += 1
    if not words:
        return None, None, None
    if len(words) == 1:
        w = words[0][2]
        if w.isupper() and len(w) <= 5 or codes.is_code(w):
            return None, None, None   # "CUST FILEID" minus the known word leaves an acronym, not a name
        low = w.casefold().strip(".,;:")
        if left == 0 and right >= 1 and low not in _FIRST_NAMES and not role and not company:
            head = text[:words[0][0]].rstrip(" \t")
            if not head or head.endswith(("\n", ".", "!", "?", ":", ";", "|", ">", "-", "*")):
                return None, None, None   # "Je Mandant", "Statt Backup": a sentence opener nobody listed, not a name
    cls = "person" if role else "unknown"
    return words[0][0], words[-1][1], cls


def _run_rule_exempt(text: str, a: int, b: int) -> bool:
    """Proposed: a run of capitalised words is not a name when every word is known (a first name of the list in
    front is never known), when the run is a known phrase of the corpus, a neutral label or a stop phrase, or when
    a vendor or platform word opens it (past a short acronym): Juniper Mist, HPE Nimble Storage."""
    words = [w for _, _, w in _value_words(text, a, b)]
    if not words:
        return True
    phrase = " ".join(words).casefold()
    if phrase in _PHRASES or phrase in _NEUTRAL_LABELS:
        return True
    if words[0].casefold().strip(".,;:") in _FIRST_NAMES and not words[0].isupper():
        rest = [w.casefold().strip(".,;:") for w in words[1:]]
        if rest and all(w in _CORPUS or w in _SOURCE_PLATFORM_WORDS or w in _UNIT_WORDS or w in _STANDARD_WORDS
                        for w in rest) and not any(w in _FIRST_NAMES for w in rest):
            return True   # Grace Period, Max Pods: a first name that opens a phrase of the corpus
        return False
    if all(_known_word(w) or w.casefold() in _PRONOUNS for w in words):
        return True
    rest = words
    while rest and rest[0].isupper() and len(rest[0]) <= 3:
        rest = rest[1:]
    first = rest[0].casefold().strip(".,;:") if rest else ""
    if first in _SOURCE_PLATFORM_WORDS or first in _STANDARD_WORDS:
        return True   # the vendor names the product: Juniper Mist, Veeam ONE, Sophos Firewall
    return False


_MARKS_RE = re.compile(r"\*{1,3}|</?(?:b|i|u|em|strong|span|font|a|mark|small|sup|sub)\b[^<>\n]{0,80}>")


def _blank_marks(text: str) -> str:
    """The text with Markdown emphasis marks and inline html tags turned into spaces of the same length, so that
    **First** **Last** and <b>First</b> Last read as a run (positions unchanged)."""
    if "*" not in text and "<" not in text:
        return text
    return _MARKS_RE.sub(lambda m: " " * len(m.group(0)), text)


# the names of the later families this one calls; they import this module, so these come after its own
from awb.intake.wipe.learned import _PUBLIC_PROVIDERS, _RU_TITLES, _TITLES_EXTRA  # noqa: E402
from awb.intake.wipe.runstate import _CORPUS, _PHRASES, _TITLES_WIPE  # noqa: E402
