"""The service side of the exchange (awb/tcp/xchg.py): what runs inside the key service.

A part of the exchange (F1 step 7). The key service calls these with its settings, its tenants and its OBS client
(`Context`): `serve_obs` for the session's calls on the two buckets, `serve_inbox_find` and `serve_take_lab` and
`serve_take_owner` for a take, `serve_owner_has` and `serve_owner_folder` for the owner's folder `in/`,
`serve_web_put_in` and `serve_web_read` for the owner's console, `authorise_put` before the bytes of a put. The
docstring of awb/tcp/xchg.py says what each refuses. The session side and the owner's settings stay in xchg.py;
every name of this module is still reached through it (awb/parts.py).
"""
from __future__ import annotations

import datetime
import hashlib
import hmac
import os
import re
import shutil
import tempfile
import threading
from pathlib import Path

from awb import bucket_layout, codes, config, parts
from awb.tcp.xchg import (DIFFERS_LINE, FIND_MAX, FROM, IN, INBOX, INBOXES, STALE_LINE, XchgError, _CODE_RE, _CUST_RE, _ID_RE,
                          _ID_SECRET, check_problems, match, suffix, valid_name)


class Context:
    """What the key service hands the exchange: its settings, the tenants, a way to make an OBS client, the paths,
    a check of a project code and a notice to the owner."""

    def __init__(self, settings: dict, keys_of, obs_client, paths_fn, active_project, notify):
        self.settings = settings
        self.keys_of = keys_of              # alias -> obs.Keys of the lab role, or None
        self.obs_client = obs_client        # (bucket, keys) -> obs.Client
        self.paths_fn = paths_fn
        self.active_project = active_project  # code -> Project or None
        self.notify = notify                # (subject, message) -> None

    def client(self, which: str):
        tenant = self.settings.get("bucket_tenant")
        keys = self.keys_of(tenant) if tenant else None
        if keys is None:
            raise XchgError("the exchange is not set up: bucket_tenant in keys.conf names no tenant with a lab key")
        bucket = self.settings["lab_bucket" if which == "lab" else "owner_bucket"]
        return self.obs_client(bucket, keys)

    def max_bytes(self) -> int:
        try:
            return max(1, int(self.settings.get("max_mb") or bucket_layout.MAX_MB)) * 1024 * 1024
        except ValueError:
            return bucket_layout.MAX_MB * 1024 * 1024


_MONTH_FOLDER_RE = re.compile("^(%s)/(%s)/" % (bucket_layout.MONTH, codes.TCP_PROJECT_WIDE))


def own_folder(key: str, project: str | None, folder: str | None = None) -> str | None:
    """The folder `<YYYY-MM>/<code>/` of the layout of 2026-12-05 that `key` lies in, when it is `project`'s and, with
    `folder` (the project's own month folder, lab_folder), exactly that one."""
    m = _MONTH_FOLDER_RE.match(key) if isinstance(key, str) else None
    if not (m and project and m.group(2) == project) or (folder is not None and m.group(0) != folder):
        return None
    return m.group(0)


def allowed_key(key: str, method: str, project: str | None, folder: str | None = None) -> bool:
    """The object keys a session may touch: a file of an inbox (shared/inbox/, the old inbox/) to look at (head),
    and inside its own active project's folders: `<YYYY-MM>/<code>/` (in/ and its results) and, until the move, the
    old `<code>/in/` and `<code>/from-session/`; never its emails/ (the correspondence enters through the intake
    alone). A put by key only into from-session/ (the old put-<hex> form; every
    other put has the key the service builds, and in/ is written by serve_take_lab with a copy of the service). A
    get or a delete of the lab inbox goes through serve_take_lab alone, so the name check of the service cannot be
    skipped (F6). `folder` is the project's month folder (lab_folder); without it no key of the new layout passes.
    Under `_archive/` of that folder a session reads and never deletes (review of 2026-12-06, G1: the old layout kept
    `<code>/_archive/` out of a session's reach, the new one put it inside the project's folder)."""
    if not isinstance(key, str) or not key or key.startswith("/") or ".." in key.split("/") or "//" in key or \
            any(ord(ch) < 32 or ord(ch) == 127 for ch in key):
        return False
    rel = bucket_layout.inbox_rel(key)
    if rel is not None:
        return method == "HEAD" and all(valid_name(part) for part in rel.split("/"))
    if project and _CODE_RE.match(project):
        mine = own_folder(key, project, folder) if folder is not None else None
        if mine is not None and len(key) > len(mine):
            if key.startswith(mine + bucket_layout.EMAILS):
                # the correspondence (the owner's word of 2026-12-11) enters through the intake alone, never raw; the
                # mail drafts of --mail (2026-12-18) lie there too and are written by the key service alone
                return False
            if key.startswith((mine + bucket_layout.ARCHIVE + "/", mine + bucket_layout.INPUT)):
                # the older versions are kept and input/ is the key service's (the sanitised copies of the intake):
                # read, never deleted by a session
                return method in ("GET", "HEAD")
            return method in ("GET", "HEAD", "DELETE")
        for sub in (IN, FROM):
            base = "%s/%s" % (project, sub)
            if key.startswith(base) and len(key) > len(base):
                return method in ("GET", "HEAD", "DELETE") or (method == "PUT" and sub == FROM)
    return False


def allowed_prefix(prefix: str, project: str | None, folder: str | None = None) -> bool:
    if prefix in INBOXES:
        return True
    if not (project and _CODE_RE.match(project)):
        return False
    if folder is not None and own_folder(prefix, project, folder) and prefix in (folder, folder + IN,
                                                                                folder + bucket_layout.SRC,
                                                                                folder + bucket_layout.INPUT):
        return True
    return prefix in ("%s/%s" % (project, IN), "%s/%s" % (project, FROM))


def lab_folder(ctx: "Context", project: str) -> str:
    """`<YYYY-MM>/<code>/` of the lab bucket: the month the project started (the created date of its row), as in the
    owner bucket (the layout of 2026-12-05, the rule of 2026-12-06). A row without that date takes the one folder of
    the project the lab bucket already holds, under whatever month it lies; only when there is none yet the German
    month of today names the folder the first write makes, and every later call finds that one. So the folder never
    moves with the month (review of 2026-12-06, G5). A project with folders under two months is refused."""
    from awb import bucket, when

    row = ctx.active_project(project) if ctx is not None else None
    month = str(getattr(row, "created", "") or "")[:7]
    if re.fullmatch(bucket_layout.MONTH, month):
        return bucket_layout.folder_of(month, project)
    if ctx is not None:
        try:
            found = bucket.find_folder(ctx.client("lab"), project)
        except bucket.BucketError as err:
            raise XchgError(str(err)) from None
        if found is not None:
            return found
    return bucket_layout.folder_of(when.local(_now()).strftime("%Y-%m"), project)


def lab_puts(ctx: "Context", c, project: str) -> list[tuple[str, int]]:
    """(key, size) of every put of `project` in both layouts: the files of the form put_form "flat" at the top of
    its folder and in its src/, and every object under the old `<code>/from-session/` (older names too, as the old
    listing gave them). INDEX.md, in/ and _archive/ are left out; `awb fetch` takes the keys of put_key_ok alone."""
    return [(k, size) for k, size, _ in _flat_listing(c, lab_folder(ctx, project), project)] + \
        _old_puts(c, project)


def _flat_listing(c, folder: str, project: str) -> list[tuple[str, int, str]]:
    """(key, size, LastModified) of the puts of the layout of 2026-12-05 in `folder`: its top, then its src/, then
    its emails/ (the mail drafts of --mail, 2026-12-18), each key once."""
    out, seen = [], set()
    for prefix in (folder, folder + bucket_layout.SRC, folder + bucket_layout.EMAILS):
        lst = c.list(prefix, "/")
        for k, size, _ in lst.objects:
            if k not in seen and put_form(k, project) == "flat":
                seen.add(k)
                out.append((k, size, (getattr(lst, "modified", None) or {}).get(k, "")))
    return out


def _old_puts(c, project: str) -> list[tuple[str, int]]:
    old = "%s/%s" % (project, FROM)
    return [(k, size) for k, size, _ in c.list(old).objects if not k.endswith("/") and k != old + INDEX]


CALLER_LINE = ("refused: the exchange works for %s (the project of this folder's key token) and never for the code "
               "a request names")
"""The one line of an exchange op whose project differs from the caller of the folder token (F3 of the review of
2026-11-26): the caller's code only, never the code the request wrote."""


def caller_fence(req: dict, caller: str | None) -> None:
    """F3: the key service passes the project of the folder token as `caller` (None for the owner, the console and a
    call without a token); a request of a caller that names another project is refused."""
    if isinstance(caller, str) and codes.is_project_code(caller) and req.get("project") != caller:
        raise XchgError(CALLER_LINE % caller)


