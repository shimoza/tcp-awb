"""Structured data found by pattern: mail (also at an IP literal such as user@[192.0.2.1], also with the at and
the dots spelled out or bracketed, also broken after the @), URL and bare domain (also defanged with hxxp and [.],
also a wildcard or a leading dot), IP (also with zero padded octets and in a cloud host name ip-a-b-c-d), MAC
(also Cisco dotted and in groups of four), IBAN (with any separators, also over a line break, checked by mod 97
or, with an IBAN label, by its length), BIC, VAT id, phone, register number, tax number.

Each hit is a `matcher.Span` with `cls` set to the lower-case kind of `codes.DATA_KINDS`. Spans never overlap:
when two patterns claim the same characters, the longer span wins, then the kind listed first in `PATTERNS`.
Documented and private addresses (`KEEP_IP`), public documentation hosts (`rules/allow-domains.txt`) and the
public API and documentation hosts of the platform itself (`PLATFORM_DOMAINS`) are never reported. A label in
front of a value (IBAN:, BIC-Code:, mac, Steuernummer) proves the value and is not part of the span. Nothing here
writes a matched value anywhere.

The red team of 2026-09-27 (calibration/redteam-2026-09-27.md) found the shapes the first version missed; every
one of them is a planted case now.
"""
from __future__ import annotations

import bisect
import functools
import ipaddress
import re
from pathlib import Path
from typing import Callable, Iterable, NamedTuple

from awb import rulesdir
from awb import codes
from awb.matcher import Span

RULES_DIR = rulesdir.RULES_DIR


def _load_allow_domains() -> tuple[str, ...]:
    f = RULES_DIR / "allow-domains.txt"
    if not f.exists():
        return ()
    out = []
    for line in f.read_text(encoding="utf-8").splitlines():
        line = line.strip().lower()
        if line and not line.startswith("#"):
            out.append(line)
    return tuple(out)


ALLOW_DOMAINS = _load_allow_domains()

PLATFORM_DOMAINS = (("otc.t-systems.com", 2), ("t-cloud-public.com", 99), ("open-telekom-cloud.com", 1))
"""The public API, console and documentation hosts of the platform the Workbench serves (T Cloud Public), with
the most labels a host may carry in front of the domain: `iam.eu-de.otc.t-systems.com` and
`docs.otc.t-systems.com` are the platform, `<bucket>.obs.eu-de.otc.t-systems.com` is not (its first label is a
bucket name that a customer chose; since 2026-10-23 every host under t-cloud-public.com is the
platform, whatever the depth). Built in, because every Workbench text names these hosts."""

KEEP_IP = ("169.254.", "100.125.", "100.64.", "0.0.0.0", "127.", "10.", "192.168.", "255.", "::1", "fe80:",
           "198.18.", "198.19.", "224.")
"""Addresses that are never a customer's: link local, the platform's service range, private ranges, the benchmark
range of RFC 2544 (198.18.0.0/15, where the platform keeps a system route) and multicast (224.0.0.0/4)."""
_KEEP_172 = re.compile(r"^172\.(1[6-9]|2\d|3[01])\.")

RESERVED_TLDS = ("example", "test", "invalid", "localhost", "local")
"""Reserved test names (RFC 2606, RFC 6761, and .local of RFC 6762): a made-up lab forest never belongs to a
customer. A host that is one of them or ends in one of them is no structured data in a project's own files."""
_PRIVATE_NETS = tuple(ipaddress.ip_network(n) for n in (
    "10.0.0.0/8", "172.16.0.0/12", "192.168.0.0/16", "100.64.0.0/10", "fd00::/8"))
_URL_HOST_RE = re.compile(r"^(?:[A-Za-z][A-Za-z0-9+.-]*://)?(?:[^/@\s]*@)?(\[[^\]]*\]|[^/:?#\s]+)")


def reserved_value(value: str, cls: str) -> bool:
    """True when a hit of class `cls` ("url" for a host or a web address, "ip") is only a reserved test domain or a
    private lab address: example, test, invalid, localhost, local and their suffixes; 10/8, 172.16/12, 192.168/16,
    100.64/10 and fd00::/8. Everything else, a public address and a real looking domain included, is False."""
    if cls == "ip":
        addr = value.strip().split("/")[0].strip("[]")
        try:
            ip = ipaddress.ip_address(addr)
        except ValueError:
            octets = _octets(value)
            if octets is None:
                return False
            ip = ipaddress.ip_address(".".join(str(o) for o in octets))
        return any(ip in net for net in _PRIVATE_NETS if net.version == ip.version)
    if cls == "url":
        m = _URL_HOST_RE.match(_DEFANG_RE.sub(".", value.strip()))
        if not m:
            return False
        host = m.group(1).lower().rstrip(".").lstrip("*.")
        if host.startswith("["):
            return reserved_value(host, "ip")
        return host.rsplit(".", 1)[-1] in RESERVED_TLDS
    return False


ENTRY_KEPT = ("ip", "url")
"""The classes the entry of customer material (the intake, the paste door, the material door) never reports and never
turns into a token (DMZ 1, 2026-11-25): an address, a host name and a web address are technical data, in a handover
kit as much as anywhere. Mails, bank data, phone numbers and the rest of `codes.DATA_KINDS` stay findings there. The
other checks (the laptop clean, the exits) read every class as before."""


def entry_view(spans):
    """`spans` (a Span or a public hit with a `cls`) without the classes of ENTRY_KEPT."""
    return [s for s in spans if (s["cls"] if isinstance(s, dict) else s.cls) not in ENTRY_KEPT]


# --------------------------------------------------------------------------- hosts

_CC_TLDS = (
    "ac ad ae af ag ai al am ao aq ar as at au aw ax az ba bb bd be bf bg bh bi bj bm bn bo br bs bt bw by bz ca "
    "cc cd cf cg ch ci ck cl cm cn co cr cu cv cw cx cy cz de dj dk dm do dz ec ee eg er es et eu fi fj fk fm fo "
    "fr ga gd ge gf gg gh gi gl gm gn gp gq gr gs gt gu gw gy hk hm hn hr ht hu id ie il im in io iq ir is it je "
    "jm jo jp ke kg kh ki km kn kp kr kw ky kz la lb lc li lk lr ls lt lu lv ly ma mc md me mg mh mk ml mm mn mo "
    "mp mq mr ms mt mu mv mw mx my mz na nc ne nf ng ni nl no np nr nu nz om pa pe pf pg ph pk pl pm pn pr ps pt "
    "pw py qa re ro rs ru rw sa sb sc sd se sg sh si sk sl sm sn so sr ss st sv sx sy sz tc td tf tg th tj tk tl "
    "tm tn to tr tt tv tw tz ua ug uk us uy uz va vc ve vg vi vn vu wf ws ye yt za zm zw"
)
_GENERIC_TLDS = (
    "com org net info biz name pro mobi tel asia cat jobs museum aero coop int mil gov edu arpa post xxx "
    "example local intern internal lan corp home test invalid localhost onion "
    "cloud online site store shop app dev xyz email systems digital tech tools works world zone team center "
    "expert partners global international engineering energy finance bank insurance health care media news "
    "press travel hotel restaurant cafe bar pub club live life today now top one guru ninja rocks space studio "
    "design art gallery photo photos pics video tube radio city town land house homes immo immobilien haus "
    "gmbh ltd llc inc sarl srl ag group company solutions services consulting agency network software "
    "science education academy school university college institute foundation charity church community "
    "social family kids baby pet vet dog cat fashion style beauty fitness sport sports football golf bike "
    "auto car cars taxi bus train flights cruise vacations holiday tours events tickets show theater film "
    "movie music band audio games game play fun toys gift gifts wedding love dating chat forum blog wiki "
    "review reviews report reports data database host hosting server cloud domains web website page link "
    "click run zip mov map docs support help faq how guide tips tricks ideas plus best new cool "
    "berlin hamburg bayern nrw ruhr saarland koeln cologne wien tirol zuerich swiss alsace paris london "
    "amsterdam brussels nyc tokyo sydney melbourne moscow istanbul dubai africa asia lat quebec scot wales "
    "cymru irish frl eus gal bzh cat "
    "ai io co me tv fm am cc gg im is it la ly nu sh so st to ws"
)
_TLD_SET = frozenset((_CC_TLDS + " " + _GENERIC_TLDS).split())
_TLDS = "|".join(sorted(_TLD_SET, key=lambda t: (-len(t), t)))
"""Every country code and the common generic names. A file suffix that is also a domain (setup.py, main.tf,
report.md, libx.so, archive.zip) is a domain only with a host of two or more labels in front of it."""
_FILE_SUFFIX_TLDS = frozenset(
    "sh py pl rs md tf cc so ai ps gs am pm vb cd sc zip mov map cs yt ms"
    .split())
_CONFIG_SUFFIXES = frozenset(
    "tf tfvars tfstate hcl json jsonc yaml yml toml ini cfg conf env properties xml plist csv tsv txt md rst"
    " sql py sh bash zsh ps1 psm1 bat js mjs cjs ts tsx jsx rb go java kt php pl lua rs cpp hpp cs swift"
    " tpl tmpl j2 jinja jinja2 tftpl erb mustache hbs pem crt cer csr"
    .split())
