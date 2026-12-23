"""What runs inside the build user's units: `awb build unit prepare|rekey|handover|rebase|suite|clean|outdir`.

A part of the build runner (awb/buildrun.py, F1 step 6). These helpers run as the build user and never as the owner
(`unit_allowed`); they import nothing of the runner. They make the task home with the login or the model key and the
clone of main from the bundle on stdin, hand the branch back as a bundle, rebase it, run the suite on an export (the
junit outcomes, the one rerun of failed nodes) and clean up.
"""
from __future__ import annotations

import contextlib
import json
import os
import re
import shutil
import stat
import subprocess
import sys
import tarfile
import tempfile
import time
import xml.etree.ElementTree as ET
from pathlib import Path

from awb import build, config
from awb import jsonlimit


# --------------------------------------------------------------------------- the fixed values

HOOKS_BUILD = "/opt/tcp-awb/src/hooks-build"
KEY_IN_HOME = ".config/awb-build/model.key"
"""Where the prepare unit puts the model key in the task home (build_model = key); the template's settings read it
with apiKeyHelper. The home and the key go when the task closes."""
LOGIN_IN_HOME = ".claude/.credentials.json"
"""The client's login (build_model = login, D-S7 changed): his subscription login lies in the build user's own home
<build_root>/home/.claude/; the prepare unit copies it into the task home (600) and the clean unit removes it with
the home, after a newer token of the task went back. The owner never reads it and it never enters runs/."""
LOGIN_MAX = 64 << 10
LOGIN_ACCOUNT = "subscriptionType"
"""The field of the login (`claudeAiOauth`) that names what the login belongs to, the only one of that kind in the
file (review of 2026-10-13, B7): a login of the task goes back to the build user's home only when it names the same
value as the login there, and a login without the field never does. A task that writes a login of its own, with a
far-future expiresAt, keeps the build user's login where it was."""
LOGIN_IDENTITY = ("accountUuid", "organizationUuid")
"""Fields of `claudeAiOauth` that name one account, not a plan (review of 2026-10-20, K8): when the login in the build
user's home has one of them the task's login must hold the same value."""
LOGIN_TOKEN_FIELDS = ("accessToken", "refreshToken", "expiresAt")
LOGIN_EXPIRY_STEP_MS = 48 * 3600 * 1000
"""The most a refresh moves expiresAt ahead of the login it replaces (K8); a later one is not a refresh."""
LOGIN_KEPT = 6
"""Exit of the clean unit when a login of the task was not copied back for its account (the home went all the same);
the runner puts LOGIN_KEPT_LINE into the run's result."""
LOGIN_KEPT_LINE = "- login: the task's login names another account or none and was not copied back; the build user's stays"
MODELS = ("login", "key")
FAULT_SECONDS = 600         # every thread's stack when one test takes ten minutes
RERUN_MAX = 20              # A7: more failed nodes than this get no rerun, a broad failure is no flake
SUITE_WORKERS = 8
"""Q-0013: the whole suite (no tokens) runs as one pytest per test file, SUITE_WORKERS at a time from one queue,
each worker with a HOME and a TMPDIR of its own; the junit files are merged into one. One process for the whole
suite took 26 to 29 minutes against the clock of 30."""
SUITE_SOLO = (b"ProcessPoolExecutor", b"multiprocessing")
"""A test file whose text names one of these starts a pool of its own, sized to the cores: it runs alone before the
queue (test_self_clean took 88 s alone and more than its 120 s limit next to three other files, then hung in the
pool's shutdown)."""
SUITE_WALLCLOCK = b"pytest.mark.wallclock"
"""Q-0028: a test that asserts a wall-clock bound carries @pytest.mark.wallclock. In a file whose text names the
marker those tests run alone before the queue (`-m wallclock`) and the rest of the file runs in the queue
(`-m "not wallclock"`): a bound of 30 s took 32.7 s next to three other files (C-314), and a whole file alone would
cost its whole time in series."""
SUITE_LANE = b"pytest.mark.lane"
"""Suite speed (2026-12-22): a wall-clock test that takes minutes against a bound of about twice its time alone
carries @pytest.mark.lane next to @pytest.mark.wallclock. One such test held the alone runs for five of the
fourteen minutes of a check with seven of eight cores idle. The marked tests of all files run in one pytest of their
own (`-m "wallclock and lane"`), started with the alone runs and beside them, and the queue keeps LANE_SPARE of its
workers idle until that pytest has ended: the test never runs next to a full queue. Every other wall-clock test
runs alone as before (`-m "wallclock and not lane"`)."""
LANE_SPARE = 2
CHANGED_ARG = "--awb-changed="
"""Changed tests first (UX review 2026-12-18): the runner names the paths a check changed as `--awb-changed=PATH`
after the interpreter. The test files among them, the test files named after a changed module and the ones that
import it (first_files, FIRST_MAX at most) run before every other file, their alone runs first, and FIRST_FILE in
the out folder says how they ended while the rest still runs: at the first of them that is red, and again when all
of them ran. Every file still runs and the whole suite decides."""
FIRST_MAX = 40
FIRST_FILE = "first.json"
SUITE_PYCACHE = "pyc"
"""Suite speed (2026-11-28): before the alone runs the bytecode of the interpreter's own paths and of the export goes
into this folder of the suite's tmp, beside the tree and never inside it (WARM_SECONDS at most), and every pytest of
the suite reads it with `-X pycache_prefix` and `-B` (a suite of WARM_MIN_FILES or more): each of the 480
processes compiled the awb package and its test module from source again. The tree is never written and a run without the folder still passes, only slower."""
WARM_SECONDS = 300
WARM_MIN_FILES = 2 * SUITE_WORKERS
"""The warm pass costs about as much as one start of each of its parts: a suite of fewer test files than this (the
planted suites of the tests) skips it and compiles from source as before."""
FILE_SECONDS = 1200
"""The clock of one test file in the whole suite: a file that hangs is an error case after 20 minutes and the other
files still report."""
LOG_MAX = 16 << 20
UUID_RE = re.compile(r"[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}")
SHA_RE = re.compile(r"[0-9a-f]{40}")


# --------------------------------------------------------------------------- the helpers in the units (build user)