def serve_obs(ctx: Context, req: dict, body_path: Path | None, caller: str | None = None) -> tuple[dict, Path | None]:
    """One object call of a session on the lab bucket. Returns the answer and, for a GET, a file to stream."""
    from awb import obs

    caller_fence(req, caller)
    method = str(req.get("method") or "").upper()
    project = req.get("project")
    if project is not None and ctx.active_project(project) is None:
        raise XchgError("the project is not an active project")
    c = ctx.client("lab")
    if method == "LIST":
        prefix = req.get("prefix") or ""
        if not allowed_prefix(prefix, project, lab_folder(ctx, project) if isinstance(project, str) else None):
            raise XchgError("a listing is allowed for inbox/ and the project's own folders only")
        objs = [(k, size) for k, size, _ in c.list(prefix).objects if not k.endswith("/")]
        names = [k[len(prefix):] for k, _ in objs]
        hidden = _name_hits(names, ctx.paths_fn()) if prefix in INBOXES else set()
        rows = [{"name": n, "size": s} for i, (n, (_, s)) in enumerate(zip(names, objs)) if i not in hidden]
        return {"ok": True, "objects": rows, "withheld": len(hidden)}, None
    if method == "PUTS":
        # every put of the project in both layouts, full keys (the layout of 2026-12-05: a project's puts lie at the
        # top of <YYYY-MM>/<code>/, older ones still under <code>/from-session/ until the move)
        if not (isinstance(project, str) and _CODE_RE.match(project)):
            raise XchgError("a listing of puts names the project")
        moved = None
        if req.get("tidy"):
            # awb xchg list: the older issues of a name whose newer issue is ISSUE_DAYS old go to _archive/ first
            with _PUT_LOCK:
                moved = archive_issues(ctx, c, project)
        taken = sum(1 for prefix in (lab_folder(ctx, project) + IN, "%s/%s" % (project, IN))
                    for k, _, _ in c.list(prefix).objects if not k.endswith("/"))
        rows = {r["key"]: r for r in read_index(ctx, c, project)}
        objects = []
        for k, n in lab_puts(ctx, c, project):
            r = rows.get(k, {})
            # "row": INDEX.md has a row of the key; its fetched "no" then wins over the owner's local record (G2)
            objects.append({"key": k, "size": n, "fetched": r.get("fetched", "no"), "date": r.get("date"),
                            "kind": r.get("kind") or put_kind(k), "row": bool(r)})
        inputs = sum(1 for k, _, _ in c.list(lab_folder(ctx, project) + bucket_layout.INPUT).objects
                     if not k.endswith("/"))
        answer = {"ok": True, "objects": objects, "in": taken, "input": inputs}
        if moved is not None:
            answer.update(archived=moved["archived"], archive_failed=moved["failed"])
        return answer, None
    if method == "COPY":
        raise XchgError("a file of the lab inbox is taken with op take_lab, which checks it first")
    key = req.get("key")
    if method == "FETCHED":
        # awb fetch marks a key it downloaded in INDEX.md (task BK1); keys.py lets the owner's processes alone
        if not (isinstance(project, str) and put_key_ok(key, project)):
            raise XchgError("a fetched mark names a put of the project")
        with _PUT_LOCK:
            rows, marked = read_index(ctx, c, project), False
            for r in rows:
                # the HTML page fetched marks the row of its Markdown (2026-12-09: the md lies in src/, which a plain
                # fetch leaves alone)
                if (r["key"] == key or _page_of(r["key"], rows, project) == key) and r["fetched"] == "no":
                    r["fetched"], marked = _now().date().isoformat(), True
            if marked:
                write_index(c, project, rows, ctx)
        return {"ok": True, "marked": marked}, None
    if method == "ARCHIVE":
        # awb fetch moves the puts fetched ARCHIVE_DAYS or more days ago into _archive/ (task BK4); keys.py lets the
        # owner's processes alone, as for FETCHED
        if not (isinstance(project, str) and _CODE_RE.match(project)):
            raise XchgError("an archive names the project")
        return archive_fetched(ctx, c, project), None
    if method == "PUT" and key is None:
        pass                                # task BK1: the key service builds the key (authorise_put)
    elif method not in ("GET", "HEAD", "PUT", "DELETE") or not allowed_key(
            key, method, project, lab_folder(ctx, project) if isinstance(project, str) else None):
        raise XchgError("the object call is outside inbox/ and the project's own folders")
    if method == "HEAD":
        h = c.head(key)
        return {"ok": True, "exists": h is not None, "size": int((h or {}).get("Content-Length", 0) or 0)}, None
    if method == "DELETE":
        if key in index_keys(ctx, project):
            raise XchgError("INDEX.md is written by the key service; it goes with the last put")
        c.delete(key)
        try:
            with _PUT_LOCK:
                rows = read_index(ctx, c, project)
                if any(r["key"] == key for r in rows):
                    write_index(c, project, [r for r in rows if r["key"] != key], ctx)
        except (OSError, obs.OBSError):
            pass                            # the object is gone; the next put drops its row
        return {"ok": True}, None
    if method == "PUT":
        if body_path is None:
            raise XchgError("a put needs its bytes")
        # every put of a session: the key of put_key_ok and the picture rules (task GT, B-089)
        authorise_put(ctx, req)
        notes, built, moved = [], key is None, None
        if built:
            # task BK1: the key service builds the readable key
            base, ext, kind, lang, notes = put_key_parts(ctx, req, body_path)
            ident = base.rsplit("/", 1)[-1] + ext
        else:
            ident = key.rsplit("/", 1)[-1]
        problems = put_problems(ctx, req, body_path, ident)
        if problems:
            raise XchgError("; ".join(problems))
        body, secrets, scratch = scrub_put(ctx, req, body_path)
        try:
            with _PUT_LOCK:
                if built:
                    # a registered deliverable (awb/deliverables.py) replaces the object of its name: its version
                    # is in the name and a changed content raised it before the put (the owner's word of
                    # 2026-12-15); every other put never overwrites
                    replace = req.get("replace") is True and versioned(base.rsplit("/", 1)[-1])
                    key = base + ext if replace else free_key(c, base, ext)
                    if not (own_folder(key, project, lab_folder(ctx, project)) and put_form(key, project) == "flat"):
                        raise XchgError("the key service built no valid key")
                c.put_file(key, body, "application/octet-stream")
                size = body.stat().st_size
                # the put record of the return path (B-133): a text the owner edits and sends back through in/ is
                # diffed against these bytes by the import; never fails the put
                from awb import putbase

                try:
                    putbase.record(ctx.paths_fn(), project, key, req.get("name"), body)
                except Exception:  # noqa: BLE001  the record never fails a put that went up
                    pass
                # the page is made from the bytes that went up
                name = req.get("name")
                page = put_page(c, key, name, body, project, title_ok=valid_name(name))
                if built:
                    try:
                        index_put(ctx, c, project, key, kind, lang, size, req.get("review"))
                    except (OSError, obs.OBSError):
                        notes.append(INDEX_NOT_WRITTEN)     # the put stands: a retry would only put it twice
                    # the older issues of every name whose newer issue is ISSUE_DAYS old go to _archive/; a move
                    # that fails is counted and never fails the put
                    moved = archive_issues(ctx, c, project)
        finally:
            # scrub_put returns no scratch folder (None) since B-089; Python 3.14 raises TypeError on rmtree(None)
            # even with ignore_errors, 3.12 ignored it
            if scratch is not None:
                shutil.rmtree(scratch, ignore_errors=True)
        ident = key.rsplit("/", 1)[-1]
        # the mail names the file by its checked key alone: no text the session chose (finding 18 of the review of
        # 2026-10-10, task BK1)
        ctx.notify(*exchange_mail("put", project, ident=ident, size=size))
        answer = {"ok": True, "size": size, "secrets": secrets, "key": key}
        if page:
            answer["page"] = page
        if notes:
            answer["notes"] = notes
        if moved is not None:
            answer.update(archived=moved["archived"], archive_failed=moved["failed"])
        answer["bucket"] = str(ctx.settings.get("lab_bucket") or "")
        return answer, None
    h = c.head(key)
    if h is None:
        return {"ok": True, "exists": False}, None
    size = int(h.get("Content-Length", 0) or 0)
    if size > ctx.max_bytes():
        raise XchgError("the object is larger than the limit of keys.conf (max_mb)")
    tmp = _temp_file(ctx, "awb-xchg-")
    try:
        c.get(key, tmp)
        if tmp.stat().st_size > ctx.max_bytes():
            raise XchgError("the object grew past the limit of keys.conf (max_mb)")
    except BaseException:
        tmp.unlink(missing_ok=True)
        raise
    return {"ok": True, "exists": True, "size": tmp.stat().st_size}, tmp


def _temp_file(ctx: Context, prefix: str) -> Path:
    """A new empty file of the service's temporary folder, its descriptor closed (mkstemp leaves it open)."""
    fd, name = tempfile.mkstemp(prefix=prefix, dir=_tmp_dir(ctx))
    os.close(fd)
    return Path(name)


def put_page(c, key: str, name, body_path: Path, project: str, title_ok: bool = True) -> str | None:
    """A Markdown deliverable goes out as md and HTML (task DN, 2026-10-27): after the put of the judged bytes the
    service writes the HTML page of the same bytes beside it under the same stem with .html (`put-<hex>.html`, since
    task BK1 `<code>-<kind>-<rest>.html`), rendered by bucket.md_to_html. Since 2026-12-09 the Markdown lies in src/
    and its page at the top of the folder (a Russian page in src/ beside it, `page_key`). The
    page is made from the bytes the checks judged and from nothing else. None for any other file and for bytes that
    are not UTF-8 text. With `title_ok` false the name gives no title (the stem of the key stands in for it)."""
    from awb import bucket

    ident = key.rsplit("/", 1)[-1]
    stem, ext = os.path.splitext(ident)
    named = isinstance(name, str) and os.path.splitext(name)[1].lower() in bucket.PAGE_SUFFIXES
    if not (ext == ".md" or (ext == "" and named)):
        return None
    page = page_key(key, project)
    if page is None or not put_key_ok(page, project):
        return None
    try:
        text = body_path.read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError):
        return None
    title = bucket.md_title(text, os.path.splitext(name)[0] if named and title_ok and valid_name(name) else stem)
    c.put_bytes(page, bucket.md_to_html(text, title).encode("utf-8"), "text/html")
    return page


_PUT_ID_RE = re.compile(r"^put-[0-9a-f]{12}(?:\.[a-z0-9]{1,5})?$")
_DATE_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")
HOLD_REASONS = {"intake": "the intake stopped", "withheld": "the final check withheld the copy",
                "unreadable": "the file cannot be read as text",
                "pictures": "a picture, held on the vault side until the owner looks at it: on the owner console under "
                            "Projects, Pictures, or on the terminal, where awb images list shows its file id and awb images release CUST FILEID --all puts it into input/FILEID-img/"}

# The readable key of a put (task BK1): <code>/from-session/<date>/<kind>/<code>-<kind>-<rest>[.<ext>], the rest
# being <lang>-<HHMM> or the stem of --as, with -2, -3 when the key was taken in the same minute. The date and the
# HHMM are German time (Europe/Berlin) since 2026-12-02, as he reads them; a key of before stays as it was (UTC).
KIND_RE = re.compile(r"[a-z]{2,20}")
"""The kind word of a put: the rule of awb/review.py _KIND_WORD_RE."""
LANG_RE = re.compile(r"[a-z]{2}")
DEFAULT_KIND = "doc"
STEM_MAX = 40
"""The most characters of the stem of an --as name in a key."""
CLASH_MAX = 99
"""The most puts of one key in one minute: -2 up to -99."""
_EXT_RE_PLAIN = re.compile(r"\.[a-z0-9]{1,5}")
_REST_RE = re.compile(r"[a-z0-9]+(?:-[a-z0-9]+)*")
_REST_MAX = STEM_MAX + len("-%d" % CLASH_MAX)
AS_NOT_USED = "the --as name was not used: it is no plain name"
KIND_NOT_USED = ("the --kind word was not used: the name check of the key service found a hit in the key; the kind "
                 "is doc")
"""Kept for the callers: no name check runs on a key any more (B-089), so this note is never given."""
INDEX_NOT_WRITTEN = "INDEX.md could not be rewritten; the put stands without its row there"
_PUT_LOCK = threading.Lock()
"""One put, delete, fetched mark or archive at a time picks a free key and rewrites INDEX.md."""


def _now() -> datetime.datetime:
    return datetime.datetime.now(datetime.timezone.utc)


def put_ext(name) -> str:
    """The extension a key keeps: the one of `name` in lower case when it is a plain one, else none."""
    ext = os.path.splitext(name)[1].lower() if isinstance(name, str) else ""
    return ext if _EXT_RE_PLAIN.fullmatch(ext) else ""


def put_id(digest: str, name: str) -> str:
    """The object id of a put before task BK1: put- and twelve hex digits of its bytes, and the extension when it is a
    plain one. Such keys stay valid for list, fetch and clean."""
    return "put-%s%s" % (digest[:12], put_ext(name))


def name_stem(name) -> str | None:
    """The stem of an --as name in a key: lower case, every character outside a-z, 0-9 and - becomes -, one - for a
    run of them and none at either end, at most STEM_MAX characters. None when nothing is left."""
    if not isinstance(name, str):
        return None
    # a version MAJOR.MINOR after a hyphen keeps its dot (lz-guide-de-1.3, the owner's word of 2026-12-15); every
    # other dot parts words as before
    stem = re.sub(r"[^a-z0-9.-]", "-", os.path.splitext(name)[0].lower())
    words = stem.split("-")
    words = [w if i and _VERSION_WORD_RE.fullmatch(w) else w.replace(".", "-") for i, w in enumerate(words)]
    stem = re.sub(r"-{2,}", "-", "-".join(words)).strip("-")[:STEM_MAX].strip("-.")
    stem = re.sub(r"-[0-9]{1,3}\.$", "", stem).strip("-")
    return stem or None


_VERSION_WORD_RE = re.compile(bucket_layout.VERSION_PART)
_VERSIONED_RE = re.compile(r".*-%s$" % bucket_layout.VERSION_PART)


def versioned(words: str) -> bool:
    """The words of a key end with a version MAJOR.MINOR (`lz-guide-de-1.3`): a deliverable of the scheme of
    awb/deliverables.py, whose name is his and gets no language suffix from the key service."""
    return isinstance(words, str) and bool(_VERSIONED_RE.fullmatch(words))


def readable_ok(ident: str, project: str, kind: str | None = None) -> bool:
    """`ident` is the file part of a readable key of `project`: <code>-<kind>-<rest>[.<ext>], of the kind `kind`
    when it is given (the kind folder it lies in)."""
    if not (isinstance(ident, str) and isinstance(project, str)):
        return False
    stem, dot, ext = ident.partition(".")
    if (dot and not re.fullmatch(r"[a-z0-9]{1,5}", ext)) or not stem.startswith(project + "-"):
        return False
    first, _, rest = stem[len(project) + 1:].partition("-")      # a kind word has no -
    return bool(KIND_RE.fullmatch(first)) and (kind is None or first == kind) and _rest_ok(rest)


def _rest_ok(rest: str) -> bool:
    return len(rest) <= _REST_MAX and bool(_REST_RE.fullmatch(rest))


_FLAT_NAME_RE = re.compile(bucket_layout.NAME_RE)


def put_form(key: str, project: str) -> str | None:
    """"flat" for a put of the layout of 2026-12-05 (`<YYYY-MM>/<code>/<name>` or, since 2026-12-09,
    `<YYYY-MM>/<code>/src/<name>`, a name of bucket_layout.NAME_RE),
    "readable" for one of task BK1 (`<code>/from-session/<date>/<kind>/<code>-<kind>-<rest>[.<ext>]`), "hex" for the
    oldest (`<code>/from-session/<date>/put-<hex>[.<ext>]`), None for anything else."""
    if not (isinstance(key, str) and isinstance(project, str) and _CODE_RE.fullmatch(project)):
        return None
    parts = key.split("/")
    if len(parts) == 4 and parts[2] + "/" in (bucket_layout.SRC, bucket_layout.EMAILS):
        # src/ of the folder (2026-12-09) and emails/ of a mail draft (2026-12-18): the same names
        parts = parts[:2] + parts[3:]
    if len(parts) == 3 and own_folder(key, project) and len(parts[2]) <= bucket_layout.NAME_MAX \
            and _FLAT_NAME_RE.fullmatch(parts[2]):
        return "flat"
    if len(parts) not in (4, 5) or parts[0] != project or parts[1] + "/" != FROM or not _DATE_RE.fullmatch(parts[2]):
        return None
    if len(parts) == 4:
        return "hex" if _PUT_ID_RE.fullmatch(parts[3]) else None
    return "readable" if readable_ok(parts[4], project, parts[3]) else None


