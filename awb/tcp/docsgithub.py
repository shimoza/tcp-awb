"""The look at GitHub and the post of an approved draft of `awb docs report`: the one place of the Workbench that
opens an issue.

    python3 -I -m awb.tcp.docsgithub     the helper, started by systemd on its socket

The unit and the socket of the helper are not part of the seal yet (the owner decides whether a post goes through gh
or through the filled form in his browser). Until they are, nothing listens, the console refuses Publish before
anything changes and offers the filled form and Record instead.

The review section of the owner console is answered by the materials service, which has no network. What needs
GitHub runs here, in a helper of its own that the owner user alone can reach: one JSON line in, one JSON line out,
on a Unix socket whose peer must be the helper's own uid, and for a post the console service itself (its cgroup).

    {"verb": "status"}                    whether the helper posts and as which account
    {"verb": "check", "id": "DR-NNNN"}    the page read again at its HEAD (is the quote still there) and the issues
                                          of the repository that carry a key term of the draft, both read without a
                                          login
    {"verb": "find", "id": "DR-NNNN"}     the issues of the repository the account opened lately, the ones with the
                                          title of the draft first: the look that comes before any second post
    {"verb": "post", "id": "DR-NNNN", "sha256": H, "ticket": T}
                                          open the issue: `gh api --method POST repos/<org>/<repo>/issues` as the
                                          account gh is logged in with

A post happens only when all of this holds, and each line is checked here again, not taken from the caller:

- the unit of the helper set AWB_DOCS_POST=1. Without it (a shell, a session, a test) `post` refuses and no
  command runs;
- the draft is in the state `publishing` and the last `publish started` line of its history carries this ticket:
  that line is written by the console service after the owner's Publish click and his second confirmation,
  never by this helper;
- the text of the draft has the hash the owner approved and the hash the caller names;
- the ticket was not used before (a file per ticket in the state folder of the helper, created first);
- the repository is one of opentelekomcloud-docs;
- the text passes the screen of awb docs report once more and carries no trace of the tooling
  (docsreport.final_screen: no model, no Workbench, no awb, no draft or fact id, no version, no folder of the host,
  no hidden HTML or character, no footer): only the owner is visible as the one who files it;
- gh is logged in as the account itself (`gh api user`), never an app or a bot; the helper hands gh no token of
  its own environment.

The title and the body are read from the draft file by the helper itself. No label is sent: GitHub drops the labels
of an author without push access anyway. The answer says whether an issue exists (`url`), whether GitHub refused
and nothing was created (`sure`), or that the outcome is not known; a post is never tried a second time here.

The helper reads the store and writes nothing there: the console service keeps the books (awb/tcp/docsreview.py).
"""
from __future__ import annotations

import datetime as dt
import json
import os
import re
import socket
import struct
import subprocess
import sys
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

from awb.tcp import docsreport, docsreview

SOCKET_ENV = "AWB_DOCS_GITHUB_SOCKET"
SOCKET = "/run/awb-docs-github.sock"
POST_ENV = "AWB_DOCS_POST"
ACCOUNT_ENV = "AWB_DOCS_ACCOUNT"
ACCOUNT = "shimoza"
API = "https://api.github.com"
AGENT = docsreport.AGENT
SECONDS = 20
POST_SECONDS = 60
LINE_MAX = 4096
ANSWER_MAX = 2 * 1024 * 1024
FOUND_MAX = 10
_ACCOUNT_RE = re.compile(r"[A-Za-z0-9](?:[A-Za-z0-9-]{0,37}[A-Za-z0-9])?")
_QUOTE_RE = re.compile(r"Text of the page as it stands there:\n\n```\n(.*?)\n```", re.S)
_HTTP_RE = re.compile(r"\(HTTP (\d{3})\)")


class Unavailable(Exception):
    """The helper does not answer: it is not installed on this host or it is down."""


def account() -> str:
    name = os.environ.get(ACCOUNT_ENV) or ACCOUNT
    return name if _ACCOUNT_RE.fullmatch(name) else ACCOUNT


def posts() -> bool:
    return os.environ.get(POST_ENV) == "1"


# ------------------------------------------------------------------------------------------------------- the reads

def read_json(url: str):
    """One GET of the public GitHub API without a login; ReportError when it cannot be read."""
    req = urllib.request.Request(url, headers={"User-Agent": AGENT, "Accept": "application/vnd.github+json"})
    try:
        with urllib.request.urlopen(req, timeout=SECONDS) as resp:
            raw = resp.read(ANSWER_MAX + 1)
        if len(raw) > ANSWER_MAX:
            raise ValueError
        return json.loads(raw)
    except (urllib.error.URLError, OSError, ValueError):
        raise docsreport.ReportError("GitHub could not be read") from None


