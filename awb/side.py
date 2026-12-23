"""Side sessions of a project (SS, 2026-11-13): side work (a report, research, an analysis) runs in a session of
its own next to the main session, so it does not fill the main session's context.

    awb side start NAME --brief FILE [--model MODEL] [--effort LEVEL] [--heavy]
    awb side status
    awb side take NAME [--merge]
    awb side stop NAME
    awb side open NAME
    awb side drop NAME

It runs in the root of a project folder (a project code). `start` makes a git worktree .side/NAME on the
branch side/NAME (`.side/` goes into .git/info/exclude, never into a commit), copies the project's uncommitted
input/ files into it read-only (git brings only the committed ones, and the guard keeps a side session inside its
worktree) and the local Terraform states of its terraform/ folders as writable files and starts a headless client
session there in the background with the brief as its task: the brief is a file of the project the main session writes,
so the side session gets that text and the files it names, never the main session's context. The side session is
a session of the same user in a folder of the same project: the managed settings, the deny rules and the hooks of
the work user apply to it as to the main session. It runs without approval prompts (no one is there to answer
one) and without MCP servers. It writes its result to SIDE-RESULT.md in its worktree and commits there; the main
session never writes in .side/NAME and the side session never writes outside it, so two writers never touch the
same files.

`status` prints one line per side session: name, state (running, done, stopped, failed, lost), model, effort,
commits and whether a result of its own is there. A stopped one names who stopped it: `awb side stop` leaves the
time and the client session it ran in (or a terminal) in the record, so a stop by another session reads as such;
a TERM or KILL signal without that record is named as a signal from outside (tcp-bytg 2026-11-30-12 and -13). `take` copies SIDE-RESULT.md to notes/side-NAME.md of the main folder (notes/side-NAME-result.md when the branch
holds its own notes/side-NAME.md, never over it; not
one equal to the SIDE-RESULT.md of the start commit: an earlier result a merge brought in) and lists the
commits and files of the branch; with `--merge` it merges side/NAME into the main branch (no fast-forward; a
conflict is aborted and named) and removes the worktree and the branch. Both bring a changed Terraform state back
(over the main one only when that is still the state of the start, else beside it as terraform.tfstate.side-NAME), and
`status` names the folders whose state differs from the main one. A side session that ended with no result and no commit leaves its last client log and its .err, .json and .state files in
notes/side-logs/NAME-STAMP/ (secrets wiped as awb clean wipes them) before anything is removed. `stop` ends a running side session,
`drop` removes its worktree and branch without taking anything.

`open` is for the owner who wants to talk to a side session himself (tcp-bytg 2026-11-30-10). A headless session
takes no message while it runs, so `open` refuses a running one (stop it first: its worktree, its branch and its
conversation stay). For an ended one it prints the two ways for him, each one line: a session of the app in the
folder of the worktree (a new conversation with the same worktree and rules, pointed at the brief) and the command
for a terminal on this host that goes on in the side session's own conversation (`claude --resume ID`, the id from
the client's answer or its newest transcript, else `claude --continue`). It marks the record, so `status` says that
the owner talks to it and the main session leaves the name alone until he is done.

The model and the effort are the main session's choice per task (for example fable at effort high for an
analysis, sonnet for a report). In lean mode (`lean = on` in the host file, awb/contextlean.py) opus and fable
start only with `--heavy`, which a session passes on the owner's word, and a week takes a capped number of starts.
AWB_SIDE_CLIENT names another client binary (tests).
"""
from __future__ import annotations

import fcntl
import functools
import inspect
import json
import os
import re
import shutil
import signal
import time
import subprocess
import sys
import stat
import secrets
import hashlib
import unicodedata
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path
from awb import jsonlimit

SIDE_DIR = ".side"
RESULT = "SIDE-RESULT.md"
NOTES = "notes"
INPUT = "input"
INPUT_COPY_MAX = 512 * 1024 * 1024
"""Bytes of uncommitted input/ files `start` copies into a side worktree at most."""
TERRAFORM = "terraform"
TF_STATE = "terraform.tfstate"
TF_BACKUP = "terraform.tfstate.backup"
TF_SIDE = TF_STATE + ".side-"
STATE_COPY_MAX = 20 * 1024 * 1024
"""Bytes of local Terraform states (terraform.tfstate and its .backup, all folders together) `start` copies into a
side worktree at most (ask 2026-12-16-tcp-bqxi-7); a folder whose states do not fit is left out and named."""
STATE_READ_MAX = 256 * 1024 * 1024
"""Bytes of one Terraform state `take` and `status` read at most."""
_SHA_RE = re.compile(r"[0-9a-f]{64}")
MAX_BRIEF = 64 * 1024
MAX_RECORD = 1024 * 1024
MAX_RESULT = 8 * 1024 * 1024
EFFORTS = ("low", "medium", "high", "xhigh", "max")
DEFAULT_MODEL = "sonnet"
DEFAULT_EFFORT = "medium"
CLIENT_ENV = "AWB_SIDE_CLIENT"
_NAME_RE = re.compile(r"[a-z0-9][a-z0-9-]{0,30}")
_MODEL_RE = re.compile(r"[a-z0-9][a-z0-9.\-\[\]]{0,59}")
_DROP_ENV = ("CLAUDECODE", "CLAUDE_CODE_ENTRYPOINT", "CLAUDE_CODE_SSE_PORT")

PREAMBLE = """You are a side session of project {code}, started by its main session for one piece of side work.
Your folder is a git worktree of the project on the branch side/{name}. Work only inside this folder. The project
rules in CLAUDE.md apply to you as to the main session. Do not change STATE.md or OPEN.md: they belong to the main
session; a question for the owner goes into your result with its default. Write your result to {result} in this folder (plain Markdown, codes only, never a name), put any other
file you make under deliverables/ or notes/, commit your own paths with `git commit -- PATH...`, and end with one
last line that starts with DONE. The files of input/ that the project has not committed yet are read-only copies in
this folder: read them, never change or commit them. If something blocks you, write it into {result}, commit and
end with BLOCKED.

The task from the main session:

"""


OWN_NOTE_MORE = " (the branch holds its own %s/side-%s.md, kept as it is)"
OWN_NOTES_LINE = ("refused: side/%s holds its own %s and %s, so the result has no free name: rename one of them in "
                  "the worktree and commit, then take again; nothing taken, the side stays")


class SideError(Exception):
    """A fixed message; never a file's content."""


def is_side_worktree(root: Path | None) -> bool:
    """True when `root` is the folder of a side session: a linked git worktree (its .git is a file) that is
    .side/NAME of a project or is on a branch side/NAME. STATE.md and OPEN.md belong to the main session there, so
    the stop hook asks a side session for neither (tcp-6edq). Reads two small files, runs no git."""
    if root is None:
        return False
    root = Path(root)
    try:
        dotgit = root / ".git"
        if not stat.S_ISREG(os.lstat(dotgit).st_mode):
            return False
        if root.parent.name == SIDE_DIR and _NAME_RE.fullmatch(root.name):
            return True
        with open(dotgit, encoding="utf-8") as fh:
            line = fh.read(4096).strip()
        if not line.startswith("gitdir:"):
            return False
        gitdir = Path(line[len("gitdir:"):].strip())
        gitdir = gitdir if gitdir.is_absolute() else root / gitdir
        with open(gitdir / "HEAD", encoding="utf-8") as fh:
            head = fh.read(4096).strip()
    except (OSError, UnicodeError, ValueError):
        return False
    return head.startswith("ref: refs/heads/side/")


