"""The exchange between the owner and the sessions through OBS (T-102): two inboxes and the project folders of the lab bucket.

    awb inbox take WORDS... [--project CODE] [--customer CUST-XXXX]   the file the owner describes, from an inbox
                                                                      or the project's own folder in/ or emails/
    awb inbox take --all | --id ID...                                 every file of both inboxes, or the ones named
    awb inbox take --outbox                                           the copies of this project's own awb import
                                                                      from <shared>/outbox/ into input/
    awb inbox list                                                    both inboxes: id, kind, size, time
    awb xchg put FILE [--kind WORD] [--lang XX] [--as NAME]       a result into <YYYY-MM>/<code>/[src/]
                  [--front|--src|--mail]                          <words>[-de|-ru].<ext> (the stem of --as, else the
                  [--image --reason TEXT]                         kind word; a re-issue gets the German minute,
                                                                  a deliverable NAME-VERSION.EXT replaces its
                                                                  object; Markdown, -ru and evidence go to src/)
                  [--internal-image]                              owner only: an HTML or Markdown file with an image
    awb xchg list                                                 what this project put: the top first, then src/
    awb xchg clean CODE [--older-than DATE] --dry-run|--go        delete what this project put, rows in RESOURCES.md
    awb xchg clean CODE --key KEY [--key KEY ...] --dry-run|--go  only these puts (the key as awb xchg list shows it,
                                                                  full or relative to the project's folder)

The owner drops a file into one of two inboxes in the OBS console, with no project code and no command:

    <lab bucket>/shared/inbox/     material without customer content (vendor images, test data, public documents)
    <owner bucket>/shared/inbox/   anything that may hold customer material; only the owner's IAM user reaches it

The owner never has to know a file's name: he says what it is ("the pdf", "the excel with the sizing", "the newest",
"all files") and the session passes his words. The key service matches them against the files of both inboxes: kind
words in English, German or Russian (pdf, excel, Tabelle, презентация) and a word for the newest file meet every
file; the exact name, the same letters (case, dashes and the extension aside) and the other words meet only a name
the session may see (a file of the lab inbox the name check passes), so no answer tells whether a hidden name holds
a word; several ways of saying it go in one call, separated by |. One file found: it is taken. None or several: the
session gets the list of both inboxes (an id, the kind, the size and the time, the name only for a file of the lab
inbox the name check passes, never for one of the owner inbox), picks by his description or asks him, and takes by
id. From the lab inbox the key service fetches it and runs the name check on it in its own process (F6); a file that
passes is copied to `<lab bucket>/<YYYY-MM>/<code>/in/`, removed from the inbox and handed to the session for `input/`, a file
with a hit or one that cannot be checked stays in the inbox and the session gets no byte of it. From the owner inbox
the session never sees the original: the key service (the owner's process) moves it into the project's folder of the
owner bucket, runs `awb intake` for the customer and hands the session only the sanitised copies; a file the intake
cannot read is held and the owner is told. The customer of an owner-inbox take is the project's own as the owner's
grant records it (a project he never granted has none); a folder `inbox/CUST-XXXX/` the owner drops a file into has
to be that customer's (F5), and a session's --customer only has to agree with it. A project without a customer takes
nothing from the owner inbox: its material comes from its own folder `in/` of the owner bucket (spawn makes it, op
owner_folder; the first take makes it when spawn could not), whose new files a find lists beside the two inboxes for
every project; the key service runs the same intake for them, for the project's customer or, without one, under the
project code with no customer code. "take the files from in" takes every new file of `in/` and `emails/`, "take the
emails" those of `emails/`: the project's correspondence (the owner's word of 2026-12-11), listed and taken as `in/`
is, through the same intake, its folder named in the list and the answer and carried into the copy. Every refusal of a take
is the one line of the work rules (`hold_line`). Results go back
with `awb xchg put` into `<lab bucket>/<YYYY-MM>/<code>/`: never refused for a review state, a name or
structured data or a secret (task GT, B-089: no content check, the copy is the file). The owner gets a mail through the SMN topic of the settings
when a session puts a file and when a take holds one.

The key of a put follows the one layout of both buckets (docs/bucket-layout.md, 2026-12-05) and the key service
alone builds it: `<YYYY-MM>/<code>/<words>[-de|-ru].<ext>`, the month the project was created, the words the stem of
--as NAME when NAME is a plain name, else the kind word of --kind (doc without it); -de or -ru when the language of
--lang or the guess of awb/review.py is German or Russian; the plain extension. What he sends or opens lies at the
top; every Markdown file, every Russian file and text evidence (json, txt, log, csv, yaml, scripts, a file without a
suffix) go to `src/` of the folder (bucket_layout.place_of, 2026-12-09; --front or --src overrides it; --mail puts a mail
draft and its page into `emails/`, the owner's word of 2026-12-18), and the HTML
page of a Markdown put lies at the top under the same stem. A key already taken (the document
issued again) gets the German stamp before the extension, `-2026-12-05-1815`, then -2, -3. A deliverable
NAME-VERSION.EXT of awb/deliverables.py (`lz-guide-de-1.3.pdf`, the owner's word of 2026-12-15) keeps the dot of its
version, is put under its own name without a language suffix and replaces the object of that name; the session side
refuses it first when its version is not the one DELIVERABLES.md records or its content changed since the put at that
version and records its hash after the put. An --as NAME that is no
plain name gives the kind and one line that never names it. No name check runs on the --as name or on the key
(B-089: an object name is inside). Keys of the old forms `<code>/from-session/<date>/<kind>/<code>-<kind>-<rest>`
and `<code>/from-session/<date>/put-<hex>` stay valid for list, fetch and clean until `awb bucket relayout` moves
them. `<YYYY-MM>/<code>/INDEX.md` lists every put (date, time, key, kind, lang, size, review,
fetched), newest first; the service rewrites it on every put, on a delete and when `awb fetch` marks a key fetched.
At every put and every `awb xchg list` the older issues of a name move to `<YYYY-MM>/<code>/_archive/` once a newer
issue of the name is three days old (the owner's yes of 2026-12-09), a Markdown with its page; INDEX.md drops their
rows and records each move in its table "Moved to _archive/". `clean --key` of a Markdown or its page deletes both.

The service side (`serve_obs`, `serve_take_lab`, `serve_take_owner`, `serve_owner_has`; awb/tcp/keys_exchange.py
since F1 step 7, still reached through this module) runs inside the key service and is refused everything outside
the allowed prefixes before anything is signed: the inboxes of the lab bucket (head and list; a get, a copy and a
delete only through `serve_take_lab`), `<YYYY-MM>/<code>/` and the old `<code>/in/` and `<code>/from-session/` of an
active project code. A put goes only to the key the service builds (or an old `<code>/from-session/<date>/put-<hex>`), is authorised before its bytes are
received (F8) and meets the picture rules. Never a policy, an ACL or another bucket.

The owner's console puts a file into a project's `in/` under an id (`serve_web_put_in`, the owner's processes only);
the session's take is the one path from there.

The web mode (`serve_web_read`) is the owner's materials service of the web console reading both buckets: a copy,
never a move. It lists the inboxes of either bucket and `<YYYY-MM>/<code>/in/` of an active project in the owner
bucket, names the month folders of the owner bucket and reads one object at the version (ETag) its listing showed;
another version fails as changed. It never writes, deletes or copies, and only the owner's own processes reach it. The owner's settings live in `~/.config/awb/keys.conf` and travel with `awb keys unlock`:

    bucket_tenant = <alias whose lab key reaches both buckets>
    lab_bucket = awb-lab-eu-de        owner_bucket = awb        region = eu-de
    max_mb = 100                      notify_topic = <urn of an SMN topic>
    readonly = <alias>:key|login:<domain id>:<region>[+<region>], ...   the read-only tenants (awb/tcp/readonly.py)
    lab_obs_max_gb = 200              the largest file or object of `awb lab obs` (awb/tcp/labobs.py)
"""
from __future__ import annotations

import contextlib
import datetime
import fcntl
import os
import re
import shutil
import stat
import sys
import tempfile
import unicodedata
from pathlib import Path

from awb import bucket_layout, codes, config, deliverables

INBOX = bucket_layout.SHARED_INBOX
INBOXES = bucket_layout.INBOXES
"""shared/inbox/ (the layout of 2026-12-05) and, until the move, the old inbox/: every reader looks at both."""
FROM = "from-session/"
"""The puts of the old layout, `<code>/from-session/...`: read, cleaned and archived until the move, written no more."""
IN = bucket_layout.IN
DEFAULTS = {"lab_bucket": "awb-lab-eu-de", "owner_bucket": bucket_layout.OWNER_BUCKET,
            "region": bucket_layout.REGION, "max_mb": str(bucket_layout.MAX_MB)}
SETTING_KEYS = ("bucket_tenant", "lab_bucket", "owner_bucket", "region", "max_mb", "notify_topic", "tf_services",
                "lab_writes", "readonly", "lab_admin", "lab_obs_max_gb", "tenant_write", "entra_test",
                "oneclick_read", "tenant_write_services")
_WRITE_SERVICE_RE = re.compile(r"^(?!iam|sts)[a-z][a-z0-9-]{1,30}$")
"""One service of tenant_write_services: a service name of the platform, never one of the identity service."""
_SERVICE_RE = re.compile(r"^[a-z][a-z0-9]{1,20}$")
"""One service of tf_services: the short name of the lease policy's actions (ecs, evs, vpc)."""
_NAME_RE = re.compile(r"^[^/\\\x00-\x1f\x7f]{1,200}$")
_CODE_RE = re.compile("^%s$" % codes.TCP_PROJECT_WIDE)
_CUST_RE = re.compile("^%s$" % codes.CUST)
DIFFERS_LINE = "%s: its row in projects.tsv names another customer than the owner's grant: refused"
"""The refusal of a row changed after the grant (the residual of F5 and F6): the project code, never a name."""
STALE_LINE = ("%s: the owner's grant records no customer: he runs awb projects kind %s %s in his own terminal "
              "once more")
