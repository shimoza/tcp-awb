"""The review of the drafts of `awb docs report` on the owner console (the owner's word of 2026-12-05).

The owner reads every draft of an issue for the TCP documentation in his console: what it is (category, type and
section of the document, flags), its text field by field, every version with the difference between two of them
and every action. He edits in place, changes the category, writes a comment for the model, approves, drops and,
with a second confirmation and a code, publishes. Served by the materials service (awb/tcp/web/materials_api.py:
the owner user, the name check, no network) behind the gateway's owner host:

    GET  /api/owner/docs-reports           every draft with its state and the number per state, whether the store
                                           can be written and whether the GitHub helper answers
    GET  /api/owner/docs-reports/item      ?id=DR-NNNN[&from=N&to=M]: one draft in full; with from and to the lines
                                           of version N against version M
    POST /api/owner/docs-reports/act       {"id", "action", ...}: edit {fields, base}, category {category, why},
                                           comment {comment}, take-back, approve {base}, drop {why}, restore,
                                           check, find, record {url}, release, prepare
    POST /api/owner/docs-reports/publish   {"id", "sha256", "confirm"}: the second confirmation of a post

A post takes two steps of the owner, and this service holds him to both. `prepare` answers with the title and the
body exactly as they would be posted, the repository and the account, and a confirmation word that is good for ten
minutes, for this draft and this text alone. `publish` needs that word: no request posts a text that was not laid
before the owner first. The word lives in the memory of this service only.

The store and its rules are awb/tcp/docsreview.py. This service posts nothing itself: `publish` writes the line
`publish started` and asks the helper of awb/tcp/docsgithub.py, which checks that line again and opens the issue
with gh. Without the helper `publish` is refused before anything changes; the owner then opens the filled form of
the repository in his browser (the address is in the item) and records the address of his issue.

A refusal names fields and kinds, never a value. Every answer carries Cache-Control no-store.
"""
from __future__ import annotations

import re
import secrets
import threading
import time
import urllib.parse
from pathlib import Path

from awb.tcp import docsgithub, docsreport, docsreview

ROWS = "/api/owner/docs-reports"
ITEM = ROWS + "/item"
ACT = ROWS + "/act"
PUBLISH = ROWS + "/publish"
PATHS = (ROWS, ITEM, ACT, PUBLISH)
BODY_MAX = 131072
ACTIONS = ("edit", "category", "comment", "take-back", "approve", "drop", "restore", "check", "find", "record",
           "release", "prepare")
NEEDS_BASE = ("edit", "category", "comment", "approve")
CONFIRM_SECONDS = 600
NO_HELPER = ("The GitHub helper does not run on this host, so nothing can be posted from here. Open the filled form "
             "instead and record the address of your issue.")
NO_STORE = ("The drafts lie in a folder this service cannot write. Run awb docs report migrate once on the host, "
            "then reload.")


class Refused(Exception):
    def __init__(self, status: int, message: str):
        super().__init__(message)
        self.status = status


def _base(data) -> dict | None:
    base = data.get("base")
    if base is None:
        return None
    if not (isinstance(base, dict) and isinstance(base.get("version"), int) and isinstance(base.get("sha256"), str)):
        raise Refused(400, "Invalid request.")
    return {"version": base["version"], "sha256": base["sha256"]}


