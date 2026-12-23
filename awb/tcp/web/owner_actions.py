"""owner-actions: the service behind the owner routes of the console (T9 step 2, DESIGN-owner-level.md section 4).

    python3 -I -m awb.tcp.web.owner_actions --peer awb-web [--socket PATH] [--status FILE] [--log DIR]

It runs as its own system user (awb-owner), never as the owner, on /run/awb-owner.sock (a socket unit: root, group
awb-web, 0660). It answers a connection only when the peer's uid is the gateway's (SO_PEERCRED) and reads one file,
the status the owner's timer writes (`awb owner status --write`): codes, numbers, fixed words, times and checked
decision text and app lines. It opens
nothing else, holds no key, reaches no vault and runs no command.

    GET /api/owner/state      the vault and the key service (state and since), the deployed release, the page,
                              the open dev asks (dev_asks: code, file, title after the name check, created,
                              blocks, reopened when it came back), the open desk asks (desk_asks, the same
                              row, console gap 3) and the open rows of awb queue (queue: readable and rows of id, who, project,
                              what and next after the name check, created, next_changed, stale), Q-0025; what
                              runs now (running: kind, id, project, since, eta, overdue; the events file), Q-0014;
                              what ended in the last 24 hours (ended: kind, id, project, start, end, outcome) and
                              the kinds of phase 2 (labrun, job, vault, keys, login);
                              whether the browser of the project sessions is named (browser: set); the weekly career feed
                              (career_feed: date, records, late; console gap 11); the bucket and egress
                              grants, the kept buckets and the open lab runs (grants, kept, lab_runs; console
                              gaps 6 and 9); the files whose import failed and that no redo brought yet
                              (import_failed: project, stamp, file, state; awb/importfail.py); the request
                              items of the ledger of the last 30 days (requests: readable, since, rows of date,
                              start, end, inside, kind, tags, minutes, done; awb ledger request);
                              the drafts of issues for the documentation (docs_reports: readable,
                              folder, rows of id, state, repo, kb, checked, title, url, drafted, file; awb docs
                              report); the model budget (budget: modes, grants, runner pot, model table,
                              proposals and warnings; awb budget)
    GET /api/owner/ui-runs    the newest runs of the UI queue, the one Publish would take marked
    GET /api/ui-runs          the same runs for the UI runs page (T7 part 2): id, state, created, finished,
                              validation and the summary the owner's timer let pass the name check, else withheld
                              with its class
    GET /api/owner/intake     per customer code the candidates that wait for a review, the time of the report and
                              the newest imports that `awb import CODE --redo` takes (imports: n, stamp, files,
                              folder, redo_tokens on the last redo; console gap 8)
    GET /api/owner/items      checked project decisions, source indexes, defaults and app lines from the status file
    POST /api/owner/publish   {run_id, code}: Publish (T9 step 3). The TOTP code is checked again here against this
                              service's own copy of the secret (/etc/awb/owner-publish.json, awb-owner 600), fresh
                              and once; then the run id alone goes to the root unit on /run/awb-web-publish.sock,
                              which publishes it only when it is the newest PASS run; its one-line answer comes back

Every answer carries `written` (when the owner's timer wrote the status) and `stale` (older than five minutes). A
log line per request goes to <log>/owner-YYYY-MM.tsv (600): time, level, route, result word, request id.
"""
from __future__ import annotations

import argparse
import json
import os
import pwd
import re
import socket
import socketserver
import struct
import sys
import threading
import time
from datetime import datetime, timezone
from http.server import BaseHTTPRequestHandler
from pathlib import Path

from awb.tcp.web import gateway

SOCKET = "/run/awb-owner.sock"
PUBLISH_SOCKET = "/run/awb-web-publish.sock"
SECRETS = Path("/etc/awb/owner-publish.json")
RUN_ID_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,63}$")
CODE_REFUSED = "The code is missing or not current."
PUBLISH_DOWN = "The publish service is unavailable."
STATUS = Path("/var/lib/awb-owner-status/status.json")
LOG_DIR = Path("/var/lib/awb-owner-actions/log")
MAX_STATUS = 256 * 1024
STALE = 300
REQUEST_ID_RE = re.compile(r"^[a-f0-9]{32}$")
UNAVAILABLE = "The owner status is not available yet."
ROUTES = gateway.OWNER_ACTIONS
"""The GET rows of the gateway's owner-route table that come to this service (F1 step 9)."""
OWNER_RUN_KEYS = ("id", "state", "finished", "validation", "diff_bytes", "candidate_only", "publishable")
PAGE_RUN_KEYS = ("id", "state", "created", "finished", "validation", "summary", "withheld")
(PUBLISH,) = gateway.OWNER_POSTS


