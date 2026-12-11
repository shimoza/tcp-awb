"""Check a text or a file for registered names and structured data.

`check_text` normalises the text, finds the active register forms with `matcher.Matcher` and the structured
data with `patterns.find_structured` and returns the public view of every hit: start, length and class,
with positions in the normalised text. A structured hit that lies wholly inside a name hit is left out, so
a registered domain is reported once as a name and not a second time as a URL.

`check_file` reads a text file directly, with what hides behind base64 and hex blocks appended (a code file,
.tf, .py, .yaml and the like, in the code view of `patterns` when the caller asks for it); an html
file is checked raw and as stripped text. Any other kind (office, pdf, mail, archive) goes through
`awb.extract.extract` when that package is present. Its detect text is checked, with the detect text of
archive members and mail attachments appended in order. Its raw parts (`scan_text`) are checked for
registered forms. A file that cannot be read as text, whose extraction is not `ok` or that was not read in
full (a limit, an encrypted member, an embedded object) also gets one record of class `opaque` (start 0,
length 0): a check never calls a file clean that it could not read. The file name is checked too: a
registered form in it gives one record of class `path` (start 0, length 0).

`screen` is the one text screen of the five doors that check a text before it leaves or is shown (the Ask
question, the project chat, the working copy of a material, the project read API, the owner status): the classes
of `check_text` plus the gate's secret, private key, token and home path detectors; a door chooses where its names
come from, what it lets pass and whether it masks (INTERFACES.md, "One text screen").

Tiers (B-122, awb/checktier.py): the command line reads every hit with `tiered`. The register, blocklist and secret
classes and `opaque` block; a heuristic class warns in an internal file of a project and blocks everywhere else; a
short registered form glued into an identifier or in the runs of a binary warns; a heuristic hit whose fingerprint
the project keeps (`awb check ignore`, `awb check baseline`) is silent. A warning is a JSON line with "tier": "warn"
(and "reason" for a short form); the exit is 0 when only warnings remain. `check_text`, `check_file` and `screen`
give every hit as before: `awb xchg put`, the hooks and the doors block on each.

Nothing here prints, logs or raises with a matched value, a register form or a code. The command line prints
JSON lines with file, start, length and class only. It prints a path only when the path carries no
registered form, else "file N" (N counts the arguments). It exits 2 when there is no register, unless
--no-register says that a check of structured data alone is wanted.

Where the names come from. A readable register is used here, as it always was; a folder that is readable but
holds no register at all (neither register.tsv nor register.tsv.gpg) is an empty register. In every other
case (no register path, a register this user cannot read, an encrypted register) the check goes to the vault
daemon over the check socket (`config.paths().check_socket`, `awb.vault_client.check_remote`). When that fails too,
`CheckUnavailable` is raised: the check fails closed and never calls a text clean that it could not check.
The command line then exits 2 with "name check unavailable: vault locked" or "...: no vault daemon" and
prints no hit list at all.

A transient answer of the daemon (its rate limit, every scan slot busy, a reload that hands it over, a connection it
closed before it answered) is tried again TRANSIENT_DELAYS seconds apart, a few seconds in all; when it still fails
the message says which of them it was. A locked vault, a refused user and no daemon at all are not tried again.
"""
from __future__ import annotations

import argparse
import json
import os
import re
import sys
import time
from collections import Counter
from pathlib import Path
from typing import NamedTuple

from awb import normalize, patterns, register
from awb.matcher import Matcher, Span, public

OPAQUE = "opaque"
"""Class of the record for a file that could not be read as text."""
PATH = "path"
"""Class of the record for a file whose name carries a registered form."""

_SNIFF_BYTES = 8192
_BINARY_MAGIC = (
    b"%PDF",
    b"PK\x03\x04",
    b"PK\x05\x06",
    b"PK\x07\x08",
    b"\xd0\xcf\x11\xe0",
    b"\x89PNG",
    b"\xff\xd8\xff",
    b"GIF87a",
    b"GIF89a",
    b"\x1f\x8b",
    b"BZh",
    b"\xfd7zXZ\x00",
)
_PLAIN_KINDS = ("text", "html", "csv", "json")


class CheckUnavailable(register.RegisterError):
    """The name check cannot run: the register is not readable here and the vault daemon did not answer, or
    answered that the vault is locked. A RegisterError, so that every caller that refuses on a register it
    cannot read refuses here too. The message carries no value. `since` is the lock time the daemon gave with a
    locked answer (vault.SINCE_FORMAT), else None."""

    def __init__(self, *args, since: str | None = None):
        super().__init__(*args)
        self.since = since


class CheckRateLimited(CheckUnavailable):
    """The vault daemon refused the check because this user sent too many requests in the last minute. It passes
    within a minute; a hook waits a little and then refuses instead of passing a text unchecked."""