def in_emails(key: str) -> bool:
    """A put that lies in emails/ of its project folder: a mail draft of --mail (2026-12-18)."""
    parts = key.split("/") if isinstance(key, str) else []
    return len(parts) == 4 and parts[2] + "/" == bucket_layout.EMAILS


def put_key_ok(key: str, project: str) -> bool:
    """A put of a session lands at <YYYY-MM>/<code>/<name> or <YYYY-MM>/<code>/src/<name> (the layout of 2026-12-05
    with src/ of 2026-12-09); put before it, at
    <code>/from-session/<date>/<kind>/<code>-<kind>-<rest>[.<ext>] (task BK1) or <code>/from-session/<date>/put-<hex>
    [.<ext>]; nowhere else."""
    return put_form(key, project) is not None


def put_kind(key: str) -> str | None:
    """The kind of a readable key of task BK1 (its kind folder), None for any other form (the kind of a flat put is
    in its INDEX.md row)."""
    parts = key.split("/")
    return parts[3] if len(parts) == 5 else None


def authorise_put(ctx: Context, req: dict) -> None:
    """Whether a put may be received at all (F8), run by the key service before it reads a byte of the upload: an
    active project and either no key (task BK1: the service builds it from kind, lang and as) or a key of the old
    form put-<hex> under its from-session/. A session never names a readable key itself."""
    project, key = req.get("project"), req.get("key")
    if not (isinstance(project, str) and ctx.active_project(project) is not None):
        raise XchgError("the project is not an active project")
    if key is None:
        kind, lang, as_name = req.get("kind"), req.get("lang"), req.get("as")
        if kind is not None and not (isinstance(kind, str) and KIND_RE.fullmatch(kind)):
            raise XchgError("--kind takes one word of 2 to 20 letters a-z")
        if lang is not None and not (isinstance(lang, str) and LANG_RE.fullmatch(lang)):
            raise XchgError("--lang takes two letters a-z")
        if as_name is not None and not isinstance(as_name, str):
            raise XchgError("--as takes a file name")
        if req.get("place") not in (None, bucket_layout.FRONT, bucket_layout.SOURCE, bucket_layout.MAIL):
            raise XchgError("one of --front, --src or --mail")
        if req.get("replace") not in (None, True):
            raise XchgError("replace is true or left out")
        return
    if not (allowed_key(key, "PUT", project) and put_form(key, project) == "hex"):
        raise XchgError("a put goes to the key the key service builds (<YYYY-MM>/<code>/<name>)")


MAIL_PLACED = ("a mail (its kind or its name says mail, reply or letter) goes into emails/ of the folder whatever "
               "the flag; next time put it with --mail")


def put_key_parts(ctx: Context, req: dict, body_path: Path) -> tuple[str, str, str, str, list[str]]:
    """(the key without its extension, the extension, the kind, the language, the lines for the session) of a new
    put, in the layout of 2026-12-05: `<YYYY-MM>/<code>/[src/]<words>[-de|-ru]` (src/ by bucket_layout.place_of or
    the session's --front or --src). The words are the stem of an --as name
    when it is a plain name, else the kind (the session's word or doc); -de or -ru when the language (its two letters
    or the guess of awb/review.py on the received bytes) is German or Russian. A key already taken gets the German
    stamp (free_key). An --as name that is no plain name gives the kind and a line that never names it. No name check
    runs on the --as name or on the key (B-089: an object name is inside)."""
    from awb import review

    project = req["project"]
    kind = req.get("kind") or DEFAULT_KIND
    lang = req.get("lang") or review.guess_language(body_path)
    lang = lang if LANG_RE.fullmatch(lang) else "en"
    ext = put_ext(req.get("name"))
    notes = []
    words = kind
    as_name = req.get("as")
    if as_name is not None:
        stem = name_stem(as_name) if valid_name(as_name) else None
        if stem is not None:
            words = stem
        else:
            notes.append(AS_NOT_USED)
    if not versioned(words):
        # a name with a version is a deliverable named by him (awb/deliverables.py): its language stays as he wrote it
        words = bucket_layout.with_lang(words, lang)
    # what he sends or opens at the top, Markdown, Russian copies and evidence in src/ (2026-12-09); --front or
    # --src of the session overrides the rule for the rare case
    place = req.get("place") or bucket_layout.place_of(words + ext, lang)
    own = req.get("name")
    own = name_stem(own) if isinstance(own, str) and valid_name(own) else ""
    if place != bucket_layout.MAIL and (bucket_layout.is_mail(words, req.get("kind")) or bucket_layout.is_mail(own)):
        # the name of the file itself counts too: without --as the words of the key are the kind (doc), and
        # `awb xchg put reply-ru.md` lay in src/ as doc-ru.md (bug hunt of 2026-12-23)
        # the owner's word of 2026-12-21: a mail and its copies lie in emails/ and nowhere else
        place = bucket_layout.MAIL
        notes.append(MAIL_PLACED)
    sub = {bucket_layout.SOURCE: bucket_layout.SRC, bucket_layout.MAIL: bucket_layout.EMAILS}.get(place, "")
    base = lab_folder(ctx, project) + sub + words
    return base, ext, kind, lang, list(dict.fromkeys(notes))


def free_key(c, base: str, ext: str, stamp: str | None = None, page: bool = True) -> str:
    """The first of base.ext, base-<stamp>.ext, base-<stamp>-2.ext ... that is not there yet and (with `page`, for a
    put) whose page (.html) is not there either: a put never overwrites, and a document issued again carries the
    German stamp (bucket_layout.stamp, `2026-12-05-1815`). A put checks the stem at the top and in src/ of its
    folder, so a Markdown in src/ and its page at the top share one name. Called under _PUT_LOCK."""
    stamp = stamp or bucket_layout.stamp(_now())
    twin = _twin_base(base) if page else None
    for tail in [""] + ["-%s" % stamp] + ["-%s-%d" % (stamp, n) for n in range(2, CLASH_MAX + 1)]:
        stems = [b + tail for b in (base, twin) if b is not None]
        if all(c.head(stem + ext) is None and (not page or ext == ".html" or c.head(stem + ".html") is None)
               for stem in stems):
            return base + tail + ext
    raise XchgError("more than %d puts of the same key in one minute" % CLASH_MAX)


def _twin_base(base: str) -> str | None:
    """The same stem in the other place of a project folder: `<M>/<code>/src/<w>` for `<M>/<code>/<w>` and back;
    None for any other base (in/, _archive/, the old layout)."""
    if not isinstance(base, str) or not _MONTH_FOLDER_RE.match(base):
        return None
    parts = base.split("/")
    if len(parts) == 4 and parts[2] + "/" == bucket_layout.SRC:
        return "/".join(parts[:2] + parts[3:])
    if len(parts) == 3:
        return "/".join(parts[:2]) + "/" + bucket_layout.SRC + parts[2]
    return None


def page_key(key: str, project: str) -> str | None:
    """The key of the HTML page of a Markdown put `key`: beside it in the old layout; in the layout of 2026-12-05 at
    the place bucket_layout.place_of gives the page (the top, src/ for a Russian one). None for a key of no put."""
    form = put_form(key, project)
    if form is None:
        return None
    stem = os.path.splitext(key.rsplit("/", 1)[-1])[0]
    if form != "flat" or key.split("/")[2] + "/" == bucket_layout.EMAILS:
        # the old layout, and a mail draft (2026-12-18): the page lies beside its Markdown
        return key.rsplit("/", 1)[0] + "/" + stem + ".html"
    name = stem + ".html"
    return own_folder(key, project) + (bucket_layout.SRC if bucket_layout.place_of(name) == bucket_layout.SOURCE
                                       else "") + name


def free_in_key(c, folder_in: str, name: str) -> str:
    """The key in `folder_in` (a project's in/) for a taken original `name`: the name itself when no object has it
    yet, else the name with the German stamp (and -2, -3 ...), as free_key gives a put. A take never replaces an
    original in silence (review of 2026-12-06, G3). Called under _PUT_LOCK."""
    stem, ext = os.path.splitext(name)
    return free_key(c, folder_in + stem, ext, page=False)


# INDEX.md beside the date folders (task BK1): one row per put, newest first, rewritten by the key service on every
# put, on a delete, on a fetched mark and on an archive (task BK4: the row of a put moved to _archive/ goes). It holds
# checked key parts and fixed words, never a free title.
INDEX = "INDEX.md"
INDEX_COLUMNS = ("date", "time", "key", "kind", "lang", "size", "review", "fetched")
_INDEX_ROW_RE = re.compile(r"\| (\d{4}-\d{2}-\d{2}) \| (\d{2}:\d{2}) \| ([^|\s]+) \| ([a-z]{2,20}) \| ([a-z]{2}) \| "
                           r"(\d{1,15}) \| (none|passed \d{4}-\d{2}-\d{2}) \| (no|\d{4}-\d{2}-\d{2}) \|")
_REVIEW_RE = re.compile(r"(?:review: )?(none|passed \d{4}-\d{2}-\d{2})")
INDEX_MAX = 4 * 1024 * 1024


def index_key(project) -> str:
    """INDEX.md of the old layout, `<code>/from-session/INDEX.md` (read until the move)."""
    return "%s/%s%s" % (project, FROM, INDEX)


def index_keys(ctx: Context, project: str) -> tuple[str, str]:
    """(INDEX.md in the project's folder of the layout of 2026-12-05, INDEX.md of the old layout)."""
    return lab_folder(ctx, project) + INDEX, index_key(project)


def read_index(ctx: Context, c, project: str) -> list[dict]:
    """The rows of INDEX.md of `project`, the one in its folder and the old one under from-session/ together (a key
    in both counts once, the new row wins); a row that does not read as one in full or names no put of the project,
    is left out."""
    rows, seen = [], set()
    for key in index_keys(ctx, project):
        for r in _read_index_at(ctx, c, project, key):
            if r["key"] not in seen:
                seen.add(r["key"])
                rows.append(r)
    return rows


def _read_index_at(ctx: Context, c, project: str, key: str) -> list[dict]:
    text = _index_text(ctx, c, key)
    return index_rows(text, project) if text is not None else []


def _index_text(ctx: Context, c, key: str) -> str | None:
    """The text of the INDEX.md at `key`, None when there is none or it is larger than INDEX_MAX."""
    h = c.head(key)
    try:
        length = int(h.get("Content-Length", 0) or 0) if h is not None else -1
    except (TypeError, ValueError):
        length = -1                         # a length that is no number reads as no INDEX.md
    if not 0 <= length <= INDEX_MAX:
        return None
    name = _temp_file(ctx, "awb-index-")
    try:
        c.get(key, name)
        if name.stat().st_size > INDEX_MAX:
            return None                     # grew past the limit after the head: never read in full
        return name.read_text(encoding="utf-8", errors="replace")
    finally:
        name.unlink(missing_ok=True)


MOVED_COLUMNS = ("date", "time", "key", "archived as")
MOVED_MAX = 1000
"""The most rows of the table of older issues moved to _archive/ that INDEX.md keeps (newest first)."""
_MOVED_ROW_RE = re.compile(r"\| (\d{4}-\d{2}-\d{2}) \| (\d{2}:\d{2}) \| ([^|\s]+) \| ([^|\s]+) \|")


def moved_rows(text: str, project: str) -> list[dict]:
    """The rows of the table "Moved to _archive/" of an INDEX.md of `project`: an older issue of a name the key
    service moved (`archive_issues`), its old key a put of the project and its new key in the project's _archive/."""
    out = []
    for line in (text or "").splitlines():
        m = _MOVED_ROW_RE.fullmatch(line.strip())
        if m and (put_form(m.group(3), project) == "flat" or input_key_ok(m.group(3), project)) \
                and own_folder(m.group(4), project) \
                and m.group(4).startswith(own_folder(m.group(4), project) + bucket_layout.ARCHIVE + "/"):
            out.append(dict(zip(("date", "time", "key", "target"), m.groups())))
    return out


def read_moved(ctx: Context, c, project: str) -> list[dict]:
    """The moved rows of INDEX.md in the project's folder (the layout of 2026-12-05 only)."""
    return moved_rows(_index_text(ctx, c, index_keys(ctx, project)[0]) or "", project)


def index_rows(text: str, project: str) -> list[dict]:
    """The rows of the text of an INDEX.md of `project` that read as one in full and name a put of the project
    (also `awb files plan`, for the fetched dates)."""
    rows = []
    for line in text.splitlines():
        m = _INDEX_ROW_RE.fullmatch(line.strip())
        form = put_form(m.group(3), project) if m else None
        if form is not None and (form != "readable" or put_kind(m.group(3)) == m.group(4)):
            rows.append(dict(zip(INDEX_COLUMNS, m.groups())))
    return rows


