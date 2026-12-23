"""The commit gate: refuse files that carry a name, a secret, a home path or anything the owner blocked.

Classes of findings:

    name         a registered form, found with the Matcher over the normalised text (only with a register)
    secret       a key-like assignment (ak, sk, secret, password, pass, pw, passphrase, token, api_key, access_key,
                 private_key, auth, credentials, the German words and similar, followed by ':' or '=', also after
                 a -- or -D flag, inside a longer value, as an XML element or a key/value attribute pair, or with
                 the value on the next line as a YAML block scalar, a heredoc or a JSON value) whose value has 16
                 or more characters, an entropy of at least 3.5 bits per character and is neither a placeholder
                 nor a reference; also a password in the userinfo of a URL, after curl -u, in a .pgpass line,
                 after the word password (.netrc), in a credential table, in an Authorization header, a password
                 hash of .htpasswd and a bare access key pair (a key id of 20 capitals and digits within two
                 lines of a secret of 40 characters); and a password in prose after a password word in
                 English, German or Russian (`prose_password_spans`: one token of 6 or more characters with a
                 digit, a symbol or mixed case, or a quoted text of 4 or more; no date, placeholder, reference
                 or word of the public lists)
    private-key  the armour line that opens a private key block (also the ssh.com form with four dashes and
                 spaces), a PuTTY key file, a JWK with its private part, an age secret key and the base64 of an
                 armour line
    token        a credential with a known prefix (GitHub, GitLab, Slack, Google, SendGrid, npm, PyPI, Hugging
                 Face, Stripe, Telegram, Discord, Twilio, a JWT, cloud access key ids)
    homepath     an absolute path into a home folder (the Linux, macOS and Windows spellings, the home of the
                 super user, a tilde with a user name, a tar listing line) or the same path written with dashes
                 (followed by a dash, a slash or the end of the path). One allowance: a script under evidence/
                 of a project (`evidence_script`) may name the home of the work user of the host (/home/<work
                 user>, its dash and tilde forms), where its lab runs read and write; every other home refuses
                 there too (tcp-bytg, 2026-11-21)
    blocklist    anything a line of the owner's local blocklist matches (BLOCKLIST_FILES, one regular expression
                 per line): names of other workspaces on the host, a naming scheme that must not spread. The list
                 lives outside the repository, so what it holds stays the owner's
    identifier   a 32 hex id (also after 0x), a UUID (also glued to a resource name with a dash) or a 5 or 6
                 digit number right after 'tenant', 'domain', 'project', 'account' or 'Mandant'. One file kind is
                 allowed the first two: RESOURCES.md of a project (a folder with SCOPE.md), in a table row whose
                 first cell is a handle (`ecs-3`); a project repository has no remote and the cleanup needs the id
    local-licence  a local rules file under a GPL or share-alike licence (its first line `# awb-local-rules:` or
                 the name de-words.txt, awb/dewords.py): refused inside and at the exit, never committed (D-W1)
    opaque       a file that is not text (a NUL byte in the first 8 KB, the magic of a PDF, a ZIP or a gzip
                 file, the suffix of a document, an archive, an image or a key store) or cannot be read; never
                 silently clean. A workbook (.xlsx) is read with awb/xlsxlite.py `gate_text` and checked like a
                 text; it is opaque only when it cannot be read safely (see `_scan_xlsx`)

Where the gate checks (B-087, the owner's word of 2026-11-25): at the EXIT only. A push of a public repository
(`--pushed`, the runner's push of main, `awb pr take`) keeps the classes name, secret, private-key, token, homepath
and blocklist and never reports an identifier (an id, an IP address, a host name, a hash, a tenant number is no
finding). A commit inside runs no content check: a project folder (also an ask project), a build clone and the
working copy of a public repository, whose commit is checked at its push (`--inside`; the hooks of the build clone
and of this repository pass it), and the deploy. What stays there is no content check: a co-author line that names
an assistant (the commit-msg hook takes it out of a message), an owner item without a date, a text over the size
limit (`INSIDE_KEPT`).

Every detector runs over the text as given and, when it differs, over its normalised form (awb.normalize:
escapes, entities, percent encoding, invisible characters, terminal colour sequences) with the hits mapped
back, and over what the base64 and hex blocks of the text decode to (such a finding is on the line of the
block), and over its skeleton (`_skeleton`: Cyrillic, Greek and fullwidth lookalikes made Latin or ASCII, one
for one). A file with a byte that is not UTF-8 is scanned as UTF-8 with that byte replaced and as Latin-1. A link
is scanned by its target text (what git commits), a special file is opaque and never opened for reading; a PDF
is scanned by its text and by its bytes outside the streams. A commit message is scanned the same way (`awb gate --message FILE`, the commit-msg hook) and so are
the author, the committer, the message and the ref names of every pushed commit. One exception: when the owner
pushes a repository he owns, an author or committer line that is exactly the name or the mail of the identity in
that repository's own git config passes, because that identity is his and he signs every commit with it; his
name may sit in the register to keep it out of customer material. The work user never gets the exception, nor
does a repository another user owns, so no session can make a name pass by setting it as its identity.

A finding is a file, a line and a class. Line 0 means the file as a whole (opaque), its path (the staged
path of a file is checked like its content; a path given on the command line is checked for names), a pushed
commit ("commit <id>": author, committer, message) or a pushed ref ("ref <name>": its name, for an annotated
tag also its tagger and message). Nothing here prints, logs or raises with the matched value: a printed path
has every registered form in it replaced by [name]. Without a register the gate exits 2 unless --no-register
asks for a run without the name class.

The name class takes the same path as `awb check`: the register when this user can read it, else the vault
daemon over the check socket (`check.RemoteCheck`). When neither answers or the vault is locked, the gate
exits 2 with "name check unavailable: ..." and reports nothing: it never calls a file clean whose names it
could not check.

Limits, kept on purpose: a submodule's content (its gitlink is left out, .gitmodules is scanned), Git LFS
content (the commit carries the pointer text only), a key body without any
armour line, an armour line in lower case or wrapped over two lines, a key id and its secret three or more
lines apart, a placeholder word inside a real value, an assignment nested more than 32 levels inside a value, a
JWT or a Discord token glued to a dash before it.

The patterns below are written so that this file does not match them itself (a character class or a split
string where a literal would match), so the gate can check its own source.
"""
from __future__ import annotations

import bisect
import contextlib
import hashlib
import json
import math
import os
import re
import shlex
import shutil
import stat
import subprocess
import sys
import tempfile
import time
import unicodedata
import zlib
from collections import Counter, deque
from dataclasses import dataclass
from pathlib import Path
from typing import Callable, Iterable, Iterator

from awb import check, codes, normalize, register, safefile
from awb.extract import text as extract_text
from awb.matcher import Matcher, Span
from awb.matcher import _MARKUP_RE as markup_re
from awb import pathcheck

CLASSES = ("name", "secret", "private-key", "token", "homepath", "blocklist", "identifier", "opaque", "attribution", "owner-date",
           "too-large", "local-licence")
LOCAL_LICENCE_MARK = b"# awb-local-rules:"
"""The first bytes of a local rules file under a GPL or share-alike licence (awb/dewords.py MARKER): never
committed, refused at every check, inside and at the exit (D-W1)."""
LOCAL_LICENCE_NAMES = frozenset(("de-words.txt",))


def _local_licensed(label: str, data: bytes) -> bool:
    return data.lstrip(b"\xef\xbb\xbf").startswith(LOCAL_LICENCE_MARK) or Path(label).name in LOCAL_LICENCE_NAMES
BINARY_PROBE = 8192
"""A NUL byte in this many first bytes makes a file opaque."""
_OPAQUE_MAGICS = (b"%PDF-", b"PK\x03\x04", b"\x1f\x8b")
"""The first bytes of a PDF, a ZIP (also docx, xlsx, pptx, jar) and a gzip file: opaque whatever follows."""
_OPAQUE_SUFFIXES = frozenset((
    ".pdf", ".docx", ".xlsx", ".pptx", ".odt", ".ods", ".odp", ".zip", ".jar", ".gz", ".tgz", ".bz2", ".xz",
    ".zst", ".7z", ".rar", ".png", ".jpg", ".jpeg", ".gif", ".webp", ".bmp", ".p12", ".pfx", ".jks", ".kdbx",
    ".sqlite", ".pyc",
))
"""Documents, archives, images and key stores are opaque by suffix, even when their bytes carry no NUL early."""


@dataclass(frozen=True)
class Finding:
    file: str
    line: int
    cls: str


class GateError(Exception):
    """The gate could not run (git failed). The message carries no content of any file."""


# --------------------------------------------------------------------------- detectors
# Each detector takes the decoded text of one file and returns the character offsets of its hits.

_MIN_SECRET_LENGTH = 16
_MIN_SECRET_ENTROPY = 3.5
_MIN_PASSWORD_LENGTH = 8
_MIN_PASSWORD_ENTROPY = 3.0
"""A password in a URL, after curl -u, in a .pgpass line or a credential table is often shorter than a key."""
_KEYED_SECRET_ENTROPY = 3.0
"""A value under a key that names a secret (db_password = ..., <secret>...</secret>) needs less entropy when it is
one run without a space that mixes small letters, capitals and digits: the key already says what it is. A random
value of 25 characters falls under 3.5 bits about once in 35 (FL2, 2026-10-30). Prose, a path, a reference to a
name and a base32 example carry a space or lack one of the three."""
_NAME_SHAPE_ENTROPY = 4.0
"""A value in the shape of a name (snake, env, dotted) is a reference below this entropy or without a digit."""

_ASSIGN_RE = re.compile(
    r"""(?<![A-Za-z0-9_.-])(?:--?D?)?(?P<key>[A-Za-z0-9_][A-Za-z0-9_.-]*)["']?[ \t]*(?::=|=>|=|:(?![/\\]))[ \t]*"""
    r"""(?:(?:&|!!?)[A-Za-z0-9_:.-]+[ \t]+)?"""
    r"""(?P<value>"[^"\n]*"|'[^'\n]*'|[^\s"'`,;&?{}]+|)"""
)
"""key = value, key: value, also --key=value and -Dkey=value; a YAML anchor or tag before the value is skipped;
an unquoted value stops at &, ?, { and } so that an inner assignment (url=...&password=v) is its own match;
an empty value at the end of the line means the value may be on the next line."""
_BLOCK_INDICATOR_RE = re.compile(r"[|>][+-]?[0-9]?|<<-?[A-Za-z_]*[A-Za-z0-9_]*")
"""A YAML block scalar indicator or a heredoc opener: the value is on the next line."""
_NEXT_LINES = 3
_SECRET_PARTS = ("ak", "sk", "pwd", "passwd", "pass", "pw", "auth")
_SECRET_WORDS = (
    "secret", "password", "passwd", "passphrase", "passwort", "kennwort", "geheimnis", "motdepasse", "token",
    "api_key", "apikey", "access_key", "accesskey", "client_key", "key_data", "private_key", "privatekey",
    "account_key", "master_key", "signing_key", "encryption_key", "credential",
)
_CAMEL_RE = re.compile(r"([a-z0-9])([A-Z])")
_PLACEHOLDER_RE = re.compile(
    r"(?i)x{4,}|\*{3,}|\.{3}|<[^>]*>|\{\{|\}\}|\$\{|\$\(|%\(|%[a-z_]+%|example|placeholder|change[_-]?me|"
    r"your[_-]?|redacted|dummy|sample|fixture|todo|fixme|replace[_-]?me|not[_-]?set"
)
_REFERENCE_PREFIX_RE = re.compile(
    r"(?i)^(?:arn|env|vault|ref|file|secretsmanager|ssm|kms|op|keyvault|azurekeyvault|gcpkms|awskms):"
)
_SIGIL_RE = re.compile(r"[$@!]\{?[A-Za-z_][A-Za-z0-9_]*\}?")
_DOTTED_RE = re.compile(r"[A-Za-z_][A-Za-z0-9_]*(?:\.[A-Za-z_][A-Za-z0-9_]*)+")
_ENV_NAME_RE = re.compile(r"[A-Z][A-Z0-9]*(?:_[A-Z0-9]+)+")
_SNAKE_RE = re.compile(r"[a-z][a-z0-9]*(?:_[a-z0-9]+)+")
_KEBAB_RE = re.compile(r"[a-z]+(?:-[a-z]+)+")
_NESTED_ASSIGN_RE = re.compile(r"[A-Za-z0-9_.-]+[ \t]*(?::[ \t]|=[^=\s])")
"""A line that is itself an assignment is not the value of the key on the line before it."""

# secrets written without a key, or with the key and value apart: (pattern, minimum length, minimum entropy)
_USERINFO_RE = re.compile(r"(?<![A-Za-z0-9])[A-Za-z][A-Za-z0-9+.-]{0,31}://[^/\s@:\"'`]*:(?P<value>[^/\s@\"'`]{8,})@")
_HEADER_RE = re.compile(
    r"""(?i)(?<![A-Za-z0-9_-])(?:proxy-)?authorization["']?[ \t]*[:=][ \t]*["']?"""
    r"""(?:(?:basic|bearer|token|digest|oauth|negotiate|ntlm|apikey|api-key)[ \t]+)?(?P<value>[^\s"'`,;]{8,})"""
)
_WORD_SPACE_RE = re.compile(
    r"""(?i)(?<![A-Za-z0-9_.-])(?:password|passwd|passwort|kennwort|passphrase|secret|token|identified[ \t]+by)"""
    r"""[ \t]+(?P<value>"[^"\n]*"|'[^'\n]*'|[^\s"'`,;=:]+)"""
)
_FLAG_SPACE_RE = re.compile(
    r"""(?<![A-Za-z0-9_-])(?:-p|--password|--passwd|--pass|--secret|--token|--api-key)[ \t]+"""
    r"""(?P<value>"[^"\n]*"|'[^'\n]*'|[^\s"'`,;]+)"""
)
_FLAG_GLUED_RE = re.compile(r"(?<![A-Za-z0-9_-])-p(?P<value>[A-Za-z0-9][^\s\"'`,;]{15,})")
_USER_PW_RE = re.compile(
    r"(?<![A-Za-z0-9_-])(?:-u|--user|--username|--creds)[ \t]+[^\s:@\"'`]+:(?P<value>[^\s@\"'`]{8,})"
)
_PGPASS_RE = re.compile(r"(?m)^[^:\s]+:(?:[0-9]+|\*):[^:\s]+:[^:\s]+:(?P<value>[^\s:]{8,})$")
_SECRET_SHAPES = (
    (_USERINFO_RE, _MIN_PASSWORD_LENGTH, _MIN_PASSWORD_ENTROPY),
    (_HEADER_RE, _MIN_SECRET_LENGTH, _MIN_SECRET_ENTROPY),
    (_WORD_SPACE_RE, _MIN_SECRET_LENGTH, _MIN_SECRET_ENTROPY),
    (_FLAG_SPACE_RE, _MIN_SECRET_LENGTH, _MIN_SECRET_ENTROPY),
    (_FLAG_GLUED_RE, _MIN_SECRET_LENGTH, _MIN_SECRET_ENTROPY),
    (_USER_PW_RE, _MIN_PASSWORD_LENGTH, _MIN_PASSWORD_ENTROPY),
    (_PGPASS_RE, _MIN_PASSWORD_LENGTH, _MIN_PASSWORD_ENTROPY),
)
_PROSE_WORD_RE = re.compile(
    r"(?i)(?<![\w-])(?:pass(?:wor[dt]|wd|phrase)|kennwort|pwd?|парол(?:ь|я|ем|и))(?![\w-])"
)
"""A password word of a sentence, in English, German and Russian (written in pieces so the gate's own source
carries no such word before a value)."""
_PROSE_CLAUSE_RE = re.compile(
    r"(?i)[ \t]+(?:for|of|to|für|zum|zur|von|для|от)[ \t]+(?:(?:the|a|an|der|die|das|den|dem|des)[ \t]+)?"
    r"[^\s:=\"'`]+"
)
"""An owner between the word and its value: "for the admin", "für den Server", "от админки"."""
_PROSE_SEP_RE = re.compile(
    r"(?i)(?:\*\*|__)?(?:[ \t]*[:=](?:\*\*|__)?[ \t]+|[ \t]+[-\u2013\u2014][ \t]+|[ \t]*[\u2013\u2014][ \t]*"
    r"|[ \t]+(?:is|was|lautet|ist|war)(?:[ \t]+(?:now|jetzt|still|noch))?(?:[ \t]*:[ \t]*|[ \t]+)|[ \t]+)"
    r"(?:\*\*|__)?[ \t]*(?P<value>\"[^\"\n]*\"|'[^'\n]*'|`[^`\n]*`|[^\s\"'`]+)"
)
"""What may stand between the word (or its owner) and the value, and the value: one token, or a quoted text."""
_PROSE_MIN_LENGTH = 6
_PROSE_MIN_QUOTED = 4
_PROSE_TRAIL = ".,;:)]}"
_PROSE_NOT_A_PASSWORD_RE = re.compile(
    r"\d{4}-\d{1,2}-\d{1,2}(?:[T ]\d{1,2}:\d{2}(?::\d{2})?)?|\d{1,2}[./]\d{1,2}[./]\d{2,4}|\d{1,2}:\d{2}(?::\d{2})?"
    r"|v?\d+(?:\.\d+)+|\[[^\]]*\]|-.*"
)
"""A date, a time, a version, a token of the wipe ([secret]) or a command line flag: no password."""
_PROSE_FORMAT_RE = re.compile(r"%[-+ 0#]*[0-9]*[sdrfx]|\{[0-9A-Za-z_]*\}")
"""A format field of code ("%s", "{0}", "{}"): the quoted text is a template, not a password."""
_PROSE_VARIABLE_RE = re.compile(r"[$%@][{(]?[A-Za-z_][A-Za-z0-9_]*[})]?")
"""A shell or template variable in quotes ("$owner", "${PW}")."""
_PROSE_EXPRESSION_RE = re.compile(r"[ \t]*(?:[+%*]|\.[A-Za-z_]|\[)")
"""After a quoted text: an operator, a method or an index of code."""
_PROSE_CODE_RE = re.compile(r"[\[\](){}|<>]")
"""Brackets, a pipe or an angle bracket in an unquoted token: code, a table or a placeholder, not a password."""
_PROSE_PS_CALL_RE = re.compile(r"(?:Read|Get|New|Set|ConvertTo|ConvertFrom|Import|Export|Invoke|Protect|Unprotect|"
                               r"Select|Join|Test|Start|Out|Format|Resolve|Split|Find|Copy|Add|Remove)-[A-Z][A-Za-z]+"
                               r"|\$(?:env:)?[A-Za-z_][A-Za-z0-9_]*")
"""A PowerShell cmdlet call (Read-Host, ConvertTo-SecureString) or a variable (an env variable): code, not a value."""
_PROSE_PLAIN: list = []