_HANDIN_RE = re.compile(rb"AWB-HANDIN 1 ([0-9]{1,5})\n")


def handin(key: bytes, bundle: Path | None) -> bytes:
    """The framing of the prepare unit's stdin: one header line, the key, then the bundle to the end."""
    return b"AWB-HANDIN 1 %d\n" % len(key) + key + (Path(bundle).read_bytes() if bundle else b"")


def _helper_env(root: Path, home: str) -> dict[str, str]:
    """git as the build user: the owner's identity from the root template (D-S16), no system file, no pager."""
    return {"HOME": home, "PATH": os.environ.get("PATH", "/usr/bin:/bin"), "LANG": "C.UTF-8",
            "GIT_CONFIG_NOSYSTEM": "1", "GIT_CONFIG_GLOBAL": str(root / "home-template" / ".gitconfig"),
            "GIT_TERMINAL_PROMPT": "0"}


# the fixed configuration of git in a helper unit: every key of a clone's .git/config that runs a command is either
# overridden here or refused by _clone_ok (review of 2026-10-13, B1)
_HGIT_FIXED = (("core.fsmonitor", "false"), ("core.hooksPath", "/dev/null"), ("core.attributesFile", "/dev/null"),
               ("commit.gpgSign", "false"), ("tag.gpgSign", "false"))
# what a clone's .git/config may hold besides the keys of _HGIT_FIXED: what the clone, the remote removal and the
# branch of the prepare unit leave and keys that run nothing
_CLONE_KEY_RE = re.compile(r"core\.(?:repositoryformatversion|filemode|bare|logallrefupdates|ignorecase|"
                           r"precomposeunicode|symlinks)|user\.(?:name|email)|branch\.[^\n]+\.(?:remote|merge)")


def _hgit(env: dict, *args: str, timeout: float = 300, stdin=None) -> subprocess.CompletedProcess:
    fixed = [a for k, v in _HGIT_FIXED for a in ("-c", "%s=%s" % (k, v))]
    return subprocess.run(["git", *fixed, *args], env=env, capture_output=True, timeout=timeout, check=False,
                          stdin=stdin)


def _clone_ok(env: dict, clone: Path) -> bool:
    """Before git runs in a task's clone: .git is a folder of its own (no gitfile, no link), holds no commondir,
    config.worktree or info/attributes, and its config holds only the keys of _CLONE_KEY_RE and _HGIT_FIXED, read
    without includes. A filter, a diff or merge driver, gpg.program, an include or an extension of the session's
    choice never runs in a helper unit."""
    git_dir = clone / ".git"
    if git_dir.is_symlink() or not git_dir.is_dir():
        return False
    if any(os.path.lexists(git_dir / rel) for rel in ("commondir", "config.worktree", "info/attributes")):
        return False
    cfg = git_dir / "config"
    if cfg.is_symlink() or not cfg.is_file():
        return False
    r = _hgit(env, "config", "--file", str(cfg), "--no-includes", "--null", "--list")
    if r.returncode:
        return False
    fixed = {k.lower() for k, _ in _HGIT_FIXED}
    for item in r.stdout.split(b"\0"):
        key = item.split(b"\n", 1)[0].decode("utf-8", "replace")
        if key and not (_CLONE_KEY_RE.fullmatch(key) or key.lower() in fixed):
            return False
    return True


def _helper_places(root: str, tid: str, n: str) -> tuple[Path, Path, Path, Path]:
    if not (build.ID_RE.fullmatch(tid) or build.CHECK_ID_RE.fullmatch(tid)) or not re.fullmatch(r"[1-9][0-9]{0,3}", n):
        raise ValueError("not a task id or run number")
    r = Path(root)
    name = "%s-%s" % (tid, n)
    return r, r / "wt" / name, r / "wt" / (name + ".out"), r / "home" / name


def _write_key(home: Path, key: bytes, rel: str = KEY_IN_HOME) -> None:
    d = home / os.path.dirname(rel)
    d.mkdir(parents=True, exist_ok=True, mode=0o700)
    target = home / rel
    with contextlib.suppress(FileNotFoundError):
        os.unlink(target)
    fd = os.open(target, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW | os.O_CLOEXEC, 0o600)
    with os.fdopen(fd, "wb") as fh:
        fh.write(key)


def _read_login(base: Path) -> bytes | None:
    """The client's login under `base` (a home): a regular file of this uid, reached without following a link at
    any step, at most LOGIN_MAX bytes and not empty; None otherwise. Never printed."""
    fds = []
    try:
        fds.append(os.open(base, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW | os.O_CLOEXEC))
        parts = LOGIN_IN_HOME.split("/")
        for part in parts[:-1]:
            fds.append(os.open(part, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW | os.O_CLOEXEC, dir_fd=fds[-1]))
        fd = os.open(parts[-1], os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK | os.O_CLOEXEC, dir_fd=fds[-1])
        fds.append(fd)
        st = os.fstat(fd)
        if not stat.S_ISREG(st.st_mode) or st.st_uid != os.geteuid() or not 0 < st.st_size <= LOGIN_MAX:
            return None
        data = os.read(fd, LOGIN_MAX + 1)
        return data if 0 < len(data) <= LOGIN_MAX else None
    except OSError:
        return None
    finally:
        for f in reversed(fds):
            os.close(f)


def _login_expiry(data: bytes | None) -> float | None:
    """expiresAt of a login file (`claudeAiOauth` with an access and a refresh token as strings); None when the
    bytes are not that shape."""
    if data is None:
        return None
    try:
        obj = jsonlimit.loads(data.decode("utf-8"))
    except (UnicodeDecodeError, ValueError, RecursionError):
        return None
    oauth = obj.get("claudeAiOauth") if isinstance(obj, dict) else None
    if not isinstance(oauth, dict):
        return None
    exp = oauth.get("expiresAt")
    if not all(isinstance(oauth.get(k), str) and oauth.get(k) for k in ("accessToken", "refreshToken")) or \
            isinstance(exp, bool) or not isinstance(exp, (int, float)):
        return None
    return float(exp)