def index_text(project: str, rows: list[dict], moved: list[dict] | None = None,
               inputs: list[dict] | None = None) -> str:
    """The text of INDEX.md of `project`: the rows newest first and, below them, the table of the older issues moved
    to _archive/ (also the one-off move of tools/bucket_src_archive.py) and the table of the sanitised copies of the
    intake in input/ (`put_input_copy`)."""
    rows = sorted(rows, key=lambda r: (r["date"], r["time"], r["key"]), reverse=True)
    lines = ["# What %s put" % project, "",
             "Written by the key service on every put, delete and fetch. Newest first; the key is the object key in "
             "this bucket. Date and time are German time (Europe/Berlin).", "",
             "| " + " | ".join(INDEX_COLUMNS) + " |", "|" + "---|" * len(INDEX_COLUMNS)]
    lines += ["| " + " | ".join(str(r[col]) for col in INDEX_COLUMNS) + " |" for r in rows]
    if moved:
        moved = sorted(moved, key=lambda r: (r["date"], r["time"], r["key"]), reverse=True)[:MOVED_MAX]
        lines += ["", "## Moved to _archive/", "",
                  "Older issues of a name, moved once a newer issue was %d days old, and old put-<hex> names. Newest "
                  "first." % bucket_layout.ISSUE_DAYS, "",
                  "| " + " | ".join(MOVED_COLUMNS) + " |", "|" + "---|" * len(MOVED_COLUMNS)]
        lines += ["| %s | %s | %s | %s |" % (r["date"], r["time"], r["key"], r["target"]) for r in moved]
    if inputs:
        inputs = sorted(inputs, key=lambda r: (r["date"], r["time"], r["key"]), reverse=True)
        lines += ["", INPUT_TITLE, "",
                  "The sanitised copy of each file the intake took for the project, put by the key service after "
                  "the intake; never an original. Newest first.", "",
                  "| " + " | ".join(INPUT_COLUMNS) + " |", "|" + "---|" * len(INPUT_COLUMNS)]
        lines += ["| %s | %s | %s | %s | %s |" % (r["fid"], r["date"], r["time"], r["key"], r["size"]) for r in inputs]
    return "\n".join(lines) + "\n"


def write_index(c, project: str, rows: list[dict], ctx: Context | None = None,
                moved: list[dict] | None = None, inputs: list[dict] | None = None) -> None:
    """INDEX.md in the project's folder from `rows`, newest first; with no row left it is deleted. The old INDEX.md
    under from-session/ goes once its rows are written into the new one (read_index reads both). Without `ctx` (no
    month to know) it is the INDEX.md of the old layout, as before 2026-12-05. Below the rows a second table records
    the older issues moved to _archive/ (`archive_issues`): `moved` gives it, else the one INDEX.md holds is kept; the
    same for the table of the input copies (`inputs`, `put_input_copy`). INDEX.md goes only with no row and no copy."""
    key = index_key(project)
    if ctx is not None and (moved is None or inputs is None):
        text = _index_text(ctx, c, index_keys(ctx, project)[0]) or ""
        moved = moved_rows(text, project) if moved is None else moved
        inputs = input_rows(text, project) if inputs is None else inputs
    if ctx is not None:
        new, old = index_keys(ctx, project)
        # a project whose puts are all of the old layout keeps its old INDEX.md until the move carries it over
        if c.head(new) is not None or inputs or any(put_form(r["key"], project) == "flat" for r in rows):
            key = new
            if c.head(old) is not None:
                c.delete(old)
    if not rows and not inputs:
        if c.head(key) is not None:
            c.delete(key)
        return
    c.put_bytes(key, index_text(project, rows, moved, inputs).encode("utf-8"), "text/markdown")


def index_put(ctx: Context, c, project: str, key: str, kind: str, lang: str, size: int, review) -> None:
    """The row of a new put on top of INDEX.md; rows of objects no longer there go. Called under _PUT_LOCK."""
    m = _REVIEW_RE.fullmatch(review.strip()) if isinstance(review, str) else None
    present = {k for k, _ in lab_puts(ctx, c, project)}
    rows = [r for r in read_index(ctx, c, project) if r["key"] in present and r["key"] != key]
    from awb import when

    now = when.local(_now())
    rows.append({"date": now.date().isoformat(), "time": now.strftime("%H:%M"), "key": key, "kind": kind,
                 "lang": lang, "size": int(size), "review": m.group(1) if m else "none", "fetched": "no"})
    write_index(c, project, rows, ctx)


def archive_key(key: str, folder: str | None = None) -> str:
    """The target of a put fetched long ago: `<YYYY-MM>/<code>/_archive/<name>` of the project's folder `folder`
    (the layout of 2026-12-05); without `folder`, the target of the old layout `<code>/_archive/<YYYY-MM of the
    put>/from-session/<date>/<kind>/<id>` (the one `awb files plan` gives a put of the old layout, D-B1)."""
    from awb import filesplan

    if folder is not None:
        return "%s%s/%s" % (folder, filesplan.ARCHIVE, key.rsplit("/", 1)[-1])
    parts = key.split("/")
    return "%s/%s/%s/%s" % (parts[0], filesplan.ARCHIVE, parts[2][:7], "/".join(parts[1:]))


def _archive_target(c, key: str, project: str, folder: str) -> str:
    """A put of the layout of 2026-12-05 goes to `_archive/` of its folder, with the German stamp of now when the
    name is taken there; one of the old layout to the old archive target, which the move of
    tools/bucket_relayout.py carries over with the rest."""
    if put_form(key, project) != "flat":
        return archive_key(key)
    target = archive_key(key, folder)
    if c.head(target) is None:
        return target
    stem, ext = os.path.splitext(target)
    return free_key(c, stem, ext, bucket_layout.stamp(_now()))


def _page_of(key: str, rows: list[dict], project: str | None = None) -> str | None:
    """The HTML page put_page wrote for a Markdown put (a .md key or one without an extension; `page_key`), unless it
    has a row of its own."""
    stem, ext = os.path.splitext(key)
    page = (page_key(key, project) if project else None) or stem + ".html"
    if ext not in (".md", "") or page == key or any(r["key"] == page for r in rows):
        return None
    return page


def archive_fetched(ctx: Context, c, project: str) -> dict:
    """Every put of `project` whose INDEX.md row says fetched ARCHIVE_DAYS or more days before today goes to
    archive_key with the HTML page beside it: copy, size and md5 compared, then the source deleted
    (filestidy.move_object). INDEX.md drops the rows of the moved puts and of puts no longer there; a failed move
    leaves the source and its row and is counted. Under _PUT_LOCK, as every rewrite of INDEX.md."""
    from awb import filesplan, filestidy

    today = _now().date()
    folder = lab_folder(ctx, project)
    archived, failures = 0, []
    with _PUT_LOCK:
        rows = read_index(ctx, c, project)
        keep = []
        for r in rows:
            try:
                age = (today - datetime.date.fromisoformat(r["fetched"])).days
            except ValueError:
                age = -1                    # not fetched
            if age < filesplan.ARCHIVE_DAYS or put_form(r["key"], project) == "hex":
                keep.append(r)
                continue
            try:
                if c.head(r["key"]) is None:
                    continue                # gone already (awb xchg clean): its row goes
                target = _archive_target(c, r["key"], project, folder)
                result, reason = filestidy.move_object(c, r["key"], target)
            except Exception as err:        # one row never stops the others, nor the rewrite of INDEX.md
                result, reason = filestidy.FAILED, "a call failed (%s); the source stays" % type(err).__name__
            if result != filestidy.OK:
                failures.append("%s: %s" % (r["key"], reason))
                keep.append(r)
                continue
            archived += 1
            page = _page_of(r["key"], rows, project)
            try:
                if page is None or c.head(page) is None:
                    continue
                result, reason = filestidy.move_object(c, page, os.path.splitext(target)[0] + ".html"
                                                      if put_form(page, project) == "flat" else archive_key(page))
            except Exception as err:
                result, reason = filestidy.FAILED, "a call failed (%s); the source stays" % type(err).__name__
            if result != filestidy.OK:
                    failures.append("%s: %s" % (page, reason))
        if len(keep) != len(rows):
            write_index(c, project, keep, ctx)
    return {"ok": True, "archived": archived, "failed": len(failures), "failures": failures}


def _issue_time(stamp: str | None, row: dict | None, project_tz):
    """The German time of one issue: its INDEX.md row, else the stamp of its name, else None (a first issue put
    before INDEX.md knew it: older than every stamped issue of its name, as free_key gives the plain name first)."""
    for text, fmt in (((row or {}).get("date", "") + " " + (row or {}).get("time", ""), "%Y-%m-%d %H:%M"),
                      (stamp or "", "%Y-%m-%d-%H%M")):
        try:
            return datetime.datetime.strptime(text.strip(), fmt).replace(tzinfo=project_tz)
        except ValueError:
            continue
    return None


def issue_moves(keys: list[str], rows: list[dict], now: datetime.datetime, project: str) -> list[list[str]]:
    """The older issues to move, each a list of keys that go together: from the puts `keys` of the layout of
    2026-12-05 (top and src/), the issues of one name (the words of the name without its stamp, bucket_layout.issue_of,
    and its suffix; a Markdown and its HTML page are one issue), oldest first; every issue older than the newest
    issue put ISSUE_DAYS or more before `now` goes. An issue whose time is unknown counts as the oldest and never as
    the newer one. Pure: no call."""
    from awb import when

    tz = when.zone()
    by_key = {r["key"]: r for r in rows}
    units: dict[tuple[str, str], list[str]] = {}
    for k in keys:
        if put_form(k, project) != "flat":
            continue
        stem, ext = os.path.splitext(k.rsplit("/", 1)[-1])
        cls = "page" if ext in (".md", ".html", "") else ext
        if in_emails(k):
            # a mail draft is an issue of its own name in emails/ only: it never sends a document of the same words
            # at the top to _archive/, nor the other way round (2026-12-18)
            cls = "mail-" + cls
        units.setdefault((stem, cls), []).append(k)
    names: dict[tuple[str, str], list[tuple]] = {}
    for (stem, cls), files in units.items():
        words, stamp = bucket_layout.issue_of(stem)
        times = [t for t in (_issue_time(stamp, by_key.get(f), tz) for f in files) if t is not None]
        t = min(times) if times else None
        names.setdefault((words, cls), []).append((t, stamp or "", sorted(files)))
    cutoff = now.astimezone(tz) - datetime.timedelta(days=bucket_layout.ISSUE_DAYS)
    out = []
    for issues in names.values():
        if len(issues) < 2:
            continue
        floor = datetime.datetime.min.replace(tzinfo=tz)
        issues.sort(key=lambda i: (i[0] or floor, i[1]))
        settled = [n for n, (t, _, _) in enumerate(issues) if t is not None and t <= cutoff]
        if settled:
            out += [files for _, _, files in issues[:settled[-1]]]
    return out


def archive_issues(ctx: Context, c, project: str) -> dict:
    """The older issues of every name of `project` (`issue_moves`) go to `_archive/` of its folder, a Markdown with
    its HTML page: copy, size and md5 compared, then the source deleted (filestidy.move_object). INDEX.md drops the
    rows of the moved keys and records each move in its table "Moved to _archive/". Idempotent: a moved issue is no
    longer listed. A failed move leaves the source and its row and is counted; it never stops the put or the list.
    Called under _PUT_LOCK."""
    from awb import filestidy, when

    folder = lab_folder(ctx, project)
    try:
        listed = [k for k, _, _ in _flat_listing(c, folder, project)]
        rows = read_index(ctx, c, project)
        groups = issue_moves(listed, rows, _now(), project)
    except Exception as err:             # a listing that fails never fails the put
        return {"archived": 0, "failed": 1, "failures": ["the listing failed (%s)" % type(err).__name__]}
    if not groups:
        return {"archived": 0, "failed": 0, "failures": []}
    now = when.local(_now())
    moved, failures, gone = [], [], set()
    for files in groups:
        # the key with an INDEX.md row names the target; its twin takes the same stem
        files = sorted(files, key=lambda f: (not any(r["key"] == f for r in rows), f))
        target_stem = None
        for f in files:
            try:
                if target_stem is None:
                    target = _archive_target(c, f, project, folder)
                    target_stem = os.path.splitext(target)[0]
                else:
                    target = target_stem + os.path.splitext(f)[1]
                result, reason = filestidy.move_object(c, f, target)
            except Exception as err:
                result, reason = filestidy.FAILED, "a call failed (%s); the source stays" % type(err).__name__
            if result != filestidy.OK:
                failures.append("%s: %s" % (f, reason))
                continue
            gone.add(f)
            moved.append({"date": now.date().isoformat(), "time": now.strftime("%H:%M"), "key": f, "target": target})
    if moved:
        try:
            write_index(c, project, [r for r in rows if r["key"] not in gone], ctx,
                        moved=read_moved(ctx, c, project) + moved)
        except Exception as err:
            failures.append("INDEX.md not rewritten (%s)" % type(err).__name__)
    return {"archived": len(moved), "failed": len(failures), "failures": failures}