"""The refusal of a customer row under a grant of before 2026-10-10: the owner's one-time re-run records it."""
TEXT_SUFFIXES = bucket_layout.TEXT_SUFFIXES
IMAGE_SUFFIXES = bucket_layout.IMAGE_SUFFIXES


class XchgError(Exception):
    """An exchange step that cannot be done. The message never carries a key or a file name of the owner."""


class FolderError(XchgError):
    """A file or folder below a pinned folder could not be opened, read or written (`_directory`). `missing` says
    that it is not there; a caller that knows which file it asked for says so in its own words."""

    def __init__(self, message: str, missing: bool = False):
        super().__init__(message)
        self.missing = missing


# --------------------------------------------------------------------------- settings (owner side)


def settings_file() -> Path:
    return Path(os.environ.get("AWB_KEYS_CONF") or "~/.config/awb/keys.conf").expanduser()


def read_settings(path: Path | None = None) -> dict:
    out = dict(DEFAULTS)
    try:
        text = (path or settings_file()).read_text(encoding="utf-8")
    except FileNotFoundError:
        return out
    except (OSError, UnicodeError):
        raise XchgError("the settings file cannot be read") from None
    for n, line in enumerate(text.splitlines(), start=1):
        line = line.strip()
        if not line or line.startswith("#"):
            continue
        key, sep, value = line.partition("=")
        key, value = key.strip(), value.strip()
        if not sep or key not in SETTING_KEYS:
            raise XchgError("line %d of keys.conf is not a known setting" % n)
        if key == "tf_services" and not tf_services_ok(value):
            raise XchgError("line %d of keys.conf: tf_services is a comma-separated list of service names, iam never"
                            % n)
        if key == "lab_writes" and lab_writes_parse(value) is None and not lab_writes_old_form(value):
            raise XchgError("line %d of keys.conf: lab_writes is a comma-separated list of METHOD service path, "
                            "a write method, a lower case service (iam never) and a path that starts with /, has no "
                            ".. and whole {name} segments; awb keys lab-writes --from-recipes prints it" % n)
        if key == "readonly":
            from awb.tcp import readonly

            if readonly.parse(value) is None:
                raise XchgError("line %d of keys.conf: readonly is a comma-separated list of "
                                "ALIAS:key|login:DOMAIN-ID:REGION[+REGION]" % n)
        if key == "tenant_write_services" and not all(_WRITE_SERVICE_RE.match(s.strip())
                                                      for s in value.split(",") if s.strip()):
            raise XchgError("line %d of keys.conf: tenant_write_services is a comma-separated list of service "
                            "names (ecs, vpc), never iam or sts" % n)
        if key == "tenant_write":
            from awb import tenantmode

            if tenantmode.parse(value) is None:
                raise XchgError("line %d of keys.conf: tenant_write is a comma-separated list of ALIAS:YYYY-MM-DD:NOTE "
                                "(awb tenant mode writes it)" % n)
        if key == "lab_obs_max_gb":
            from awb.tcp import labobs

            if not labobs.parse_limit(value):
                raise XchgError("line %d of keys.conf: lab_obs_max_gb is a number of GB above 0 (default %d)"
                                % (n, labobs.DEFAULT_MAX_GB))
        if key == "lab_admin":
            from awb.tcp import labadmin

            if labadmin.parse(value) is None:
                raise XchgError("line %d of keys.conf: lab_admin names the lab tenants %s only, each once"
                                % (n, " and ".join(labadmin.ALLOWED)))
        if key == "entra_test":
            from awb.tcp import graph

            if graph.parse(value) is None:
                raise XchgError("line %d of keys.conf: entra_test names Entra test directories entra-<name>, each "
                                "once (awb/tcp/graph.py)" % n)
        if key == "oneclick_read":
            from awb.tcp import oneclick

            if oneclick.parse(value) is None:
                raise XchgError("line %d of keys.conf: oneclick_read names oneclick instances oneclick-<name>, each "
                                "once (awb/tcp/oneclick.py)" % n)
        out[key] = value
    return out


LAB_WRITE_METHODS = ("POST", "PUT", "PATCH", "DELETE")
"""The methods of a lab_writes triple: the write methods of the key service (keys.WRITE_METHODS)."""
_LAB_PATH_RE = re.compile(r"^/[A-Za-z0-9_{}.:/-]{0,500}$")
_LAB_SEGMENT_RE = re.compile(r"^(?:[A-Za-z0-9_.:-]+|\{[a-z_][a-z0-9_]{0,40}\})$")
"""One segment of a lab_writes path: plain, or a whole {name} that stands for exactly one segment."""
_LAB_QUERY_RE = re.compile(r"^[a-z][a-z0-9_-]{0,40}$")


def lab_writes_parse(value: str) -> list[tuple[str, str, str]] | None:
    """The lab_writes of keys.conf (K9 of the review of 2026-10-20): `METHOD service path` triples separated by
    commas, each matched whole. None when the line is not a list of valid triples (an empty list too). The method
    is a write method, the service lower case and never iam, the path starts with /, has no .., no // and no empty
    segment, a segment is plain or a whole {name}; the path may end in ?key or ?key&key, the query keys a write
    carries (without ? it carries none)."""
    out = []
    for item in value.split(","):
        parts = item.split()
        if len(parts) != 3:
            return None
        method, service, full = parts
        path, sep, query = full.partition("?")
        if method not in LAB_WRITE_METHODS or not _SERVICE_RE.match(service) or service == "iam" or \
                not _LAB_PATH_RE.match(path) or ".." in path or "//" in path:
            return None
        if path != "/" and not all(_LAB_SEGMENT_RE.match(s) for s in path[1:].split("/")):
            return None
        if sep and not all(_LAB_QUERY_RE.match(k) for k in query.split("&")):
            return None
        out.append((method, service, full))
    return out or None


def lab_writes_old_form(value: str) -> bool:
    """True when the line is the old service:path-prefix form of before K9: the unlock goes on (a deploy must not
    take TCP from every session), the key service reports it in one line and signs no lab write."""
    items = [item.strip() for item in value.split(",")]
    for item in items:
        service, sep, prefix = item.partition(":")
        if not sep or not _SERVICE_RE.match(service) or service == "iam" or not _LAB_PATH_RE.match(prefix) or \
                ".." in prefix or "//" in prefix:
            return False
    return bool(items)


def lab_write_matches(triple: tuple[str, str, str], method: str, service: str, path: str, query) -> bool:
    """True when the write `method service path` with the query object `query` is the triple: the same method,
    the same service, the same number of segments, each plain segment equal and each {name} one non-empty segment
    (never a prefix), and the query keys exactly the ones the triple names."""
    t_method, t_service, full = triple
    t_path, _sep, t_query = full.partition("?")
    if method != t_method or service != t_service or not isinstance(path, str):
        return False
    if query is None:
        query = {}
    if not isinstance(query, dict) or set(query) != (set(t_query.split("&")) if t_query else set()):
        return False
    want, got = t_path.split("/"), path.split("/")
    if len(want) != len(got):
        return False
    for w, g in zip(want, got):
        if w.startswith("{"):
            if not g:
                return False
        elif w != g:
            return False
    return True


def tf_services_ok(value: str) -> bool:
    """The tf_services of keys.conf: service names in lower case separated by commas, empty for none, never iam
    (finding 16 of the review of 2026-10-10: the owner narrows the lease with it)."""
    names = [s.strip() for s in value.split(",")] if value.strip() else []
    return all(_SERVICE_RE.match(s) and s != "iam" for s in names)


def valid_name(name: str) -> bool:
    return isinstance(name, str) and bool(_NAME_RE.fullmatch(name)) and name not in (".", "..") and \
        not name.startswith(".") and not any(unicodedata.category(c).startswith("C") for c in name)


# --------------------------------------------------------------------------- which file he means


FIND_MAX = 50
"""The most files the two inboxes may hold for a find; the owner keeps a handful there."""
_ID_RE = re.compile(r"^(lab|own|prj)-[0-9a-f]{12}$")
_ID_SECRET = os.urandom(16)
"""The ids of inbox files hold while the key service runs; after a restart the session finds the file again."""
_SHEET = {"xlsx", "xls", "xlsm", "ods", "csv"}
_DOC = {"docx", "doc", "odt", "rtf"}
_SLIDES = {"pptx", "ppt", "odp"}
_TEXT = {"txt", "md"}
_IMAGE = {"png", "jpg", "jpeg", "gif", "webp", "svg"}
_ARCHIVE = {"zip", "7z", "gz", "tgz", "tar"}
KIND_WORDS = {
    "pdf": {"pdf"}, "пдф": {"pdf"},
    "excel": _SHEET, "эксел": _SHEET, "таблиц": _SHEET, "spreadsheet": _SHEET, "sheet": _SHEET, "tabelle": _SHEET,
    "xlsx": _SHEET, "xls": _SHEET, "csv": {"csv"},
    "word": _DOC, "ворд": _DOC, "docx": _DOC, "doc": _DOC,
    "powerpoint": _SLIDES, "presentation": _SLIDES, "slides": _SLIDES, "deck": _SLIDES, "презентац": _SLIDES,
    "слайд": _SLIDES, "präsentation": _SLIDES, "folien": _SLIDES, "pptx": _SLIDES,
    "text": _TEXT, "текст": _TEXT, "txt": _TEXT, "markdown": _TEXT,
    "image": _IMAGE, "picture": _IMAGE, "screenshot": _IMAGE, "картинк": _IMAGE, "скрин": _IMAGE, "фото": _IMAGE,
    "bild": _IMAGE, "png": _IMAGE, "jpg": _IMAGE,
    "archive": _ARCHIVE, "архив": _ARCHIVE, "zip": _ARCHIVE,
}
"""Words for a kind of file and the extensions they mean; a word of four letters or more also takes its endings."""
_NEWEST = ("last", "latest", "newest", "new", "recent", "последн", "нов", "свеж", "neu", "letzt")
_FILLER = {"the", "a", "an", "file", "files", "my", "this", "that", "these", "those", "please", "of", "in", "from",
           "for", "to", "and", "or", "with", "inbox", "all", "both", "take", "get", "fetch",
           "файл", "файлы", "файла", "файлик", "в", "из", "и", "или", "для", "с", "мой", "мои", "этот", "эти", "тот",
           "все", "всё", "оба", "обе", "инбокс", "инбокса", "инбоксе", "забери", "забирай", "возьми",
           "die", "der", "das", "datei", "dateien", "und", "oder", "von", "aus", "im", "alle", "beide", "hol", "nimm"}