def _login_account(data: bytes | None) -> str | None:
    """LOGIN_ACCOUNT of a login file in the login's shape, a string with something in it; None otherwise."""
    if _login_expiry(data) is None:
        return None
    account = jsonlimit.loads(data.decode("utf-8"))["claudeAiOauth"].get(LOGIN_ACCOUNT)
    return account if isinstance(account, str) and account.strip() else None


def _login_back(r: Path, home: Path) -> bool:
    """A token the task's client refreshed goes back to the build user's own home before the task home goes: only
    over a login that is there, only in the login's shape, only when it names the same LOGIN_ACCOUNT as the one
    there (B7) and only when it expires later. The refresh may rotate the refresh token, so the next task would
    otherwise start from a spent one. False when a login of the task was there and not copied for its account (it
    names another or none): the build user's login stays and the caller says so. True otherwise."""
    persistent = r / "home"
    new = _read_login(home)
    old = _read_login(persistent)
    exp_new, exp_old = _login_expiry(new), _login_expiry(old)
    if new is None or exp_new is None or exp_old is None:
        return True
    account = _login_account(new)
    if account is None or account != _login_account(old):
        return False
    oauth_old = jsonlimit.loads(old.decode("utf-8"))["claudeAiOauth"]
    oauth_new = jsonlimit.loads(new.decode("utf-8"))["claudeAiOauth"]
    if any(k in oauth_old and oauth_old[k] != oauth_new.get(k) for k in LOGIN_IDENTITY):
        return False
    if exp_new > exp_old + LOGIN_EXPIRY_STEP_MS:
        return False
    if exp_new <= exp_old:
        return True
    # K8: only the token fields travel, into the object that is there; a key the task added stays behind
    for k in LOGIN_TOKEN_FIELDS:
        oauth_old[k] = oauth_new[k]
    merged = jsonlimit.loads(old.decode("utf-8"))
    merged["claudeAiOauth"] = oauth_old
    new = json.dumps(merged).encode("utf-8")
    d = persistent / os.path.dirname(LOGIN_IN_HOME)
    if d.is_symlink() or not d.is_dir():
        return True
    tmp = d / (".credentials.awb-%d" % os.getpid())
    with contextlib.suppress(FileNotFoundError):
        os.unlink(tmp)
    fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW | os.O_CLOEXEC, 0o600)
    try:
        with os.fdopen(fd, "wb") as fh:
            fh.write(new)
            fh.flush()
            os.fsync(fh.fileno())
        os.replace(tmp, persistent / LOGIN_IN_HOME)
    finally:
        with contextlib.suppress(FileNotFoundError):
            os.unlink(tmp)
    return True


def unit_prepare(root: str, tid: str, n: str, hooks: str, fin, resume: str | None = None,
                 model: str = "key") -> int:
    """The task home and the clone. stdin: the hand-in (the key, then a bundle of main). A fresh home from the root
    template (a home that is there already is refused: a task never inherits another's), the key, a clone of main
    from the bundle (no remote left), the branch task/<ID>, core.hooksPath to the installed build hooks, the start
    commit in out/start.txt. With `resume` (a session id) only the key goes into the existing home; exit 4 says
    the session's transcript is gone. With `model` login the hand-in carries no key: the login of the build user's
    own home is copied into the task home instead (600), and exit 7, before anything is made, says there is none."""
    r, clone, out, home = _helper_places(root, tid, n)
    if model not in MODELS:
        return 2
    head = fin.readline(64)
    m = _HANDIN_RE.fullmatch(head)
    if not m:
        return 2
    key = fin.read(int(m.group(1)))
    login = None
    if model == "login":
        if key:
            return 2
        login = _read_login(r / "home")
        if login is None:
            return 7
    if resume is not None:
        if not UUID_RE.fullmatch(resume) or not home.is_dir() or home.is_symlink():
            return 4
        found = list((home / ".claude" / "projects").glob("*/%s.jsonl" % resume))
        if not found:
            return 4
        if key:
            _write_key(home, key)
        if login:
            _write_key(home, login, LOGIN_IN_HOME)
        return 0
    if os.path.lexists(home) or os.path.lexists(clone) or os.path.lexists(out):
        return 3
    (r / "home").mkdir(exist_ok=True)
    os.mkdir(home, 0o700)
    os.mkdir(home / ".claude", 0o700)
    t = r / "home-template"
    for rel in (".claude/settings.json", ".claude/CLAUDE.md", ".gitconfig"):
        src = t / rel
        if src.is_file() and not src.is_symlink():
            shutil.copyfile(src, home / rel, follow_symlinks=False)
            os.chmod(home / rel, 0o444)
    if key:
        _write_key(home, key)
    if login:
        _write_key(home, login, LOGIN_IN_HOME)
    login = None
    os.mkdir(out, 0o755)
    bundle = out / "main.bundle"
    with open(bundle, "wb") as fh:
        shutil.copyfileobj(fin, fh)
    env = _helper_env(r, str(home))
    try:
        if _hgit(env, "clone", "--quiet", "--no-hardlinks", "--branch", "main", str(bundle), str(clone)).returncode:
            return 5
        for args in (("remote", "remove", "origin"), ("checkout", "--quiet", "-b", "task/%s" % tid),
                     ("config", "core.hooksPath", hooks)):
            if _hgit(env, "-C", str(clone), *args).returncode:
                return 5
        start = _hgit(env, "-C", str(clone), "rev-parse", "HEAD")
        if start.returncode:
            return 5
        (out / "start.txt").write_bytes(start.stdout.strip() + b"\n")
    finally:
        with contextlib.suppress(FileNotFoundError):
            os.unlink(bundle)
    return 0


def unit_handover(root: str, tid: str, n: str) -> int:
    """task.bundle (every branch and tag of the clone) and status.txt (`git status --porcelain`, untracked files
    too) into the out folder, with the fixed configuration of _hgit; exit 4 refuses a clone _clone_ok refuses."""
    r, clone, out, home = _helper_places(root, tid, n)
    env = _helper_env(r, str(home) if home.is_dir() else "/tmp")
    if not clone.is_dir() or clone.is_symlink():
        return 2
    if not _clone_ok(env, clone):
        return 4
    for name in ("task.bundle", "status.txt"):
        with contextlib.suppress(FileNotFoundError):
            os.unlink(out / name)
    st = _hgit(env, "-C", str(clone), "status", "--porcelain=v1", "-z", "--untracked-files=all")
    if st.returncode:
        return 5
    (out / "status.txt").write_bytes(st.stdout)
    b = _hgit(env, "-C", str(clone), "bundle", "create", "--quiet", str(out / "task.bundle"), "--branches", "--tags")
    return 0 if b.returncode == 0 else 6