# --------------------------------------------------------------------------- input/: the sanitised copies of the intake

INPUT_TITLE = "## Sanitised input copies"
INPUT_COLUMNS = ("file id", "date", "time", "key", "size")
_INPUT_ROW_RE = re.compile(r"\| (F-[A-Z2-7]{4}) \| (\d{4}-\d{2}-\d{2}) \| (\d{2}:\d{2}) \| ([^|\s]+) \| (\d{1,15}) \|")
_FID_RE = re.compile(r"^F-[A-Z2-7]{4}$")
INPUT_MAX = bucket_layout.MAX_UPLOAD
"""The largest sanitised copy the key service puts into input/ (a copy is text; the limit of the console)."""


def input_key_ok(key, project: str) -> bool:
    """`<YYYY-MM>/<code>/input/<YYYY-MM-DD>-<words>.md` of `project`: a key the key service gives an input copy."""
    if not isinstance(key, str):
        return False
    folder = own_folder(key, project)
    if folder is None or not key.startswith(folder + bucket_layout.INPUT):
        return False
    name = key[len(folder + bucket_layout.INPUT):]
    return "/" not in name and len(name) <= bucket_layout.NAME_MAX and bool(_FLAT_NAME_RE.fullmatch(name)) \
        and bool(re.match(r"\d{4}-\d{2}-\d{2}-", name)) and name.endswith(".md")


def input_rows(text: str, project: str) -> list[dict]:
    """The rows of the table of input copies of an INDEX.md of `project` (`put_input_copy`)."""
    out = []
    for line in (text or "").splitlines():
        m = _INPUT_ROW_RE.fullmatch(line.strip())
        if m and input_key_ok(m.group(4), project):
            out.append(dict(zip(("fid", "date", "time", "key", "size"), m.groups())))
    return out


def outbox_copy(ctx: Context, customer: str, fid: str) -> Path | None:
    """The sanitised copy `<outbox>/<customer>/<fid>.md` the intake wrote, None when there is none. Only this path:
    never the vault, an original or a held file (a withheld file has no copy in the outbox)."""
    if not (isinstance(fid, str) and _FID_RE.match(fid)):
        return None
    if not (isinstance(customer, str) and (_CUST_RE.match(customer) or _CODE_RE.match(customer))):
        return None
    path = ctx.paths_fn().outbox / customer / (fid + ".md")
    try:
        st = path.lstat()
    except OSError:
        return None
    import stat as _stat

    return path if _stat.S_ISREG(st.st_mode) and st.st_size <= INPUT_MAX else None


def put_input_copy(ctx: Context, project: str, customer: str, fid: str, at: datetime.datetime | None = None,
                   source: Path | None = None) -> dict:
    """The sanitised copy `fid` of the intake of `project` (written to the outbox folder of `customer`) into input/
    of the project's folder of the lab bucket, under `<German date>-<words>.md` (bucket_layout.input_name; a name taken
    gets the German minute, as a put). A copy of the same file id put before (a redo) moves to _archive/ of the folder
    first: copy, size and md5 compared, then deleted (filestidy.move_object), the move recorded in the table "Moved to
    _archive/". INDEX.md records the file id, the date, the key and the size. Only the outbox copy goes up; `at` (the
    time of the import) and `source` (the copy in the project's input/ when the outbox has none) are the backfill's
    (awb/inputfill.py), never the admin op's."""
    from awb import filestidy, obs, when

    if not (isinstance(project, str) and _CODE_RE.match(project) and ctx.active_project(project) is not None):
        raise XchgError("the project is not an active project")
    if customer not in (project,) and not (isinstance(customer, str) and _CUST_RE.match(customer)):
        raise XchgError("a customer code reads CUST-XXXX, or the project code for a project without one")
    src = outbox_copy(ctx, customer, fid)
    if src is None and source is not None and Path(source).name == "%s.md" % fid and Path(source).is_file() \
            and not Path(source).is_symlink():
        src = Path(source)
    if src is None:
        return {"ok": True, "state": "absent"}
    data = src.read_bytes()
    text = data.decode("utf-8", errors="replace")
    c = ctx.client("lab")
    now = when.local(at or _now())
    folder = lab_folder(ctx, project)
    name = bucket_layout.input_name(now.date().isoformat(), text)
    stem, ext = os.path.splitext(name)
    archived, failures = [], []
    with _PUT_LOCK:
        index = _index_text(ctx, c, index_keys(ctx, project)[0]) or ""
        inputs, moved = input_rows(index, project), moved_rows(index, project)
        for r in [r for r in inputs if r["fid"] == fid]:
            try:
                if c.head(r["key"]) is not None:
                    target = archive_key(r["key"], folder)
                    if c.head(target) is not None:
                        t_stem, t_ext = os.path.splitext(target)
                        target = free_key(c, t_stem, t_ext, page=False)
                    result, reason = filestidy.move_object(c, r["key"], target)
                    if result != filestidy.OK:
                        failures.append(reason)
                        continue
                    moved.append({"date": now.date().isoformat(), "time": now.strftime("%H:%M"), "key": r["key"],
                                  "target": target})
                    archived.append(target)
            except (OSError, obs.OBSError) as err:
                failures.append("a call failed (%s)" % type(err).__name__)
                continue
            inputs.remove(r)
        key = free_key(c, folder + bucket_layout.INPUT + stem, ext, page=False)
        if not input_key_ok(key, project):
            raise XchgError("the key service built no valid key")
        c.put_bytes(key, data, "text/markdown")
        inputs.append({"fid": fid, "date": now.date().isoformat(), "time": now.strftime("%H:%M"), "key": key,
                       "size": len(data)})
        try:
            rows = read_index(ctx, c, project)
            write_index(c, project, rows, ctx, moved=moved, inputs=inputs)
        except (OSError, obs.OBSError):
            failures.append(INDEX_NOT_WRITTEN)
    answer = {"ok": True, "state": "put", "key": key, "size": len(data), "archived": archived}
    if failures:
        answer["failures"] = failures
    return answer


def serve_input_copy(ctx: Context, req: dict) -> dict:
    """The admin op `lab_input_put` of the owner's processes (`awb import`, `awb import --auto`, `awb bucket pull`,
    awb/inputcopy.py): one sanitised copy into input/ (`put_input_copy`). Errors come back as one line."""
    from awb import obs

    try:
        return put_input_copy(ctx, req.get("project"), req.get("customer"), req.get("fid"))
    except XchgError as err:
        return {"ok": False, "kind": "refused", "error": str(err)}
    except obs.OBSError as err:
        return {"ok": False, "kind": "http", "status": err.status, "error": str(err)}


def put_problems(ctx: Context, req: dict, body_path: Path, ident: str | None = None) -> list[str]:
    """The checks of a put into from-session/, run by the key service on the bytes it received (F6). Since task GT
    only the picture rules (a picture only with image and a reason); no name check of the content or of the name, no
    structured data, no secret and no review state (B-089)."""
    p = ctx.paths_fn()
    ident = ident or req["key"].rsplit("/", 1)[-1]
    name = req.get("name")
    if not valid_name(name):
        name = ident
    image = bool(req.get("image")) and isinstance(req.get("reason"), str) and len(req["reason"].strip()) >= 10
    with tempfile.TemporaryDirectory(prefix="awb-check-", dir=_tmp_dir(ctx)) as tmp:
        # the readers go by the extension: the received bytes are judged under their own name
        judged = Path(tmp) / ("upload" + os.path.splitext(name)[1].lower()[:6])
        os.link(body_path, judged)
        problems = check_problems(judged, image=image, register=p.register, names=False)
        if problems and released_pictures(ctx, req, judged, p):
            problems = check_problems(judged, image=image, register=p.register, mirror_image=True, names=False)
        return problems


def released_pictures(ctx: Context, req: dict, judged: Path, p) -> bool:
    """True when the session said that every image of the page is a picture the owner released into the project and
    the key service's own check agrees (awb/tcp/putpictures.py, ask 2026-12-17-tcp-bqxi-4): the received bytes, the
    pictures read from the project folder and the release record of the vault side. Whenever that check cannot run
    (no such request, no active project, an error of any kind) the answer is False and the rule of today holds."""
    want = req.get("pictures")
    if not isinstance(want, dict):
        return False
    try:
        from awb.tcp import putpictures

        if not putpictures.page_kind(judged.name):
            return False
        code = req.get("project")
        project = ctx.active_project(code) if isinstance(code, str) and _CODE_RE.match(code) else None
        if project is None:
            return False
        return putpictures.service_check(p, project, code, judged, want.get("dir")).ok
    except Exception:  # noqa: BLE001  a check that cannot run never opens the rule
        return False


def scrub_put(ctx: Context, req: dict, body_path: Path) -> tuple[Path, int, Path | None]:
    """(the bytes to upload, the secrets replaced, a temporary folder to remove): the received bytes as they are, no
    secret replaced (B-089: no content check inside). The shape of the return stays for the caller."""
    return body_path, 0, None


def exchange_mail(state: str, project: str, ident: str | None = None, size: int | None = None,
                  customer: str | None = None, why: str | None = None) -> tuple[str, str]:
    """The subject and the message of an exchange mail, built from fixed fields only: the project code, the object
    id, the size, the state (and for a hold the customer code and a reason of HOLD_REASONS). A field that does not
    read as its kind in full is sent as -; no prefix, no error text and no file name (finding 18 of the review of
    2026-10-10: the id stands for the file). Since task BK1 the id of a put is the file part of its readable key,
    which the key service built and checked. The mail is printable ASCII: anything else becomes a space."""
    code = project if isinstance(project, str) and _CODE_RE.fullmatch(project) else "-"
    if state == "put":
        flat = isinstance(ident, str) and len(ident) <= bucket_layout.NAME_MAX and _FLAT_NAME_RE.fullmatch(ident)
        ident = ident if isinstance(ident, str) and (_PUT_ID_RE.fullmatch(ident) or readable_ok(ident, code)
                                                     or flat) else "-"
        subject, message = ("Workbench: %s put a file" % code,
                            "Project %s put the file %s (%d bytes) into its folder of the lab bucket. "
                            "Fetch it in the OBS console." % (code, ident, int(size or 0)))
    else:
        cust = customer if isinstance(customer, str) and _CUST_RE.fullmatch(customer) else "-"
        reason = HOLD_REASONS.get(why or "", "held")
        if why == "pictures":
            subject, message = ("Workbench: a picture for %s is held" % code,
                                "A take for %s (%s) gave %s. The original is in the vault." % (
                                    code, cust, reason.replace("CUST", cust)))
        else:
            subject, message = ("Workbench: a take for %s is held" % code,
                                "A take for %s (%s) is held: %s. The original is in the project's in/ folder of the "
                                "owner bucket and in the vault inbox. %s." % (code, cust, reason, hold_line(code)))
    return _MAIL_UNSAFE_RE.sub(" ", subject), _MAIL_UNSAFE_RE.sub(" ", message)


_MAIL_UNSAFE_RE = re.compile(r"[^\x20-\x7e]")
"""What never reaches a mail field: line breaks and separators, bidi and other controls, any letter outside ASCII."""


def _tmp_dir(ctx: Context) -> str:
    d = ctx.paths_fn().vault / "tmp"
    d.mkdir(parents=True, exist_ok=True)
    os.chmod(d, 0o700)
    return str(d)


def _name_hits(names: list[str], p) -> set[int]:
    """Indexes of the names the name check finds anything in (names of the lab inbox before a session sees them)."""
    from awb import check

    out = set()
    for i, n in enumerate(names):
        try:
            if check.check_text(n, p.register):
                out.add(i)
        except Exception:
            out.add(i)
    return out


def _inbox_files(ctx: Context, which: str) -> list[dict]:
    """The files under the inboxes of one bucket, subfolders included: shared/inbox/ and, until the move, inbox/."""
    c = ctx.client(which)
    out = []
    for prefix in INBOXES:
        listing = c.list(prefix)
        for key, size, etag in listing.objects:
            rel = key[len(prefix):]
            if key.endswith("/") or not rel or not all(valid_name(part) for part in rel.split("/")):
                continue
            out.append({"key": key, "rel": rel, "size": size, "etag": etag, "modified": listing.modified.get(key, "")})
    return out