def _fold(text: str) -> str:
    """Letters and digits only, in one case and one Unicode form (a name typed on a Mac may arrive decomposed)."""
    return "".join(ch for ch in unicodedata.normalize("NFKC", text).casefold() if ch.isalnum())


def suffix(rel: str) -> str:
    base = rel.rsplit("/", 1)[-1]
    ext = base.rsplit(".", 1)[-1].lower() if "." in base[1:] else ""
    # Unknown extensions are part of a hidden name, not a safe public kind.
    known = set().union(*KIND_WORDS.values(), (s[1:] for s in TEXT_SUFFIXES + IMAGE_SUFFIXES))
    return ext if ext in known else ""


def _forms(rel: str) -> set[str]:
    base = rel.rsplit("/", 1)[-1]
    stem = base.rsplit(".", 1)[0] if "." in base[1:] else base
    return {_fold(rel), _fold(base), _fold(stem)}


def _kinds_of(token: str) -> set[str] | None:
    for word, kinds in KIND_WORDS.items():
        w = _fold(word)
        if token == w or (len(w) >= 4 and token.startswith(w)):
            return kinds
    return None


def _is_newest(token: str) -> bool:
    """A word for the newest file; the Russian and German stems take their endings (последний, neueste)."""
    return any(token == w or (token.startswith(w) and (not w.isascii() or w in ("neu", "letzt"))) for w in _NEWEST)


def match(words: str, rels: list[str], modified: list[str] | None = None, visible: set[int] | None = None) -> list[int]:
    """The indexes of the files `words` means, `rels` being their names under inbox/. The exact name wins, then the
    same letters and digits, then each alternative of `words` (separated by |): its kind words pick the type, a word
    for the newest keeps the newest file, every other word must be inside the name. `visible` (all when None) are
    the indexes whose names the session may see: only they meet a name, the same letters or a word; a hidden name
    meets kind words and the newest alone, which the listing shows anyway, so no answer tells whether a hidden name
    holds a word (finding 2 of the review of 2026-10-10)."""
    seen = set(range(len(rels))) if visible is None else set(visible)
    wanted = words.strip()
    exact = [i for i, r in enumerate(rels) if i in seen and wanted in (r, r.rsplit("/", 1)[-1])]
    if exact:
        return exact
    folded = _fold(wanted)
    same = [i for i, r in enumerate(rels) if i in seen and folded and folded in _forms(r)]
    if same:
        return same
    found: list[int] = []
    for alternative in wanted.split("|"):
        kinds: set[str] = set()
        newest, rest = False, []
        for raw in re.findall(r"\w+", unicodedata.normalize("NFKC", alternative).casefold()):
            t = _fold(raw)
            if not t or t in _FILLER:
                continue
            k = _kinds_of(t)
            if k is not None:
                kinds |= k
            elif _is_newest(t):
                newest = True
            elif len(t) >= 2 or t.isdigit():
                rest.append(t)
        if not (kinds or newest or rest):
            continue
        hits = [i for i, r in enumerate(rels) if (not kinds or suffix(r) in kinds)
                and (not rest or (i in seen and all(t in _fold(r) for t in rest)))]
        if newest and len(hits) > 1 and modified:
            last = max(modified[i] for i in hits)
            hits = [i for i in hits if modified[i] == last]
        found += [i for i in hits if i not in found]
    return found


# --------------------------------------------------------------------------- session side


def _project() -> tuple[Path, str, str]:
    from awb import review

    root = review.find_project()
    try:
        with _directory(root) as directory, _regular(directory, "SCOPE.md") as stream:
            lines = stream.read().decode("utf-8").splitlines()
    except (OSError, UnicodeError, FolderError):
        # the folder helper turns an operating system error into its own: without it here this line was never said
        raise XchgError("not inside a project (no SCOPE.md that can be read): run the command in the project "
                        "folder") from None
    code = next((l.split(":", 1)[1].strip() for l in lines if l.startswith("- code:")), "")
    customer = next((l.split(":", 1)[1].strip() for l in lines if l.startswith("- customer:")), "none")
    if not _CODE_RE.match(code):
        raise XchgError("SCOPE.md names no project code")
    return root, code, customer


def _call(obj: dict, upload: Path | None = None, download: Path | None = None, timeout: float | None = None) -> dict:
    from awb.tcp import keys

    if timeout is not None:
        return keys.request(keys.call_socket(), obj, timeout=timeout, upload=upload, download=download)
    return keys.request(keys.call_socket(), obj, upload=upload, download=download)


TAKE_TIMEOUT = 1800.0
"""Seconds a take waits for the intake on the owner's side: a source package of thousands of files takes minutes
(dev ask of 2026-12-10: the take gave up after the default of 190 seconds while the intake went on)."""
TAKE_RUNNING = ("the intake of this file still runs on the owner's side; its copies come to the outbox when it ends: "
                "run awb inbox take --outbox in a few minutes")


def _take_owner_call(obj: dict) -> dict:
    """The take_owner call with TAKE_TIMEOUT; a call that gets no answer in time, or a file whose take runs already,
    says the intake still runs instead of the bare transport line."""
    from awb.tcp import keys

    try:
        answer = _ok(_call(obj, timeout=TAKE_TIMEOUT))
    except keys.KeysError as err:
        if str(err).startswith("no answer from the key service"):
            raise XchgError(TAKE_RUNNING) from None
        raise
    if answer.get("state") == "busy":
        raise XchgError(TAKE_RUNNING)
    return answer


def _ok(answer: dict) -> dict:
    if not isinstance(answer, dict) or type(answer.get("ok")) is not bool:
        raise XchgError("the key service gave an invalid answer")
    if not answer["ok"]:
        error = answer.get("error")
        raise XchgError(_public_text(error, "the key service said no")
                        if isinstance(error, str) and error else "the key service said no")
    return answer


def name_problems(name: str, register: Path | None = None) -> list[str]:
    """Why an object name must not cross: none (B-089: an object name is inside, no content check). The function and
    its `register` argument stay for the callers."""
    return []


_PICTURE_RE = re.compile(rb"data:image/|<img[\s/>]", re.I)


def _embeds_picture(path: Path) -> bool:
    """Scan without an unbounded carry buffer, including Markdown split across read boundaries."""
    try:
        with open(path, "rb") as fh:
            return _embeds_in(iter(lambda: fh.read(1 << 20), b""))
    except OSError:
        raise XchgError("the picture check cannot read the file") from None


def embeds_picture_bytes(data: bytes) -> bool:
    """`_embeds_picture` of bytes in memory (awb/tcp/putpictures.py: what is left of a page once its released
    pictures are taken out)."""
    return _embeds_in([data])


def _embeds_in(chunks) -> bool:
    tail, markdown = b"", 0
    for chunk in chunks:
        if _PICTURE_RE.search(tail + chunk):
            return True
        tail = chunk[-10:]
        for ch in chunk:
            if markdown == 2:       # inside the alternative text
                if ch == ord("]"):
                    markdown = 3
            elif markdown == 3:     # optional whitespace before ( or [
                if ch in (ord("("), ord("[")):
                    return True
                if ch not in b" \t\n\r\v\f":
                    markdown = 1 if ch == ord("!") else 0
            elif markdown == 1 and ch == ord("["):
                markdown = 2
            else:
                markdown = 1 if ch == ord("!") else 0
    return False


def check_problems(path: Path, image: bool = False, register: Path | None = None,
                   mirror_image: bool = False, names: bool = True, secrets_only: bool = False) -> list[str]:
    """Why a file must not cross: a name check hit, a file that cannot be read as text, an HTML or Markdown file that
    embeds or links an image unless the owner passed `mirror_image` (--internal-image). A put passes `names` False
    (task GT): the picture rules alone. `secrets_only` (an outbox copy `awb import` wrote: checked once at entry,
    rule 2026-10-27) holds on a register match and the secret classes, never on a guessed kind such as url or ip (ask 2026-11-29-tcp-j5sy-2)."""
    from awb import check

    suffix = path.suffix.lower()
    if suffix in IMAGE_SUFFIXES:
        return [] if image else ["a picture crosses only with --image and a reason"]
    if suffix in (".html", ".htm", ".md", ".markdown") and not mirror_image:
        try:
            if _embeds_picture(path):
                return ["a page or text that embeds or links an image never crosses; console images stay internal "
                        "(only the owner passes --internal-image)"]
        except XchgError:
            return ["the picture check cannot read the file"]
    if not names:
        return []
    try:
        hits = check.check_file(path, register if register is not None else config.paths().register, code=True)
    except Exception as err:
        return ["the name check cannot run (%s)" % type(err).__name__]
    if secrets_only:                # the register match, an unreadable part and the secrets still hold
        OUTBOX_HOLD_CLASSES = ("name", check.OPAQUE) + tuple(check.SECRET_CLASSES)
        hits = [h for h in hits if isinstance(h, dict) and h.get("cls") in OUTBOX_HOLD_CLASSES]
    classes = sorted({h.get("cls", "unknown") for h in hits if isinstance(h, dict)})
    if hits:
        return ["the name check found %d hit(s): %s" % (len(hits), ", ".join(classes))]
    return []