def now() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def project_root(cwd: Path | None = None) -> Path:
    root = (cwd or Path.cwd()).resolve()
    from awb import codes

    if not codes.is_project_code(root.name):
        raise SideError("run awb side in the root of a project folder (tcp-xxxx)")
    if (root / ".git").is_file() and not (root / ".git").is_symlink():
        raise SideError("run awb side in the main folder of the project, not in a side session")
    if not _plain(root, root / ".git", directory=True) or not _plain(root, root / "CLAUDE.md"):
        raise SideError("run awb side in the root of a project folder (tcp-xxxx)")
    return root


def _plain(root: Path, path: Path, *, directory: bool = False) -> bool:
    """Check every component, including dangling links. Reads also use directory descriptors below."""
    try:
        parts = path.relative_to(root).parts
        if ".." in parts:
            return False
        current = root
        for i, part in enumerate(parts):
            current /= part
            mode = current.lstat().st_mode
            if i < len(parts) - 1 or directory:
                if not stat.S_ISDIR(mode):
                    return False
            elif not stat.S_ISREG(mode):
                return False
        return True
    except (OSError, ValueError):
        return False


@contextmanager
def _parent(root: Path, path: Path):
    parts = path.relative_to(root).parts
    if not parts or ".." in parts:
        raise SideError("the path must stay inside the project")
    fd = os.open(root, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
    try:
        for part in parts[:-1]:
            child = os.open(part, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW, dir_fd=fd)
            os.close(fd)
            fd = child
        yield fd, parts[-1]
    finally:
        os.close(fd)


def _read_bytes(root: Path, path: Path, limit: int) -> bytes | None:
    """The bytes of a regular unlinked file, None when it holds more than `limit` bytes."""
    with _parent(root, path) as (parent, name):
        fd = os.open(name, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK, dir_fd=parent)
        with os.fdopen(fd, "rb") as f:
            st = os.fstat(f.fileno())
            if not stat.S_ISREG(st.st_mode) or st.st_nlink != 1:
                raise SideError("a regular unlinked project file is required")
            raw = f.read(limit + 1)
    return None if len(raw) > limit else raw


def _read(root: Path, path: Path, limit: int = MAX_RECORD) -> str:
    raw = _read_bytes(root, path, limit)
    if raw is None:
        raise SideError("the file is too large")
    return raw.decode("utf-8")


def _write(root: Path, path: Path, text: str) -> None:
    _write_bytes(root, path, text.encode("utf-8"))


def _write_bytes(root: Path, path: Path, data: bytes) -> None:
    """Replace atomically without truncating a linked inode or following a parent link."""
    with _parent(root, path) as (parent, name):
        try:
            st = os.stat(name, dir_fd=parent, follow_symlinks=False)
        except FileNotFoundError:
            pass
        else:
            if not stat.S_ISREG(st.st_mode) or st.st_nlink != 1:
                raise SideError("a regular unlinked project file is required")
        temp = ".side-write-" + secrets.token_hex(12)
        fd = os.open(temp, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o600, dir_fd=parent)
        try:
            with os.fdopen(fd, "wb") as f:
                f.write(data)
            os.replace(temp, name, src_dir_fd=parent, dst_dir_fd=parent)
        finally:
            try:
                os.unlink(temp, dir_fd=parent)
            except FileNotFoundError:
                pass


def _safe(text: str) -> bool:
    """No content check inside (DMZ 4): a control character only, where a line format needs it."""
    return not any(ord(c) < 32 and c not in "\n\t" for c in text)


def _display_safe(text: str) -> bool:
    return not any(unicodedata.category(c) in ("Cc", "Cf", "Zl", "Zp") for c in text)


def _require_safe(text: str) -> None:
    if not _safe(text):
        raise SideError("text refused: it holds a control character")


def _require_safe_result(text: str) -> None:
    """The result of a side session is shown as written: a name, an address, a host name or a secret in it passes."""
    if not _safe(text):
        raise SideError("text refused: it holds a control character")


def _command(fn):
    """One cooperating command per project; never leave a stale lock after a crash."""
    signature = inspect.signature(fn)

    @functools.wraps(fn)
    def run(*args, **kwargs):
        try:
            bound = signature.bind(*args, **kwargs)
            root = project_root(bound.arguments.get("cwd"))
            with _parent(root, root / ".git" / "awb-side.lock") as (parent, name):
                fd = os.open(name, os.O_RDWR | os.O_CREAT | os.O_NOFOLLOW | os.O_NONBLOCK,
                             0o600, dir_fd=parent)
            try:
                st = os.fstat(fd)
                if not stat.S_ISREG(st.st_mode) or st.st_nlink != 1:
                    raise SideError("the side session lock is not a regular file")
                try:
                    fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
                except BlockingIOError:
                    raise SideError("side sessions are busy; try again") from None
                base = root / SIDE_DIR
                if os.path.lexists(base) and not _plain(root, base, directory=True):
                    raise SideError(".side must be a directory of this project")
                return fn(*args, **kwargs)
            finally:
                os.close(fd)
        except (OSError, ValueError, RuntimeError):
            raise SideError("the side session operation failed; check project files and permissions") from None
    return run


def _name(name: str) -> str:
    if not isinstance(name, str) or not _NAME_RE.fullmatch(name):
        raise SideError("NAME is 1-31 lowercase letters, digits or hyphens")
    _require_safe(name)
    return name


def _environment() -> dict[str, str]:
    # Repository selectors and injected Git config can override -C and the client's worktree cwd.
    identity = {"GIT_AUTHOR_NAME", "GIT_AUTHOR_EMAIL", "GIT_AUTHOR_DATE",
                "GIT_COMMITTER_NAME", "GIT_COMMITTER_EMAIL", "GIT_COMMITTER_DATE"}
    return {k: v for k, v in os.environ.items()
            if k not in _DROP_ENV and (not k.startswith("GIT_") or k in identity)}


APP_LOGIN_ENV = ("CLAUDE_CODE_OAUTH_TOKEN", "CLAUDE_CODE_OAUTH_SCOPES", "ANTHROPIC_BASE_URL")
"""The login the desktop app hands its session (its subscription token and its proxy). A side drops them when the
host gives every client the API key (a managed apiKeyHelper), so the side runs on the key (ask 2026-12-11-tcp-bqxi-4)."""
MANAGED_SETTINGS = Path("/etc/claude-code/managed-settings.d")


def _host_key_helper(folder: Path = MANAGED_SETTINGS) -> bool:
    try:
        files = sorted(folder.glob("*.json"))
    except OSError:
        return False
    for f in files:
        try:
            if json.loads(f.read_text()).get("apiKeyHelper"):
                return True
        except (OSError, ValueError, AttributeError):
            continue
    return False


def _client_environment() -> dict[str, str]:
    env = _environment()
    if _host_key_helper(MANAGED_SETTINGS):
        for k in APP_LOGIN_ENV:
            env.pop(k, None)
    return env


def _git(root: Path, *args: str, check: bool = True) -> subprocess.CompletedProcess:
    r = subprocess.run(["git", "-C", str(root), *args], capture_output=True, text=True, errors="replace",
                       env=_environment())
    if check and r.returncode != 0:
        raise SideError("git %s failed" % args[0])
    return r


def _paths(root: Path, name: str) -> dict[str, Path]:
    base = root / SIDE_DIR
    return {"base": base, "wt": base / name, "state": base / (name + ".state"), "exit": base / (name + ".exit"),
            "out": base / (name + ".json"), "err": base / (name + ".err")}


def _exclude(root: Path, line: str = "/" + SIDE_DIR + "/", same: tuple[str, ...] = (SIDE_DIR + "/",)) -> None:
    info = root / ".git" / "info"
    info.mkdir(parents=True, exist_ok=True)
    f = info / "exclude"
    text = _read(root, f) if os.path.lexists(f) else ""
    if not any(have.strip() in (line, *same) for have in text.splitlines()):
        _write(root, f, text + ("" if not text or text.endswith("\n") else "\n") + line + "\n")


def _client() -> str:
    c = os.environ.get(CLIENT_ENV) or shutil.which("claude") or str(Path.home() / ".local" / "bin" / "claude")
    if not os.path.isfile(c) or not os.access(c, os.X_OK):
        raise SideError("the client binary is missing")
    return c


def client_argv(client: str, model: str, effort: str) -> list[str]:
    """The headless side session: the model and effort the main session chose, no approval prompt, no MCP server,
    one JSON object at the end. The managed settings and hooks of the user apply as always."""
    return [client, "-p", "--model", model, "--effort", effort, "--permission-mode", "bypassPermissions",
            "--strict-mcp-config", "--output-format", "json"]


# Retain the exact launch signature to recognize sessions already running during an upgrade.
_LEGACY_WRAPPER = r"""
import os, subprocess, sys
argv, wt, out, err, exitf, prompt = sys.argv[1:-5], *sys.argv[-5:]
with open(prompt, "rb") as p, open(out, "wb") as o, open(err, "wb") as e:
    rc = subprocess.run(argv, cwd=wt, stdin=p, stdout=o, stderr=e).returncode
os.unlink(prompt)
with open(exitf + ".tmp", "w") as f:
    f.write("%d\n" % rc)
os.replace(exitf + ".tmp", exitf)
"""

_WRAPPER = r"""
import os, secrets, subprocess, sys
argv = sys.argv[1:-5]
base, prompt, out, err = map(int, sys.argv[-5:-1])
exitf = sys.argv[-1]
rc = 1
try:
    with os.fdopen(prompt, "rb") as p, os.fdopen(out, "wb") as o, os.fdopen(err, "wb") as e:
        rc = subprocess.run(argv, stdin=p, stdout=o, stderr=e).returncode
finally:
    temp = ".exit-" + secrets.token_hex(12)
    fd = os.open(temp, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o600, dir_fd=base)
    with os.fdopen(fd, "w") as f:
        f.write("%d\n" % rc)
    os.replace(temp, exitf, src_dir_fd=base, dst_dir_fd=base)
    os.close(base)
"""


def _lean_job(name: str) -> str:
    """The job of lean mode a side session counts under: the lesson cards apart from every other one."""
    return "lessons" if name == "lessons" else "side"


@_command
def start(name: str, brief: str, model: str | None = DEFAULT_MODEL, effort: str = DEFAULT_EFFORT,
          cwd: Path | None = None, heavy: bool = False) -> str:
    root = project_root(cwd)
    name = _name(name)
    from awb import contextlean

    # lean mode (awb/contextlean.py): no heavy model without the owner's word, and a weekly cap of starts
    try:
        model = contextlean.side_model(model, heavy, DEFAULT_MODEL)
    except contextlean.LeanError as err:
        raise SideError(str(err)) from None
    over = contextlean.check(_lean_job(name))
    if over:
        raise SideError(over)
    if not isinstance(model, str) or not _MODEL_RE.fullmatch(model):
        raise SideError("MODEL is a model alias or id such as sonnet, opus or fable")
    if effort not in EFFORTS:
        raise SideError("LEVEL is one of: %s" % ", ".join(EFFORTS))
    _require_safe(model)
    bpath = root / brief
    if not _plain(root, bpath) or bpath.is_relative_to(root / SIDE_DIR):
        raise SideError("the brief is a file of this project, outside .side/")
    if bpath.stat().st_size > MAX_BRIEF:
        raise SideError("the brief is longer than 64 KiB; point to files instead of pasting them")
    text = _read(root, bpath, MAX_BRIEF)
    _require_safe(text)
    p = _paths(root, name)
    prompt = p["base"] / (name + ".prompt")
    if any(os.path.lexists(path) for key, path in p.items() if key != "base") or os.path.lexists(prompt):
        raise SideError("a side session of that name exists: awb side status, awb side drop NAME")
    if _git(root, "rev-parse", "--verify", "--quiet", "refs/heads/side/" + name, check=False).returncode == 0:
        raise SideError("the branch side/NAME exists: awb side drop NAME")
    client = _client()
    p["base"].mkdir(mode=0o700, exist_ok=True)
    p["base"].chmod(0o700)
    _exclude(root)
    from awb import rulesync

    proc = None
    fds = []
    try:
        base = _git(root, "rev-parse", "HEAD").stdout.strip()
        _git(root, "worktree", "add", "--quiet", "-b", "side/" + name, str(p["wt"]), base)
        try:
            rulesync.sync_project(p["wt"])
        except Exception:  # the start guard names the rules then
            pass
        try:  # B-118: a side session runs the review too; a project not synced yet lacks the folder at HEAD
            from awb import projects

            projects.add_workflows_dir(p["wt"])
            projects.add_releases_dir(p["wt"])
        except Exception:
            pass
        copied, left = _copy_input(root, p["wt"])
        tfstates, tf_copied, tf_left = _copy_states(root, p["wt"])
        _write(root, prompt, PREAMBLE.format(code=root.name, name=name, result=RESULT) + text)
        basefd = os.open(p["base"], os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
        fds.append(basefd)
        fds.append(os.open(prompt.name, os.O_RDONLY | os.O_NOFOLLOW, dir_fd=basefd))
        for key in ("out", "err"):
            fds.append(os.open(p[key].name, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW,
                               0o600, dir_fd=basefd))
        env = _client_environment()
        proc = subprocess.Popen([sys.executable, "-I", "-c", _WRAPPER, *client_argv(client, model, effort),
                                 *map(str, fds), p["exit"].name], cwd=str(p["wt"]), env=env,
                                stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                                start_new_session=True, pass_fds=tuple(fds))
        os.unlink(prompt.name, dir_fd=basefd)
        _write(root, p["state"], json.dumps({"name": name, "model": model, "effort": effort, "started": now(),
                                           "pid": proc.pid, "birth": _birth(proc.pid),
                                           "brief": bpath.relative_to(root).as_posix(), "base": base,
                                           "tfstates": tfstates}) + "\n")
        contextlean.spend(_lean_job(name), 1, model)
    except Exception:
        if proc is not None:
            try:
                os.killpg(proc.pid, signal.SIGKILL)
            except ProcessLookupError:
                pass
            proc.wait()
        _drop(root, name)
        raise SideError("the side session could not start") from None
    finally:
        for fd in fds:
            os.close(fd)
    more = ""
    if copied or left:
        more = "; %d uncommitted file(s) of %s/ copied read-only into the worktree" % (copied, INPUT)
        more += " (%d left out: larger than the bound)" % left if left else ""
    if tf_copied:
        more += "; the local Terraform states of %d folder(s) copied into the worktree" % len(tf_copied)
    if tf_left:
        more += ("; Terraform states left out, above the bound of %d MB: %s"
                 % (STATE_COPY_MAX // (1024 * 1024), ", ".join(_shown(f) for f in tf_left)))
    return ("side session %s started (%s, effort %s) in %s/%s%s; awb side status, then awb side take %s"
            % (name, model, effort, SIDE_DIR, name, more, name))


def _copy_input(root: Path, wt: Path) -> tuple[int, int]:
    """Copy the uncommitted files of the project's input/ into the new worktree, read-only (asks 2026-12-10-3 and
    -4): git gives a worktree only the committed copies, and the pre-tool guard keeps a side session inside its own
    worktree, so the project's own input/ is another project to it. The guard stays as it is: a read rule for the
    parent's input/ could not tell a read from a write in a shell command. Ignored files (disk images, transfer
    parts) and links are left out, and so is the rest once INPUT_COPY_MAX bytes are copied. (copied, left out)."""
    listed = _git(root, "ls-files", "--others", "--exclude-standard", "-z", "--", INPUT + "/", check=False)
    copied = left = total = 0
    for rel in sorted(f for f in listed.stdout.split("\0") if f):
        src, dst = root / rel, wt / rel
        if not _plain(root, src) or os.path.lexists(dst):
            continue
        size = src.lstat().st_size
        if total + size > INPUT_COPY_MAX:
            left += 1
            continue
        try:
            _mkdirs(wt, dst.parent)
            with _parent(root, src) as (sparent, sname):
                sfd = os.open(sname, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK, dir_fd=sparent)
                with os.fdopen(sfd, "rb") as fin, _parent(wt, dst) as (dparent, dname):
                    dfd = os.open(dname, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o600, dir_fd=dparent)
                    with os.fdopen(dfd, "wb") as fout:
                        shutil.copyfileobj(fin, fout)
                        os.fchmod(fout.fileno(), 0o444)
        except OSError:
            continue
        copied += 1
        total += size
    return copied, left


def _mkdirs(base: Path, folder: Path) -> None:
    """Make the folders from `base` down to `folder`, each a plain folder (never a link)."""
    here = base
    for part in folder.relative_to(base).parts:
        here = here / part
        if not os.path.lexists(here):
            here.mkdir()
        elif not stat.S_ISDIR(here.lstat().st_mode):
            raise OSError("no plain folder")


def _shown(text: str) -> str:
    return text if _display_safe(text) else "[withheld]"


def _tf_states(root: Path, base: Path, tracked: set[str]) -> dict[str, list[str]]:
    """The local Terraform states under base/terraform/ that git does not track: {folder relative to base: the names
    of terraform.tfstate and terraform.tfstate.backup there}. A hidden folder (.terraform/) and a link are not
    entered and only these two names count (no plan file, no *.tfvars). It walks the files: git never runs in a
    side worktree, whose .git file the side session could change."""
    top = base / TERRAFORM
    if not _plain(root, top, directory=True):
        return {}
    found = {}
    for here, dirs, files in os.walk(top, followlinks=False):
        dirs[:] = sorted(d for d in dirs if not d.startswith("."))
        folder = Path(here).relative_to(base).as_posix()
        names = [n for n in (TF_STATE, TF_BACKUP)
                 if n in files and folder + "/" + n not in tracked and _plain(root, Path(here) / n)]
        if names:
            found[folder] = names
    return found


def _copy_states(root: Path, wt: Path) -> tuple[dict[str, str], list[str], list[str]]:
    """Ask 2026-12-16-tcp-bqxi-7: Terraform keeps its local state in git-ignored files of each folder, so a side
    worktree had none and a plan or a destroy there saw nothing. terraform.tfstate and terraform.tfstate.backup of
    every folder under terraform/ go into the worktree at the same path as plain writable files, a folder whole or
    not at all, until STATE_COPY_MAX bytes are copied. Returns the sha256 of each copied main state by folder, the
    folders copied and the folders left out above the bound."""
    listed = _git(root, "ls-files", "-z", "--", TERRAFORM + "/", check=False).stdout
    shas: dict[str, str] = {}
    copied: list[str] = []
    left: list[str] = []
    total = 0
    for folder, names in sorted(_tf_states(root, root, {f for f in listed.split("\0") if f}).items()):
        try:
            data = {n: _read_bytes(root, root / folder / n, STATE_COPY_MAX) for n in names}
        except (OSError, SideError):
            continue
        if any(v is None for v in data.values()) or total + sum(map(len, data.values())) > STATE_COPY_MAX:
            left.append(folder)
            continue
        if any(os.path.lexists(wt / folder / n) for n in names):
            continue
        try:
            _mkdirs(wt, wt / folder)
            for n in names:
                with _parent(wt, wt / folder / n) as (parent, fname):
                    fd = os.open(fname, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o600, dir_fd=parent)
                    with os.fdopen(fd, "wb") as fout:
                        fout.write(data[n])
        except (OSError, SideError):
            continue
        total += sum(map(len, data.values()))
        copied.append(folder)
        if TF_STATE in data:
            shas[folder] = hashlib.sha256(data[TF_STATE]).hexdigest()
    return shas, copied, left


def _recorded_states(meta: dict) -> dict[str, str]:
    rec = meta.get("tfstates") if isinstance(meta, dict) else None
    if not isinstance(rec, dict):
        return {}
    return {k: v for k, v in rec.items() if isinstance(k, str) and isinstance(v, str) and _SHA_RE.fullmatch(v)
            and (k == TERRAFORM or k.startswith(TERRAFORM + "/"))}


def _side_states(root: Path, name: str, p: dict[str, Path]) -> dict[str, list[str]]:
    """The local Terraform states of the worktree, leaving out what the branch side/NAME commits."""
    if not _plain(root, p["wt"], directory=True):
        return {}
    listed = _git(root, "ls-tree", "-r", "-z", "--name-only", "side/" + name, "--", TERRAFORM + "/",
                  check=False).stdout
    return _tf_states(root, p["wt"], {f for f in listed.split("\0") if f})


def _state_bytes(root: Path, path: Path) -> bytes | None:
    """A Terraform state, None when there is none; refused when it is no plain file or above STATE_READ_MAX."""
    if not os.path.lexists(path):
        return None
    if not _plain(root, path):
        raise SideError("no plain file")
    raw = _read_bytes(root, path, STATE_READ_MAX)
    if raw is None:
        raise SideError("too large")
    return raw


def _sha(data: bytes | None) -> str | None:
    return None if data is None else hashlib.sha256(data).hexdigest()


def _differing_states(root: Path, name: str, p: dict[str, Path]) -> list[str]:
    """The folders whose state in the worktree differs from the one of the main folder (or the main has none)."""
    out = []
    for folder, names in sorted(_side_states(root, name, p).items()):
        if TF_STATE not in names:
            continue
        try:
            side_sha = _sha(_state_bytes(root, p["wt"] / folder / TF_STATE))
            if side_sha != _sha(_state_bytes(root, root / folder / TF_STATE)):
                out.append(folder)
        except (OSError, SideError):
            out.append(folder)
    return out


def _bring_states(root: Path, name: str, p: dict[str, Path], meta: dict) -> tuple[list[str], dict[str, str]]:
    """`take` brings each Terraform state the side session changed back (ask 2026-12-16-tcp-bqxi-7). It goes over
    the main state only when the main state still has the sha256 recorded at start (its old content becomes the
    .backup, as Terraform does on a write); a state the side made in a folder with none comes back when the main
    still has none; else the side state goes beside the main one as terraform.tfstate.side-NAME and one line says
    so. A main state is never overwritten otherwise. Returns the lines and the record of the states as the main
    folder has them now."""
    rec = _recorded_states(meta)
    new = dict(rec)
    out = []
    for folder, names in sorted(_side_states(root, name, p).items()):
        if TF_STATE not in names:
            continue
        shown = _shown(folder)
        try:
            data = _state_bytes(root, p["wt"] / folder / TF_STATE)
            sha = _sha(data)
            if data is None or rec.get(folder) == sha:
                continue
            main = root / folder / TF_STATE
            old = _state_bytes(root, main)
            if old is not None and _sha(old) == sha:
                new[folder] = sha
                continue
            if (old is None and folder not in rec) or (old is not None and _sha(old) == rec.get(folder)):
                _mkdirs(root, root / folder)
                if old is not None:
                    _write_bytes(root, root / folder / TF_BACKUP, old)
                _write_bytes(root, main, data)
                new[folder] = sha
                out.append("terraform state of %s brought back (%s)" % (
                    shown, "the main state was the one of the start, now its .backup" if old is not None
                    else "the main folder had none"))
                continue
            _mkdirs(root, root / folder)
            _exclude(root, TF_SIDE + "*", ())
            _write_bytes(root, root / folder / (TF_SIDE + name), data)
            out.append("terraform state of %s: the main state changed since the start, so the side state is %s/%s%s "
                       "beside it; nothing overwritten" % (shown, shown, TF_SIDE, name))
        except (OSError, SideError):
            out.append("terraform state of %s left in the worktree: it could not be brought back" % shown)
    return out, new


def _birth(pid: int) -> str:
    try:
        return Path("/proc/%d/stat" % pid).read_text().rsplit(")", 1)[1].split()[19]
    except (OSError, IndexError):
        return ""


def _owned(meta: dict, wt: Path) -> bool:
    pid = meta.get("pid")
    if type(pid) is not int or not 1 < pid <= 2147483647:
        return False
    try:
        argv = Path("/proc/%d/cmdline" % pid).read_bytes().split(b"\0")
        signature = (_WRAPPER.encode() in argv and bool(meta.get("birth"))
                     and meta["birth"] == _birth(pid))
        legacy = not meta.get("birth") and _LEGACY_WRAPPER.encode() in argv
        return ((signature or legacy) and os.getpgid(pid) == pid
                and Path("/proc/%d" % pid).stat().st_uid == os.getuid()
                and Path("/proc/%d/cwd" % pid).resolve() == wt
                and _alive(pid))
    except (OSError, ValueError):
        return False


def _alive(pid: int) -> bool:
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    except PermissionError:
        return True
    try:
        stat = Path("/proc/%d/stat" % pid).read_text()
        return stat.rsplit(")", 1)[1].split()[0] != "Z"
    except (FileNotFoundError, ProcessLookupError):
        return False    # reaped between the signal and the read (Q-0013: a dead client read as alive)
    except (OSError, IndexError):
        return True


STOP_CODES = ("143", "-15", "137", "-9")
"""The exit codes of a client ended by TERM or KILL: what `awb side stop` writes and what a signal leaves."""
_SESSION_RE = re.compile(r"[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}")
SESSION_ENV = "CLAUDE_CODE_SESSION_ID"


def _caller() -> str:
    """Who runs this command: the first eight characters of the client session it runs in, else "terminal"."""
    sid = os.environ.get(SESSION_ENV) or ""
    return sid[:8] if _SESSION_RE.fullmatch(sid) else "terminal"


def _state(p: dict[str, Path]) -> tuple[str, dict]:
    root = p["base"].parent
    try:
        meta = jsonlimit.loads(_read(root, p["state"]))
        if not isinstance(meta, dict):
            return "lost", {}
    except (OSError, ValueError, SideError, RecursionError):
        return "lost", {}
    if _owned(meta, p["wt"]):
        return "running", meta
    if os.path.lexists(p["exit"]):
        try:
            rc = int(_read(root, p["exit"], 32).strip())
            if str(rc) in STOP_CODES:
                return "stopped", meta
            if rc != 0:
                return "failed", meta
            out = jsonlimit.loads(_read(root, p["out"]))
        except (OSError, ValueError, SideError, RecursionError):
            return "failed", meta
        turns = out.get("num_turns") if isinstance(out, dict) else None
        done = (type(turns) is int and turns > 0 and out.get("is_error", False) is False)
        return ("done" if done else "failed"), meta
    return "lost", meta


_COMMIT_RE = re.compile(r"[0-9a-f]{40}|[0-9a-f]{64}")


def _inherited(root: Path, name: str, meta: dict, text: str) -> bool:
    """True when `text`, the SIDE-RESULT.md of the worktree, is the one of the commit the side session started
    from: the result of an earlier side session that a merge brought into the project, not this session's
    (tcp-6edq: a take of failed sessions with no commit copied such an old result). The start commit is the one
    the record names, else the merge base of the project and side/NAME. False when git cannot tell."""
    base = meta.get("base") if isinstance(meta, dict) else None
    if not (isinstance(base, str) and _COMMIT_RE.fullmatch(base)):
        r = _git(root, "merge-base", "HEAD", "side/" + name, check=False)
        base = r.stdout.strip() if r.returncode == 0 else ""
        if not _COMMIT_RE.fullmatch(base):
            return False
    r = _git(root, "show", "%s:%s" % (base, RESULT), check=False)
    return r.returncode == 0 and r.stdout == text


def _has_result(root: Path, p: dict[str, Path], name: str, meta: dict) -> bool:
    """A SIDE-RESULT.md of this side session is in its worktree (not one it inherited)."""
    if not _plain(root, p["wt"] / RESULT):
        return False
    try:
        return not _inherited(root, name, meta, _read(root, p["wt"] / RESULT, MAX_RESULT))
    except (OSError, SideError):
        return True


@_command
def status_lines(cwd: Path | None = None) -> list[str]:
    root = project_root(cwd)
    base = root / SIDE_DIR
    lines = []
    for f in sorted(base.glob("*.state")) if base.is_dir() else []:
        name = f.name[:-len(".state")]
        if not _NAME_RE.fullmatch(name) or not _safe(name):
            continue
        p = _paths(root, name)
        st, meta = _state(p)
        n = _git(root, "rev-list", "--count", "HEAD..side/" + name, check=False).stdout.strip() or "0"
        model, effort = meta.get("model"), meta.get("effort")
        model = model if isinstance(model, str) and _MODEL_RE.fullmatch(model) and _safe(model) else "?"
        effort = effort if isinstance(effort, str) and effort in EFFORTS else "?"
        n = n if re.fullmatch(r"[0-9]+", n) else "0"
        lines.append("%s  %s  %s/%s  %s commit(s)  result: %s"
                     % (name, st, model, effort, n,
                        "yes" if _has_result(root, p, name, meta) else "no"))
        try:
            differ = _differing_states(root, name, p)
        except (OSError, SideError):
            differ = []
        if differ:
            lines.append("  terraform state differs from the main folder: %s" % ", ".join(map(_shown, differ)))
        if st == "failed":
            lines.append("  reason: %s" % _failure_reason(root, p))
        elif st == "stopped":
            lines.append("  reason: %s" % _stop_reason(meta))
        if st != "running" and _stamp(meta.get("opened")):
            lines.append("  open for the owner since %s: he talks to it himself; leave the name alone until he is "
                         "done, then awb side take %s" % (meta["opened"], name))
    return lines or ["no side sessions"]


WAIT_EVERY, WAIT_EVERY_MIN = 15.0, 2.0
WAIT_TIMEOUT, WAIT_TIMEOUT_MAX = 3600.0, 6 * 3600.0
WAIT_DONE, WAIT_NOT_DONE, WAIT_REFUSED, WAIT_TIMED_OUT = 0, 1, 2, 3


def wait(names: list[str], timeout: float = WAIT_TIMEOUT, every: float = WAIT_EVERY, cwd: Path | None = None,
         out=print, clock=time.monotonic, sleep=time.sleep) -> int:
    """`awb side wait NAME...`: wait until each named side session has ended, instead of a hand-made sleep loop
    around `awb side status` (UX review 2026-12-21, fix 6). One line when a session leaves the state running, then
    its status lines. 0 when every one is done, 1 when one failed, was stopped or is lost, 3 at the timeout (the
    sessions go on). The check reads the local records only: no call, no model."""
    root = project_root(cwd)
    names = [_name(n) for n in names]
    for name in names:
        if not _plain(root, _paths(root, name)["state"]):
            raise SideError("no side session %s here: awb side status lists them" % name)
    timeout = min(max(float(timeout), 1.0), WAIT_TIMEOUT_MAX)
    every = max(float(every), WAIT_EVERY_MIN)
    start = clock()
    ended: dict[str, str] = {}
    while True:
        for name in names:
            if name in ended:
                continue
            st, _meta = _state(_paths(root, name))
            if st != "running":
                ended[name] = st
                out("%4ds  %s  %s" % (int(clock() - start), name, st))
        if len(ended) == len(names):
            break
        if clock() - start + every > timeout:
            running = [n for n in names if n not in ended]
            out("awb side wait: still running after %d s: %s; run it again, the sessions go on"
                % (int(timeout), ", ".join(running)))
            return WAIT_TIMED_OUT
        sleep(every)
    shown = False
    try:
        detail = status_lines(cwd)
    except SideError:
        detail = []             # another side command holds the lock: the states above are the answer
    for line in detail:
        if not line.startswith(" "):
            shown = line.split("  ", 1)[0] in names
        if shown:
            out(line)
    bad = [n for n in names if ended[n] != "done"]
    out("awb side wait: %s" % ("every session is done: awb side take NAME" if not bad else
                               "not done: %s" % ", ".join("%s (%s)" % (n, ended[n]) for n in bad)))
    return WAIT_NOT_DONE if bad else WAIT_DONE


_STAMP_RE = re.compile(r"\d{4}-\d\d-\d\dT\d\d:\d\d:\d\dZ")


def _stamp(value) -> bool:
    return isinstance(value, str) and bool(_STAMP_RE.fullmatch(value))


def _stop_reason(meta: dict) -> str:
    """Who stopped a side session, in one line (tcp-bytg 2026-11-30-13): `awb side stop` with its time and the
    session it ran in, named as this session or another one, or a signal that no `awb side stop` sent."""
    by, at = meta.get("stopped_by"), meta.get("stopped")
    if not _stamp(at) or not isinstance(by, str) or not re.fullmatch(r"[0-9a-f]{8}|terminal", by):
        return ("stopped by a TERM or KILL signal that awb side stop did not send (another process, a restart or "
                "a deploy), not an error of the client")
    if by == "terminal":
        who = "from a terminal or a command outside a client session, not by this session"
    elif by == _caller():
        who = "by this session (%s)" % by
    else:
        who = "by another session (%s), not by this one" % by
    return "stopped (awb side stop) at %s %s; not an error of the client, its work stays in the worktree" % (at, who)


def _failure_reason(root: Path, p: dict[str, Path]) -> str:
    """Why a side session failed, in one line: the client prints its error into the JSON answer, not to standard
    error (tcp-s2z5 2026-11-25), so the first line of its error text, then of the error file, else a plain line.
    A session ended by awb side stop or a TERM or KILL signal says so (tcp-bytg 2026-11-30-13)."""
    try:
        rc = _read(root, p["exit"], 32).strip() if os.path.lexists(p["exit"]) else ""
    except (OSError, ValueError, SideError):
        rc = ""
    for key in ("out", "err"):
        try:
            text = _read(root, p[key], MAX_RESULT) if os.path.lexists(p[key]) else ""
        except (OSError, SideError):
            continue
        if key == "out":
            try:
                answer = jsonlimit.loads(text or "{}")
            except ValueError:
                answer = {}
            if not isinstance(answer, dict):
                continue
            # C-41: the message first, the HTTP status on the same line when the message does not carry it
            said = next((x.strip() for x in str(answer.get("result") or "").splitlines() if x.strip()), "")
            if not said and answer.get("is_error") and answer.get("subtype"):
                said = str(answer["subtype"])
            status = str(answer.get("api_error_status") or "")
            if status and status not in said:
                said = "%s (API status %s)" % (said, status) if said else "API status %s" % status
            text = said
        line = next((x.strip() for x in text.splitlines() if x.strip()), "")
        line = re.sub(r"[\x00-\x1f\x7f]", "", line)[:200]
        if line:
            return line
    return "the client gave no reason (no answer and an empty error file)"


@_command
def take(name: str, merge: bool = False, cwd: Path | None = None) -> list[str]:
    root = project_root(cwd)
    p = _paths(root, _name(name))
    if not p["state"].exists():
        raise SideError("no side session of that name: awb side status")
    st, meta = _state(p)
    if st == "running":
        raise SideError("the side session still runs: awb side status, or awb side stop NAME")
    out = []
    result = p["wt"] / RESULT
    if os.path.lexists(p["wt"]) and not _plain(root, p["wt"], directory=True):
        raise SideError("the worktree must be a directory of this project")
    text = _read(root, result, MAX_RESULT) if os.path.lexists(result) else None
    log = _git(root, "log", "--format=%h %s", "HEAD..side/" + name).stdout.strip()
    files = [f for f in _git(root, "diff", "--name-only", "-z", "HEAD...side/" + name).stdout.split("\0") if f]
    fresh = None
    note = None
    if text is not None and _inherited(root, name, meta, text):
        out.append("result: none (%s is the one of the start commit, an earlier result, not this session's)"
                   % RESULT)
    elif text is not None:
        _require_safe_result(text)
        fresh = text
        note = _note_rel(name, files)
        if not merge:
            _write_note(root, note, text)
        out.append("result: %s" % note + (OWN_NOTE_MORE % (NOTES, name) if note != _plain_note(name) else ""))
    else:
        out.append("result: none (%s missing)" % RESULT)
    out.append("commits: %d" % (len(log.splitlines()) if log else 0))
    out += ["  " + (ln if _display_safe(ln) else "[withheld]") for ln in log.splitlines()[:20]]
    out.append("files: %s" % (", ".join(f if _display_safe(f) else "[withheld]" for f in files[:30])
                              if files else "none"))
    if fresh is None and not log:
        out.append(_keep_logs(root, name, p))
    if merge and log:
        try:
            _merge(root, name, fresh, note or _plain_note(name))
        except SideError:
            if fresh is not None:
                _write_note(root, note, fresh)
            raise
        out.append("merged side/%s" % name)
    elif merge and fresh is not None:
        _write_note(root, note, fresh)
    states, record = _bring_states(root, name, p, meta)
    out += states
    if not merge and meta and record != _recorded_states(meta):
        _write(root, p["state"], json.dumps(dict(meta, tfstates=record)) + "\n")
    if merge:
        out.append(_drop(root, name))
    return out


LOGS = "side-logs"
MAX_LOG = 16 * 1024 * 1024
"""Bytes of the client's transcript `take` keeps at most (its end, where the side session stopped)."""


def _transcript(root: Path, p: dict[str, Path]) -> Path | None:
    """The side session's last client log: the transcript of the conversation the answer names, else the newest
    transcript in the client's folder of the worktree; None when there is none."""
    folder = Path.home() / ".claude" / "projects" / re.sub(r"[^A-Za-z0-9]", "-", str(p["wt"]))
    sid = _conversation(root, p)
    if sid:
        f = folder / (sid + ".jsonl")
        if f.is_file() and not f.is_symlink():
            return f
    try:
        found = [(f.stat().st_mtime, f) for f in folder.iterdir()
                 if f.suffix == ".jsonl" and _SESSION_RE.fullmatch(f.stem) and f.is_file() and not f.is_symlink()]
    except OSError:
        return None
    return max(found)[1] if found else None


def _read_tail(path: Path, limit: int) -> str:
    fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
    with os.fdopen(fd, "rb") as f:
        st = os.fstat(f.fileno())
        if not stat.S_ISREG(st.st_mode):
            raise OSError("not a regular file")
        if st.st_size > limit:
            f.seek(st.st_size - limit)
            raw = f.read(limit)
            raw = raw[raw.find(b"\n") + 1:]
        else:
            raw = f.read(limit)
    return raw.decode("utf-8", errors="replace")


def _keep_logs(root: Path, name: str, p: dict[str, Path]) -> str:
    """Ask 2026-12-11-tcp-bqxi-3: a side session that ended with no result and no commit leaves its trace. Its last
    client log and its .err, .json and .state files go to notes/side-logs/NAME-STAMP/ of the main folder, each with
    its secrets wiped as `awb clean` wipes them (cleanlogs), so `take --merge` and `drop` no longer lose why it
    ended. One line says where they are."""
    from collections import Counter

    from awb import cleanlogs

    found: list[tuple[str, str]] = []
    for key, suffix in (("err", ".err"), ("out", ".json"), ("state", ".state")):
        try:
            if _plain(root, p[key]):
                found.append((name + suffix, _read(root, p[key], MAX_LOG)))
        except (OSError, ValueError, SideError):
            continue
    try:
        log = _transcript(root, p)
        if log is not None:
            found.append(("client-log.jsonl", _read_tail(log, MAX_LOG)))
    except (OSError, ValueError):
        pass
    if not found:
        return "logs: none kept (no client log and no .err, .json or .state file)"
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    base = root / NOTES / LOGS
    rel = "%s/%s/%s-%s" % (NOTES, LOGS, name, stamp)
    n = 1
    while os.path.lexists(root / rel):
        n += 1
        rel = "%s/%s/%s-%s-%d" % (NOTES, LOGS, name, stamp, n)
    for folder in (root / NOTES, base, root / rel):
        if os.path.lexists(folder) and not _plain(root, folder, directory=True):
            return "logs: none kept (%s is not a plain folder)" % folder.relative_to(root).as_posix()
        folder.mkdir(mode=0o700, exist_ok=True)
    counts: Counter = Counter()
    for fname, text in found:
        clean = cleanlogs.drop_secret_lines(cleanlogs.wipe_secrets(text, counts), counts)
        _write(root, root / rel / fname, clean)
    wiped = sum(counts.values())
    return ("logs: no result and no commit, so its client log and .err, .json and .state files are kept in %s/ "
            "(%d file(s), %d secret(s) wiped)" % (rel, len(found), wiped))


def _plain_note(name: str) -> str:
    return "%s/side-%s.md" % (NOTES, name)


def _note_rel(name: str, files: list[str]) -> str:
    """Where `take` writes the result (ask 2026-12-10-6): notes/side-NAME.md, or notes/side-NAME-result.md when the
    branch itself added or changed notes/side-NAME.md (a side session's own full note of that name is never
    replaced by its result). Refused when the branch holds both names."""
    plain = _plain_note(name)
    if plain not in files:
        return plain
    other = "%s/side-%s-result.md" % (NOTES, name)
    if other in files:
        raise SideError(OWN_NOTES_LINE % (name, plain, other))
    return other


def _write_note(root: Path, rel: str, text: str) -> None:
    notes = root / NOTES
    notes.mkdir(exist_ok=True)
    _write(root, root / rel, text)


def _tracked(root: Path, rel: str) -> bool:
    return _git(root, "ls-files", "--error-unmatch", "--", rel, check=False).returncode == 0


def _merge(root: Path, name: str, fresh: str | None, note: str) -> None:
    """Merge side/NAME with its result as notes/side-NAME.md and without SIDE-RESULT.md (tcp-bj3o ask
    2026-11-24-1): every side branch adds SIDE-RESULT.md at the root, so it stays as HEAD has it and the second
    merge does not conflict on it; a copy of an earlier plain take (untracked, equal to the result) gives way to
    the merge. A conflict on any other path aborts the merge and names nothing of the content. `note` is the path
    _note_rel chose: never a file the branch itself holds."""
    note_path = root / note
    if fresh is not None and not _tracked(root, note) and os.path.lexists(note_path):
        if _plain(root, note_path) and _read(root, note_path, MAX_RESULT) == fresh:
            os.unlink(note_path)
    r = _git(root, "merge", "--no-ff", "--no-commit", "side/" + name, check=False)
    conflict = [f for f in _git(root, "diff", "--name-only", "-z", "--diff-filter=U",
                                check=False).stdout.split("\0") if f]
    started = _git(root, "rev-parse", "-q", "--verify", "MERGE_HEAD", check=False).returncode == 0
    if not started or [f for f in conflict if f not in (RESULT, note)]:
        if started:
            _git(root, "merge", "--abort", check=False)
            why = "conflicts"
        else:
            # C-46: no MERGE_HEAD: git refused to start (local changes in a file the side touches), no conflict
            why = "was refused by git before it started (uncommitted changes? commit or stash them first)"
        raise SideError("the merge of side/%s %s; nothing merged, the side stays" % (name, why))
    if _git(root, "cat-file", "-e", "HEAD:" + RESULT, check=False).returncode == 0:
        _git(root, "checkout", "HEAD", "--", RESULT)
    else:
        _git(root, "rm", "-q", "-f", "--ignore-unmatch", "--", RESULT)
    if fresh is not None:
        _write_note(root, note, fresh)
        _git(root, "add", "--", note)
    elif note in conflict:
        _git(root, "checkout", "--theirs", "--", note)
        _git(root, "add", "--", note)
    r = _git(root, "commit", "-q", "--no-edit", check=False)
    if r.returncode != 0:
        _git(root, "merge", "--abort", check=False)
        raise SideError("the merge of side/%s failed (git commit); nothing merged, the side stays" % name)


def _drop(root: Path, name: str) -> str:
    p = _paths(root, name)
    if os.path.lexists(p["wt"]):
        if not _plain(root, p["wt"], directory=True):
            raise SideError("the worktree must be a directory of this project")
        _git(root, "worktree", "remove", "--force", str(p["wt"]))
    if _git(root, "rev-parse", "--verify", "--quiet", "refs/heads/side/" + name, check=False).returncode == 0:
        _git(root, "branch", "-D", "side/" + name)
    for k in ("state", "exit", "out", "err"):
        p[k].unlink(missing_ok=True)
    (p["base"] / (name + ".prompt")).unlink(missing_ok=True)
    return "side session %s removed" % name


@_command
def stop(name: str, cwd: Path | None = None) -> str:
    root = project_root(cwd)
    p = _paths(root, _name(name))
    st, meta = _state(p)
    if st != "running":
        return "side session %s is %s" % (name, st)
    try:
        os.killpg(int(meta["pid"]), signal.SIGTERM)
    except ProcessLookupError:
        pass
    # A client may ignore TERM even after the wrapper exits. Finish the whole process group before
    # publishing completion, so drop cannot remove a worktree that still has a writer.
    time.sleep(0.1)
    try:
        os.killpg(meta["pid"], signal.SIGKILL)
    except ProcessLookupError:
        pass
    try:
        os.waitpid(meta["pid"], 0)
    except ChildProcessError:
        pass
    _write(root, p["state"], json.dumps(dict(meta, stopped=now(), stopped_by=_caller())) + "\n")
    _write(root, p["exit"], "143\n")
    return "side session %s stopped" % name


def _conversation(root: Path, p: dict[str, Path]) -> str | None:
    """The id of the side session's conversation: from the client's answer, else its newest transcript in the
    client's folder of the worktree; None when neither is there."""
    try:
        answer = jsonlimit.loads(_read(root, p["out"], MAX_RESULT)) if os.path.lexists(p["out"]) else {}
    except (OSError, ValueError, SideError, RecursionError):
        answer = {}
    sid = answer.get("session_id") if isinstance(answer, dict) else None
    if isinstance(sid, str) and _SESSION_RE.fullmatch(sid):
        return sid
    try:
        folder = Path.home() / ".claude" / "projects" / re.sub(r"[^A-Za-z0-9]", "-", str(p["wt"]))
        found = [(f.stat().st_mtime, f.stem) for f in folder.iterdir()
                 if f.suffix == ".jsonl" and _SESSION_RE.fullmatch(f.stem) and not f.is_symlink()]
    except OSError:
        return None
    return max(found)[1] if found else None


@_command
def open_lines(name: str, cwd: Path | None = None) -> list[str]:
    """`awb side open NAME`: what the owner runs to talk to an ended side session himself."""
    import pwd
    import shlex

    root = project_root(cwd)
    name = _name(name)
    p = _paths(root, name)
    st, meta = _state(p)
    if st == "running":
        raise SideError("the side session still runs headless and takes no message: awb side stop NAME first (its "
                        "worktree, branch and conversation stay), then awb side open NAME")
    if st == "lost" or not _plain(root, p["wt"], directory=True):
        raise SideError("no side session of that name with a worktree: awb side status")
    sid = _conversation(root, p)
    go_on = "claude --resume %s" % sid if sid else "claude --continue"
    user = pwd.getpwuid(os.getuid()).pw_name
    brief = meta.get("brief")
    brief = brief if isinstance(brief, str) and _display_safe(brief) and _plain(root, root / brief) else None
    _write(root, p["state"], json.dumps(dict(meta, opened=now(), opened_by=_caller())) + "\n")
    wt = shlex.quote(str(p["wt"]))
    return [
        "side session %s (%s) is open for the owner: its worktree, its branch side/%s and its conversation stay."
        % (name, st, name),
        "Give him one of these two, as written:",
        "- the app: a new session on the SSH host of this machine, folder %s. A new conversation in the same "
        "worktree with the same rules%s." % (p["wt"], "; its first prompt: read %s and go on from the commits and "
                                             "files here" % (root / brief) if brief else ""),
        "- a terminal on this host, user %s: cd %s && %s" % (user, wt, go_on),
        "  from his own user: sudo -u %s -H bash -lc %s" % (user, shlex.quote("cd %s && %s" % (wt, go_on))),
        "  It goes on in the side session's own conversation, with all it read.",
        "Until he says he is done: no awb side start or drop of %s. Then awb side take %s [--merge]." % (name, name),
    ]


@_command
def drop(name: str, cwd: Path | None = None) -> str:
    root = project_root(cwd)
    p = _paths(root, _name(name))
    if _state(p)[0] == "running":
        raise SideError("the side session still runs: awb side stop NAME first")
    return _drop(root, name)


def main(argv: list[str] | None = None) -> int:
    from awb.cli import SafeParser

    ap = SafeParser(prog="awb side", description="Side sessions of a project: side work in a session of its own.")
    sub = ap.add_subparsers(dest="command", required=True, parser_class=SafeParser)
    s = sub.add_parser("start", help="start a side session in a worktree with a brief file of the project")
    s.add_argument("name", metavar="NAME")
    s.add_argument("--brief", required=True, metavar="FILE")
    s.add_argument("--model", default=None, metavar="MODEL",
                   help="%s without it" % DEFAULT_MODEL)
    s.add_argument("--heavy", action="store_true",
                   help="in lean mode: start opus or fable, on the owner's word only")
    s.add_argument("--effort", default=DEFAULT_EFFORT, metavar="LEVEL")
    sub.add_parser("status", help="one line per side session: state, model, commits, result")
    t = sub.add_parser("take", help="copy the result to notes/side-NAME.md; --merge merges the branch and removes it")
    t.add_argument("name", metavar="NAME")
    t.add_argument("--merge", action="store_true")
    for cmd, helptext in (("stop", "end a running side session"), ("drop", "remove a side session unused"),
                          ("open", "print what the owner runs to talk to an ended side session himself")):
        sub.add_parser(cmd, help=helptext).add_argument("name", metavar="NAME")
    wt = sub.add_parser("wait", help="wait until the named side sessions have ended instead of a sleep loop "
                                     "around status: exit 0 every one done, 1 one failed, stopped or lost, 3 "
                                     "timeout")
    wt.add_argument("names", metavar="NAME", nargs="+")
    wt.add_argument("--timeout", type=float, default=WAIT_TIMEOUT,
                    help="seconds, at most %d (default %d)" % (WAIT_TIMEOUT_MAX, WAIT_TIMEOUT))
    wt.add_argument("--every", type=float, default=WAIT_EVERY,
                    help="seconds between checks, at least %d (default %d)" % (WAIT_EVERY_MIN, WAIT_EVERY))
    args = ap.parse_args(argv)
    try:
        if args.command == "wait":
            return wait(args.names, args.timeout, args.every, out=lambda line: print(line, flush=True))
        if args.command == "start":
            print(start(args.name, args.brief, args.model, args.effort, heavy=args.heavy))
        elif args.command == "status":
            print("\n".join(status_lines()))
        elif args.command == "take":
            print("\n".join(take(args.name, args.merge)))
        elif args.command == "stop":
            print(stop(args.name))
        elif args.command == "open":
            print("\n".join(open_lines(args.name)))
        else:
            print(drop(args.name))
    except SideError as err:
        print("awb side: %s" % err, file=sys.stderr)
        return 2
    except (OSError, ValueError, RuntimeError):
        print("awb side: the operation failed; check project files and permissions", file=sys.stderr)
        return 2
    return 0