def _file_id(which: str, key: str, etag: str) -> str:
    digest = hmac.new(_ID_SECRET, ("%s\0%s\0%s" % (which, key, etag)).encode(), hashlib.sha256).hexdigest()
    return "%s-%s" % ({"lab": "lab", "project": "prj"}.get(which, "own"), digest[:12])


def _resolve(ctx: Context, which: str, ident: str) -> dict | None:
    for f in _inbox_files(ctx, which):
        if _file_id(which, f["key"], f["etag"]) == ident:
            return f
    return None


def project_customer(ctx: Context, project) -> str:
    """The customer of a project for the service (the residual of F5 and F6): the one the owner's grant recorded, a
    CUST code or none; the work user's row never chooses it. A row that names another customer than the grant, or a
    customer under a grant written before customers were recorded, is refused in one line with the project code. A
    project the owner never granted has no record of his and so no customer (finding 5 of the review of
    2026-10-10): an owner-inbox take holds, a take from in/ runs under the project code."""
    from awb import grants, projects

    row = None if project.customer in (projects.NO_CUSTOMER, "", None) else project.customer
    recorded = _grant_of(ctx, project.code)
    if recorded is None:
        return projects.NO_CUSTOMER
    granted = grants.customer(ctx.paths_fn(), project.code)
    if granted is None:
        if row is None:
            return projects.NO_CUSTOMER
        raise XchgError(STALE_LINE % (project.code, project.code, recorded["kind"]))
    if (None if granted == projects.NO_CUSTOMER else granted) != row:
        raise XchgError(DIFFERS_LINE % project.code)
    return granted


def _grant_of(ctx: Context, code: str) -> dict | None:
    from awb import grants

    try:
        return grants.load(ctx.paths_fn()).get(code)
    except Exception:
        return None


SKIP_REASONS = ("taken", "name", "mark", "unreadable")
"""Why a key of in/ is no new file (ask 2026-12-09-tcp-bqxi-1: a skip is never silent): taken before (its key and
etag are in the pull record: a take, `awb import` or the owner's import timer fetched it), a name the exchange
refuses, a folder mark, a key with a tab or a line break. Counts only, never a name."""


def _project_files(ctx: Context, code: str, skipped: dict | None = None) -> list[dict]:
    """The new files of the project's own folders in/ and emails/ of the owner bucket (not yet taken by a take, an
    import or a pull), each with the folder it lies in ("folder"). A project whose folder is missing gets it here: the first take makes it when spawn could not. `skipped`,
    when given, gets the count of every key left out per reason of SKIP_REASONS (the .keep file is not counted)."""
    from awb import bucket

    c = ctx.client("owner")
    try:
        folder = bucket.find_folder(c, code)
    except bucket.BucketError as err:
        raise XchgError(str(err)) from None      # two months hold the folder: the code and the months, no file name
    if folder is None:
        project = ctx.active_project(code)
        if project is None:
            return []
        folder, _ = bucket.ensure_folder(c, project)
    done = bucket.pulled(ctx.paths_fn())
    out = []
    counts = dict.fromkeys(SKIP_REASONS, 0)
    for sub in bucket_layout.ORIGINALS:
        base = folder + sub
        listing = c.list(base)
        for key, size, etag in listing.objects:
            rel = key[len(base):]
            if not rel or bucket_layout.is_keep(key):
                continue
            if key.endswith("/"):
                counts["mark"] += 1
            elif "\t" in key or "\n" in key or "\r" in key:
                counts["unreadable"] += 1
            elif not all(valid_name(part) for part in rel.split("/")):
                counts["name"] += 1
            elif (key, etag) in done:
                counts["taken"] += 1
            else:
                out.append({"key": key, "rel": rel, "size": size, "etag": etag, "folder": sub,
                            "modified": listing.modified.get(key, "")})
    if skipped is not None:
        skipped.update(counts)
    return out


def serve_inbox_find(ctx: Context, req: dict, caller: str | None = None) -> dict:
    """Which inbox files the owner means: `words` (what he said), `id` (a file an earlier find showed), `all` or
    nothing (the list). Every file of both inboxes comes back with an id, its bucket, kind, size and time; the name
    only for a file of the lab inbox the name check passes, never for one of the owner inbox or of in/. His words
    meet only the names shown; a hidden one meets his kind words and the newest alone (match)."""
    caller_fence(req, caller)
    project = req.get("project")
    if project is not None and ctx.active_project(project) is None:
        raise XchgError("the project is not an active project")
    words, ident = req.get("words"), req.get("id")
    if ident is not None and not (isinstance(ident, str) and _ID_RE.match(ident)):
        raise XchgError("an id reads lab- or own- and twelve characters, as awb inbox list shows it")
    if words is not None and not (isinstance(words, str) and words.strip() and len(words) <= 500):
        raise XchgError("say which file: what it is, a part of its name or a few words")
    files, entries = [], []
    skipped: dict = {}
    for which in ("lab", "owner") + (("project",) if project is not None else ()):
        found = _inbox_files(ctx, which) if which != "project" else _project_files(ctx, project, skipped)
        hidden = _name_hits([f["rel"] for f in found], ctx.paths_fn()) if which == "lab" else set(range(len(found)))
        for i, f in enumerate(found):
            files.append(f)
            entry = {"id": _file_id(which, f["key"], f["etag"]), "bucket": which,
                     "name": None if i in hidden else f["rel"], "kind": suffix(f["rel"]).upper() or "FILE",
                     "size": f["size"], "modified": f["modified"]}
            if which == "project":
                entry["folder"] = f["folder"]
            entries.append(entry)
    if len(entries) > FIND_MAX:
        raise XchgError("the inboxes hold %d files, more than %d; the owner clears them first" % (len(entries), FIND_MAX))
    if ident is not None:
        picked = [i for i, e in enumerate(entries) if e["id"] == ident]
    elif req.get("all"):
        picked = list(range(len(entries)))
    elif words is not None and from_emails(words):
        picked = [i for i, e in enumerate(entries)
                  if e["bucket"] == "project" and e.get("folder") == bucket_layout.EMAILS]
    elif words is not None and from_in(words):
        picked = [i for i, e in enumerate(entries) if e["bucket"] == "project"]
    elif words is not None:
        visible = {i for i, e in enumerate(entries) if e["name"] is not None}
        picked = match(words, [f["rel"] for f in files], [f["modified"] for f in files], visible)
    else:
        picked = []
    answer = {"ok": True, "files": entries, "matches": [entries[i] for i in picked]}
    if project is not None:
        answer["in_skipped"] = {r: int(skipped.get(r, 0)) for r in SKIP_REASONS}
    return answer


_IN_WORDS = {"in", "in/", "from", "take", "the", "all", "files", "file", "folder", "every", "of", "my", "please"}


def from_in(words: str) -> bool:
    """His words name the project's folder in/ as a whole: "take the files from in", "all of in/", "in"."""
    tokens = re.findall(r"[^\s|,.;:!?\"'`]+", (words or "").lower())
    return bool(tokens) and ("in" in tokens or "in/" in tokens) and set(tokens) <= _IN_WORDS


_EMAILS_WORDS = (_IN_WORDS - {"in", "in/"}) | {"emails", "emails/", "mails", "correspondence"}


def from_emails(words: str) -> bool:
    """His words name the project's folder emails/ as a whole: "take the emails", "all of emails/"."""
    tokens = re.findall(r"[^\s|,.;:!?\"'`]+", (words or "").lower())
    return bool(tokens) and bool({"emails", "emails/"} & set(tokens)) and set(tokens) <= _EMAILS_WORDS


def serve_owner_folder(ctx: Context, req: dict) -> dict:
    """The folder <YYYY-MM>/<code>/ with in/ and emails/ of an active project in the owner bucket, made when missing
    (op owner_folder, asked by spawn). The caller never holds the bucket key; the service makes empty folder markers
    of a registered active project and nothing else."""
    from awb import bucket

    code = req.get("project")
    project = ctx.active_project(code) if isinstance(code, str) and _CODE_RE.match(code) else None
    if project is None:
        return {"ok": False, "kind": "refused", "error": "the project is not an active project"}
    c = ctx.client("owner")
    folder, created = bucket.ensure_folder(c, project)
    bucket.ensure_emails(c, folder)
    return {"ok": True, "folder": folder, "created": created, "project": code}


_EXT_RE = re.compile(r"^\.[a-z0-9]{1,8}$")


def serve_web_put_in(ctx: Context, req: dict, upload: Path | None) -> dict:
    """A file of the owner's console into the project's folder in/ under an id and its extension (op web_put_in,
    the owner's processes only; the key service checks the peer). The file name never reaches this service."""
    from awb import bucket

    code, ext = req.get("project"), req.get("extension")
    project = ctx.active_project(code) if isinstance(code, str) and _CODE_RE.match(code) else None
    if project is None or not (isinstance(ext, str) and _EXT_RE.match(ext)) or upload is None:
        return {"ok": False, "kind": "refused", "error": "refused"}
    size = upload.stat().st_size
    if not 0 < size <= ctx.max_bytes():
        return {"ok": False, "kind": "too_large", "error": "the file is empty or larger than the limit"}
    c = ctx.client("owner")
    folder, _ = bucket.ensure_folder(c, project)
    ident = "upload-%s-%s%s" % (datetime.datetime.now(datetime.timezone.utc).strftime("%Y%m%d-%H%M%S"),
                                os.urandom(3).hex(), ext)
    c.put_file(folder + IN + ident, upload)
    return {"ok": True, "id": ident, "size": size, "project": code}


def serve_take_lab(ctx: Context, req: dict, caller: str | None = None) -> tuple[dict, Path | None]:
    """The lab path of a take (F6): the key service fetches the file, runs the name check on its name and its
    content in its own process and only then copies it into the project's in/, deletes it from the inbox and
    streams the bytes to the session. A file with a hit, or one that cannot be checked, stays in the inbox and no
    byte of it leaves the service."""
    from awb import gate

    caller_fence(req, caller)
    code, ident = req.get("project"), req.get("id")
    if not (isinstance(ident, str) and ident.startswith("lab-") and _ID_RE.match(ident)):
        raise XchgError("an id of the lab inbox reads lab- and twelve characters")
    if not (isinstance(code, str) and ctx.active_project(code) is not None):
        raise XchgError("the project is not an active project")
    f = _resolve(ctx, "lab", ident)
    if f is None:
        return {"ok": True, "state": "absent"}, None
    p = ctx.paths_fn()
    if _name_hits([f["rel"]], p):
        return {"ok": True, "state": "held", "problems": ["its name holds a hit of the name check"]}, None
    if f["size"] > ctx.max_bytes():
        raise XchgError("the object is larger than the limit of keys.conf (max_mb)")
    name = f["rel"].rsplit("/", 1)[-1]
    c = ctx.client("lab")
    tmp = Path(tempfile.mkdtemp(prefix="awb-take-", dir=_tmp_dir(ctx)))
    local = tmp / name
    try:
        c.get(f["key"], local)
        problems = check_problems(local, register=p.register)
        if problems:
            return {"ok": True, "state": "held", "problems": problems}, None
        opaque = gate.is_opaque(name, local.read_bytes())
        with _PUT_LOCK:
            # a HEAD first: an original of the same name taken before stays, this one gets the stamped name (G3)
            target = free_in_key(c, lab_folder(ctx, code) + IN, name)
            c.copy(f["key"], target)
        c.delete(f["key"])
        out = _temp_file(ctx, "awb-xchg-")
        os.replace(local, out)
        return {"ok": True, "state": "taken", "name": name, "opaque": opaque,
                "stored": target.rsplit("/", 1)[-1]}, out
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


def serve_owner_has(ctx: Context, req: dict) -> dict:
    name = req.get("name")
    if not valid_name(name):
        raise XchgError("a file name without a folder")
    c = ctx.client("owner")
    return {"ok": True, "exists": any(c.head(prefix + name) is not None for prefix in INBOXES)}