def _size(n: int) -> str:
    if n < 1024:
        return "%d bytes" % n
    return "%.0f KB" % (n / 1024) if n < 1024 * 1024 else "%.1f MB" % (n / 1024 / 1024)


def _folder(e: dict) -> str:
    """The folder of the originals a file of the project lies in: in/, or emails/ (the owner's word of 2026-12-11)."""
    return e.get("folder") if e.get("folder") in bucket_layout.ORIGINALS else IN


def describe(e: dict) -> str:
    """One inbox file for the session and for him: id, inbox, kind, size, time and, for the lab inbox, the name."""
    when = _shown_time(e.get("modified") or "")
    where = {"lab": "lab inbox", "project": "folder %s" % _folder(e)}.get(e["bucket"], "owner inbox")
    if e["bucket"] in ("owner", "project"):
        name = "name not shown"
    else:
        name = _public_text(e.get("name") or "", "name withheld: the name check found a hit") \
            if e.get("name") else "name withheld: the name check found a hit"
    return "%s  %-11s  %-4s  %8s  %s  %s" % (e["id"], where, e["kind"], _size(e["size"]),
                                            when or "time unknown", name)


def _shown_time(modified: str) -> str:
    """The time of an inbox file as he reads it: German time with its zone (`when.full`); the stored time is UTC."""
    from awb import when

    text = modified[:19].replace(" ", "T")
    try:
        t = datetime.datetime.fromisoformat(text)
    except ValueError:
        return (modified[:16].replace("T", " ") + " UTC") if modified else ""
    return when.full(t)


@contextlib.contextmanager
def _directory(path: Path, create: bool = False):
    """Pin every directory component. No link can redirect a later open outside this tree."""
    fd = os.open("/", os.O_RDONLY | os.O_DIRECTORY)
    try:
        for part in Path(os.path.abspath(path)).parts[1:]:
            if create:
                try:
                    os.mkdir(part, mode=0o700, dir_fd=fd)
                except FileExistsError:
                    pass
            child = os.open(part, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW, dir_fd=fd)
            os.close(fd)
            fd = child
    except FileNotFoundError:
        os.close(fd)
        raise FolderError("a folder of the path is not there", missing=True) from None
    except (OSError, ValueError):
        os.close(fd)
        raise FolderError("the exchange folder cannot be opened safely (a link on the way, or a folder this user "
                          "may not enter)") from None
    try:
        yield fd
    except FileNotFoundError:
        # one text for every cause hid this one: a put of a path that does not exist read as a fault of the modes
        raise FolderError("a file the step needs is not there", missing=True) from None
    except OSError as err:
        raise FolderError("a file in the exchange folder could not be read or written (%s)" % (
            "its mode or owner" if isinstance(err, PermissionError) else type(err).__name__)) from None
    finally:
        os.close(fd)


@contextlib.contextmanager
def _regular(directory: int, name: str, flags: int = os.O_RDONLY):
    try:
        fd = os.open(name, flags | os.O_NOFOLLOW | os.O_NONBLOCK, 0o600, dir_fd=directory)
    except PermissionError:
        raise XchgError("%s cannot be read by this user: give the file group read (chmod g+r, as awb pdf and awb "
                        "docx now write it)" % os.path.basename(name)) from None
    try:
        info = os.fstat(fd)
        if not stat.S_ISREG(info.st_mode) or info.st_nlink != 1:
            raise XchgError("the exchange needs a regular file without links")
        with os.fdopen(fd, "r+b" if flags & os.O_RDWR else "rb", closefd=False) as stream:
            yield stream
    finally:
        os.close(fd)


def _copy_input(root: Path, folder: str, name: str, source) -> None:
    """Exclusive creation also protects against a file installed after the preflight check."""
    with _directory(root / folder, create=True) as directory:
        fd = os.open(name, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o600, dir_fd=directory)
        try:
            with os.fdopen(fd, "wb") as target:
                shutil.copyfileobj(source, target)
        except BaseException:
            os.unlink(name, dir_fd=directory)
            raise


def _take_one(root: Path, code: str, e: dict, customer: str | None) -> str:
    # The project directory is a stable shared lock, with no lock file that can be replaced.
    with _directory(root) as directory:
        fcntl.flock(directory, fcntl.LOCK_EX)
        try:
            return _take_one_locked(root, code, e, customer)
        except (OSError, ValueError, UnicodeError):
            raise XchgError("the inbox copy cannot be read or saved safely") from None
        finally:
            fcntl.flock(directory, fcntl.LOCK_UN)


def _take_one_locked(root: Path, code: str, e: dict, customer: str | None) -> str:
    from awb import projects

    what = "%s of %s" % (e["kind"], _size(e["size"]))
    if e["bucket"] in ("owner", "project"):
        whence = "the owner inbox" if e["bucket"] == "owner" else "the project's folder %s" % _folder(e)
        a = _take_owner_call({"op": "take_owner", "id": e["id"], "project": code, "customer": customer})
        if a.get("state") == "held":
            cls = a.get("class") if a.get("class") in ("unreadable",) else None
            return "%s from %s: held on the owner's side (%s); the owner has been told. %s" % (
                what, whence, a.get("why", "held"), hold_line(code, cls))
        if a.get("state") != "taken":
            raise XchgError("the file left %s before the take" % whence)
        cust = a.get("customer")
        if not (isinstance(cust, str) and (_CUST_RE.fullmatch(cust) or cust == code)):
            raise XchgError("the key service named no customer code for the copies")
        outbox = config.paths().outbox / cust
        outputs = a.get("outputs", [])
        if not isinstance(outputs, list) or not all(valid_name(out) for out in outputs):
            raise XchgError("the key service named an invalid intake copy")
        moved = []
        with _directory(outbox) as directory:
            for out in outputs:
                with _regular(directory, out) as source:
                    _copy_input(root, "input", out, source)
                    # Do not remove a replacement installed while the copy was read.
                    current = os.stat(out, dir_fd=directory, follow_symlinks=False)
                    opened = os.fstat(source.fileno())
                    if (current.st_dev, current.st_ino) == (opened.st_dev, opened.st_ino):
                        os.unlink(out, dir_fd=directory)
                moved.append(out)
        trees = [t for t in (_take_tree(root, code, outbox, out, True) for out in moved) if t]
        return "%s taken from %s through the intake: %d sanitised copy(ies) in input/ (%s)%s" % (
            what, whence, len(moved), ", ".join(_public_text(out, "copy") for out in moved) or "-",
            "".join("; " + t for t in trees))
    rel = e.get("name")
    if not rel:
        return "%s in the lab inbox: held, its name holds a hit of the name check; the owner renames it or moves " \
               "it to the owner inbox" % what
    if not isinstance(rel, str) or not all(valid_name(part) for part in rel.split("/")):
        raise XchgError("the key service named an invalid lab file")
    name = rel.rsplit("/", 1)[-1]
    for where in ("input", projects.OPAQUE_DIR):
        with _directory(root / where, create=True) as directory:
            try:
                os.stat(name, dir_fd=directory, follow_symlinks=False)
            except FileNotFoundError:
                pass
            else:
                raise XchgError("%s/ already holds a file of that name" % where)
    with tempfile.TemporaryDirectory(prefix="awb-take-") as tmp:
        local = Path(tmp) / name
        # the key service checks the file and moves it in the bucket; a held file never reaches this process (F6)
        a = _ok(_call({"op": "take_lab", "id": e["id"], "project": code}, download=local))
        if a.get("state") == "held":
            return "held in the lab inbox by the key service: %s; the owner moves it to the owner inbox or releases " \
                   "it" % "; ".join(a.get("problems") or ["held"])
        if a.get("state") != "taken":
            raise XchgError("the file left the lab inbox before the take")
        # a file the commit gate cannot read (a pdf, a sheet, an archive) would block every commit that stages
        # it: it goes to input/opaque/, which .gitignore keeps out of git
        opaque = bool(a.get("opaque"))
        if opaque:
            _ignore_opaque(root)
        with _directory(local.parent) as directory, _regular(directory, local.name) as source:
            _copy_input(root, projects.OPAQUE_DIR if opaque else "input", name, source)
    shown = _public_text(name, "file")
    if opaque:
        return ("taken from the lab inbox: %s/%s, a copy in the project's in/ folder; the commit gate cannot read "
                "it, so .gitignore keeps it out of git" % (projects.OPAQUE_DIR, shown))
    return "taken from the lab inbox: input/%s, a copy in the project's in/ folder" % shown


def _ignore_opaque(root: Path) -> None:
    """input/opaque/ in the project's .gitignore before anything lands there (a project spawned before TM0 has
    none)."""
    from awb import projects

    try:
        with _directory(root) as directory, _regular(
                directory, ".gitignore", os.O_RDWR | os.O_CREAT) as stream:
            fcntl.flock(stream, fcntl.LOCK_EX)
            text = stream.read().decode("utf-8")
            if not text:
                stream.write(projects.GITIGNORE.encode("utf-8"))
            elif projects.OPAQUE_DIR + "/" not in text.splitlines():
                stream.write((("" if text.endswith("\n") else "\n") + projects.OPAQUE_DIR + "/\n").encode())
    except (OSError, UnicodeError, FolderError):
        raise XchgError("the opaque input ignore file cannot be updated safely (.gitignore of the project)") from None