def read_status(path: Path, opener=None) -> dict | None:
    """The status file, checked field by field; None when it is missing, too large, a link or of another shape."""
    from awb import ownerwait, status_shape

    try:
        fd = (opener or os.open)(str(path), os.O_RDONLY | os.O_NOFOLLOW | os.O_CLOEXEC)
    except OSError:
        return None
    try:
        with os.fdopen(fd, "rb") as fh:
            raw = fh.read(MAX_STATUS + 1)
    except OSError:
        return None
    if len(raw) > MAX_STATUS:
        return None
    try:
        data = json.loads(raw)
        ownerwait.validate_status(data)
    except (ValueError, status_shape.StatusError, TypeError, AttributeError, KeyError):
        return None
    return data


def stale(written: str | None, now: float) -> bool:
    try:
        t = datetime.strptime(written or "", "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=timezone.utc).timestamp()
    except ValueError:
        return True
    return now - t > STALE


REQUESTS_NONE = {"readable": True, "since": None, "rows": []}
"""`requests` of a status file without it: no request items known."""
DOCS_REPORTS_NONE = {"readable": True, "folder": None, "rows": []}
"""`docs_reports` of a status file without it: no draft known."""
BUDGET_NONE = {"readable": False}
FACTS_NONE = {"readable": False}
"""`budget` of a status file without it: the model budget is not known."""
CHANNELS_NONE = {"rows": [], "bad": 0}
"""`channels` of a status file without it: no channel check is known."""
CLIENTS_NONE = {"written": None, "rows": []}
LEAN_NONE = {"readable": False}
"""`clients` of a status file without it: no check of the Claude clients is known."""
HOST_OFF = {"state": "off", "written": None, "units": [], "drift": [], "access": [], "unchecked": []}
"""`host` of a status file without it: no regular check of the host is known."""


def unread_of(status: dict) -> list[str]:
    """The fields the page must not show as empty or green: what the owner's timer could not read (`unread`) and what
    it left out because the shape was refused (C15: such a field had the default of an empty list that was read). A
    status written before the field `unread` names nothing."""
    from awb import status_shape

    if "unread" not in status:
        return []
    return sorted(set(status["unread"]) | {f for f in status_shape.OPTIONAL_FIELDS if f not in status})


def answer(route: str, status: dict | None, now: float) -> tuple[int, dict]:
    if status is None:
        return 503, {"error": UNAVAILABLE}
    meta = {"written": status["written"], "stale": stale(status["written"], now)}
    if route == "/api/owner/state":
        return 200, {"vault": status["vault"], "keys": status["keys"], "deployed": status["deployed"],
                     "page": status["page"], "dev_asks": status.get("dev_asks", []),
                     "desk_asks": status.get("desk_asks", []),
                     "queue": status.get("queue", {"readable": True, "rows": []}),
                     "running": status.get("running", []), "ended": status.get("ended", []),
                     "career_feed": status.get("career_feed", {"date": None, "records": None, "late": False}),
                     "de_words": status.get("de_words", {"present": False, "words": 0, "built": None}),
                     "browser": status.get("browser", {"set": False}),
                     "wipe_learn": status.get("wipe_learn", {"learned": 0, "waiting": 0, "refused": 0}),
                     "import_failed": status.get("import_failed", []),
                     "import_held": status.get("import_held", []),
                     "import_redone": status.get("import_redone", []),
                     "grants": status.get("grants", {"readable": True, "bucket": [], "egress": []}),
                     "kept": status.get("kept", []), "lab_runs": status.get("lab_runs", []),
                     "winlab_sent": status.get("winlab_sent", {"readable": True, "rows": [], "refused": [],
                                                           "rules": []}),
                     "migration": status.get("migration", {"readable": True, "kit": [], "targets": []}),
                     "host": status.get("host", HOST_OFF),
                     "requests": status.get("requests", REQUESTS_NONE),
                     "docs_reports": status.get("docs_reports", DOCS_REPORTS_NONE),
                     "budget": status.get("budget", BUDGET_NONE),
                     "facts": status.get("facts", FACTS_NONE),
                     "demand": status.get("demand", {"readable": False}),
                     "questions": status.get("questions", {"readable": False}),
                     "check_ignores": status.get("check_ignores", []),
                     "channels": status.get("channels", CHANNELS_NONE),
                     "clients": status.get("clients", CLIENTS_NONE), "unread": unread_of(status),
                     "lean": status.get("lean", LEAN_NONE), **meta}
    if route == "/api/owner/ui-runs":
        return 200, {"runs": [{k: r[k] for k in OWNER_RUN_KEYS} for r in status["ui_runs"]], **meta}
    if route == "/api/ui-runs":
        return 200, {"runs": [{k: r[k] for k in PAGE_RUN_KEYS} for r in status["ui_runs"]], **meta}
    if route == "/api/owner/items":
        return 200, {"items": status.get("decisions", []), **meta}
    imports = status.get("imports", {})
    return 200, {"unread": "intake" in unread_of(status), "customers": [dict(row, imports=imports[row["customer"]]) if row["customer"] in imports else row
                               for row in status["intake"]], **meta}


class Handler(BaseHTTPRequestHandler):
    server_version = "AWB"
    sys_version = ""
    protocol_version = "HTTP/1.0"

    def finish(self) -> None:
        # an answer sent before the body of the request was read: the peer finishes its write before the close
        try:
            super().finish()
        finally:
            gateway.linger(self.connection)

    def reply(self, status: int, data: dict, word: str) -> None:
        raw = json.dumps(data, ensure_ascii=True).encode()
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Cache-Control", "no-store")
        self.send_header("Content-Length", str(len(raw)))
        self.end_headers()
        if self.command != "HEAD":
            self.wfile.write(raw)
        self.server.log(self.headers.get("X-AWB-Level", "-"), self.path.split("?")[0], word,
                        self.headers.get("X-AWB-Request", ""))

    def do_GET(self):
        route = self.path.split("?")[0]
        if route not in ROUTES:
            return self.reply(404, {"error": "Not found."}, "not-found")
        if self.headers.get("X-AWB-Level") != "owner":
            return self.reply(403, {"error": "Not allowed."}, "level")
        status, data = answer(route, read_status(self.server.status), self.server.clock())
        self.reply(status, data, "ok" if status == 200 else "unavailable")

    do_HEAD = do_GET

    def do_POST(self):
        route = self.path.split("?")[0]
        if route != PUBLISH:
            return self.reply(405, {"error": "Method not allowed."}, "method")
        if self.headers.get("X-AWB-Level") != "owner":
            return self.reply(403, {"error": "Not allowed."}, "level")
        try:
            n = int(self.headers.get("Content-Length", "-1"))
            if not 0 < n <= 1024 or self.headers.get("Content-Type", "").split(";")[0] != "application/json":
                raise ValueError
            data = json.loads(self.rfile.read(n))
            if not isinstance(data, dict) or set(data) != {"run_id", "code"} or not isinstance(data["run_id"], str) \
                    or not RUN_ID_RE.match(data["run_id"]) or not isinstance(data["code"], str):
                raise ValueError
        except (ValueError, UnicodeError):
            return self.reply(400, {"error": "Invalid publish request."}, "invalid")
        if not self.server.code_ok(data["code"]):
            return self.reply(403, {"error": CODE_REFUSED}, "owner-code")
        status, answer, word = self.server.publish(data["run_id"])
        self.reply(status, answer, word)

    def log_message(self, fmt, *args):
        pass


class Server(socketserver.ThreadingMixIn, socketserver.UnixStreamServer):
    """The owner-actions server on a listening Unix socket: only the gateway's uid gets an answer."""
    daemon_threads = True

    def __init__(self, sock, peer: int, status: Path, log_dir: Path | None, clock=time.time, secrets: Path = SECRETS,
                 publish_socket: str = PUBLISH_SOCKET):
        socketserver.BaseServer.__init__(self, sock.getsockname(), Handler)
        self.socket, self.peer, self.status, self.log_dir, self.clock = sock, peer, Path(status), log_dir, clock
        self.secrets, self.publish_socket = Path(secrets), publish_socket
        self.used: dict[str, set] = {}
        self.lock = threading.Lock()

    def code_ok(self, code: str) -> bool:
        """A TOTP code of an owner entry in this service's own copy of the secrets, of the current step (or the
        next, for a clock a little ahead) and not used before by this service."""
        from awb.tcp.web.gateway import totp_step

        try:
            entries = json.loads(self.secrets.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return False
        now = self.clock()
        current = int(now // 30)
        if not isinstance(entries, dict):
            return False
        for login, secret in sorted(entries.items()):
            if not isinstance(secret, str):
                continue
            step = totp_step(secret, code, now)
            if step is None or step < current:
                continue
            with self.lock:
                used = {s for s in self.used.get(login, set()) if s >= current - 1}
                if step in used:
                    return False
                self.used[login] = used | {step}
            return True
        return False

    def publish(self, run_id: str) -> tuple[int, dict, str]:
        """Hand the run id alone to the root unit and turn its one-line answer into an answer of this route."""
        s = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        s.settimeout(120)
        try:
            s.connect(self.publish_socket)
            s.sendall(run_id.encode("ascii") + b"\n")
            raw = b""
            while b"\n" not in raw and len(raw) < 1024:
                chunk = s.recv(1024)
                if not chunk:
                    break
                raw += chunk
        except OSError:
            return 503, {"error": PUBLISH_DOWN}, "unavailable"
        finally:
            s.close()
        line = raw.split(b"\n", 1)[0].decode("utf-8", "replace").strip()
        word, _, rest = line.partition(" ")
        if word == "published" and re.fullmatch(r"[A-Za-z0-9._-]{1,120}", rest):
            return 200, {"published": True, "backup": None if rest == "none" else rest}, "published"
        if word == "refused" and rest:
            return 409, {"error": "Publish refused: %s." % rest.rstrip(".")[:200]}, "refused"
        return 503, {"error": PUBLISH_DOWN}, "unavailable"

    def verify_request(self, request, client_address):
        try:
            uid = struct.unpack("3i", request.getsockopt(socket.SOL_SOCKET, socket.SO_PEERCRED,
                                                         struct.calcsize("3i")))[1]
        except OSError:
            uid = -1
        if uid != self.peer:
            self.log("-", "-", "peer", "")
            gateway.refuse(request)
            return False
        return True

    def log(self, level: str, route: str, word: str, request_id: str) -> None:
        if self.log_dir is None:
            return
        t = time.gmtime(self.clock())
        line = "\t".join((time.strftime("%Y-%m-%dT%H:%M:%SZ", t), level if level in ("owner", "reader") else "-",
                          route if route in ROUTES or route in ("-", PUBLISH) else "other", word,
                          request_id if REQUEST_ID_RE.match(request_id or "") else "-")) + "\n"
        try:
            self.log_dir.mkdir(parents=True, exist_ok=True)
            fd = os.open(self.log_dir / ("owner-%s.tsv" % time.strftime("%Y-%m", t)),
                         os.O_WRONLY | os.O_APPEND | os.O_CREAT, 0o600)
            with os.fdopen(fd, "a", encoding="ascii") as fh:
                fh.write(line)
        except OSError:
            pass


def listener(path: str):
    """The socket systemd handed over, else one bound at `path` (a run without socket activation)."""
    if os.environ.get("LISTEN_PID") == str(os.getpid()) and os.environ.get("LISTEN_FDS") == "1":
        return socket.socket(fileno=3)
    if os.path.exists(path):
        os.unlink(path)
    sock = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
    old = os.umask(0o117)
    try:
        sock.bind(path)
    finally:
        os.umask(old)
    sock.listen(16)
    return sock


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="owner_actions")
    ap.add_argument("--peer", required=True, help="the user whose processes may connect (the gateway's)")
    ap.add_argument("--socket", default=SOCKET)
    ap.add_argument("--status", default=str(STATUS))
    ap.add_argument("--log", default=str(LOG_DIR))
    a = ap.parse_args(argv)
    try:
        peer = pwd.getpwnam(a.peer).pw_uid
    except KeyError:
        print("owner-actions: the user %s does not exist" % a.peer, flush=True)
        return 2
    server = Server(listener(a.socket), peer, Path(a.status), Path(a.log))
    print("owner-actions ready", flush=True)
    server.serve_forever()
    return 0


if __name__ == "__main__":
    sys.exit(main())