def serve_take_owner(ctx: Context, req: dict, caller: str | None = None) -> dict:
    """The owner path of a take: the original goes from the owner inbox into the vault and the project's folder of
    the owner bucket, the intake runs for the customer, the session gets only the ids of the sanitised copies. A file
    above max_mb (fetched at the version its listing showed) or in a folder that is not exactly one CUST-XXXX stays
    in the inbox (findings 19 and 6 of the review of 2026-10-10)."""
    from awb import bucket, intake, projects

    caller_fence(req, caller)
    name, code, ident = req.get("name"), req.get("project"), req.get("id")
    if ident is not None:
        if not (isinstance(ident, str) and ident.startswith(("own-", "prj-")) and _ID_RE.match(ident)):
            raise XchgError("an id of the owner inbox reads own- and twelve characters, of the folder in/ prj-")
    elif not valid_name(name):
        raise XchgError("a file name without a folder")
    project = ctx.active_project(code)
    if project is None:
        raise XchgError("the project is not an active project")
    named = req.get("customer")
    if named is not None and not (isinstance(named, str) and _CUST_RE.match(named)):
        raise XchgError("a customer code reads CUST-XXXX")
    if isinstance(ident, str) and ident.startswith("prj-"):
        return _take_project(ctx, code, project, ident, named)
    p = ctx.paths_fn()
    c = ctx.client("owner")
    if ident is not None:
        f = _resolve(ctx, "owner", ident)
        if f is None:
            return {"ok": True, "state": "absent"}
        src, name, size, etag = f["key"], f["rel"].rsplit("/", 1)[-1], f["size"], f["etag"]
        if not owner_folder_ok(f["rel"]):
            raise XchgError(hold_line(code, "folder"))
        folder_customer = owner_folder_customer(f["rel"])
    else:
        src, folder_customer = next((pre + name for pre in INBOXES if c.head(pre + name) is not None),
                                    INBOX + name), None
    own = project_customer(ctx, project)
    if own == projects.NO_CUSTOMER and project.customer not in (projects.NO_CUSTOMER, "", None) \
            and _grant_of(ctx, code) is None:
        # the row names a customer the owner never granted: his grant cures it, the import does not
        raise XchgError(hold_line(code, "grant", projects.LEGACY_KINDS.get(project.kind, project.kind)))
    customer = take_customer(own, folder_customer, named, code)
    if ident is None:
        h = c.head(src)
        if h is None:
            return {"ok": True, "state": "absent"}
        size, etag = int(h.get("Content-Length", 0) or 0), str(h.get("ETag", ""))
    if size > ctx.max_bytes():
        raise XchgError(hold_line(code, "size"))
    config.ensure_layout(p)
    dst = p.inbox / bucket._local_name(name, p.inbox)
    try:
        c.get(src, dst, if_match=etag.strip('"') or None)
        if dst.stat().st_size > ctx.max_bytes():
            raise XchgError(hold_line(code, "size"))
    except BaseException:
        dst.unlink(missing_ok=True)
        raise
    os.chmod(dst, 0o600)
    folder, _ = bucket.ensure_folder(c, project)
    with _PUT_LOCK:
        # a HEAD first: an original of the same name taken before stays, this one gets the stamped name (G3)
        target = free_in_key(c, folder + IN, name)
        c.copy(src, target)
    if c.head(target) is None:
        raise XchgError("the copy into the project's folder did not arrive; the inbox keeps the file")
    c.delete(src)
    try:
        with _input_direct(ctx):
            res = intake.run([dst], customer, p, project=code)
    except intake.IntakeError:
        return _hold(ctx, code, customer, "intake")
    return _taken(ctx, code, customer, res)


def _input_direct(ctx: Context):
    """The intake of a take puts its copies into input/ from this process (awb/inputcopy.py), not through the admin
    socket."""
    from awb import inputcopy

    return inputcopy.direct(lambda project, customer, fid: put_input_copy(ctx, project, customer, fid))


def _taken(ctx: Context, code: str, customer: str, res) -> dict:
    outputs = [o.name for o in res.outputs if o.name != "intake-report.md"]
    if not outputs:
        # wipe mode never holds for a name; a file that cannot be read as text, or one the final check withheld,
        # gives no copy, and the owner looks at it. A PNG, JPEG or WEBP of its own is a picture of the intake, held
        # until his look and his release, never "unreadable" (ask 2026-12-17-tcp-bqxi-4)
        if getattr(res, "picture_files", None) and not res.held:
            return _hold(ctx, code, customer, "pictures")
        return _hold(ctx, code, customer, "withheld" if res.held else "unreadable")
    return {"ok": True, "state": "taken", "customer": customer, "outputs": outputs}


def _take_project(ctx: Context, code: str, project, ident: str, named: str | None) -> dict:
    """The take of a project from its own folder in/ of the owner bucket: the file stays there, a copy goes into
    the vault inbox and is marked taken (as a pull marks it), the intake runs for the project's customer or, without
    one, under the project code with no customer code, and the session gets only the ids of the sanitised copies."""
    from awb import bucket, intake, projects

    own = project_customer(ctx, project)
    customer = code if own == projects.NO_CUSTOMER else own
    if named is not None and named != customer:
        raise XchgError(hold_line(code))
    f = next((x for x in _project_files(ctx, code) if _file_id("project", x["key"], x["etag"]) == ident), None)
    if f is None:
        return {"ok": True, "state": "absent"}
    if f["size"] > ctx.max_bytes():
        raise XchgError(hold_line(code, "size"))
    p = ctx.paths_fn()
    config.ensure_layout(p)
    with _TAKING_LOCK:
        if (f["key"], f["etag"]) in _TAKING:
            return {"ok": True, "state": "busy"}
        _TAKING.add((f["key"], f["etag"]))
    dst = p.inbox / bucket._local_name(f["rel"], p.inbox)
    sub = f.get("folder") or IN
    try:
        ctx.client("owner").get(f["key"], dst)
        os.chmod(dst, 0o600)
        try:
            with _input_direct(ctx):
                # a mail of emails/ carries its folder into the copy and the report (the owner's word of 2026-12-11)
                res = intake.run([dst], customer, p, project=code,
                                 paths={dst: sub + f["rel"]} if sub != IN else None)
        except intake.IntakeError:
            return _hold(ctx, code, customer, "intake")
        # taken only once the intake ran: a take that failed or was cut leaves the file new in in/, so the next take
        # runs it again (dev ask of 2026-12-10: a failed take marked the file taken with no copy)
        bucket._remember(p, f["key"], f["etag"])
        return dict(_taken(ctx, code, customer, res), folder=sub)
    finally:
        # the intake moved the original into the vault, or took the run back: what is left in the vault inbox is
        # this take's download and goes
        dst.unlink(missing_ok=True)
        with _TAKING_LOCK:
            _TAKING.discard((f["key"], f["etag"]))


_TAKING: set[tuple[str, str]] = set()
"""(key, etag) of the files of in/ whose take runs in this service: a second take of one of them is answered busy and
never runs the intake twice (the session's call may have given up while the intake of a large package went on)."""
_TAKING_LOCK = threading.Lock()


def owner_folder_ok(rel: str) -> bool:
    """A file of the owner inbox lies at its top or in exactly one folder that is a valid CUST-XXXX; any other
    folder (lower case, a suffix, a deeper level) holds the take instead of reading as the top (finding 6)."""
    parts = rel.split("/")
    return len(parts) == 1 or (len(parts) == 2 and bool(_CUST_RE.match(parts[0])))


def owner_folder_customer(rel: str) -> str | None:
    """The customer the owner named for a file by the folder he dropped it into: inbox/CUST-XXXX/<file>."""
    parts = rel.split("/")
    return parts[0] if len(parts) > 1 and _CUST_RE.match(parts[0]) else None


def take_customer(own: str, folder: str | None, named: str | None, code: str = "tcp-xxxx") -> str:
    """The customer of an owner-inbox take (F5): the project's own; the owner's folder, when he used one, has to be
    that customer's. A session's code never chooses it, it only has to agree. A project without a customer takes
    nothing from the owner inbox (its material comes from its own folder in/). Every refusal is the one line."""
    from awb import projects

    own = None if own in (projects.NO_CUSTOMER, "", None) else own
    if own is not None and folder and folder != own:
        raise XchgError(hold_line(code, "folder"))
    if own is None or (named and named != own):
        raise XchgError(hold_line(code))
    return own


def hold_line(code: str, cls: str | None = None, kind: str | None = None) -> str:
    """The one line of a hold: what the owner runs, in his own terminal (the work rules hand out nothing else).
    With a class word of codes.HOLD_CLASSES (P2 of F3) the line names the kind of refusal and no value; a missing
    grant names awb projects kind with the project's kind, which the import does not cure."""
    from awb import codes

    if cls == "grant":
        return codes.GRANT_HOLD_LINE % (code, kind if kind in ("query", "project") else "project|query")
    if cls in codes.HOLD_CLASSES:
        return codes.CLASS_HOLD_LINE % (cls, code)
    return codes.HOLD_LINE % code


HOLD_CLASS_OF = {"unreadable": "unreadable"}
"""The class word of a hold of the intake by its reason key of HOLD_REASONS; the others keep the plain line."""


def _hold(ctx: Context, code: str, customer: str, why: str) -> dict:
    ctx.notify(*exchange_mail("held", code, customer=customer, why=why))
    return {"ok": True, "state": "held", "why": HOLD_REASONS[why], "customer": customer,
            "class": HOLD_CLASS_OF.get(why)}


WEB_MONTH_RE = re.compile("^" + bucket_layout.WEB_MONTH + "/$")
_WEB_FOLDER_RE = re.compile("^" + bucket_layout.WEB_MONTH + "/(" + codes.TCP_PROJECT + ")/" + bucket_layout.IN)
WEB_MAX_OBJECTS = 2000
"""The most objects one listing of the web mode returns; more is refused as too many."""
WEB_MAX_ROOT = 1000
"""The most entries the top of the owner bucket may hold for the month folders to be named."""


def _web_folder(ctx: Context, which: str, path: str) -> tuple[str, str | None] | None:
    """The allowed folder that `path` (a prefix or a key) lies in and the project it belongs to, or None: inbox/
    of either bucket, <YYYY-MM>/<code>/in/ of an active project in the owner bucket."""
    if not isinstance(path, str) or path.startswith("/") or "//" in path or ".." in path.split("/") or \
            any(ord(c) < 32 or ord(c) == 127 for c in path):
        return None
    for prefix in INBOXES:
        if path.startswith(prefix):
            return prefix, None
    m = _WEB_FOLDER_RE.match(path)
    if which == "owner" and m and ctx.active_project(m.group(1)) is not None:
        return m.group(0), m.group(1)
    return None


def _web_refusal(kind: str, error: str, status: int = 0) -> tuple[dict, None]:
    return {"ok": False, "kind": kind, "error": error, **({"status": status} if status else {})}, None


def serve_web_read(ctx: Context, req: dict) -> tuple[dict, Path | None]:
    """A read of the owner's materials service: `months` of the owner bucket, `list` of an allowed folder or `get`
    of one object at the version it names. A refusal carries a kind (setup, refused, too_many, inconsistent,
    too_large, changed, http) and, for an answer of the object storage, its status."""
    from awb import obs

    what, which = req.get("what"), req.get("bucket")
    if which not in ("lab", "owner"):
        return _web_refusal("refused", "the web mode reads the lab bucket or the owner bucket")
    try:
        c = ctx.client(which)
    except XchgError as err:
        return _web_refusal("setup", str(err))
    try:
        if what == "months":
            if which != "owner":
                return _web_refusal("refused", "month folders exist in the owner bucket only")
            listing = c.list("", "/")
            if len(listing.objects) + len(listing.prefixes) > WEB_MAX_ROOT:
                return _web_refusal("too_many", "the top of the owner bucket holds too many entries")
            return {"ok": True, "months": sorted(p for p in listing.prefixes if WEB_MONTH_RE.match(p))}, None
        if what == "list":
            prefix = req.get("prefix")
            folder = _web_folder(ctx, which, prefix)
            if folder is None or folder[0] != prefix:
                return _web_refusal("refused", "a listing is allowed for inbox/ and an active project's in/ only")
            listing = c.list(prefix)
            rows, seen = [], set()
            for key, size, etag in listing.objects:
                if not key.startswith(prefix) or key in seen:
                    return _web_refusal("inconsistent", "the listing named a key twice or outside its folder")
                seen.add(key)
                if key.endswith("/") or bucket_layout.is_keep(key):
                    continue
                rows.append({"key": key, "size": size, "etag": etag, "modified": listing.modified.get(key, "")})
                if len(rows) > WEB_MAX_OBJECTS:
                    return _web_refusal("too_many", "the folder holds too many objects")
            return {"ok": True, "objects": rows, "project": folder[1]}, None
        if what == "get":
            key, etag, limit = req.get("key"), req.get("etag"), req.get("limit")
            folder = _web_folder(ctx, which, key)
            if folder is None or len(key) <= len(folder[0]) or key.endswith("/"):
                return _web_refusal("refused", "a read is allowed inside inbox/ and an active project's in/ only")
            if not isinstance(etag, str) or not etag.strip('"'):
                return _web_refusal("refused", "a read names the version it wants")
            cap = ctx.max_bytes()
            if isinstance(limit, int) and not isinstance(limit, bool) and 0 < limit < cap:
                cap = limit
            head = c.head(key)
            if head is None or str(head.get("ETag", "")).strip('"') != etag.strip('"'):
                return _web_refusal("changed", "the object is gone or is another version now")
            if int(head.get("Content-Length", 0) or 0) > cap:
                return _web_refusal("too_large", "the object is larger than the limit")
            tmp = Path(tempfile.mkstemp(prefix="awb-web-", dir=_tmp_dir(ctx))[1])
            try:
                c.get(key, tmp, if_match=etag)
                if tmp.stat().st_size > cap:
                    raise XchgError("the object grew past the limit")
            except BaseException:
                tmp.unlink(missing_ok=True)
                raise
            return {"ok": True, "etag": etag.strip('"'), "size": tmp.stat().st_size, "project": folder[1]}, tmp
        return _web_refusal("refused", "the web mode knows months, list and get")
    except obs.OBSError as err:
        if err.status == 412:
            return _web_refusal("changed", "the object is another version now")
        return _web_refusal("http", "the object storage refused the read", err.status)
    except XchgError as err:
        return _web_refusal("too_large", str(err))


