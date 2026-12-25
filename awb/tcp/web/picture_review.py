"""The held pictures of the intake (awb/images.py) on the owner console: look at them and release them at once.

A picture of an import is held on the vault side until the owner looked at it: nothing reads a name out of its pixels.
On the terminal that look needed a copy of the vault's files and one `awb images release` per file. Here the owner sees
the pictures of a customer or project as they are, unticks what must stay and releases the rest with one button.

    GET  /api/owner/pictures          the files with held pictures by code: ids, numbers, types, sizes and dates
    GET  /api/owner/pictures/item     ?customer=&file=&n=: one picture without its metadata, for this answer alone
    POST /api/owner/pictures/release  {"customer", "project", "file", "numbers"}: the pictures of one file

Served by the materials service (awb/tcp/web/materials_api.py: the owner user and the vault). It cannot write into a
project folder, so a released picture goes to the project adapter (awb/tcp/web/create_api.py, the work user) over its
socket, which lands it. The checks are those of the command (`images.release`): the hash, the metadata, the names a
picture carries besides its pixels. A picture this page cannot show is not released from it: nobody looked at it.
A picture is kept in no file, log or status here, and every answer carries Cache-Control no-store.
"""
from __future__ import annotations

import base64
import hashlib
import threading

from awb import codes, config, images, projects, register

ROWS = "/api/owner/pictures"
ITEM = ROWS + "/item"
RELEASE = ROWS + "/release"
PATHS = (ROWS, ITEM, RELEASE)
BODY_MAX = 16384
SHOWN_MAX = 8 * 1024 * 1024
"""The largest picture a page shows: its base64 form fits the answer the gateway passes on (12 MiB)."""
TYPES = {"png": "image/png", "jpg": "image/jpeg", "jpeg": "image/jpeg", "webp": "image/webp", "gif": "image/gif",
         "bmp": "image/bmp", "svg": "image/svg+xml"}
INVALID = "Invalid request."
GONE = "This picture is not held any more. Read the list again."
NOT_SHOWN = "A picture this page cannot show is released on the terminal after a look."
NOT_OWNER = "The release is the owner's. This service does not run as the owner."
DOWN = "The held pictures cannot be read."
BUSY = "A release runs already. Wait for its result."


class Refused(Exception):
    def __init__(self, status: int, message: str):
        super().__init__(message)
        self.status = status


def owner_may_release() -> bool:
    from awb import vault

    return not (config.is_work_user() or vault.in_assistant_session())


def media_type(ext: str, data: bytes) -> str | None:
    """The type a browser shows `data` as, by its first bytes and not by its name; None for any other content."""
    fmt = images.picture_format(data)
    if fmt:
        return TYPES[fmt] if images.shows_pixels(data) else None
    if data[:6] in (b"GIF87a", b"GIF89a"):
        return TYPES["gif"]
    if data[:2] == b"BM" and ext == "bmp":
        return TYPES["bmp"]
    # a browser runs no script and loads nothing from a drawing inside an img element
    return TYPES["svg"] if ext == "svg" and b"<svg" in data[:65536] else None


def _shown(row: dict) -> bool:
    return row.get("ext") in TYPES and 0 < int(row.get("bytes") or 0) <= SHOWN_MAX


def _held(manifest: dict) -> list[dict]:
    return [r for r in manifest["images"] if r.get("state") == "held"]