_TEMPLATE_SUFFIXES = frozenset(
    "example examples sample samples tpl tmpl template j2 dist default defaults local bak orig old new dev prod"
    " test stage staging live in"
    .split())
"""A code or config suffix followed by a template or stage suffix makes a file name of a chain such as
terraform.tfvars.example, .env.sample, values.yaml.tpl or config.json.dev, even when the last label is also a top
level domain; a host with a third label www stays a host (tcp-bqxi, 2026-12-10)."""
_DOT = r"(?:\\?\.|[\u2024\uff0e]|[ \t]*(?:\(dot\)|\[dot\]|\{dot\}|\(\.\)|\[\.\]|\{\.\})[ \t]*|(?-i:[ \t]+DOT[ \t]+))"
"""A dot in a host: plain, escaped for Markdown, a one dot leader or a full width dot, or spelled out or bracketed
the way defanged addresses are written."""
_AT = r"(?:[ \t]{0,2}\\?@[ \t]*(?:\n[ \t]*)?|\uff20|[ \t]*(?:\(at\)|\[at\]|\{at\}|<at>|\(a\))[ \t]*|(?-i:[ \t]+AT[ \t]+))"
_LABEL = r"[^\W_](?:(?:[^\W\s]|-){0,61}[^\W_])?"
"""A host label: letters and digits of any script, with hyphens and underscores inside."""
_HOST = r"(?:%s%s){1,%d}(?:%s)" % (_LABEL, _DOT, 24, _TLDS)
"""At most 24 labels before the top level domain: without a bound a chain of defanged labels (a [dot] a [dot] ...)
was read to its end from every label and back again, n squared steps (review 2026-11-15)."""
_DEFANG_RE = re.compile(r"(?i)[ \t]*(?:\(dot\)|\[dot\]|\{dot\}|\(\.\)|\[\.\]|\{\.\})[ \t]*|[ \t]+DOT[ \t]+|\\\.|[\u2024\uff0e]")
_ABBREVIATION_RE = re.compile(r"[A-ZÄÖÜ][a-zäöüß]{0,5}\.[A-Za-z]{2}")
"""Tel.Nr, St.Nr, Bsp.AG: a short capitalised word, a dot and two letters is an abbreviation, not a host."""


def _plain_host(host: str) -> str:
    return _DEFANG_RE.sub(".", host).lower().rstrip(".").lstrip("*.")


_TCP_REGION = r"(?:eu-de|eu-nl|eu-ch2)"
_TCP_SHORT = r"[a-z]{2,12}\.%s" % _TCP_REGION
_TCP_ENDPOINT = r"com\.t-systems\.otc\.%s\.[a-z][a-z0-9-]{1,20}" % _TCP_REGION
_TCP_HOST_RE = re.compile(r"(?:%s|%s)" % (_TCP_ENDPOINT, _TCP_SHORT))
_TCP_IN_TEXT = re.compile(r"(?<![\w.-])(?:%s|%s)(?![\w-]|\.[^\W_])" % (_TCP_ENDPOINT, _TCP_SHORT))
"""Where such a host stands in a text: not glued to a word, a dot or a hyphen in front and no further label after."""
"""A public service host name of T Cloud Public that carries no customer value: the API short form
`<service>.<region>` (`nat.eu-de`) and the VPC endpoint service name `com.t-systems.otc.<region>.<service>`.
Lower case, the whole host and nothing glued to it."""


_TF_ADDRESS_RE = re.compile(r"(?:module\.[a-z0-9_-]{1,64}\.){0,6}(?:data\.)?"
                            r"(?:opentelekomcloud|aws|azurerm|azuread|google)_[a-z0-9_]{2,60}\.[a-z0-9_-]{1,64}")
"""The address of a Terraform resource in a text (`module.NAME.TYPE.NAME`, tcp-bqxi, 2026-12-14): its type begins with
the name of a public provider and an underscore, which no host name has at that place, and one name follows it."""


def _tcp_host(host: str) -> bool:
    return _TCP_HOST_RE.fullmatch(host.strip().rstrip(":").rstrip(".")) is not None


def _allowed_host(host: str) -> bool:
    host = _plain_host(host)
    if _tcp_host(host):
        return True
    if any(host == d or host.endswith("." + d) for d in ALLOW_DOMAINS):
        return True
    for domain, depth in PLATFORM_DOMAINS:
        if host == domain:
            return True
        if host.endswith("." + domain) and len(host[:-len(domain) - 1].split(".")) <= depth:
            return True
    return False


def _host_ok(host: str) -> bool:
    """A bare host is a domain unless it is an allowed host, an abbreviation or a file name."""
    if _allowed_host(host):
        return False
    plain = _plain_host(host)
    if _ABBREVIATION_RE.fullmatch(host.strip("*.")):
        return False
    if _TF_ADDRESS_RE.fullmatch(plain):
        return False
    labels = plain.split(".")
    if labels[-1] in _FILE_SUFFIX_TLDS and (len(labels) < 3 or labels[0] != "www"):
        # a file name, also with dots inside (answer-en.final.md, notes.v2.py); only www. makes it a host (T5)
        return False
    if (len(labels) >= 2 and labels[-2] in _CONFIG_SUFFIXES and labels[-1] in _TEMPLATE_SUFFIXES
            and (len(labels) < 3 or labels[0] != "www")):
        # a suffix chain of a code or config file (terraform.tfvars.example, .env.example, config.json.dev)
        return False
    return True


def _url_ok(s: str) -> bool:
    host = re.sub(r"^[a-z]+://", "", s, flags=re.I).split("/")[0].split(":")[0].split("@")[-1]
    return not _allowed_host(host)


def _domain_ok(s: str) -> bool:
    return _host_ok(s.split("/")[0])


def _mail_ok(s: str) -> bool:
    return True


# --------------------------------------------------------------------------- addresses

_SECTION_REF = re.compile(
    r"(?i)(?:§§?|\b(?:section|sections|clause|chapter|annex|appendix|paragraph|para|item|figure|table|"
    r"abschnitt|kapitel|ziffer|ziff|anlage|absatz|nummer|sd)\b|(?<!ip)(?<!ip[- ])\b(?:nr|no)\b)[\s.:]*$")
"""A section reference standing right in front of a dotted number, such as "section 3.1.4.2" or "SD 3.1.2".
"IP-Nr." and "IP no." announce an address, not a section."""

_WEAK_SECTION_RE = re.compile(r"(?i)\b(?:nr|no)\b[\s.:]*$")
"""The section words that also announce an address ("server no. 203.0.113.9"): a section only when every
octet is small."""
_OCTET = r"\d{1,3}"
"""Any three digits, also full width ones and zero padded: the range is checked in code."""


def _octets(s: str) -> list[int] | None:
    addr = re.sub(r"^(?i:ip-)", "", s).split("/")[0]
    parts = re.split(r"[.-]", _DEFANG_RE.sub(".", addr))
    if len(parts) != 4 or not all(o.isdigit() for o in parts):
        return None
    octets = [int(o) for o in parts]
    return octets if all(o <= 255 for o in octets) else None


def _ipv4_ok(s: str) -> bool:
    octets = _octets(s)
    if octets is None:
        return False
    addr = ".".join(str(o) for o in octets)
    if _KEEP_172.match(addr):
        return False
    return not any(addr.startswith(k) for k in KEEP_IP if "." in k or k == "0.0.0.0")


def _ipv6_ok(s: str) -> bool:
    addr = s.split("/")[0]
    try:
        ip = ipaddress.IPv6Address(addr)
    except ValueError:
        return False
    if ip.is_loopback or ip.is_link_local or ip.is_unspecified:
        return False
    groups = [g for g in addr.split(":") if g]
    return len(groups) >= 2 and sum(len(g) for g in groups) >= 5


# --------------------------------------------------------------------------- bank and tax

_IBAN_LENGTH = {
    "AD": 24, "AE": 23, "AL": 28, "AT": 20, "AZ": 28, "BA": 20, "BE": 16, "BG": 22, "BH": 22, "BI": 27, "BR": 29,
    "BY": 28, "CH": 21, "CR": 22, "CY": 28, "CZ": 24, "DE": 22, "DJ": 27, "DK": 18, "DO": 28, "EE": 20, "EG": 29,
    "ES": 24, "FI": 18, "FK": 18, "FO": 18, "FR": 27, "GB": 22, "GE": 22, "GI": 23, "GL": 18, "GR": 27, "GT": 28,
    "HR": 21, "HU": 28, "IE": 22, "IL": 23, "IQ": 23, "IS": 26, "IT": 27, "JO": 30, "KW": 30, "KZ": 20, "LB": 28,
    "LC": 32, "LI": 21, "LT": 20, "LU": 20, "LV": 21, "LY": 25, "MC": 27, "MD": 24, "ME": 22, "MK": 19, "MN": 20,
    "MR": 27, "MT": 31, "MU": 30, "NI": 28, "NL": 18, "NO": 15, "OM": 23, "PK": 24, "PL": 28, "PS": 29, "PT": 25,
    "QA": 29, "RO": 24, "RS": 22, "RU": 33, "SA": 24, "SC": 31, "SD": 18, "SE": 24, "SI": 19, "SK": 24, "SM": 27,
    "SO": 23, "ST": 25, "SV": 28, "TL": 23, "TN": 24, "TR": 26, "UA": 29, "VA": 22, "VG": 24, "XK": 20, "YE": 30,
}
_IBAN_SEP = r"[ \t\n\u00a0.\-\u2010\u2011\u2013*_]"
_IBAN_LABEL = r"(?i:iban)[\s:.=-]*"