def take(words: str | None = None, project: str | None = None, customer: str | None = None,
         ids: list[str] | None = None, take_all: bool = False) -> tuple[str, bool]:
    """The files he means, taken one by one. Returns the lines for him and whether every take went through."""
    root, code, _ = _project()
    code = project or code
    if not isinstance(code, str) or not _CODE_RE.fullmatch(code):
        raise XchgError("the project code is invalid")
    if ids and not all(isinstance(ident, str) and _ID_RE.fullmatch(ident) for ident in ids):
        raise XchgError("use an id from awb inbox list")
    a: dict = {}
    if ids:
        picked = []
        for ident in ids:
            a = _ok(_call({"op": "inbox_find", "id": ident, "project": code}))
            if not a.get("matches"):
                raise XchgError(_with_skipped("%s is in neither inbox any more, or the file changed: run awb inbox "
                                              "list" % ident, code, a))
            picked += [m for m in a["matches"] if m["id"] not in {p["id"] for p in picked}]
    elif take_all:
        a = _ok(_call({"op": "inbox_find", "all": True, "project": code}))
        picked = a.get("matches", [])
        if not picked:
            raise XchgError(_with_skipped("both inboxes are empty: the file is in neither inbox", code, a))
    else:
        if not (words and words.strip()):
            raise XchgError("say which file: his words for it, --all, or --id from awb inbox list")
        a = _ok(_call({"op": "inbox_find", "words": words, "project": code}))
        picked = a.get("matches", [])
        everything = "\n".join("  " + describe(e) for e in a.get("files", [])) or "  both inboxes are empty"
        if not picked and from_emails(words):
            raise XchgError(_with_skipped("the folder emails/ of %s holds no new file" % code, code, a))
        if not picked and from_in(words):
            raise XchgError(_with_skipped("the folder in/ of %s holds no new file" % code, code, a))
        if not picked:
            raise XchgError(_with_skipped("the file is in neither inbox under these words. What the inboxes hold:\n"
                                          "%s\nPick the one he described and take it with --id ID, or ask him."
                                          % everything, code, a))
        if len(picked) > 1:
            head = ("the file is in both inboxes" if {e["bucket"] for e in picked} == {"lab", "owner"}
                    else "%d files match" % len(picked))
            raise XchgError("%s: ask him which one he means, then take it with --id ID:\n%s" % (
                head, "\n".join("  " + describe(e) for e in picked)))
    skipped = skipped_line(code, a)
    if len(picked) == 1:
        return _with_skipped(_take_one(root, code, picked[0], customer), code, a), True
    lines, ok = [], True
    for e in picked:
        try:
            lines.append(_take_one(root, code, e, customer))
        except XchgError as err:
            lines.append("%s not taken: %s" % (e["id"], err))
            ok = False
    if skipped:
        lines.append(skipped)
    return "\n".join(lines), ok


def _with_skipped(text: str, code: str, a: dict) -> str:
    """`text` and, when the find left keys of in/ out, the line that counts them (skipped_line)."""
    skipped = skipped_line(code, a)
    return text + "\n" + skipped if skipped else text


OUTBOX_NONE = "the outbox holds no copy of %s that is not in input/ already"


def take_outbox() -> tuple[str, bool]:
    """The copies `awb import` wrote to `<shared>/outbox/<CUST or code>/` for this project, into input/ (ask
    2026-11-27-tcp-j5sy-1). Only the copies the input notices of this project name are taken (a customer's outbox
    is shared by its projects; another project's copies stay), and for a project without a customer every copy of
    its own folder outbox/<code>/. Each copy passes the name check of a lab take first; a copy with a hit stays in
    the outbox and gets the one hold line. A taken copy leaves the outbox. A copy whose bytes are in input/ already
    is not taken again; one that differs there replaces it only after `awb import --redo`. The public intake report
    (intake-report.md) and the images/ folder stay where they are. Returns the lines and whether nothing was held."""
    from awb import rulesync

    root, code, customer = _project()
    p = config.paths()
    own = {code} | ({customer} if _CUST_RE.fullmatch(customer or "") else set())
    wanted = {k: v for k, v in rulesync.project_copies(p, code).items() if k[0] in own}
    try:
        with _directory(p.outbox / code) as directory:
            for name in os.listdir(directory):
                if stat.S_ISREG(os.stat(name, dir_fd=directory, follow_symlinks=False).st_mode):
                    wanted.setdefault((code, name), False)
    except (XchgError, OSError):
        pass                            # no folder of its own: a project of a customer
    lines, ok, taken, same = [], True, 0, []
    with _directory(root) as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        try:
            for (cust, name), replaced in sorted(wanted.items()):
                if is_report(name) or not valid_name(name):
                    continue
                try:
                    line = _take_copy(root, code, p.outbox / cust, name, replaced)
                    tree = _take_tree(root, code, p.outbox / cust, name, replaced)
                    if tree is not None:
                        lines.append(tree)
                        if " taken into " not in tree and " replaced in " not in tree:
                            ok = False
                    if line == SAME:
                        # a redo wrote the same bytes: said once in the count, never silent (tcp-bj3o 2026-11-29)
                        same.append(name.rsplit(".", 1)[0] if name.startswith("F-") else "1 other")
                        continue
                except XchgError as err:
                    line = "%s not taken: %s" % (_public_text(name, "copy"), err)
                except (OSError, ValueError, UnicodeError):
                    line = "%s not taken: the copy cannot be read or saved safely" % _public_text(name, "copy")
                if line is None:
                    continue
                if " taken into " in line or " replaced in " in line:
                    taken += 1
                else:
                    ok = False
                lines.append(line)
        finally:
            fcntl.flock(lock, fcntl.LOCK_UN)
    if same:
        ids = [s for s in same if s.startswith("F-")]
        shown = ", ".join(ids[:12]) + (", and %d more" % (len(same) - 12) if len(same) > 12 else "")
        lines.append("%d copy(ies) of awb import --redo unchanged%s: input/ holds the same bytes, they left the outbox"
                     % (len(same), " (%s)" % shown if ids else ""))
    failed = _failed_lines(p, code, own)
    if not lines:
        return "\n".join([OUTBOX_NONE % code] + failed), True
    if taken:
        lines.append("%d copy(ies) from the outbox in input/; the intake reports stay in the outbox" % taken)
    return "\n".join(lines + failed), ok


def _failed_lines(p, code: str, own: set[str]) -> list[str]:
    """The files of this project's imports that failed and have no copy (awb/importfail.py): file ids, the stamp of
    their import and the one command of the owner that runs them again."""
    from awb import importfail

    rows = []
    for cust in sorted(own):
        try:
            rows += importfail.open_failures(p, cust, code)
        except OSError:
            pass
    return importfail.lines(rows)


SAME = "same"
"""What `_take_copy` returns for a copy of a redo whose bytes input/ holds already."""

TREE_FILES_MAX = 50000
"""The most member copies one folder of a package may hold for a take."""


def _tree_files(top: Path) -> list[tuple[str, Path]] | None:
    """(relative path, file) of every regular file below `top`, never through a link; None when `top` is no folder
    of its own or holds a link or a special file."""
    if os.path.islink(top) or not top.is_dir():
        return None
    out: list[tuple[str, Path]] = []
    for folder, dirs, names in os.walk(top, followlinks=False):
        here = Path(folder)
        for d in dirs:
            if os.path.islink(here / d):
                return None
        for n in names:
            f = here / n
            if os.path.islink(f) or not stat.S_ISREG(os.lstat(f).st_mode):
                return None
            out.append((str(f.relative_to(top)), f))
        if len(out) > TREE_FILES_MAX:
            return None
    return sorted(out)


CHECK_PIECE = 500_000
"""Characters of one name check of the copies of a package (the vault daemon takes up to 700 000 in one check)."""


def _check_pieces(files: list[tuple[str, Path]]):
    """The copies of a package with their paths as headings, in texts of at most CHECK_PIECE characters, cut at a
    line end (a longer line alone is cut where it must)."""
    piece: list[str] = []
    size = 0
    for rel, f in files:
        for line in ("\n## %s\n\n" % rel + f.read_text(encoding="utf-8", errors="replace")).splitlines(True):
            while len(line) > CHECK_PIECE:
                if piece:
                    yield "".join(piece)
                    piece, size = [], 0
                yield line[:CHECK_PIECE]
                line = line[CHECK_PIECE:]
            if size + len(line) > CHECK_PIECE and piece:
                yield "".join(piece)
                piece, size = [], 0
            piece.append(line)
            size += len(line)
    if piece:
        yield "".join(piece)


def _take_tree(root: Path, code: str, box: Path, name: str, replaced: bool) -> str | None:
    """The folder of member copies of a package (`<file id>/` next to its `<file id>.md`, awb/intake.py) into
    input/<file id>/ with its folder tree. The copies are checked together in one call of the name check (secrets and
    registered forms, as an outbox copy): a hit holds the whole folder in the outbox. A folder of a redo replaces the
    one in input/; an equal one is not taken again. None when the copy has no such folder."""
    from awb.intake.engine import FILE_ID_RE

    fid = name[:-3] if name.endswith(".md") else ""
    if not FILE_ID_RE.fullmatch(fid):
        return None
    top = box / fid
    files = _tree_files(top)
    if files is None:
        return None if not os.path.lexists(top) else "%s/ not taken: the folder holds a link or a special file" % fid
    shown = "%s/ (%d member copies)" % (fid, len(files))
    problems: list[str] = []
    with tempfile.TemporaryDirectory(prefix="awb-outbox-tree-") as tmp:
        for n, piece in enumerate(_check_pieces(files)):
            joined = Path(tmp) / ("%s-%d.md" % (fid, n))
            joined.write_text(piece, encoding="utf-8")
            problems += [x for x in check_problems(joined, mirror_image=True, secrets_only=True) if x not in problems]
    if problems:
        return "%s held in the outbox: %s. %s" % (shown, "; ".join(problems), hold_line(code))
    target = root / "input" / fid
    if os.path.lexists(target):
        old = _tree_files(target)
        if old is not None and [r for r, _ in old] == [r for r, _ in files] and all(
                a.read_bytes() == b.read_bytes() for (_, a), (_, b) in zip(old, files)):
            shutil.rmtree(top, ignore_errors=True)
            return None if not replaced else "%s unchanged: input/%s/ holds the same copies" % (shown, fid)
        if not replaced:
            return "%s not taken: input/%s/ holds other copies and no awb import --redo replaced them" % (shown, fid)
    (root / "input").mkdir(exist_ok=True)
    staging = Path(tempfile.mkdtemp(prefix=".%s.take-" % fid, dir=root / "input"))
    try:
        for rel, f in files:
            dst = staging / rel
            dst.parent.mkdir(parents=True, exist_ok=True)
            with open(f, "rb") as source, open(dst, "xb") as target_file:
                shutil.copyfileobj(source, target_file)
        os.chmod(staging, 0o755)
        if os.path.lexists(target):
            if os.path.islink(target) or not target.is_dir():
                os.unlink(target)
            else:
                shutil.rmtree(target)
            line = "%s replaced in input/%s/ (awb import --redo)" % (shown, fid)
        else:
            line = "%s taken into input/%s/" % (shown, fid)
        os.rename(staging, target)
    except BaseException:
        shutil.rmtree(staging, ignore_errors=True)
        raise
    shutil.rmtree(top, ignore_errors=True)
    return line

