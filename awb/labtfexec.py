"""Terraform of a lab run as a uid of its own (dev ask 2026-12-09-tcp-bqxi-7).

The egress filter of the work user refuses the TCP API to every session (seal/egress/ALLOW.md): only the key
service reaches it. So on a sealed host `awb lab run terraform` (awb/labterraform.py) never starts Terraform as the
session's uid. It starts one transient unit of the Terraform user (tf_user of the host file, awb-tf, made by
seal/setup.sh step_tf_user) through the one sudoers form of seal/setup.sh:

    sudo -n systemd-run --quiet --wait --pipe --collect --uid=awb-tf --gid=awb-tf --property=... \\
        -- /usr/local/bin/awb lab tf-exec

The table inet awb_egress_tf (seal/egress/tf-egress.nft, loaded by `awb egress load`) lets that uid reach the hosts
of the set tf of ALLOW.md on tcp 443 and the host's resolver, and refuses every other connection. The work user's
uid keeps its own table and never reaches the API. The credential lives in the environment of a process of
another uid, so the session cannot read it from /proc (ProtectProc=invisible hides the unit's processes too).

The unit sees no home (ProtectHome=yes) and no project. The client sends the folder on standard input as one JSON
object (the .tf files, the lock file, the state, the plan file and the local modules, each by its path relative to
the project; never .terraform), with the arguments and the credential. The unit writes them into its private /tmp,
runs `terraform init` from the mirror (no credential, no network), runs the one command with the credential and
answers on standard output with one JSON object: the exit, the output and the files of the folder the command made
or changed (the state, the plan file). An init of the session (`awb lab run terraform init`) also sends and brings
back the backend record of .terraform, so a state can move into a bucket and out again. The client writes those back into the folder. Nothing else is read or
written, and the private /tmp goes with the unit.
"""
from __future__ import annotations

import base64
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time
from pathlib import Path

TERRAFORM = "/usr/bin/terraform"
MIRROR = "/srv/terraform-mirror"
AWB = "/usr/local/bin/awb"
"""The command the unit runs (seal/setup.sh BIN_LINK): the installed Workbench, readable outside every home."""
UNIT_PROPERTIES = ("ProtectSystem=strict", "ProtectHome=yes", "PrivateTmp=yes", "NoNewPrivileges=yes",
                   "MemoryMax=2G", "RuntimeMaxSec=3700", "PrivateIPC=yes", "ProtectProc=invisible",
                   "PrivateDevices=yes", "RestrictAddressFamilies=AF_UNIX", "RestrictAddressFamilies=AF_INET",
                   "RestrictAddressFamilies=AF_INET6", "UMask=0077")
"""The isolation of the Terraform unit, fixed; the sudoers line of seal/setup.sh (tf_prefix) allows this form only.
The network stays (Terraform calls the API), the egress table of the uid holds it to the hosts of the set tf.
AF_UNIX carries the plugin protocol between Terraform and the provider. RuntimeMaxSec is the one hour of the
credential and a little more for init."""
MAX_IN = 64 * 1024 * 1024
MAX_FILES = 4000
MAX_OUT = 48 * 1024 * 1024
ENV_KEYS = ("OS_ACCESS_KEY", "OS_SECRET_KEY", "OS_SECURITY_TOKEN", "OS_AUTH_URL", "OS_REGION_NAME", "OS_PROJECT_NAME",
            "OS_DOMAIN_ID", "AWS_ACCESS_KEY_ID", "AWS_SECRET_ACCESS_KEY", "AWS_SESSION_TOKEN",
            "AWS_REQUEST_CHECKSUM_CALCULATION", "AWS_RESPONSE_CHECKSUM_VALIDATION")
"""The credential of the run (OS_* for the provider, the same key as AWS_* for an S3 backend on OBS) and the two
checksum settings of the AWS SDK (ask 2026-12-11-tcp-bqxi-6/-7)."""
CHECKSUM_KEYS = ("AWS_REQUEST_CHECKSUM_CALCULATION", "AWS_RESPONSE_CHECKSUM_VALIDATION")
PATH_RE = re.compile(r"^[A-Za-z0-9_.-]{1,128}(?:/[A-Za-z0-9_.-]{1,128}){0,15}$")
PLAN_FILE_RE = r"\.awb-lab-[A-Za-z0-9-]{1,80}\.tfplan"
ARG_RE = re.compile(r"^(?:-input=false|-no-color|-destroy|-json|-auto-approve|-out=%s|%s)$" % (PLAN_FILE_RE,
                                                                                               PLAN_FILE_RE))