LOCAL = "local"
MISSING = "missing"
REMOTE = "remote"

RATE_WAIT = 90.0
"""Seconds a command line run waits and retries when the vault daemon answers with its rate limit."""
TRANSIENT_DELAYS = (0.2, 0.5, 1.0, 2.0)
"""Seconds between the tries of a check whose answer was transient (a rate or busy answer, a reload, a dropped
connection): four more tries in under four seconds, so a short burst of other checks of the same user never fails a
command and a real outage is still said at once."""


def _exists(path: Path) -> bool | None:
    """True, False or None when it cannot be seen."""
    try:
        os.stat(path)
        return True
    except FileNotFoundError:
        return False
    except OSError:
        return None


def register_source(register_path: Path | None) -> tuple[str, list[register.Entry] | None]:
    """Where the name class comes from: (LOCAL, entries) for a readable register, (MISSING, None) for a folder
    that this user can read and that holds no register at all, (REMOTE, None) for everything else: no path, a
    register this user cannot read, an encrypted register. A readable but broken register raises RegisterError."""
    if register_path is None:
        return REMOTE, None
    path = Path(register_path)
    try:
        data = path.read_bytes()
    except FileNotFoundError:
        if _exists(register.encrypted_path(path)) is False and path.parent.is_dir() \
                and os.access(path.parent, os.R_OK | os.X_OK):
            return MISSING, None
        return REMOTE, None
    except OSError:
        return REMOTE, None
    return LOCAL, register.parse(data)


class LocalCheck:
    """The check over a register read here, with the learned allow list of its vault (awb/fplearn.py)."""

    def __init__(self, matcher: Matcher, allow: frozenset = frozenset()):
        self.matcher = matcher
        self.allow = allow

    def scan(self, text: str) -> list[dict]:
        return _scan(text, self.matcher, self.allow)

    def name_spans(self, text: str) -> list[Span]:
        """Name hits of `text`, positions in its normalised form."""
        return self.matcher.find(normalize.normalize(text).text)


class RemoteCheck:
    """The check of the vault daemon over the check socket. Every failure is CheckUnavailable."""

    def __init__(self, sock: Path, rate_wait: float = 0.0):
        self.sock = Path(sock)
        self.rate_wait = rate_wait

    def ping(self) -> str:
        """The daemon's state. Raises CheckUnavailable when there is no daemon or the vault is locked."""
        from awb import vault_client

        try:
            state = vault_client.ping(self.sock)
        except vault_client.VaultRateLimited as err:
            raise CheckRateLimited(_reason(err)) from None
        except vault_client.VaultError as err:
            raise CheckUnavailable(_reason(err)) from None
        if state == "locked":
            raise CheckUnavailable("name check unavailable: vault locked")
        return state

    def scan(self, text: str) -> list[dict]:
        from awb import vault_client

        deadline = time.monotonic() + self.rate_wait
        delays = list(TRANSIENT_DELAYS)
        tries = 0
        while True:
            tries += 1
            try:
                return vault_client.check_remote(text, self.sock)
            except vault_client.VaultRateLimited as err:
                if delays:
                    time.sleep(delays.pop(0))
                    continue
                if time.monotonic() + 1.0 > deadline:
                    raise CheckRateLimited(_reason(err, tries)) from None
                time.sleep(1.0)
            except (vault_client.VaultBusy, vault_client.VaultDropped) as err:
                if delays:
                    time.sleep(delays.pop(0))
                    continue
                raise CheckUnavailable(_reason(err, tries)) from None
            except vault_client.VaultError as err:
                raise CheckUnavailable(_reason(err), since=getattr(err, "since", None)) from None

    def name_spans(self, text: str) -> list[Span]:
        """Name hits of `text` as the daemon found them, positions in the normalised form of `text`."""
        return [Span(h["start"], h["start"] + h["length"], "name") for h in self.scan(text) if h["cls"] == "name"]


def _reason(err: Exception, tries: int = 1) -> str:
    from awb import vault_client

    after = " (%d tries)" % tries if tries > 1 else ""
    if isinstance(err, vault_client.VaultLocked):
        return "name check unavailable: vault locked"
    if isinstance(err, vault_client.VaultRateLimited):
        return ("name check unavailable: rate limit of the vault daemon (too many checks of this user at once)%s, "
                "try again in a minute" % after)
    if isinstance(err, vault_client.VaultBusy):
        return "name check unavailable: the vault daemon is reloading%s, try again in a minute" % after
    if isinstance(err, vault_client.VaultDropped):
        return ("name check unavailable: the vault daemon closed the connection before it answered (a reload or too "
                "many open checks of this user)%s, try again in a minute" % after)
    return "name check unavailable: %s" % err