_REPORT_RE = re.compile(r"intake-report(?:-before-[0-9a-z-]{1,40}|-\d{4}-\d{2}-\d{2}-\d{6})?\.md|intake-log\.md"
                        r"|dry-failed-\d{4}-\d{2}-\d{2}-\d{6}\.md")


def is_report(name: str) -> bool:
    """The public intake report, the earlier ones a redo keeps (intake-report-before-STAMP.md), the report of each
    import (intake-report-STAMP.md), the intake log (intake-log.md, awb/importfail.py) and the dry run of failed
    imports (dry-failed-STAMP.md, awb/dryfailed.py): reports, never a copy, so the take neither counts nor takes
    them."""
    return bool(_REPORT_RE.fullmatch(name))


def _take_copy(root: Path, code: str, box: Path, name: str, replaced: bool) -> str | None:
    """One outbox copy into input/ (input/opaque/ for a file the gate cannot read). None when there is nothing new:
    no copy any more, or its bytes are in input/ already (the copy then leaves the outbox)."""
    from awb import gate, projects

    shown = _public_text(name, "copy")
    with contextlib.ExitStack() as stack:
        try:
            directory = stack.enter_context(_directory(box))
        except XchgError:
            return None                 # no outbox folder: nothing waits
        try:
            os.stat(name, dir_fd=directory, follow_symlinks=False)
        except FileNotFoundError:
            return None                 # taken before
        with tempfile.TemporaryDirectory(prefix="awb-outbox-") as tmp:
            local = Path(tmp) / name
            with _regular(directory, name) as source:
                opened = os.fstat(source.fileno())
                with open(local, "xb") as target:
                    shutil.copyfileobj(source, target)
            problems = check_problems(local, mirror_image=True, secrets_only=True)
            if problems:
                return "%s held in the outbox: %s. %s" % (shown, "; ".join(problems), hold_line(code))
            data = local.read_bytes()
            opaque = gate.is_opaque(name, data)
            folder = projects.OPAQUE_DIR if opaque else "input"
            if opaque:
                _ignore_opaque(root)
            line = "%s taken into %s/" % (shown, folder)
            with _directory(root / folder, create=True) as tdir:
                try:
                    os.stat(name, dir_fd=tdir, follow_symlinks=False)
                except FileNotFoundError:
                    present = None
                else:
                    with _regular(tdir, name) as old:
                        present = old.read()
                if present is not None and present != data:
                    if not replaced:
                        return ("%s not taken: %s/ holds another file of that name and no awb import --redo "
                                "replaced it" % (shown, folder))
                    os.unlink(name, dir_fd=tdir)
                    line = "%s replaced in %s/ (awb import --redo)" % (shown, folder)
            if present != data:
                with open(local, "rb") as source:
                    _copy_input(root, folder, name, source)
            else:
                line = SAME if replaced else None
        # Do not remove a replacement installed while the copy was read.
        try:
            current = os.stat(name, dir_fd=directory, follow_symlinks=False)
            if (current.st_dev, current.st_ino) == (opened.st_dev, opened.st_ino):
                os.unlink(name, dir_fd=directory)
        except OSError:
            pass                        # the copy stays; the next take finds its bytes in input/
        return line


_SKIP_WORDS = (("taken", "taken before"), ("name", "name refused"), ("mark", "folder mark"),
               ("unreadable", "unreadable key"))
TAKEN_HINT = ("a file taken before came in through the intake already (a take, awb import or the owner's import "
              "timer): its copies are in input/ or for awb inbox take --outbox")


def skipped_line(code: str, a: dict) -> str | None:
    """One line on the keys of in/ the find left out, by reason and count, never a name (ask 2026-12-09-tcp-bqxi-1:
    a skip is never silent): "in/ of tcp-xxxx: 0 new, 7 taken before, 1 name refused". None when nothing was left
    out or the key service sent no counts."""
    counts = a.get("in_skipped")
    if not isinstance(counts, dict):
        return None
    parts = ["%d %s" % (int(counts.get(k) or 0), w) for k, w in _SKIP_WORDS if int(counts.get(k) or 0) > 0]
    if not parts:
        return None
    new = sum(1 for e in a.get("files", []) if isinstance(e, dict) and e.get("bucket") == "project")
    line = "in/ of %s: %d new, %s" % (code, new, ", ".join(parts))
    return line + ("; " + TAKEN_HINT if counts.get("taken") else "")


def inbox_list() -> list[str]:
    _, code, _ = _project()
    a = _ok(_call({"op": "inbox_find", "project": code}))
    files = a.get("files", [])
    lines = [describe(e) for e in files]
    skipped = skipped_line(code, a)
    if skipped:
        lines.append(skipped)
    withheld = sum(1 for e in files if e["bucket"] == "lab" and not e.get("name"))
    if withheld:
        lines.append("%d file(s) withheld: their names hold a hit of the name check" % withheld)
    return lines


def _refuse_traces(snapshot: Path, path: Path) -> None:
    """B-137: a DOCX, PPTX, XLSX or PDF whose properties name a tool or a model, or whose fonts or properties carry a
    registered name, is refused with the fix command (awb/doctrace.py). A file the trace check cannot read is left
    to the checks before (they already refuse what cannot be read safely)."""
    from awb import doctrace

    if snapshot.suffix.lower().lstrip(".") not in doctrace.KINDS:
        return
    try:
        rep = doctrace.report(snapshot)
    except (doctrace.DocTraceError, OSError):
        return
    if rep.blocking:
        fix = ("awb doc clean %s --fix --in-place" % path.name if rep.kind in doctrace.OFFICE
               else "build it again from its source with awb pdf")
        raise XchgError("the file carries traces of a tool or a name (%s): %s, then put it again"
                        % (doctrace.blocking_summary(rep), fix))


