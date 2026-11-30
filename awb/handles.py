"""Bucket handles: one identifier of a customer that carries a registered name, written as a fixed token
(the owner's word of 2026-11-30, asks 2026-11-30-tcp-bytg-3 and -4).

A bucket of a customer tenant may carry the customer's name in its own name. Without a handle every text that holds
it is a name finding: a paste is refused, a session cannot write it and a lab run log carries it. The owner registers
such a bucket once, in his own terminal:

    awb register bucket CUST-Q7M4 backup -          the real bucket name on standard input, never an argument

and from then on the Workbench writes it as the token `<bucket:CUST-Q7M4:backup>`:

- `awb paste` replaces the real name with the token before its checks; the prompt hook tells the session the token
  when a prompt names the bucket (the client cannot change a prompt, so the hook gives the token as context);
- the key service fills the token back to the real name in every string of a call (`awb cloud call`, a lab call, a
  lab run, a lab obs put, get or link) when the calling project belongs to that customer, and refuses it for any
  other customer; it writes the token in place of the real name in every answer and in the lines of its lab obs jobs
  (the run log, notes/lab-runs/*.log);
- `awb check` and the commit gate read the token as clean: a code, a plain word, angle brackets.

The real name lives only in the vault (`<vault>/handles.tsv`, sealed to `handles.tsv.gpg` once the vault is
encrypted, read through the vault daemon's open_file) and in the memory of the vault daemon and the key service.
Nothing here prints a form: messages carry tokens, counts and reasons.
"""
from __future__ import annotations

import base64
import json
import os
import re
import tempfile
import threading
import time
from dataclasses import dataclass
from datetime import date
from pathlib import Path

from awb import codes

FILE = "handles.tsv"
SEALED = FILE + ".gpg"
HEADER = ("token", "form", "added")
NAME = r"[a-z][a-z0-9-]{0,23}"
"""the name part of a token: lower case letters, digits and hyphens, a letter first"""
TOKEN_RE = re.compile(r"<bucket:(%s):(%s)>" % (codes.CUST, NAME))
"""a bucket handle in a text: <bucket:CUST-Q7M4:backup>"""
TOKEN_START = "<bucket:"
FORM_RE = re.compile(r"[a-z0-9][a-z0-9.-]{1,61}[a-z0-9]")
"""a bucket name of OBS: 3 to 63 lower case letters, digits, dots and hyphens"""
EDGE = r"A-Za-z0-9-"
"""the characters a form may not touch on either side: a longer bucket name is another bucket"""
REFRESH_SECONDS = 60
"""how long the key service keeps the table before it reads the vault again"""


class HandleError(Exception):
    """A refused handle or token. The message carries the token and the reason, never a form."""


@dataclass(frozen=True)
class Handle:
    token: str
    form: str
    added: str

    @property
    def customer(self) -> str:
        return TOKEN_RE.fullmatch(self.token).group(1)


def token(code: str, name: str) -> str:
    """<bucket:CODE:NAME>, after the checks of both parts."""
    if not isinstance(code, str) or not re.fullmatch(codes.CUST, code):
        raise HandleError("a bucket handle belongs to a customer code (CUST-XXXX)")
    if not isinstance(name, str) or not re.fullmatch(NAME, name):
        raise HandleError("the handle name is lower case letters, digits and hyphens, a letter first, up to 24")
    return "<bucket:%s:%s>" % (code, name)


def _check(h: Handle, where: str) -> None:
    if not TOKEN_RE.fullmatch(h.token):
        raise HandleError("handles %s: the token does not have the form <bucket:CUST-XXXX:name>" % where)
    if not FORM_RE.fullmatch(h.form) or ".." in h.form:
        raise HandleError("handles %s: the form is no bucket name (3 to 63 of a-z, 0-9, dot, hyphen)" % where)
    if not re.fullmatch(r"[0-9]{4}-[0-9]{2}-[0-9]{2}", h.added):
        raise HandleError("handles %s: added is not an ISO date" % where)


