"""The lab run client of a project session (task LR): scripts call the lab tenants through the key service.

    awb lab run start --tenant T [--note TEXT]    open a run of this folder's project (only on his word)
    awb lab run keep ITEM --reason TEXT [--tenant T]   keep one recorded create (its number or id) past the end
    awb lab run keep ITEM --reason TEXT --run RUN --tenant T   keep a failed or left delete of an ended run
    awb lab run end [--tenant T]                  delete what the run made, newest first; report and close it
    awb lab run status                            the open runs of this project and their leftovers
    awb lab run end --keep NAME[,NAME...]         end the run and leave the named OBS buckets (the kept list)
    awb lab run answer PATH [--tenant T]          the open run backs this answer (deliverables/ or reviews/)
    awb lab run end --owner-word TEXT             end a run that backs an answer, after he checked the answer
    awb lab run start --tenant T --listed NAME --owner-word TEXT   the run may list, empty and delete NAME, an old
                                                  resource RESOURCES.md lists without the project code (j5sy-1)
    awb lab run terraform init|plan|apply|destroy|output|record DIR  Terraform with a credential of the run (awb/labterraform.py)
    awb lab run terraform state-rm DIR ADDRESS  terraform state rm of a resource the run recorded; the end deletes it
    awb lab kept drop NAME                        delete a kept bucket later, with the delete and proof of an end
    awb lab winpass SERVER --key FILE [--tenant T]  the Administrator password of a Windows server of a run into
                                                  the owner's password store (never printed; the entry is the answer)

A run that backs a customer answer stays (the owner's rule of 2026-12-02): `awb lab run answer PATH` links it to
the answer, and a file under deliverables/ or reviews/ that cites the run id links it too. Its end is refused until
the owner has checked the answer and his words come with `--owner-word`; the keyed run budget of the key service and
a run older than labruns.ANSWER_HOLD_DAYS days are not held.

A change to a stand the project holds (task LK) stays: `call(..., keep="why")` keeps the create it makes (a rule of
a listed security group), `awb lab run keep` keeps one already recorded. The key service allows it on a lab tenant
only, for a project whose RESOURCES.md lists a live row on that tenant or a live parent the create names; the end
skips it and reports it as kept, `awb owner status` shows it, and this client writes its row in RESOURCES.md as live
(KEEP_NOTE). A PUT, PATCH or tag action on an existing resource records nothing, so the end never undoes it. A delete
of a resource listed live in RESOURCES.md needs `call(..., delete_listed=True)`; when it answers 2xx or 404 the key
service records it as removed in the run and this client sets its row in RESOURCES.md to deleted (mark_deleted).
The end names an RDS instance its delete left in the RDS recycle bin "in the RDS recycle bin until DATE" (B-119)
and sets a row with its id to deleted with the note "in recycle bin until DATE".

A script of the project imports this module with the installed Workbench's python:

    /opt/tcp-awb/venv/bin/python3 evidence/<folder>/poc.py      # the script runs `from awb import labclient`

    status, headers, body = labclient.call("POST", "iam", "/v3/users", body={"user": {...}})

`call(method, service, path, body=None, params=None, region=None)` goes through the key service socket and the
open run of the tenant (the one open run of the project, or `tenant=`), so a script needs no login, no password and
no urllib of its own. The key service signs with the tenant's admin login, records every create and answers in full;
a token, a temporary AK/SK and a security token in the answer come shortened to 8 characters, "..." and the length,
and a password or a login never comes. A shortened token of an earlier answer of the run works as the header
`X-Auth-Token` (and a shortened temporary access key as `credential=`): the service puts the whole value in.
`{project_id}` and `{domain_id}` in a path are filled in by the service. Every call is appended to
notes/lab-runs/<run>.log of the project, request and answer, shortened the same way (awb/labsecrets.py); a boot
script (user_data) is written there only as a placeholder with its length (BOOT_SCRIPT_KEYS). A log over 2 MiB
moves to notes/lab-runs/full/ (the project's .gitignore keeps it out of git) and git keeps
notes/lab-runs/<run>.summary.md with its counts and its SHA-256 (awb/lablog.py, Q-0021).

A large file goes to or from OBS as a job of the key service (task LO, awb/tcp/labobs.py), not through `call`:

    awb lab obs put FILE obs://BUCKET/KEY [--tenant T]    labclient.obs_put(file, url) -> {"job": ..., ...}
    awb lab obs get obs://BUCKET/KEY FILE [--tenant T]    labclient.obs_get(url, file)
    awb lab obs status [JOB]                              labclient.obs_status(job=None) -> [job, ...]
    awb lab obs abort JOB                                 labclient.obs_abort(job); obs_wait(job) waits for its end
    awb lab obs link BUCKET KEY [--minutes N]             labclient.obs_link(bucket, key) -> {"url": ..., ...}

The file goes to the service as an open descriptor (SCM_RIGHTS) with one of the run log, never as a path; a get
writes only inside the project folder or the session scratch folder (SCRATCH). The same put or get once more resumes
an interrupted job.

A reader without a key (an ECS of the run, a public ACL is refused) gets a link: `obs_link` asks the key service to
sign a GET of one object of a bucket the open run made, for --minutes (default 60, at most 720). The URL comes back
once and is printed once; the run log gets the bucket, the key's hash, the minutes and the expiry, never the URL.
"""
from __future__ import annotations

import argparse
import fcntl
import functools
import secrets
import stat
import time
from contextlib import contextmanager
import json
import math
import os
import re
import socket
import sys
from datetime import datetime, timezone
from pathlib import Path

from awb import refusal_lines as _refusal_lines
from awb import labnames, safefile, tenantname
from awb import jsonlimit

EXIT_OK, EXIT_REFUSED, EXIT_LEFT = 0, 2, 4
LOG_FOLDER = Path("notes") / "lab-runs"
SOCKET_ENV = "AWB_KEYS_SOCKET"
DEFAULT_SOCKET = "/run/awb-keys/cloud.sock"
TIMEOUT = 200.0
"""Seconds of one request: the key service's end of a run takes at most about 150 seconds of deletes."""
MAX_ANSWER = 8 * 1024 * 1024 + 4096
KEEP_NOTE = "kept from lab run %s on %s: %s"
"""The note of the RESOURCES.md row of a kept create: run, tenant, reason."""
SCRATCH = "/tmp/claude-%d"
"""The session scratch folder of a uid, where a lab obs get may write beside the project folder."""
OBS_ENDED = ("done", "failed", "interrupted", "aborted")


class LabClientError(Exception):
    """A lab call that could not be made: the one line of the key service or of this client."""


def _tenant_name(alias):
    """The alias of --tenant as the work rules write it: test-10491 is the old name of tcp-10491 (one warning line
    in its window, refused after it). The name given is kept: the key service maps it to the tenant it holds, and
    the run log of a project keeps the name the run started under."""
    try:
        tenantname.canonical(alias)
        return alias
    except tenantname.OldNameRefused as err:
        raise LabClientError(str(err)) from None


def _root(start: Path | None = None) -> Path:
    from awb import config

    root = config.scope_root(Path(os.path.abspath(start or Path.cwd())))
    if root is None:
        raise LabClientError("a lab run runs from the folder of a project (its SCOPE.md)")
    return root


MAX_FILE = 1024 * 1024


def _identifier(value, kind: str) -> str:
    from awb import codes

    patterns = {"run": r"run-[0-9]{8}-[0-9]{6}-[a-z0-9]{4}|kit-[a-z][a-z0-9-]{0,63}",
                "tenant": r"[a-z][a-z0-9-]{0,63}", "project": codes.TCP_PROJECT_WIDE}
    if not isinstance(value, str) or not re.fullmatch(patterns[kind], value):
        raise LabClientError("invalid %s identifier: %s" % (kind, {
            "run": "a run reads run-YYYYMMDD-HHMMSS-xxxx, as awb lab run status prints it",
            "tenant": "a tenant alias reads like tcp-10491, lowercase letters, digits and dashes",
            "project": "a project code reads like tcp-ab2c"}[kind]))
    return value


def _safe_text(text: str) -> str:
    """Prepare complete output for printing: a control or bidi character or a text that is no UTF-8 is withheld and
    the key service secrets are shortened (labsecrets.shorten). No name check runs (B-089: inside, the check is at
    the entry and at the exit)."""
    from awb import labsecrets

    try:
        text.encode("utf-8")
        if any(ord(c) < 32 and c not in "\n\t" or 0x7f <= ord(c) < 0xa0 or
               c in "\u202a\u202b\u202c\u202d\u202e\u2066\u2067\u2068\u2069" for c in text):
            return "[withheld]"
        text, _ = labsecrets.shorten(text)
        return text
    except Exception:
        return "[withheld]"


def _print(text: str, **kwargs) -> None:
    print(_safe_text(text), **kwargs)


def _service_error(answer: dict) -> str:
    # Keep the established diagnosis without relaying arbitrary service prose.
    error = answer.get("error")
    if isinstance(error, str) and re.fullmatch(r"refused: (?:test-|tcp-)[0-9]+ is no lab tenant.*", error):
        return "refused: no lab tenant"
    if isinstance(error, str) and error in BARE_REASONS:
        return BARE_REASONS[error]
    # The key service's own refusals ("refused: ...", one short line) carry the reason the session needs; they are
    # relayed only when the screen leaves them unchanged. Anything else stays generic.
    if isinstance(error, str) and re.fullmatch(r"refused: [^\r\n]{1,300}", error) and _safe_text(error) == error:
        return error
    # A refusal of a lab call in its relay form ("refusal": prefixed, one line of at most 300 characters), for the
    # refusals whose own line lacks the prefix (tcp-bytg 2026-11-30-4, a keyed create with extendparam).
    line = answer.get("refusal")
    if isinstance(line, str) and re.fullmatch(r"refused: [^\r\n]{1,300}", line) and _safe_text(line) == line:
        return line
    # The screen changed the line: it names a pass entry (awb/tenant/ALIAS/helper/ak reads as a secret to the screen
    # once the alias is long enough) or a value that is one. The session gets the line as the screen leaves it, the
    # form every printed answer has, in place of no reason at all (the sweep of 2026-12-02, class A).
    for own in (error, line):
        if isinstance(own, str) and re.fullmatch(r"refused: [^\r\n]{1,300}", own):
            screened = _safe_text(own)
            if screened != "[withheld]" and re.fullmatch(r"refused: [^\r\n]{1,400}", screened):
                return screened
    # A call the service answered with an error (a 401 of a lab call): its HTTP status and error code (HTTP 401
    # TMS.0003) are relayed, the rest of the line stays withheld (tcp-ui5o, 2026-11-20).
    m = re.match(r"HTTP [1-5][0-9]{2}(?: [A-Z][A-Za-z]{1,11}\.[0-9]{1,8})?(?=[;:,) ]|\Z)", error) \
        if isinstance(error, str) else None
    if m:
        return m.group(0)
    return GENERIC_LINE