class Review:
    """`send(project code, body)` hands one picture to the project adapter and raises when it did not land."""

    def __init__(self, p: config.Paths, send):
        self.p, self.send, self.lock = p, send, threading.Lock()

    def rows(self) -> dict:
        try:
            files = images.held(self.p)
            live = [r for r in projects.load(self.p) if r.state in projects.LIVE_STATES]
        except (images.ImageError, projects.ProjectError, OSError):
            raise Refused(503, DOWN) from None
        by_code: dict[str, dict] = {}
        damaged = 0
        for f in files:
            if f.get("damaged"):
                damaged += 1
                continue
            if not f["held"]:
                continue
            try:
                m = images.load_manifest(images.folder(self.p, f["customer"], f["file"]))
            except images.ImageError:
                damaged += 1
                continue
            group = by_code.setdefault(f["customer"], {"customer": f["customer"], "files": []})
            group["files"].append({
                "file": f["file"], "kind": str(f["kind"] or "-"), "date": str(m.get("date") or ""),
                "pictures": [{"n": int(r["n"]), "ext": str(r["ext"]), "bytes": int(r.get("bytes") or 0),
                              "shown": _shown(r)} for r in _held(m)]})
        groups = []
        for code, group in by_code.items():
            mine = [r for r in live if code in (r.code, r.customer)]
            mine.sort(key=lambda r: (r.state != "active", r.code))
            group["files"].sort(key=lambda f: (f["date"], f["file"]), reverse=True)
            groups.append({**group, "projects": [r.code for r in mine]})
        groups.sort(key=lambda g: (g["files"][0]["date"], g["customer"]), reverse=True)
        return {"groups": groups, "damaged": damaged,
                "count": sum(len(f["pictures"]) for g in groups for f in g["files"])}

    def _find(self, customer, file_id) -> dict:
        try:
            return images.load_manifest(images.folder(self.p, customer, file_id))
        except (images.ImageError, TypeError):
            raise Refused(404, GONE) from None

    def item(self, customer: str, file_id: str, number: str) -> dict:
        if not (number.isascii() and number.isdigit() and len(number) <= 4):
            raise Refused(400, INVALID)
        row = next((r for r in _held(self._find(customer, file_id)) if int(r["n"]) == int(number)), None)
        if row is None:
            raise Refused(404, GONE)
        if not _shown(row):
            raise Refused(422, NOT_SHOWN)
        try:
            data = images.held_bytes(self.p, customer, file_id, row)
        except (images.ImageError, OSError) as err:
            raise Refused(503, _line(err)) from None
        kind = media_type(row["ext"], data)
        if kind is None:
            raise Refused(422, NOT_SHOWN)
        return {"file": file_id, "n": int(row["n"]), "type": kind, "data": base64.b64encode(data).decode("ascii")}

    def release(self, data) -> dict:
        if not isinstance(data, dict) or set(data) != {"customer", "project", "file", "numbers"} or \
                any(not isinstance(data[k], str) for k in ("customer", "project", "file")) or \
                not codes.is_project_code(data["project"]) or not isinstance(data["numbers"], list) or \
                not 0 < len(data["numbers"]) <= images.MAX_IMAGES or \
                any(type(n) is not int for n in data["numbers"]):
            raise Refused(400, INVALID)
        if not owner_may_release():
            raise Refused(403, NOT_OWNER)
        customer, file_id, numbers = data["customer"], data["file"], sorted(set(data["numbers"]))
        if not self.lock.acquire(blocking=False):
            raise Refused(409, BUSY)
        try:
            rows = {int(r["n"]): r for r in _held(self._find(customer, file_id))}
            if any(n not in rows for n in numbers):
                raise Refused(409, GONE)
            if not all(_shown(rows[n]) for n in numbers):
                raise Refused(422, NOT_SHOWN)

            def land(row, ready, day):
                if any(media_type(rows[n]["ext"], raw) is None for n, _, raw in ready):
                    raise Refused(422, NOT_SHOWN)
                for _, name, raw in ready:
                    self.send(row.code, {"customer": customer, "file": file_id, "name": name, "day": day,
                                         "sha256": hashlib.sha256(raw).hexdigest(),
                                         "data": base64.b64encode(raw).decode("ascii")})

            try:
                out = images.release(self.p, customer, file_id, numbers, project=data["project"], land=land)
            except images.ImageError as err:
                raise Refused(409, _line(err)) from None
            except (register.RegisterError, OSError) as err:
                raise Refused(503, "The pictures could not be released (%s)." % type(err).__name__) from None
            return {"file": file_id, "project": data["project"], "released": len(out),
                    "folder": "input/%s-img/" % file_id, "warnings": list(images.WARNINGS)}
        finally:
            self.lock.release()


def _line(err: Exception) -> str:
    """The cause as a sentence: the messages of awb/images.py name a file id, a number and a place, never a value."""
    if not isinstance(err, images.ImageError):
        return "The picture could not be read (%s)." % type(err).__name__
    text = str(err).rstrip(".")
    return text[:1].upper() + text[1:] + "."