def _prose_plain_words() -> frozenset[str]:
    """The words of the public lists (rules/common-words.txt, rules/tech-terms.txt), case folded."""
    if not _PROSE_PLAIN:
        from awb import patterns, words

        _PROSE_PLAIN.append(frozenset(words.load_plain(patterns.RULES_DIR / "common-words.txt")
                                      | words.load_plain(patterns.RULES_DIR / "tech-terms.txt")))
    return _PROSE_PLAIN[0]


def _prose_value(raw: str, after: str) -> tuple[int, int] | None:
    """(start, end) of the password inside `raw`, the token after a password word, or None when it is none.
    `after` is the text that follows `raw` on its line."""
    if len(raw) >= 2 and raw[0] in "\"'`" and raw[-1] == raw[0]:
        v = raw[1:-1].strip()
        if len(v) < _PROSE_MIN_QUOTED or _PROSE_NOT_A_PASSWORD_RE.fullmatch(v) or _PROSE_FORMAT_RE.search(v) \
                or _PROSE_VARIABLE_RE.fullmatch(v) or _is_placeholder_or_reference(v, quoted=True):
            return None
        if _PROSE_EXPRESSION_RE.match(after):
            return None        # a piece of a string built by code ("Sup" + "..."), not a value
        return 1, len(raw) - 1
    if raw[0] in "\"'`":
        return None
    v = raw.rstrip(_PROSE_TRAIL)
    if len(v) < _PROSE_MIN_LENGTH or _PROSE_NOT_A_PASSWORD_RE.fullmatch(v) or _PROSE_CODE_RE.search(v):
        return None
    if _PROSE_PS_CALL_RE.fullmatch(v) and after[:1] in ("", " ", "\t", "\r", "\n"):
        return None            # a PowerShell call or variable, its arguments after it (tcp-renz)
    core = re.sub(r"^\W+|\W+$", "", v)          # "store>" is a word with a mark, not a password
    alnum = sum(c.isalnum() for c in core)
    if alnum < _PROSE_MIN_QUOTED or 2 * alnum < len(v):
        return None            # a table border or a row of marks
    symbol = any(c.isdigit() or not c.isalnum() for c in core)
    mixed = any(c.islower() for c in core) and any(c.isupper() for c in core[1:])
    if not (symbol or mixed):
        return None
    if _is_placeholder_or_reference(v) or core.casefold() in _prose_plain_words():
        return None
    return 0, len(v)


_SCRIPT_CALL_RE = re.compile(r"[A-Za-z_$][\w$]*(?:\.[A-Za-z_$][\w$]*)*\(\\?")
"""A call as the value of a key-like field, cut at the escaped quote of a JSON string: pm.environment.get(\\ of
const ak = pm.environment.get(\\"ak\\")."""
_SCRIPT_ROOTS = ("pm.", "postman.", "pm[", "process.env", "request.", "response.", "responseBody", "jsonData.",
                 "environment.", "globals.", "CryptoJS.", "JSON.", "insomnia.", "bru.", "req.", "res.")
"""The objects of an API test script (Postman, Insomnia, Bruno) a value reads from: never a literal."""
_PROSE_FIELD_RE = re.compile(r"""[ \t]*["']?(?:description|summary|notes?|comments?)["']?[ \t]*[:=][ \t]*""",
                             re.I)
"""A line that opens the value of a prose field (a Postman or OpenAPI description, a summary, a note)."""
_SECRET_SHAPE_RE = re.compile(r"(?=.*[A-Za-z])(?=.*[\d\W_])[^\s]{6,}")


def script_read(value: str) -> bool:
    """The value of a key-like field is a script that reads it: a call (pm.environment.get(...), a JSON string cut at
    its escaped quote) or a member of an API test script (pm.response.json().token, process.env.TOKEN). It holds
    no secret; the literal of a script (const sk = \\"...\\") is no read."""
    v = value.strip()
    return bool(_SCRIPT_CALL_RE.fullmatch(v) or v.startswith(_SCRIPT_ROOTS))


_LINES_OF: list = [None, None]
"""The last long text `_line_start` read and the starts of its lines."""
_LINES_FROM = 65536


def _line_start(text: str, pos: int) -> int:
    """text.rfind("\n", 0, pos) + 1; for a long text from its line starts, kept for the next call with the same text: a
    search back to the line start for every key of a long line (a minified JSON of 2 MB) cost the line once per key."""
    if len(text) < _LINES_FROM:
        return text.rfind("\n", 0, pos) + 1
    if _LINES_OF[0] is not text:
        _LINES_OF[0], _LINES_OF[1] = text, _line_starts(text)
    starts = _LINES_OF[1]
    return starts[bisect.bisect_right(starts, pos) - 1]


def prose_field(text: str, pos: int) -> bool:
    """`pos` stands in the value of a prose field on its line: a description (Postman, OpenAPI), a summary, a note or
    a comment."""
    start = _line_start(text, pos)
    m = _PROSE_FIELD_RE.match(text, start)
    return bool(m) and m.end() <= pos


def secret_shape(value: str) -> bool:
    """A literal that looks like a secret: six characters or more, letters with a digit or a symbol among them
    (Qx7v-Lm2T, Summer2026!), or twelve letters or more in mixed case. A word (OPNsense), an identifier of words
    (rdr_pass, cloud-init) and a placeholder have no secret shape."""
    v = value.strip().strip("\"'.,;:!?)(")
    if not v or _is_placeholder_or_reference(v, False):
        return False
    if re.fullmatch(r"[^\W\d_]+(?:[-_.][^\W\d_]+)*", v):
        # letters alone: a secret only when long and in mixed case (a random key of letters), never OPNsense
        return len(v) >= 12 and any(c.islower() for c in v) and any(c.isupper() for c in v[1:]) and "_" not in v \
            and "-" not in v and "." not in v
    return bool(_SECRET_SHAPE_RE.fullmatch(v))


def prose_password_spans(text: str) -> list[tuple[int, int]]:
    """(start, end) of every password given in prose after a password word: "the password for the admin is X",
    "Passwort lautet X", "Kennwort: X", a Russian "parol X", also in quotes or backticks. The value is one token
    of 6 or more characters with a digit or a symbol or in mixed case, or a quoted text of 4 or more; a date, a
    placeholder, a reference and a word of the public lists are none. Shared by the gate and the secret wipe of
    awb clean and the intake (awb/cleanlogs.py)."""
    out: list[tuple[int, int]] = []
    for m in _PROSE_WORD_RE.finditer(text):
        if text[m.start() - 1:m.start()] == "=":
            continue           # the word is the value of a flag (vault kv get -field=pw and a path), not prose
        starts = [m.end()]
        clause = _PROSE_CLAUSE_RE.match(text, m.end())
        if clause:
            starts.insert(0, clause.end())
        for pos in starts:
            sep = _PROSE_SEP_RE.match(text, pos)
            if sep is None:
                continue
            found = _prose_value(sep.group("value"), text[sep.end():sep.end() + 8])
            if found is not None and prose_field(text, m.start()) and not secret_shape(
                    sep.group("value")[found[0]:found[1]]):
                break      # a description is prose: a plain word after the password word stays (tcp-x7k2 2026-12-09)
            if found is not None:
                out.append((sep.start("value") + found[0], sep.start("value") + found[1]))
                break
    return out


_HASH_LINE_RE = re.compile(
    r"(?m)^[A-Za-z0-9._@-]+:(?P<value>\$(?:apr1|2[abxy]|1|5|6|y|7|argon2(?:id|i|d)|pbkdf2[a-z0-9-]*|sha1|md5)\$"
    r"[^\s]{10,}|\{(?:S?SHA(?:256|512)?|MD5|CRYPT|PLAIN)\}[^\s]{10,})"
)
"""user:hash lines of .htpasswd and shadow: a password hash is a secret whatever its entropy."""
_XML_ELEMENT_RE = re.compile(
    r"<(?P<key>[A-Za-z_][A-Za-z0-9_.:-]*)(?:[ \t][^<>\n]*)?>(?P<value>[^<>\n]+)</(?P=key)[ \t]*>"
)
_XML_PAIR_RE = re.compile(
    r"""(?i)(?<![A-Za-z0-9_-])(?:key|name)[ \t]*=[ \t]*(?P<q>["'])(?P<key>[^"'\n]+)(?P=q)[^<>\n]{0,500}?"""
    r"""(?<![A-Za-z0-9_-])value[ \t]*=[ \t]*(?P<q2>["'])(?P<value>[^"'\n]*)(?P=q2)"""
)
_TABLE_DELIMITERS = ("|", "\t", ";", ",")
_TABLE_RULE_RE = re.compile(r"[-: ]*")
_TABLE_WORD_RE = re.compile(r"[A-Za-z_][A-Za-z0-9_-]*")
_FUNCTION_WORDS = frozenset((
    "a", "an", "and", "are", "as", "at", "be", "but", "by", "for", "from", "in", "into", "is", "it", "its", "no",
    "not", "of", "on", "or", "so", "the", "then", "this", "that", "to", "with", "und", "oder", "der", "die", "das",
))

_PRIVATE_KEY_RE = re.compile(
    r"-{4,5} ?BEGIN (?:[A-Z0-9]+[ \t]+)*PRIVATE[ \t]+KEY(?: BLOCK)? ?-{4,5}"
    r"|PuTTY-User-Key-File-[0-9]"
    r"|(?m:^Private-Lines: [0-9]+)"
    r"|AGE-SECRET-KEY-1[A-Z0-9]{50,}"
    r"|LS0tLS1CRUdJTiB(?:SU0Eg|QUklW|FQyBQ|PUEVO|FTkNS|EU0Eg|QR1Ag|TU0gy)[A-Za-z0-9+/]{10,}"
)
"""The armour line, the PuTTY key file, an age secret key and the base64 of the armour lines of the private key
kinds (RSA, PKCS8, EC, OpenSSH, encrypted, DSA, PGP, SSH2), which differs from the base64 of a certificate."""
_JWK_D_RE = re.compile(r"\"d\"[ \t]*:[ \t]*\"[A-Za-z0-9_-]{16,}\"")
_JWK_KTY = '"kty"'

# prefix and body; the body must also hold a digit (a real key does, a long kebab-case word does not)
_TOKEN_PATTERNS = tuple(
    re.compile(r"(?<![A-Za-z0-9_])" + p)
    for p in (
        r"gh[oprsu]_([A-Za-z0-9]{20,})",
        r"github_pat_([A-Za-z0-9_]{20,})",
        r"sk-([A-Za-z0-9_-]{20,})",
        r"[sr]k_(?:live|test)_([A-Za-z0-9]{16,})",
        r"xox[abeprs]-([A-Za-z0-9-]{10,})",
        r"xapp-[0-9]-([A-Za-z0-9-]{10,})",
        r"hooks\.slack\.com/services/T[A-Za-z0-9]+/B[A-Za-z0-9]+/([A-Za-z0-9]{20,})",
        r"A(?:KIA|SIA)([A-Z0-9]{16,})",
        r"HPUA([A-Z0-9]{16,})",
        r"glpat-([A-Za-z0-9_-]{20,})",
        r"AIza([A-Za-z0-9_-]{30,})",
        r"ya29\.([A-Za-z0-9_-]{30,})",
        r"SG\.([A-Za-z0-9_-]{16,}\.[A-Za-z0-9_-]{16,})",
        r"npm_([A-Za-z0-9]{30,})",
        r"pypi-([A-Za-z0-9_-]{40,})",
        r"hf_([A-Za-z0-9]{30,})",
        r"[0-9]{8,10}:AA([A-Za-z0-9_-]{30,})",
        r"(?<!-)[MN][A-Za-z0-9_-]{23,}\.[A-Za-z0-9_-]{6}\.([A-Za-z0-9_-]{27,})",
        r"(?:AC|SK)([0-9a-f]{32})(?![A-Za-z0-9])",
        r"(?<!-)ey([J][A-Za-z0-9_-]{8,}\.[A-Za-z0-9_-]{10,}\.[A-Za-z0-9_-]{10,})",
    )
)

_GENERIC_USERS = frozenset(("user", "username", "you", "yourname", "name", "me", "someone", "example"))
_HOMEPATH_RE = re.compile(
    r"(?<![\w.-])(?:/export|/data)?(?:/|\\/){1,8}home(?:/|\\/){1,8}(?P<a>\w[\w.-]*)"
    r"|(?<![\w.-])/(?:mnt/[a-z]/[Uu]|(?:[A-Za-z]/)?U)sers/(?P<c>[A-Za-z_][\w.-]*)"
    r"|(?<![\w.-])[A-Za-z]:(?:\\+[Uu]sers\\+|/+users/+)(?P<d>[A-Za-z_][\w.-]*)"
    r"|\\home\\(?P<e>[A-Za-z_][\w.-]*)"
    r"|(?<![\w.-])/r[o]ot(?=/)"
    r"|(?<![\w.-])~(?P<f>[A-Za-z_][\w.-]*)(?=/)"
    r"|(?m:^home/(?P<g>\w[\w.-]*)(?=/|$))"
    r"|(?<![A-Za-z0-9])-home-(?P<b>[A-Za-z0-9_][A-Za-z0-9_]*)(?=[-/.]|[^\w.-]|$)"
)

BLOCKLIST_FILES = (Path("/etc/awb/blocklist.txt"), Path("~/.config/awb/blocklist.txt"))
"""The owner's local blocklists: one regular expression per line, a line starting with # is a comment. The host
file is root owned; the one in the home folder serves the owner before the seal. AWB_BLOCKLIST names more files,
separated by a colon (tests). The work user of a sealed host reads the host file only; the build user reads none
(the host file is 640 root:awb, closed to it, and the runner's gate checks it)."""
_BLOCKLIST_CACHE: dict = {}
_BLOCKLIST_FULL: dict = {}
_SELFTEST_FILES: list[Path] = []
"""The self-test's own blocklist while it runs, set in the process and never through the environment, so that the
self-test proves the blocklist check on a sealed host too, where the work user ignores AWB_BLOCKLIST."""


def blocklist_files() -> list[Path]:
    from awb import config

    if config.is_work_user():
        return [BLOCKLIST_FILES[0], *_SELFTEST_FILES]
    if config.is_build_user():
        # the host blocklist is closed to the build user (640 root:awb); the runner's gate over main.git, run by the
        # owner with the register, checks it on every commit of a task (presentations/self-build, check 6)
        return [*_SELFTEST_FILES]
    extra =[Path(x) for x in os.environ.get("AWB_BLOCKLIST", "").split(":") if x]
    return [BLOCKLIST_FILES[0], BLOCKLIST_FILES[1].expanduser(), *extra, *_SELFTEST_FILES]


def blocklist_re() -> "re.Pattern[str] | None":
    """One pattern of every line of the blocklists, None when there is none. A line that does not compile is a
    GateError that names the file and the line number, never the line."""
    key = _blocklist_key()
    if key in _BLOCKLIST_CACHE:
        return _BLOCKLIST_CACHE[key]
    return _blocklist_compiled(key)[0]


def _blocklist_compiled(key: tuple) -> tuple:
    """(the pattern as the gate reads it, the same pattern without regard to case, the Matcher of the plain forms or
    None, their folded letters and digits) of the blocklist files `key`, cached by their names, times and sizes."""
    if key in _BLOCKLIST_FULL:
        return _BLOCKLIST_FULL[key]
    parts: list[str] = []
    for name, _, _ in key:
        try:
            lines = Path(name).read_text(encoding="utf-8").splitlines()
        except (OSError, UnicodeDecodeError):
            raise GateError("the blocklist %s cannot be read" % name) from None
        for n, line in enumerate(lines, 1):
            line = line.strip()
            if not line or line.startswith("#"):
                continue
            try:
                re.compile(line)
            except re.error:
                raise GateError("line %d of the blocklist %s is not a regular expression" % (n, name)) from None
            parts.append(line)
    rx = re.compile("|".join("(?:%s)" % x for x in parts)) if parts else None
    try:
        folded = re.compile("|".join("(?:%s)" % x for x in parts), re.IGNORECASE) if parts else None
    except re.error:
        folded = rx
    forms = sorted({f for x in parts for f in blocklist_line_forms(x)})
    skeletons = frozenset(s for s in ("".join(c for c in unicodedata.normalize("NFKD", f).casefold()
                                              if c.isalnum()) for f in forms) if s)
    found = (rx, folded, Matcher([(f, "blocklist") for f in forms]) if forms else None, skeletons)
    _BLOCKLIST_CACHE.clear()
    _BLOCKLIST_CACHE[key] = rx
    _BLOCKLIST_FULL.clear()
    _BLOCKLIST_FULL[key] = found
    return found


def _blocklist_key() -> tuple:
    key = []
    for f in blocklist_files():
        try:
            st = f.stat()
            key.append((str(f), st.st_mtime_ns, st.st_size))
        except OSError:
            continue
    return tuple(key)


_BOUND_HEAD_RE = re.compile(r"^(?:\\b|\^|\(\?<[!=](?:\[[^\]]*\]|\\.|[^()\[\]\\])*\))+")
_BOUND_TAIL_RE = re.compile(r"(?:\\b|\$|\(\?[!=](?:\[[^\]]*\]|\\.|[^()\[\]\\])*\))+$")
_SEP_CLASS_RE = re.compile(r"\[(?:\\?[-_ .]|\\s)+\][+*?]?|\\s[+*?]?|\\[-_ .]|[ ]+")
_LITERAL_RE = re.compile(r"[^\W_](?:[^\W_]| )*")


def blocklist_line_forms(line: str) -> list[str]:
    """The names a blocklist line spells out as plain text, for the import wipe and its final check: the line without
    the boundaries it draws around them (a lookbehind, a lookahead, \\b, ^, $), without a group of its own around them
    ((?:...), (?i:...)) and split at a bar of its top level; a separator in it (a space, \\s, an escaped or bracketed
    hyphen, underscore or dot) is a space. A line or a branch with any other mark of a pattern (a class of letters, a
    repeat, a nested group) names no plain form and gives nothing: its pattern alone finds it. A form needs four
    letters or digits. The forms carry no value anywhere but into the Matcher of the import."""
    def strip(x: str) -> str:
        for _ in range(4):
            before = x
            x = _BOUND_HEAD_RE.sub("", x)
            x = _BOUND_TAIL_RE.sub("", x)
            m = re.fullmatch(r"\(\?(?:i?:|:)(.*)\)", x)
            if m and _balanced(m.group(1)):
                x = m.group(1)
            if x == before:
                break
        return x

    out = []
    body = strip(line.strip())
    for branch in _top_branches(body):
        plain = _SEP_CLASS_RE.sub(" ", strip(branch)).strip()
        if _LITERAL_RE.fullmatch(plain) and sum(c.isalnum() for c in plain) >= 4:
            out.append(re.sub(r" +", " ", plain))
    return out


def _balanced(x: str) -> bool:
    depth = 0
    esc = False
    cls = False
    for c in x:
        if esc:
            esc = False
        elif c == "\\":
            esc = True
        elif cls:
            cls = c != "]"
        elif c == "[":
            cls = True
        elif c == "(":
            depth += 1
        elif c == ")":
            depth -= 1
            if depth < 0:
                return False
    return depth == 0