def _issue(row) -> dict | None:
    if not isinstance(row, dict) or "pull_request" in row:
        return None
    url, title = row.get("html_url"), row.get("title")
    if not (isinstance(url, str) and docsreport.ISSUE_RE.fullmatch(url) and isinstance(title, str)):
        return None
    return {"number": int(url.rsplit("/", 1)[1]), "title": title[:200], "url": url,
            "state": row.get("state") if row.get("state") in ("open", "closed") else "",
            "created": str(row.get("created_at") or "")[:10]}


def check(draft_id: str, *, folder: Path | None = None, fetch=None, read=None, now: dt.datetime | None = None) -> dict:
    """The look at GitHub for one draft: {"at", "page": same|changed|unreadable, "terms", "duplicates": the issues
    that carry a term (None when the search could not be read)}."""
    head, issue = docsreport.get(draft_id, folder)
    repo = head["repo"].split("/", 1)[1]
    m = docsreport._PAGE_RE.fullmatch(head["page"])
    page = "unreadable"
    if m:
        try:
            text = (fetch or docsreport.fetch_page)(docsreport.RAW % (docsreport.ORG, repo, "HEAD",
                                                                      head["page"][len(repo) + 1:]))
            quote = _QUOTE_RE.search(issue)
            if quote:
                page = "same" if docsreport.flat(quote.group(1)) in docsreport.flat(text) else "changed"
            else:
                page = "changed" if docsreport.body_text(text) else "same"
        except docsreport.ReportError:
            page = "unreadable"
    terms = [t.strip() for t in head["dup_terms"].split(";") if t.strip()]
    found, seen = [], set()
    try:
        for term in terms:
            query = 'repo:%s is:issue "%s"' % (head["repo"], term)
            answer = (read or read_json)("%s/search/issues?per_page=%d&q=%s"
                                         % (API, FOUND_MAX, urllib.parse.quote(query)))
            for row in (answer.get("items") if isinstance(answer, dict) else None) or []:
                hit = _issue(row)
                if hit and hit["number"] not in seen:
                    seen.add(hit["number"])
                    found.append(dict(hit, term=term))
    except docsreport.ReportError:
        found = None
    return {"at": docsreview._stamp(now), "page": page, "terms": terms,
            "duplicates": found[:FOUND_MAX] if found is not None else None}


def find(draft_id: str, *, folder: Path | None = None, read=None, now: dt.datetime | None = None) -> list[dict]:
    """The issues the account opened in the repository of the draft in the last two days, those with the title of
    the draft first and marked `same_title`."""
    head, issue = docsreport.get(draft_id, folder)
    since = ((now or dt.datetime.now(dt.timezone.utc)) - dt.timedelta(days=2)).strftime("%Y-%m-%dT%H:%M:%SZ")
    answer = (read or read_json)("%s/repos/%s/issues?state=all&per_page=30&creator=%s&since=%s"
                                 % (API, head["repo"], account(), urllib.parse.quote(since)))
    title = docsreport.title_of(issue)
    rows = [dict(hit, same_title=hit["title"] == title)
            for hit in (_issue(r) for r in (answer if isinstance(answer, list) else [])) if hit]
    return sorted(rows, key=lambda r: (not r["same_title"], -r["number"]))[:FOUND_MAX]


# -------------------------------------------------------------------------------------------------------- the post

def _gh(args: list[str], body: str):
    """Run gh with the JSON of the issue on its standard input. Never reached unless the unit switched posting on."""
    if not posts():
        raise RuntimeError("posting is switched off")
    env = {"PATH": "/usr/local/bin:/usr/bin:/bin", "HOME": os.environ.get("HOME", ""), "NO_COLOR": "1",
           "GH_NO_UPDATE_NOTIFIER": "1", "GH_PROMPT_DISABLED": "1"}
    for key in ("XDG_CONFIG_HOME", "XDG_STATE_HOME", "XDG_CACHE_HOME", "GH_CONFIG_DIR"):
        if os.environ.get(key):
            env[key] = os.environ[key]
    return subprocess.run(["gh"] + args, input=body, capture_output=True, text=True, timeout=POST_SECONDS, env=env)