def remote_socket() -> Path:
    from awb import config

    return config.paths().check_socket


def checker(register_path: Path | None, rate_wait: float = 0.0) -> LocalCheck | RemoteCheck:
    """A LocalCheck over a readable register (an empty one when the folder holds no register at all), else a
    RemoteCheck over the check socket of the vault daemon."""
    kind, entries = register_source(register_path)
    if kind == LOCAL:
        return LocalCheck(Matcher(register.forms_for_matching(entries)), _allow_of(register_path))
    if kind == MISSING:
        return LocalCheck(Matcher([]), _allow_of(register_path))
    return RemoteCheck(remote_socket(), rate_wait)


def _allow_of(register_path: Path | None) -> frozenset:
    """The learned allow list of the vault the register lies in (awb/fplearn.py); empty when there is none."""
    from awb import fplearn

    return fplearn.load_allow(Path(register_path).parent) if register_path is not None else frozenset()


def _as_checker(obj) -> LocalCheck | RemoteCheck:
    return LocalCheck(obj) if isinstance(obj, Matcher) else obj


_OVERRIDE_RE = re.compile("[\u202d\u202e][^\n\u202c]*")
"""A bidi override (LRO, RLO) and what it governs, up to its pop or the end of the line: a viewer renders that
run reversed, so the check reads it reversed as well (the red team of the hooks, 2026-09-27)."""


def _bidi_views(text: str) -> list[str]:
    """The reversed text of every run under a bidi override in `text`; empty when there is none."""
    if "\u202e" not in text and "\u202d" not in text:
        return []
    return [m.group(0)[1:][::-1] for m in _OVERRIDE_RE.finditer(text) if len(m.group(0)) > 1]


def with_hidden_views(text: str) -> str:
    """`text` followed by the decoded text behind its base64 and hex blocks. Positions past the end of `text`
    belong to these views. (The reversed runs under a bidi override are read by `_scan` itself, on both sides
    of the daemon's socket.)"""
    decoded, _ = _base64_texts(text)
    extra = [b for b in decoded if b]
    if not extra:
        return text
    return text + "".join("\n\n" + v for v in extra)


def _scan(text: str, matcher: Matcher, allow: frozenset = frozenset()) -> list[dict]:
    """Name and structured hits of `text`, positions in its normalised form, public view only. A run under a
    bidi override is read reversed as well. A structured hit whose whole text is on the learned allow list `allow`
    for its class is left out (awb/fplearn.py: one exact string of a LEARNABLE class, never a name)."""
    views = _bidi_views(text)
    if views:
        text = text + "".join("\n\n" + v for v in views)
    n = normalize.normalize(text)
    names = matcher.find(n.text)
    spans: list[Span] = list(names)
    for s in patterns.find_structured(n.text):
        if any(a.start <= s.start and s.end <= a.end for a in names):
            continue
        spans.append(s)
    spans.sort(key=lambda s: (s.start, s.end))
    hits = public(spans)
    if allow:
        from awb import fplearn

        hits = [h for h in hits if not fplearn.allowed(h["cls"], n.text[h["start"]:h["start"] + h["length"]], allow)]
    return hits


def check_text(text: str, register_path: Path | None, entry: bool = False) -> list[dict]:
    """Every name and structured hit in `text` as {start, length, cls}, what hides behind a base64 or hex block
    and under a bidi override included (positions past the end of `text` point into those views). Local when
    the register is readable, else through the vault daemon. Raises RegisterError on a bad register and
    CheckUnavailable (a RegisterError) when the names cannot be checked at all. `entry` is the check of the entry
    of customer material (DMZ 1): an address, a host name and a web address (`patterns.ENTRY_KEPT`) are no hit;
    every other check reads every class."""
    hits = checker(register_path).scan(with_hidden_views(text))
    return patterns.entry_view(hits) if entry else hits


SECRET_CLASSES = ("secret", "private-key", "token", "homepath")
"""The pattern detectors of the gate a text screen runs besides the name check. They need no register."""

WITHHELD = "[withheld]"
"""What a masking screen writes in place of a hit."""


class Screened(NamedTuple):
    """What `screen` found. `found`: the classes of every hit, sorted, without the allowed ones. `text`: the
    normalised text; with `mask`, every hit replaced by WITHHELD, or None when a hit cannot be masked (a secret
    class, a hit behind an encoding or under a bidi override, a hit the second check still finds)."""
    text: str | None
    found: tuple[str, ...]


def _secret_classes(text: str) -> set[str]:
    """The SECRET_CLASSES of `text`, looked for as the gate's scan does: in the text as given, in its normalised
    form and in what its base64 and hex blocks decode to."""
    from awb import gate

    texts = [text]
    blocks = gate.extract_text.encoded_blocks(text)
    if blocks:
        texts.append("\n".join(decoded for _, decoded in blocks))
    found: set[str] = set()
    for t in texts:
        n = normalize.normalize(t).text
        found.update(cls for cls in SECRET_CLASSES
                     if gate.DETECTORS[cls](t) or (n != t and gate.DETECTORS[cls](n)))
    return found