def unit_rebase(root: str, tid: str, n: str, old: str, fin) -> int:
    """The branch onto a fresh main: stdin a bundle of main; exit 3 on a conflict (the rebase is aborted), then the
    hand-over again; exit 4 refuses a clone _clone_ok refuses."""
    r, clone, out, home = _helper_places(root, tid, n)
    if not SHA_RE.fullmatch(old) or not clone.is_dir():
        return 2
    env = _helper_env(r, "/tmp")
    if not _clone_ok(env, clone):
        return 4
    bundle = out / "main.bundle"
    with open(bundle, "wb") as fh:
        shutil.copyfileobj(fin, fh)
    try:
        if _hgit(env, "-C", str(clone), "fetch", "--quiet", "--no-tags", str(bundle),
                 "+refs/heads/main:refs/heads/main").returncode:
            return 5
    finally:
        with contextlib.suppress(FileNotFoundError):
            os.unlink(bundle)
    rb = _hgit(env, "-C", str(clone), "rebase", "--quiet", "--onto", "refs/heads/main", old, "task/%s" % tid)
    if rb.returncode:
        _hgit(env, "-C", str(clone), "rebase", "--abort")
        return 3
    return unit_handover(root, tid, n)


def failed_nodes(results: dict[str, str] | None) -> list[str]:
    """The nodes of a suite that failed or broke, for the one rerun of A7: none when there are more than RERUN_MAX
    (a broad failure is no flake) or when a node id could be read as an option."""
    nodes = sorted(i for i, o in (results or {}).items() if o in ("failed", "error"))
    if len(nodes) > RERUN_MAX or any(not i or i.startswith("-") or "\n" in i or "\0" in i for i in nodes):
        return []
    return nodes


def _pytest_run(python: str, tree: Path, env: dict[str, str], junit: Path, log_path: Path, args: list[str],
                limit: float | None, pycache: Path | None = None) -> int:
    """One pytest of the suite's interpreter on the tree: -I -B, the cache provider off, the fault handler, junit of
    the xunit1 family; 124 when the clock ran out. With `pycache` the bytecode of warm_bytecode is read from there."""
    prefix = ["-X", "pycache_prefix=%s" % pycache] if pycache is not None else []
    cmd = [python, "-I", "-B", *prefix, "-m", "pytest", "-p", "no:cacheprovider", "-q", "-o",
           "faulthandler_timeout=%d" % FAULT_SECONDS, "-o", "junit_family=xunit1", "--junitxml", str(junit), *args]
    with open(log_path, "wb") as log:
        try:
            return subprocess.run(cmd, cwd=tree, env=env, stdin=subprocess.DEVNULL, stdout=log,
                                  stderr=subprocess.STDOUT, timeout=limit, check=False).returncode
        except subprocess.TimeoutExpired:
            return 124


def suite_files(tree: Path) -> list[str]:
    """The test files of the whole suite (tests/test_*.py, plain files only), the largest first: the long ones start
    early and the short ones fill the gaps at the end."""
    folder = tree / "tests"
    found = []
    for path in folder.glob("test_*.py") if folder.is_dir() and not folder.is_symlink() else ():
        try:
            st = path.lstat()
        except OSError:
            continue
        if stat.S_ISREG(st.st_mode):
            found.append((-st.st_size, path.name))
    return ["tests/%s" % name for _, name in sorted(found)]


Job = tuple[str, list[str], str]


def suite_jobs(tree: Path, files: list[str]) -> tuple[list[Job], list[Job]]:
    """The pytest runs of the whole suite as (file, args, label): the runs that go alone before the queue (a file
    with its own process pool, whole; the wall-clock tests of a file that names SUITE_WALLCLOCK) and the runs of
    the queue (every other file, and the rest of a file with wall-clock tests)."""
    alone, queue = [], []
    for rel in files:
        try:
            text = (tree / rel).read_bytes()
        except OSError:
            text = b""
        if any(word in text for word in SUITE_SOLO):
            alone.append((rel, [rel], rel))
        elif SUITE_WALLCLOCK in text:
            alone.append((rel, [rel, "-m", "wallclock"], rel + " (wall-clock tests, alone)"))
            queue.append((rel, [rel, "-m", "not wallclock"], rel))
        else:
            queue.append((rel, [rel], rel))
    return alone, queue


_COMPILE = ("import compileall, sys\n"
            "for f in sys.stdin.read().split('\\0'):\n"
            "    f and compileall.compile_file(f, quiet=2)\n")


def warm_bytecode(python: str, tree: Path, env: dict[str, str], prefix: Path, files: list[str], log_path: Path,
                  workers: int = SUITE_WORKERS, seconds: float = WARM_SECONDS) -> None:
    """The bytecode of the suite into `prefix`, `workers` processes at a time: first every .py of the interpreter's
    own paths and of the tree (compileall; its -j drops the prefix in its pool, so the files are split here), then
    the collection of the test files in `workers` parts, which leaves pytest's rewritten test modules there too.
    Nothing here decides an outcome: a part that fails or runs out of time leaves less bytecode and the files
    compile from source as before. The tree is never written (the prefix is outside it)."""
    deadline = time.monotonic() + seconds
    prefix.mkdir(parents=True, exist_ok=True)
    flag = ["-X", "pycache_prefix=%s" % prefix]
    try:
        out = subprocess.run([python, "-I", "-c", "import sys, os\nfor p in sys.path:\n    os.path.isdir(p) and "
                              "print(p)"], capture_output=True, text=True, timeout=60, cwd="/",
                             stdin=subprocess.DEVNULL, env=env, check=False).stdout.splitlines()
    except (OSError, subprocess.SubprocessError):
        out = []
    sources: list[str] = []
    for top in [p for p in out if os.path.isabs(p) and "dist-packages" not in p] + [str(tree)]:
        for folder, dirs, names in os.walk(top):
            dirs[:] = [d for d in dirs if d not in ("__pycache__", "test", "tests", "idlelib", "tkinter",
                                                     "turtledemo", "lib2to3")] if folder != str(tree) else \
                [d for d in dirs if not d.startswith(".")]
            sources += [os.path.join(folder, n) for n in names if n.endswith(".py")]
    n = max(1, workers)
    with open(log_path, "wb") as log:
        def run_parts(cmds: list[tuple[list[str], bytes | None]]) -> None:
            procs = []
            for cmd, data in cmds:
                procs.append((subprocess.Popen(cmd, cwd=tree, env=env, stdin=subprocess.PIPE, stdout=log,
                                               stderr=subprocess.STDOUT), data))
            for proc, data in procs:
                try:
                    proc.communicate(data, timeout=max(1.0, deadline - time.monotonic()))
                except subprocess.TimeoutExpired:
                    proc.kill()
                    proc.communicate()
        run_parts([([python, "-I", *flag, "-c", _COMPILE],
                    "\0".join(sources[i::n]).encode("utf-8", "surrogateescape")) for i in range(n)])
        if files and time.monotonic() < deadline - 1:
            run_parts([([python, "-I", *flag, "-m", "pytest", "-p", "no:cacheprovider", "-q", "--collect-only",
                         *files[i::n]], None) for i in range(n) if files[i::n]])