def _claim(ticket: str, state: Path | None) -> bool:
    """True when this ticket was never used on this helper; the claim is a file created before the post."""
    if state is None:
        return False
    try:
        state.mkdir(mode=0o700, exist_ok=True)
        os.close(os.open(state / ticket, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o600))
    except OSError:
        return False
    return True


def gh_login(runner=None) -> str:
    """The login gh posts as ("" when gh does not say): the account itself, never an app or a bot."""
    try:
        done = (runner or _gh)(["api", "user", "--jq", ".login"], "")
    except (FileNotFoundError, subprocess.TimeoutExpired, OSError, RuntimeError):
        return ""
    return (done.stdout or "").strip() if done.returncode == 0 else ""


def post(draft_id: str, sha256: str, ticket: str, *, folder: Path | None = None, state: Path | None = None,
         runner=None, login=None, register_path: Path | None = None) -> dict:
    """Open the issue of one draft, once. {"ok": True, "url"} or {"ok": False, "sure": nothing was created,
    "error": fixed words}. Every condition of the module text is checked here. `login` gives the login gh posts as;
    without it the helper asks gh itself, except where a test stands in for gh with `runner`."""
    def no(error: str, sure: bool = True) -> dict:
        return {"ok": False, "sure": sure, "error": error}

    if not posts():
        return no("posting is switched off on this helper")
    if not (isinstance(ticket, str) and re.fullmatch(r"[0-9a-f]{16}", ticket)
            and isinstance(sha256, str) and re.fullmatch(r"[0-9a-f]{64}", sha256)):
        return no("the request names no ticket and no hash")
    try:
        head, issue = docsreport.get(draft_id, folder)
        started = [e for e in docsreview.events_of(folder or docsreport.store(), head["id"])
                   if e["action"] == "publish started"]
    except (docsreport.ReportError, OSError):
        return no("the draft or its history cannot be read")
    if head["state"] != "publishing" or not started or started[-1]["note"] != ticket:
        return no("the draft does not wait for this post")
    if not (docsreport.text_hash(issue) == sha256 == head["text_sha256"] == started[-1]["sha256"]):
        return no("the text is not the one that was approved")
    if not re.fullmatch(r"%s/[a-z0-9][a-z0-9._-]{0,99}" % re.escape(docsreport.ORG), head["repo"]):
        return no("the repository is not one of the documentation")
    title, body = docsreview.payload(issue)
    if not title or not body.strip():
        return no("the issue has no title or no text")
    try:
        found = docsreport.final_screen(issue, register_path)
    except docsreport.ReportError:
        return no("the text screen cannot run")
    if found:
        return no("the text carries %s: nothing is posted" % ", ".join(dict.fromkeys(f.split(": ", 1)[1]
                                                                                   for f in found)))
    if login is not None or runner is None:
        if (login or (lambda: gh_login(runner)))() != account():
            return no("gh is not logged in as the account %s: nothing is posted" % account())
    if state is None and os.environ.get("STATE_DIRECTORY"):
        state = Path(os.environ["STATE_DIRECTORY"].split(":")[0]) / "tickets"
    if not _claim(ticket, state):
        return no("this ticket was used before or cannot be kept: look for the issue first", sure=False)
    try:
        done = (runner or _gh)(["api", "--method", "POST", "repos/%s/issues" % head["repo"], "--input", "-"],
                               json.dumps({"title": title, "body": body}))
    except FileNotFoundError:
        return no("gh is not installed for the helper")
    except (subprocess.TimeoutExpired, OSError, RuntimeError):
        return no("gh did not come back: the outcome is not known", sure=False)
    if done.returncode == 0:
        try:
            url = json.loads(done.stdout).get("html_url")
        except (ValueError, AttributeError):
            url = None
        m = docsreport.ISSUE_RE.fullmatch(url) if isinstance(url, str) else None
        if m and m.group(1) == head["repo"]:
            return {"ok": True, "url": url}
        return no("gh answered without the address of an issue: the outcome is not known", sure=False)
    status = _HTTP_RE.search(done.stderr or "")
    if status and status.group(1)[0] == "4":
        return no("GitHub refused the issue (HTTP %s)" % status.group(1))
    if re.search(r"gh auth login|not logged in|authentication", done.stderr or "", re.I):
        return no("gh is not logged in for the helper")
    return no("gh failed%s: the outcome is not known" % (" (HTTP %s)" % status.group(1) if status else ""),
              sure=False)


# ------------------------------------------------------------------------------------------- the helper and its caller