def parse(text: str) -> list[Handle]:
    lines = text.split("\n")
    if lines and lines[-1] == "":
        lines.pop()
    if not lines or lines[0] != "\t".join(HEADER):
        raise HandleError("handles line 1: the header must be token, form, added")
    out: list[Handle] = []
    for i, line in enumerate(lines[1:], start=2):
        fields = line.split("\t")
        if len(fields) != len(HEADER):
            raise HandleError("handles line %d: expected %d tab separated fields" % (i, len(HEADER)))
        h = Handle(*fields)
        _check(h, "line %d" % i)
        if any(x.token == h.token or x.form == h.form for x in out):
            raise HandleError("handles line %d: the token or the form appears twice" % i)
        out.append(h)
    return out


def render(handles) -> str:
    handles = list(handles)
    for i, h in enumerate(handles, start=2):
        _check(h, "line %d" % i)
    return "\n".join(["\t".join(HEADER)] + ["\t".join((h.token, h.form, h.added)) for h in handles]) + "\n"


# ----------------------------------------------------------------- the file in the vault (owner side)

def _admin(op: str, p, **fields) -> dict:
    from awb import vault_client

    try:
        return vault_client.admin_call(op, p.admin_sock, timeout=30, **fields)
    except vault_client.VaultError as err:
        raise HandleError("the vault daemon refused %s: %s" % (op, err)) from None


def load(p) -> list[Handle]:
    """The handles of the vault of `p`: the sealed file through the vault daemon, else the plain file, else none."""
    sealed, plain = Path(p.vault) / SEALED, Path(p.vault) / FILE
    if not sealed.exists() and not plain.exists():
        return []           # nothing is opened in a vault without handles
    if sealed.exists():
        data = base64.b64decode(_admin("open_file", p, path=str(sealed))["data"])
        return parse(data.decode("utf-8"))
    try:
        return parse(plain.read_text(encoding="utf-8"))
    except FileNotFoundError:
        return []


def _write_plain(path: Path, text: str) -> None:
    fd, tmp = tempfile.mkstemp(prefix=".%s." % path.name, suffix=".tmp", dir=path.parent)
    try:
        os.fchmod(fd, 0o600)
        with os.fdopen(fd, "w", encoding="utf-8") as fh:
            fh.write(text)
            fh.flush()
            os.fsync(fh.fileno())
        os.replace(tmp, path)
    except BaseException:
        try:
            os.unlink(tmp)
        except OSError:
            pass
        raise


def save(p, handles) -> None:
    """Write the handles. An encrypted vault (register.tsv.gpg) gets the file sealed by the vault daemon: the plain
    text is written, the old sealed copy goes and the daemon seals the new one (it proves the copy and shreds the
    plain text)."""
    text = render(handles)
    folder = Path(p.vault)
    plain, sealed = folder / FILE, folder / SEALED
    encrypted = Path(p.register_encrypted).exists()
    if encrypted and _admin("ping", p).get("state") != "unlocked":
        raise HandleError("the vault is locked: run awb vault unlock first")
    _write_plain(plain, text)
    if encrypted:
        if sealed.exists():
            sealed.unlink()
        _admin("seal_file", p, path=str(plain))


def add(p, code: str, name: str, form: str, today: str | None = None) -> Handle:
    """Register one bucket handle. A token or a form already registered is refused."""
    form = (form or "").strip()
    h = Handle(token(code, name), form, today or date.today().isoformat())
    _check(h, "new entry")
    handles = load(p)
    if any(x.token == h.token for x in handles):
        raise HandleError("%s is registered already: drop it first (awb register bucket %s %s --drop)"
                          % (h.token, code, name))
    if any(x.form == h.form for x in handles):
        raise HandleError("this bucket is registered already under another token")
    save(p, handles + [h])
    return h


def drop(p, code: str, name: str) -> bool:
    t = token(code, name)
    handles = load(p)
    left = [h for h in handles if h.token != t]
    if len(left) == len(handles):
        return False
    save(p, left)
    return True


# ----------------------------------------------------------------- replacing, filling, masking