def _top_branches(x: str) -> list[str]:
    """`x` split at the bars outside a group and a class."""
    out, cur, depth, esc, cls = [], [], 0, False, False
    for c in x:
        if esc:
            esc = False
        elif c == "\\":
            esc = True
        elif cls:
            cls = c != "]"
        elif c == "[":
            cls = True
        elif c == "(":
            depth += 1
        elif c == ")":
            depth -= 1
        elif c == "|" and depth == 0:
            out.append("".join(cur))
            cur = []
            continue
        cur.append(c)
    out.append("".join(cur))
    return out


def blocklist_spans(text: str) -> list[tuple[int, int]]:
    """Every blocklist word of `text` as an import reads it, without overlaps and sorted: the lines in any case, and
    the plain forms of the lines (`blocklist_line_forms`) the way a registered form is found, so in capitals, glued
    to a product word or a digit (NAMECloud, NAME2), spread out (N A M E) and across a line break (dev ask of
    2026-11-29: a name the blocklist held stayed in the headings of five copies)."""
    _, folded, matcher, _ = _blocklist_compiled(_blocklist_key())
    spans = []
    if folded is not None:
        spans += [m.span() for m in folded.finditer(text) if m.end() > m.start()]
    if matcher is not None:
        spans += [(s.start, s.end) for s in matcher.find(text)]
    out: list[tuple[int, int]] = []
    for a, b in sorted(spans, key=lambda s: (s[0], -s[1])):
        if out and a < out[-1][1]:
            if b > out[-1][1]:
                out[-1] = (out[-1][0], b)
            continue
        out.append((a, b))
    return out


def blocklist_form_spans(text: str) -> list[tuple[int, int]]:
    """Every plain blocklist form of `text` (`blocklist_line_forms`), found the way a registered form is found (in any
    case, glued, spread out): the blocklist class of the final check of the trusted fast path of an import. A line
    that is a pattern is wiped by `wipe_gate_classes` and refused by the gate; it names no word to look for here."""
    matcher = _blocklist_compiled(_blocklist_key())[2]
    return [(s.start, s.end) for s in matcher.find(text)] if matcher is not None else []


def blocklist_forms() -> list[str]:
    """The plain forms of every blocklist line (`blocklist_line_forms`), sorted: what the trusted fast path of an
    import wipes with the registered forms in one search (awb/intake/fastpath.py). Never written anywhere."""
    _blocklist_compiled(_blocklist_key())       # a line that does not compile is the GateError of the gate
    forms: set[str] = set()
    for name, _, _ in _blocklist_key():
        try:
            lines = Path(name).read_text(encoding="utf-8").splitlines()
        except (OSError, UnicodeDecodeError):
            raise GateError("the blocklist %s cannot be read" % name) from None
        for line in lines:
            line = line.strip()
            if line and not line.startswith("#"):
                forms.update(blocklist_line_forms(line))
    return sorted(forms)


def blocklist_skeletons() -> frozenset[str]:
    """The letters and digits of every plain blocklist form, folded: what the heading check of an import compares."""
    return _blocklist_compiled(_blocklist_key())[3]


_HEX32_RE = re.compile(r"(?<![0-9A-Za-z])(?:0[xX])?([0-9a-fA-F]{32})(?![0-9A-Za-z])")
_UUID_RE = re.compile(
    r"(?<![0-9A-Za-z])[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}(?![0-9A-Za-z])"
)
_HEX_GROUP_RE = re.compile(r"[0-9a-fA-F]+")
_TENANT_RE = re.compile(
    r"(?i)(?<![A-Za-z0-9])(?:tenants?|domain|project|account|mandant)(?:[ _-]?(?:id|no|nr|number))?"
    r"[ \t:=#\"'./-]{0,12}(?P<n>[0-9]{5,6})(?![0-9])(?![.,][0-9])"
)


def _entropy(s: str) -> float:
    """Shannon entropy in bits per character."""
    if not s:
        return 0.0
    n = len(s)
    return -sum(c / n * math.log2(c / n) for c in Counter(s).values())


def _key_is_secret(key: str) -> bool:
    parts = [p for p in re.split(r"[_.:\s-]+", _CAMEL_RE.sub(r"\1_\2", key).lower()) if p]
    if any(p in _SECRET_PARTS for p in parts):
        return True
    joined = "_".join(parts)
    glued = "".join(parts)
    return any(w in joined or w.replace("_", "") in glued for w in _SECRET_WORDS)


def _is_name_shape(v: str) -> bool:
    """A snake, env, dotted or kebab name that is a reference to a setting, not a value: low entropy or no digit."""
    if not any(rx.fullmatch(v) for rx in (_DOTTED_RE, _ENV_NAME_RE, _SNAKE_RE, _KEBAB_RE)):
        return False
    return _entropy(v) < _NAME_SHAPE_ENTROPY or not any(c.isdigit() for c in v)


_HCL_REFERENCE_RE = re.compile(r"(?:var|local|data|module|each|self|path|terraform|count)\.[A-Za-z_][\w.-]*(?:\[|$)")
"""A Terraform reference (var.x, local.x, data.vault_secret.db.data["pw"] cut at its quote): code, never a value
(dev ask 2026-12-10-tcp-bqxi-24)."""
_CALL_START_RE = re.compile(r"[a-z_][a-z0-9_]*(?:\.[a-z_][a-z0-9_]*)*\([A-Za-z_$\"')]")
"""A call as the value, cut at its comma or its quote: lookup(var.passwords, base64decode(var.x)."""
_KEY_ALONE_RE = re.compile(r"[A-Za-z_][\w.-]*:")
"""A key name alone, read as the value of the key on the line before it (secret:\\n  create: true)."""


def reference_value(value: str) -> bool:
    """`value` after a key word names where a secret comes from and holds none (dev ask 2026-12-10-tcp-bqxi-24): a
    template or a shell expansion (${...}, {{ .Values.x }}, $(cmd)), also cut at a quote inside it, a call
    (lookup(...)), a Terraform reference (var.x, local.x, data.x.y["k"]) or a key name alone. A literal stays a
    value. Shared by the gate and the secret wipe (awb/cleanlogs.py)."""
    v = value.strip()
    return bool(v.startswith(("${", "{{", "$(")) or _CALL_START_RE.match(v) or _HCL_REFERENCE_RE.match(v)
                or _KEY_ALONE_RE.fullmatch(v))


def _is_placeholder_or_reference(v: str, quoted: bool = False) -> bool:
    if _PLACEHOLDER_RE.search(v) or _REFERENCE_PREFIX_RE.match(v) or "://" in v:
        return True
    if not quoted and _HCL_REFERENCE_RE.match(v):
        return True
    if not quoted and (v[0] in "&*%/~.<{[(\\" or "(" in v or ")" in v):
        return True
    if v[0] in "$@!":
        m = _SIGIL_RE.match(v)
        if m is None:
            return not quoted
        if m.end() < len(v):
            return True         # a variable with a path or more text after it
        v = v[1:]               # a bare $NAME: judged by its shape
    return _is_name_shape(v)


def _secret_value(v: str, quoted: bool = False, min_len: int = _MIN_SECRET_LENGTH,
                  min_ent: float = _MIN_SECRET_ENTROPY) -> bool:
    v = v.strip()
    if len(v) < min_len or _entropy(v) < min_ent:
        return False
    if _is_placeholder_or_reference(v, quoted):
        return False
    return not (_detect_token(v) or _PRIVATE_KEY_RE.search(v))   # reported by the more specific class


def _keyed_secret_value(v: str, quoted: bool = False) -> bool:
    """A value under a key that names a secret: a secret by the plain rule or, below its entropy, a run without a
    space that mixes small letters, capitals and digits (see _KEYED_SECRET_ENTROPY)."""
    if _secret_value(v, quoted):
        return True
    w = v.strip()
    return (not re.search(r"\s", w) and any(c.isdigit() for c in w) and any(c.islower() for c in w)
            and any(c.isupper() for c in w)
            and _secret_value(w, quoted, min_ent=_KEYED_SECRET_ENTROPY))


def _unquote(raw: str) -> tuple[str, bool]:
    if len(raw) >= 2 and raw[0] in "\"'" and raw[-1] == raw[0]:
        return raw[1:-1], True
    return raw, False


def _next_line_value(text: str, end: int, heredoc: bool, key_column: int) -> tuple[str, int, bool] | None:
    """The value on the line after a block indicator, a heredoc opener or an empty value: the first non-blank of
    the next lines as (value, offset, quoted), without quotes and a trailing comma. None when that line is not
    one token, is an assignment or a list item of its own or, unless a heredoc, is not indented past the key."""
    pos = text.find("\n", end)
    if pos < 0:
        return None
    pos += 1
    for _ in range(_NEXT_LINES):
        nl = text.find("\n", pos)
        line = text[pos:] if nl < 0 else text[pos:nl]
        stripped = line.strip()
        if stripped:
            if not heredoc and len(line) - len(line.lstrip(" \t")) <= key_column:
                return None
            if stripped.startswith(("- ", "#")) or _NESTED_ASSIGN_RE.match(stripped):
                return None
            value = stripped.rstrip(",").rstrip()
            value, quoted = _unquote(value)
            if not value or re.search(r"\s", value):
                return None
            return value, pos + line.find(value), quoted
        if nl < 0:
            return None
        pos = nl + 1
    return None


_NESTED_DEPTH = 32
"""How deep an assignment inside a value is looked for (url=...&password=v is one level). Without a bound a run
like a=a=a=... of n characters cost n squared steps (review 2026-11-15)."""


def _assignments(text: str) -> Iterator[tuple[str, str, int, bool]]:
    """(key, value, offset of the value, quoted) of every assignment in `text`, also inside a longer value
    (url=...&password=v, Cookie: token=v) and with the value on the line after the key."""
    todo = [(text, 0, 0)]
    while todo:
        chunk, base, depth = todo.pop()
        for m in _ASSIGN_RE.finditer(chunk):
            value, quoted = _unquote(m.group("value"))
            start = m.start("value") + (1 if quoted else 0)
            if not quoted and (value == "" or _BLOCK_INDICATOR_RE.fullmatch(value)):
                line_start = _line_start(chunk, m.start())
                found = _next_line_value(chunk, m.end(), value.startswith("<<"), m.start() - line_start)
                if found is None:
                    continue
                value, start, quoted = found
            yield m.group("key"), value, base + start, quoted
            if ("=" in value or ":" in value) and depth < _NESTED_DEPTH:
                todo.append((value, base + start, depth + 1))


def _cells(line: str, delimiter: str) -> list[str]:
    return [c.strip() for c in line.split(delimiter)]


def _table_header(line: str) -> tuple[str, int, int] | None:
    """(delimiter, column, cell count) when `line` is the header row of a table with a credential column."""
    for delimiter in _TABLE_DELIMITERS:
        if delimiter not in line:
            continue
        cells = _cells(line, delimiter)
        if len(cells) < 2:
            return None
        labels = [c.strip("\"'") for c in cells]
        for words in (label.split() for label in labels):
            if len(words) > 3 or any(not _TABLE_WORD_RE.fullmatch(w) or w.lower() in _FUNCTION_WORDS for w in words):
                return None
        for i, label in enumerate(labels):
            if label and _key_is_secret("_".join(label.split())):
                return delimiter, i, len(cells)
        return None
    return None


def _detect_table_secrets(text: str) -> list[int]:
    """Values under the credential column of a markdown, CSV, TSV or semicolon table."""
    out: list[int] = []
    header: tuple[str, int, int] | None = None
    pos = 0
    for line in text.split("\n"):
        if header is not None:
            delimiter, column, count = header
            parts = line.split(delimiter)
            if len(parts) != count:
                header = None
            else:
                cell = parts[column].strip()
                value, quoted = _unquote(cell)
                if value and not _TABLE_RULE_RE.fullmatch(value) and not re.search(r"\s", value) \
                        and _secret_value(value, quoted, _MIN_PASSWORD_LENGTH, _MIN_PASSWORD_ENTROPY):
                    out.append(pos + line.find(value))
        if header is None:
            header = _table_header(line)
        pos += len(line) + 1
    return out


def _detect_xml_secrets(text: str) -> list[int]:
    out: list[int] = []
    for m in _XML_ELEMENT_RE.finditer(text):
        if _key_is_secret(m.group("key")) and _keyed_secret_value(m.group("value"), True):
            out.append(m.start("value"))
    for m in _XML_PAIR_RE.finditer(text):
        if _key_is_secret(m.group("key")) and _keyed_secret_value(m.group("value"), True):
            out.append(m.start("value"))
    return out


CONSOLE_TOKEN_RE = re.compile(
    r"(?i)/vnc(?:_auto|_lite)?\.html\?(?:[^\s\"'`<>#&]*&)*token=(?P<value>[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-"
    r"[0-9a-f]{4}-[0-9a-f]{12})(?![0-9a-z-])")
"""The token of an ECS VNC console link (os-getVNCConsole, .../novnc/vnc_auto.html?token=UUID): his decision of
2026-11-18, a console link he asked for reaches him whole, so neither the gate nor the lab shortener touches it."""


def console_token_spans(text: str) -> list[tuple[int, int]]:
    return [m.span("value") for m in CONSOLE_TOKEN_RE.finditer(text)]


def _detect_secret(text: str, find: Callable[[str], list[int]] | None = None) -> list[int]:
    spans = console_token_spans(text) if "vnc" in text.lower() else []
    hits = (find or _detect_secret_all)(text)
    return [h for h in hits if not any(a <= h < b for a, b in spans)] if spans else hits


def _detect_secret_all(text: str) -> list[int]:
    return sorted({*_detect_secret_near(text), *_detect_table_secrets(text)})


def _detect_secret_near(text: str) -> list[int]:
    """Every secret but the ones of a table: each rule reads its own line and at most _NEXT_LINES lines beside it."""
    out: set[int] = set()
    for key, value, start, quoted in _assignments(text):
        if not quoted and _PROSE_PS_CALL_RE.fullmatch(value):
            continue           # a PowerShell call or variable as the value (tcp-renz)
        if not quoted and script_read(value):
            continue           # const ak = pm.environment.get(\"ak\"): a script reads the key (tcp-x7k2)
        if prose_field(text, start) and not secret_shape(value):
            continue           # a description or a note is prose: a literal of secret shape only
        if _key_is_secret(key) and _keyed_secret_value(value, quoted):
            out.add(start)
    for rx, min_len, min_ent in _SECRET_SHAPES:
        for m in rx.finditer(text):
            value, quoted = _unquote(m.group("value"))
            if _secret_value(value, quoted, min_len, min_ent):
                out.add(m.start("value") + (1 if quoted else 0))
    out.update(m.start("value") for m in _HASH_LINE_RE.finditer(text))
    out.update(start for start, _ in prose_password_spans(text))
    out.update(_detect_xml_secrets(text))
    out.update(_detect_keypair(text))
    return sorted(out)


_AK_RE = re.compile(r"(?<![A-Za-z0-9])(?=[A-Z0-9]{0,19}[0-9])(?=[A-Z0-9]{0,19}[A-Z])[A-Z0-9]{20}(?![A-Za-z0-9])")
_SK_RE = re.compile(
    r"(?<![A-Za-z0-9/+=])(?=[A-Za-z0-9/+]{0,39}[a-z])(?=[A-Za-z0-9/+]{0,39}[A-Z])(?=[A-Za-z0-9/+]{0,39}[0-9])"
    r"[A-Za-z0-9/+]{40}(?![A-Za-z0-9/+=])"
)
_MIN_SK_ENTROPY = 4.0
_KEYPAIR_LINES = 2
"""The secret of a bare key pair may be this many lines before or after the key id (a blank line or a nested
YAML level between them)."""


def _detect_keypair(text: str) -> list[int]:
    """An access key pair written without a variable name: a key id of 20 capitals and digits with, within two
    lines before or after it, a secret of 40 letters, digits, slashes and plus signs in both cases. A git commit
    id is lower-case hex and never matches."""
    out: list[int] = []
    ids = list(_AK_RE.finditer(text))
    if not ids:
        return out
    # every secret once (a window per key id cost a long line once per id: n squared, review 2026-11-15); the
    # window ends at line starts, where the bounds of _SK_RE hold as they did on the window alone
    secrets = [(s.start(), s.end()) for s in _SK_RE.finditer(text) if _entropy(s.group(0)) >= _MIN_SK_ENTROPY]
    begins = [a for a, _ in secrets]
    starts = _line_starts(text)
    for m in ids:
        line = bisect.bisect_right(starts, m.start()) - 1
        lo = starts[max(0, line - _KEYPAIR_LINES)]
        hi_line = line + _KEYPAIR_LINES + 1
        hi = starts[hi_line] if hi_line < len(starts) else len(text)
        i = bisect.bisect_left(begins, lo)
        if i < len(secrets) and secrets[i][1] <= hi:
            out.append(secrets[i][0])
    return out


def _detect_private_key(text: str) -> list[int]:
    out = [m.start() for m in _PRIVATE_KEY_RE.finditer(text)]
    if _JWK_KTY in text:
        out.extend(m.start() for m in _JWK_D_RE.finditer(text))
    return sorted(out)


def _detect_token(text: str) -> list[int]:
    return sorted(
        m.start() for rx in _TOKEN_PATTERNS for m in rx.finditer(text) if any(c.isdigit() for c in m.group(1))
    )


_LINUX_HOME_GROUPS = ("a", "b", "f", "g")
"""The groups of _HOMEPATH_RE that name a Linux home: the home folder, its dash form, a tilde with a user and a home
folder at a line start."""


def _detect_homepath(text: str, allow: frozenset = frozenset()) -> list[int]:
    """Offsets of every home path; a Linux home of a user in `allow` passes (`evidence_script`)."""
    out: list[int] = []
    for m in _HOMEPATH_RE.finditer(text):
        user = next((g for g in m.groups() if g), "")
        if user.lower() in _GENERIC_USERS:
            continue
        if allow and user in allow and m.lastgroup in _LINUX_HOME_GROUPS:
            continue
        out.append(m.start())
    return out


EVIDENCE_SCRIPT_SUFFIXES = frozenset((".py", ".sh", ".bash", ".zsh", ".ps1", ".js", ".mjs", ".ts"))


def evidence_script(path: Path | str | None) -> bool:
    """True for a script (EVIDENCE_SCRIPT_SUFFIXES) under evidence/ of a project folder (one with SCOPE.md). Such a
    script runs as the work user and names its home (`/home/<work user>/tcp-xxxx/evidence/...`), so it may carry
    that home; the sessions masked it by hand before (tcp-bytg, 2026-11-21). A lab log is checked for secrets only
    (OWN_OUTPUT); every other file keeps the whole homepath class."""
    if path is None:
        return False
    p = Path(path).absolute()
    if p.suffix.lower() not in EVIDENCE_SCRIPT_SUFFIXES:
        return False
    for parent in p.parents:
        if parent.name == "evidence":
            return (parent.parent / "SCOPE.md").is_file()
    return False


def _allowed_homes(path: Path | str | None) -> frozenset:
    """The users whose Linux home a file at `path` may name: the work user for an evidence script, else none."""
    if not evidence_script(path):
        return frozenset()
    from awb import config

    user = config.work_user()
    return frozenset({user}) if user else frozenset()