def _masked(text: str, hits: list[dict]) -> str | None:
    """`text` with every hit replaced by WITHHELD, None when a hit lies past its end."""
    ranges = sorted((h["start"], h["start"] + h["length"]) for h in hits)
    if any(end > len(text) for _, end in ranges):
        return None
    merged: list[tuple[int, int]] = []
    for start, end in ranges:
        if merged and start <= merged[-1][1]:
            merged[-1] = (merged[-1][0], max(end, merged[-1][1]))
        else:
            merged.append((start, end))
    for start, end in reversed(merged):
        text = text[:start] + WITHHELD + text[end:]
    return text


def screen(text: str, names, mask: bool = False, allow: tuple[str, ...] = ()) -> Screened:
    """The one text screen of the doors (the table "One text screen" in INTERFACES.md). It finds registered
    names and structured data with `names` (a Matcher, a LocalCheck or a RemoteCheck), also behind base64 and
    hex blocks and under a bidi override, and the SECRET_CLASSES with the gate's detectors. A class in `allow`
    passes. A door refuses when `found` is not empty; with `mask` it shows `text` instead, or nothing when that
    is None. Raises what the name check raises (CheckUnavailable, RegisterError); the result carries no value."""
    names = _as_checker(names)
    normal = normalize.normalize(text).text
    hits = [h for h in names.scan(with_hidden_views(text)) if h["cls"] not in allow]
    secrets = _secret_classes(text) - set(allow)
    found = tuple(sorted({h["cls"] for h in hits} | secrets))
    if not mask:
        return Screened(normal, found)
    out = None if secrets else _masked(normal, hits)
    if out is not None and hits:
        again = [h for h in names.scan(with_hidden_views(out)) if h["cls"] not in allow]
        if again or _secret_classes(out) - set(allow):
            out = None
    return Screened(out, found)


def _opaque() -> dict:
    return {"start": 0, "length": 0, "cls": OPAQUE}


def _extract_module():
    """awb.extract when it is present, else None. Imported only when a file needs it."""
    try:
        from awb import extract as mod
    except ImportError:
        return None
    return mod


def _base64_texts(text: str) -> tuple[list[str], bool]:
    """What hides behind the base64 and hex blocks of `text` (decoded text, strings of binary payloads), when
    the text reader of awb.extract is present, and whether blocks were left undecoded at a limit."""
    try:
        from awb.extract.text import encoded_texts
    except ImportError:
        return [], False
    more: list = []
    out = encoded_texts(text, more=more)
    return out, bool(more)


def _plain_text(path: Path, data: bytes) -> tuple[str | None, bool]:
    """The text of a plain UTF-8 text file and whether encoded blocks were left undecoded at a limit. None
    when the file needs a reader or is binary."""
    head = data[:_SNIFF_BYTES]
    if b"\x00" in head or head.startswith(_BINARY_MAGIC):
        return None, False
    try:
        text = data.decode("utf-8-sig")
    except UnicodeDecodeError:
        return None, False
    mod = _extract_module()
    kind = "text"
    if mod is not None:
        try:
            kind = mod.sniff(path)
        except Exception:
            kind = "text"
        if kind not in _PLAIN_KINDS:
            # a mail file keeps encoded headers and bodies that only its reader decodes
            return None, False
    extra, more = _base64_texts(text)
    if kind == "html" or (mod is not None and _looks_html(text)):
        # the raw page shows a name split by tags to the matcher; the stripped text shows it as it renders
        extra.insert(0, _strip_html(text))
    if extra:
        text = text + "".join("\n\n" + b for b in extra if b)
    return text, more


def _looks_html(text: str) -> bool:
    try:
        from awb.extract.text import looks_html
    except ImportError:
        return False
    return looks_html(text[:4096])


def _strip_html(text: str) -> str:
    try:
        from awb.extract.text import strip_html
    except ImportError:
        return ""
    return strip_html(text)


def _flatten(ex, texts: list[str], raw: list[str], binary: list[str] | None = None) -> bool:
    """Append the detect text, the raw part text and the printable runs of binary parts (`scan_binary`, into
    `binary`, else into `raw`) of an extraction and its children, parent first. True if any was not read in full."""
    body = ex.detect_text or ex.text or ""
    if body:
        texts.append(body)
    if getattr(ex, "scan_text", ""):
        raw.append(ex.scan_text)
    if getattr(ex, "scan_binary", ""):
        (raw if binary is None else binary).append(ex.scan_binary)
    opaque = ex.state != "ok" or bool(ex.meta.get("incomplete"))
    for child in ex.children or []:
        opaque = _flatten(child, texts, raw, binary) or opaque
    return opaque