def _iban_ok(s: str) -> int | bool:
    """The end of the IBAN inside `s` (the separators of the pattern may run on into the next words), or
    False when the letters and digits up to the length the country code announces are not a valid number."""
    lab = re.match(r"(?i)iban[\s:.=-]*", s)
    offset = lab.end() if lab else 0
    country = s[offset:offset + 2].upper()
    want = _IBAN_LENGTH.get(country)
    if want is None:
        return False
    chars: list[str] = []
    end = offset
    for i in range(offset, len(s)):
        if s[i].isalnum():
            chars.append(s[i].upper())
            end = i + 1
            if len(chars) == want:
                break
        elif s[i] == "\n" and "\n" in s[offset:i]:
            return False
    if len(chars) != want or not "".join(chars[2:4]).isdigit():
        return False
    if end < len(s) and s[end].isalnum():
        # the number would end inside a word: the head of a longer token (a 32 hex id such as ba40b7...)
        # is no IBAN, even when its first letters and digits pass mod 97 by chance
        return False
    iban = "".join(chars)
    moved = iban[4:] + iban[:4]
    digits = "".join(str(int(c, 36)) for c in moved)
    if int(digits) % 97 != 1:
        return False
    return end


_PHONE_SEP = r"(?:\\?(?![ \u00a0]{3})[ \u00a0./\-\u2010\u2011\u2013]{1,3}|\n)"
_PHONE_SEP2 = r"(?:\\?(?![ \u00a0]{3})[ \u00a0.\-\u2010\u2011\u2013]{1,3}|\n)"
"""Between the groups of the subscriber number: no slash, which separates one number from the next. Neither
separator takes a tab or three blanks in a row: that is the gap between two columns of a table as pdftotext
-layout writes it, and numbers of separate cells are not one number to call (T8)."""
_PHONE_START = r"(?<!\d:)(?:(?<![\w./,+(\uff0b])|(?<=[A-Za-z]\.)|(?<=\d/))"
"""Where a phone number may begin: not glued to a word or a number, but right after "Tel." or after the slash
that separates two numbers. Never right after the colon of a clock: the minutes, seconds and fraction of a time
(`ls -l`, a sub-second timestamp) are not a number to call (T8)."""
_ERROR_CODE_NUMBER = (r"(?!(?<=[A-Za-z]{2}[.-])(?<!(?i:tel)[.-])(?<!(?i:fax)[.-])(?<!(?i:mob)[.-])(?<!(?i:nr)[.-])"
                      r"\d{4}(?!\d))")
"""Not the number of a platform error code (T3): four digits right after a word of letters and a dot or a hyphen
(Common.0018, APIGW.0301, ECS-0001) are the code, not an area code, unless the word is a phone label (Tel., Fax-,
Mob., Nr.). Without it the code and the next number (a status, a cell of the table) read as one phone number."""
_CLOCK_BEFORE = re.compile(r"\d:\d\d(?::\d\d)?(?:[.,]\d{1,9})?[ \t]$")
"""A clock time right before a zone offset: `12:00:00.123456789 +0200` (`ls --full-time`)."""


def _listing_part(text: str, start: int, end: int) -> bool:
    """True for a phone-shaped span that is part of a listing (T8): it ends in the hour of a time
    (`0 2026-10-07 06:02`, the size and date columns of `ls -l`), it is the stem of a file name
    (`0002-2026-10-07-1.txt`) or it is the zone offset after a time."""
    if re.match(r":\d\d(?!\d)|\.[A-Za-z][A-Za-z0-9]{0,4}(?![\w.])", text[end:end + 7]):
        return True
    return text[start:start + 1] in ("+", "-") and bool(_CLOCK_BEFORE.search(text[max(0, start - 24):start]))
_DECIMAL_RE = re.compile(r"\d{1,3}[.,]\d{3,}")
_PRICE_WORD_RE = re.compile(r"(?i)[€$£]|/[ \t]?h(?![^\W_])|(?<![^\W_])(?:eur|euro|usd|chf|gbp|ct|cent|price|prices"
                            r"|pricing|preis|preise|cost|costs|kosten|tarif|rate|rates|hour|hours|hourly|stunde"
                            r"|stunden)(?![^\W_])")
_RATE_RE = re.compile(r"(?:0|[1-9]\d{0,2})\.\d{4,6}")
"""A rate of the live price API: a dot and four to six decimals (`0.123456`)."""
_RATE_COLUMN_CELL = re.compile(r"(?:0|[1-9]\d{0,5})(?:[.,]\d{1,6})?|[-\u2013\u2014]?|(?i:n/?a)")
"""What else a column of rates may hold: another price, a whole number, an empty cell, a dash or n/a."""
_TABLE_RULE = re.compile(r"[ \t]*\|?[ \t:|-]*-[ \t:|-]*$")


def _price_shaped(text: str, start: int, end: int) -> bool:
    """True for a phone-shaped span that is a number with a decimal separator (`0.123456`, one per cell of a table
    row) with a currency or a price word near it (in its line or in the header line of its table), or a rate in a
    column of rates (`_rate_column`)."""
    if not all(_DECIMAL_RE.fullmatch(c.strip()) for c in text[start:end].split("|")):
        return False
    a = text.rfind("\n", 0, start) + 1
    b = text.find("\n", end)
    if _PRICE_WORD_RE.search(text[max(a, start - 40):end + 40 if b < 0 else min(b, end + 40)]):
        return True
    if not text[a:start].lstrip().startswith("|"):
        return False
    table = _table_at(text, start)
    if table is None:
        return False
    if _PRICE_WORD_RE.search(table.header):
        return True
    return _rate_column(text, start, end, table)


_TABLE_BLOCK = re.compile(r"(?m)^[^\S\n]*\|[^\n]*(?:\n[^\S\n]*\|[^\n]*)*")
"""A Markdown table: adjacent lines that start with a pipe."""


class _Table(NamedTuple):
    start: int
    end: int
    header: str
    """The first line of the table."""
    rate_columns: frozenset
    """The cell indexes (split at "|") whose body cells hold nothing but `_RATE_COLUMN_CELL`."""


def _table(text: str, start: int, end: int) -> _Table:
    lines = text[start:end].split("\n")
    rule = next((i for i, line in enumerate(lines) if _TABLE_RULE.fullmatch(line)), None)
    body = lines[rule + 1:] if rule is not None else lines
    width = max(line.count("|") + 1 for line in lines)
    bad = set()
    for row in body:
        for col, cell in enumerate(row.split("|")):
            if col not in bad and not _RATE_COLUMN_CELL.fullmatch(cell.strip(_CELL_TRIM)):
                bad.add(col)
    return _Table(start, end, lines[0], frozenset(c for c in range(width) if c not in bad))


@functools.lru_cache(maxsize=8)
def _tables(text: str) -> tuple[list[int], list[tuple[int, int]], dict[int, _Table]]:
    """The spans of the Markdown tables of `text`, found once per text: a check per cell that walked its table cost
    a table of n rows n squared steps. Each table is read on its first use (`_table_at`) and kept in the dict."""
    spans = [(m.start(), m.end()) for m in _TABLE_BLOCK.finditer(text)]
    return [a for a, _ in spans], spans, {}


def _table_at(text: str, at: int) -> _Table | None:
    """The table that holds position `at`, or None."""
    starts, spans, read = _tables(text)
    i = bisect.bisect_right(starts, at) - 1
    if i < 0 or not spans[i][0] <= at < spans[i][1]:
        return None
    if i not in read:
        read[i] = _table(text, *spans[i])
    return read[i]


def _rate_column(text: str, start: int, end: int, table: _Table) -> bool:
    """True for a span of Markdown table cells that each hold just a rate (`| 0.123456 |`) in columns whose body
    cells hold nothing but prices, whole numbers, dashes or empty cells: a column of rates, not a number to call."""
    parts = text[start:end].split("|")
    if not all(_RATE_RE.fullmatch(c.strip(_CELL_TRIM)) for c in parts):
        return False
    a = text.rfind("\n", 0, start) + 1
    b = text.find("\n", end)
    before = text[a:start]
    after = text[end:len(text) if b < 0 else b]
    if before[before.rfind("|") + 1:].strip(_CELL_TRIM) or "|" not in after \
            or after[:after.find("|")].strip(_CELL_TRIM):
        return False      # the rate shares its cell with something else
    first = before.count("|")
    return all(c in table.rate_columns for c in range(first, first + len(parts)))


_VERSION_WORD = (r"(?<![^\W_])(?:version|versions|ver|release|releases|build|builds|engine|kernel|firmware|patch"
                 r"|revision|rev)(?![^\W_])")
_VERSION_BEFORE_RE = re.compile(
    r"(?i)(?:%s|(?<![^\W_])v)[ \t:=(|*_`~#-]*(?:(?:is|are|ist|sind|now|jetzt)[ \t:]+)?"
    r"(?:v?\d+(?:\.\d+)+[ \t,;/|*_`~)]+(?:(?:and|or|und|oder)[ \t]+)?)*v?$"
    % _VERSION_WORD)