# The owner's CLI (`awb bucket`, `awb import`, `awb dataset put`, `awb report --codes --put`) reaches the owner
# bucket through the admin socket
# (F1 step 11): three calls, list, get and put, each inside the folders of the layout of awb/bucket_layout.py.
_OWNER_PROJECT = "^" + bucket_layout.MONTH + "/(" + codes.TCP_PROJECT + ")/"
_OWNER_MONTH_RE = re.compile("^" + bucket_layout.MONTH + "/$")
_OWNER_FOLDER_RE = re.compile(_OWNER_PROJECT)
_OWNER_INVENTORY_RE = re.compile("^" + re.escape(bucket_layout.INVENTORY_PREFIX)
                                 + r"(?:laptop|host|owner-bucket|lab-bucket)-[0-9]{8}-[0-9]{6}"
                                 + r"(?:-[a-z0-9][a-z0-9-]{0,31})?\.tsv$")
"""A coded inventory under reports/inventory/ (awb/inventory.py file_name): the one read of reports/."""
_OWNER_PLAN_RE = re.compile("^" + re.escape(bucket_layout.PLAN_PREFIX) + r"[0-9]{8}-[0-9]{6}/"
                            + re.escape(bucket_layout.PLAN_FILE) + "$")
"""The laptop part of a move plan (`awb files plan --put`, bucket_layout.plan_key): a put of the owner's CLI."""
_OWNER_DATASET_RE = re.compile("^" + re.escape(bucket_layout.DATASET_PREFIX) + r"(?:\d{4}-\d{2}-\d{2}/)?[^/]+$")


def _owner_plain(path) -> bool:
    return isinstance(path, str) and not path.startswith("/") and "//" not in path and \
        ".." not in path.split("/") and not any(ord(c) < 32 or ord(c) == 127 for c in path)


def owner_list_ok(ctx: Context, prefix, delimiter) -> bool:
    """A listing of the top, of a month or of anything inside the folder of an active project, the dataset, the
    reports or inbox/ (keys and sizes only: `awb files inventory --buckets` withholds a name the check finds)."""
    if not _owner_plain(prefix) or delimiter not in ("", "/"):
        return False
    if prefix == "" or _OWNER_MONTH_RE.match(prefix):
        return delimiter == "/"
    if prefix.startswith((bucket_layout.DATASET_PREFIX, bucket_layout.REPORTS_PREFIX)) or prefix in INBOXES:
        return True
    m = _OWNER_FOLDER_RE.match(prefix)
    return bool(m) and ctx.active_project(m.group(1)) is not None


_LAB_FOLDER_RE = re.compile("^(%s)/" % codes.TCP_PROJECT_WIDE)
_LAB_MONTH_FOLDER_RE = re.compile("^%s/(%s)/" % (bucket_layout.MONTH, codes.TCP_PROJECT_WIDE))


def lab_list_ok(prefix, delimiter) -> bool:
    """The owner's one listing of the lab bucket (`awb files inventory --buckets`): the top with "/", inbox/ and
    anything inside a folder named by a project code. A listing names keys, sizes, etags and times, never a byte."""
    if not _owner_plain(prefix) or delimiter not in ("", "/"):
        return False
    if prefix == "" or _OWNER_MONTH_RE.match(prefix):
        return delimiter == "/"
    return prefix in INBOXES or bool(_LAB_FOLDER_RE.match(prefix)) or bool(_LAB_MONTH_FOLDER_RE.match(prefix))


def owner_key_ok(ctx: Context, key, method: str) -> bool:
    """The keys of the owner bucket the owner's CLI may touch. GET: a file of a project's in/ or emails/ and a laptop
    inventory of reports/inventory/ (the plan of R5 reads it). DELETE (`bucket_drop_in`): a file of a project's in/
    or emails/. PUT: the folder marks (an empty put, emails/ too), the .keep of in/, a result (a file at the top of the folder; out/ of the old
    layout, .keep too, while the move runs), the dataset files, the two
    files of reports/ (bucket_layout.REPORT_KEYS) and the laptop part of a move plan (reports/plan/<stamp>/PLAN.tsv,
    the plan of R5); the project is active."""
    if not _owner_plain(key) or not key or key.endswith("/") and method in ("GET", "DELETE"):
        return False
    if method == "PUT" and (_OWNER_DATASET_RE.match(key) or key in bucket_layout.REPORT_KEYS
                            or _OWNER_PLAN_RE.match(key)):
        return True
    if method == "GET" and _OWNER_INVENTORY_RE.match(key):
        return True
    m = _OWNER_FOLDER_RE.match(key)
    if not m or ctx.active_project(m.group(1)) is None:
        return False
    rest = key[m.end():]
    if method in ("GET", "DELETE"):
        return any(rest.startswith(sub) and len(rest) > len(sub) for sub in bucket_layout.ORIGINALS)
    if rest in ("", bucket_layout.IN, bucket_layout.EMAILS, bucket_layout.OUT, bucket_layout.IN + bucket_layout.KEEP):
        return True
    if rest and "/" not in rest and not rest.startswith(("_", ".")):
        return True
    return rest.startswith(bucket_layout.OUT) and len(rest) > len(bucket_layout.OUT) and "/" not in rest[len(bucket_layout.OUT):]


_OWNER_OUT_FILE_RE = re.compile(r"^(%s)/(%s)/(?:out/)?([^/_.][^/]*)$" % (bucket_layout.MONTH, codes.TCP_PROJECT_WIDE))
"""A result of a project folder: at its top, or in out/ of the old layout."""
_STAMP_RE = re.compile(r"[0-9]{8}-[0-9]{6}")


def owner_archive_ok(ctx: Context, key, target) -> bool:
    """`bucket_archive` (task BK4): a result of an active project (at the top of its folder or in out/ of the old
    layout), never the .keep, to
    `<YYYY-MM>/<code>/_archive/<stamp>/<name>` of the same folder under the same name."""
    from awb import filesplan

    if not (_owner_plain(key) and _owner_plain(target)):
        return False
    m = _OWNER_OUT_FILE_RE.match(key)
    if not m or m.group(3) == bucket_layout.KEEP or ctx.active_project(m.group(2)) is None:
        return False
    parts = target.split("/")
    return len(parts) == 5 and bool(_STAMP_RE.fullmatch(parts[3])) and \
        target == "%s/%s/%s/%s/%s" % (m.group(1), m.group(2), filesplan.ARCHIVE, parts[3], m.group(3))


def owner_put_refusal(ctx: Context, req: dict) -> str | None:
    """Why a bucket_put is refused before its bytes are read, or None."""
    if not owner_key_ok(ctx, req.get("key"), "PUT"):
        return ("a put is allowed into the out/ folder of an active project, the dataset folder and the files of "
                "reports/ only")
    length = req.get("length")
    if not isinstance(length, int) or isinstance(length, bool) or length < 0:
        return "a put names its length"
    if req["key"].endswith("/") and length:
        return "a folder mark is empty"
    return None


def serve_bucket(ctx: Context, req: dict, upload: Path | None) -> tuple[dict, Path | None]:
    """The owner's CLI: `bucket_list`, `bucket_get`, `bucket_put` on the owner bucket and `lab_list` on the lab
    bucket (the admin socket checks the peer). OBS GET, PUT and LIST, and the DELETE of `bucket_drop_in`: a file of in/ of an active project, after
    `awb import --auto` took it into the vault; the upload limit is max_mb of keys.conf. `bucket_archive` moves a
    file of out/ into _archive/ of its folder (owner_archive_ok): copy, compare, then delete (task BK4)."""
    from awb import obs

    op = req.get("op")
    try:
        c = ctx.client("lab" if op == "lab_list" else "owner")
    except XchgError as err:
        return {"ok": False, "kind": "setup", "error": str(err)}, None
    try:
        if op in ("bucket_list", "lab_list"):
            prefix, delimiter = req.get("prefix"), req.get("delimiter") or ""
            if not (lab_list_ok(prefix, delimiter) if op == "lab_list" else owner_list_ok(ctx, prefix, delimiter)):
                return {"ok": False, "kind": "refused", "error": "refused"}, None
            listing = c.list(prefix, delimiter)
            return {"ok": True, "objects": [list(o) for o in listing.objects], "prefixes": list(listing.prefixes),
                    "modified": dict(listing.modified)}, None
        key = req.get("key")
        if op == "bucket_archive":
            # task BK4: an older version in out/ goes to _archive/<stamp>/ before `awb bucket put` puts a new one of
            # its group: copy, size and md5 compared, then the source deleted (filestidy.move_object)
            from awb import filestidy

            target = req.get("target")
            if not owner_archive_ok(ctx, key, target):
                return {"ok": False, "kind": "refused", "error": "refused"}, None
            result, reason = filestidy.move_object(c, key, target)
            if result != filestidy.OK:
                return {"ok": False, "kind": result, "error": reason}, None
            return {"ok": True, "reason": reason}, None
        if not owner_key_ok(ctx, key, {"bucket_get": "GET", "bucket_drop_in": "DELETE"}.get(op, "PUT")):
            return {"ok": False, "kind": "refused", "error": "refused"}, None
        if op == "bucket_drop_in":
            # `awb import --auto`: a file of a project's in/ after the vault holds its original (lc-laptop-clean);
            # never the .keep that keeps an empty in/ visible in S3 clients
            if key.rsplit("/", 1)[-1] == ".keep":
                return {"ok": False, "kind": "refused", "error": "refused"}, None
            etag = req.get("etag")
            if etag is not None:
                # the drop names the bytes the vault holds: a file put under the same name since the fetch is a
                # new file and stays for the next import (tcp-bytg ask 2026-11-30-14: a second file was lost)
                if not isinstance(etag, str) or not re.fullmatch(r"[A-Za-z0-9-]{1,80}", etag):
                    return {"ok": False, "kind": "refused", "error": "refused"}, None
                head = c.head(key)
                if head is None:
                    return {"ok": True, "state": "gone"}, None
                if str(head.get("ETag", "")).strip('"').lower() != etag.lower():
                    return {"ok": True, "state": "changed"}, None
            c.delete(key)
            return {"ok": True, "state": "dropped"}, None
        if op == "bucket_get":
            head = c.head(key)
            if head is None:
                return {"ok": False, "kind": "http", "status": 404, "error": "HTTP 404"}, None
            if int(head.get("Content-Length", 0) or 0) > ctx.max_bytes():
                return {"ok": False, "kind": "too_large", "error": "the object is larger than the limit"}, None
            tmp = Path(tempfile.mkstemp(prefix="awb-bucket-", dir=_tmp_dir(ctx))[1])
            try:
                c.get(key, tmp)
                if tmp.stat().st_size > ctx.max_bytes():
                    raise XchgError("the object grew past the limit")
            except BaseException:
                tmp.unlink(missing_ok=True)
                raise
            return {"ok": True, "etag": str(head.get("ETag", "")).strip('"'), "size": tmp.stat().st_size}, tmp
        if upload is None:
            return {"ok": False, "kind": "refused", "error": "a put carries its bytes"}, None
        ctype = req.get("content_type")
        ctype = ctype if isinstance(ctype, str) and re.fullmatch(r"[a-z0-9.+/-]{1,100}", ctype) else "application/octet-stream"
        c.put_file(key, upload, ctype)
        return {"ok": True, "size": upload.stat().st_size}, None
    except obs.OBSError as err:
        return {"ok": False, "kind": "http", "status": err.status, "error": str(err)}, None
    except XchgError as err:
        return {"ok": False, "kind": "too_large", "error": str(err)}, None


# xchg.py imports this module at its end and its session side calls from_in, hold_line, put_key_ok and put_kind.
# Whichever of the two loads first, the join runs once both hold their names.
parts.join("awb.tcp.xchg", __name__)