def alone_runs(alone: list[Job]) -> list[Job]:
    """The alone runs as they start: every file with its own pool whole and one by one, then the wall-clock tests of
    all files with SUITE_WALLCLOCK in one pytest (one start instead of one per file; a file whose text names the
    marker but marks no test adds nothing). Still alone, still before the queue."""
    whole = [j for j in alone if j[1][1:] != ["-m", "wallclock"]]
    clock = [j for j in alone if j[1][1:] == ["-m", "wallclock"]]
    if len(clock) > 1:
        clock = [(clock[0][0], [j[0] for j in clock] + ["-m", "wallclock"],
                  "the wall-clock tests of %d files, alone" % len(clock))]
    return whole + clock


def lane_runs(tree: Path, runs: list[Job]) -> tuple[list[Job], list[Job]]:
    """The lane of SUITE_LANE out of the alone runs: (the one pytest of the lane or none, the alone runs). A
    wall-clock run that holds a file whose text names the marker gives its marked tests to the lane and keeps the
    others; without such a file every run stays as it was."""
    files = []
    for _, args, _ in runs:
        if args[-2:] == ["-m", "wallclock"]:
            for rel in args[:-2]:
                try:
                    marked = SUITE_LANE in (tree / rel).read_bytes()
                except OSError:
                    marked = False
                if marked and rel not in files:
                    files.append(rel)
    if not files:
        return [], runs
    rest = [(rel, args[:-1] + ["wallclock and not lane"], label) if args[-2:] == ["-m", "wallclock"] else
            (rel, args, label) for rel, args, label in runs]
    return [(files[0], files + ["-m", "wallclock and lane"],
             "the wall-clock tests of minutes of %d file(s), in their lane" % len(files))], rest


def first_files(tree: Path, files: list[str], changed: list[str]) -> list[str]:
    """The test files that run first for the changed paths of a check, in the order of `files`: the changed test
    files, the test files named after a changed module (`tests/test_<module>*.py`) and, while it stays within
    FIRST_MAX, every test file that imports one. Only files of `files` are read; a changed path is compared and
    never opened."""
    if not changed:
        return []
    from awb import buildquick

    known = set(files)
    picked = [c for c in changed if c in known]
    modules = [m for m in map(buildquick.module_of, changed) if m]
    leaves = ["test_" + m.rpartition(".")[2] for m in modules]
    picked += [f for f in files if f not in picked and any(f.rpartition("/")[2].startswith(x) for x in leaves)]
    if modules and len(picked) < FIRST_MAX:
        pats = [buildquick._imports(m) for m in modules]
        importing = []
        for rel in files:
            if rel in picked or len(importing) > FIRST_MAX:
                continue
            try:
                text = (tree / rel).read_text(encoding="utf-8", errors="replace")
            except OSError:
                continue
            if any(pat.search(text) for pat in pats):
                importing.append(rel)
        if len(picked) + len(importing) <= FIRST_MAX:
            picked += importing
    keep = set(picked[:FIRST_MAX])
    return [f for f in files if f in keep]


def first_verdict(files: list[str], rows: list[tuple], seconds: float) -> dict:
    """What FIRST_FILE says once the changed tests ran: the files, the count per outcome, the red files and the
    failed nodes (RERUN_MAX at most)."""
    got = outcomes(merge_junit(rows, seconds)) or {}       # rows: (file, exit code, junit file, its files)
    c = {"passed": 0, "failed": 0, "error": 0, "skipped": 0}
    for o in got.values():
        c[o] += 1
    return dict(c, files=len(files), seconds=round(seconds), red=sorted({row[0] for row in rows if row[1] not in (0, 5)}),
                nodes=sorted(i for i, o in got.items() if o in ("failed", "error"))[:RERUN_MAX])


def _missing_case(rel: str, rc: int) -> ET.Element:
    """A test file that left no readable junit (a crash, the clock): one error case under its own name, so the check
    is red and the file is never counted as passed or silently gone."""
    case = ET.Element("testcase", classname=rel[:-3].replace("/", "."), name="(no report, exit %d)" % rc, file=rel)
    ET.SubElement(case, "error", message="the test file left no junit report (exit %d)" % rc)
    return case


def _foreign_case(rel: str) -> ET.Element:
    """A run that reported a test of a file it did not run as passed or skipped: one error case under its own name
    in place of that claim."""
    case = ET.Element("testcase", classname=rel[:-3].replace("/", "."), name="(a report for another file)", file=rel)
    ET.SubElement(case, "error", message="the run of this file reported a test of another file")
    return case


def _own_case(case: ET.Element, files: tuple[str, ...]) -> bool:
    """True when a testcase of a junit part may stand in the merged report: a failure or an error always (it can
    only make the suite red), a passed or skipped one only for a test of the files that run was started for."""
    if {child.tag for child in case} & {"failure", "error"}:
        return True
    file = case.get("file")
    if file is not None:
        return file in files
    return not case.get("classname") and case.get("name") in {f[:-3].replace("/", ".") for f in files}