def put(path: Path, as_name: str | None = None, image: bool = False, reason: str | None = None,
        kind_word: str | None = None, lang: str | None = None, mirror_image: bool = False,
        place: str | None = None) -> str:
    from awb import putcopy
    from awb.tcp import putpictures

    if mirror_image and (config.is_work_user() or os.environ.get("CLAUDECODE")
                         or os.environ.get("CLAUDE_CODE_ENTRYPOINT")):
        raise XchgError("--internal-image is for the owner's own terminal, never a session")
    root, code, _ = _project()
    path = Path(os.path.abspath(path))
    if not path.is_relative_to(Path(os.path.abspath(root))):
        raise XchgError("the file to put must be inside this project")
    if as_name is not None and (not os.path.splitext(as_name)[1] or deliverables.split_file(as_name) is not None
                                and not deliverables.split_file(as_name)[2]):
        # an --as name without an extension takes the file's own (2026-12-09: "--as partner-mail" of a page gave a
        # key without .html and no page beside an md)
        as_name += path.suffix
    name = as_name or path.name
    if not valid_name(name):
        raise XchgError("a name without a folder")
    if kind_word is not None:
        kind_word = kind_word.strip().lower()
        if not KIND_RE.fullmatch(kind_word):
            raise XchgError("--kind takes one word of 2 to 20 letters a-z (offer, mapping, sizing)")
    if lang is not None:
        lang = lang.strip().lower()
        if not LANG_RE.fullmatch(lang):
            raise XchgError("--lang takes the two letters of the language (de, en, ru)")
    if image and not (reason and len(reason.strip()) >= 10):
        raise XchgError("--image needs a reason of one line: what it shows and that you checked it for names")
    if image:
        reason = _public_text(reason, "checked image; private reason withheld")
    with tempfile.TemporaryDirectory(prefix="awb-put-") as tmp:
        snapshot = Path(tmp) / ("source" + path.suffix)
        try:
            with _directory(path.parent) as directory, _regular(directory, path.name) as source:
                with open(snapshot, "xb") as target:
                    shutil.copyfileobj(source, target)
        except FolderError as err:
            if err.missing:
                raise XchgError("the file to put is not there: check the path (it is read from the folder the "
                                "command runs in)") from None
            raise XchgError("the file to put cannot be read safely (%s)" % err) from None
        except (OSError, ValueError):
            raise XchgError("the file to put cannot be read safely") from None
        # A page whose every image is a picture the owner released into this project passes without --internal-image
        # (ask 2026-12-17-tcp-bqxi-4); any other image keeps the rule of today
        released = None
        rel_dir = path.parent.relative_to(Path(os.path.abspath(root))).as_posix()
        if not mirror_image and putpictures.page_kind(snapshot.name) and _embeds_picture(snapshot):
            released = putpictures.session_check(Path(os.path.abspath(root)), snapshot, rel_dir)
        # The picture check and scrubber see the same private snapshot, including its real suffix.
        problems = check_problems(snapshot, image=image, mirror_image=mirror_image or bool(released and released.ok),
                                  names=False)
        if problems:
            if released is not None and released.others:
                problems.append("no release passes it: %s" % "; ".join(released.others[:5]))
            raise XchgError("; ".join(problems))
        _refuse_traces(snapshot, path)
        # a deliverable NAME-VERSION.EXT (awb/deliverables.py, the owner's word of 2026-12-15): the registered
        # version, a raised one when the content changed and the earlier object of the name replaced
        try:
            deliverable = deliverables.check_put(root, name, snapshot)
        except deliverables.DeliverableError as err:
            raise XchgError(str(err)) from None
        line = putcopy.review_line(root, snapshot)
        copy = Path(tmp) / "upload"
        secrets = putcopy.scrub(snapshot, copy)
        # task BK1: no key in the request; the key service builds the readable key from these
        req = {"op": "obs", "method": "PUT", "project": code, "name": name, "review": line}
        req.update({k: v for k, v in (("kind", kind_word), ("lang", lang), ("as", as_name), ("place", place))
                    if v is not None})
        if image:
            req.update(image=True, reason=reason)
        if released is not None and released.ok:
            # the key service checks the pictures once more against its own release record (the vault side)
            req["pictures"] = {"dir": putpictures.clean_dir(rel_dir) or ""}
        if deliverable is not None:
            # the key is the file name of the scheme, never the kind word
            req.update({"as": name, "replace": True})
        a = _ok(_call(req, upload=copy))
    key = a.get("key")
    if not (isinstance(key, str) and put_key_ok(key, code)):
        raise XchgError("the key service named no key of this project for the put")
    if image:
        _log_image(root, key.rsplit("/", 1)[-1], reason)
    if deliverable is not None:
        try:
            deliverables.record_put(root, deliverable)
        except (OSError, deliverables.DeliverableError):
            print("awb xchg: the put stands, but %s could not record it" % deliverables.FILE, file=sys.stderr)
    secrets += int(a.get("secrets", 0) or 0)
    # the lines of the key service are its fixed ones; they never carry the name; an --as name it did not use
    # is not repeated either
    notes = [n for n in a.get("notes") or () if n in (AS_NOT_USED, KIND_NOT_USED, INDEX_NOT_WRITTEN,
                                                       MAIL_PLACED)]
    shown = _public_text(path.name if AS_NOT_USED in notes else name, "file")
    lines = ["put: %s as %s (%d bytes); the owner gets a mail" % (shown, key, a.get("size", 0))]
    lines += ["put: %s" % n for n in notes]
    if released is not None and released.ok:
        lines.append(_public_text(putpictures.put_line(released), "put: the pictures of the page came from a release"))
    if deliverable is not None:
        lines.append("put: deliverable %s at version %s%s (%s); a changed file needs awb deliverable bump %s first"
                     % (deliverable["name"], deliverable["version"], ", newly recorded" if deliverable["new"] else "",
                        deliverables.FILE, deliverable["name"]))
    page = a.get("page")
    page = page if isinstance(page, str) and put_key_ok(page, code) else None
    if page:
        lines.append("put: the same text as HTML as %s (open it, select all, paste into the mail)" % page)
    archived = int(a.get("archived") or 0)
    if archived:
        lines.append("put: %d file(s) of older issues moved to _archive/ (a newer issue of the name is %d days old)"
                     % (archived, bucket_layout.ISSUE_DAYS))
    print(putcopy.put_line(line, secrets), file=sys.stderr)      # beside the lines of the objects
    # the HTML first: it is what he opens and pastes into the mail (2026-12-09)
    lines.append(get_it_line(a.get("bucket"), page or key))
    return "\n".join(lines)


def get_it_line(bucket, key: str) -> str:
    """Where a put file is and how to get it, in one line (his rule of 2026-10-27: no link to a file). The laptop's
    awb clean fetch reads the owner bucket only, never the lab bucket: Total Commander."""
    name = bucket if isinstance(bucket, str) and re.fullmatch(r"[a-z0-9][a-z0-9.-]{1,62}", bucket) else "the lab bucket"
    return ("get it: Total Commander, bucket %s, folder %s (awb clean fetch on the laptop reads only the owner "
            "bucket)" % (name, key.rsplit("/", 1)[0] + "/"))


def _public_text(text: str, fallback: str) -> str:
    """Metadata is output too. A text with a control character shows as `fallback`; a name or a secret in it does not
    (B-089: no content check)."""
    if any(unicodedata.category(c).startswith("C") for c in text):
        return fallback
    return text


def _log_image(root: Path, ident: str, reason: str) -> None:
    reason = _public_text(reason, "checked image; private reason withheld")
    try:
        with _directory(root / "evidence") as directory, _regular(
                directory, "images-put.log", os.O_RDWR | os.O_CREAT | os.O_APPEND) as stream:
            fcntl.flock(stream, fcntl.LOCK_EX)
            stream.write(("%s\t%s\t%s\n" % (datetime.datetime.now().isoformat(timespec="seconds"), ident,
                                               " ".join(reason.split()))).encode("utf-8"))
    except (OSError, FolderError):
        raise XchgError("the image log cannot be updated safely (evidence/images-put.log of the project)") from None


def puts(code: str, tidy: bool = False, answer: dict | None = None) -> list[dict]:
    """Every put of `code` in both layouts as {"key", "size"} (the op PUTS of the key service): the files at the top
    of `<YYYY-MM>/<code>/` and in its `src/` and, until the move, the old keys under `<code>/from-session/`.
    INDEX.md, in/, input/ and _archive/ are the key service's, the take's and the archive's, never listed. With `tidy` the
    service first moves the older issues of a name to _archive/ (`awb xchg list`); `answer` takes its counts."""
    req = {"op": "obs", "method": "PUTS", "project": code}
    if tidy:
        req["tidy"] = True
    a = _ok(_call(req))
    if answer is not None:
        answer.update({k: int(a.get(k) or 0) for k in ("archived", "archive_failed", "input")})
    return [o for o in a.get("objects", []) if isinstance(o.get("key"), str)
            and (o["key"].startswith("%s/%s" % (code, FROM)) or put_key_ok(o["key"], code))]


def in_src(key: str) -> bool:
    """A put that lies in src/ of its project folder (2026-12-09): `<YYYY-MM>/<code>/src/<name>`."""
    parts = key.split("/")
    return len(parts) == 4 and parts[2] + "/" == bucket_layout.SRC


def put_list() -> list[str]:
    """What the project put: the kind (its INDEX.md row, the kind folder of a key of task BK1, - for an older key),
    the key and its size; what he sends first, then src/, then the keys of the old layout, each newest day first.
    INDEX.md is the key service's own and not listed. The list first moves the older issues of a name to _archive/
    (`puts` with tidy)."""
    _, code, _ = _project()
    counts: dict = {}
    objs = sorted(puts(code, tidy=True, answer=counts), key=lambda o: (put_day(o) or "", o["key"]), reverse=True)
    old = [o for o in objs if o["key"].startswith("%s/" % code)]
    objs = [o for o in objs if o not in old and not in_src(o["key"])] + [o for o in objs if in_src(o["key"])] + old
    lines = ["%-12s %s  %d bytes" % (o.get("kind") or "-", o["key"], o["size"]) for o in objs]
    if counts.get("archived"):
        lines.append("moved %d file(s) of older issues to _archive/ (a newer issue of the name is %d days old)"
                     % (counts["archived"], bucket_layout.ISSUE_DAYS))
    if counts.get("archive_failed"):
        lines.append("%d move(s) to _archive/ failed; the files stay where they are" % counts["archive_failed"])
    if counts.get("input"):
        lines.append("input/: %d sanitised copies of the intake (the key service's, read only)"
                     % counts["input"])
    return lines


def _pair_of(o: dict, objs: list[dict]) -> list[dict]:
    """The other half of a Markdown put and its HTML page among `objs`: the same stem, .md beside .html, at the top
    or in src/ of the same folder (or beside it in the old layout)."""
    stem, ext = os.path.splitext(o["key"])
    if ext not in (".md", ".html"):
        return []
    want = ".html" if ext == ".md" else ".md"

    def home(key: str) -> str:
        return key.replace("/" + bucket_layout.SRC, "/", 1) if in_src(key) else key

    return [p for p in objs if p is not o and os.path.splitext(p["key"])[1] == want
            and home(os.path.splitext(p["key"])[0]) == home(stem)]


def _named_puts(code: str, objs: list[dict], keys: list[str]) -> list[dict]:
    """The puts of `objs` that `keys` name, each key full (`2026-10/<code>/notes.md`) or relative to the project's
    folder (`notes.md`, also for `src/notes.md`, or `src/notes.md`, `from-session/2026-10-01/a.md` of the old
    layout). A key that names no put of this project (another project's, one it never put, INDEX.md, in/) refuses
    the whole call in one line, so nothing is deleted."""
    own = re.compile(r"(?:\d{4}-\d{2}/)?%s(?:/%s)?" % (re.escape(code), re.escape(bucket_layout.SRC.rstrip("/"))))
    picked, refused = [], []
    for key in keys:
        hits = [o for o in objs if o["key"] == key or (o["key"].endswith("/" + key) and
                                                     own.fullmatch(o["key"][:-len(key) - 1]))]
        if len(hits) == 1:
            if hits[0] not in picked:
                picked.append(hits[0])
        else:
            refused.append(key)
    if refused:
        raise XchgError("not a put of %s, nothing deleted: %s (awb xchg list shows its keys)"
                        % (code, ", ".join(refused)))
    return picked