class FileView(NamedTuple):
    """The hits of a file with the normalised texts their positions point into: `parts` are (offset, text, binary),
    one for a text file, the detect text, the raw parts and the binary runs of an extracted one. Used for the
    fingerprints and the short form rule of awb/checktier.py; never printed."""
    hits: list[dict]
    parts: tuple = ()

    def _part(self, h: dict):
        found = None
        for offset, text, binary in self.parts:
            if offset <= h["start"]:
                found = (offset, text, binary)
        return found

    def value(self, h: dict) -> str | None:
        """The text of hit `h`, None when its record has no length or it lies outside every part."""
        part = self._part(h)
        if part is None or h["length"] <= 0:
            return None
        offset, text, _ = part
        start = h["start"] - offset
        return text[start:start + h["length"]] if start + h["length"] <= len(text) else None

    def weak(self, h: dict) -> bool:
        """`h` is a weak name hit (checktier.weak_name): a short form glued into an identifier or in a binary run."""
        from awb import checktier

        part = self._part(h)
        if h.get("cls") != "name" or part is None:
            return False
        offset, text, binary = part
        return checktier.weak_name(text, h["start"] - offset, h["length"], binary)


def _view_of(text: str) -> str:
    """The normalised text a scan of `text` reads (its runs under a bidi override appended, as `_scan` does)."""
    views = _bidi_views(text)
    return normalize.normalize(text + "".join("\n\n" + v for v in views)).text


def _extracted_view(path: Path, names) -> FileView:
    mod = _extract_module()
    if mod is None:
        return FileView([_opaque()])
    ex = mod.extract(path)
    texts: list[str] = []
    raw: list[str] = []
    binary: list[str] = []
    opaque = _flatten(ex, texts, raw, binary)
    joined = "\n\n".join(texts)
    hits = names.scan(joined) if texts else []
    parts = [(0, _view_of(joined), False)] if texts else []
    # raw parts and binary runs are checked for registered forms only; positions continue after the detect text
    offset = len(normalize.normalize(joined).text) + 2 if texts else 0
    for chunks, noise in ((raw, False), (binary, True)):
        if not chunks:
            continue
        rawtext = "\n\n".join(chunks)
        hits.extend({"start": offset + s.start, "length": s.end - s.start, "cls": s.cls}
                    for s in names.name_spans(rawtext))
        view = normalize.normalize(rawtext).text
        parts.append((offset, view, noise))
        offset += len(view) + 2
    if opaque or not texts:
        hits.insert(0, _opaque())
    return FileView(hits, tuple(parts))


def _check_extracted(path: Path, names) -> list[dict]:
    return _extracted_view(path, names).hits


def code_view(text: str, hits: list[dict]) -> list[dict]:
    """`hits` of `text` (as a scan returns them, local or from the daemon) with the url and bic hits the code view of
    `patterns.code_url_kept` and `patterns.code_bic_kept` does not keep taken out. Positions point into the
    normalised text the scan read."""
    if not any(h.get("cls") in ("url", "bic") for h in hits):
        return hits
    views = _bidi_views(text)
    n = normalize.normalize(text + "".join("\n\n" + v for v in views)).text
    return [h for h in hits if (h.get("cls") != "url"
                                or patterns.code_url_kept(n, h["start"], h["start"] + h["length"]))
            and (h.get("cls") != "bic" or patterns.code_bic_kept(n, h["start"]))]


def _file_view(path: Path, matcher, code: bool = False) -> FileView:
    """The hits of `_check_file` with the normalised text they point into."""
    names = _as_checker(matcher)
    path = Path(path)
    data = path.read_bytes()
    text, more = _plain_text(path, data)
    if text is not None:
        hits = names.scan(text)
        if code and patterns.is_code_file(path):
            hits = code_view(text, hits)
        if more:
            # encoded blocks past the limit were not decoded: a file not read in full is never called clean
            hits.append(_opaque())
        return FileView(hits, ((0, _view_of(text), False),))
    return _extracted_view(path, names)


def _check_file(path: Path, matcher, code: bool = False) -> list[dict]:
    return _file_view(path, matcher, code).hits


def _path_hits(path: Path, matcher) -> list[dict]:
    """One `path` record when the file name carries a registered form."""
    names = _as_checker(matcher)
    name = Path(path).name
    hit = names.name_spans(name) or any(names.name_spans(v) for v in _bidi_views(name))
    return [{"start": 0, "length": 0, "cls": PATH}] if hit else []