def job_files(rel: str, args: list[str]) -> tuple[str, ...]:
    """The test files one pytest run was started for: its file and every file among its arguments."""
    return tuple(dict.fromkeys([rel] + [a.split("::")[0] for a in args if a.split("::")[0].endswith(".py")]))


def merge_junit(parts: list[tuple, ...], seconds: float) -> bytes:
    """One junit file of the xunit1 family from the junit file per test file: every testcase in the order of the
    files; a file without a readable report adds _missing_case. A part is (file, exit code, junit file) or, for a
    run of several files, (file, exit code, junit file, its files). A part speaks for its own files only: a passed
    or skipped case of another file is left out and adds _foreign_case, so one run cannot turn the result of
    another (security review 2026-12-22, B1)."""
    suite = ET.Element("testsuite", name="pytest")
    n = {"tests": 0, "failures": 0, "errors": 0, "skipped": 0}
    for rel, rc, junit, *more in parts:
        own = tuple(more[0]) if more else (rel,)
        data = None
        with contextlib.suppress(OSError):
            if junit.is_file() and junit.stat().st_size <= LOG_MAX:
                data = junit.read_bytes()
        cases = None
        if data is not None and b"<!DOCTYPE" not in data and b"<!ENTITY" not in data:
            with contextlib.suppress(ET.ParseError):
                cases = list(ET.fromstring(data).iter("testcase"))
        if cases is None:
            cases = [_missing_case(rel, rc)]
        elif not all(_own_case(case, own) for case in cases):
            cases = [case for case in cases if _own_case(case, own)] + [_foreign_case(rel)]
        for case in cases:
            kinds = {child.tag for child in case}
            n["tests"] += 1
            n["failures"] += "failure" in kinds
            n["errors"] += "error" in kinds and "failure" not in kinds
            n["skipped"] += "skipped" in kinds and not kinds & {"failure", "error"}
            suite.append(case)
    for key, value in n.items():
        suite.set(key, str(value))
    suite.set("time", "%.3f" % seconds)
    root = ET.Element("testsuites")
    root.append(suite)
    return ET.tostring(root, encoding="utf-8", xml_declaration=True)


def _suite_parallel(python: str, tree: Path, tmp: Path, env: dict[str, str], log_path: Path, junit: Path,
                    seconds: float | None, workers: int = SUITE_WORKERS, changed: list[str] | None = None,
                    first_path: Path | None = None) -> int:
    """The whole suite as one pytest per test file: first the runs that go alone (suite_jobs: the files of
    SUITE_SOLO and the wall-clock tests of SUITE_WALLCLOCK) one at a time, then the others
    `workers` at a time from one queue (Q-0013), each with FILE_SECONDS at most. Each worker has a
    HOME and a TMPDIR of its own (the TMPDIR beside `tmp`, removed at the end), so the pytest temp folders of two files
    never meet. The lane of SUITE_LANE runs beside all of it from the start, and until it has ended the queue leaves
    LANE_SPARE workers idle. With `changed` the files of first_files go through the same two steps before every
    other file and `first_path` then holds first_verdict. The junit files become one
    (merge_junit); the log holds the files that passed first, then the output of every file that did not, then a
    summary with one FAILED line per file. 0 when every file passed or had no test, 124 when the clock ran out,
    else 1."""
    import threading

    files = suite_files(tree)
    if not files:
        return _pytest_run(python, tree, env, junit, log_path, [], seconds)
    deadline = None if seconds is None else time.monotonic() + seconds
    parts_dir = tmp / "parts"
    parts_dir.mkdir()
    first = first_files(tree, files, changed or [])
    lane, _ = lane_runs(tree, alone_runs(suite_jobs(tree, files)[0]))
    steps = []
    for part in ([first] if first else []) + [[f for f in files if f not in set(first)]]:
        alone, rest = suite_jobs(tree, part)
        alone = alone_runs(alone)
        steps.append((lane_runs(tree, alone)[1] if lane else alone, rest))
    jobs = [j for alone, rest in steps for j in alone + rest] + lane
    index = {id(j): i for i, j in enumerate(jobs)}
    pycache = tmp / SUITE_PYCACHE if len(files) >= WARM_MIN_FILES else None
    if pycache is not None:
        warm = WARM_SECONDS if deadline is None else max(1.0, min(WARM_SECONDS, (deadline - time.monotonic()) / 10))
        os.makedirs(tmp / "home-warm", exist_ok=True)
        warm_bytecode(python, tree, dict(env, HOME=str(tmp / "home-warm")), pycache, files, parts_dir / "warm.log",
                      workers, warm)
    lock = threading.Lock()
    done: dict[int, tuple[str, int, Path, Path, float]] = {}
    wtmp: dict[int, str] = {}
    lane_over = threading.Event()
    first_ids = {index[id(j)] for j in steps[0][0] + steps[0][1]} if first else set()
    told = [False]
    t0 = time.monotonic()

    def say_first() -> dict:
        # how the changed tests ended so far: at their first red file and again when all of them ran
        verdict = first_verdict(first, [done[i][:3] + (job_files(done[i][0], jobs[i][1]),)
                                        for i in sorted(first_ids) if i in done], time.monotonic() - t0)
        if first_path is not None:
            with contextlib.suppress(OSError):
                part = first_path.with_name(".%s.part" % first_path.name)
                part.write_text(json.dumps(verdict, sort_keys=True), encoding="utf-8")
                os.replace(part, first_path)
        return verdict

    def work(w: int, todo: list[Job], spare: bool = False) -> None:
        # the TMPDIR of a worker is a sibling of `tmp` with a shorter name than it, never a folder inside it: a
        # Unix socket path is at most 107 bytes and a test's socket under tmp/tmp-N went over it (test_bucket_keys)
        with lock:
            if w not in wtmp:
                wtmp[w] = tempfile.mkdtemp(prefix="awb-w%d-" % w, dir=str(tmp.parent))
        wenv = dict(env, HOME=str(tmp / ("home-%d" % w)), TMPDIR=wtmp[w])
        os.makedirs(wenv["HOME"], exist_ok=True)
        while True:
            while spare and not lane_over.wait(0.2):
                with lock:
                    if not todo:
                        return
            with lock:
                if not todo:
                    return
                job = todo.pop(0)
            i, (rel, args, label) = index[id(job)], job
            left = FILE_SECONDS if deadline is None else min(FILE_SECONDS, deadline - time.monotonic())
            part_xml, part_log = parts_dir / ("%d.xml" % i), parts_dir / ("%d.log" % i)
            start = time.monotonic()
            if left is not None and left <= 1:
                rc = 124
                part_log.write_bytes(b"not started: the clock of the suite ran out\n")
            else:
                rc = _pytest_run(python, tree, wenv, part_xml, part_log, args, left, pycache)
            with lock:
                done[i] = (rel, rc, part_xml, part_log, time.monotonic() - start, label)
                early = i in first_ids and rc not in (0, 5) and not told[0]
                told[0] = told[0] or early
            if early:
                say_first()

    def in_lane() -> None:
        try:
            work(n, list(lane))
        finally:
            lane_over.set()

    n = max(1, workers)
    side_thread = threading.Thread(target=in_lane, daemon=True) if lane else None
    first_line = None
    try:
        if side_thread is None:
            lane_over.set()
        else:
            side_thread.start()
        for step, (alone, rest) in enumerate(steps):
            work(0, list(alone))
            queue = list(rest)
            threads = [threading.Thread(target=work, args=(w, queue, n > LANE_SPARE and w >= n - LANE_SPARE),
                                        daemon=True) for w in range(n)]
            for t in threads:
                t.start()
            for t in threads:
                t.join()
            if first and step == 0:
                first_line = ("=== the changed tests first: %(files)d files, %(passed)d passed, %(failed)d failed, "
                              "%(error)d errors, %(skipped)d skipped after %(seconds)d s\n" % say_first())
        if side_thread is not None:
            side_thread.join()
    finally:
        for path in wtmp.values():
            shutil.rmtree(path, ignore_errors=True)
    rows = [done[i] for i in sorted(done)]
    junit.write_bytes(merge_junit([done[i][:3] + (job_files(done[i][0], jobs[i][1]),) for i in sorted(done)],
                                  time.monotonic() - t0))
    bad = [r for r in rows if r[1] not in (0, 5)]
    with open(log_path, "wb") as log:
        for _, rc, _, part, took, label in [r for r in rows if r[1] in (0, 5)] + bad:
            log.write(("=== %s (exit %d, %.1f s)\n" % (label, rc, took)).encode())
            with contextlib.suppress(OSError):
                with open(part, "rb") as f:
                    shutil.copyfileobj(f, log)
        got = outcomes(junit.read_bytes()) or {}
        c = {"passed": 0, "failed": 0, "error": 0, "skipped": 0}
        for o in got.values():
            c[o] += 1
        if first_line:
            log.write(first_line.encode())
        log.write(("=== the whole suite: %d files on %d workers, %d passed, %d failed, %d errors, %d skipped"
                   " in %.0f s\n" % (len({r[0] for r in rows}), max(1, workers), c["passed"], c["failed"], c["error"],
                                      c["skipped"],
                      time.monotonic() - t0)).encode())
        for _, rc, _, _, _, label in bad:
            log.write(("FAILED %s (exit %d)\n" % (label, rc)).encode())
    if deadline is not None and time.monotonic() >= deadline - 1 and any(r[1] == 124 for r in rows):
        return 124      # the suite's clock ran out; a file over FILE_SECONDS alone is a red file (1)
    return 1 if bad else 0