"""A version word before a dotted number in its line, other versions in a list between them allowed: "cluster
version is 8.2.1.220", "versions 23.3.2.37 and 22.8.5.29", "| Engine | 8.2.1.220 |", "v8.2.1.220"."""
_VERSION_HEADER_RE = re.compile(r"(?i)%s" % _VERSION_WORD)
_VERSION_CELL_RE = re.compile(r"v?\d+(?:\.\d+){1,4}(?:[-+][\w.]+)?|[-–—]?|(?i:n/?a)")
"""What a column of versions holds: dotted numbers (a suffix such as -lts allowed), an empty cell, a dash or n/a."""
_VERSION_LOOKBACK = 120


def _version_shaped(text: str, start: int, end: int) -> bool:
    """True for a dotted quad that is a software version, not an address (tcp-6ntg): a version word before it in
    its line, the header of its table column a version word, or a column of versions (every body cell a dotted
    number, at least one of them no address: three parts or a part over 255). A network with a prefix stays an
    address, and so does a dotted quad in prose with no version word before it."""
    if "/" in text[start:end]:
        return False
    a = text.rfind("\n", 0, start) + 1
    if _VERSION_BEFORE_RE.search(text, max(a, start - _VERSION_LOOKBACK), start):
        return True
    if not text[a:start].lstrip().startswith("|"):
        return False
    table = _table_at(text, start)
    if table is None:
        return False
    col = text[a:start].count("|")
    lines = text[table.start:table.end].split("\n")
    header = lines[0].split("|")
    if col < len(header) and _VERSION_HEADER_RE.search(header[col]):
        return True
    rule = next((i for i, line in enumerate(lines) if _TABLE_RULE.fullmatch(line)), None)
    body = lines[rule + 1:] if rule is not None else lines
    cells = [row.split("|")[col].strip(_CELL_TRIM) for row in body if row.count("|") >= col]
    if not cells or not all(_VERSION_CELL_RE.fullmatch(c) for c in cells):
        return False
    return any(c and c[0] in "v0123456789" and _octets(c) is None for c in cells)


_CALENDAR_DATE_RE = re.compile(r"(?<![\d.-])(?:(?:19|20)\d\d-(?:0[1-9]|1[012])-(?:0[1-9]|[12]\d|3[01])"
                               r"|(?:0?[1-9]|[12]\d|3[01])\.(?:0?[1-9]|1[0-2])\.(?:19|20)\d\d)(?![\d.-]?\d)")
"""An ISO date (2026-11-19) or a German date (19.11.2026): never a number to call, nor a part of one, also when
two stand side by side in table cells."""


def _without_dates(text: str) -> str:
    """`text` with every calendar date blanked to spaces of the same length, for the phone search only: a blank run
    of ten is no separator, so neither the date nor its digits join a number next to it."""
    return _CALENDAR_DATE_RE.sub(lambda m: " " * len(m.group(0)), text) if "." in text or "-" in text else text


_DATE_RE = re.compile(r"0?\d{1,2}[ ./-]0?\d{1,2}[ ./-]\d{2,4}|0\d[ ./-]\d{4}")
"""dd.mm.yyyy, dd mm yyyy and mm/yyyy: a date, not a number to call."""


def _phone_ok(s: str) -> bool:
    s = s.replace("\uff0b", "+").replace("\\", "")
    n = sum(c.isdigit() for c in s)
    if not 6 <= n <= 15:
        return False
    body = re.sub(r"^\(?\+?\d{0,3}\)?[\s./-]*", "", s) if s.startswith(("(", "+")) else s
    if _DATE_RE.fullmatch(s.strip()) or _DATE_RE.fullmatch(body.strip()):
        return False
    if re.fullmatch(r"\d{1,3}(?:\.\d{1,3}){3}", s.strip()):
        return False      # a dotted quad is an address (a kept one is not a number to call)
    # An unbroken run of digits that only starts with a zero is far more often a code than a number: WAF
    # and platform error codes (010000, 080263), order numbers, offsets. A written phone number carries a
    # country code or a separator between the area code and the subscriber number. Without either, ask for
    # the length a German number really has (shortest area code plus shortest subscriber number is nine).
    if not s.startswith(("+", "(")) and not any(c in " ./- ‐‑–\n" for c in s):
        return n >= 9
    return True


_BIC_LABEL = r"(?i:bic|swift)(?:[\s-]*code)?[\s:.=-]*"


_ISO_COUNTRIES = frozenset("""AD AE AF AG AI AL AM AO AQ AR AS AT AU AW AX AZ BA BB BD BE BF BG BH BI BJ BL BM BN BO BQ BR BS BT
BV BW BY BZ CA CC CD CF CG CH CI CK CL CM CN CO CR CU CV CW CX CY CZ DE DJ DK DM DO DZ EC EE EG EH ER ES ET FI FJ FK FM FO
FR GA GB GD GE GF GG GH GI GL GM GN GP GQ GR GS GT GU GW GY HK HM HN HR HT HU ID IE IL IM IN IO IQ IR IS IT JE JM JO JP KE
KG KH KI KM KN KP KR KW KY KZ LA LB LC LI LK LR LS LT LU LV LY MA MC MD ME MF MG MH MK ML MM MN MO MP MQ MR MS MT MU MV MW MX
MY MZ NA NC NE NF NG NI NL NO NP NR NU NZ OM PA PE PF PG PH PK PL PM PN PR PS PT PW PY QA RE RO RS RU RW SA SB SC SD SE SG SH
SI SJ SK SL SM SN SO SR SS ST SV SX SY SZ TC TD TF TG TH TJ TK TL TM TN TO TR TT TV TW TZ UA UG UM US UY UZ VA VC VE VG VI VN
VU WF WS XK YE YT ZA ZM ZW""".split())
"""The country codes of ISO 3166-1 alpha-2 (XK, the code of Kosovo that banks use, included): positions 5 and 6 of a BIC."""
_BIC_PREFIX = re.compile(r"(?i)^(?:bic|swift)(?:[\s-]*code)?[\s:.=-]*")


_NOUN_ENDINGS = ("ung", "ungen", "heit", "heiten", "keit", "keiten", "schaft", "schaften", "tion", "tionen", "ität")
_LINKS = ("s", "es", "n", "en", "e", "er")


@functools.lru_cache(maxsize=1)
def _dictionary() -> frozenset[str]:
    """The words of the dictionary lists, case folded: rules/known-words-de.txt, known-words.txt (its first column) and
    common-words.txt. A missing list gives fewer words."""
    out: set[str] = set()
    for name in ("known-words-de.txt", "known-words.txt", "common-words.txt"):
        try:
            lines = (RULES_DIR / name).read_text(encoding="utf-8").splitlines()
        except OSError:
            continue
        out.update(line.split("\t")[0].strip().casefold() for line in lines if line.strip() and not line.startswith("#"))
    return frozenset(out)


def _two_words(low: str, depth: int = 0) -> bool:
    """The word is two or three dictionary words of four letters or more joined (Hintergrund, Schlusswort), with the
    sounds a German compound puts between its parts."""
    words = _dictionary()

    def part(w: str) -> bool:
        return len(w) >= 4 and w in words

    if depth > 2:
        return False
    for i in range(4, len(low) - 3):
        head, tail = low[:i], low[i:]
        if part(head) or any(head.endswith(k) and part(head[:-len(k)]) for k in _LINKS):
            if part(tail) or _two_words(tail, depth + 1):
                return True
    return False


@functools.lru_cache(maxsize=1024)
def _dictionary_bic(low: str) -> bool:
    """The word stands in a dictionary list or is its plural, ends like a German noun (Zielsetzung) or is two words
    joined (Hintergrund): a chapter title in capitals."""
    words = _dictionary()
    plural = any(low.endswith(e) and len(low) - len(e) >= 4 and low[:-len(e)] in words
                 for e in ("ern", "en", "er", "es", "e", "n", "s"))
    return low in words or plural or (len(low) >= 8 and low.endswith(_NOUN_ENDINGS)) or _two_words(low)


def _bic_ok(s: str) -> bool:
    # an all-letter 8-character word is too often an ordinary word; accept it only with a digit, at full
    # length 11 in capitals or when the caller saw a BIC or SWIFT label (the pattern carries the label then). In
    # every case positions 5 and 6 are a country code of ISO 3166 and the word is no dictionary word (B-090)
    labelled = bool(_BIC_PREFIX.match(s))
    code = "".join(_BIC_PREFIX.sub("", s).split()) if labelled else s
    if len(code) not in (8, 11) or code[4:6].upper() not in _ISO_COUNTRIES or _dictionary_bic(code.casefold()):
        return False
    return labelled or (len(code) == 11 and code.isupper()) or any(c.isdigit() for c in code)