def check_file(path: Path, register_path: Path | None, code: bool = False, entry: bool = False) -> list[dict]:
    """Every hit in the file as {start, length, cls}, a `path` record first when its name carries a registered
    form. An OSError of the read is raised to the caller, CheckUnavailable when names cannot be checked. `code`
    reads a file with a suffix of `patterns.CODE_SUFFIXES` in the code view (`awb check`, `awb xchg put`): a
    dotted reference there is not a web address; names, mails and every other class stay. `entry` reads the file as the
    entry of customer material does (see `check_text`)."""
    names = checker(register_path)
    hits = _check_file(Path(path), names, code)
    return _path_hits(path, names) + (patterns.entry_view(hits) if entry else hits)


def printable_path(path, index: int, matcher) -> str:
    """The path as given when it carries no registered form, else "file N". `matcher` is a Matcher, a
    LocalCheck or a RemoteCheck."""
    return "file %d" % index if _as_checker(matcher).name_spans(str(path)) else str(path)


def _learning_command(argv: list[str]) -> int:
    """`awb check learn` and `awb check allow`: the owner's command module awb/fplearn_cmd.py, loaded by name so that
    no unit imports it (deploy.DYNAMIC)."""
    import importlib

    return importlib.import_module("awb.fplearn_cmd").main(argv)


def _record(path: Path, found: list[dict]) -> None:
    """Record a block of `awb check` for the learning (awb/fplearn.py): the text of a plain text file goes with its
    hits, any other file gives its classes alone."""
    from awb import fplearn

    try:
        text, _ = _plain_text(Path(path), Path(path).read_bytes())
    except OSError:
        text = None
    hits = [h for h in found if h["length"] > 0] if text is not None else []
    extra = dict(Counter(h["cls"] for h in found if text is None or h["length"] <= 0))
    fplearn.record("check", text, hits, extra)


def tiered(f: Path, view: FileView) -> list[tuple[dict, str, str | None]]:
    """(hit, tier, reason) of every hit of the file `f` (awb/checktier.py): a hit of an ALWAYS class blocks, a weak
    short form warns with its reason line, a heuristic class warns in an internal project file, is silent when its
    fingerprint is in the project's ignore file and blocks everywhere else."""
    from awb import checktier

    where = checktier.project_of(f)
    root, rel = where if where is not None else (None, None)
    known = checktier.ignores(root) if root is not None else frozenset()
    out = []
    for h in view.hits:
        weak = view.weak(h)
        ignored = False
        if known and checktier.heuristic(h["cls"]):
            value = view.value(h)
            ignored = value is not None and checktier.fingerprint(root.name, rel, h["cls"], value) in known
        out.append((h, checktier.tier(h["cls"], rel, weak, ignored), checktier.SHORT_REASON if weak else None))
    return out


def _names_for(register_path: Path | None, no_register: bool):
    """The name check of a command line run; prints why and returns None when there is no register."""
    if no_register:
        return LocalCheck(Matcher([]))
    kind, _ = register_source(register_path)
    if kind == MISSING:
        print("awb check: no register found, names cannot be checked; give --register PATH or "
              "--no-register for structured data only", file=sys.stderr)
        return None
    names = checker(register_path, rate_wait=RATE_WAIT)
    if isinstance(names, RemoteCheck):
        names.ping()
    return names