BARE_REASONS = _refusal_lines.BARE_REASONS
"""The one-word answers of the call socket of the key service with the line a session reads in their place: why and
what to do. The service answers the word alone (its clients compare it); this client and `awb cloud call` print the
line."""
GENERIC_LINE = "the key service refused the request"
"""What is left when a refusal carries no line this client may relay. A key service since the sweep of 2026-12-02
sends a reason with every refusal (awb/tcp/keys.py `reason`), so this line means an older service or a line the
screen changed; tests/test_refusal_reasons.py holds that no refusal path of the service ends here."""
RETRY_CODES = {("POST", "elb", "loadbalancers", "ELB.8950"): (20.0, 4)}
"""(method, service, last path segment, error code of a 4xx answer): (seconds between tries, tries after the
first). ELB.8950 "Resources cannot be allocated to the load balancer" answers the create of a dedicated load
balancer in a subnet that went ACTIVE seconds ago; the same create passes about a minute later (ask
2026-11-27-tcp-s2z5-1). A refused create made nothing, so it is sent again."""


def _retry_of(method: str, service: str, path: str, status, data):
    code = data.get("error_code") if isinstance(data, dict) else None
    last = path.rstrip("/").rsplit("/", 1)[-1]
    if isinstance(status, int) and 400 <= status < 500 and isinstance(code, str):
        return RETRY_CODES.get((method.upper(), service, last, code))
    return None


def _display_error(value) -> str:
    """Service diagnostics may contain rejected credentials even without a field label."""
    if isinstance(value, str) and re.fullmatch(
            r"HTTP [1-5][0-9]{2}(?: [A-Z][A-Za-z]{1,11}\.[0-9]{1,8}| [A-Z][a-z]+(?:[A-Z][a-z]+){1,5})?|not recorded|"
            r"not recorded: an item made during the run carries no project tag or name|"
            r"not recorded: more items of the run than not recorded creates|"
            r"not recorded: the cluster of the object is not known|"
            r"still there after delete: [A-Za-z0-9_.:-]{1,128}|"
            r"the platform keeps an IAM project after delete: [A-Za-z0-9_.:-]{1,128} is left behind", value):
        return value
    return "operation failed"


JOB_LINES = re.compile(r"(?:the key service restarted during the job|the transfer was interrupted \([A-Za-z]{1,40}\))"
                       r": (?:put|get|fetch) the same file again to resume|the transfer stopped \([A-Za-z]{1,40}\)")
"""The lines the key service itself writes into a lab obs job that ended early (awb/tcp/labobs.py: RESUME_LINE and
the two forms of a broken transfer), by their exact form: they say why and how to go on. Any other stored text stays
behind "operation failed", because a stored error may carry a bare value (tests/test_lr_lab_runs.py)."""


def _job_error(value) -> str:
    """The error of a lab obs job as the session sees it: one of JOB_LINES as it is, else the strict form of a
    stored error."""
    if isinstance(value, str) and JOB_LINES.fullmatch(value):
        return value
    return _display_error(value)