class Review:
    """The review section for one store. `helper` asks the GitHub helper (docsgithub.call)."""

    def __init__(self, folder: Path | None = None, docs: Path | None = None, helper=None):
        self._folder, self.docs, self.helper = folder, docs, helper or docsgithub.call
        self.clock = time.monotonic
        self._confirm: dict[str, tuple[str, str, float]] = {}
        self._lock = threading.Lock()

    def _word(self, draft_id: str, sha: str) -> str:
        """A new confirmation word for this draft and this text; an older one of the draft is void."""
        word = secrets.token_hex(8)
        with self._lock:
            self._confirm[draft_id] = (word, sha, self.clock() + CONFIRM_SECONDS)
        return word

    def _confirmed(self, draft_id: str, sha: str, word) -> bool:
        """True once for the word `prepare` gave for this draft and this text, inside its ten minutes."""
        with self._lock:
            kept = self._confirm.pop(draft_id, None)
        return bool(kept and isinstance(word, str) and secrets.compare_digest(kept[0], word) and kept[1] == sha
                    and self.clock() <= kept[2])

    # ------------------------------------------------------------------------------------------------ the store

    def folder(self, write: bool = False) -> Path:
        """The store; before the first write on a sealed host the drafts of the first store are copied into the
        store this service may write."""
        if self._folder is not None:
            return self._folder
        folder = docsreport.store()
        if write and folder == docsreport.first_store() and docsreport.state_store() is not None:
            try:
                docsreview.adopt()
            except (docsreport.ReportError, OSError):
                raise Refused(503, NO_STORE) from None
            folder = docsreport.store()
        return folder

    def github(self) -> dict:
        try:
            status = self.helper("status", timeout=3)
        except (docsgithub.Unavailable, docsreport.ReportError):
            return {"helper": False, "post": False, "account": ""}
        return {"helper": bool(status.get("ok")), "post": bool(status.get("ok") and status.get("post")),
                "account": str(status.get("account") or "")[:40]}

    def _guard(self, call):
        try:
            return call()
        except docsreview.Conflict as err:
            raise Refused(409, str(err)) from None
        except docsreport.Refused as err:
            raise Refused(422, "; ".join(err.reasons)) from None
        except docsreport.ReportError as err:
            text = str(err)
            raise Refused(404 if text.startswith("no draft ") else 503, text) from None
        except PermissionError:
            raise Refused(503, NO_STORE) from None
        except OSError as err:
            raise Refused(503, NO_STORE if getattr(err, "errno", 0) == 30 else "The drafts cannot be read or "
                                                                               "written right now.") from None

    def _item(self, draft_id: str, folder: Path) -> dict:
        return docsreview.item(draft_id, folder=folder, docs=self.docs)

    # ----------------------------------------------------------------------------------------------- the answers

    def rows(self) -> dict:
        out = docsreview.rows(self.folder())
        out["github"] = self.github()
        return out

    def item(self, query: str) -> dict:
        try:
            q = urllib.parse.parse_qs(query, strict_parsing=True, max_num_fields=3)
        except ValueError:
            raise Refused(400, "Invalid request.") from None
        draft_id = (q.get("id") or [""])[0]
        if not docsreport.ID_RE.fullmatch(draft_id) or set(q) - {"id", "from", "to"}:
            raise Refused(400, "Invalid request.")
        folder = self.folder(write=True)
        out = self._guard(lambda: self._item(draft_id, folder))
        if "from" in q or "to" in q:
            try:
                a, b = int((q.get("from") or [""])[0]), int((q.get("to") or [""])[0])
            except ValueError:
                raise Refused(400, "Invalid request.") from None
            known = {v["n"] for v in out["versions"]}
            if a not in known or b not in known:
                raise Refused(404, "No such version.")
            out["diff"] = {"from": a, "to": b, "lines": self._guard(lambda: docsreview.diff(draft_id, a, b, folder))}
        return out

    def act(self, data) -> dict:
        if not isinstance(data, dict):
            raise Refused(400, "Invalid request.")
        draft_id, action = data.get("id"), data.get("action")
        if not (isinstance(draft_id, str) and docsreport.ID_RE.fullmatch(draft_id)) or action not in ACTIONS:
            raise Refused(400, "Invalid request.")
        base = _base(data)
        folder = self.folder(write=True)
        extra = {}

        def text(key: str) -> str:
            value = data.get(key)
            if not isinstance(value, str):
                raise Refused(400, "Invalid request.")
            return value

        def run():
            if base is None and action in NEEDS_BASE:
                # what the owner saw must be what he acts on: a text the drafter rewrote after he read it is never
                # approved, edited, commented or given a category by a request that names no version (P3-6 of the
                # review of 2026-12-05); the page sends base with each of the four; an unknown draft answers 404 first
                docsreport.get(draft_id, folder)
                raise Refused(400, "Invalid request: base (the version and the hash you read) is required.")
            if action == "edit":
                docsreview.edit(draft_id, data.get("fields"), base=base, folder=folder)
            elif action == "category":
                docsreview.classify(draft_id, category=text("category"), why=text("why") if "why" in data else None,
                                    terms=text("terms") if "terms" in data else None, base=base, folder=folder)
            elif action == "comment":
                docsreview.comment(draft_id, text("comment"), base=base, folder=folder)
            elif action == "take-back":
                docsreview.take_back(draft_id, folder=folder)
            elif action == "approve":
                docsreview.approve(draft_id, base=base, folder=folder)
            elif action == "drop":
                docsreview.drop(draft_id, text("why"), folder=folder)
            elif action == "restore":
                docsreview.restore(draft_id, folder=folder)
            elif action == "record":
                docsreview.record(draft_id, text("url"), folder=folder)
            elif action == "release":
                docsreview.release(draft_id, folder=folder)
            elif action == "prepare":
                head, issue = docsreport.get(draft_id, folder)
                if docsreport.state_of(head, issue) != "approved":
                    raise docsreport.Refused("%s is not approved" % head["id"])
                found = docsreport.final_screen(issue)
                if found:
                    raise docsreport.Refused(found)
                title, body = docsreview.payload(issue)
                sha = docsreport.text_hash(issue)
                extra["prepare"] = {"confirm": self._word(draft_id, sha), "sha256": sha, "repo": head["repo"],
                                    "title": title, "body": body, "seconds": CONFIRM_SECONDS,
                                    "github": self.github()}
            elif action in ("check", "find"):
                docsreview.ensure(draft_id, folder=folder, actor="service")
                try:
                    got = self.helper(action, id=draft_id)
                except docsgithub.Unavailable:
                    raise Refused(503, "The GitHub helper does not run on this host. Use the search link "
                                       "instead.") from None
                if not got.get("ok"):
                    raise Refused(502, "GitHub could not be read. Try again in a minute.")
                if action == "check" and isinstance(got.get("result"), dict):
                    docsreview.save_checks(draft_id, got["result"], folder=folder)
                elif action == "find":
                    extra["found"] = [r for r in got.get("issues") or [] if isinstance(r, dict)][:10]
            return self._item(draft_id, folder)

        out = self._guard(run)
        return dict(out, **extra)

    def publish(self, data) -> dict:
        """The owner's second confirmation of a post. The helper is asked first whether it posts at all, so a host
        without it changes nothing."""
        if not isinstance(data, dict):
            raise Refused(400, "Invalid request.")
        draft_id, sha = data.get("id"), data.get("sha256")
        if not (isinstance(draft_id, str) and docsreport.ID_RE.fullmatch(draft_id)
                and isinstance(sha, str) and re.fullmatch(r"[0-9a-f]{64}", sha)):
            raise Refused(400, "Invalid request.")
        if not self._confirmed(draft_id, sha, data.get("confirm")):
            raise Refused(409, "The confirmation is missing, used or older than ten minutes. Open Publish again and "
                               "read the text.")
        github = self.github()
        if not github["helper"]:
            raise Refused(503, NO_HELPER)
        if not github["post"]:
            raise Refused(503, "Posting is switched off on the GitHub helper of this host.")
        folder = self.folder(write=True)
        job = self._guard(lambda: docsreview.start_post(draft_id, sha, folder=folder))
        try:
            got = self.helper("post", id=draft_id, sha256=sha, ticket=job["ticket"])
        except (docsgithub.Unavailable, docsreport.ReportError):
            got = {"ok": False, "sure": False, "error": "the helper gave no answer: the outcome is not known"}
        note = ""
        if got.get("ok") and isinstance(got.get("url"), str):
            try:
                docsreview.posted(draft_id, job["ticket"], got["url"], folder=folder)
            except (docsreport.ReportError, OSError):
                note = ("The issue was opened, but its address could not be recorded. Find it on GitHub and record "
                        "its address.")
        else:
            reason = str(got.get("error") or "no reason given")[:200]
            sure = got.get("sure") is True
            self._guard(lambda: docsreview.post_failed(draft_id, job["ticket"], reason, sure=sure, folder=folder))
            note = ("Nothing was posted: %s. The draft is approved again." % reason if sure else
                    "The outcome of the post is not known: %s. Look for the issue on GitHub before anything else, "
                    "then record its address or release the draft." % reason)
        out = self._guard(lambda: self._item(draft_id, folder))
        return dict(out, note=note)