def _ignore_command(argv: list[str]) -> int:
    """`awb check ignore FILE:POS --reason TEXT`, `awb check ignore --list [DIR]` and, for the owner on the vault
    side, `awb check ignore --picture CUST FILEID N --reason TEXT --owner-word TEXT` (awb/checktier.py)."""
    from awb import checktier, config
    from awb.cli import SafeParser

    ap = SafeParser(prog="awb check ignore", description="Silence one heuristic finding of a project by its "
                                                         "fingerprint, with a reason. Never a value.")
    ap.add_argument("target", nargs="?", default=None, metavar="FILE:POS",
                    help="the file and the start awb check printed for the finding")
    ap.add_argument("--reason", default=None, help="why the finding is no finding")
    ap.add_argument("--list", action="store_true", help="the fingerprints of the project: class, date and reason")
    ap.add_argument("--picture", nargs=3, default=None, metavar=("CUST", "FILEID", "N"),
                    help="the owner accepts one held picture by its hash (awb images release)")
    ap.add_argument("--owner-word", default=None, metavar="TEXT",
                    help="the owner's word: needed for a picture, whose hits are registered forms")
    ap.add_argument("--register", type=Path, default=None, help=argparse.SUPPRESS)
    try:
        args = ap.parse_args(argv)
    except SystemExit as exc:
        return exc.code if isinstance(exc.code, int) else 2
    try:
        if args.picture is not None:
            from awb import images

            cust, file_id, n = args.picture
            if not n.isdigit() or args.reason is None:
                print("awb check ignore: give --picture CUST FILEID N with a picture number and --reason TEXT",
                      file=sys.stderr)
                return 2
            try:
                print(images.accept(config.paths(), cust, file_id, int(n), args.reason, args.owner_word))
            except images.ImageError as err:
                print("awb check ignore: %s" % err, file=sys.stderr)
                return 1
            return 0
        if args.list:
            where = checktier.project_of(Path(args.target or ".").resolve() / "x")
            if where is None:
                print("awb check ignore: run it in a project folder", file=sys.stderr)
                return 2
            rows = checktier.read_rows(where[0] / checktier.IGNORE_FILE)
            for r in rows:
                print("%s  %s  %s" % (r["date"], r["cls"], r["reason"]))
            print("awb check ignore: %d fingerprint(s) in %s" % (len(rows), checktier.IGNORE_FILE))
            return 0
        if not args.target or args.reason is None:
            print("awb check ignore: give FILE:POS and --reason TEXT, or --list", file=sys.stderr)
            return 2
        reason = checktier.clean_reason(args.reason)
        name, _, pos = args.target.rpartition(":")
        if not name or not pos.isdigit():
            print("awb check ignore: give the finding as FILE:POS, the start awb check printed", file=sys.stderr)
            return 2
        f = Path(name)
        where = checktier.project_of(f)
        if where is None or not f.is_file():
            print("awb check ignore: the file is no readable file of a project folder", file=sys.stderr)
            return 2
        register_path = args.register if args.register is not None else config.paths().register
        names = _names_for(register_path, False)
        if names is None:
            return 2
        if screen(reason, names, allow=("ip", "url")).found:
            print("awb check ignore: the reason carries a name or data; write it in codes", file=sys.stderr)
            return 1
        view = _file_view(f, names, code=True)
        hits = [h for h in view.hits if h["start"] == int(pos) and h["length"] > 0]
        if not hits:
            print("awb check ignore: no finding starts at %s in that file" % pos, file=sys.stderr)
            return 1
        refused = sorted({h["cls"] for h in hits if not checktier.heuristic(h["cls"])})
        if refused:
            print("awb check ignore: refused, the class %s is not ignorable (register, blocklist and secret classes "
                  "always block)" % ", ".join(refused), file=sys.stderr)
            return 1
        root, rel = where
        rows = [(checktier.fingerprint(root.name, rel, h["cls"], view.value(h) or ""), h["cls"], checktier.today(),
                 reason) for h in hits if view.value(h) is not None]
        added = checktier.append_rows(root / checktier.IGNORE_FILE, rows)
        print("awb check ignore: %d fingerprint(s) added (%s), %s" % (
            added, ", ".join(sorted({r[1] for r in rows})), "the finding is silent now" if added else "it was there"))
        return 0
    except checktier.TierError as err:
        print("awb check ignore: %s" % err, file=sys.stderr)
        return 1
    except register.RegisterError as err:
        print("awb check ignore: %s" % err, file=sys.stderr)
        return 2
    except OSError as err:
        print("awb check ignore: %s (operating system error)" % type(err).__name__, file=sys.stderr)
        return 2


BASELINE_SKIP = frozenset((".git", ".awb", ".venv", "venv", "__pycache__", "node_modules", ".terraform", ".claude"))


def project_files(root: Path) -> list[Path]:
    """Every regular file of a project, version control, tool folders and links left out."""
    out: list[Path] = []
    for folder, dirs, files in os.walk(root):
        dirs[:] = sorted(d for d in dirs if d not in BASELINE_SKIP and not os.path.islink(os.path.join(folder, d)))
        out.extend(Path(folder) / n for n in sorted(files) if not os.path.islink(os.path.join(folder, n)))
    return out