def clean(code: str, older_than: str | None = None, go: bool = False, keys: list[str] | None = None) -> list[str]:
    """What the project put into the lab bucket (both layouts, `puts`), with `older_than` only the puts of a day
    before it (the date folder of the old layout, the German stamp of the layout of 2026-12-05; a put without either
    is kept by an age filter), with `keys` only the puts they name (`_named_puts`, any other key refuses the call);
    deleted through the key service with `go` (each one a row of state deleted in RESOURCES.md; the service drops
    its INDEX.md row), else only listed. The service refuses every key outside the project's own folders."""
    root, own, _ = _project()
    if code != own:
        raise XchgError("clean names the code of this project (SCOPE.md), not another one")
    if keys and older_than is not None:
        raise XchgError("--key and --older-than do not go together")
    if older_than is not None:
        try:
            datetime.date.fromisoformat(older_than)
        except ValueError:
            raise XchgError("--older-than takes a date as YYYY-MM-DD") from None
    picked = []
    objs = puts(code)
    if keys:
        named = _named_puts(code, objs, keys)
        # a Markdown and its HTML page are one letter: --key of either deletes both (2026-12-09)
        objs = named + [p for o in named for p in _pair_of(o, objs) if p not in named]
        objs = [o for n, o in enumerate(objs) if o not in objs[:n]]
    for o in objs:
        if older_than is not None:
            day = put_day(o)
            if day is None or day >= older_than:
                continue            # its age is unknown or not old enough: an age filter keeps it
        picked.append(o)
    if not picked:
        return ["nothing to delete of what %s put" % code]
    if not go:
        return ["would delete %s (%d bytes)" % (o["key"], o["size"]) for o in picked] + \
            ["%d object(s); run again with --go to delete them" % len(picked)]
    lines, rows = [], []
    today = datetime.date.today().isoformat()
    try:
        for o in picked:
            key = o["key"]
            _ok(_call({"op": "obs", "method": "DELETE", "key": key, "project": code}))
            lines.append("deleted %s" % key)
            rows.append("| from-session | %s | obs object, lab bucket | eu-de | small | none | deleted | awb xchg "
                        "clean %s |\n" % (key.replace("|", "\\|"), today))
    finally:
        # a delete that fails half way still leaves a row for every object already gone
        if rows:
            with open(root / "RESOURCES.md", "a", encoding="utf-8") as f:
                f.writelines(rows)
    lines.append("%d object(s) deleted, %d row(s) in RESOURCES.md" % (len(picked), len(rows)))
    return lines


def leftovers(code: str) -> int | None:
    """Files left in the project's in/ (both layouts) and of its puts in the lab bucket, None when the key service
    cannot say."""
    try:
        a = _call({"op": "obs", "method": "PUTS", "project": code})
        if not a.get("ok"):
            return None
        return len(a.get("objects", [])) + int(a.get("in") or 0)
    except Exception:
        return None


def put_day(o: dict) -> str | None:
    """The German day of a put ({"key", "date"} of the op PUTS): the date of its INDEX.md row, else the date folder
    of the old layout or the stamp of a name issued again (`...-2026-12-05-1815.md`); None when nothing says it."""
    date = o.get("date")
    if isinstance(date, str) and re.fullmatch(r"\d{4}-\d{2}-\d{2}", date):
        return date
    key = o["key"]
    parts = key.split("/")
    if len(parts) in (4, 5) and re.fullmatch(r"\d{4}-\d{2}-\d{2}", parts[2]):
        return parts[2]
    m = re.search(r"-(\d{4}-\d{2}-\d{2})-\d{4}(?:-\d{1,2})?(?:\.[a-z0-9]{1,5})?$", parts[-1])
    return m.group(1) if m else None


# --------------------------------------------------------------------------- command line


def _transport_error(err: Exception) -> str:
    if type(err).__name__ != "KeysError":
        return type(err).__name__
    # Only fixed messages from the transport may be shown; exception values are not a protocol.
    text = str(err)
    if text in ("the key service is not running", "the key service refused this user",
                "the file is larger than the limit of keys.conf (max_mb)",
                "the key service gave no readable answer", "the file from the key service ended early"):
        return text
    return "the key service request failed"


def _ask_refusal(what: str, command: str | None) -> int | None:
    """Exit 1 with one line when this folder is an ask project (awb/askkind.py): no material enters it; None
    otherwise. `awb inbox list` still runs, and `awb xchg put` hands a result of the project out (owner's request
    2026-11-24, ask 2026-11-24-tcp-s2z5-1: outbound only, the put checks the file as for every project)."""
    from awb import askkind, hooks

    if command in (None, "list") and what == "inbox":
        return None
    if what == "xchg" and command == "put":
        return None
    root = hooks.project_root(os.getcwd())
    if root is not None and askkind.folder_refuses(root):
        print("awb %s: %s" % (what, askkind.MATERIAL_LINE % root.name), file=sys.stderr)
        return 1
    return None


def main_inbox(argv: list[str] | None = None) -> int:
    from awb.cli import SafeParser

    ap = SafeParser(prog="awb inbox", description="Take a file the owner dropped into an inbox.")
    sub = ap.add_subparsers(dest="command")
    t = sub.add_parser("take", help="take the file he describes from either inbox into this project")
    t.add_argument("words", nargs="*", help="his words for the file: what it is or a part of its name; | between "
                                            "several ways of saying it")
    t.add_argument("--id", dest="ids", action="append", default=[], help="a file awb inbox list showed (repeat)")
    t.add_argument("--all", dest="take_all", action="store_true", help="every file of both inboxes")
    t.add_argument("--outbox", action="store_true", help="the copies of this project's own awb import from the "
                                                         "outbox into input/")
    t.add_argument("--project", default=None)
    t.add_argument("--customer", default=None, help="the customer code; it only has to agree with the project's "
                                                    "customer")
    sub.add_parser("list", help="both inboxes: id, kind, size and time")
    try:
        args = ap.parse_args(argv)
    except SystemExit as exc:
        return 0 if exc.code == 0 else 2
    if not args.command:
        ap.print_help()
        return 2
    refused = _ask_refusal("inbox", args.command)
    if refused is not None:
        return refused
    try:
        if args.command == "take" and args.outbox:
            if args.words or args.ids or args.take_all or args.project or args.customer:
                raise XchgError("--outbox takes no words, --id, --all, --project or --customer")
            text, ok = take_outbox()
            print(text)
            return 0 if ok else 1
        if args.command == "take":
            text, ok = take(" ".join(args.words), args.project, args.customer, args.ids, args.take_all)
            print(text)
            return 0 if ok else 1
        for line in inbox_list() or ["both inboxes are empty"]:
            print(line)
        return 0
    except XchgError as err:
        text = str(err)
        print(text if codes.HOLD_LINE_RE.match(text) else "awb inbox: %s" % text, file=sys.stderr)
        return 1
    except Exception as err:
        print("awb inbox: %s" % _transport_error(err),
              file=sys.stderr)
        return 2


def main_xchg(argv: list[str] | None = None) -> int:
    from awb.cli import SafeParser

    ap = SafeParser(prog="awb xchg", description="Results of this project into its folder of the lab bucket.")
    sub = ap.add_subparsers(dest="command")
    pt = sub.add_parser("put", help="a file into <YYYY-MM>/<code>/ of the lab bucket")
    pt.add_argument("file")
    pt.add_argument("--as", dest="as_name", default=None, metavar="NAME",
                    help="a plain file name whose stem goes into the key")
    pt.add_argument("--image", action="store_true")
    pt.add_argument("--reason", default=None)
    pt.add_argument("--internal-image", dest="mirror_image", action="store_true",
                    help="owner only: let an HTML or Markdown file with an embedded or linked image cross")
    pt.add_argument("--kind", dest="kind_word", default=None, metavar="WORD",
                    help="the kind word of the key and its folder: offer, mapping, sizing (default doc)")
    pt.add_argument("--lang", default=None, metavar="XX",
                    help="the language of the key, de, en, ru (default: read from the text)")
    where = pt.add_mutually_exclusive_group()
    where.add_argument("--front", dest="place", action="store_const", const=bucket_layout.FRONT,
                       help="at the top of the folder whatever the suffix (a script that is the deliverable)")
    where.add_argument("--src", dest="place", action="store_const", const=bucket_layout.SOURCE,
                       help="into src/ whatever the suffix")
    where.add_argument("--mail", dest="place", action="store_const", const=bucket_layout.MAIL,
                       help="a mail draft for the owner to send: into emails/ of the folder, its page beside it")
    sub.add_parser("list", help="what this project put: kind and key")
    cl = sub.add_parser("clean", help="delete what this project put")
    cl.add_argument("code")
    cl.add_argument("--older-than", default=None, help="only date folders before this date (YYYY-MM-DD)")
    cl.add_argument("--key", dest="keys", action="append", default=[], metavar="KEY",
                    help="only this put, the key as awb xchg list shows it, full or relative to the project's "
                         "folder (repeat); a key this project never put refuses the call")
    mode = cl.add_mutually_exclusive_group(required=True)
    mode.add_argument("--dry-run", action="store_true", help="list what would be deleted")
    mode.add_argument("--go", action="store_true", help="delete and record the rows in RESOURCES.md")
    try:
        args = ap.parse_args(argv)
    except SystemExit as exc:
        return 0 if exc.code == 0 else 2
    if not args.command:
        ap.print_help()
        return 2
    refused = _ask_refusal("xchg", args.command)
    if refused is not None:
        return refused
    try:
        if args.command == "put":
            print(put(Path(args.file), args.as_name, args.image, args.reason, args.kind_word, args.lang,
                      args.mirror_image, args.place))
        elif args.command == "clean":
            for line in clean(args.code, args.older_than, args.go, args.keys):
                print(line)
        else:
            for line in put_list() or ["nothing put yet"]:
                print(line)
        return 0
    except XchgError as err:
        print("awb xchg: %s" % err, file=sys.stderr)
        return 1
    except Exception as err:
        print("awb xchg: %s" % _transport_error(err),
              file=sys.stderr)
        return 2


main = main_xchg

# The service side, awb/tcp/keys_exchange.py (F1 step 7): its names are reached through this module (awb/parts.py),
# the session side's from_in, hold_line, put_key_ok and put_kind too.
from awb.tcp import keys_exchange  # noqa: E402,F401