def _detect_blocklist(text: str) -> list[int]:
    rx = blocklist_re()
    return [] if rx is None else [m.start() for m in rx.finditer(text) if m.end() > m.start()]


HOME_TOKEN = "~"
"""What a lab log writer puts in place of the home folder part of a path (Q-0010): /home/<user>/x becomes ~/x and
C:\\Users\\<user>\\x becomes ~\\x."""


def mask_homepaths(text: str) -> str:
    """`text` with the home folder part of every path the homepath class finds (the Linux, macOS and Windows
    spellings, /root, ~user, the -home-user folder names) replaced by HOME_TOKEN, so that a lab log carries none
    when it is written (awb/lablog.py). The generic user names the class lets pass stay. A text without one comes
    back as it is."""
    for _ in range(4):
        spans = [m.span() for m in _HOMEPATH_RE.finditer(text)
                 if next((g for g in m.groups() if g), "").lower() not in _GENERIC_USERS]
        if not spans:
            break
        for start, end in reversed(spans):
            text = text[:start] + HOME_TOKEN + text[end:]
    return text


PATH_TOKEN = "[path]"
WITHHELD_TOKEN = "[withheld]"


def wipe_gate_classes(text: str) -> tuple[str, Counter]:
    """`text` with what the commit gate refuses and an import would leave in replaced: a home path by `[path]`, a
    word of the blocklists by `[withheld]`. The counts per class (home path, blocklist), never a value. A text with
    neither comes back as it is."""
    counts: Counter = Counter()
    spans = []
    for m in _HOMEPATH_RE.finditer(text):
        if next((g for g in m.groups() if g), "").lower() not in _GENERIC_USERS:
            spans.append((m.start(), m.end()))
    for start, end in reversed(spans):
        text = text[:start] + PATH_TOKEN + text[end:]
        counts["homepath"] += 1
    for start, end in reversed(blocklist_spans(text)):
        text = text[:start] + WITHHELD_TOKEN + text[end:]
        counts["blocklist"] += 1
    return text, counts


def classes_left(text: str) -> list[str]:
    """The classes the gate finds in `text` without the register, sorted, the class of a project folder left out."""
    return sorted({f.cls for f in _scan_text("copy", text, None) if f.cls not in PROJECT_FREE})


def _uuid_bounded(text: str, m: re.Match) -> bool:
    """A dash next to the UUID must not continue a hex group (a longer dashed hex id is not a UUID)."""
    before = text[max(0, m.start() - 40):m.start()]
    if before.endswith("-"):
        g = re.search(r"[0-9A-Za-z]+-$", before)
        if g and _HEX_GROUP_RE.fullmatch(g.group(0)[:-1]):
            return False
    if text.startswith("-", m.end()):
        g = re.compile(r"[0-9A-Za-z]+").match(text, m.end() + 1)
        if g and _HEX_GROUP_RE.fullmatch(g.group(0)):
            return False
    return True


RESOURCES_FILE = "RESOURCES.md"
_HANDLE_ROW_RE = re.compile(r"(?m)^[ \t]*\|[ \t]*[a-z]{2,5}-[1-9][0-9]{0,5}[ \t]*\|[^\n]*")
"""A table row whose first cell is a handle (awb.tcp.sweep), as RESOURCES.md lists a resource."""


def resources_file(path: Path | str | None) -> bool:
    """True for RESOURCES.md in a project folder (one with SCOPE.md): its handle rows may carry full ids."""
    if path is None:
        return False
    path = Path(path)
    return path.name == RESOURCES_FILE and (path.parent / "SCOPE.md").is_file()


def _detect_identifier(text: str, path: Path | str | None = None) -> list[int]:
    """Offsets of every id. In RESOURCES.md of a project a 32 hex id or a UUID on a handle row passes."""
    rows = [(m.start(), m.end()) for m in _HANDLE_ROW_RE.finditer(text)] if resources_file(path) else []

    def kept(off: int) -> bool:
        return not any(a <= off < b for a, b in rows)
    out = [m.start() for m in _HEX32_RE.finditer(text) if len(set(m.group(1).lower())) > 1 and kept(m.start())]
    out.extend(m.start() for m in _UUID_RE.finditer(text)
               if len(set(m.group(0).replace("-", ""))) > 1 and _uuid_bounded(text, m) and kept(m.start()))
    out.extend(m.start("n") for m in _TENANT_RE.finditer(text))
    return out


DETECTORS: dict[str, Callable[[str], list[int]]] = {
    "secret": _detect_secret,
    "private-key": _detect_private_key,
    "token": _detect_token,
    "homepath": _detect_homepath,
    "blocklist": _detect_blocklist,
    "identifier": _detect_identifier,
}
"""Pattern detectors by class. The name class needs the register and is handled by `_detect_names`."""


_norm_cache: list = [None, None]


def _normalized(text: str) -> normalize.Normalized:
    """The normalised form of `text`, kept for the next call with the same text (one file, several passes)."""
    if _norm_cache[0] is not text and _norm_cache[0] != text:
        _norm_cache[0] = text
        _norm_cache[1] = normalize.normalize(text)
    return _norm_cache[1]


def _name_spans(text: str, n: normalize.Normalized, matcher) -> list[Span]:
    """Name spans in the normalised text `n` of `text`: from a Matcher here or from a check.RemoteCheck (which
    normalises `text` itself and answers positions in the same normalised text)."""
    if isinstance(matcher, Matcher):
        return matcher.find(n.text)
    return matcher.name_spans(text)


def _detect_names(text: str, matcher) -> list[int]:
    """Offsets in `text` of every registered form, found in the normalised text and mapped back. A form that lies
    wholly inside a fact id or a file id of the Workbench (codes.OWN_ID_RE: KB-Q7M4, F-Q7M4.1) is no name: four
    random characters of an id spelled a registered acronym (Q-0010). A form that reaches out of the id still is."""
    if isinstance(matcher, PieceMemo):
        found = matcher.original(text)
    else:
        n = _normalized(text)
        found = [normalize.original_span(n, s.start, s.end) for s in _name_spans(text, n, matcher)]
    if found and ("KB-" in text or "F-" in text):
        own = [m.span() for m in codes.OWN_ID_RE.finditer(text)]
        found = [f for f in found if not any(a <= f[0] and f[1] <= b for a, b in own)]
    return [start for start, _ in found]


NAME_PIECE = 12 * 1024
"""Characters from which a text is cut for the name check of a push."""
NAME_OVERLAP = 4096
"""Characters a piece reads past its own end. Only what counts for a name counts: blanks, table borders and markup, which
the matcher passes over without a limit, come on top (`_overlap_end`). A form written spread out has at most
matcher.MAX_GAP other characters between two letters, so one of 450 letters still fits."""
_CUT_AFTER = frozenset(".,:\"'`)]}|([{")
_CUT_SPACING = 4096


_MARKUP_OF: list = [None, [], []]


def _in_markup(text: str, pos: int) -> bool:
    """`pos` lies inside a comment or a tag over several lines: the name check takes one out as a whole, so a name
    written around it is found only in a piece that has all of it. The spans are kept for the next call with this text."""
    if _MARKUP_OF[0] is not text:
        spans = [m.span() for m in markup_re.finditer(text) if "\n" in m.group(0)] if "<" in text else []
        _MARKUP_OF[:] = [text, [a for a, _ in spans], [b for _, b in spans]]
    i = bisect.bisect_left(_MARKUP_OF[1], pos) - 1
    return i >= 0 and pos < _MARKUP_OF[2][i]


def _cut_ok(text: str, start: int, end: int) -> bool:
    """True when the text may be cut behind the line text[start:end] and its line end: nothing the normalising joins,
    decodes or composes reaches across, and no markup the name check takes out."""
    if end <= start or text[end - 1] not in _CUT_AFTER or not text[end + 1:end + 2].isascii():
        return False
    return text.find("\\", start, end) < 0 and text.find("\x1b", start, end) < 0 and not _in_markup(text, end + 1)


def _cut_after(text: str, pos: int) -> int:
    """The first cut at or behind the line `pos` stands in, the end of the text when there is none."""
    start = text.rfind("\n", 0, pos) + 1
    while (end := text.find("\n", start)) >= 0:
        if _cut_ok(text, start, end):
            return end + 1
        start = end + 1
    return len(text)


def _cut_before(text: str, pos: int) -> int:
    """The last cut before `pos`, 0 when there is none."""
    end = text.rfind("\n", 0, max(0, pos))
    while end > 0:
        start = text.rfind("\n", 0, end) + 1
        if _cut_ok(text, start, end):
            return end + 1
        end = start - 1
    return 0


_PASSED_OVER_RE = re.compile(r"[\s|:-]+")


def _overlap_end(text: str, pos: int) -> int:
    """The cut behind `pos` with NAME_OVERLAP characters that count between the two."""
    end = pos + NAME_OVERLAP
    while end < len(text):
        end = _cut_after(text, end)
        missing = NAME_OVERLAP - len(_PASSED_OVER_RE.sub("", markup_re.sub("", text[pos:end])))
        if missing <= 0:
            break
        end += missing
    return min(end, len(text))