COMMANDS = ("plan", "show", "apply")
INIT_FLAGS = ("-migrate-state", "-force-copy", "-reconfigure", "-upgrade")
"""What an init of the session may add: the move of a state into or out of an S3 backend on OBS (ask
2026-12-14-tcp-bqxi-6) and -upgrade, the newest provider the folder's constraints allow from the mirror (ask
2026-12-15-tcp-bqxi-24; the unit installs from the mirror only). The unit has no input, so -migrate-state always goes
with -force-copy."""
PLAN_FLAGS = ("-lock=false", "-refresh-only", "-refresh=false")
"""What a plan of the session may add: all only look (ask 2026-12-14-tcp-bqxi-15; -refresh=false ask
2026-12-15-tcp-bqxi-20). An apply plans anew without them. -refresh=false never goes with -destroy or -refresh-only:
a plan that does not read the platform is for looking only."""
OUTPUT_ARGS = ("-json", "-no-color")
_INDEX = r'(?:\[(?:[0-9]{1,6}|"[A-Za-z0-9_.:/@ -]{1,128}")\])?'
STATE_ADDRESS_RE = re.compile(r"^(?:module\.[A-Za-z_][A-Za-z0-9_-]{0,63}%s\.){0,8}"
                              r"(?!data\.|module\.)[a-z][a-z0-9_]{0,79}\.[A-Za-z_][A-Za-z0-9_-]{0,63}%s$"
                              % (_INDEX, _INDEX))
"""The one address `terraform state rm` takes in a lab run (asks of tcp-bqxi, 2026-12-15): a managed resource, in
modules or not, with a count or for_each key; never a data source, a flag or a whole module."""
IMPORT_ID_RE = re.compile(r"^[A-Za-z0-9_][A-Za-z0-9_.:-]{0,127}$")
"""The id `terraform import` takes in a lab run (ask 2026-12-15-tcp-bqxi-13 point 2): an id or a bucket name, never a
flag (no leading dash) and no path."""
IMPORT_ARGS = ("import", "-input=false", "-no-color")
"""The fixed head of `terraform import` in a lab run; one managed resource address and one id follow, nothing else."""
BACKEND_RECORD = ".terraform/terraform.tfstate"
"""Where Terraform keeps the backend a folder was initialised with. The one file of .terraform that goes to the unit
and back, and only for an init: without it Terraform cannot move a state out of a backend that left the files."""
RECORD_MAX = 64 * 1024
PLAN_JSON = ".awb-plan.json"
"""The masked plan of the session in DIR (labterraform.PLAN_JSON): never sent to the unit."""
_USER_RE = re.compile(r"^[a-z_][a-z0-9_-]{0,31}$")


class ExecError(Exception):
    """A request the unit refuses, or an answer the client refuses."""


def record(raw: bytes | None) -> dict | None:
    """The backend block of a backend record, None for no record; a record of odd form or one that holds a key
    raises ExecError."""
    if not raw:
        return None
    try:
        data = json.loads(raw) if len(raw) <= RECORD_MAX else None
    except ValueError:
        data = None
    if not isinstance(data, dict) or not isinstance(data.get("backend") or {}, dict):
        raise ExecError("the backend record .terraform/terraform.tfstate of the folder is out of form")
    backend = data.get("backend") or {}
    config = backend.get("config") if isinstance(backend.get("config"), dict) else {}
    if any(config.get(k) for k in ("access_key", "secret_key", "token")):
        raise ExecError("the backend of the folder names a key: the run gives the credential")
    return backend


def record_of(folder: Path) -> bytes | None:
    path = folder / BACKEND_RECORD
    if path.parent.is_symlink() or path.is_symlink() or not path.is_file():
        return None
    return path.read_bytes()


# --------------------------------------------------------------------------- the client side


def argv(user: str) -> list[str]:
    """The one command line the sudoers line of seal/setup.sh allows (as in awb/extract/pdf.py UnitRunner)."""
    if not _USER_RE.fullmatch(user or ""):
        raise ExecError("tf_user of the host file is no user name")
    head = ["sudo", "-n", "systemd-run", "--quiet", "--wait", "--pipe", "--collect",
            "--uid=%s" % user, "--gid=%s" % user]
    head += ["--property=%s" % p for p in UNIT_PROPERTIES]
    return head + ["--", AWB, "lab", "tf-exec"]