def _json_object(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError
        result[key] = value
    return result


def _invalid_constant(value):
    raise ValueError


def _json_float(value):
    number = float(value)
    if not math.isfinite(number):
        raise ValueError
    return number


@contextmanager
def _directory(path: Path, create: bool = False):
    """Pin every ancestor; never follow a directory link between checking and opening."""
    path = Path(os.path.abspath(path))
    fd = os.open(path.anchor, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW | os.O_CLOEXEC)
    try:
        for part in path.parts[1:]:
            if create:
                try:
                    os.mkdir(part, 0o700, dir_fd=fd)
                except FileExistsError:
                    pass
            child = os.open(part, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW | os.O_CLOEXEC, dir_fd=fd)
            os.close(fd)
            fd = child
        yield fd
    finally:
        os.close(fd)


def _file(parent: int, name: str, flags: int) -> int:
    return safefile.open_regular(name, dir_fd=parent, flags=flags, cloexec=True, single_link=True,
                                 refuse=lambda: LabClientError("refused: expected a regular file with one link"))


def _read(parent: int, name: str, limit: int = MAX_FILE) -> str:
    fd = _file(parent, name, os.O_RDONLY)
    with os.fdopen(fd, "rb") as fh:
        raw = fh.read(limit + 1)
    if len(raw) > limit:
        raise LabClientError("refused: a file the lab client reads in the project folder is over %d bytes: a run "
                                 "marker or key token of that size is not one, remove it" % limit)
    return raw.decode("utf-8")


SHARED_MODES = {"RESOURCES.md": safefile.SHARED}
"""The mode of a project file this client creates that others read: the lab daemon reads RESOURCES.md."""


def _write(parent: int, name: str, text: str) -> None:
    """Replace only a regular destination, using a private, unique temporary file. The new file keeps the mode of
    the one it replaces (a new RESOURCES.md gets 664): the lab daemon reads RESOURCES.md through the group, and a
    replace with the private mode of the temporary file left it unreadable, so the next keep was refused (tcp-6edq,
    2026-11-18)."""
    mode = SHARED_MODES.get(name, 0o600)
    try:
        fd = _file(parent, name, os.O_RDONLY)
    except FileNotFoundError:
        pass
    else:
        try:
            mode = stat.S_IMODE(os.fstat(fd).st_mode) & 0o777
        finally:
            os.close(fd)
    safefile.write_atomic(name, text, dir_fd=parent, mode=mode, create_mode=0o600, chmod=True,
                          temp=lambda _name: ".lab-" + secrets.token_hex(16))


def _boundary(fn):
    @functools.wraps(fn)
    def wrapped(*args, **kwargs):
        try:
            return fn(*args, **kwargs)
        except (OSError, ValueError, TypeError, KeyError, IndexError, AttributeError, RecursionError, OverflowError):
            raise LabClientError("lab client could not read or write valid data (a file of notes/lab-runs, the "
                                 "key token of the folder or an argument of the call has an unexpected form): "
                                 "check the arguments, then tell development (awb dev ask)") from None
    return wrapped


def _locked(fn):
    @functools.wraps(fn)
    def wrapped(root, *args, **kwargs):
        if root is None:
            return fn(root, *args, **kwargs)
        with _directory(root) as fd:
            fcntl.flock(fd, fcntl.LOCK_EX)
            return fn(root, *args, **kwargs)
    return wrapped


@_boundary
def _code(root: Path) -> str:
    with _directory(root) as fd:
        try:
            text = _read(fd, "SCOPE.md")
        except FileNotFoundError:
            text = ""
    m = re.search(r"^- code: *(\S+) *$", text, re.MULTILINE)
    return _identifier(m.group(1) if m else root.name, "project")


def _names_code(root: Path) -> str:
    """The project code of a row of the list of resource names; "-" without one: the list never fails the end of a run."""
    try:
        return _code(root)
    except LabClientError:
        return "-"


@_boundary
def _scope_tenant(root: Path) -> str | None:
    """The tenant: line of SCOPE.md, None without one (the core never imports awb.tcp)."""
    with _directory(root) as fd:
        try:
            text = _read(fd, "SCOPE.md")
        except FileNotFoundError:
            text = ""
    m = re.search(r"^- tenant: *(\S+) *$", text, re.MULTILINE)
    return m.group(1) if m else None


def _folder(root: Path) -> Path:
    folder = root / LOG_FOLDER
    with _directory(folder, create=True):
        pass
    return folder


def _marker(root: Path, tenant: str) -> Path:
    return root / LOG_FOLDER / ("%s.open" % _identifier(tenant, "tenant"))


@_boundary
def _open_runs(root: Path) -> dict[str, str]:
    out = {}
    try:
        with _directory(root / LOG_FOLDER) as fd:
            for name in sorted(os.listdir(fd)):
                if name.endswith(".open"):
                    tenant = _identifier(name[:-5], "tenant")
                    run = _read(fd, name, 128)
                    # Only the single newline written by start is framing, not arbitrary whitespace.
                    out[tenant] = _identifier(run.removesuffix("\n"), "run")
    except FileNotFoundError:
        # A missing directory is normal; a disappearing marker is not a usable run.
        return {}
    return out


def _run_of(runs: dict[str, str], tenant: str) -> str | None:
    """The open run of `tenant` among the markers: under its own name or under its other name (tcp-10491 and
    test-10491 are one tenant, C-05)."""
    return runs.get(tenant) or runs.get(tenantname.twin(tenant) or "")


def _pick(root: Path, tenant: str | None, run: str | None) -> tuple[str, str]:
    if tenant is not None:
        _identifier(tenant, "tenant")
    if run is not None:
        _identifier(run, "run")
    runs = _open_runs(root)
    if tenant is None:
        if len({tenantname.stored(t) for t in runs}) != 1 or len(set(runs.values())) != 1:
            raise LabClientError("name the tenant: %s" % ("no lab run is open here (awb lab run start --tenant T, "
                                                         "only on his word)" if not runs else
                                                         "multiple runs are open: give --tenant (or tenant=) "
                                                         "with one of them, awb lab run status lists them"))
        tenant = tenantname.stored(next(iter(runs)))
    if run is None:
        run = _run_of(runs, tenant)
        if not run:
            # ask 2026-11-30-tcp-bytg-1: the line names the tenant, the start and the way without a run
            raise LabClientError("no lab run is open here on the requested tenant: awb lab run start --tenant T opens "
                                 "one, only on his word (a granted customer tenant in write mode too); the kit "
                                 "bucket of a customer tenant takes a file without a run: awb lab obs put --kit")
    return tenant, run


def _stamp() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


@_boundary
def log(root: Path, run: str, lines: list[str]) -> None:
    """Append one screened block through a pinned directory and a checked descriptor. A log over lablog.LIMIT
    moves to notes/lab-runs/full/ (git-ignored) and git keeps notes/lab-runs/<run>.summary.md (Q-0021)."""
    from awb import lablog

    _identifier(run, "run")
    text = _safe_text("\n".join(lines) + "\n")
    text = (text if text.endswith("\n") else text + "\n") + "\n"
    lablog.append(root, root / LOG_FOLDER / (run + ".log"), text)


def _log_place(logs: int, run: str) -> int:
    """A descriptor that appends to the run log where it is now: its full log once it left git (Q-0021,
    lablog.open_live)."""
    from awb import lablog

    try:
        return lablog.open_live(logs, run + ".log")
    except lablog.LabLogError:
        raise LabClientError("refused: the run log in notes/lab-runs is no regular file with one link (a link or a "
                             "folder stands in its place): remove it and send the call again") from None


BOOT_SCRIPT_KEYS = frozenset({"userdata", "alphaccepreinstall", "alphaccepostinstall", "preinstall", "postinstall",
                              "userscript", "customdata", "cloudinit", "bootscript", "startupscript"})
"""The keys of a boot script, compared without case, separators and a prefix up to the last colon
(`OS-EXT-SRV-ATTR:user_data`, `user_data`, `alpha.cce/preInstall`). `GET .../cloudservers/detail` answers the
user_data of every server of the tenant, also of other projects (container cluster nodes), so the run log keeps
only a placeholder with its length (tcp-s5i3, 2026-11-19). The script still gets the whole answer."""
BOOT_SCRIPT_NOTE = "[boot script withheld, %d characters]"


def _boot_key(key) -> bool:
    return isinstance(key, str) and re.sub(r"[^a-z0-9]", "", key.rsplit(":", 1)[-1].lower()) in BOOT_SCRIPT_KEYS


def _withhold(value, depth: int = 0):
    """`value` with every boot script (BOOT_SCRIPT_KEYS) replaced by BOOT_SCRIPT_NOTE, base64 or not."""
    if depth > 64:
        return value
    if isinstance(value, dict):
        return {k: (BOOT_SCRIPT_NOTE % len(v if isinstance(v, str) else json.dumps(v))
                    if _boot_key(k) and v not in (None, "") else _withhold(v, depth + 1)) for k, v in value.items()}
    if isinstance(value, list):
        return [_withhold(v, depth + 1) for v in value]
    return value


def _pretty(value) -> str:
    if isinstance(value, str):
        return value
    return json.dumps(_withhold(value), indent=1, ensure_ascii=False, sort_keys=True)


def _token(root: Path | None) -> str | None:
    """K4: the key token of the project folder; the work user writes one into a folder that has none yet, as every
    client of the key service does (awb/tcp/keys.py own_token)."""
    from awb import config, projects

    if root is None:
        return None
    try:
        token = projects.read_key_token(root)
        if token is None and config.is_work_user() and not os.path.lexists(root / projects.BIND_FILE):
            token = projects.write_key_token(root)
        return token
    except (OSError, ValueError):
        return None


class NotSent(LabClientError):
    """The request did not reach the key service (no socket, a refused user, a connection ended before the service
    read it): nothing was started by it."""


BUSY_WAITS = (0.2, 0.5, 1.0)
"""Seconds before each new try of a request the key service answered with `busy`: it had every connection in use
and read nothing of the request, so sending it again is safe."""


@_boundary
def _request(obj: dict, root: Path | None = None, fds: tuple[int, ...] = ()) -> dict:
    """One request on the call socket of the key service, one JSON line each way; `fds` go with the line as
    SCM_RIGHTS (a lab obs put or get). A `busy` answer is tried again after each wait of BUSY_WAITS, then given
    back as it is. This module speaks the socket itself: it is core code and imports nothing of the platform
    package."""
    for wait in BUSY_WAITS:
        answer = _request_once(obj, root, fds)
        if answer.get("ok") or answer.get("busy") is not True:
            return answer
        time.sleep(wait)
    return _request_once(obj, root, fds)


def _request_once(obj: dict, root: Path | None = None, fds: tuple[int, ...] = ()) -> dict:
    token = _token(root)
    if token is not None:
        obj = dict(obj, token=token)
    s = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
    try:
        deadline = time.monotonic() + TIMEOUT
        s.settimeout(TIMEOUT)
        s.connect(os.environ.get(SOCKET_ENV) or DEFAULT_SOCKET)
        line = json.dumps(obj, allow_nan=False).encode("utf-8") + b"\n"
        broken = None
        try:
            if fds:
                sent = socket.send_fds(s, [line], list(fds))
                s.sendall(line[sent:])
            else:
                s.sendall(line)
        except (BrokenPipeError, ConnectionResetError) as err:
            broken = err    # the service ended the connection before it read the request: its answer may wait
        buf = bytearray()
        while b"\n" not in buf:
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                raise LabClientError("the key service answer timed out after %d seconds: the call may still have reached the "
                                     "cloud, read its state before sending it again" % TIMEOUT)
            s.settimeout(remaining)
            try:
                chunk = s.recv(1 << 16)
            except ConnectionResetError:
                if broken is None:
                    raise
                chunk = b""
            if not chunk:
                break
            buf += chunk
            if len(buf) > MAX_ANSWER:
                raise LabClientError("the answer of the key service is too large (over %d MiB): narrow the call with a "
                                     "limit or a filter in its query" % (MAX_ANSWER >> 20))
        if b"\n" not in buf:
            if broken is not None:
                raise NotSent("no answer from the key service (%s): send the call again in a few seconds; if it "
                              "stays, the owner checks awb keys status" % type(broken).__name__)
            raise ValueError
        answer = jsonlimit.loads(bytes(buf).partition(b"\n")[0], object_pairs_hook=_json_object,
                            parse_constant=_invalid_constant, parse_float=_json_float)
        if not isinstance(answer, dict) or type(answer.get("ok")) is not bool:
            raise ValueError
        return answer
    except (FileNotFoundError, ConnectionRefusedError):
        raise NotSent("the key service is not running: the owner starts it and runs awb keys unlock") from None
    except PermissionError:
        raise NotSent("the key service refused this user: a lab call runs as the work user inside a project "
                      "folder") from None
    except (ValueError, TypeError, RecursionError):
        raise LabClientError("the key service gave no readable answer (it may have restarted during the call): read "
                             "the state of what the call touched, then send it again") from None
    except OSError as err:
        raise LabClientError("no answer from the key service (%s): send the call again in a few seconds; if it stays, "
                             "the owner checks awb keys status" % type(err).__name__) from None
    finally:
        s.close()


@_boundary
def call(method: str, service: str, path: str, body=None, params=None, region=None, *, tenant: str | None = None,
         run: str | None = None, headers: dict | None = None, scope: str | None = None, credential: str | None = None,
         keep: str | None = None, delete_listed: bool = False, start: Path | None = None,
         owner_word: str | None = None, egress_minutes: int | None = None, quiet: bool = False):
    """(status, headers, body) of one call to the lab tenant of the open run. `body` is JSON (a dict or a list) or
    a text (an OBS body); `params` the query; `scope` a project name or id for a token of that project; `keep` a
    reason that keeps what the call creates past the end of the run (its row goes into RESOURCES.md);
    `delete_listed` allows the delete of a resource listed live in RESOURCES.md; `quiet` keeps the answer body out
    of the run log (its size only: a report of a migration helper that may name the customer's domain). A refusal
    of the key service raises LabClientError with its one line."""
    root = _root(start)
    tenant, run = _pick(root, tenant, run)
    query = {str(k): (v if isinstance(v, (str, list)) else str(v)) for k, v in (params or {}).items()}
    req = {"op": "lab_call", "tenant": tenant, "run": run, "project": _code(root), "method": method.upper(),
           "service": service, "path": path, "query": query, "body": body, "region": region,
           "headers": dict(headers or {})}
    if scope is not None:
        req["scope"] = scope
    if credential is not None:
        req["credential"] = credential
    if keep is not None:
        req["keep"] = keep
    if delete_listed:
        req["delete_listed"] = True
    if owner_word is not None:
        # D2: an egress rule of the migration helper beyond the platform addresses, the owner's decision per case
        req["owner_word"] = owner_word
    if egress_minutes is not None:
        req["egress_minutes"] = egress_minutes
    answer = _request(req, root)
    tries = 0
    while answer.get("ok"):
        again = _retry_of(method, service, path, answer.get("status"), answer.get("data"))
        if again is None or tries >= again[1]:
            break
        tries += 1
        log(root, run, ["## %s %s %s %s" % (_stamp(), method.upper(), service, path),
                        "answer: %s %s; the platform needs a moment after a new subnet, try %d of %d in %d s" % (
                            answer.get("status"), answer["data"]["error_code"], tries, again[1], again[0])])
        time.sleep(again[0])
        answer = _request(req, root)
    head = ["## %s %s %s %s" % (_stamp(), method.upper(), service, path)]
    head += ["region: %s" % region] if region else []
    head += ["query: %s" % json.dumps(query, ensure_ascii=False)] if query else []
    head += ["request headers: %s" % json.dumps(headers, ensure_ascii=False)] if headers else []
    head += ["request body:", _pretty(body)] if body is not None else []
    head += ["keep: %s" % keep] if keep is not None else []
    head += ["delete_listed: yes"] if delete_listed else []
    head += ["owner's word: \"%s\"%s" % (_safe_text(owner_word), ", %s min" % egress_minutes if egress_minutes
                                          else "")] if owner_word is not None else []
    if not answer.get("ok"):
        log(root, run, head + ["refused: %s" % _service_error(answer)])
        raise LabClientError(_service_error(answer))
    data = answer.get("data")
    out = data if data is not None else (answer.get("text") or "")
    lines = head + ["answer: %s%s" % (answer.get("status"), " (path %s)" % answer["path"]
                                      if answer.get("path") not in (None, path) else ""),
                    "answer headers: %s" % json.dumps(answer.get("headers") or {}, ensure_ascii=False, sort_keys=True)]
    if out not in ("", None):
        lines += ["answer body: [withheld, %d characters]" % len(json.dumps(out) if not isinstance(out, str) else out)
                  ] if quiet else ["answer body:", _pretty(out)]
    if answer.get("created"):
        lines += ["recorded: %s" % ", ".join(answer["created"])]
    if answer.get("tagged"):
        lines += ["project tag: %s" % answer["tagged"]]
    if isinstance(answer.get("egress"), dict):
        lines += ["egress window open until %s (the key service deletes the rule then)" % answer["egress"].get("until")]
    for k in answer.get("kept") or []:
        lines += ["kept: %s %s (%s), row %s in RESOURCES.md" % (k["label"], k["id"], k["reason"],
                                                                  keep_row(root, run, tenant, k))]
    proof = answer.get("listed_old_gone")
    if isinstance(proof, dict):
        lines += ["listed old %s: %s (the read after the delete answered %s)" % (
            _safe_text(str(proof.get("name"))), "gone" if proof.get("gone") else "still there", proof.get("read"))]
    gone = [g for g in answer.get("listed_removed") or [] if isinstance(g, dict)]
    if gone:
        marked = mark_deleted(root, run, gone)
        lines += ["removed listed: %s, %s" % (", ".join(_safe_text(str(g.get("handle") or "-")) for g in gone),
                                              "row %s in RESOURCES.md set to deleted" % ", ".join(marked)
                                              if marked else "no row in RESOURCES.md matched")]
    log(root, run, lines)
    labnames.note_call(tenant, _code(root), method, service, path, body, None if quiet else out)
    return answer.get("status"), answer.get("headers") or {}, out


DELETED_NOTE = "deleted in lab run %s"
RECYCLE_NOTE = "in recycle bin until %s"
"""The note of a row whose RDS instance the end of a run left in the RDS recycle bin (B-119), with the day."""


@_boundary
@_locked
def mark_deleted(root: Path, run: str, gone: list[dict]) -> list[str]:
    """Set the state of the RESOURCES.md rows of the listed resources a delete of the run removed (the key service
    names their handle and id) to deleted; the handles of the rows it changed. A row is found by its handle or its
    id, compared without case; other rows and lines stay as they are. A resource with `until` (an RDS instance in
    the recycle bin, B-119) gets RECYCLE_NOTE in its note as well."""
    return _mark_deleted(root, run, gone)


def _mark_deleted(root: Path, run: str, gone: list[dict]) -> list[str]:
    _identifier(run, "run")
    until = {}
    for g in gone:
        day = str(g.get("until") or "")
        if re.fullmatch(r"[A-Za-z0-9 -]{1,20}", day):
            for key in ("handle", "id"):
                v = str(g.get(key) or "").strip().lower()
                if v:
                    until[v] = day
    want = set()
    for g in gone:
        for key in ("handle", "id"):
            v = str(g.get(key) or "").strip().lower()
            if re.fullmatch(r"[a-z0-9_.:-]{1,80}", v):
                want.add(v)
    if not want:
        return []
    with _directory(root) as fd:
        try:
            text = _read(fd, "RESOURCES.md")
        except FileNotFoundError:
            return []
        head = None
        out, marked = [], []
        for line in text.splitlines(keepends=True):
            body = line.rstrip("\r\n")
            if not body.strip().startswith("|"):
                out.append(line)
                continue
            cells = body.strip().strip("|").split("|")
            plain = [c.strip().strip("`").strip().lower() for c in cells]
            if head is None:
                head = plain
                out.append(line)
                continue
            if "state" not in head or len(cells) != len(head) or all(set(c) <= set("-: ") for c in plain):
                out.append(line)
                continue
            st = head.index("state")
            keys_ = {plain[head.index(k)] for k in ("handle", "id") if k in head}
            if plain[st] in ("deleted", "not created") or not keys_ & want:
                out.append(line)
                continue
            cells[st] = " deleted "
            if "note" in head:
                n = head.index("note")
                note = cells[n].strip()
                day = next((until[k] for k in sorted(keys_) if k in until), None)
                cells[n] = " %s " % ("; ".join(x for x in (note if note not in ("", "-") else "",
                                                          DELETED_NOTE % run,
                                                          RECYCLE_NOTE % day if day else "") if x))
            out.append("|" + "|".join(cells) + "|" + line[len(body):])
            marked.append(plain[head.index("handle")] if "handle" in head else plain[0])
        if marked:
            _write(fd, "RESOURCES.md", "".join(out))
    return marked


@_boundary
@_locked
def keep_row(root: Path, run: str, tenant: str, k: dict) -> str:
    """Add one kept resource without losing another writer's row or forging Markdown cells."""
    _identifier(run, "run")
    _identifier(tenant, "tenant")
    return _add_row(root, k.get("id"), k.get("label"), k.get("region"), "live",
                    KEEP_NOTE % (run, tenant, k.get("reason") or "-"), same_id=True)


NOT_CREATED_NOTE = "%s on %s, %s: %s"
"""The note of a RESOURCES.md row of a refused create: refused or HTTP status, tenant, time, the reason line."""


@_boundary
@_locked
def not_created_row(root: Path, tenant: str, label: str, name: str, region: str | None, said: str,
                    reason: str) -> str:
    """Record a create that the key service or the platform refused (awb cloud call): a row in the state
    "not created", so the project file says that nothing was made and nobody lists the resource as live by hand
    (tcp-ozho 2026-11-28: a refused bucket create was believed made for a week). `name` goes into the id cell when
    the create names its resource (a bucket). Returns the handle."""
    _identifier(tenant, "tenant")
    return _add_row(root, name or "-", label, region or "-", "not created",
                    NOT_CREATED_NOTE % (said, tenant, _stamp(), reason))


def _add_row(root: Path, rid, label, region, state: str, note: str, same_id: bool = False) -> str:
    """Append one row to RESOURCES.md under a new handle of the kind of `label` (its last word). With `same_id` a
    row that already holds the id is the answer and nothing is added."""
    from awb import projects

    def cell(value):
        return " ".join(_safe_text(str(value or "-")).split()).replace("|", "/").replace("`", "")
    rid, label, region, note = cell(rid), cell(label), cell(region), cell(note)
    with _directory(root) as fd:
        try:
            text = _read(fd, "RESOURCES.md")
        except FileNotFoundError:
            text = projects._resources(_code(root))
        handles = []
        for line in text.splitlines():
            cells = [c.strip().strip("`") for c in line.strip().strip("|").split("|")] if \
                line.strip().startswith("|") else []
            if same_id and len(cells) >= 8 and rid not in ("-", "[withheld]", "[secret]") and rid == cells[1]:
                return cells[0]
            if cells:
                handles.append(cells[0])
        words = label.split()
        kind = re.sub(r"[^a-z0-9]+", "-", words[-1].lower() if words else "resource").strip("-") or "resource"
        kind = kind[:-1] if kind.endswith("s") and len(kind) > 3 else kind
        n = 1 + max([int(h.rsplit("-", 1)[1]) for h in handles if
                     re.fullmatch(re.escape(kind) + r"-[0-9]{1,9}", h)] + [0])
        handle = "%s-%d" % (kind, n)
        row = "| %s | %s | %s | %s | - | - | %s | %s |\n" % (
            handle, rid if rid != "-" or state != "live" else "unknown", label, region, state, note)
        _write(fd, "RESOURCES.md", text + ("\n" if text and not text.endswith("\n") else "") + row)
    return handle


# --------------------------------------------------------------------------- large objects (LO): awb lab obs


def _object(url: str) -> tuple[str, str]:
    m = re.fullmatch(r"obs://([^/\s]+)/([^\r\n\x00-\x1f\x7f]+)", url or "")
    if not m:
        raise LabClientError("an object reads obs://BUCKET/KEY")
    return m.group(1), m.group(2)


@_boundary
def _transfer(action: str, path: str, url: str, tenant: str | None, run: str | None, region: str | None,
              start: Path | None, vendor_hash: str | None = None, kit: bool = False) -> dict:
    root = _root(start)
    tenant, run = _kit_tenant(root, tenant) if kit else _pick(root, tenant, run)
    bucket, key = _object(url) if action != "fetch" else (None, None)
    where = Path(os.path.abspath(path))
    if action != "put":
        inside = (Path(os.path.abspath(root)), Path(SCRATCH % os.getuid()))
        if not any(where != base and where.is_relative_to(base) for base in inside):
            raise LabClientError("refused: a %s writes only inside the project folder or the session scratch folder" % action)
    made = False
    try:
        with _directory(where.parent) as parent:
            if action == "put":
                fd = _file(parent, where.name, os.O_RDONLY)
            else:
                try:
                    fd = _file(parent, where.name, os.O_RDWR | os.O_CREAT | os.O_EXCL)
                    made = True
                except FileExistsError:
                    fd = _file(parent, where.name, os.O_RDWR)
            keep = True
            try:
                original = os.fstat(fd)
                with _directory(root / LOG_FOLDER, create=True) as logs:
                    log_fd = _log_place(logs, run)
                    try:
                        req = {"op": "lab_obs", "action": action, "tenant": tenant, "run": run,
                               "project": _code(root), "bucket": bucket, "key": key, "region": region}
                        if action == "fetch":
                            req = dict(req, url=url, hash=vendor_hash)
                        try:
                            answer = _request(req, root, (fd, log_fd))
                        except NotSent:
                            keep = False    # the service never read the request: no job writes into the file
                            raise
                    finally:
                        os.close(log_fd)
                keep = bool(answer.get("ok"))
            finally:
                # the empty file this call made goes after a refusal and after a request that never reached the
                # service (that one left it behind before 2026-12-04); after a timeout or an unreadable answer it
                # stays, a job may write into it
                if made and not keep:
                    try:
                        current = os.stat(where.name, dir_fd=parent, follow_symlinks=False)
                        if (current.st_dev, current.st_ino) == (original.st_dev, original.st_ino):
                            os.unlink(where.name, dir_fd=parent)
                    except OSError:
                        pass
                os.close(fd)
    except PermissionError:
        raise LabClientError("refused: this user cannot %s the session file" %
                             ("read" if action == "put" else "write")) from None
    except FileNotFoundError:
        if action != "put" and not where.parent.is_dir():
            raise LabClientError("no such folder: %s (make it first, then %s again)" %
                                 (_safe_text(str(where.parent)), action)) from None
        raise LabClientError("no such file or folder for the transfer: check the path of the file (it is not "
                             "repeated here)") from None
    head = ["## %s obs %s %s %s" % (_stamp(), action, where if action == "put" else url,
                                    url if action == "put" else where)]
    if not answer.get("ok"):
        log(root, run, head + ["refused: %s" % _service_error(answer)])
        raise LabClientError(_service_error(answer))
    log(root, run, head + ["job: %s%s, %d bytes%s" % (answer["job"], " resumed" if answer.get("resumed") else "",
                                                      answer.get("size") or 0, ", %d parts of %d bytes" % (
                                                          answer["parts"], answer["part_size"])
                                                      if answer.get("parts") else "")])
    return answer


def _kit_tenant(root: Path, tenant: str | None) -> tuple[str, str]:
    """(tenant, pseudo run) of a --kit transfer (D1, awb/tcp/kitbucket.py): no lab run is needed; the tenant is
    --tenant, else the one open run's, else the tenant: line of SCOPE.md."""
    if tenant is None:
        runs = _open_runs(root)
        names = {tenantname.stored(t) for t in runs}
        if len(names) == 1:
            tenant = names.pop()
        else:
            tenant = _scope_tenant(root)
    if not tenant:
        raise LabClientError("name the tenant of the kit bucket: --tenant ALIAS")
    _identifier(tenant, "tenant")
    return tenant, "kit-%s" % tenant


def obs_put(file, url: str, *, tenant: str | None = None, run: str | None = None, region: str | None = None,
            start: Path | None = None, kit: bool = False) -> dict:
    """Start the put of a file of the session to obs://BUCKET/KEY (a bucket named after the project) as a job of
    the key service: {"job", "state", "size", "parts", "part_size", "resumed", ...} at once. The file goes as an
    open descriptor, never as a path. The same file to the same object resumes an interrupted job. `kit`: the kit
    bucket of a customer tenant, under kit/ or reports/, without a run (awb/tcp/kitbucket.py)."""
    return _transfer("put", str(file), url, tenant, run, region, start, kit=kit)


def obs_get(url: str, file, *, tenant: str | None = None, run: str | None = None, region: str | None = None,
            start: Path | None = None, kit: bool = False) -> dict:
    """Start the get of obs://BUCKET/KEY into a file inside the project folder or the session scratch folder as a
    job of the key service; the same object into the same file goes on where an interrupted job stopped."""
    return _transfer("get", str(file), url, tenant, run, region, start, kit=kit)


def obs_fetch(url: str, file, *, sha256: str | None = None, sha1: str | None = None, tenant: str | None = None,
              run: str | None = None, start: Path | None = None) -> dict:
    """Start the download of a vendor's file (a host of rules/vendor-hosts.txt) into a file inside the project
    folder or the session scratch folder as a job of the key service (VF). The hash the vendor publishes (sha256 or
    sha1) is checked at the end; without one the job records the hashes it computed."""
    if sha256 and sha1:
        raise LabClientError("name one vendor hash: --sha256 or --sha1")
    want = "sha256:%s" % sha256.lower() if sha256 else "sha1:%s" % sha1.lower() if sha1 else None
    return _transfer("fetch", str(file), url, tenant, run, None, start, want)


def obs_hosts() -> tuple[list[str], list[str]]:
    """(download hosts, portal hosts) of rules/vendor-hosts.txt."""
    from awb import vendorhosts

    return vendorhosts.read()


LINK_RE = re.compile(r"https?://[A-Za-z0-9.:-]+/[A-Za-z0-9%._~/@:=+-]+\?AccessKeyId=[A-Za-z0-9]{8,128}"
                     r"&Expires=[0-9]{9,11}&Signature=[A-Za-z0-9%._~-]{20,200}"
                     r"(?:&x-obs-security-token=[A-Za-z0-9%._~-]{16,16384})?")
"""The form of a link the key service signs; any other answer is withheld."""


@_boundary
def obs_link(bucket: str, key: str, *, minutes: int | None = None, tenant: str | None = None, run: str | None = None,
             start: Path | None = None, owner_word: str | None = None) -> dict:
    """A time-limited GET link to obs://BUCKET/KEY in a bucket the open run made, signed by the key service:
    {"url", "expires", "minutes", "bucket", "key", "key_sha256", "run"}. The URL is in this answer only: the run
    log gets the bucket, the key hash, the minutes and the expiry."""
    root = _root(start)
    tenant, run = _pick(root, tenant, run)
    if minutes is not None and (isinstance(minutes, bool) or not isinstance(minutes, int)):
        raise LabClientError("refused: minutes is a whole number")
    req = {"op": "lab_obs", "action": "link", "tenant": tenant, "run": run, "project": _code(root),
           "bucket": bucket, "key": key, "minutes": minutes}
    if owner_word is not None:
        req["owner_word"] = owner_word      # a binary or large object is signed only with the owner's word (G4)
    answer = _request(req, root)
    if not answer.get("ok"):
        log(root, run, ["## %s obs link refused" % _stamp(), "refused: %s" % _service_error(answer)])
        raise LabClientError(_service_error(answer))
    url = answer.get("url")
    shown = "obs://%s/%s" % (answer.get("bucket"), answer.get("key"))
    if not isinstance(url, str) or not LINK_RE.fullmatch(url) or answer.get("bucket") != bucket \
            or answer.get("key") != key or _safe_text(shown) != shown:
        raise LabClientError("the key service gave no usable link (its answer did not have the form of a signed "
                             "link to this object): ask again, then tell development (awb dev ask)")
    log(root, run, ["## %s obs link obs://%s/<key sha256 %s> GET, %s min, until %s (the URL is not logged)" % (
        _stamp(), bucket, answer.get("key_sha256"), answer.get("minutes"), answer.get("expires"))])
    return {k: answer.get(k) for k in ("url", "expires", "minutes", "bucket", "key", "key_sha256", "run")}


@_boundary
def obs_status(job: str | None = None, *, start: Path | None = None) -> list[dict]:
    """The lab obs jobs of the project (or the one named): id, action, bucket, key, size, done, rate (bytes per
    second), state (hashing, running, verifying, done, failed, interrupted, aborted), error, sha256."""
    root = _root(start)
    answer = _request({"op": "lab_obs", "action": "status", "project": _code(root), "job": job}, root)
    if not answer.get("ok"):
        raise LabClientError(_service_error(answer))
    return answer.get("jobs") or []


@_boundary
def obs_abort(job: str, *, start: Path | None = None) -> dict:
    """Stop a job; a put also aborts its multipart upload."""
    root = _root(start)
    answer = _request({"op": "lab_obs", "action": "abort", "project": _code(root), "job": job}, root)
    if not answer.get("ok"):
        raise LabClientError(_service_error(answer))
    return answer.get("job") or {}


@_boundary
def obs_wait(job: str, *, every: float = 15.0, start: Path | None = None) -> dict:
    """The job once it has ended (done, failed, interrupted or aborted), asked every `every` seconds."""
    import time

    while True:
        rows = obs_status(job, start=start)
        if not rows:
            raise LabClientError("no lab obs job found under this id for the project: awb lab obs status lists the jobs")
        if rows[0].get("state") in OBS_ENDED:
            return rows[0]
        time.sleep(every)


def _obs_parser(action: str) -> argparse.ArgumentParser:
    from awb.cli import SafeParser

    helps = {"put": "put a file of the session into a bucket of this project, a job of the key service",
             "fetch": "download a vendor's appliance image (a host of awb lab obs hosts) into the project folder or "
                      "the session scratch folder, a job of the key service",
             "hosts": "the vendor download hosts of a fetch and the portal hosts it refuses",
             "get": "get an object into the project folder or the session scratch folder, a job of the key service",
             "status": "bytes done, total, rate and state of this project's lab obs jobs",
             "abort": "stop a job; a put also aborts its multipart upload",
             "link": "a time-limited GET link to one object of a bucket the open lab run made, signed by the key "
                     "service (never a public ACL); printed once, never logged"}
    ap = SafeParser(prog="awb lab obs %s" % action, description=helps[action])
    if action == "put":
        ap.add_argument("file", metavar="FILE")
        ap.add_argument("url", metavar="obs://BUCKET/KEY")
    elif action == "get":
        ap.add_argument("url", metavar="obs://BUCKET/KEY")
        ap.add_argument("file", metavar="FILE")
    elif action == "fetch":
        ap.add_argument("url", metavar="URL")
        ap.add_argument("file", metavar="FILE")
        ap.add_argument("--sha256", default=None, help="the SHA-256 the vendor publishes")
        ap.add_argument("--sha1", default=None, help="the SHA-1 the vendor publishes")
    elif action == "hosts":
        pass
    elif action == "link":
        ap.add_argument("bucket", metavar="BUCKET")
        ap.add_argument("key", metavar="KEY")
        ap.add_argument("--minutes", type=int, default=None, help="how long the link works: 1 to 720 (default 60)")
        ap.add_argument("--owner-word", default=None, metavar="TEXT",
                        help="the owner's words that allow a link to a binary or large object the service cannot "
                             "read (an installer); quote him exactly")
    elif action == "status":
        ap.add_argument("job", metavar="JOB", nargs="?", default=None)
    else:
        ap.add_argument("job", metavar="JOB")
    if action in ("put", "get"):
        ap.add_argument("--kit", action="store_true",
                        help="the kit bucket of a customer tenant (awb tenant kit, the owner's): objects under kit/ "
                             "or reports/, no lab run needed, nothing deletes them")
    if action in ("put", "get", "fetch", "link"):
        ap.add_argument("--tenant", default=None, help="tcp-10491, tcp-10497, tcp-10503 or a granted customer "
                                                       "tenant in write mode (default: the one open run)")
    return ap


def _size(n) -> str:
    return "%.1f GB" % (float(n or 0) / 1e9) if (n or 0) >= 1e8 else "%d bytes" % int(n or 0)


def obs_main(argv: list[str]) -> int:
    action = argv[0] if argv else ""
    if action not in ("put", "get", "fetch", "hosts", "status", "abort", "link"):
        _print("awb lab obs: put, get, fetch, hosts, status, abort or link", file=sys.stderr)
        return EXIT_REFUSED
    try:
        args = _obs_parser(action).parse_args(argv[1:])
    except SystemExit as exc:
        return exc.code if isinstance(exc.code, int) else EXIT_REFUSED
    try:
        args.tenant = _tenant_name(getattr(args, "tenant", None))
        if action == "hosts":
            hosts, portals = obs_hosts()
            for h in hosts:
                _print(h)
            for h in portals:
                _print("%s  (portal: refused, hand the download to the owner)" % h)
            return EXIT_OK
        if action in ("put", "get", "fetch"):
            if action == "put":
                a = obs_put(args.file, args.url, tenant=args.tenant, kit=args.kit)
            elif action == "fetch":
                a = obs_fetch(args.url, args.file, sha256=args.sha256, sha1=args.sha1, tenant=args.tenant)
            else:
                a = obs_get(args.url, args.file, tenant=args.tenant, kit=args.kit)
            _print("job %s %s: %s of %s%s; awb lab obs status %s" % (
                a["job"], "resumed" if a.get("resumed") else "started", action, _size(a.get("size")),
                " in %d parts" % a["parts"] if a.get("parts") else "", a["job"]))
            return EXIT_OK
        if action == "link":
            a = obs_link(args.bucket, args.key, minutes=args.minutes, tenant=args.tenant,
                         owner_word=args.owner_word)
            _print("GET link to obs://%s/%s, %s min, until %s; shown once, not logged:" % (
                a["bucket"], a["key"], a["minutes"], a["expires"]), file=sys.stderr)
            print(a["url"])         # whole: the screen of _print would shorten its signature and token
            return EXIT_OK
        if action == "abort":
            j = obs_abort(args.job)
            _print("job %s %s" % (j.get("id"), j.get("state")))
            return EXIT_OK
        rows = obs_status(args.job)
        if not rows:
            _print("no lab obs job")
        for j in rows:
            pct = 100.0 * (j.get("done") or 0) / j["size"] if j.get("size") else 0.0
            what = "%s -> %s" % (j.get("url"), j.get("file_name")) if j["action"] == "fetch" else \
                "obs://%s/%s" % (j["bucket"], j["key"])
            _print("%s  %s %s  %s  %s of %s (%.0f%%)  %.1f MB/s%s" % (
                j["id"], j["action"], what, j["state"], _size(j.get("done")), _size(j.get("size")),
                pct, (j.get("rate") or 0) / 1e6, "  %s" % _job_error(j["error"]) if j.get("error") else ""))
            if j.get("state") == "done" and j.get("sha256"):
                _print("    sha256 %s, %s s" % (j["sha256"], j.get("seconds")))
            if j["action"] == "fetch" and j.get("sha1"):
                _print("    sha1 %s, vendor hash: %s" % (j["sha1"], j.get("vendor_hash") or "-"))
        if args.job and any(j.get("state") == "failed" for j in rows):
            # the status of one named job is the check a session runs before it goes on: a failed put or get
            # wrote nothing and must not look done (exit 0)
            _print("awb lab obs: the job failed, the object was not written: do not go on as if it were",
                   file=sys.stderr)
            return EXIT_REFUSED
        return EXIT_OK
    except LabClientError as err:
        _print("awb lab obs: %s" % err, file=sys.stderr)
        return EXIT_REFUSED
    except (OSError, ValueError, TypeError, KeyError, IndexError, AttributeError, OverflowError):
        _print("awb lab obs: invalid service data", file=sys.stderr)
        return EXIT_REFUSED


# --------------------------------------------------------------------------- awb lab run start|keep|answer|end|status|clear


RUN_ACTIONS = ("start", "keep", "answer", "progress", "end", "status", "clear")
"""What `awb lab run ACTION` takes; awb/tcp/lab.py sends exactly these here."""


def _parser(action: str) -> argparse.ArgumentParser:
    from awb.cli import SafeParser

    helps = {"start": "open a lab run of this folder's project on a lab tenant, only on his word",
             "keep": "keep one recorded create of the open run past its end (a change to a stand the project holds), "
                     "or with --run and --tenant one failed or left delete of an ended run; its row goes into "
                     "RESOURCES.md as live",
             "end": "delete what the run made, newest first, report created, removed and failed, close the run",
             "status": "the open runs of this project and their leftovers",
             "answer": "the open run backs this answer: its end waits until the owner has checked the answer",
             "progress": "say where the open run stands: step STEP of OF and, with --next, in how many minutes the "
                         "next check comes. The owner reads it in awb owner status and on the console (German "
                         "time) and gets one mail with the verdict when the run ends; nothing is written into "
                         "STATE.md",
             "clear": "name a \"not recorded\" create of a run by the id its answer gave or a Terraform record "
                      "(live or removed unproven) by the id its state held; a read must prove it gone (404), then "
                      "the run stops listing it. Nothing is deleted"}
    ap = SafeParser(prog="awb lab run %s" % action, description=helps[action])
    if action == "end":
        ap.add_argument("--keep", default=None, metavar="NAME[,NAME...]",
                        help="OBS bucket names of the run that stay (the kept list of the project); any other "
                             "kind is refused before a delete")
    if action == "end":
        ap.add_argument("--owner-word", default=None, metavar="TEXT",
                        help="his words that he checked the answer the run backs; without them the end of such a "
                             "run is refused and its resources stay")
    if action == "answer":
        ap.add_argument("answer", metavar="PATH", help="the answer under deliverables/ or reviews/, relative to the "
                                                       "project folder")
        ap.add_argument("--run", default=None, metavar="RUN_ID",
                        help="the open run to link (default: the open run of the tenant)")
    if action == "progress":
        ap.add_argument("step", type=int, metavar="STEP", help="the step the run is at, from 1")
        ap.add_argument("of", type=int, metavar="OF", help="how many steps the run has, at most 99")
        ap.add_argument("--next", dest="next_minutes", type=int, default=None, metavar="MINUTES",
                        help="the run waits now and looks again in this many minutes (1 to 1440)")
        ap.add_argument("--run", default=None, metavar="RUN_ID", help="default: the open run of the tenant")
    if action == "clear":
        ap.add_argument("item", help="the number of the \"not recorded\" create or the Terraform record (#N in awb "
                                     "lab run status)")
        ap.add_argument("id", help="the platform id the create made, as the answer in the run log shows it (for a "
                                   "Terraform record the id of its state)")
        ap.add_argument("--run", default=None, metavar="RUN_ID",
                        help="the run that lists it (default: the open run of the tenant)")
    if action == "keep":
        ap.add_argument("item", help="the number of the recorded create (awb lab run status) or its id")
        ap.add_argument("--reason", required=True, help="why it stays, one line")
        ap.add_argument("--run", default=None, metavar="RUN_ID",
                        help="an ended run whose failed or left deletes it lists (default: the open run of the "
                             "tenant); the create then stays and the run stops listing it")
    if action in ("start", "end", "keep", "answer", "clear", "progress"):
        ap.add_argument("--tenant", required=action == "start", default=None,
                        help="tcp-10491, tcp-10497, tcp-10503 or a granted customer tenant in write mode (end: "
                             "default the one open run)")
    if action == "start":
        ap.add_argument("--note", default="", help="a short note of what the run tests")
        ap.add_argument("--listed", default=None, metavar="NAME[,NAME...]",
                        help="old resources RESOURCES.md lists whose names do not carry the project code (an old "
                             "bucket): the run may list, empty and delete them; needs --owner-word")
        ap.add_argument("--owner-word", default=None, metavar="TEXT",
                        help="with --listed: the owner's words that order it, quoted exactly")
    ap.add_argument("--project", default=None, help="default: the code of this folder's project")
    return ap


def run_main(argv: list[str]) -> int:
    action = argv[0] if argv else ""
    if action == "terraform":
        # Terraform in the open run (dev ask 2026-12-09-tcp-bqxi-4, awb/labterraform.py)
        from awb import labterraform

        return labterraform.main(argv[1:])
    if action not in RUN_ACTIONS:
        _print("awb lab run: start, keep, answer, progress, end, status, clear or terraform", file=sys.stderr)
        return EXIT_REFUSED
    ap = _parser(action)
    try:
        args = ap.parse_args(argv[1:])
    except SystemExit as exc:
        return exc.code if isinstance(exc.code, int) else EXIT_REFUSED
    try:
        root = _root()
    except LabClientError:
        root = None
    try:
        args.tenant = _tenant_name(getattr(args, "tenant", None))
        project = args.project or (_code(root) if root else None)
        if project is not None:
            _identifier(project, "project")
        if action == "status":
            return _status(project, root)
        if not project:
            raise LabClientError("this folder names no project; give --project")
        if action == "start":
            listed = None
            if args.listed is not None:
                listed = [n.strip() for n in args.listed.split(",") if n.strip()]
                if not listed:
                    raise LabClientError("refused: --listed names no resource")
            if (listed is None) != (args.owner_word is None):
                raise LabClientError("refused: --listed and --owner-word go together: the old resource and the "
                                     "owner's words that order it")
            return _start(root, project, args.tenant, args.note, listed, args.owner_word)
        if action == "keep":
            return _keep(root, project, args.tenant, args.item, args.reason, args.run)
        if action == "answer":
            return _answer(root, project, args.tenant, args.answer, args.run)
        if action == "progress":
            _print("run %s on %s: %s" % _progress(root, project, args.tenant, args.step, args.of, args.next_minutes,
                                                  args.run))
            return EXIT_OK
        if action == "clear":
            return _clear(root, project, args.tenant, args.item, args.id, args.run)
        keep = [n for n in args.keep.split(",") if n.strip()] if args.keep is not None else []
        if args.keep is not None and not keep:
            # C-06: an empty value (an unset variable, a lone comma) would keep nothing and delete the bucket
            raise LabClientError("refused: --keep names no bucket; nothing is deleted, give the bucket names or "
                                 "leave --keep out")
        return _end(root, project, args.tenant, keep, args.owner_word)
    except LabClientError as err:
        _print("awb lab run: %s" % err, file=sys.stderr)
        return EXIT_REFUSED


def _event(word: str, run: str, project: str) -> None:
    """The start or the end (ok, red) of the lab run in the events file of the board (awb/events.py, Q-0014 phase
    2): kind labrun, the run id and the project code. A run whose deletes failed ends red. Never fails the run."""
    try:
        from awb import events

        if word == "start":
            events.start("labrun", run, project=project, history=True)
        else:
            events.end("labrun", run, word, project=project)
    except Exception:
        pass


@_boundary
@_locked
def _start(root: Path | None, project: str, tenant: str, note: str, listed: list[str] | None = None,
           owner_word: str | None = None) -> int:
    _identifier(project, "project")
    _identifier(tenant, "tenant")
    if root is not None:
        _open_runs(root)
    req = {"op": "lab_run", "action": "start", "project": project, "tenant": tenant, "note": note}
    if listed is not None:
        # dev ask 2026-12-09-tcp-j5sy-1: an old listed resource without the project code, on the owner's word
        req.update(listed=listed, owner_word=owner_word)
    answer = _request(req, root)
    if not answer.get("ok"):
        raise LabClientError(_service_error(answer))
    run = _identifier(answer["run"], "run")
    old = [o for o in answer.get("listed_old") or [] if isinstance(o, dict)]
    if root is not None:
        with _directory(root / LOG_FOLDER, create=True) as fd:
            _write(fd, _marker(root, tenant).name, run + "\n")
        log(root, run, ["# lab run %s of %s on %s, opened %s" % (run, project, tenant, answer.get("started")),
                        "note: %s" % note if note else "note: -"]
            + ["listed old: %s (row %s of RESOURCES.md): list, empty and delete only" % (o.get("name"), o.get("handle"))
               for o in old]
            + (["owner's word: \"%s\"" % _safe_text(owner_word)] if old and owner_word is not None else []))
    _event("start", run, project)
    _print("run %s open on %s for %s: scripts call through awb.labclient, then awb lab run end" % (run, tenant, project))
    for o in old:
        _print("listed old %s (row %s): this run may list, empty and delete it; the delete of the bucket needs "
               "delete_listed=True" % (o.get("name"), o.get("handle")))
    _print("run a script with %s (plain python3 has no awb module)" % (sys.executable or "/opt/tcp-awb/venv/bin/python3"))
    return EXIT_OK


def _progress(root: Path | None, project: str, tenant: str | None, step: int, of: int,
              next_minutes: int | None = None, run: str | None = None) -> tuple[str, str, str]:
    """(run, tenant, the progress line) after the key service took the progress of the open run. The run log gets
    one line; STATE.md is never touched (a session may be editing it)."""
    from awb import labruns

    if root is None:
        raise LabClientError("a lab run runs from the folder of a project (its SCOPE.md)")
    try:
        labruns.new_progress(step, of, next_minutes)
    except ValueError as err:
        raise LabClientError("refused: %s" % err) from None
    tenant, run = _pick(root, tenant, run)
    answer = _request({"op": "lab_run", "action": "progress", "project": project, "tenant": tenant, "run": run,
                       "step": step, "of": of, "next_minutes": next_minutes}, root)
    if not answer.get("ok"):
        raise LabClientError(_service_error(answer))
    pr = labruns.progress_of({"progress": answer.get("progress")})
    line = labruns.progress_text(pr) if pr is not None else "step %d of %d" % (step, of)
    log(root, run, ["## %s progress: %s" % (_stamp(), line)])
    return run, tenant, line


def progress(step: int, of: int, next_minutes: int | None = None, *, tenant: str | None = None,
             run: str | None = None, start: Path | None = None) -> str:
    """For a script of the open run: say that the run is at step `step` of `of` and, when it waits now, that it
    looks again in `next_minutes`. The owner reads the line in `awb owner status` and on the console and gets one
    mail with the verdict when the run ends. Returns the line (`step 3 of 7, next check 14:20 MEZ`); a refusal
    raises LabClientError."""
    root = _root(start)
    return _progress(root, _code(root), tenant, step, of, next_minutes, run)[2]


@_boundary
def _keep(root: Path | None, project: str, tenant: str | None, item: str, reason: str, run: str | None = None) -> int:
    if root is None:
        raise LabClientError("keep runs from the project folder: its RESOURCES.md gets the row")
    if run is not None and tenant is not None:
        # an ended run (dev ask 2026-12-12-tcp-bqxi-1): no open run is needed, the key service checks the run
        _identifier(run, "run")
        _identifier(tenant, "tenant")
    else:
        tenant, run = _pick(root, tenant, run)
    answer = _request({"op": "lab_run", "action": "keep", "project": project, "tenant": tenant, "run": run,
                       "item": item, "reason": reason}, root)
    if not answer.get("ok"):
        raise LabClientError(_service_error(answer))
    for k in answer.get("kept") or []:
        handle = keep_row(root, run, tenant, k)
        log(root, run, ["## %s keep %s %s (%s), row %s in RESOURCES.md" % (_stamp(), k["label"], k["id"],
                                                                         k["reason"], handle)])
        _print("kept %s %s as %s: the end of run %s leaves it, RESOURCES.md lists it live" % (k["label"], k["id"],
                                                                                          handle, run))
    return EXIT_OK


@_boundary
def _answer(root: Path | None, project: str, tenant: str | None, path: str, run: str | None = None) -> int:
    if root is None:
        raise LabClientError("answer runs from the project folder")
    tenant, run = _pick(root, tenant, run)
    answer = _request({"op": "lab_run", "action": "answer", "project": project, "tenant": tenant, "run": run,
                       "answer": path}, root)
    if not answer.get("ok"):
        raise LabClientError(_service_error(answer))
    log(root, run, ["## %s answer %s: the run stays until the owner has checked it" % (_stamp(), path)])
    _print("run %s backs %s: its end waits until the owner has checked the answer and says so" % (run, path))
    return EXIT_OK


@_boundary
def _clear(root: Path | None, project: str, tenant: str | None, item: str, rid: str, run: str | None = None) -> int:
    if run is not None:
        _identifier(run, "run")
    if tenant is None:
        if root is None:
            raise LabClientError("name the tenant: --tenant T")
        tenant, run = _pick(root, None, run)
    _identifier(tenant, "tenant")
    answer = _request({"op": "lab_run", "action": "clear", "project": project, "tenant": tenant, "run": run,
                       "item": item, "id": rid}, root)
    if not answer.get("ok"):
        raise LabClientError(_service_error(answer))
    run = _identifier(answer["run"], "run")
    for c in answer.get("cleared") or []:
        if root is not None:
            log(root, run, ["## %s clear #%s %s %s: a read answered 404, the record is removed" % (
                _stamp(), c.get("n"), c.get("label"), c.get("id"))])
        _print("cleared #%s %s %s of run %s: gone (404), no longer listed; %s left in the run" % (
            c.get("n"), c.get("label"), c.get("id"), run, answer.get("left", 0)))
    return EXIT_OK


@_boundary
@_locked
def _end(root: Path | None, project: str, tenant: str | None, keep: list[str] | None = None,
         owner_word: str | None = None) -> int:
    _identifier(project, "project")
    if tenant is not None:
        _identifier(tenant, "tenant")
    run = None
    if tenant is None:
        if root is None:
            raise LabClientError("name the tenant: --tenant T")
        tenant, run = _pick(root, None, None)
    elif root is not None:
        run = _run_of(_open_runs(root), tenant)
    req = {"op": "lab_run", "action": "end", "project": project, "tenant": tenant, "run": run,
           "keep": [k.strip() for k in keep or []]}
    if owner_word is not None:
        req["owner_word"] = owner_word
    tf_lines = _terraform_first(root, req, project, tenant, run)
    answer = _end_until_settled(req, root)
    run = _identifier(answer["run"], "run")
    _check_end_rows(answer)
    failed = answer.get("failed") or []
    if root is not None:
        _log_end(root, run, tenant, answer, owner_word, tf_lines)
    _event("red" if failed else "ok", run, project)
    recycled = answer.get("recycled") or []
    changed = answer.get("changed") or []
    actions = answer.get("actions") or []
    _print("run %s ended on %s: %s" % (run, tenant, _end_counts(answer)))
    for c in answer.get("kept") or []:
        _print("  kept     %s %s: %s" % (c["label"], c["id"], c.get("reason") or "-"))
    for c in answer.get("removed") or []:
        _print("  removed  %s %s%s" % (c["label"], c.get("name") or "", " (%s)" % _safe_text(c["note"])
                                       if isinstance(c.get("note"), str) else ""))
    for c in recycled:
        _print("  recycled %s %s: %s" % (c["label"], c.get("name") or "", _recycle_words(c)))
    for c in changed:
        _print("  changed  %s %s: %s" % (c["label"], _safe_text(str(c.get("name") or "")), CHANGED_WORDS))
    for c in actions:
        _print("  action   %s %s: %s" % (c["label"], _safe_text(str(c.get("name") or "")), ACTION_WORDS))
    for c in failed:
        _print("  failed   %s %s: %s (%s)" % (c["label"], c.get("name") or "", _display_error(c.get("error")), c.get("delete")))
    if failed:
        _print("awb lab run end --tenant %s tries the failed ones again; the owner sees them in awb owner status"
              % tenant)
    return EXIT_LEFT if failed else EXIT_OK


def _check_end_rows(answer: dict) -> None:
    """Every resource row of an end answer has a text label, else nothing is written."""
    for key in ("failed", "removed", "kept", "recycled", "changed", "actions"):
        rows = answer.get(key, [])
        if not isinstance(rows, list) or any(not isinstance(row, dict) or
                                            not isinstance(row.get("label"), str) for row in rows):
            raise LabClientError("the key service gave invalid resource rows for the kept creates: RESOURCES.md was not "
                                 "changed, tell development (awb dev ask)")


def _end_counts(answer: dict) -> str:
    """created N, removed N, failed N, kept N and the recycled and changed counts of an end, as the log and the
    chat show them."""
    return "created %d, removed %d, failed %d, kept %d%s%s" % (
        answer.get("created", 0), len(answer.get("removed") or []), len(answer.get("failed") or []),
        len(answer.get("kept") or []), _recycle_count(answer.get("recycled") or []),
        _changed_count(answer.get("changed") or []))


def _log_end(root: Path, run: str, tenant: str, answer: dict, owner_word: str | None, tf_lines: list[str]) -> None:
    """The end in the run log, the recycled rows marked in RESOURCES.md, the log page refreshed and the open-run
    marker of the tenant removed."""
    recycled = answer.get("recycled") or []
    lines = ["## %s end of run %s" % (_stamp(), run)]
    lines += ["owner's word: \"%s\"" % _safe_text(owner_word)] if owner_word is not None else []
    lines += tf_lines
    lines += ["delete %s %s %s: %s (%s)" % (c["method"], c["service"], c["path"], c["status"], c["label"])
              for c in answer.get("calls") or []]
    lines += ["kept %s %s: %s" % (c["label"], c["id"], c.get("reason") or "-") for c in answer.get("kept") or []]
    lines += ["removed %s %s: %s" % (c["label"], _safe_text(str(c.get("name") or "-")), _safe_text(c["note"]))
              for c in answer.get("removed") or [] if isinstance(c.get("note"), str)]
    lines += ["%s %s %s" % (c["label"], _safe_text(str(c.get("name") or "-")), _recycle_words(c)) for c in recycled]
    lines += ["changed %s %s: %s" % (c["label"], _safe_text(str(c.get("name") or "-")), CHANGED_WORDS)
              for c in answer.get("changed") or []]
    lines += ["action %s %s: %s" % (c["label"], _safe_text(str(c.get("name") or "-")), ACTION_WORDS)
              for c in answer.get("actions") or []]
    if recycled:
        marked = _mark_deleted(root, run, [{"id": c.get("id"), "until": c.get("until")} for c in recycled])
        lines += ["row %s in RESOURCES.md set to deleted, in recycle bin" % ", ".join(marked)
                  if marked else "no row in RESOURCES.md matched the recycled ones"]
    lines += [_end_counts(answer)]
    log(root, run, lines)
    labnames.note([c.get("name") for key in ("removed", "recycled", "changed", "failed") for c in answer.get(key) or []],
                  tenant, _names_code(root))
    from awb import lablog

    lablog.refresh(root, root / LOG_FOLDER / (run + ".log"))
    with _directory(root / LOG_FOLDER) as fd:
        for name in dict.fromkeys(n for n in (tenant, tenantname.twin(tenant)) if n):
            try:
                if _read(fd, _marker(root, name).name, 128).removesuffix("\n") == run:
                    os.unlink(_marker(root, name).name, dir_fd=fd)
            except FileNotFoundError:
                pass


END_WAIT_EVERY = 60.0
END_WAIT_MAX = 40 * 60.0
"""How long `awb lab run end` waits for the asynchronous deletes of CCE (ask 2026-12-18-tcp-7zmx-3: with four
clusters the end needed three runs about ten minutes apart). A node, then its cluster, then the network of the
cluster go one after the other; each takes minutes on the platform."""
CCE_WAITS = ("waits for its CCE node to go", "waits for its CCE cluster to go", "waits for the nodes of its CCE cluster")


def _waits_on_cce(failed: list) -> bool:
    """True when every failed row of an end waits on an asynchronous CCE delete: a row the key service held back
    for its node or cluster, a CCE row still there after its delete, a Kubernetes object that goes with its cluster,
    or a network delete that answered 409 while a cluster of the run still holds it. At least one row is of CCE."""
    if not failed:
        return False
    cce = False
    for c in failed:
        label = str(c.get("label") or "").removeprefix("terraform ")
        error = str(c.get("error") or "")
        service = str(c.get("delete") or "").split(" ")[1:2]
        if error.startswith(CCE_WAITS) or label.startswith("cce") and (
                error.startswith("still there after delete") or error.startswith("not recorded")
                or error.startswith("HTTP 400")):
            cce = True
        elif not (error.startswith("HTTP 409") and service and service[0].split("-")[0] in ("vpc", "nat")):
            return False
    return cce


def _end_until_settled(req: dict, root: Path | None) -> dict:
    """The end of the key service, sent again every END_WAIT_EVERY seconds while what is left only waits on CCE,
    at most END_WAIT_MAX. Each try prints one progress line. The removed and recycled rows of the last answer
    cover the whole run; the delete calls of every try are kept."""
    answer = _request(req, root)
    if not answer.get("ok"):
        raise LabClientError(_service_error(answer))
    calls = []
    waited = 0.0
    while _waits_on_cce(answer.get("failed") or []) and waited < END_WAIT_MAX:
        _print("waiting for the CCE deletes of the platform: %d left, the end tries again in %d s (%d of at most %d "
               "minutes)" % (len(answer.get("failed") or []), END_WAIT_EVERY, waited // 60, END_WAIT_MAX // 60))
        calls += answer.get("calls") or []
        time.sleep(END_WAIT_EVERY)
        waited += END_WAIT_EVERY
        answer = _request(dict(req, run=answer.get("run") or req.get("run")), root)
        if not answer.get("ok"):
            raise LabClientError(_service_error(answer))
    answer["calls"] = calls + (answer.get("calls") or [])
    return answer


def _terraform_first(root: Path | None, req: dict, project: str, tenant: str, run: str | None) -> list[str]:
    """The Terraform folders of the run are destroyed before the end of the key service (awb/labterraform.py),
    after the service said the end is not held (check_only). One line per folder."""
    if root is None or run is None:
        return []
    from awb import labterraform

    if not labterraform.folders(root, run):
        return []
    answer = _request(dict(req, check_only=True), root)
    if not answer.get("ok"):
        raise LabClientError(_service_error(answer))
    lines = labterraform.destroy_for_end(root, project, tenant, run)
    for line in lines:
        _print(line)
    return lines


def _recycle_words(c: dict) -> str:
    """The end word of an RDS instance the end left in the recycle bin (B-119)."""
    return "in the RDS recycle bin until %s" % _safe_text(str(c.get("until") or "an unknown date"))


def _recycle_count(recycled: list) -> str:
    return ", in the RDS recycle bin %d" % len(recycled) if recycled else ""


CHANGED_WORDS = "not removed by the end, existed before"
"""What the end says of a resource the run changed and did not make (a rename by PUT, a tag call; dev ask
2026-12-05-tcp-qg4v-1): it is no create, it is never kept and the end never deletes it."""


ACTION_WORDS = "an action of the run, no resource of its own"
"""What the end says of an action of the run (a POST to .../action/startup, a restart, a resize; dev ask 2026-12-09):
it made nothing, so it is never a leftover."""


def _changed_count(changed: list) -> str:
    return ", changed %d (%s)" % (len(changed), CHANGED_WORDS) if changed else ""


@_boundary
def _status(project: str | None, root: Path | None = None) -> int:
    answer = _request({"op": "lab_run", "action": "status", "project": project}, root)
    if not answer.get("ok"):
        raise LabClientError(_service_error(answer))
    rows = answer.get("runs") or []
    kept = answer.get("kept_list") or []
    if not rows:
        _print("no open lab run and no leftovers%s" % (" of %s" % project if project else ""))
    _kept_lines(kept)
    if not rows:
        return EXIT_OK
    for r in rows:
        keyed = r.get("keyed_minutes")
        # ask 2026-12-16-tcp-bqxi-8: "N left" read as a call budget; the count is of the live rows of the run
        _print("%s  %s on %s  %s, %d min, %d calls, %d live rows, %d kept%s" % (
            r["run"], r["project"], r["tenant"], r["state"], r.get("minutes", 0), r.get("calls", 0),
            len(r.get("left") or []), r.get("kept", 0),
            # S5: a run that holds a keyed server ends by itself after the keyed budget of its tenant
            ", keyed: ends after %d min" % keyed if isinstance(keyed, int) and not isinstance(keyed, bool) else ""))
        from awb import labruns

        pr = labruns.progress_of(r)
        if pr is not None:
            _print("    %s" % labruns.progress_text(pr))
        for c in r.get("left") or []:
            _print("    #%s %s %s %s%s" % (c.get("n") or "-", c["state"], c["label"], c.get("name") or "",
                                     " (%s)" % _display_error(c["error"]) if c.get("error") else ""))
    return EXIT_OK


def _kept_lines(kept: list) -> None:
    """The kept list of the project, one line each: tenant, region, kind, name, run, date."""
    if not isinstance(kept, list):
        return
    for k in kept:
        if isinstance(k, dict):
            _print("kept  %s  %s  %s  %s  %s  %s" % tuple(str(k.get(f) or "-") for f in (
                "tenant", "region", "kind", "name", "run", "date")))


def kept_main(argv: list[str]) -> int:
    """awb lab kept drop NAME: delete a kept bucket through the key service, with the delete and the proof of a run
    end (the read after the delete answers 404)."""
    from awb.cli import SafeParser

    if argv[:1] != ["drop"]:
        _print("awb lab kept: drop NAME", file=sys.stderr)
        return EXIT_REFUSED
    ap = SafeParser(prog="awb lab kept drop",
                    description="delete a bucket kept past the end of a lab run (awb lab run end --keep NAME): every "
                                "object in it first, also those the run did not record, then the bucket, then a read "
                                "that must answer 404; the row leaves the kept list, which holds awb close. Exit 0 "
                                "gone, 2 refused, 4 still there (the same command tries again)")
    ap.add_argument("name", help="the name of the kept bucket (awb lab run status lists them)")
    ap.add_argument("--project", default=None, help="default: the code of this folder's project")
    try:
        args = ap.parse_args(argv[1:])
    except SystemExit as exc:
        return exc.code if isinstance(exc.code, int) else EXIT_REFUSED
    try:
        root = _root()
    except LabClientError:
        root = None
    try:
        project = args.project or (_code(root) if root else None)
        if not project:
            raise LabClientError("this folder names no project; give --project")
        _identifier(project, "project")
        answer = _request({"op": "lab_run", "action": "drop", "project": project, "name": args.name}, root)
        if not answer.get("ok"):
            raise LabClientError(_service_error(answer))
    except LabClientError as err:
        _print("awb lab kept: %s" % err, file=sys.stderr)
        return EXIT_REFUSED
    if answer.get("dropped"):
        _print("kept bucket %s deleted and gone (404 of the read after the delete)" % args.name)
        return EXIT_OK
    for c in answer.get("failed") or []:
        if isinstance(c, dict):
            _print("  failed   %s %s: %s" % (c.get("label"), c.get("name") or "", _display_error(c.get("error"))))
    _print("kept bucket %s is still there: awb lab kept drop %s tries again" % (args.name, args.name))
    return EXIT_LEFT


WINPASS_KEY_MAX = 16 * 1024


def _key_text(path: str) -> str:
    """The PEM private key of `path`: a regular file of at most WINPASS_KEY_MAX bytes, read without following a
    link. The text goes to the key service only; no line of this client names it."""
    try:
        fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW)
    except OSError as err:
        raise LabClientError("the key file cannot be opened (%s)" % type(err).__name__) from None
    try:
        st = os.fstat(fd)
        if not stat.S_ISREG(st.st_mode) or st.st_size > WINPASS_KEY_MAX:
            raise LabClientError("the key file is no regular file of at most %d KiB" % (WINPASS_KEY_MAX >> 10))
        data = os.read(fd, WINPASS_KEY_MAX + 1)
    finally:
        os.close(fd)
    try:
        return data.decode("ascii")
    except UnicodeDecodeError:
        raise LabClientError("the key file is no PEM text") from None


def winpass(server: str, key_file, *, tenant: str | None = None, start: Path | None = None) -> dict:
    """The Administrator password of a Windows server a lab run of this project made with key_name, into the
    owner's password store (ask 2026-12-04-tcp-qg4v-2): the key service reads the encrypted value from ECS,
    decrypts it with the private key and answers only the entry (awb/tcp/labwinpass.py). Returns the answer."""
    root = _root(start)
    project = _code(root)
    if tenant is None:
        runs = _open_runs(root)
        names = {tenantname.stored(t) for t in runs}
        tenant = next(iter(runs)) if len(names) == 1 else _scope_tenant(root)
        if not tenant:
            raise LabClientError("name the tenant: --tenant T (the tenant of the run that made the server)")
    tenant = _tenant_name(_identifier(tenant, "tenant"))
    answer = _request({"op": "lab_winpass", "project": project, "tenant": tenant, "server": str(server),
                       "key": _key_text(str(key_file))}, root)
    if not answer.get("ok"):
        raise LabClientError(_service_error(answer))
    return answer


def winpass_main(argv: list[str]) -> int:
    """awb lab winpass SERVER --key FILE [--tenant T]."""
    from awb.cli import SafeParser

    ap = SafeParser(prog="awb lab winpass",
                    description="store the Administrator password of a Windows server that a lab run of this "
                                "project made with key_name in the owner's password store: the key service reads "
                                "the encrypted password from ECS, opens it with the private key of the key pair and "
                                "writes it to awb/lab/<project>/<server-id>/administrator. The value is never "
                                "printed; the answer is the entry, which the owner reads with pass show. Exit 0 "
                                "stored, 2 refused")
    ap.add_argument("server", help="the id of the server (awb lab run status lists the creates)")
    ap.add_argument("--key", required=True, help="the PEM private key file of the key pair (in the session scratch "
                                                 "folder); it goes to the key service only")
    ap.add_argument("--tenant", default=None, help="the tenant of the run that made the server (default: the one "
                                                   "open run, else the tenant line of SCOPE.md)")
    try:
        args = ap.parse_args(argv)
    except SystemExit as exc:
        return exc.code if isinstance(exc.code, int) else EXIT_REFUSED
    try:
        answer = winpass(args.server, args.key, tenant=args.tenant)
    except LabClientError as err:
        _print("awb lab winpass: %s" % err, file=sys.stderr)
        return EXIT_REFUSED
    _print("the Administrator password of %s is in the owner's password store: %s (he reads it with pass show %s)"
           % (answer.get("server"), answer.get("entry"), answer.get("entry")))
    return EXIT_OK