_VAT_BODY = (
    r"DE[ .\t-]{0,2}\d{3}[ .]?\d{3}[ .]?\d{3}|ATU[ .\t-]{0,2}\d{4}[ .]?\d{4}|NL[ .\t-]{0,2}\d{9}[ .]?B[ .]?\d{2}"
    r"|FR[ .\t-]{0,2}[0-9A-Z]{2}[ .]?\d{9}"
    r"|IT[ .]?\d{11}|ES[ .]?[A-Z0-9]\d{7}[A-Z0-9]|PL[ .]?\d{10}|CZ[ .]?\d{8,10}|BE[ .]?0?\d{9}|LU[ .]?\d{8}"
    r"|DK[ .]?\d{8}|CHE[ .-]?\d{3}[ .]?\d{3}[ .]?\d{3}(?:[ ]?(?:MWST|TVA|IVA))?|SE[ .]?\d{12}|IE[ .]?\d[A-Z0-9+*]\d{5}[A-Z]{1,2}"
    r"|GB[ .]?\d{3}[ .]?\d{4}[ .]?\d{2}(?:[ .]?\d{3})?|PT[ .]?\d{9}|FI[ .]?\d{8}|HU[ .]?\d{8}|SK[ .]?\d{10}"
    r"|EE[ .]?\d{9}|LV[ .]?\d{11}|LT[ .]?\d{9}(?:\d{3})?|SI[ .]?\d{8}|HR[ .]?\d{11}|RO[ .]?\d{2,10}|BG[ .]?\d{9,10}"
    r"|CY[ .]?\d{8}[A-Z]|MT[ .]?\d{8}|EL[ .]?\d{9}|NO[ .]?\d{9}(?:[ ]?MVA)?"
)


def _vat_ok(s: str) -> bool:
    return sum(c.isdigit() for c in s) >= 7


_TAX_LABEL = (
    r"(?i:steuer[\s-]*(?:identifikationsnummer|nummer|nr\.?|id(?:[\s-]*(?:nr\.?|nummer))?)|st\.?[\s-]*nr\.?|stnr\.?"
    r"|steuerliche[\s-]+identifikationsnummer|idnr\.?|tax[\s-]*(?:id|number|no\.?)|tin)[\s:.=]*"
)

# --------------------------------------------------------------------------- the patterns

_P = re.compile

# (kind, pattern, check, label pattern stripped from the start of the span)
PATTERNS: list[tuple[str, re.Pattern, Callable[[str], bool] | None, re.Pattern | None]] = [
    ("MAIL", _P(r"(?i)(?<![\w.%%+-])(?:\"[^\"\n]{1,64}\"|[^\s@<>\"()\[\],;:]{1,64})%s"
                r"(?:%s(?![^\W_])|\[?(?:\d{1,3}\.){3}\d{1,3}\]?(?![\w.-]*\d)|\[ipv6:[0-9a-f:.]+\])"
                % (_AT, _HOST)), None, None),
    ("URL", _P(r"(?i)\b(?:https?|hxxps?|ftps?|sftp|ssh|smb|ldaps?|rdp|vnc|git|wss?)://"
               r"(?:\[\.\]|[^\s<>\"'`)\]}|])+(?<![.,;:!?])"), _url_ok, None),
    ("IBAN", _P(r"(?i)(?<![A-Za-z0-9])(?:iban[\s:.=-]*)?[A-Z]%s*[A-Z]%s*\d%s*\d(?:%s*[A-Z0-9]){11,30}(?![A-Za-z0-9])"
                % (_IBAN_SEP, _IBAN_SEP, _IBAN_SEP, _IBAN_SEP)), _iban_ok, _P(_IBAN_LABEL)),
    ("VAT", _P(r"(?i)\b(?:%s)\b" % _VAT_BODY), _vat_ok, None),
    ("IP", _P(r"(?<![\d.])(?:%s%s){3}%s(?:/(?:3[0-2]|[12]?\d))?(?![\d.]*\d)" % (_OCTET, _DOT, _OCTET)), _ipv4_ok,
     None),
    ("IP", _P(r"(?i)(?<![\w-])ip-%s-%s-%s-%s(?![\w-])" % (_OCTET, _OCTET, _OCTET, _OCTET)), _ipv4_ok, None),
    ("IP", _P(r"(?<![0-9A-Fa-f])(?:[0-9A-Fa-f]{1,4}:){1,7}(?::[0-9A-Fa-f]{1,4}){0,6}(?:[0-9A-Fa-f]{1,4}|:)?"
              r"(?:/\d{1,3})?(?![\w:])"), _ipv6_ok, None),
    ("MAC", _P(r"(?i)(?<![\w:.-])(?:(?:mac|hwaddr|ether|lladdr)[\s:=-]*)?(?:[0-9a-f]{2}([:\- ])[0-9a-f]{2}"
               r"(?:\1[0-9a-f]{2}){4}|[0-9a-f]{4}([.-])[0-9a-f]{4}\2[0-9a-f]{4})(?![\w:.-])"), None,
     _P(r"(?i)(?:mac|hwaddr|ether|lladdr)[\s:=-]*")),
    ("MAC", _P(r"(?i)(?:mac|hwaddr|ether|lladdr)[\s:=-]*[0-9a-f]{12}(?![\w])"), None,
     _P(r"(?i)(?:mac|hwaddr|ether|lladdr)[\s:=-]*")),
    ("PHONE", _P(r"(?<![\w+\uff0b])(?:[+\uff0b]\d{1,3}|\(\+\d{1,3}\))%s?(?:\(0?\d{0,5}\)%s?)?\d{1,5}(?:%s?\d{2,}){1,5}(?!\d)"
                 % (_PHONE_SEP, _PHONE_SEP, _PHONE_SEP)), _phone_ok, None),
    ("PHONE", _P(r"(?<!\d:)(?<![\w+.,/])%s00[ \t]?[1-9]\d{0,2}%s(?:\(0\)%s?)?\d{1,5}(?:%s?\d{2,}){1,5}(?!\d)"
                 % (_ERROR_CODE_NUMBER, _PHONE_SEP, _PHONE_SEP, _PHONE_SEP)), _phone_ok, None),
    ("PHONE", _P(r"%s%s(?:\(0\d{1,5}\)|\(0\)[ \t]?\d{1,5}|0[ \t.]\d{1,5}|0\d{1,5})%s?\d{1,5}+(?:%s?\d{1,5}+){0,12}(?![\d.,]\d)(?!\w)"
                 % (_PHONE_START, _ERROR_CODE_NUMBER, _PHONE_SEP, _PHONE_SEP2)), _phone_ok, None),
    ("BIC", _P(r"(?i)(?:bic|swift)(?:[\s-]*code)?[\s:.=-]*\b[A-Z]{4}[ ]?[A-Z]{2}[ ]?[A-Z0-9]{2}(?:[ ]?[A-Z0-9]{3})?\b"),
     _bic_ok, _P(_BIC_LABEL)),
    ("BIC", _P(r"\b[A-Z]{6}[A-Z0-9]{2}(?:[A-Z0-9]{3})?\b"), _bic_ok, None),
    ("HRB", _P(r"(?i)\b(?:HR[ ]?[AB]|handelsregister[\s-]*[AB])[\s.:\-]*(?:nr\.?[\s.:]*)?\d{3,6}(?:[ ]?[A-Z]\b)?"),
     None, _P(r"(?i)handelsregister[\s-]*(?=[AB])")),
    ("TAX", _P(r"(?<![\d/])\d{2,3}/\d{3,4}/\d{4,5}(?![\d/])|(?<![\d/])\d{5}/\d{5}(?![\d/])"), None, None),
    ("TAX", _P(r"%s\d[\d /.-]{7,15}\d" % _TAX_LABEL), None, _P(_TAX_LABEL)),
    # a host followed by a code or config suffix is the stem of a file name (gitlab-ci.example.yml, values.example.yaml:
    # ask 2026-12-16-tcp-bqxi-2)
    ("URL", _P(r"(?i)(?<![\w.-])(?:\*?\.)?%s(?![^\W_])(?!\.(?:%s)(?![^\W_]))(?:/(?:\[\.\]|[^\s<>\"'`)\]])*)?"
               % (_HOST, "|".join(sorted(_CONFIG_SUFFIXES, key=lambda t: (-len(t), t))))), _domain_ok, None),
]

_PRIORITY = {kind: i for i, kind in enumerate(dict.fromkeys(k for k, _, _, _ in PATTERNS))}
_FLAVOR_TAIL = re.compile(r"\.(?:[a-z0-9-]*\d[a-z0-9-]*|[a-z0-9-]+\.[a-z0-9-]+)(?![\w])", re.IGNORECASE)
_SCHEME_START = re.compile(r"(?i)[a-z]+://")
_HOST_NUMBER_IP = re.compile(r"\d{1,4}[ \t|]+((?:\d{1,3}\.){3}\d{1,3})")


def _host_number_ip(value: str) -> bool:
    """A number, a cell border or blanks, then a dotted quad whose four parts are octets."""
    m = _HOST_NUMBER_IP.fullmatch(value)
    return bool(m) and all(int(x) <= 255 for x in m.group(1).split("."))
_IBAN_SHAPE = re.compile(r"\b[A-Za-z]{2}\d{2}(?: ?[A-Za-z0-9]{4}){2,7}(?: ?[A-Za-z0-9]{1,3})?\b")
"""The strict shape of an IBAN, for the rule that digits inside it are never a phone number: the loose pattern
above would swallow any spaced number between two letters."""
_BSI_TR_NUMBER = re.compile(r"0\d{4}(?:-\d{1,2})?")
_BSI_TR_BEFORE = re.compile(r"(?<![A-Za-z0-9])TR[ \u00a0-]?$")
"""A technical guideline of the BSI: TR, five digits that start with 0, and the part after a dash (TR-02102-1,
TR-03116-4, TR 03125). Its number has the shape of a national phone number with a five digit area part."""