def _ok_path(rel: str) -> bool:
    return bool(PATH_RE.match(rel)) and ".." not in rel.split("/") and not rel.startswith(".terraform/") \
        and "/.terraform/" not in "/" + rel


def pack(root: Path, folder: Path, modules: list[Path]) -> dict[str, str]:
    """{path relative to the project: base64} of the regular files of the folder and of its configuration tree (the
    top folder of DIR and every local module, labterraform.config_tree), without any .terraform folder. A link is
    never followed and never sent. A file of the folder itself with a name the unit does not take stops the run; one
    elsewhere in the tree is left out (no module reads it by that name)."""
    root_real = Path(os.path.realpath(root))
    own = Path(os.path.realpath(folder))
    out: dict[str, str] = {}
    size = 0
    for base in [folder] + modules:
        base = Path(os.path.realpath(base))
        if not base.is_relative_to(root_real):
            raise ExecError("a folder of the Terraform run lies outside the project")
        for dirpath, dirs, files in os.walk(base, followlinks=False):
            dirs[:] = [d for d in dirs if d != ".terraform" and not (Path(dirpath) / d).is_symlink()]
            for name in files:
                path = Path(dirpath) / name
                rel = path.relative_to(root_real).as_posix()
                if path.is_symlink() or not path.is_file() or rel in out:
                    continue
                if name == PLAN_JSON and path.parent == own:
                    continue        # the masked plan a plan left for the session (labterraform.PLAN_JSON)
                if not _ok_path(rel) and not path.is_relative_to(own):
                    continue
                if not _ok_path(rel):
                    raise ExecError("the file %s of the Terraform folder has a name the unit does not take"
                                    % (rel if PATH_RE.match(rel) else "(a name with odd characters)"))
                data = path.read_bytes()
                size += len(data)
                if size > MAX_IN // 2 or len(out) >= MAX_FILES:
                    raise ExecError("the Terraform folder is larger than the unit takes (%d MB, %d files)"
                                    % (MAX_IN // 2 // 1024 // 1024, MAX_FILES))
                out[rel] = base64.b64encode(data).decode("ascii")
    return out


def request(root: Path, folder: Path, modules: list[Path], args: list[str], env: dict, seconds: int) -> bytes:
    rel = Path(os.path.realpath(folder)).relative_to(Path(os.path.realpath(root))).as_posix()
    req = {"v": 1, "dir": rel, "args": list(args), "seconds": int(seconds),
           "env": {k: env[k] for k in ENV_KEYS if k in env}, "files": pack(root, folder, modules)}
    raw = record_of(folder) if args[0] == "init" else None
    if raw:
        record(raw)
        req["backend"] = base64.b64encode(raw).decode("ascii")
    return json.dumps(req).encode("utf-8")


def take_back(folder: Path, files: dict) -> list[str]:
    """Write the files the unit gave back into the folder (paths relative to it, regular files only, never through a
    link); the names written."""
    done = []
    if not isinstance(files, dict):
        raise ExecError("the Terraform unit gave no files")
    for rel, b64 in sorted(files.items()):
        if not isinstance(rel, str) or not isinstance(b64, str) or not _ok_path(rel):
            raise ExecError("the Terraform unit gave back a file outside the folder")
        target = folder / rel
        parent = target.parent
        if any(p.is_symlink() for p in (target, parent, *parent.parents) if p.is_relative_to(folder)):
            raise ExecError("the Terraform unit gave back %s, which lies behind a link" % rel)
        parent.mkdir(parents=True, exist_ok=True)
        fd, tmp = tempfile.mkstemp(dir=parent, prefix=".awb-tf-")
        try:
            with os.fdopen(fd, "wb") as fh:
                fh.write(base64.b64decode(b64, validate=True))
            os.replace(tmp, target)
        except BaseException:
            try:
                os.unlink(tmp)
            except OSError:
                pass
            raise
        done.append(rel)
    return done


def take_record(folder: Path, b64) -> None:
    """The backend record an init of the unit left goes to its one place in the folder."""
    if not isinstance(b64, str):
        return
    raw = base64.b64decode(b64, validate=True)
    record(raw)
    home = folder / ".terraform"
    if home.is_symlink() or (folder / BACKEND_RECORD).is_symlink():
        raise ExecError("the .terraform of the folder lies behind a link")
    home.mkdir(exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=home, prefix=".awb-tf-")
    with os.fdopen(fd, "wb") as fh:
        fh.write(raw)
    os.replace(tmp, folder / BACKEND_RECORD)


def run_unit(user: str, root: Path, folder: Path, modules: list[Path], args: list[str], env: dict, seconds: float,
             run=None) -> tuple[int, bytes, bytes]:
    """(exit, stdout, stderr) of one Terraform command in the unit of `user`; the files it made are back in the
    folder. A unit that cannot start, times out or answers no JSON is exit 125 with the reason."""
    data = request(root, folder, modules, args, env, max(1, int(seconds)))
    try:
        proc = (run or subprocess.run)(argv(user), input=data, capture_output=True, timeout=seconds + 120,
                                       check=False)
    except subprocess.TimeoutExpired:
        return 124, b"", b"killed: the credential of the run ran out"
    except OSError as exc:
        return 125, b"", ("the Terraform unit cannot be started (%s)" % type(exc).__name__).encode()
    finally:
        data = b""
    raw = proc.stdout or b""
    try:
        answer = json.loads(raw[:MAX_OUT]) if raw else None
    except ValueError:
        answer = None
    if not isinstance(answer, dict) or not isinstance(answer.get("code"), int):
        err = (proc.stderr or b"")[-4000:]
        return 125, b"", b"the Terraform unit gave no answer (exit %d): %s" % (proc.returncode, err)
    take_back(folder, answer.get("files") or {})
    if args[0] == "init":
        take_record(folder, answer.get("backend"))
    return (answer["code"], base64.b64decode(answer.get("out") or ""), base64.b64decode(answer.get("err") or ""))


# --------------------------------------------------------------------------- the unit side


def _check(req) -> tuple[str, list[str], dict, int, dict]:
    if not isinstance(req, dict) or req.get("v") != 1:
        raise ExecError("the request is no object of version 1")
    rel, args, env, seconds, files = (req.get("dir"), req.get("args"), req.get("env"), req.get("seconds"),
                                      req.get("files"))
    if not isinstance(rel, str) or not _ok_path(rel):
        raise ExecError("dir is a path relative to the project")
    if not isinstance(args, list) or not args or not all(isinstance(a, str) for a in args) \
            or not (args[0] in COMMANDS and all(ARG_RE.match(a) or args[0] == "plan" and a in PLAN_FLAGS
                                                 for a in args[1:])
                    or args[:3] == ["init", "-input=false", "-no-color"] and not set(args[3:]) - set(INIT_FLAGS)
                    or args == ["output", *OUTPUT_ARGS]
                    or len(args) == 3 and args[:2] == ["state", "rm"] and STATE_ADDRESS_RE.match(args[2])
                    or len(args) == 5 and tuple(args[:3]) == IMPORT_ARGS and STATE_ADDRESS_RE.match(args[3])
                    and IMPORT_ID_RE.match(args[4])) \
            or "-refresh=false" in args[1:] and (args[0] != "plan" or {"-destroy", "-refresh-only"} & set(args)):
        raise ExecError("args are init, plan, show, apply, output, state rm or import with the options of awb lab run "
                        "terraform only")
    if req.get("backend") is not None and (args[0] != "init" or not isinstance(req["backend"], str)):
        raise ExecError("backend is the backend record of the folder and goes with an init only")
    if not isinstance(env, dict) or set(env) - set(ENV_KEYS) or not all(isinstance(v, str) for v in env.values()):
        raise ExecError("env carries the credential of the run only")
    if any(env.get(k, "when_required") not in ("when_required", "when_supported") for k in CHECKSUM_KEYS):
        raise ExecError("a checksum setting is when_required or when_supported")
    if not isinstance(seconds, int) or not 0 < seconds <= 3700:
        raise ExecError("seconds is the life of the credential")
    if not isinstance(files, dict) or len(files) > MAX_FILES \
            or not all(isinstance(k, str) and _ok_path(k) and isinstance(v, str) for k, v in files.items()):
        raise ExecError("files are paths relative to the project with their content")
    return rel, args, env, seconds, files


_BACKEND_S3 = re.compile(rb'\bbackend\s+"s3"\s*\{')
_PROVISIONER = re.compile(r'(?m)^[\s{;]*(?:provisioner|connection)\b[^\n=]*\{|"(?:provisioner|connection)"\s*:')
_LOCK_PROVIDER = re.compile(r'(?m)^\s*provider\s+"([^"]+)"\s*\{')
PROVISIONER_LINE = "%s: a provisioner (local-exec, remote-exec, file) never runs with the run's credential"
JSON_LINE = "%s: a .tf.json file (write it as .tf)"
LOCK_LINE = "the lock file names the provider %s (only the providers of awb lab run terraform)"
APPLY_LINE = "an apply names the plan file of awb lab run terraform"


def _hcl(text: str) -> str:
    """The text of a .tf file without its comments (a `#` or `//` inside a string ends the line too: the rest of
    such a line is a string and holds no block)."""
    text = re.sub(r"/\*.*?\*/", " ", text, flags=re.S)
    return re.sub(r"(?m)(?:#|//).*$", "", text)


def unit_refusals(files: dict[str, bytes], args: list[str]) -> list[str]:
    """What the unit itself refuses in a request, whoever sent it (awb/labterraform.py checks the same on the side
    of the session, which the unit does not rely on): a configuration in JSON, a provisioner or a connection block
    in any .tf file, an apply without a plan file."""
    out = []
    for name in sorted(files):
        if name.endswith(".tf.json"):
            out.append(JSON_LINE % name)
        elif name.endswith(".tf") and _PROVISIONER.search(_hcl(files[name].decode("utf-8", "replace"))):
            out.append(PROVISIONER_LINE % name)
    if args[0] == "apply" and not any(re.fullmatch(PLAN_FILE_RE, a) for a in args[1:]):
        out.append(APPLY_LINE)
    return out


def lock_refusals(folder: Path) -> list[str]:
    """The providers of the lock file of the folder that the unit runs with no credential: every one outside
    labterraform.PROVIDERS. No lock file: no provider to run."""
    from awb import labterraform

    try:
        text = (folder / ".terraform.lock.hcl").read_text(encoding="utf-8", errors="replace")
    except OSError:
        return []
    return [LOCK_LINE % n for n in _LOCK_PROVIDER.findall(text) if n not in labterraform.PROVIDERS]


def _refused(lines: list[str]) -> dict:
    text = "refused by the Terraform unit:\n" + "\n".join("- " + x for x in lines) + "\n"
    return {"code": 2, "out": "", "files": {}, "err": base64.b64encode(text.encode("utf-8")).decode("ascii")}


def _s3_backend(folder: Path) -> bool:
    """A .tf file of the folder itself declares a Terraform S3 backend."""
    try:
        return any(_BACKEND_S3.search(p.read_bytes()) for p in folder.glob("*.tf") if p.is_file())
    except OSError:
        return False


def _snapshot(folder: Path) -> dict[str, bytes]:
    out = {}
    for dirpath, dirs, names in os.walk(folder, followlinks=False):
        dirs[:] = [d for d in dirs if d not in (".terraform", ".awb-home")]
        for name in names:
            path = Path(dirpath) / name
            if path.is_file() and not path.is_symlink():
                out[path.relative_to(folder).as_posix()] = path.read_bytes()
    return out


def _changed(before: dict[str, bytes], folder: Path) -> dict[str, str]:
    return {k: base64.b64encode(v).decode("ascii") for k, v in _snapshot(folder).items() if before.get(k) != v}


def execute(req, terraform: str | None = None, mirror: str | None = None, work: str | None = None) -> dict:
    """The answer of the unit to one request: {"code", "out", "err", "files"} (base64)."""
    terraform, mirror = terraform or TERRAFORM, mirror or MIRROR
    rel, args, env, seconds, files = _check(req)
    started = time.monotonic()
    content = {name: base64.b64decode(b64, validate=True) for name, b64 in files.items()}
    refused = unit_refusals(content, args)
    if refused:
        env.clear()
        return _refused(refused)
    ws = Path(tempfile.mkdtemp(prefix="awb-tf-", dir=work))
    try:
        for name, data in content.items():
            path = ws / name
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(data)
        folder = ws / rel
        folder.mkdir(parents=True, exist_ok=True)
        refused = lock_refusals(folder)
        if refused:
            env.clear()
            return _refused(refused)
        home = ws / ".awb-home"
        home.mkdir()
        cfg = home / "terraform.rc"
        cfg.write_text('provider_installation {\n  filesystem_mirror {\n    path = "%s"\n  }\n}\n' % mirror,
                       encoding="utf-8")
        base_env = {"PATH": "/usr/bin:/bin", "HOME": str(home), "TF_CLI_CONFIG_FILE": str(cfg),
                    "TF_IN_AUTOMATION": "1", "TF_INPUT": "0", "CHECKPOINT_DISABLE": "1", "LANG": "C.UTF-8"}
        before = _snapshot(folder)
        moved = base64.b64decode(req["backend"], validate=True) if req.get("backend") else None
        was = record(moved)
        own_init = args[0] == "init"
        if was is not None:
            (folder / ".terraform").mkdir(exist_ok=True)
            (folder / BACKEND_RECORD).write_bytes(moved)
        # init gets no credential, except in a folder with an S3 backend: init reads its state in the OBS bucket
        # (ask 2026-12-11-tcp-bqxi-6)
        init_env = dict(base_env, **env) if _s3_backend(folder) or (was or {}).get("type") == "s3" else base_env
        extra = args[3:] if own_init else []
        # -upgrade rewrites the lock file to the newest provider of the mirror, so it takes no -lockfile=readonly (ask
        # 2026-12-16-tcp-bqxi-1); the lock file comes back to the folder with the other changed files
        lock = [] if "-upgrade" in extra else ["-lockfile=readonly"]
        init = subprocess.run([terraform, "-chdir=%s" % folder, "init", "-input=false", "-no-color"] + lock + extra,
                              env=init_env,
                              capture_output=True, timeout=600, stdin=subprocess.DEVNULL)
        if init.returncode != 0:
            return {"code": init.returncode, "out": "", "files": {},
                    "err": base64.b64encode(b"terraform init in the unit failed:\n" + init.stdout + init.stderr
                                            ).decode("ascii")}
        if own_init:
            env.clear()
            left_record = record_of(folder)
            record(left_record)
            answer = {"code": 0, "out": base64.b64encode(init.stdout).decode("ascii"),
                      "err": base64.b64encode(init.stderr).decode("ascii"), "files": _changed(before, folder)}
            if left_record:
                answer["backend"] = base64.b64encode(left_record).decode("ascii")
            return answer
        refused = lock_refusals(folder)          # the lock file as the init left it
        if refused:
            env.clear()
            return _refused(refused)
        left = seconds - (time.monotonic() - started)
        if left <= 0:
            return {"code": 124, "out": "", "files": {},
                    "err": base64.b64encode(b"the credential of the run ran out").decode("ascii")}
        try:
            done = subprocess.run([terraform, "-chdir=%s" % folder] + args, env=dict(base_env, **env),
                                  capture_output=True, timeout=left, stdin=subprocess.DEVNULL)
            code, out, err = done.returncode, done.stdout, done.stderr
        except subprocess.TimeoutExpired as exc:
            code, out = 124, exc.stdout or b""
            err = (exc.stderr or b"") + b"\nkilled: the credential of the run ran out"
        env.clear()
        return {"code": code, "out": base64.b64encode(out).decode("ascii"),
                "err": base64.b64encode(err).decode("ascii"), "files": _changed(before, folder)}
    finally:
        shutil.rmtree(ws, ignore_errors=True)


def main(stdin=None, stdout=None) -> int:
    """awb lab tf-exec: the side of the unit; one request on standard input, one answer on standard output."""
    stdin = stdin or sys.stdin.buffer
    stdout = stdout or sys.stdout.buffer
    raw = stdin.read(MAX_IN + 1)
    try:
        if len(raw) > MAX_IN:
            raise ExecError("the request is larger than %d MB" % (MAX_IN // 1024 // 1024))
        try:
            req = json.loads(raw)
        except ValueError:
            raise ExecError("the request is no JSON") from None
        raw = b""
        answer = execute(req)
    except (ExecError, ValueError, OSError, subprocess.SubprocessError) as err:
        text = str(err) if isinstance(err, ExecError) else "the unit failed (%s)" % type(err).__name__
        answer = {"code": 2, "out": "", "files": {}, "err": base64.b64encode(text.encode()).decode("ascii")}
    stdout.write(json.dumps(answer).encode("utf-8"))
    stdout.flush()
    return 0