def unit_suite(root: str, tid: str, n: str, mode: str, python: str, tokens: list[str], fin,
               seconds: float | None = None) -> int:
    """The suite, the baseline or the task's own check on the export given as a tar on stdin, extracted into a fresh
    folder of this unit's private /tmp: the suite's interpreter with -I -B and the cache provider off, a fault handler
    after ten minutes, the outcome per test in out/<mode>.xml and the output in out/<mode>.log. A7: when the whole
    suite (mode `suite`, never the baseline or the task's own check) has failures, the failed nodes alone run once
    more in this unit on the same tree, into out/rerun.xml and out/rerun.log; the exit code stays the first run's.
    Tokens of the form CHANGED_ARG + PATH are no pytest arguments: in mode `suite` they name the changed paths whose
    tests run first (out/FIRST_FILE), in the other modes they are dropped. Mode `frozen` is the suite once more on
    the export the runner made with the start commit's suite configuration (build_checks.check_frozen), with the
    same one rerun."""
    r, clone, out, home = _helper_places(root, tid, n)
    if mode not in ("base", "suite", "check", "frozen"):
        return 2
    out.mkdir(exist_ok=True)
    changed = [t[len(CHANGED_ARG):] for t in tokens if t.startswith(CHANGED_ARG)]
    tokens = [t for t in tokens if not t.startswith(CHANGED_ARG)]
    for name in ("rerun.xml", "rerun.log") + ((FIRST_FILE,) if mode != "frozen" else ()):
        with contextlib.suppress(FileNotFoundError):
            os.unlink(out / name)
    tmp = Path(tempfile.mkdtemp(prefix="awb-suite-"))
    try:
        tree = tmp / "tree"
        tree.mkdir()
        with tarfile.open(fileobj=fin, mode="r|") as tar:
            tar.extractall(tree, filter="data")
        (tmp / "home").mkdir()
        xml = tmp / "junit.xml"
        env = {"HOME": str(tmp / "home"), "PATH": os.environ.get("PATH", "/usr/bin:/bin"), "LANG": "C.UTF-8",
               "PYTHONDONTWRITEBYTECODE": "1", "TMPDIR": str(tmp)}
        t0 = time.monotonic()

        def pytest(name: str, junit: Path, args: list[str], limit: float | None) -> int:
            return _pytest_run(python, tree, env, junit, out / ("%s.log" % name), args, limit)

        if tokens or mode == "check":
            rc = pytest(mode, xml, list(tokens), seconds)
        else:
            rc = _suite_parallel(python, tree, tmp, env, out / ("%s.log" % mode), xml, seconds,
                                 changed=changed if mode == "suite" else None, first_path=out / FIRST_FILE)
        if xml.is_file():
            shutil.copyfile(xml, out / ("%s.xml" % mode))
        if mode in ("suite", "frozen") and rc not in (0, 124) and xml.is_file():
            nodes = failed_nodes(outcomes(xml.read_bytes()))
            # one pytest per test file: the nodes of one file never share a process with those of another, and
            # each run speaks for its own file (merge_junit)
            by_file: dict[str, list[str]] = {}
            for node in nodes:
                by_file.setdefault(node.split("::")[0], []).append(node)
            parts, logs = [], []
            for k, (rel, group) in enumerate(sorted(by_file.items())):
                left = None if seconds is None else seconds - (time.monotonic() - t0)
                if left is not None and left <= 1:
                    break
                again = tmp / ("rerun-%d.xml" % k)
                code = pytest("rerun-%d" % k, again, group, left)
                parts.append((rel, code, again))
                logs.append(out / ("rerun-%d.log" % k))
            if parts:
                (out / "rerun.xml").write_bytes(merge_junit(parts, time.monotonic() - t0))
                with open(out / "rerun.log", "wb") as log:
                    for path in logs:
                        with contextlib.suppress(OSError):
                            log.write(path.read_bytes())
                            os.unlink(path)
        return rc
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