def _bsi_guideline(text: str, start: int, end: int) -> bool:
    """True for a phone-shaped span that is exactly the number of a BSI guideline id: the upper case TR right in
    front of it and nothing more than the five digits and the part number. A longer number after TR (more digit
    groups, a subscriber number) stays a phone number, and so does every number without the TR in front."""
    if not _BSI_TR_NUMBER.fullmatch(text[start:end]) or (end < len(text) and text[end].isdigit()):
        return False
    return bool(_BSI_TR_BEFORE.search(text[max(0, start - 4):start]))


_ID_SHAPE = re.compile(
    r"(?<![0-9A-Za-z])(?=[0-9-]{0,64}[a-fA-F])(?:[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}"
    r"|[0-9a-fA-F]{64}|[0-9a-fA-F]{40}|[0-9a-fA-F]{32}|[0-9a-fA-F]{16})(?![0-9A-Za-z])")
"""An id of 16, 32, 40 or 64 hex digits with a letter among them or a uuid (a request id, a resource id): what lies
inside it is no phone number, IBAN or address (task T7). A run of digits alone stays a number."""

_TAG_ATTRS = r"""(?:\s(?:(?>"[^"<]*")|(?>'[^'<]*')|[^<>])*+)?"""
_MARKUP_RE = re.compile(
    r"<!--.*?-->|<!\[CDATA\[.*?\]\]>|<\?.*?\?>|<![^<>]{0,200}>|</?[A-Za-z][A-Za-z0-9:-]*%s/?>" % _TAG_ATTRS, re.S)
"""Markup a viewer does not show. A tag is a tag name followed by attributes or the closing bracket: an address
or a URL in angle brackets (<user@host>) is not markup."""
_SPACED_CHAR = r"(?:[^\W_]|[.:/@+-])"
_SPACED_RUN_RE = re.compile(r"(?<![^\W_])(?:%s {1,3}){5,}%s(?![^\W_])" % (_SPACED_CHAR, _SPACED_CHAR))
"""Six or more characters each followed by one to three spaces: the way pdftotext writes letter spaced text."""


_CELL_SEP_RE = re.compile(r"[ \t]*[*_`~]{0,2}[ \t]*\|[ \t]*[*_`~]{0,2}[ \t]*")
"""The border between two Markdown table cells, emphasis or code marks next to it included: a value typed over
two cells (an area code and a number, the groups of an IBAN in boxes, one half in bold) reads as one value
across it. The view finds the same spans with `_cell_seps` (B-141): the pattern itself tries every blank of a long
run of blanks (a code file as the rules read it, its words blanked) against every other and took seconds there."""
_CELL_BLANKS = frozenset(" \t")
_CELL_MARKS = frozenset("*_`~")


def _cell_seps(text: str):
    """The spans `_CELL_SEP_RE.finditer(text)` gives, found from each `|` outward in time linear in the text: blanks,
    up to two marks and blanks before it (no earlier than the end of the span before) and the same after it."""
    last = 0
    n = len(text)
    i = text.find("|")
    while i >= 0:
        a = i
        while a > last and text[a - 1] in _CELL_BLANKS:
            a -= 1
        marks = 0
        while marks < 2 and a > last and text[a - 1] in _CELL_MARKS:
            a -= 1
            marks += 1
        while a > last and text[a - 1] in _CELL_BLANKS:
            a -= 1
        b = i + 1
        while b < n and text[b] in _CELL_BLANKS:
            b += 1
        marks = 0
        while marks < 2 and b < n and text[b] in _CELL_MARKS:
            b += 1
            marks += 1
        while b < n and text[b] in _CELL_BLANKS:
            b += 1
        yield a, b
        last = b
        i = text.find("|", b)


_WRAP_RE = re.compile(r"(?i)(?<![\w.:/@%-])((?:[a-z][a-z0-9+.-]{0,9}://)?(?:[^\s/@]{1,64}@)?[^\W_][\w-]*(?:\.[\w-]*)+)"
                      r"(\n[ \t]*)([\w-]+(?:\.[\w-]+)*)")
"""A host name cut at the end of a line (a URL wrapped by the layout of a PDF: `https://obs.otc.t-systems.c` and
`om/...` on the next line), the scheme and a user part allowed in front: group 1 the head, 2 the break, 3 the
rest of the host on the next line."""


def _wrap_joins(text: str) -> list[tuple[int, int, int, int]]:
    """Every host name cut by a line break that only joined is an allowed host (a public TCP endpoint or another host
    the patterns never report, T8): the start of the host, the start and end of the break (the blanks after it
    included) and the end of the host. A foreign host is not joined, so its cut head is still found."""
    if "\n" not in text:
        return []
    out: list[tuple[int, int, int, int]] = []
    for m in _WRAP_RE.finditer(text):
        head = re.sub(r"(?i)^[a-z][a-z0-9+.-]*://", "", m.group(1)).split("@")[-1]
        if not _allowed_host(head) and _allowed_host(head + m.group(3)):
            out.append((m.start(1), m.start(2), m.end(2), m.end(3)))
    return out


def _view(text: str, wraps: list[tuple[int, int, int, int]] = ()) -> tuple[str, list[int] | None]:
    """`text` with markup inside a value taken out, letter spaced runs closed up, cell borders between two values
    read as one space and a TCP host cut by a line break joined, and the position in `text` of every view
    character (`wraps`: the cut hosts of `_wrap_joins`). (text, None) when nothing changes."""
    edits: list[tuple[int, int, str]] = [(m.start(), m.end(), "") for m in _MARKUP_RE.finditer(text)]
    edits.extend((b, c, "") for _, b, c, _ in wraps)
    for m in _SPACED_RUN_RE.finditer(text):
        a = m.start()
        edits.extend((a + g.start(), a + g.end(), "") for g in re.finditer(r" {1,3}", m.group(0)))
    for a, b in _cell_seps(text):
        if 0 < a and b < len(text) and text[a - 1].isalnum() and text[b].isalnum():
            edits.append((a, b, " "))
    if not edits:
        return text, None
    edits.sort()
    out: list[str] = []
    positions: list[int] = []
    last = 0
    for a, b, rep in edits:
        if a < last:
            continue
        out.append(text[last:a])
        positions.extend(range(last, a))
        out.append(rep)
        positions.extend([a] * len(rep))
        last = b
    out.append(text[last:])
    positions.extend(range(last, len(text)))
    return "".join(out), positions


# --------------------------------------------------------------------------- the code view (T12)

CODE_SUFFIXES = (".tf", ".tfvars", ".py", ".sh", ".js", ".yaml", ".yml", ".json", ".ps1", ".psm1")
"""Files read in the code view: a dotted reference (`module.lb.listener_port`, `self.client.name`) is code there,
and so is a member of a PowerShell variable (`$Reply.Host`)."""
_CODE_TLDS = frozenset({"com", "de", "org", "net", "io", "cloud", "eu"} |
                       {d.rsplit(".", 1)[-1] for d in ALLOW_DOMAINS if "." in d})
"""The last labels a bare host in code may end with to count as a web address: a short built-in list and the
public suffixes of `rules/allow-domains.txt`."""
_CODE_LEFT = frozenset("=([.")


def is_code_file(path) -> bool:
    return path is not None and Path(str(path)).suffix.lower() in CODE_SUFFIXES


def code_url_kept(text: str, start: int, end: int) -> bool:
    """Whether a url hit at text[start:end] stays a web address in the code view. One with a scheme always does.
    A bare host does only when its last label is in `_CODE_TLDS` and it does not sit right of `=`, `(`, `[` or
    `.` in its line (blanks between them aside): there it is a reference of the code. A host in quotes is kept."""
    value = text[start:end]
    if "://" in value:
        return True
    if value.startswith(".") or text[start - 1:start] == "$":
        return False      # a member (`$Reply.Host`, `.Server.local`) is code, not an address
    last = _plain_host(value.split("/")[0]).rsplit(".", 1)[-1]
    if last not in _CODE_TLDS:
        return False
    left = text[text.rfind("\n", 0, start) + 1:start].rstrip(" \t")
    return not (left and left[-1] in _CODE_LEFT)


def code_bic_kept(text: str, start: int) -> bool:
    """Whether a bank code hit at text[start:] stays one in the code view: not a token right after `$` or a dot
    (`$HOSTNAME1`, `$Obj.ADDOMAIN`), which is a variable or a member of the code."""
    return text[start - 1:start] not in ("$", ".")


def code_view(text: str, spans: list[Span]) -> list[Span]:
    """`spans` of `text` with the url and bic hits the code view does not keep taken out; every other class stays."""
    return [s for s in spans if (s.cls != "url" or code_url_kept(text, s.start, s.end))
            and (s.cls != "bic" or code_bic_kept(text, s.start))]