def _name_cuts(text: str) -> list[int]:
    """Where `text` may be cut for the name check: line starts chosen by the content of the line before, so two
    versions of one file are cut at the same lines and most of their pieces are equal. Only a line start where
    normalising the parts gives the parts of the normalised whole is a cut (no hyphenation, soft break, escape or
    combining mark across it); a text with none is one piece."""
    if len(text) <= NAME_PIECE + NAME_OVERLAP or "\u202e" in text or "\u202d" in text:
        return []
    if normalize._QP_RE.search(text) and normalize._QP_SOFT_BREAK_RE.search(text):
        return []           # one quoted printable escape anywhere lets every soft break of the text join its lines
    cuts: list[int] = []
    last = start = 0
    while True:
        end = text.find("\n", start)
        if end < 0 or end + 1 >= len(text):
            return cuts
        after = end + 1
        if after - last >= NAME_PIECE and _cut_ok(text, start, end) and zlib.crc32(
                text[start:end].encode("utf-8", "surrogatepass")) % max(1, _CUT_SPACING // (end - start)) == 0:
            cuts.append(after)
            last = after
        start = after


CONTEXT = 2048
CONTEXT_LINES = 8
"""Characters and lines a piece of the pattern check reads at least on each side of its own part: more than any rule
of `_NEAR` looks away from the place it reports."""


def _lines_away(text: str, pos: int, step: int) -> int:
    """The place CONTEXT characters and CONTEXT_LINES lines before (step -1) or behind (step 1) `pos`."""
    at = pos
    for _ in range(CONTEXT_LINES):
        at = text.rfind("\n", 0, max(0, at)) if step < 0 else text.find("\n", at + 1)
        if at < 0:
            return 0 if step < 0 else len(text)
    return max(0, min(at, pos - CONTEXT)) if step < 0 else min(len(text), max(at, pos + CONTEXT))


NAME_SHARE = (12 * 1024 * 1024, 400)
"""Bytes and requests a push asks the vault daemon in a minute: three quarters and two thirds of the budget of this
user (vault.RATE_BYTES, RATE_LIMIT), so a hook or an import beside a push is still answered."""


class PieceMemo:
    """The name and pattern checks of one push. The versions of a file a push carries are nearly the same text, so
    each is read in pieces (`_name_cuts`) and an equal piece is read once in the run. Every character of every text is
    in a piece that was checked in this run, with what stands beside it: a name piece reads NAME_OVERLAP characters
    into the next one, a pattern piece CONTEXT characters and CONTEXT_LINES lines on both sides, and a hit counts in
    the piece that owns its place. A rule that looks at the whole text (`_FAR`: a table under its header, a JWK, an encoded
    block) reads the whole text of every version. 49 commits of 2026-12-23 carry 137 MB, 106 MB of it 76 versions of
    two files; sent whole they used up the daemon's 16 MB a minute for every other caller."""

    def __init__(self, inner):
        self.inner = inner
        self._names: dict[bytes, list[tuple[int, int]]] = {}
        self._near: dict[bytes, list[tuple[str, int]]] = {}
        self._normal: dict[bytes, str] = {}
        self._sent: deque[tuple[float, int]] = deque()

    @staticmethod
    def _key(piece: str) -> bytes:
        return hashlib.sha256(piece.encode("utf-8", "surrogatepass")).digest()

    def _pace(self, size: int) -> None:
        """Wait until `size` more bytes fit into NAME_SHARE of the last minute."""
        while True:
            now = time.monotonic()
            while self._sent and now - self._sent[0][0] >= 60:
                self._sent.popleft()
            if not self._sent or (len(self._sent) < NAME_SHARE[1]
                                  and sum(n for _, n in self._sent) + size <= NAME_SHARE[0]):
                self._sent.append((now, size))
                return
            time.sleep(min(1.0, max(0.05, 60 - (now - self._sent[0][0]))))

    def name_spans(self, text: str) -> list[Span]:
        return _name_spans(text, normalize.normalize(text), self.inner)

    def _piece_names(self, piece: str) -> list[tuple[int, int]]:
        key = self._key(piece)
        found = self._names.get(key)
        if found is None:
            if isinstance(self.inner, check.RemoteCheck):
                self._pace(len(piece.encode("utf-8", "surrogatepass")))
            n = normalize.normalize(piece) if isinstance(self.inner, Matcher) else None
            spans = _name_spans(piece, n, self.inner)
            if spans and n is None:
                n = normalize.normalize(piece)
            found = self._names[key] = [normalize.original_span(n, x.start, x.end) for x in spans]
        return found

    @staticmethod
    def _name_pieces(text: str, starts: list[int]) -> Iterator[tuple[int, int, str]]:
        """(start, end of the part it owns, piece) of every piece of the name check."""
        for i, start in enumerate(starts):
            own = starts[i + 1] if i + 1 < len(starts) else len(text) + 1
            yield start, own, text[start:_overlap_end(text, own) if own < len(text) else len(text)]

    def original(self, text: str, starts: list[int] | None = None) -> list[tuple[int, int]]:
        """(start, end) in `text` of every registered form."""
        return [(start + a, start + b) for start, own, piece in self._name_pieces(text, starts or [0, *_name_cuts(text)])
                for a, b in self._piece_names(piece) if start + a < own]

    @staticmethod
    def _near_pieces(text: str, starts: list[int]) -> Iterator[tuple[int, int, int, str]]:
        """(start and end of the part it owns, start of the piece, piece) of every piece of the pattern check."""
        for i, start in enumerate(starts):
            own = starts[i + 1] if i + 1 < len(starts) else len(text) + 1
            base = _cut_before(text, _lines_away(text, start, -1))
            yield start, own, base, text[base:_cut_after(text, _lines_away(text, own, 1)) if own < len(text)
                                         else len(text)]

    def near(self, text: str, starts: list[int]) -> list[tuple[str, int]]:
        """(class, offset in `text`) of the _NEAR rules over the text, its normalised form and its lookalike form."""
        out: list[tuple[str, int]] = []
        for start, own, base, piece in self._near_pieces(text, starts):
            key = self._key(piece)
            if key not in self._near:
                self._near[key] = _near_hits(piece)
            out.extend((cls, base + off) for cls, off in self._near[key] if start <= base + off < own)
        return out

    def normal_text(self, text: str, starts: list[int]) -> str:
        """`normalize(text).text`, put together from its parts: a cut stands only where that is the same."""
        parts = []
        for start, end in zip(starts, [*starts[1:], len(text)]):
            part = text[start:end]
            key = self._key(part)
            if key not in self._normal:
                self._normal[key] = normalize.normalize(part).text
            parts.append(self._normal[key])
        return "".join(parts)

    def read(self, texts: Iterable[str], run: Callable[[list[str], list[str]], Callable]) -> None:
        """Read every piece of `texts` once. `run(near pieces, parts to normalise)` starts the pattern work beside
        this process, which asks the names meanwhile, and gives the function that waits for the two result lists."""
        names: dict[bytes, str] = {}
        near: dict[bytes, str] = {}
        parts: dict[bytes, str] = {}
        for text in texts:
            starts = [0, *_name_cuts(text)]
            skeleton = _skeleton(text)
            for one, cuts in ((text, starts), (skeleton, [0, *_name_cuts(skeleton)] if skeleton != text else [])):
                for _, _, piece in self._name_pieces(one, cuts):
                    names.setdefault(self._key(piece), piece)
            if len(starts) > 1:
                for *_, piece in self._near_pieces(text, starts):
                    near.setdefault(self._key(piece), piece)
                for start, end in zip(starts, [*starts[1:], len(text)]):
                    parts.setdefault(self._key(text[start:end]), text[start:end])
        wait = run(list(near.values()), list(parts.values()))
        for piece in names.values():
            self._piece_names(piece)
        hits, normal = wait()
        self._near.update(zip(near, hits))
        self._normal.update(zip(parts, normal))

    def detect(self, text: str) -> list[tuple[str, int]] | None:
        """What `_detect_all` finds in `text`, None for a text that is one piece."""
        starts = [0, *_name_cuts(text)]
        if len(starts) == 1:
            return None
        out = [("name", a) for a, _ in self.original(text, starts)]
        skeleton = _skeleton(text)
        if skeleton != text:
            out.extend(("name", a) for a, _ in self.original(skeleton))
        return out + self.near(text, starts) + _pattern_hits(text, _FAR, self.normal_text(text, starts), skeleton)


_LOOKALIKES = dict(zip(
    "\u0430\u0435\u043e\u0440\u0441\u0443\u0445\u0456\u0458\u0455\u04bb\u0501\u051b\u051d\u04cf\u043a"
    "\u0410\u0412\u0415\u041a\u041c\u041d\u041e\u0420\u0421\u0422\u0425\u0406\u0408\u0405\u04ae\u051a"
    "\u051c\u0391\u0392\u0395\u0396\u0397\u0399\u039a\u039c\u039d\u039f\u03a1\u03a4\u03a5\u03a7\u03bf",
    "aeopcyxijshdqwlkABEKMHOPCTXIJSYQWABEZHIKMNOPTYXo"))
"""Cyrillic and Greek letters that look like a Latin one."""


def _skeleton(text: str) -> str:
    """`text` with every lookalike letter (Cyrillic, Greek) and every character whose compatibility form is one
    ASCII character (fullwidth letters, digits and slashes, a no-break space) replaced by that Latin or ASCII
    character, one for one, so that every offset stays the same. A key, a token prefix or a home path written
    with such a character is found in it (review 2026-11-15)."""
    if text.isascii():
        return text
    out = []
    for c in text:
        if c.isascii():
            out.append(c)
            continue
        m = _LOOKALIKES.get(c)
        if m is None:
            k = unicodedata.normalize("NFKC", c)
            m = k if len(k) == 1 and k.isascii() else c
        out.append(m)
    return "".join(out)


_NEAR: dict[str, Callable[[str], list[int]]] = {
    "secret": lambda text: _detect_secret(text, _detect_secret_near),
    "token": _detect_token,
    "homepath": _detect_homepath,
    "blocklist": _detect_blocklist,
    "identifier": _detect_identifier,
}
_FAR: dict[str, Callable[[str], list[int]]] = {
    "secret": lambda text: _detect_secret(text, _detect_table_secrets),
    "private-key": _detect_private_key,
}
"""DETECTORS split by how far a rule looks from the place it reports: _NEAR within its line and _NEXT_LINES beside it,
_FAR over the whole text. A new detector goes into one of them (tests/test_push_gate_memory_1223.py)."""


def _pattern_hits(text: str, detectors: dict[str, Callable[[str], list[int]]], normal: str,
                  skeleton: str | None = None) -> list[tuple[str, int]]:
    """(class, offset in `text`) of `detectors` over the text, its normalised form `normal` and its lookalike form."""
    skeleton = _skeleton(text) if skeleton is None else skeleton
    out: list[tuple[str, int]] = []
    for cls, detect in detectors.items():
        out.extend((cls, off) for off in detect(text))
        if normal != text:
            found = detect(normal)
            if found:
                n = _normalized(text)
                out.extend((cls, normalize.original_span(n, off, off + 1)[0]) for off in found)
        if skeleton != text:
            out.extend((cls, off) for off in detect(skeleton))
    return out


def _near_hits(piece: str) -> list[tuple[str, int]]:
    return _pattern_hits(piece, _NEAR, _normalized(piece).text)


def _detect_all(text: str, matcher, path: Path | str | None = None,
                classes: frozenset | None = None) -> list[tuple[str, int]]:
    """(class, offset in `text`) of every hit: the name class over the normalised text, every pattern detector
    over the text as given and, when it differs, over the normalised text with the offsets mapped back. `path`
    is the file on disk the text comes from, for the allowance of the identifier class. `classes` keeps only
    those pattern detectors (own output, OWN_OUTPUT_CLASSES)."""
    homes = _allowed_homes(path)
    if isinstance(matcher, PieceMemo) and classes is None and not homes and not resources_file(path):
        found = matcher.detect(text)
        if found is not None:
            return found
    out: list[tuple[str, int]] = []
    detectors = [(c, d) for c, d in DETECTORS.items() if classes is None or c in classes]
    if homes:
        detectors = [(c, (lambda t, _h=homes: _detect_homepath(t, _h)) if d is _detect_homepath else d)
                     for c, d in detectors]
    if matcher is not None:
        out.extend(("name", off) for off in _detect_names(text, matcher))
    n = _normalized(text)
    for cls, detect in detectors:
        if detect is _detect_identifier:
            detect = (lambda t, _p=path: _detect_identifier(t, _p))
        out.extend((cls, off) for off in detect(text))
        if n.text != text:
            out.extend((cls, normalize.original_span(n, off, off + 1)[0]) for off in detect(n.text))
    skeleton = _skeleton(text)
    if skeleton != text:
        # one for one: an offset in the skeleton is the offset in `text`
        if matcher is not None:
            out.extend(("name", off) for off in _detect_names(skeleton, matcher))
        for cls, detect in detectors:
            if detect is _detect_identifier:
                detect = (lambda t, _p=path: _detect_identifier(t, _p))
            out.extend((cls, off) for off in detect(skeleton))
    return out


# --------------------------------------------------------------------------- scanning


def _line_starts(text: str) -> list[int]:
    return [0] + [m.end() for m in re.finditer("\n", text)]


def _order(f: Finding) -> tuple:
    return (f.line, CLASSES.index(f.cls) if f.cls in CLASSES else len(CLASSES), f.cls)


def _scan_text(label: str, text: str, matcher: Matcher | None, path: Path | str | None = None,
               classes: frozenset | None = None) -> list[Finding]:
    """Findings of one decoded text, one per line and class. What a base64 or hex block of the text decodes to
    is scanned as well (without the allowance of `path`); its findings are on the line of the block."""
    starts = _line_starts(text)
    hits: set[tuple[int, str]] = set()
    for cls, off in _detect_all(text, matcher, path, classes):
        hits.add((bisect.bisect_right(starts, off), cls))
    blocks = extract_text.encoded_blocks(text)
    if blocks:
        joined = "\n".join(decoded for _, decoded in blocks)
        block_starts: list[int] = []
        pos = 0
        for _, decoded in blocks:
            block_starts.append(pos)
            pos += len(decoded) + 1
        for cls, off in _detect_all(joined, matcher, None, classes):
            block = max(0, bisect.bisect_right(block_starts, off) - 1)
            hits.add((bisect.bisect_right(starts, blocks[block][0]), cls))
    return sorted((Finding(label, line, cls) for line, cls in hits), key=_order)


def _decode(data: bytes) -> str:
    try:
        return data.decode("utf-8")
    except UnicodeDecodeError:
        return data.decode("latin-1")


def _decodings(data: bytes) -> list[str]:
    """The texts a file is scanned as: UTF-8, or when one byte is not UTF-8 both UTF-8 with that byte replaced and
    Latin-1. Latin-1 alone turned every umlaut of a UTF-8 file into two other letters, so one stray byte hid a
    registered form (review 2026-11-15). A line has the same number in both."""
    try:
        return [data.decode("utf-8")]
    except UnicodeDecodeError:
        return [data.decode("utf-8", errors="replace"), data.decode("latin-1")]


def _scan_decoded(label: str, data: bytes, matcher, path: Path | str | None = None,
                  prepare: Callable[[str], str] = lambda t: t, classes: frozenset | None = None) -> list[Finding]:
    """`_scan_text` over every decoding of `data` (after `prepare`), each finding once. A text over PIECE_FROM
    characters is scanned in pieces (_pieces)."""
    found: set[Finding] = set()
    for text in _decodings(data):
        text = prepare(text)
        pieces = list(_pieces(text))
        for first, findings in _scan_pieces(label, pieces, matcher, path, classes):
            found.update(Finding(f.file, f.line + first if f.line > 0 else 0, f.cls) for f in findings)
    return sorted(found, key=_order)


PARALLEL_FROM = 4
"""Pieces from which the scan runs in worker processes, one per core up to PARALLEL_MAX: a 105 MB lab log of
tcp-bytg (2026-11-18) took more than 25 minutes on one core, at about 8 s per MB. The workers are forked, so they
share the matcher and the pieces of the parent and send back only the findings; every check is the same."""
PARALLEL_MAX = 4

_FORK_JOB: tuple = ()


def _only(classes: frozenset | None) -> dict:
    return {} if classes is None else {"classes": classes}


def _scan_piece(index: int) -> tuple[int, list[Finding]]:
    label, pieces, matcher, path, classes = _FORK_JOB
    first, piece = pieces[index]
    return first, _scan_text(label, piece, matcher, path, **_only(classes))


def _scan_pieces(label: str, pieces: list[tuple[int, str]], matcher,
                 path: Path | str | None, classes: frozenset | None = None) -> Iterable[tuple[int, list[Finding]]]:
    """(lines before the piece, findings) for every piece, in worker processes when there are many pieces and more
    than one core, else here. A pool that cannot start (no fork, no process limit left) falls back to this process."""
    workers = min(PARALLEL_MAX, os.cpu_count() or 1, len(pieces))
    import threading

    # a fork copies only the calling thread: a process with other threads (the web console) scans here
    if len(pieces) >= PARALLEL_FROM and workers > 1 and threading.active_count() == 1:
        import multiprocessing

        global _FORK_JOB
        _FORK_JOB = (label, pieces, matcher, path, classes)
        try:
            ctx = multiprocessing.get_context("fork")
            with ctx.Pool(workers) as pool:
                return pool.map(_scan_piece, range(len(pieces)), chunksize=1)
        except (OSError, ValueError, ImportError):
            pass
        finally:
            _FORK_JOB = ()
    return [(first, _scan_text(label, piece, matcher, path, **_only(classes))) for first, piece in pieces]


PIECE_FROM = 4 * 1024 * 1024
PIECE = 1024 * 1024
PIECE_OVERLAP = 256
"""A text over 4 Mi characters is scanned in pieces of about 1 Mi characters that end at a line end, each with the
256 lines before it again, so a key pair, a private key block or an encoded block across the cut is still whole in
one piece. The whole text at once cost some 140 MB of memory and 12 s per MB: a 63 MB lab log of a project
(tcp-bytg, 2026-11-18) got the gate killed. A piece keeps the memory near 150 MB; the time stays linear."""


def _pieces(text: str) -> Iterable[tuple[int, str]]:
    """(lines before the piece, piece) of `text`; the text itself when it is not over PIECE_FROM."""
    if len(text) <= PIECE_FROM:
        yield 0, text
        return
    starts = _line_starts(text)
    line = 0                            # index into starts of the first line of the next new part
    while line < len(starts):
        end = bisect.bisect_left(starts, starts[line] + PIECE)
        end = max(end, line + 1)        # one line longer than a piece is a piece of its own
        first = max(0, line - PIECE_OVERLAP)
        stop = starts[end] if end < len(starts) else len(text)
        yield first, text[starts[first]:stop]
        line = end


def _is_opaque(label: str, data: bytes) -> bool:
    return (b"\x00" in data[:BINARY_PROBE] or data.startswith(_OPAQUE_MAGICS)
            or Path(label).suffix.lower() in _OPAQUE_SUFFIXES)


is_opaque = _is_opaque          # the lab take of awb inbox keeps such a file out of git


def pdf_text(data: bytes) -> str | None:
    """The text of a PDF read with pdftotext (awb/extract/pdf.py, the reader of the intake), or None when it could
    not be read in full or has no text layer (task T7: before, every PDF was opaque). The bytes go to a private
    temporary file that is removed after the read."""
    import tempfile

    from awb.extract import pdf

    fd, name = tempfile.mkstemp(prefix="awb-gate-", suffix=".pdf")
    try:
        with os.fdopen(fd, "wb") as fh:
            fh.write(data)
        ex = pdf.extract(Path(name))
    except Exception:
        return None
    finally:
        try:
            os.unlink(name)
        except OSError:
            pass
    if ex.state != "ok" or ex.meta.get("incomplete") or ex.children or not (ex.text or "").strip():
        return None
    return ex.detect_text or ex.text


_PDF_RAW_CLASSES = frozenset(("name", "secret", "private-key", "token", "homepath", "blocklist"))
"""The classes looked for in the bytes of a PDF outside its streams; not the identifier class, since every PDF
carries a document id of 32 hex digits in its trailer."""


def _pdf_outside_streams(data: bytes) -> bytes:
    """The bytes of a PDF without the content of its streams (compressed, binary), NUL bytes made spaces."""
    out: list[bytes] = []
    pos = 0
    while True:
        start = data.find(b"stream", pos)
        if start < 0:
            out.append(data[pos:])
            break
        body = start + len(b"stream")
        if not data[max(0, start - 64):start].rstrip().endswith(b">>"):    # a stream opens after its dictionary
            out.append(data[pos:body])
            pos = body
            continue
        if data.startswith(b"\r\n", body):
            body += 2
        elif data.startswith(b"\n", body) or data.startswith(b"\r", body):
            body += 1
        else:
            out.append(data[pos:body])
            pos = body
            continue
        out.append(data[pos:body])
        end = data.find(b"endstream", body)
        if end < 0:                 # a stream that never ends: the rest is kept, never dropped
            out.append(data[body:])
            break
        out.append(b"endstream")
        pos = end + len(b"endstream")
    return b"".join(out).replace(b"\x00", b" ")


OWN_OUTPUT = re.compile(r"(?:^|/)notes/lab-runs/[^/]+\.log$")
"""The log of a lab run that awb/labclient.py writes into a project, under TEXT_LIMIT: our own output, not customer
material. It gets the secret check only, no name or structured check (his rule of 2026-10-27, "we check once at
entry"). The name check of the vault daemon took about 17 s per MB on one thread, so a 105 MB log of tcp-bytg did
not pass in 20 minutes even with four workers (2026-11-19)."""

OWN_OUTPUT_CLASSES = frozenset({"secret", "private-key", "token"})
"""The classes the gate keeps on own output: awb/hooks.py SECRET_CLASSES, the screen of `awb paste --own`. A home
path is no secret, so a lab log that carries one (the user_data of a server, a path in an answer) passes (his rule
"checked once at entry"; tcp-s5i3 and tcp-bytg, 2026-11-19)."""


TEXT_LIMIT = 8 * 1024 * 1024
"""A text file over this many bytes is refused at once as too-large, never scanned: the gate needs about 8 s per
MB and a 105 MB lab log held a commit for 8 to 25 minutes (tcp-bytg, Q-0021). A lab log leaves git long before
(awb/lablog.py LIMIT). A document, an archive or an image (opaque) keeps its own rules."""
TOO_LARGE_HINT = ("a text file over %d MiB is not scanned and not committed: keep it out of git (a lab log over %d MiB "
                  "moves to the git-ignored full/ beside it and git keeps its summary: awb/lablog.py)")


def _scan_bytes(label: str, data: bytes, matcher: Matcher | None, path: Path | str | None = None) -> list[Finding]:
    if _local_licensed(label, data):
        return [Finding(label, 0, "local-licence")]
    if len(data) > TEXT_LIMIT and not _is_opaque(label, data):
        return [Finding(label, 0, "too-large")]
    if OWN_OUTPUT.search(label.replace("\\", "/")) and not _is_opaque(label, data):
        return _scan_decoded(label, data, None, path, classes=OWN_OUTPUT_CLASSES)
    if data.startswith(b"%PDF-") and Path(label).suffix.lower() in (".pdf", ""):
        text = pdf_text(data)
        if text is not None:
            found = set(_scan_text(label, text, matcher, path))
            # the commit carries the bytes, not the text pdftotext reads: a comment, a key outside a stream or
            # text after the last %%EOF is in the file and in no page (review 2026-11-15)
            found.update(Finding(label, 0, f.cls) for f in _scan_decoded(label, _pdf_outside_streams(data), matcher)
                         if f.cls in _PDF_RAW_CLASSES)
            return sorted(found, key=_order)
    if Path(label).suffix.lower() == ".xlsx" and data.startswith(b"PK\x03\x04"):
        return _scan_xlsx(label, data, matcher, path)
    if _is_opaque(label, data):
        return [Finding(label, 0, "opaque")]
    return _scan_decoded(label, data, matcher, path)


def _scan_xlsx(label: str, data: bytes, matcher: Matcher | None, path: Path | str | None = None) -> list[Finding]:
    """A workbook (tcp-bytg, 2026-11-21: built registers were refused as opaque). Its text (awb/xlsxlite.py
    `gate_text`: sheet names, every row of values and formulas, shared strings, comments, defined names, document
    properties, every other text and attribute value) gets every class, a finding on its line of that text; its raw
    parts (markup, XML comments, part names, the extra fields and comments of the archive) get the classes of a
    PDF outside its streams (no ids: Office writes its own GUIDs), on line 0 when the text did not show that class
    already. Opaque when it cannot be read safely: a zip bomb, too many parts, bytes outside the parts, a part that
    is not XML (a macro project, an embedded object, a picture), an external link or data connection, a macro
    content type. A .xlsm stays opaque. Too large when its text or its raw parts are over TEXT_LIMIT."""
    from awb import xlsxlite

    try:
        text, raw = xlsxlite.gate_text(data)
    except (xlsxlite.XlsxError, RecursionError, MemoryError):
        return [Finding(label, 0, "opaque")]
    text_bytes, raw_bytes = text.encode("utf-8"), raw.encode("utf-8")
    if len(text_bytes) > TEXT_LIMIT or len(raw_bytes) > TEXT_LIMIT:
        return [Finding(label, 0, "too-large")]
    found = set(_scan_decoded(label, text_bytes, matcher, path))
    shown = {f.cls for f in found}
    found.update(Finding(label, 0, f.cls) for f in _scan_decoded(label, raw_bytes, matcher)
                 if f.cls in _PDF_RAW_CLASSES and f.cls not in shown)
    return sorted(found, key=_order)


RATE_WAIT = check.RATE_WAIT


def _load_matcher(register_path: Path | None, rate_wait: float = 0.0):
    """None without a register path. A readable register gives a Matcher, a folder without any register an
    empty Matcher, a register this user cannot read or an encrypted one a check.RemoteCheck. RegisterError is
    raised for a broken register; CheckUnavailable comes later, from the first name check that cannot run."""
    if register_path is None:
        return None
    kind, entries = check.register_source(Path(register_path))
    if kind == check.LOCAL:
        return Matcher(register.forms_for_matching(entries))
    if kind == check.MISSING:
        return Matcher([])
    return check.RemoteCheck(check.remote_socket(), rate_wait)


def _read_regular(f: Path) -> bytes | None:
    """The bytes of a regular file, or None for a file that cannot be read or is no regular file (a named pipe, a
    device, a socket, a folder). Opened without blocking, so that a named pipe never holds the gate (review
    2026-11-15: a pipe in a walked folder hung `awb gate DIR` for good), and judged by the opened file itself."""
    try:
        fd = safefile.open_regular(f, follow=True, cloexec=True)
    except OSError:
        return None
    try:
        os.set_blocking(fd, True)
        return safefile.read_fd(fd)
    except OSError:
        return None
    finally:
        os.close(fd)


def _scan_paths(files: Iterable[Path], matcher: Matcher | None) -> list[Finding]:
    out: list[Finding] = []
    for f in files:
        f = Path(f)
        found: list[Finding] = []
        if matcher is not None and _detect_names(str(f), matcher):
            found.append(Finding(str(f), 0, "name"))
        try:
            if stat.S_ISLNK(os.lstat(f).st_mode):
                # git commits the link's target as text: it is scanned like content, on line 0
                found.extend(Finding(str(f), 0, x.cls) for x in _scan_decoded(str(f), os.readlink(os.fsencode(f)),
                                                                               matcher))
                if os.path.isdir(f):
                    out.extend(sorted(set(found), key=_order))
                    continue
        except OSError:
            pass
        data = _read_regular(f)
        if data is None:
            found.append(Finding(str(f), 0, "opaque"))
            out.extend(sorted(set(found), key=_order))
            continue
        found.extend(_scan_bytes(str(f), data, matcher, f))
        if f.name == "OPEN.md" and in_project(f.parent):
            top = _toplevel(f.parent)
            rel = f.resolve().relative_to(top).as_posix()
            found.extend(_owner_dates(top, rel, data, str(f)))
        out.extend(sorted(set(found), key=_order))
    return out


MESSAGE_LABEL = "commit message"
_SCISSORS = ">8"


def message_text(raw: str) -> str:
    """A commit message as git will keep it: comment lines emptied (the line count stays) and everything from the
    scissors line on dropped, so that the diff of `git commit -v` is not scanned as the message."""
    out: list[str] = []
    for line in raw.split("\n"):
        if line.startswith("#"):
            if _SCISSORS in line:
                break
            out.append("")
        else:
            out.append(line)
    return "\n".join(out)


_ATTRIBUTION_RE = re.compile(
    r"(?im)^[ \t]*co-authored-by:[^\n]*(?:claude|anthropic)|generated with \[?claude code|noreply@anthropic\.com")
"""A commit that names Claude as its co-author or generator: the hosting service would show Claude as a
contributor. The owner alone is the author of this repository and of every project."""


def _attribution(label: str, text: str) -> list[Finding]:
    starts = _line_starts(text)
    return sorted({Finding(label, bisect.bisect_right(starts, m.start()), "attribution")
                   for m in _ATTRIBUTION_RE.finditer(text)}, key=_order)


_STRIP_LINE_RE = re.compile(r"(?i)^[ \t]*co-authored-by:[^\n]*(?:claude|anthropic)|generated with \[?claude code")
"""A line the commit-msg hook of a project takes out of the message instead of refusing it (Q-0010): a co-author
trailer that names Claude or a "Generated with Claude Code" line. Any other attribution finding still refuses."""
STRIPPED_LINE = ("awb gate: removed %d line(s) naming an assistant as co-author or generator from the commit "
                 "message; the owner alone is the author")


def strip_attribution(path: Path) -> int:
    """Take every co-author or generator line naming Claude (_STRIP_LINE_RE) out of the commit message file `path`
    and the blank lines this leaves at its end; return how many lines went. Comment lines and everything from the
    scissors line on stay as they are. A file that is no UTF-8 or cannot be read or written is left alone (0): the
    scan that follows still refuses what it carries."""
    path = Path(path)
    try:
        raw = path.read_bytes().decode("utf-8")
    except (OSError, UnicodeDecodeError):
        return 0
    lines = raw.split("\n")
    cut = next((i for i, x in enumerate(lines) if x.startswith("#") and _SCISSORS in x), len(lines))
    message, scissors = lines[:cut], lines[cut:]
    keep = [x for x in message if x.startswith("#") or not _STRIP_LINE_RE.search(x)]
    removed = len(message) - len(keep)
    if not removed:
        return 0
    # the blank lines the trailers leave at the end of the message; the comment lines after it stay
    last = max((i for i, x in enumerate(keep) if x.strip() and not x.startswith("#")), default=-1)
    after = [x for x in keep[last + 1:] if x.strip()]
    out = keep[:last + 1] + ([""] + after if after else []) + scissors
    text = "\n".join(out)
    if not scissors:
        text += "\n"
    try:
        path.write_bytes(text.encode("utf-8"))
    except OSError:
        return 0
    return removed


def scan_message(path: Path, matcher: Matcher | None, inside: bool = False) -> list[Finding]:
    """Findings of a commit message file (the commit-msg hook gives its path), labelled "commit message". A
    co-author or generator line that names Claude is a finding of the class attribution. `inside` runs no content
    check: the attribution is the only finding (B-087)."""
    try:
        data = Path(path).read_bytes()
    except OSError:
        return [Finding(MESSAGE_LABEL, 0, "opaque")]
    found: list[Finding] = []
    for raw in _decodings(data):
        text = message_text(raw)
        if inside:
            found.extend(_attribution(MESSAGE_LABEL, text))
            continue
        found.extend(_scan_text(MESSAGE_LABEL, text, matcher) + _attribution(MESSAGE_LABEL, text))
        found.extend(f for f in _scan_text(MESSAGE_LABEL, _comment_lines(raw), None) if f.cls in _COMMENT_CLASSES)
        found.extend(_candidates(MESSAGE_LABEL, text, {f.line for f in found if f.cls == "name"}))
    return sorted(set(found), key=_order)


_COMMENT_CLASSES = frozenset(("secret", "private-key", "token"))
"""The classes looked for in the comment lines of a commit message: git keeps a comment line when the message
comes with -m or -F (cleanup "whitespace"), so a key there would be committed (review 2026-11-15). Git's own
comment lines name branches, files and the folder of a merge, never a key; the other classes stay out of them."""


def _comment_lines(raw: str) -> str:
    """The comment lines of a commit message before the scissors line, every other line emptied (the line count
    stays)."""
    out: list[str] = []
    for line in raw.split("\n"):
        if line.startswith("#"):
            if _SCISSORS in line:
                break
            out.append(line)
        else:
            out.append("")
    return "\n".join(out)


def _candidates(label: str, text: str, named: set[int]) -> list[Finding]:
    """The name-shaped candidates of a commit message after the register check (intake.SHORT_TEXT_RULES), one
    finding candidate-<class> per line; a line the register check already found a name on gets none."""
    from awb import intake

    return [Finding(label, line, "candidate-%s" % cls) for cls, line in intake.short_text_candidates(text)
            if line not in named]


def _merged(spans: list[Span]) -> list[Span]:
    out: list[Span] = []
    for s in sorted(spans, key=lambda s: (s.start, s.end)):
        if out and s.start < out[-1].end:
            out[-1] = Span(out[-1].start, max(out[-1].end, s.end), out[-1].cls)
        else:
            out.append(Span(s.start, s.end, s.cls))
    return out


def masked_path(path: str, matcher) -> str:
    """`path` for printing: every registered form in it replaced by [name]."""
    if matcher is None:
        return path
    n = normalize.normalize(path)
    spans = _name_spans(path, n, matcher)
    if not spans:
        return path
    size = len(n.text)
    spans = _merged([Span(min(s.start, size), min(s.end, size), s.cls) for s in spans])
    return Matcher([]).replace(n.text, spans, lambda s: "[name]")


_PATH_VALUE_CLASSES = frozenset(("secret", "private-key", "token"))
WITHHELD_PART = "[withheld]"


def withheld_path(path: str) -> str:
    """`path` for printing with every part (between slashes and spaces) that carries a key, a private key or a token
    replaced by [withheld]: the refusal of a file named after a token printed the token (review 2026-11-15)."""
    parts = re.split(r"([/\\ ])", path)
    changed = False
    for i in range(0, len(parts), 2):
        part = parts[i]
        if part and any(cls in _PATH_VALUE_CLASSES for cls, _ in _detect_all(part, None)):
            parts[i] = WITHHELD_PART
            changed = True
    return "".join(parts) if changed else path


def scan_files(files: list[Path], register_path: Path | None) -> list[Finding]:
    """Findings of every file, in the order given. A binary or unreadable file is one `opaque` finding."""
    return _scan_paths(files, _load_matcher(register_path))


# --------------------------------------------------------------------------- git


GIT_TIMEOUT = 60
"""Seconds one git call may take before the gate gives up (a hung hook refuses the commit)."""


def _git(repo: Path, *args: str, stdin: bytes | None = None) -> bytes:
    try:
        r = subprocess.run(["git", "-C", str(repo), *args], input=stdin, capture_output=True, check=False,
                           timeout=GIT_TIMEOUT)
    except subprocess.TimeoutExpired:
        raise GateError("git %s timed out after %d seconds" % (args[0], GIT_TIMEOUT)) from None
    except OSError as err:
        raise GateError("git cannot be run (%s)" % type(err).__name__) from None
    if r.returncode != 0:
        raise GateError("git %s failed with exit code %d" % (args[0], r.returncode))
    return r.stdout


def _toplevel(repo: Path) -> Path:
    out = _git(Path(repo), "rev-parse", "--show-toplevel").strip()
    return Path(os.fsdecode(out))


def _raw_entries(out: bytes) -> list[tuple[str, str, str]]:
    """(path, new mode, new blob id) from the -z --raw output of git diff, without repeats."""
    parts = out.split(b"\0")
    entries: list[tuple[str, str, str]] = []
    i = 0
    while i + 1 < len(parts):
        meta = parts[i]
        if not meta.startswith(b":"):
            i += 1
            continue
        fields = meta[1:].split()
        if len(fields) >= 4:
            entry = (os.fsdecode(parts[i + 1]), fields[1].decode("ascii"), fields[3].decode("ascii"))
            if entry not in entries:
                entries.append(entry)
        i += 2
    return entries


def _staged_entries(top: Path) -> list[tuple[str, str, str]]:
    """(path relative to the top, new mode, new blob id) of every staged added, modified or retyped file."""
    return _raw_entries(_git(top, "diff", "--cached", "--raw", "-z", "--no-abbrev", "--no-renames",
                             "--diff-filter=AMT"))


def staged_files(repo: Path) -> list[Path]:
    """Staged added or modified files of the repository (submodules left out), as paths in the work tree."""
    top = _toplevel(Path(repo))
    return [top / rel for rel, mode, _ in _staged_entries(top) if mode != "160000"]


def _read_objects(top: Path, ids: list[str], kind: bytes = b"blob") -> dict[str, bytes]:
    """The content of every object of `kind` among `ids` (a missing id or another kind is left out)."""
    ids = list(dict.fromkeys(ids))
    if not ids:
        return {}
    out = _git(top, "cat-file", "--batch", stdin=("\n".join(ids) + "\n").encode("ascii"))
    objects: dict[str, bytes] = {}
    pos = 0
    for object_id in ids:
        nl = out.find(b"\n", pos)
        if nl < 0:
            break
        header = out[pos:nl].split()
        pos = nl + 1
        if len(header) < 3:
            continue
        size = int(header[2])
        if header[1] == kind:
            objects[object_id] = out[pos:pos + size]
        pos += size + 1
    return objects


def _read_blobs(top: Path, ids: list[str]) -> dict[str, bytes]:
    return _read_objects(top, ids, b"blob")


def _object_types(top: Path, ids: list[str]) -> dict[str, str]:
    """The type of every object among `ids` ("missing" for one that is not here)."""
    ids = list(dict.fromkeys(ids))
    if not ids:
        return {}
    out = _git(top, "cat-file", "--batch-check", stdin=("\n".join(ids) + "\n").encode("ascii"))
    types: dict[str, str] = {}
    for line in out.decode("ascii", errors="replace").splitlines():
        fields = line.split()
        if len(fields) >= 2:
            types[fields[0]] = fields[1]
    return types


def _owner_dates(top: Path, rel: str, data: bytes, label: str) -> list[Finding]:
    """Compare against HEAD, never the working copy: unchanged legacy items stay valid."""
    from awb import opensweep

    try:
        old = _decode(_git(top, "show", "HEAD:" + rel))
    except GateError:
        old = ""  # a new file or an unborn branch has no grandfathered owner items
    return [Finding(label, line, "owner-date") for line in opensweep.undated(_decode(data), old)]


def _inside_bytes(label: str, data: bytes) -> list[Finding]:
    """The checks of a file inside: a local rules file under a GPL or share-alike licence (its first bytes or its
    name) and the size limit of a text (TEXT_LIMIT). No other content is read."""
    if _local_licensed(label, data):
        return [Finding(label, 0, "local-licence")]
    return [Finding(label, 0, "too-large")] if len(data) > TEXT_LIMIT and not _is_opaque(label, data) else []


def _scan_staged(repo: Path, matcher: Matcher | None, inside: bool = False) -> list[Finding]:
    """Scan what the commit will carry: the staged content from the index and the staged path names. `inside`
    runs no content check (a project, a build clone, the working copy of a public repository, whose push is
    checked): the size limit of a text stays, and the dated owner items of a project's OPEN.md."""
    top = _toplevel(Path(repo))
    entries = [e for e in _staged_entries(top) if e[1] != "160000"]
    blobs = _read_blobs(top, [blob_id for _, _, blob_id in entries])
    out: list[Finding] = []
    for rel, _, blob_id in entries:
        found = set() if inside else {Finding(rel, 0, f.cls) for f in _scan_text(rel, rel, matcher)}
        data = blobs.get(blob_id)
        if data is None:
            if not inside:
                found.add(Finding(rel, 0, "opaque"))
        else:
            found.update(_inside_bytes(rel, data) if inside else _scan_bytes(rel, data, matcher, top / rel))
            if Path(rel).name == "OPEN.md" and in_project((top / rel).parent):
                found.update(_owner_dates(top, rel, data, rel))
        out.extend(sorted(found, key=_order))
    return out


# --------------------------------------------------------------------------- selftest

_SELFTEST_BLOCKED = "selftest" + "-blocked"
"""A word the selftest puts on a blocklist of its own, so that the class is proven with or without the owner's list."""
_SELFTEST_CODE = "ORG-SELF"
_SELFTEST_FORM = "Qwxzv Probefirma"
"""An invented form, also listed in tests/fixtures.py. It is planted only into the selftest's own folder."""


def _selftest_cases() -> dict[str, bytes]:
    """One planted case per class on line 2. Built from pieces so that this source does not match itself."""
    first = "selftest case\n"
    cases = {
        "name": "offer draft for %s, second round\n" % _SELFTEST_FORM,
        "secret": "db_pass" + "word = \"" + "t7Kq2Zp9" + "Lw4Rx8Vn3Bm6Yc" + "\"\n",
        "private-key": "-----BEGIN " + "OPENSSH PRI" + "VATE KEY-----\nb3BlbnNzaC1rZXktdjEAAAAA\n"
        + "-----END " + "OPENSSH PRI" + "VATE KEY-----\n",
        "token": "remote push uses " + "gh" + "p_" + "Zx8Kq3Lw7Rt2Vn5Bm9Yc4Hd6Jf1Gs0Pa3Ue7Wi" + "\n",
        "homepath": "log file under /ho" + "me/builder/awb.log\n",
        "blocklist": "copied from the " + _SELFTEST_BLOCKED + " folder\n",
        "identifier": "project id " + "4f1c9a7e2b6d" + "40f8a3c5e9b1d7f2a6c0" + "\n",
    }
    out = {cls: (first + body).encode("utf-8") for cls, body in cases.items()}
    out["opaque"] = b"\x00\x01\x02 binary \x00"
    return out


_SELFTEST_CLEAN = "release 1.4.2 of 2026-09-22 for CUST-Q7M4 in tcp-q7m4, see the notes\nversion v0.1.0\n"


def _selftest_message() -> tuple[str, list[tuple[str, int]]]:
    """A planted commit message and what the gate must find in it: a name on line 3 and a home path on line 4,
    nothing on the comment line 5 (git drops it) and nothing after the scissors line."""
    message = ("second round\n\nthe offer for %s\nlog under /ho" % _SELFTEST_FORM + "me/builder/awb.log\n"
               + "# On branch offer-%s\n# ------------------------ >8 ------------------------\n"
               % _SELFTEST_FORM.split()[0].lower()
               + "diff --git a/x b/x\n+push with " + "gh" + "p_" + "Zx8Kq3Lw7Rt2Vn5Bm9Yc4Hd6Jf1Gs0Pa3Ue7Wi\n")
    return message, [("name", 3), ("homepath", 4)]


_SELFTEST_CLEAN_MESSAGE = "release notes\n\nfor CUST-Q7M4 in tcp-q7m4, version v0.1.0\n"
_SELFTEST_CANDIDATE = " ".join(("Jonas", "Vrelkam"))
"""An unregistered invented person that opens with a listed first name (tests/fixtures.py FIRST_LAST)."""


NO_FORM = "the register holds no form, names cannot be checked"
"""A register that loads and holds no active form checks no name. --no-register is the one way to run without the
name class."""


def selftest(register_path: Path | None = None) -> list[str]:
    """Plant one case per class in a private temporary folder and check that exactly that class is found on
    the planted line, then check that a clean file gives nothing, then the same for a commit message. Returns
    the failures, empty when all pass.

    The name case uses a temporary register with an invented form, so the selftest never plants a real form.
    A register at `register_path`, when it exists, is loaded to prove that it is well formed and that it holds at
    least one active form (NO_FORM); its forms are never planted.
    """
    failures: list[str] = []
    if register_path is not None:
        try:
            kind, entries = check.register_source(Path(register_path))
            if kind == check.LOCAL and not register.forms_for_matching(entries):
                failures.append(NO_FORM)
        except register.RegisterError as err:
            failures.append("the register does not load: %s" % err)
    with tempfile.TemporaryDirectory(prefix="awb-gate-selftest-") as tmp:
        root = Path(tmp)
        own = root / "blocklist.txt"
        own.write_text(_SELFTEST_BLOCKED + "\n", encoding="utf-8")
        _SELFTEST_FILES.append(own)
        try:
            return failures + _selftest_in(root)
        finally:
            _SELFTEST_FILES.remove(own)


def _selftest_in(root: Path) -> list[str]:
    failures: list[str] = []
    if True:
        reg = root / "register.tsv"
        register.save(reg, [register.Entry(_SELFTEST_CODE, "ORG", _SELFTEST_FORM, "2026-09-22", "active")])
        for cls, content in _selftest_cases().items():
            f = root / ("case-%s.txt" % cls)
            f.write_bytes(content)
            got = scan_files([f], reg)
            want_line = 0 if cls == "opaque" else 2
            if [(x.cls, x.line) for x in got] != [(cls, want_line)]:
                found = ", ".join("%s on line %d" % (x.cls, x.line) for x in got) or "nothing"
                failures.append("%s: expected one %s finding on line %d, found %s" % (cls, cls, want_line, found))
        clean = root / "case-clean.txt"
        clean.write_text(_SELFTEST_CLEAN, encoding="utf-8")
        got = scan_files([clean], reg)
        if got:
            failures.append("clean: expected nothing, found %s" % ", ".join(sorted({x.cls for x in got})))
        if failures:
            return failures
        # the allowance of the identifier class: a full id on a handle row of a project's RESOURCES.md passes,
        # the same id in another file of the project is found
        project = root / "project"
        project.mkdir()
        (project / "SCOPE.md").write_text("# Scope\n", encoding="utf-8")
        planted = "4f1c9a7e2b6d" + "40f8a3c5e9b1d7f2a6c0"
        rows = "| handle | id |\n|---|---|\n| ecs-3 | %s |\n" % planted
        (project / RESOURCES_FILE).write_text(rows, encoding="utf-8")
        (project / "STATE.md").write_text("selftest case\nserver %s\n" % planted, encoding="utf-8")
        got = scan_files([project / RESOURCES_FILE], reg)
        if got:
            failures.append("resources: expected nothing, found %s" % ", ".join(sorted({x.cls for x in got})))
        got = scan_files([project / "STATE.md"], reg)
        if [(x.cls, x.line) for x in got] != [("identifier", 2)]:
            found = ", ".join("%s on line %d" % (x.cls, x.line) for x in got) or "nothing"
            failures.append("state: expected one identifier finding on line 2, found %s" % found)
        if failures:
            return failures
        # the commit message path, proven with classes that passed above: comment lines and the part after the
        # scissors line are not the message
        matcher = _load_matcher(reg)
        message, want = _selftest_message()
        msg = root / "COMMIT_EDITMSG"
        msg.write_text(message, encoding="utf-8")
        got = scan_message(msg, matcher)
        if [(x.cls, x.line) for x in got] != want:
            found = ", ".join("%s on line %d" % (x.cls, x.line) for x in got) or "nothing"
            failures.append("message: expected %s, found %s"
                            % (", ".join("%s on line %d" % w for w in want), found))
        msg.write_text(_SELFTEST_CLEAN_MESSAGE, encoding="utf-8")
        got = scan_message(msg, matcher)
        if got:
            failures.append("clean message: expected nothing, found %s" % ", ".join(sorted({x.cls for x in got})))
        if failures:
            return failures
        # the candidate rules of a commit message: an unregistered name-shaped pair is found on its line
        msg.write_text("sizing done\n\ncall with %s\n" % _SELFTEST_CANDIDATE, encoding="utf-8")
        got = scan_message(msg, matcher)
        if [(x.cls, x.line) for x in got] != [("candidate-person", 3)]:
            found = ", ".join("%s on line %d" % (x.cls, x.line) for x in got) or "nothing"
            failures.append("message candidate: expected one candidate-person finding on line 3, found %s" % found)
    return failures


# --------------------------------------------------------------------------- the commit hook of other repositories


INSTALLED_AWB = Path("/usr/local/bin/awb")
"""The command the seal installs for the work user (seal/setup.sh). An installed hook prefers it at run time."""
HOOK_MARK = "# awb commit gate, written by awb gate --install"
"""The line that tells a hook written here from a hook of another tool."""


_ZERO_SHA_RE = re.compile(r"^0+$")


def parse_push_lines(text: str) -> list[tuple[str, str, str, str]]:
    """(local ref, local sha, remote ref, remote sha) of the lines git gives a pre-push hook on standard input."""
    out: list[tuple[str, str, str, str]] = []
    for line in text.splitlines():
        parts = line.split()
        if len(parts) == 4 and all(re.fullmatch(r"[0-9a-f]{40}|[0-9a-f]{64}", x) for x in (parts[1], parts[3])):
            out.append((parts[0], parts[1], parts[2], parts[3]))
    return out


def _commit_entries(top: Path, commit: str) -> list[tuple[str, str, str]]:
    """(path, new mode, new blob id) of every file a commit adds, changes or retypes (the root commit: all). A
    merge commit is diffed against each of its parents (-m), so a conflict resolved with a secret is seen."""
    return _raw_entries(_git(top, "diff-tree", "--root", "-r", "-m", "--no-commit-id", "--raw", "-z",
                             "--no-abbrev", "--no-renames", "--diff-filter=AMT", commit))


def pushed_commits(repo: Path, updates: list[tuple[str, str, str, str]], remote: str | None = None) -> list[str]:
    """Every commit a push carries that the remote does not have: remote..local for an update, and for a new
    branch every commit that no remote-tracking branch of `remote` (of any remote when it is not known)
    reaches. A deletion carries none."""
    top = _toplevel(Path(repo))
    commits: list[str] = []
    for _, local, _, remote_sha in updates:
        if _ZERO_SHA_RE.match(local):
            continue
        out = None
        if not _ZERO_SHA_RE.match(remote_sha):
            try:
                out = _git(top, "rev-list", "%s..%s" % (remote_sha, local))
            except GateError:
                out = None          # the remote commit is not here (a forced push): fall back below
        if out is None:
            out = _git(top, "rev-list", local, "--not", "--remotes=%s" % remote if remote else "--remotes")
        commits.extend(os.fsdecode(out).split())
    return list(dict.fromkeys(commits))


def _commit_texts(top: Path, commits: list[str]) -> dict[str, str]:
    """Author name and mail, committer name and mail and the message of every commit, as one text each."""
    if not commits:
        return {}
    out = _git(top, "log", "--no-walk=unsorted", "--stdin", "-z", "--format=%H%n%an%n%ae%n%cn%n%ce%n%B",
               stdin=("\n".join(commits) + "\n").encode("ascii"))
    texts: dict[str, str] = {}
    for entry in out.split(b"\0"):
        if not entry.strip():
            continue
        commit, _, body = _decode(entry).partition("\n")
        texts[commit.strip()] = body
    return texts


def _owner_identity(top: Path) -> set[str]:
    """The name and the mail the owner signs this repository's commits with (its own git config, --local), when
    the owner pushes a repository he owns; empty for the work user and for a repository of another user."""
    try:
        from awb import config

        if config.is_work_user() or Path(top).stat().st_uid != os.getuid():
            return set()
    except Exception:
        return set()
    out: set[str] = set()
    for key in ("user.name", "user.email"):
        try:
            r = subprocess.run(["git", "-C", str(top), "config", "--local", "--get", key], capture_output=True,
                               text=True, check=False, timeout=GIT_TIMEOUT)
        except (OSError, subprocess.SubprocessError):
            return set()
        if r.returncode == 0 and r.stdout.strip():
            out.add(r.stdout.strip())
    return out


def _scan_pushed(repo: Path, updates: list[tuple[str, str, str, str]], matcher: Matcher | None,
                 remote: str | None = None, memory: "CleanMemory | None" = None) -> list[Finding]:
    """Scan what a push carries: every file of every pushed commit, as that commit has it (a secret that one
    commit adds and a later one removes is still in the history that the push publishes), the author, the
    committer and the message of every pushed commit ("commit <id>", line 0), the name of every pushed ref and,
    for an annotated tag, its tagger and message ("ref <name>", line 0)."""
    top = _toplevel(Path(repo))
    if matcher is not None:
        matcher = PieceMemo(matcher)
    out: list[Finding] = []
    seen_refs: set[str] = set()
    tag_candidates: dict[str, str] = {}
    for local_ref, local, remote_ref, _ in updates:
        for name in (local_ref, remote_ref):
            if name and not name.startswith("(") and name not in seen_refs:
                seen_refs.add(name)
                out.extend(sorted({Finding("ref " + name, 0, f.cls) for f in _scan_text(name, name, matcher)},
                                  key=_order))
        if not _ZERO_SHA_RE.match(local):
            tag_candidates.setdefault(local, local_ref)
    types = _object_types(top, list(tag_candidates))
    tags = _read_objects(top, [i for i, t in types.items() if t == "tag"], b"tag")
    for object_id, data in tags.items():
        label = "ref " + tag_candidates[object_id]
        out.extend(sorted({Finding(label, 0, f.cls) for f in _scan_decoded(label, data, matcher)}, key=_order))
    out.extend(scan_commits(top, pushed_commits(top, updates, remote), matcher, memory=memory))
    return out


def range_commits(repo: Path, old: str | None, new: str) -> list[str]:
    """The commits `old..new` (what `new` has and `old` has not), newest first; without `old` every commit `new`
    reaches. The deploy gates this range (threat model G2)."""
    top = _toplevel(Path(repo))
    out = _git(top, "rev-list", "%s..%s" % (old, new) if old else new)
    return os.fsdecode(out).split()


class CleanMemory:
    """What a push found clean, kept for the push of the same commits to the next remote.

    A key is the SHA-256 of the content and of everything about its path the scan reads (`_content_key`), never a
    git object id. Only a result without a finding is kept: a text with a finding is scanned again every time. All
    keys stand under one mark (`memory_mark`); under another mark the file counts as empty. It holds hashes alone
    and is used only when it and its folder belong to this user and nobody else can write or read them."""

    LIMIT = 50_000

    def __init__(self, path: Path, mark: str):
        self.path = Path(path)
        self.mark = mark
        self.new: set[str] = set()
        self.known = self._read()

    def _read(self) -> set[str]:
        if not self.mark:
            return set()
        try:
            folder = os.lstat(self.path.parent)
            if not stat.S_ISDIR(folder.st_mode) or folder.st_uid != os.getuid() or folder.st_mode & 0o077:
                return set()
            fd = os.open(self.path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK | os.O_CLOEXEC)
            with os.fdopen(fd, "rb") as fh:
                st = os.fstat(fh.fileno())
                if not stat.S_ISREG(st.st_mode) or st.st_uid != os.getuid() or st.st_mode & 0o077 or st.st_nlink != 1:
                    return set()
                data = json.loads(fh.read(self.LIMIT * 100))
            if data["mark"] != self.mark:
                return set()
            return {k for k in data["clean"] if isinstance(k, str)}
        except (OSError, ValueError, KeyError, TypeError, RecursionError):
            return set()

    def __contains__(self, key: str) -> bool:
        return key in self.known

    def add(self, key: str, findings: Iterable[Finding]) -> None:
        if not any(f.cls not in EXIT_FREE for f in findings):
            self.new.add(key)

    def save(self, mark: str) -> None:
        """Keep the clean results when `mark`, read after the scan, is still the one from before it."""
        if not self.mark or mark != self.mark or not self.new:
            return
        keys = self._read() | self.new
        if len(keys) > self.LIMIT:
            keys = self.new
        if len(keys) > self.LIMIT:
            return
        try:
            self.path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
            safefile.write_atomic(self.path, json.dumps({"mark": self.mark, "clean": sorted(keys)}), mode=0o600)
        except OSError:
            pass                    # without the memory the next push scans everything


def memory_file() -> Path:
    return Path(os.environ.get("XDG_STATE_HOME") or "~/.local/state").expanduser() / "awb-gate" / "pushed-clean.json"


def memory_mark(matcher, register_path: Path | None) -> str:
    """What a kept result depends on besides the content: the register (the daemon's revision, which also changes
    with the learned allow list and with every start of the daemon, or the bytes of the register read here), every
    source file of awb, every rule file, the blocklists, Python and the PDF reader. "" keeps nothing."""
    from awb import config, patterns, vault_client

    h = hashlib.sha256()

    def put(*parts) -> None:
        for part in parts:
            raw = part if isinstance(part, bytes) else str(part).encode("utf-8", "surrogateescape")
            h.update(b"%d:" % len(raw) + raw)

    try:
        if matcher is None:
            put("no register")
        elif isinstance(matcher, check.RemoteCheck):
            revision = vault_client.register_revision(matcher.sock)
            if not revision:
                return ""
            put("daemon", revision)
        elif register_path is not None:
            put("register", Path(register_path).read_bytes())
        else:
            return ""
        package = Path(__file__).resolve().parent
        for root in (package, Path(patterns.RULES_DIR)):
            for f in sorted(root.rglob("*")):
                if "__pycache__" not in f.parts and f.is_file():
                    put(f, f.read_bytes())
        for f in blocklist_files():
            put(f, f.read_bytes() if f.exists() else "none")
        put(sys.version, unicodedata.unidata_version, config.work_user() or "")
        reader = shutil.which("pdftotext")
        if reader:
            st = os.stat(reader)
            put(reader, st.st_size, st.st_mtime_ns)
    except OSError:
        return ""
    return h.hexdigest()


def _content_key(rel: str, data: bytes, path: Path) -> str:
    """The key of a file's content: its bytes and what `_scan_bytes` reads from its name and its place."""
    about = (Path(rel).name in LOCAL_LICENCE_NAMES, bool(OWN_OUTPUT.search(rel.replace("\\", "/"))),
             Path(rel).suffix.lower(), sorted(_allowed_homes(path)), resources_file(path))
    return hashlib.sha256(b"file\0" + repr(about).encode("utf-8", "surrogateescape") + b"\0" + data).hexdigest()


def _text_key(kind: str, text: str) -> str:
    return hashlib.sha256(("%s\0%s" % (kind, text)).encode("utf-8", "surrogatepass")).hexdigest()


POOL_BYTES = 1024 * 1024
"""Bytes of changed files from which a push is scanned in up to PARALLEL_MAX processes."""
_BLOB_JOB: tuple = ()


def _blob_worker() -> None:
    global PARALLEL_MAX, NAME_SHARE
    PARALLEL_MAX = 1                # a worker starts no workers of its own
    NAME_SHARE = tuple(n // 4 for n in NAME_SHARE)          # each process counts what it sends itself


def _scan_blob(index: int) -> list[Finding]:
    items, matcher = _BLOB_JOB
    rel, data, path = items[index]
    return _scan_bytes(rel, data, matcher, path)


def _near_job(index: int) -> list[tuple[str, int]]:
    return _near_hits(_BLOB_JOB[0][index])


def _normal_job(index: int) -> str:
    return normalize.normalize(_BLOB_JOB[1][index]).text


@contextlib.contextmanager
def _forked(job: tuple, workers: int):
    """A pool of processes that were forked with `job` in _BLOB_JOB, so nothing but the results is sent."""
    import multiprocessing
    from concurrent.futures import ProcessPoolExecutor

    global _BLOB_JOB
    _BLOB_JOB = job
    try:
        with ProcessPoolExecutor(workers, multiprocessing.get_context("fork"), _blob_worker) as pool:
            yield pool
    finally:
        _BLOB_JOB = ()


def _read_pieces(items: list[tuple[str, bytes, Path]], matcher: PieceMemo, workers: int) -> None:
    """Read the pieces of the plain texts before the files are scanned: apart, the processes would read the pieces
    the versions share once each. What is not read here (a workbook, an encoded block) the scan of its file reads."""
    texts = [text for rel, data, _ in items
             if not (_local_licensed(rel, data) or _is_opaque(rel, data) or len(data) > PIECE_FROM
                     or OWN_OUTPUT.search(rel.replace("\\", "/"))) for text in _decodings(data)]
    with contextlib.ExitStack() as stack:
        def run(near: list[str], parts: list[str]) -> Callable:
            pool = stack.enter_context(_forked((near, parts), workers))
            hits = pool.map(_near_job, range(len(near)))
            normal = pool.map(_normal_job, range(len(parts)))
            return lambda: (list(hits), list(normal))

        matcher.read(texts, run)


def _scan_blobs(items: list[tuple[str, bytes, Path]], matcher) -> list[list[Finding]]:
    """`_scan_bytes` of every (name, content, path), in worker processes when there is much to read."""
    import threading
    from concurrent.futures.process import BrokenProcessPool

    workers = min(PARALLEL_MAX, os.cpu_count() or 1, len(items))
    if workers > 1 and sum(len(d) for _, d, _ in items) >= POOL_BYTES and threading.active_count() == 1:
        try:
            if isinstance(matcher, PieceMemo):
                _read_pieces(items, matcher, workers)
            with _forked((items, matcher), workers) as pool:
                largest = sorted(range(len(items)), key=lambda i: -len(items[i][1]))
                jobs = {i: pool.submit(_scan_blob, i) for i in largest}
                return [jobs[i].result() for i in range(len(items))]
        except (OSError, BrokenProcessPool):
            pass                    # no process left or one was killed: everything is scanned here
    return [_scan_bytes(rel, data, matcher, path) for rel, data, path in items]


def scan_commits(repo: Path, commits: list[str], matcher: Matcher | None, inside: bool = False,
                 memory: CleanMemory | None = None) -> list[Finding]:
    """Scan a list of commits as a push is scanned: every file of every commit, as that commit has it, and the
    author, the committer and the message of each ("commit <id>", line 0): the exit check of a public repository
    (`main` leaves the identifier class out of what it prints). A content is read once however many commits and
    paths carry it, and every path is checked. `memory` holds what an earlier push found clean under the same
    register, rules and code. With `inside` (the deploy over deployed..target) no content is checked: the
    attribution and the size limit of a text stay (B-087)."""
    top = _toplevel(Path(repo))
    if matcher is not None and not inside and not isinstance(matcher, PieceMemo):
        matcher = PieceMemo(matcher)
    out: list[Finding] = []
    owner = _owner_identity(top)

    def text_classes(kind: str, text: str) -> set[str]:
        key = _text_key(kind, text)
        if memory is not None and key in memory:
            return set()
        found = _scan_text(kind, text, matcher)
        if memory is not None:
            memory.add(key, found)
        return {f.cls for f in found}

    for commit, text in _commit_texts(top, commits).items():
        label = "commit " + commit[:10]
        lines = text.split("\n")
        attribution = {f.cls for f in _attribution(label, text)}
        if inside:
            out.extend(sorted((Finding(label, 0, c) for c in attribution), key=_order))
            continue
        # author name and mail, committer name and mail: the owner's own identity passes, the message never does
        scanned = "\n".join([x for x in lines[:4] if x not in owner] + lines[4:]) if owner else text
        out.extend(sorted((Finding(label, 0, c) for c in text_classes("message", scanned) | attribution), key=_order))
    entries: list[tuple[str, str, str]] = []
    seen: set = set()
    for commit in commits:
        for rel, mode, blob_id in _commit_entries(top, commit):
            key = blob_id if inside else (blob_id, rel)
            if mode == "160000" or key in seen:
                continue
            seen.add(key)
            entries.append((rel, blob_id, commit[:10]))
    blobs = _read_blobs(top, [blob_id for _, blob_id, _ in entries])
    if inside:
        for rel, blob_id, commit in entries:
            data = blobs.get(blob_id)
            out.extend(_inside_bytes("%s:%s" % (commit, rel), data) if data is not None else [])
        return out
    keys: list[str | None] = []
    todo: dict[str, tuple[str, bytes, Path]] = {}
    for rel, blob_id, _ in entries:
        data = blobs.get(blob_id)
        key = None if data is None else _content_key(rel, data, top / rel)
        if key in todo or (key is not None and memory is not None and key in memory):
            key = ""                # read under an earlier path of this push, or found clean before
        elif key is not None:
            todo[key] = (rel, data, top / rel)
        keys.append(key)
    scanned_blobs = dict(zip(todo, _scan_blobs(list(todo.values()), matcher)))
    if memory is not None:
        for key, findings in scanned_blobs.items():
            memory.add(key, findings)
    paths: dict[str, set[str]] = {}
    for (rel, _, commit), key in zip(entries, keys):
        label = "%s:%s" % (commit, rel)
        found: set[Finding] = set()
        if rel not in paths:
            paths[rel] = text_classes("path", rel)
        found.update(Finding(label, 0, c) for c in paths[rel])
        if key is None:
            found.add(Finding(label, 0, "opaque"))
        elif key:
            found.update(Finding(label, f.line, f.cls) for f in scanned_blobs[key])
        out.extend(sorted(found, key=_order))
    return out


def staged_blobs(repo: Path) -> list[tuple[str, bytes | None]]:
    """(path relative to the top, staged content) of every staged added or modified file, submodules left out.
    The content is None when git gave no blob for it."""
    top = _toplevel(Path(repo))
    entries = [e for e in _staged_entries(top) if e[1] != "160000"]
    blobs = _read_blobs(top, [blob_id for _, _, blob_id in entries])
    return [(rel, blobs.get(blob_id)) for rel, _, blob_id in entries]


def hook_fallback() -> str:
    """How an installed hook runs the Workbench where the seal's awb is missing: this interpreter with -m awb.
    The hook lives under .git/hooks, which is never committed, so an interpreter path under home is fine there."""
    return "%s -m awb" % shlex.quote(sys.executable)


def _hook_lines(fallback: str | None, installed: Path, what: str, refused: str) -> list[str]:
    fallback = fallback or hook_fallback()
    seal = shlex.quote(str(installed))
    return [
        "#!/bin/sh",
        HOOK_MARK,
        "# The self-test of the gate first, then the gate over %s." % what,
        "# Any failure refuses the %s. The awb of the seal wins when it is there." % refused,
        "if [ -x %s ]; then set -- %s; else set -- %s; fi" % (seal, seal, fallback),
        'refuse() { echo "awb gate: %s refused, $1." >&2; exit 1; }' % refused,
        '"$@" gate --selftest >/dev/null 2>&1 || refuse "the gate failed its self-test"',
    ]


def hook_script(fallback: str | None = None, *, kb: bool = False, installed: Path = INSTALLED_AWB) -> str:
    """The text of a pre-commit hook: the self-test of the gate first (R-004), then the gate over the staged
    content and, for the knowledge base, `awb kb verify --staged`. Any failure refuses the commit."""
    what = "what the commit carries%s" % (", then the checks of awb kb add over every staged entry" if kb else "")
    lines = _hook_lines(fallback, installed, what, "commit")
    lines.append('"$@" gate --staged || refuse "see the findings above"')
    if kb:
        lines.append('"$@" kb verify --staged || refuse "a staged entry does not pass the checks of awb kb add"')
    lines.append("exit 0")
    return "\n".join(lines) + "\n"


_STRIP_AWK = ("BEGIN { n = 0; cut = 0 } "
              "cut == 0 && /^#/ && index($0, \">8\") { cut = 1 } "
              "cut == 0 && !/^#/ { l = tolower($0); "
              "if (l ~ /^[ \t]*co-authored-by:.*(claude|anthropic)/ || index(l, \"generated with claude code\") || "
              "index(l, \"generated with [claude code\")) { n++; next } } "
              "{ print > out } END { print n }")
"""The awk program of the commit-msg hook: the lines of _STRIP_LINE_RE before the scissors line, comment lines
kept, everything else written to `out`; it prints how many lines went."""
STRIP_STEP = [
    "# A co-author or generator line naming Claude is taken out of the message, not refused (Q-0010).",
    'n=$(awk -v out="$msg.awb-strip" %s "$msg") || n=0' % shlex.quote(_STRIP_AWK),
    'if [ "${n:-0}" -gt 0 ] 2>/dev/null && [ -f "$msg.awb-strip" ]; then cat "$msg.awb-strip" > "$msg" '
    '&& echo "%s" >&2; fi' % STRIPPED_LINE.replace("%d", "$n"),
    'rm -f "$msg.awb-strip"',
]
"""The shell lines of the commit-msg hook that strip the attribution lines in the hook itself, before the gate."""


def message_hook_script(fallback: str | None = None, *, installed: Path = INSTALLED_AWB) -> str:
    """The text of a commit-msg hook: the self-test of the gate first, then the gate over the commit message
    (git gives its file as the first argument). Before the gate, the hook itself takes a co-author or generator
    line naming Claude out of the message with one line on stderr (STRIP_STEP, Q-0010), so it works with whatever
    awb is installed; any other finding refuses the commit."""
    base = _hook_lines(fallback, installed, "the commit message (its file is $1)", "commit")
    lines = base[:2] + ['msg="$1"'] + base[2:]
    lines.extend(STRIP_STEP)
    lines.append('"$@" gate --message "$msg" || refuse "the commit message carries a finding, see above"')
    lines.append("exit 0")
    return "\n".join(lines) + "\n"


def push_hook_script(fallback: str | None = None, *, installed: Path = INSTALLED_AWB) -> str:
    """The text of a pre-push hook: the self-test of the gate first, then the gate over every file, author,
    committer and message of every commit the push carries and over the pushed ref names (git passes the
    updates on standard input and the remote as the first argument). Any failure refuses the push."""
    base = _hook_lines(fallback, installed, "every file, author, message and ref of every commit the push carries",
                       "push")
    lines = base[:2] + ['remote="$1"'] + base[2:]
    lines.append('top=$(git rev-parse --show-toplevel) || refuse "no repository"')
    lines.append('"$@" gate --pushed --repo "$top" --remote "$remote" || refuse "see the findings above"')
    lines.append("exit 0")
    return "\n".join(lines) + "\n"


HOOK_NAMES = ("pre-commit", "commit-msg", "pre-push")


def install_hook(repo: Path, *, kb: bool = False, force: bool = False, fallback: str | None = None,
                 installed: Path = INSTALLED_AWB) -> Path:
    """Write the pre-commit hook of `repo` (with `kb`, the one of the knowledge base) and next to it the
    commit-msg and the pre-push hook, and return the path of the pre-commit hook.

    Refused: a repository that runs its hooks from core.hooksPath (its hook is a tracked file, like the one of the
    Workbench itself) and, unless `force`, a hook of another tool under any of the three names."""
    top = _toplevel(Path(repo))
    try:
        r = subprocess.run(["git", "-C", str(top), "config", "--get", "core.hooksPath"], capture_output=True,
                           check=False, timeout=GIT_TIMEOUT)
    except (OSError, subprocess.SubprocessError) as err:
        raise GateError("git cannot be run (%s)" % type(err).__name__) from None
    if r.returncode == 0 and r.stdout.strip():
        raise GateError("this repository runs its hooks from core.hooksPath; its hook is a tracked file, "
                        "change it there")
    hooks_dir = Path(os.fsdecode(_git(top, "rev-parse", "--git-path", "hooks").strip()))
    if not hooks_dir.is_absolute():
        hooks_dir = top / hooks_dir
    scripts = {
        "pre-commit": hook_script(fallback, kb=kb, installed=installed),
        "commit-msg": message_hook_script(fallback, installed=installed),
        "pre-push": push_hook_script(fallback, installed=installed),
    }
    for name in HOOK_NAMES:
        hook = hooks_dir / name
        if hook.exists() and not force:
            try:
                current = hook.read_text(encoding="utf-8", errors="replace")
            except OSError:
                current = ""
            if HOOK_MARK not in current:
                raise GateError("a %s hook of another tool is already there; give --force to replace it" % name)
    hooks_dir.mkdir(parents=True, exist_ok=True)
    for name in HOOK_NAMES:
        hook = hooks_dir / name
        hook.write_text(scripts[name], encoding="utf-8")
        os.chmod(hook, 0o755)
    return hooks_dir / "pre-commit"


_FALLBACK_RE = re.compile(r"(?:'[^'\n]*'|[A-Za-z0-9_./+-]+) -m awb")
"""The one part of a hook that differs from host to host: the interpreter of hook_fallback, quoted by shlex or a
plain path."""
STALE_HOOK = "awb gate --install"


def _same_hook(text: str, want: str, installed: Path = INSTALLED_AWB) -> bool:
    """True when the hook TEXT is WANT line for line. The line that names the fallback interpreter may name another
    interpreter in the form of hook_fallback; every other byte is compared."""
    seal = shlex.quote(str(installed))
    head, tail = "if [ -x %s ]; then set -- %s; else set -- " % (seal, seal), "; fi"
    got, exp = text.split("\n"), want.split("\n")
    if len(got) != len(exp):
        return False
    for g, e in zip(got, exp):
        if g == e:
            continue
        if not (e.startswith(head) and e.endswith(tail) and g.startswith(head) and g.endswith(tail)
                and _FALLBACK_RE.fullmatch(g[len(head):len(g) - len(tail)])):
            return False
    return True


def check_hooks(repo: Path, *, kb: bool = False, installed: Path = INSTALLED_AWB) -> list[str]:
    """What is wrong with the three hooks of the commit gate in `repo`, empty when each one is the hook this release
    writes (`install_hook`; with `kb`, the pre-commit hook of the knowledge base): a file of its own, executable,
    the same text. A hook with the mark line and another body is not the hook. Raises GateError when git cannot say
    where the hooks are."""
    top = _toplevel(Path(repo))
    try:
        r = subprocess.run(["git", "-C", str(top), "config", "--get", "core.hooksPath"], capture_output=True,
                           check=False, timeout=GIT_TIMEOUT)
    except (OSError, subprocess.SubprocessError) as err:
        raise GateError("git cannot be run (%s)" % type(err).__name__) from None
    if r.returncode == 0 and r.stdout.strip():
        return ["the repository runs its hooks from core.hooksPath, not from its hooks folder"]
    hooks_dir = Path(os.fsdecode(_git(top, "rev-parse", "--git-path", "hooks").strip()))
    if not hooks_dir.is_absolute():
        hooks_dir = top / hooks_dir
    scripts = {
        "pre-commit": hook_script(None, kb=kb, installed=installed),
        "commit-msg": message_hook_script(None, installed=installed),
        "pre-push": push_hook_script(None, installed=installed),
    }
    problems = []
    for name in HOOK_NAMES:
        hook = hooks_dir / name
        try:
            st = os.lstat(hook)
        except OSError:
            problems.append("%s: missing: %s" % (name, STALE_HOOK))
            continue
        if not stat.S_ISREG(st.st_mode) or not st.st_mode & 0o100:
            problems.append("%s: not a file that can run: %s" % (name, STALE_HOOK))
            continue
        try:
            text = hook.read_bytes()[:1 << 16].decode("utf-8")
        except (OSError, UnicodeDecodeError):
            problems.append("%s: cannot be read: %s" % (name, STALE_HOOK))
            continue
        if not _same_hook(text, scripts[name], installed):
            problems.append("%s: not the hook of this release (stale or changed): %s" % (name, STALE_HOOK))
    return problems


# --------------------------------------------------------------------------- command line

_SKIP_DIRS = frozenset((".git", ".venv", "venv", "__pycache__", ".pytest_cache", ".mypy_cache", "node_modules"))


def _expand(paths: Iterable[Path]) -> list[Path]:
    """Files as given, folders walked (version control, virtual environments and caches left out)."""
    out: list[Path] = []
    for p in paths:
        p = Path(p)
        if not p.is_dir():
            out.append(p)
            continue
        for root, dirs, files in os.walk(p):
            dirs[:] = sorted(d for d in dirs if d not in _SKIP_DIRS and not d.endswith(".egg-info"))
            # a link to a folder is not walked into, but git commits it: its target is scanned as a file's is
            links = [d for d in dirs if os.path.islink(os.path.join(root, d))]
            out.extend(Path(root) / name for name in sorted(files + links))
    return out


PROJECT_FREE = ("identifier",)
"""The classes `awb gate PATH` left out of a check run in a project folder (task GT, 2026-10-27): a log of our own
lab runs keeps its ids. A commit of a project runs no content check at all (INSIDE_KEPT). Of the rest, a heuristic
class in an internal file of the project only warns (`project_tiers`, B-122)."""


EXIT_FREE = frozenset(("identifier",))
"""The classes the exit check of a public repository does not report (B-087, the owner's word of 2026-11-25): an
id is never a finding. The exit keeps the registered names, secrets, private keys, tokens, home paths and the
blocklist."""

INSIDE_KEPT = frozenset(("attribution", "owner-date", "too-large", "local-licence"))
"""What a check inside still reports (a commit of a project, a build clone or the working copy of a public
repository, the deploy): a co-author line that names an assistant, an owner item without a date and a text over the
size limit. No name, secret, key, token, path or id is looked for there; the exit checks them at the push."""


def project_tiers(findings: list[Finding]) -> tuple[list[Finding], list[Finding]]:
    """(blocking, warnings) of the findings of `awb gate PATH` in a project folder (B-122, awb/checktier.py): a
    heuristic class (a candidate, any class without a register behind it) in an internal file of its project only
    warns; the register, blocklist and secret classes and every finding outside the internal files block."""
    from awb import checktier

    block: list[Finding] = []
    warn: list[Finding] = []
    for f in findings:
        where = checktier.project_of(f.file) if checktier.heuristic(f.cls) else None
        (warn if where is not None and checktier.tier(f.cls, where[1]) == checktier.WARN else block).append(f)
    return block, warn


def in_project(where: Path) -> bool:
    """True when `where` lies in a Workbench project folder: a folder named by a project code with a SCOPE.md."""
    from awb import codes

    try:
        d = Path(os.path.realpath(where))
    except (OSError, ValueError):
        return False
    for c in (d, *d.parents):
        try:
            if codes.is_project_code(c.name) and pathcheck.is_file(c / "SCOPE.md"):
                return True
        except OSError:
            return False
    return False


def main(argv: list[str] | None = None) -> int:
    """`awb gate [--staged] [--pushed [--remote NAME]] [--message FILE] [--selftest] [--register PATH]
    [--repo PATH] [PATH...]`. With `awb gate --install [--kb] [--force] [--repo PATH]` it writes the commit,
    commit-msg and push hooks of another repository.

    Prints `cls  file:line` per finding. Exit 0 clean, 1 on findings or a failed selftest, 2 on an error.
    """
    from awb.cli import SafeParser

    ap = SafeParser(
        prog="awb gate",
        description="Refuse names, secrets, home paths, blocked words and ids (a push and a project folder report no id). "
                    "Prints class and file:line only.",
    )
    ap.add_argument("--staged", action="store_true", help="scan the staged content; new owner items in project OPEN.md need an ISO date")
    ap.add_argument("--pushed", action="store_true",
                    help="scan every file of every commit a push carries (the pre-push lines on standard input)")
    ap.add_argument("--remote", default=None,
                    help="with --pushed: the remote the push goes to (a new branch is new against it only)")
    ap.add_argument("--message", type=Path, default=None,
                    help="scan a commit message file (the commit-msg hook gives it)")
    ap.add_argument("--strip-attribution", action="store_true",
                    help="with --message: take a co-author or generator line naming Claude out of the message "
                         "file first instead of refusing it (the commit-msg hook of a project does the same itself)")
    ap.add_argument("--inside", action="store_true",
                    help="with --staged or --message: run no content check (a build clone, the working copy of a "
                         "public repository: its push is checked). A project folder is inside without the flag")
    ap.add_argument("--exit", action="store_true", dest="exit_check",
                    help="with --message: the exit check of a text that goes public (names, secrets, keys, tokens, "
                         "paths, the blocklist; no id), also in a project folder (awb pr take)")
    ap.add_argument("--selftest", action="store_true", help="prove that every class can be found")
    ap.add_argument("--register", type=Path, default=None, help="register file (default: the vault register)")
    ap.add_argument("--no-register", action="store_true",
                    help="run without a register: every class but name is checked")
    ap.add_argument("--repo", type=Path, default=None,
                    help="repository for --staged and --install (default: the current one)")
    ap.add_argument("--install", action="store_true",
                    help="write the commit hook of the repository: self-test first, then --staged")
    ap.add_argument("--kb", action="store_true", help="with --install: also run awb kb verify --staged")
    ap.add_argument("--check-hooks", action="store_true",
                    help="compare the three hooks of the repository (--repo, with --kb the ones of the knowledge "
                         "base) with the ones this release writes: exit 0 the same, 1 with one line per hook")
    ap.add_argument("--force", action="store_true", help="with --install: replace a hook of another tool")
    ap.add_argument("paths", nargs="*", type=Path)
    try:
        args = ap.parse_args(argv)
    except SystemExit as exc:
        return exc.code if isinstance(exc.code, int) else 2
    if args.install:
        try:
            hook = install_hook(args.repo if args.repo is not None else Path.cwd(), kb=args.kb, force=args.force)
        except GateError as err:
            print("awb gate: %s" % err, file=sys.stderr)
            return 2
        print("awb gate: the commit hook is installed: %s" % hook)
        return 0
    if args.check_hooks:
        try:
            problems = check_hooks(args.repo if args.repo is not None else Path.cwd(), kb=args.kb)
        except GateError as err:
            print("awb gate: %s" % err, file=sys.stderr)
            return 2
        for line in problems:
            print("awb gate: %s" % line)
        if not problems:
            print("awb gate: the three hooks are the ones of this release")
        return 1 if problems else 0
    if not (args.staged or args.pushed or args.message or args.selftest or args.paths):
        # tcp-bytg ask 7 of 2026-11-21: the project rules say "awb gate before every commit"; inside a repository
        # the plain call is the check of what that commit takes
        try:
            _toplevel(args.repo if args.repo is not None else Path.cwd())
        except GateError:
            print("awb gate: give --staged, --pushed, --message FILE, --selftest, --install or at least one path",
                  file=sys.stderr)
            return 2
        print("awb gate: no argument: checking the staged files (--staged)", file=sys.stderr)
        args.staged = True
    updates = parse_push_lines(sys.stdin.read()) if args.pushed else []

    register_path = args.register
    if register_path is None:
        from awb import config

        register_path = config.paths().register

    if args.selftest:
        failures = selftest(register_path)
        for f in failures:
            print("selftest failed: %s" % f)
        if failures:
            return 1
        print("selftest passed: %d cases" % (len(_selftest_cases()) + 3))
        if not (args.staged or args.pushed or args.message or args.paths):
            return 0

    findings: list[Finding] = []
    warnings: list[Finding] = []
    here = args.repo if args.repo is not None else Path.cwd()
    # a commit inside (a project, an ask project, a build clone, the working copy of a public repository) runs no
    # content check; the exit checks (a push, a merge message) do (B-087)
    inside = (args.staged or args.message is not None) and not args.paths and not args.pushed \
        and not args.exit_check and (args.inside or in_project(here))
    try:
        if args.no_register or inside:
            register_path = None
        elif check.register_source(Path(register_path))[0] == check.MISSING:
            print("awb gate: no register found, names cannot be checked; give --register PATH or --no-register "
                  "to run without the name class", file=sys.stderr)
            return 2
        matcher = _load_matcher(register_path, rate_wait=RATE_WAIT)
        if isinstance(matcher, check.RemoteCheck):
            matcher.ping()
        if args.staged:
            findings.extend(_scan_staged(here, matcher, inside))
        if args.pushed:
            memory = CleanMemory(memory_file(), memory_mark(matcher, register_path))
            findings.extend(_scan_pushed(here, updates, matcher, args.remote or None, memory))
            memory.save(memory_mark(matcher, register_path))
        if args.message:
            if args.strip_attribution:
                stripped = strip_attribution(args.message)
                if stripped:
                    print(STRIPPED_LINE % stripped, file=sys.stderr)
            findings.extend(scan_message(args.message, matcher, inside))
        if args.paths:
            findings.extend(_scan_paths(_expand(args.paths), matcher))
        if inside:
            findings = [f for f in findings if f.cls in INSIDE_KEPT]
        elif args.paths and not (args.staged or args.pushed or args.message):
            if in_project(here):
                findings, warnings = project_tiers([f for f in findings if f.cls not in PROJECT_FREE])
        else:
            findings = [f for f in findings if f.cls not in EXIT_FREE]
        lines = ["%s  %s:%d" % (f.cls, withheld_path(masked_path(f.file, matcher)), f.line) for f in findings]
    except (GateError, register.RegisterError) as err:   # check.CheckUnavailable is a RegisterError
        print("awb gate: %s" % err, file=sys.stderr)
        return 2
    for line in lines:
        print(line)
    for f in warnings:
        print("awb gate: warning, nothing blocks for it: %s  %s:%d" % (
            f.cls, withheld_path(masked_path(f.file, matcher)), f.line), file=sys.stderr)
    if findings and (args.staged or args.pushed or args.message):
        # a block of the commit gate counts for the weekly line of the learning (awb/fplearn.py): classes alone
        from awb import fplearn

        fplearn.record("gate", extra=dict(Counter(f.cls for f in findings)))
    if any(f.cls == "too-large" for f in findings):
        from awb import lablog

        print("awb gate: " + TOO_LARGE_HINT % (TEXT_LIMIT >> 20, lablog.LIMIT >> 20), file=sys.stderr)
    if any(f.cls.startswith("candidate-") for f in findings):
        from awb import intake

        print("awb gate: a candidate is a name-shaped word the register does not know; %s" % intake.REWORD_HINT,
              file=sys.stderr)
    return 1 if findings else 0


if __name__ == "__main__":
    sys.exit(main())