def answer(request, *, folder: Path | None = None, state: Path | None = None) -> dict:
    """The answer to one request of the socket. Fixed words and public data only."""
    if not isinstance(request, dict):
        return {"ok": False, "error": "not a request"}
    verb, draft_id = request.get("verb"), request.get("id")
    if verb == "status":
        return {"ok": True, "post": posts(), "account": account()}
    if not isinstance(draft_id, str) or not docsreport.ID_RE.fullmatch(draft_id):
        return {"ok": False, "error": "no draft id"}
    try:
        if verb == "check":
            return {"ok": True, "result": check(draft_id, folder=folder)}
        if verb == "find":
            return {"ok": True, "issues": find(draft_id, folder=folder)}
        if verb == "post":
            return post(draft_id, request.get("sha256"), request.get("ticket"), folder=folder, state=state)
    except docsreport.ReportError as err:
        return {"ok": False, "sure": True, "error": str(err)}
    return {"ok": False, "error": "unknown verb"}


POSTER_CGROUP = "/system.slice/awb-materials.service"
"""The one caller that may ask for a post: the console service (seal/web/awb-materials.service). The helper runs as
the owner user like that service, so every process of the owner passes the uid check: a Claude session of the owner
could write `publish started` itself and ask for the post without his click (P1-3 of the review of 2026-12-05). The
cgroup of a system unit is set by systemd as root; no process of the owner can move itself into it."""
NOT_POSTER = {"ok": False, "sure": True, "error": "only the console service may ask for a post"}


def from_poster(pid: int, proc: Path = Path("/proc")) -> bool:
    """True when the process `pid` runs in the cgroup of the console service and nowhere else (cgroup v2)."""
    try:
        lines = (proc / str(int(pid)) / "cgroup").read_text(encoding="utf-8").splitlines()
    except (OSError, ValueError):
        return False
    paths = [line.split(":", 2)[2] for line in lines if line.count(":") >= 2]
    return bool(paths) and all(p == POSTER_CGROUP for p in paths)


def serve_one(conn: socket.socket, *, poster=None, **kw) -> None:
    """Answer one connection: its peer is this uid, its request is one JSON line. A `post` is answered only for a
    peer in the cgroup of the console service (`poster(pid)`, from_poster by default); status, check and find for
    any process of this uid."""
    try:
        conn.settimeout(POST_SECONDS + SECONDS)
        pid, uid, _ = struct.unpack("3i", conn.getsockopt(socket.SOL_SOCKET, socket.SO_PEERCRED, 12))
        if uid != os.getuid():
            return
        raw = b""
        while b"\n" not in raw and len(raw) <= LINE_MAX:
            chunk = conn.recv(LINE_MAX)
            if not chunk:
                break
            raw += chunk
        try:
            request = json.loads(raw.split(b"\n", 1)[0]) if len(raw) <= LINE_MAX + 1 else None
        except ValueError:
            request = None
        if (isinstance(request, dict) and request.get("verb") == "post" and posts()
                and not (poster or from_poster)(pid)):
            out = NOT_POSTER
        else:
            out = answer(request, **kw)
        conn.sendall(json.dumps(out).encode("utf-8") + b"\n")
    except OSError:
        pass
    finally:
        conn.close()


def call(verb: str, *, socket_path: str | None = None, timeout: float = POST_SECONDS + 2 * SECONDS, **args) -> dict:
    """Ask the helper; its answer. Unavailable when no helper listens."""
    path = socket_path or os.environ.get(SOCKET_ENV) or SOCKET
    s = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
    try:
        s.settimeout(timeout)
        try:
            s.connect(path)
        except OSError:
            raise Unavailable("the GitHub helper does not listen") from None
        s.sendall(json.dumps(dict(args, verb=verb)).encode("utf-8") + b"\n")
        raw = b""
        while b"\n" not in raw and len(raw) <= ANSWER_MAX:
            chunk = s.recv(65536)
            if not chunk:
                break
            raw += chunk
        out = json.loads(raw.split(b"\n", 1)[0])
        if not isinstance(out, dict):
            raise ValueError
        return out
    except (OSError, ValueError):
        raise docsreport.ReportError("the GitHub helper gave no answer") from None
    finally:
        s.close()


def main() -> int:
    if os.environ.get("LISTEN_PID") != str(os.getpid()) or os.environ.get("LISTEN_FDS") != "1":
        print("awb.tcp.docsgithub: socket activation required", file=sys.stderr)
        return 2
    docsreport.owner_side()
    listener = socket.socket(fileno=3)
    while True:
        conn, _ = listener.accept()
        serve_one(conn)


if __name__ == "__main__":
    sys.exit(main())