def text_cache(small: int = 4096, large: int = 64, cut: int = 2048):
    """`functools.lru_cache` for a function of one text whose answer depends on the text alone, in two parts: texts
    of up to `cut` characters and longer ones. A code file sends hundreds of short literal pieces through the same
    functions between two reads of its whole text; in one small cache they pushed the whole text out and it was
    scanned again each time (dev ask of 2026-12-10, a source package of 1500 members)."""
    def wrap(function):
        short = functools.lru_cache(maxsize=small)(function)
        long = functools.lru_cache(maxsize=large)(function)

        @functools.wraps(function)
        def call(text):
            return (short if len(text) <= cut else long)(text)

        def cache_clear() -> None:
            short.cache_clear()
            long.cache_clear()

        call.cache_clear = cache_clear
        return call
    return wrap


def find_structured(text: str, code: bool = False) -> list[Span]:
    """All structured-data spans in `text`, sorted by position, never overlapping. A value that is broken by
    markup (a comment or an empty tag pair inside it) or spread out letter by letter is found through a view
    of the text and reported at its place in `text`, markup included. `code` reads the text in the code view."""
    spans = [Span(start=a, end=b, cls=cls) for a, b, cls in _find_structured_cached(text)]
    return code_view(text, spans) if code else spans


@text_cache(large=256)
def _find_structured_cached(text: str) -> tuple[tuple[int, int, str], ...]:
    """The same text is searched many times in one intake (detection, learning, sanitising, the final checks); the
    answer depends on the text alone, so the last texts are remembered as plain tuples (a Span can be changed)."""
    return tuple((s.start, s.end, s.cls) for s in _find_structured(text))


_PHONE_CUE_RE = re.compile(
    r"(?i)(?<![^\W\d_])(?:tel|fon|fax|ruf|call|dial|sms|cell|mob)"
    r"|telefon|phone|mobil|handy|fax|rufnummer|anruf|rückruf|rueckruf|notruf|durchwahl|kurzwahl|hotline|erreich"
    r"|whatsapp|kontakt|contact|notfall|bereitschaft|zentrale|festnetz|anschluss|nebenstelle|service|sammel|privat"
    r"|büro|buero|office|dienst|support|helpdesk|pager")
"""A word that announces a number to call: tel, fon, fax, ruf, call and the like at the start of a word (Tel.,
Rufnummer, never the tel of Bestellnummer or Kostenstelle) and the longer ones anywhere in a word (Mobiltelefon,
Servicenummer, Rückruf). Where one stands near a number, the number stays a phone number."""
_NUMBER_LABEL_ENDS = ("nummer", "nummern", "number", "numbers", "kennung", "schlüssel", "schluessel", "zeichen",
                      "code", "id", "ids", "nr", "no", "num")
_NUMBER_LABEL_WORDS = frozenset((
    "artikel", "auftrag", "bestellung", "rechnung", "ticket", "vorgang", "charge", "los", "lot", "part", "order",
    "invoice", "sku", "po", "serial", "item", "material", "kostenstelle", "konto", "beleg", "lieferschein", "vertrag",
    "contract", "case", "incident", "change", "request", "anfrage", "angebot", "quote", "position", "pos", "teil",
    "zähler", "zählerstand", "messwert", "inventar", "asset", "batch", "reference", "ref", "referenz", "aktenzeichen",
    "az", "kennzeichen", "psp-element", "buchungskreis", "lizenz", "licence", "license", "sendung", "shipment",
    "lieferung", "delivery", "paket", "parcel", "tracking", "barcode", "ean", "gtin", "isbn", "revision", "release",
    "build", "job", "run", "lauf", "projekt", "project", "kontierung", "sachkonto", "debitor", "kreditor",
))
_NUMBER_LABEL_BEFORE = re.compile(
    r"(?P<label>[^\W\d_][\w-]*)[ \t]*(?:(?i:nr|no|num|number|nummer|id)\.?)?[ \t]*[:=#]?[ \t]*"
    r"(?:\d[\d \t./-]{0,20})?$")
"""The label right before a number on its line, with "Nr." or a colon between them and with the first digit
groups of the same number (Artikelnummer 4711 0815 12: the phone shape starts at 0815)."""
_NUMBER_LOOKBACK = 48
_NUMBER_LOOKAHEAD = 24
_INTERNATIONAL_START = re.compile(r"[+\uff0b(]|00[ \t]?[1-9]")


def _number_label(word: str) -> bool:
    """The label of a kind of number that is no phone number: Artikelnummer, Bestell-Nr, Order (number), SKU,
    Kostenstelle. Never a word with a phone cue in it (Telefonnummer, Rufnummer, Servicenummer) and never the bare
    word Number, Nummer, Nr or ID, which says nothing about the kind."""
    low = word.casefold().strip("-_.")
    if not low or _PHONE_CUE_RE.search(low):
        return False
    return low in _NUMBER_LABEL_WORDS or any(low.endswith(e) and len(low) >= len(e) + 3 for e in _NUMBER_LABEL_ENDS)


_KEPT_NUMBERS: list | None = None
"""The numbers `_labelled_number` kept as written, collected while `labelled_numbers` runs."""


def labelled_numbers(text: str) -> int:
    """How many distinct phone-shaped numbers of `text` stay as written because the label of another kind of
    number announces them (`_labelled_number`). For the import report; the number itself is not returned."""
    global _KEPT_NUMBERS
    if not re.search(r"\d{3}", text):
        return 0
    _KEPT_NUMBERS = []
    try:
        _find_structured(text)
        return len(set(_KEPT_NUMBERS))
    finally:
        _KEPT_NUMBERS = None


def _labelled_number(text: str, start: int, end: int) -> bool:
    kept = _number_label_before(text, start, end)
    if kept and _KEPT_NUMBERS is not None:
        _KEPT_NUMBERS.append("".join(c for c in text[start:end] if c.isdigit()))
    return kept


def _number_label_before(text: str, start: int, end: int) -> bool:
    """True for a phone-shaped span that the label of another kind of number announces (wipe-learn 2026-11-28):
    a national number (no plus sign, no 00 and no bracket at its start) right after such a label on its line
    (Artikelnummer 4711 0815 12, Order number: 0171 5550123, Rechnung Nr. 0221 334455) or in a Markdown table
    column under such a header, with no phone word in the 48 characters before it on the line, in the 24 after
    it (unless a number of its own follows that word) or in the header. The idea is the context words of Microsoft Presidio (MIT licence), whose phone
    recognizer gives a weak score that context words raise (presidio-analyzer, predefined_recognizers/generic/
    phone_recognizer.py and context_aware_enhancers/lemma_context_aware_enhancer.py) and the absence penalty of
    pii-anon (Apache-2.0, engines/regex/confidence.py); rewritten here for labels that lower the score."""
    if _INTERNATIONAL_START.match(text, start):
        return False
    line_start = text.rfind("\n", 0, start) + 1
    line_end = text.find("\n", end)
    line_end = len(text) if line_end < 0 else line_end
    # a placeholder of the Workbench (PHONE-Q7M4 in the next cell of a sanitised copy) is no phone word
    before = codes.PLACEHOLDER_RE.sub(" ", text[max(line_start, start - _NUMBER_LOOKBACK):start])
    # after the number a placeholder stands for the number it replaced (Telefon PHONE-Q7M4): digits, no word
    after = codes.PLACEHOLDER_RE.sub("0000", text[end:min(line_end + 1, end + _NUMBER_LOOKAHEAD + 16)])
    if _PHONE_CUE_RE.search(before):
        return False
    # a phone word after the number speaks of this number (0171 5550123 mobil) unless a number of its own follows it
    # (Artikelnummer 4711 0815 12, Telefon 030 5550 1234)
    if any(not re.search(r"\d", after[m.end():]) for m in _PHONE_CUE_RE.finditer(after)):
        return False
    cell = before[before.rfind("|") + 1:]
    m = _NUMBER_LABEL_BEFORE.search(cell)
    if m and _number_label(m.group("label")):
        return True
    if "|" not in text[line_start:start] or cell.strip(_CELL_TRIM):
        return False      # no table cell or the number shares its cell with words in front of it
    table = _table_at(text, start)
    if table is None or table.start + len(table.header) >= start:
        return False
    heads = table.header.split("|")
    col = text[line_start:start].count("|")
    if col >= len(heads):
        return False
    words = re.findall(r"[^\W\d_][\w-]*", heads[col])
    if len(words) >= 2 and words[-1].casefold() in ("nr", "no", "num", "number", "nummer", "id"):
        words = words[:-1]      # Order number, Artikel Nr.: the word before names the kind
    return bool(words) and not _PHONE_CUE_RE.search(heads[col]) and _number_label(words[-1])


_CELL_TRIM = " \t*_`~"
_CELL_PHONE_TAIL = 4
"""The digits the cell right of a border must hold for a phone number over two cells: a subscriber number."""


def _cell_phones(text: str, start: int, end: int) -> list[Span]:
    """The phone numbers of a phone-shaped span that crosses table cell borders (T8). A number typed over two
    cells (an area code, then a subscriber number of at least `_CELL_PHONE_TAIL` digits) is one; digits of three
    cells (`018 | 018 | 3`) or a short number in the right cell are separate values, not a number to call."""
    cells: list[tuple[int, int]] = []
    a = start
    for i in [i for i in range(start, end) if text[i] == "|"] + [end]:
        b = i
        while a < b and text[a] in _CELL_TRIM:
            a += 1
        while b > a and text[b - 1] in _CELL_TRIM:
            b -= 1
        cells.append((a, b))
        a = i + 1
    out: list[Span] = []
    for (la, lb), (ra, rb) in zip(cells, cells[1:]):
        if la == lb or sum(c.isdigit() for c in text[ra:rb]) < _CELL_PHONE_TAIL:
            continue
        if out and out[-1].end > la:
            continue
        left, right = text[la:lb], text[ra:rb]
        joined = left + " " + right
        for p in _find(joined):
            if p.cls == "phone" and p.start < len(left) and p.end > len(left) + 1:
                out.append(Span(start=la + p.start, end=ra + p.end - len(left) - 1, cls="phone"))
                break
    return out