def unit_clean(root: str, tid: str, n: str, what: str, model: str = "key") -> int:
    """`key`: the model key and the login out of the task home; `home`: the task home; `all`: the home, the clone
    and the out folder. rmtree follows no link. With `model` login a token the task refreshed goes back to the build
    user's own home first (_login_back); exit LOGIN_KEPT when a login of the task was not copied for its account. With
    `model` key nothing goes back: the task had no login to refresh."""
    r, clone, out, home = _helper_places(root, tid, n)
    targets = [home] if what == "home" else [home, clone, out] if what == "all" else []
    if (what != "key" and not targets) or model not in MODELS:
        return 2
    rc = 0
    if model == "login" and home.is_dir() and not home.is_symlink():
        try:
            rc = 0 if _login_back(r, home) else LOGIN_KEPT
        except (OSError, ValueError, RecursionError):
            rc = LOGIN_KEPT     # K22: whatever the task's file did, the home still goes below
    if what == "key":
        for rel in (KEY_IN_HOME, LOGIN_IN_HOME):
            with contextlib.suppress(FileNotFoundError, NotADirectoryError):
                os.unlink(home / rel)
        return rc
    for t in targets:
        if os.path.islink(t):
            os.unlink(t)
        elif t.exists():
            for folder, dirs, _files in os.walk(t):
                for d in dirs:
                    with contextlib.suppress(OSError):
                        os.chmod(os.path.join(folder, d), 0o700)
            shutil.rmtree(t, ignore_errors=True)
    return rc


def unit_outdir(root: str, tid: str, n: str) -> int:
    """The out folder of a check of a branch (awb build check), which has no prepare unit: the suite unit may write
    only a folder that is there. Exit 3 when something is at its place already."""
    r, clone, out, home = _helper_places(root, tid, n)
    if not build.CHECK_ID_RE.fullmatch(tid):
        return 2
    if os.path.lexists(out):
        return 3
    os.mkdir(out, 0o755)
    return 0


def unit_main(args: list[str], fin=None, home: str | None = None, seconds: float | None = None) -> int:
    """`awb build unit ACTION ...`, what the units run as the build user. Never the owner on a sealed host."""
    fin = fin if fin is not None else sys.stdin.buffer
    if not args:
        return 2
    action, rest = args[0], args[1:]
    try:
        if action == "prepare" and len(rest) in (4, 5):
            return unit_prepare(*rest[:4], fin=fin, model=rest[4] if len(rest) == 5 else "key")
        if action == "rekey" and len(rest) in (4, 5):
            return unit_prepare(rest[0], rest[1], rest[2], HOOKS_BUILD, fin, resume=rest[3],
                                model=rest[4] if len(rest) == 5 else "key")
        if action == "handover" and len(rest) == 3:
            return unit_handover(*rest)
        if action == "rebase" and len(rest) == 4:
            return unit_rebase(*rest, fin=fin)
        if action == "suite" and len(rest) >= 5:
            return unit_suite(rest[0], rest[1], rest[2], rest[3], rest[4], rest[5:], fin, seconds)
        if action == "clean" and len(rest) in (4, 5):
            return unit_clean(*rest)
        if action == "outdir" and len(rest) == 3:
            return unit_outdir(*rest)
    except (ValueError, OSError, tarfile.TarError, subprocess.SubprocessError):
        return 2
    return 2


def unit_allowed() -> str | None:
    """The unit helpers run as the build user; the owner and the work user of a sealed host never run them."""
    if config.is_work_user():
        return "awb build unit is the build user's"
    owner = config.host_conf().get("owner")
    if owner:
        import pwd

        try:
            if pwd.getpwuid(os.geteuid()).pw_name == owner:
                return "awb build unit never runs as the owner: it runs in the build user's units"
        except KeyError:
            pass
    return None


# --------------------------------------------------------------------------- the outcomes of a suite run

def outcomes(xml: bytes | None) -> dict[str, str] | None:
    """Node id -> passed, failed, error or skipped from a junit file of the xunit1 family; None when it cannot be
    read (too large, a DOCTYPE, not XML)."""
    if xml is None or len(xml) > LOG_MAX or b"<!DOCTYPE" in xml or b"<!ENTITY" in xml:
        return None
    try:
        root = ET.fromstring(xml)
    except ET.ParseError:
        return None
    out: dict[str, str] = {}
    for case in root.iter("testcase"):
        name = case.get("name") or ""
        cls = case.get("classname") or ""
        file = case.get("file") or ""
        if file.endswith(".py"):
            mod = file[:-3].replace("/", ".")
            rest = cls[len(mod) + 1:] if cls.startswith(mod + ".") else ""
            node = file + "::" + (rest.replace(".", "::") + "::" if rest else "") + name
        else:
            node = cls + "::" + name
        kinds = {child.tag for child in case}
        out[node] = ("failed" if "failure" in kinds else "error" if "error" in kinds
                     else "skipped" if "skipped" in kinds else "passed")
    return out