class Table:
    """The forms and tokens of the handles, for one replacement, fill or mask."""

    def __init__(self, handles=()):
        self.handles = sorted(handles, key=lambda h: -len(h.form))
        self.by_token = {h.token: h for h in self.handles}
        self._re = (re.compile(r"(?<![%s])(?:%s)(?![%s])" % (EDGE, "|".join(re.escape(h.form) for h in self.handles),
                                                              EDGE), re.I) if self.handles else None)
        self._token = {h.form: h.token for h in self.handles}

    def __bool__(self) -> bool:
        return bool(self.handles)

    def spans(self, text: str) -> list[tuple[int, int, str]]:
        """(start, length, token) of every registered form in `text`, case-insensitive, as a whole bucket name."""
        if self._re is None or not isinstance(text, str):
            return []
        return [(m.start(), m.end() - m.start(), self._token[m.group(0).lower()]) for m in self._re.finditer(text)]

    def mask(self, text: str) -> str:
        """`text` with every registered form written as its token."""
        if self._re is None or not isinstance(text, str):
            return text
        return self._re.sub(lambda m: self._token[m.group(0).lower()], text)

    def mask_obj(self, obj):
        """A JSON value with every registered form in its strings and keys written as its token."""
        if self._re is None:
            return obj
        return json.loads(self.mask(json.dumps(obj, ensure_ascii=False)))

    def fill(self, obj, customer: str | None):
        """A JSON value with every token in its strings replaced by the real bucket name. A token that is not
        registered or that belongs to a customer other than `customer` raises HandleError."""
        if isinstance(obj, dict):
            return {k: self.fill(v, customer) for k, v in obj.items()}
        if isinstance(obj, list):
            return [self.fill(v, customer) for v in obj]
        if not isinstance(obj, str) or TOKEN_START not in obj:
            return obj

        def one(m):
            h = self.by_token.get(m.group(0))
            if h is None:
                raise HandleError("refused: %s is not registered (the owner runs awb register bucket %s %s -)"
                                  % (m.group(0), m.group(1), m.group(2)))
            if h.customer != customer:
                raise HandleError("refused: %s belongs to another customer than the project of the call"
                                  % m.group(0))
            return h.form

        return TOKEN_RE.sub(one, obj)


def apply_spans(text: str, spans) -> str:
    """`text` with each (start, length, token) written as its token, from the end so positions stay valid."""
    out = text
    for start, length, tok in sorted(spans, reverse=True):
        if not (isinstance(start, int) and isinstance(length, int) and isinstance(tok, str)
                and TOKEN_RE.fullmatch(tok) and 0 <= start and start + length <= len(out)):
            continue
        out = out[:start] + tok + out[start + length:]
    return out


def replace_text(text: str, p=None) -> tuple[str, list[str]]:
    """`text` with every registered bucket written as its token, and the token of each replacement. Read here when the plain
    handles file is readable (the owner with a plain vault), else through the check socket of the vault daemon. A
    daemon that is not there, locked or busy changes nothing: the name check after it decides as before."""
    from awb import config

    p = p or config.paths()
    plain = Path(p.vault) / FILE
    try:
        handles = parse(plain.read_text(encoding="utf-8")) if os.access(plain, os.R_OK) else None
    except (OSError, HandleError):
        handles = None
    if handles is not None:
        spans = Table(handles).spans(text)
    else:
        spans = remote_spans(text, p.check_socket)
    return apply_spans(text, spans), [s[2] for s in spans]


def remote_spans(text: str, sock, timeout: float = 5.0) -> list[tuple[int, int, str]]:
    from awb import vault_client

    try:
        answer = vault_client._request(Path(sock), {"op": "handles", "text": text}, timeout=timeout)
    except vault_client.VaultError:
        return []
    if not answer.get("ok") or not isinstance(answer.get("spans"), list):
        return []
    return [(s.get("start"), s.get("length"), s.get("token")) for s in answer["spans"] if isinstance(s, dict)]


class Cache:
    """The table of the key service: read from the vault (through the daemon's open_file, the service runs as the
    owner) at most every REFRESH_SECONDS; a read that fails keeps the table it has. `loader` is set by a test."""

    def __init__(self, loader):
        self.loader = loader
        self.table = Table()
        self.read_at = None
        self.lock = threading.Lock()

    def get(self) -> Table:
        global ACTIVE
        with self.lock:
            now = time.monotonic()
            if self.read_at is None or now - self.read_at >= REFRESH_SECONDS:
                self.read_at = now
                try:
                    self.table = Table(self.loader())
                except Exception:
                    pass
            ACTIVE = self.table
            return self.table


ACTIVE: Table = Table()
"""The table the key service read last; its lab obs jobs write their run log lines through `mask` with it."""


def mask(text: str) -> str:
    return ACTIVE.mask(text)