def _disjoint(spans: list[Span]) -> bool:
    """Whether no two of `spans` overlap (the overlap check in log time needs it)."""
    ordered = sorted((s.start, s.end) for s in spans)
    return all(ordered[i][1] <= ordered[i + 1][0] for i in range(len(ordered) - 1))


def _find_structured(text: str) -> list[Span]:
    wraps = _wrap_joins(text)
    view, positions = _view(text, wraps)
    spans = _find(view)
    if positions is None:
        return spans
    out: list[Span] = []
    for s in spans:
        start = positions[s.start]
        end = positions[s.end - 1] + 1
        if s.cls == "mac" and "|" in text[start:end]:
            continue      # short column names over six cells (| c0 | c1 | ... | c5 |) are no MAC address (T3)
        if s.cls == "phone" and _price_shaped(text, start, end):
            continue      # the price cells of a table row under a price column, judged in the text as written
        if s.cls == "ip" and "." in text[start:end] and _version_shaped(text, start, end):
            continue      # a version in a column of versions, judged in the text as written (tcp-6ntg)
        if s.cls == "phone" and _labelled_number(text, start, end):
            continue      # a number in a column under the header of another kind of number, in the text as written
        if s.cls == "phone" and "|" in text[start:end]:
            out.extend(_cell_phones(text, start, end))
            continue
        out.append(Span(start=start, end=end, cls=s.cls))
    # a TCP host cut by a line break is joined in the view; its cut pieces in the text as written are no address
    wrapped = [(a, d) for a, _, _, d in wraps]
    # a value that lies wholly inside markup (an address in an href, an IP in a comment) is gone from the view:
    # the text as written is searched as well and what the view did not find is added
    taken = _Intervals((a.start, a.end) for a in out) if _disjoint(out) else None
    for s in _find(text):
        if s.cls == "url" and any(a < s.end and s.start < d for a, d in wrapped):
            continue
        if taken is None:
            if not any(a.start < s.end and s.start < a.end for a in out):
                out.append(s)
        elif not taken.overlaps(s.start, s.end):
            taken.add(s.start, s.end)
            out.append(s)
    out.sort(key=lambda s: (s.start, s.end))
    return out


def _tcp_cover(text: str, start: int, end: int) -> bool:
    """Whether the web address at text[start:end] is the TCP service host that starts there (or a part of it)."""
    m = _TCP_IN_TEXT.match(text, start)
    return m is not None and end <= m.end()


class _Intervals:
    """Spans that do not overlap, kept sorted, for an overlap check in log time (a check against every kept span
    made a text of many short numbers cost n squared steps, review 2026-11-15)."""

    def __init__(self, spans: Iterable[tuple[int, int]] = ()):
        self.starts: list[int] = []
        self.ends: list[int] = []
        for a, b in sorted(spans):
            self.starts.append(a)
            self.ends.append(b)

    def overlaps(self, start: int, end: int) -> bool:
        i = bisect.bisect_left(self.starts, end)
        return i > 0 and self.ends[i - 1] > start

    def add(self, start: int, end: int) -> None:
        i = bisect.bisect_left(self.starts, start)
        self.starts.insert(i, start)
        self.ends.insert(i, end)


def _inside_any(spans: list[tuple[int, int]], start: int, end: int) -> bool:
    """Whether start..end lies inside one of `spans` (sorted, not overlapping, as finditer gives them)."""
    i = bisect.bisect_right(spans, (start, float("inf"))) - 1
    return i >= 0 and spans[i][0] <= start and end <= spans[i][1]


def find_kinds(text: str, kinds: tuple[str, ...]) -> list[Span]:
    """The spans of the classes `kinds` alone (MAIL, PHONE ...) in `text` as written, with the checks and filters of
    `find_structured` that judge those classes; no view and no other class is searched (the trusted fast path of the
    intake wipes mail addresses and phone numbers only, awb/intake/fastpath.py)."""
    return _find(text, frozenset(kinds))


def _find(text: str, kinds: frozenset | None = None) -> list[Span]:
    found: list[tuple[int, int, str]] = []
    dateless = _without_dates(text) if kinds is None or "PHONE" in kinds else text
    for kind, rx, ok, label in PATTERNS:
        if kinds is not None and kind not in kinds:
            continue
        pos = 0
        searched = dateless if kind == "PHONE" else text
        while True:
            m = rx.search(searched, pos)
            if m is None:
                break
            pos = m.end() if m.end() > m.start() else m.start() + 1
            value = m.group(0)
            start, end = m.start(), m.end()
            if ok is not None:
                verdict = ok(value)
                if verdict is False or verdict is None:
                    continue
                if verdict is not True:
                    end = start + int(verdict)      # the checker cut the value short, the search goes on there
                    pos = end
            if label is not None:
                # a label that was matched to prove the value is not part of the value
                lab = label.match(value)
                if lab:
                    start += lab.end()
            if kind == "PHONE":
                while end > start and text[end - 1] in " \t\n./- ‐‑–":
                    end -= 1
            if end > start:
                found.append((start, end, kind))
    # a price with a decimal separator and a currency or a price column near it is no number to call
    found = [t for t in found if not (t[2] == "PHONE" and _price_shaped(text, t[0], t[1]))]
    # digits inside something shaped like an IBAN are never a phone number, even when the IBAN is invalid
    iban_shaped = [(m.start(), m.end()) for m in _IBAN_SHAPE.finditer(text)]
    found = [t for t in found if not (t[2] == "PHONE" and _inside_any(iban_shaped, t[0], t[1]))]
    # a request id or a resource id is an id: nothing found inside it counts (T7)
    ids = [(m.start(), m.end()) for m in _ID_SHAPE.finditer(text)]
    if ids:
        found = [t for t in found if not _inside_any(ids, t[0], t[1])]
    # the size, date and clock columns of a listing, a file name and the zone offset of a time are not a number
    found = [t for t in found if not (t[2] == "PHONE" and _listing_part(text, t[0], t[1]))]
    # a number that the label of another kind of number announces (Artikelnummer, Order number, a table column
    # under one) with no phone word near it is that number, not a number to call
    found = [t for t in found if not (t[2] == "PHONE" and _labelled_number(text, t[0], t[1]))]
    # the number of a technical guideline of the BSI (TR-02102-1, TR 03116-4) is that id, not a number to call
    found = [t for t in found if not (t[2] == "PHONE" and _bsi_guideline(text, t[0], t[1]))]
    # a dotted number announced as a section of a document is a section, not an address: service
    # descriptions and contracts are full of "section 3.1.4.2" and every one of them parses as an IP
    found = [t for t in found if not (t[2] == "IP" and _SECTION_REF.search(text[max(0, t[0] - 28):t[0]])
                                       and not (_WEAK_SECTION_RE.search(text[max(0, t[0] - 28):t[0]])
                                                and max(_octets(text[t[0]:t[1]]) or [0]) >= 100))]
    # a dotted number announced as a version (a cluster version, a build of an engine) is a version (tcp-6ntg)
    found = [t for t in found if not (t[2] == "IP" and "." in text[t[0]:t[1]] and _version_shaped(text, t[0], t[1]))]
    # a bare host that a dot and a label with a digit (or two more labels) follow is the head of a flavor id,
    # not a host: rds.pg.c6.large.4 is no address under .pg (pptx-table-services of the red team of 2026-10-07)
    found = [t for t in found if not (t[2] == "URL" and _FLAVOR_TAIL.match(text, t[1])
                                       and not _SCHEME_START.match(text, t[0]))]
    # the number at the end of a host name in the cell before an IP (srv-db-01 | 10.0.0.5) is no phone number:
    # the address is an IP and the number belongs to the host (xlsx-host-number-before-ip)
    found = [t for t in found if not (t[2] == "PHONE" and _host_number_ip(text[t[0]:t[1]]))]
    # a public TCP service host (nat.eu-de, com.t-systems.otc.eu-de.dns) is no address: the web address pattern
    # reads its first labels (nat.eu), so the span that starts at such a host is dropped
    tcp_starts = {m.start() for m in _TCP_IN_TEXT.finditer(text)}
    if tcp_starts:
        found = [t for t in found if not (t[2] == "URL" and t[0] in tcp_starts and _tcp_cover(text, t[0], t[1]))]
    # longer first, then priority, then position; keep a span only when it overlaps nothing kept so far
    found.sort(key=lambda t: (-(t[1] - t[0]), _PRIORITY[t[2]], t[0]))
    kept: list[tuple[int, int, str]] = []
    taken = _Intervals()
    for s, e, k in found:
        if not taken.overlaps(s, e):
            taken.add(s, e)
            kept.append((s, e, k))
    kept.sort()
    return [Span(start=s, end=e, cls=k.lower()) for s, e, k in kept]