def _baseline_command(argv: list[str]) -> int:
    """`awb check baseline [DIR]`: the heuristic findings of the project now, once, as fingerprints with the reason
    checktier.BASELINE_REASON. A second run adds nothing."""
    from awb import checktier, config
    from awb.cli import SafeParser

    ap = SafeParser(prog="awb check baseline", description="Record the heuristic findings of a project once as "
                                                           "fingerprints. Never a value.")
    ap.add_argument("folder", nargs="?", default=".", metavar="DIR", help="the project folder (default: here)")
    ap.add_argument("--register", type=Path, default=None, help=argparse.SUPPRESS)
    try:
        args = ap.parse_args(argv)
    except SystemExit as exc:
        return exc.code if isinstance(exc.code, int) else 2
    where = checktier.project_of(Path(args.folder).resolve() / "x")
    if where is None:
        print("awb check baseline: run it in a project folder", file=sys.stderr)
        return 2
    root = where[0]
    path = root / checktier.IGNORE_FILE
    try:
        if any(r["reason"] == checktier.BASELINE_REASON for r in checktier.read_rows(path)):
            print("awb check baseline: the baseline of %s is recorded already" % root.name)
            return 0
        names = _names_for(args.register if args.register is not None else config.paths().register, False)
        if names is None:
            return 2
        rows, unread = [], 0
        for f in project_files(root):
            try:
                view = _file_view(f, names, code=True)
            except OSError:
                unread += 1
                continue
            rel = f.relative_to(root).as_posix()
            for h in view.hits:
                value = view.value(h)
                if checktier.heuristic(h["cls"]) and value is not None:
                    rows.append((checktier.fingerprint(root.name, rel, h["cls"], value), h["cls"], checktier.today(),
                                 checktier.BASELINE_REASON))
        added = checktier.append_rows(path, rows)
        if not added:
            # the mark that the baseline ran, so that it runs once: no fingerprint matches it
            checktier.append_rows(path, [(checktier.BASELINE_MARK, "baseline", checktier.today(),
                                          checktier.BASELINE_REASON)])
        print("awb check baseline: %d heuristic finding(s) of %s recorded as fingerprints (%s)%s"
              % (added, root.name, ", ".join("%s %d" % kv for kv in sorted(Counter(r[1] for r in rows).items()))
                 or "none", ", %d file(s) not readable" % unread if unread else ""))
        return 0
    except checktier.TierError as err:
        print("awb check baseline: %s" % err, file=sys.stderr)
        return 1
    except register.RegisterError as err:
        print("awb check baseline: %s" % err, file=sys.stderr)
        return 2
    except OSError as err:
        print("awb check baseline: %s (operating system error)" % type(err).__name__, file=sys.stderr)
        return 2


def main(argv: list[str] | None = None) -> int:
    """`awb check [--register PATH] [--no-register] FILE...`. Exit 0 when nothing blocks (warnings may be printed),
    1 when a finding blocks, 2 on an error. `awb check learn` and `awb check allow WORD|--list` are the learning of
    awb/fplearn.py; `awb check ignore` and `awb check baseline` the fingerprints of awb/checktier.py."""
    from awb.cli import SafeParser

    argv = sys.argv[1:] if argv is None else argv
    if argv and argv[0] in ("learn", "allow"):
        return _learning_command(list(argv))
    if argv and argv[0] == "ignore":
        return _ignore_command(list(argv[1:]))
    if argv and argv[0] == "baseline":
        return _baseline_command(list(argv[1:]))

    ap = SafeParser(
        prog="awb check",
        description="Check files for registered names and structured data. Prints positions and classes only.",
    )
    ap.add_argument("--register", type=Path, default=None, help="register file (default: the vault register)")
    ap.add_argument("--no-register", action="store_true",
                    help="run without a register: structured data only, names are not checked")
    ap.add_argument("files", nargs="+", type=Path)
    try:
        args = ap.parse_args(argv)
    except SystemExit as exc:
        return exc.code if isinstance(exc.code, int) else 2

    register_path = args.register
    if register_path is None:
        from awb import config

        register_path = config.paths().register
    try:
        names = _names_for(register_path, args.no_register)
        if names is None:
            return 2
        # nothing is printed before every file is checked: an unavailable check prints no hit list at all
        out: list[str] = []
        err_lines: list[str] = []
        hits = warned = 0
        for i, f in enumerate(args.files, start=1):
            shown = printable_path(f, i, names)
            if not f.is_file():
                err_lines.append("awb check: %s is not a readable file" % shown)
                continue
            try:
                view = _file_view(f, names, code=True)
                view = view._replace(hits=_path_hits(f, names) + view.hits)
            except OSError as err:
                err_lines.append("awb check: %s cannot be read (%s)" % (shown, type(err).__name__))
                continue
            found = []
            for h, tier, reason in tiered(f, view):
                record = {"file": shown, "start": h["start"], "length": h["length"], "cls": h["cls"]}
                if tier == "silent":
                    continue
                if tier == "warn":
                    # a warning: file, position and class (and the reason line of a short form), never the value
                    record["tier"] = "warn"
                    if reason:
                        record["reason"] = reason
                    warned += 1
                else:
                    found.append(h)
                out.append(json.dumps(record))
            hits += len(found)
            if found and not args.no_register:
                _record(f, found)
    except register.RegisterError as err:   # CheckUnavailable included
        print("awb check: %s" % err, file=sys.stderr)
        return 2
    for line in out:
        print(line)
    for line in err_lines:
        print(line, file=sys.stderr)
    if warned:
        print("awb check: %d warning(s) of a heuristic class or a short form, nothing blocks for them; a false one: "
              "awb check ignore FILE:POS --reason TEXT" % warned, file=sys.stderr)
    if err_lines:
        return 2
    return 1 if hits else 0


if __name__ == "__main__":
    sys.exit(main())
