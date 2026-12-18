"""Terraform in a lab run (dev ask 2026-12-09-tcp-bqxi-4; the key service side is awb/tcp/labtf.py).

    awb lab run terraform plan DIR [--tenant T]      plan with the run's credential; the tag, name and type check
                                                     (after -- it takes -lock=false, -refresh-only or
                                                     -refresh=false, ask -20); the masked
                                                     JSON of the plan stays in DIR/.awb-plan.json (ask -18)
    awb lab run terraform apply DIR [--tenant T]     plan, check, apply that plan; the run records what the state holds
                                                     (after -- it takes -refresh-only: the state alone, ask -13)
    awb lab run terraform destroy DIR [--tenant T]   plan -destroy, check, apply that plan; the run proves it gone
    awb lab run terraform init DIR [-- -migrate-state|-upgrade]   init with the state in an S3 backend on OBS; the flag
                                                     moves it into the bucket, or back without a backend block
    awb lab run terraform output DIR                 the outputs of DIR as JSON on standard output, nothing else there
    awb lab run terraform record DIR [--tenant T]    report the state again without a credential (ask
                                                     2026-12-10-tcp-bqxi-10): what a report missed is recorded
    awb lab run terraform import DIR ADDRESS ID      terraform import of a live create of the run of a type of
                                                     IMPORT_TYPES (ask 2026-12-15-tcp-bqxi-13 point 2)
    awb lab run terraform state-rm DIR ADDRESS       terraform state rm of one resource the run recorded from
                                                     Terraform, no cloud call: the run keeps it as a live create and
                                                     the end deletes it (asks of tcp-bqxi, 2026-12-15)

DIR is a folder of the project in which `terraform init` ran already (init needs no credential; the provider comes
from the mirror /srv/terraform-mirror). Inside the open run of the project the client asks the key service for a
temporary AK/SK and security token of the run's tenant (IAM, at most one hour, with the rights of the types the
folder names: `folder_types`) and hands it to the Terraform process
alone, in its environment: OS_ACCESS_KEY, OS_SECRET_KEY, OS_SECURITY_TOKEN, OS_AUTH_URL, OS_REGION_NAME,
OS_PROJECT_NAME and OS_DOMAIN_ID (without it the provider signs IAM calls for the project and IAM refuses them). It is never written to a file and never printed: every line of Terraform's output passes the mask
of the three values and the lab screen (labsecrets) before it reaches the session or the run log, and the process is
killed when the credential runs out. The environment is built from nothing: no TF_LOG, no proxy, no CA file, a HOME
of its own and a CLI config of its own that installs from the mirror only (no dev_overrides).

Before the credential is asked for, the folder is checked (`check_dir`): the lock file names the OpenTelekomCloud
provider and at most the archive provider, every installed provider file is the one of the mirror (SHA-256 against
its zip), a provider block
sets only region, alias, project_name, tenant_name or max_retries (never an auth_url, a key, a token or an
endpoint) and there is no .tf.json (its provider block is not checked). The plan is checked before an apply
(`plan_check`): every resource and data source is of the OpenTelekomCloud provider (or the data source archive_file,
which zips files of the folder into the folder), there is no provisioner and no
import, a create is of a type the end can delete (TF_DELETES of the key service), carries the tags awb-project
(the project code) and awb-expiry when its type takes tags and has a name with the project code, and an update or a
delete touches only a resource the run recorded from Terraform, a role assignment goes to a group of the run and
grants no administrator role, an agency names none and a custom role allows no IAM action. A key pair gives its public
key and a CCE cluster keeps its admin key out of the state and takes its volumes along (`_cce_refusals`). A plan that fails the
check is never applied.

After an apply (also a failed one) the client reads the state (`terraform show -json`) and reports every managed
resource to the key service, which records it as a create of the run with its REST delete; notes/lab-runs/<run>.terraform
keeps the folder. `awb lab run end` first runs the destroy of each such folder (after the key service said the end
is not held), then the end of the key service deletes what is left and proves every create gone with a read.

On a sealed host Terraform never runs as the session's uid (dev ask 2026-12-09-tcp-bqxi-7): the egress filter keeps
that uid off the TCP API. With tf_user in the host file each command runs in a transient unit of that uid
(awb/labtfexec.py), whose egress table allows only the eu-de API hosts on tcp 443; the folder goes to the unit on
standard input and the state and the plan file come back. The session cannot read the environment of a process of
another uid. Without the line (a host without the seal, the tests) Terraform runs as the calling uid.
"""
from __future__ import annotations

import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time
import zipfile
from pathlib import Path

from awb import labclient
from awb.labclient import LabClientError

TERRAFORM = "/usr/bin/terraform"
MIRROR = Path("/srv/terraform-mirror")
PROVIDER = "registry.terraform.io/opentelekomcloud/opentelekomcloud"
ARCHIVE = "registry.terraform.io/hashicorp/archive"
"""The archive provider (ask 2026-12-10-tcp-bqxi-7): only its data source archive_file, which zips files of the
folder into the folder and reaches nothing; it takes no provider block and no credential."""
PROVIDERS = (PROVIDER, ARCHIVE)
LOCAL_DATA = ("archive_file",)
"""Data sources of a provider other than OpenTelekomCloud a plan may read."""
PROVIDER_KEYS = frozenset({"region", "alias", "project_name", "tenant_name", "max_retries"})
TYPE_PREFIX = "opentelekomcloud_"
TAG_PROJECT, TAG_EXPIRY = "awb-project", "awb-expiry"
TF_SUFFIX = ".terraform"
"""notes/lab-runs/<run>.terraform: the folders of the run's Terraform, one per line, relative to the project."""
SLACK = 60
"""Seconds before the credential runs out at which the Terraform process is killed."""
OUTPUT_MAX = 400 * 1024
MAX_SCAN = 2000
EXIT_OK, EXIT_REFUSED, EXIT_LEFT = labclient.EXIT_OK, labclient.EXIT_REFUSED, labclient.EXIT_LEFT


# --------------------------------------------------------------------------- the folder before any credential


def _folder(root: Path, given: str) -> tuple[Path, str]:
    """(absolute folder, path relative to the project) of DIR: a real folder inside the project, no link on the
    way."""
    root = Path(os.path.realpath(root))
    where = Path(os.path.abspath(given))
    if not where.is_relative_to(root) or where == root:
        raise LabClientError("refused: DIR is a folder inside the project folder (the Terraform of the project)")
    if os.path.realpath(where) != str(where) or not where.is_dir():
        raise LabClientError("refused: DIR is a folder of the project, no link and no file")
    rel = where.relative_to(root).as_posix()
    if not re.fullmatch(r"[A-Za-z0-9_.-]{1,64}(?:/[A-Za-z0-9_.-]{1,64}){0,7}", rel) or ".." in rel.split("/"):
        raise LabClientError("refused: the path of DIR takes letters, digits, dots, dashes and underscores, at most "
                             "eight levels")
    return where, rel


def _tf_files(folder: Path) -> list[Path]:
    out = []
    for base, dirs, files in os.walk(folder):
        dirs[:] = sorted(d for d in dirs if d != ".terraform" and not d.startswith("."))
        for name in sorted(files):
            if name.endswith((".tf", ".tf.json")):
                out.append(Path(base) / name)
                if len(out) > MAX_SCAN:
                    raise LabClientError("refused: more than %d Terraform files under DIR" % MAX_SCAN)
    return out


def _blocks(text: str, head: re.Pattern) -> list[str]:
    """The bodies of the blocks that `head` opens (up to its `{`), by brace count; strings and comments are taken
    out first."""
    out = []
    for m in head.finditer(text):
        depth, i = 1, m.end()
        while i < len(text) and depth:
            depth += {"{": 1, "}": -1}.get(text[i], 0)
            i += 1
        out.append(text[m.end():i - 1])
    return out


def _plain_hcl(text: str) -> str:
    """HCL with comments removed and every string literal emptied, so a brace or a word inside a string counts
    nowhere."""
    text = re.sub(r"/\*.*?\*/", " ", text, flags=re.S)
    text = re.sub(r'"(?:[^"\\\n]|\\.)*"', '""', text)
    text = re.sub(r"<<-?\s*([A-Za-z_]+)\n.*?\n\s*\1\b", '""', text, flags=re.S)
    return re.sub(r"(?m)(?:#|//).*$", "", text)


PROVIDER_HEAD = re.compile(r'(?m)^\s*provider\s+""\s*\{')


def _provider_refusals(path: Path, rel: str) -> list[str]:
    raw = path.read_text(encoding="utf-8", errors="replace")
    names = re.findall(r'(?m)^\s*provider\s+"([^"]*)"\s*\{', re.sub(r"/\*.*?\*/", " ", raw, flags=re.S))
    out = ["%s: a provider block of %s (only opentelekomcloud)" % (rel, n) for n in names if n != "opentelekomcloud"]
    for body in _blocks(_plain_hcl(raw), PROVIDER_HEAD):
        depth = 0
        for line in body.splitlines():
            if depth == 0:
                m = re.match(r"\s*([A-Za-z_][A-Za-z0-9_-]*)\s*(=|\{)", line)
                if m and (m.group(2) == "{" or m.group(1) not in PROVIDER_KEYS):
                    out.append("%s: the provider sets %s (only %s; the run gives the credential and the endpoint)"
                               % (rel, m.group(1), ", ".join(sorted(PROVIDER_KEYS))))
            depth += line.count("{") - line.count("}")
    return out


def _lock_providers(folder: Path) -> list[str]:
    try:
        text = (folder / ".terraform.lock.hcl").read_text(encoding="utf-8")
    except FileNotFoundError:
        raise LabClientError("refused: DIR has no .terraform.lock.hcl: run terraform init there first (it needs no "
                             "credential, the provider comes from the mirror)") from None
    return re.findall(r'(?m)^\s*provider\s+"([^"]+)"\s*\{', text)


def _binary(provider: str) -> str:
    return "terraform-provider-" + provider.rsplit("/", 1)[1]


def _mirror_package(version: str, provider: str = PROVIDER) -> dict[str, str] | None:
    """{file name: SHA-256} of every file in the mirror's zip of `provider` at `version` (the provider binary,
    README.md, LICENSE, CHANGELOG.md), None when the mirror has no such zip or it holds no provider binary.
    `terraform init` from the mirror unpacks the whole zip and the h1 hash of the lock file covers all of it (ask
    2026-12-09-tcp-bqxi-6)."""
    name = "%s_%s_linux_amd64.zip" % (_binary(provider), version)
    out: dict[str, str] = {}
    try:
        with zipfile.ZipFile(MIRROR / provider / name) as z:
            for member in z.infolist():
                if member.is_dir():
                    continue
                h = hashlib.sha256()
                with z.open(member) as fh:
                    for chunk in iter(lambda: fh.read(1 << 20), b""):
                        h.update(chunk)
                out[member.filename] = h.hexdigest()
    except (OSError, zipfile.BadZipFile, KeyError):
        return None
    if sum(1 for n in out if n.startswith(_binary(provider))) != 1:
        return None
    return out


def _sha256(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def _installed(folder: Path) -> list[str]:
    """Refusals of the providers installed under DIR/.terraform/providers: only the OpenTelekomCloud provider and
    the archive provider (PROVIDERS), each file a regular file equal to the file of the same name in the mirror's zip
    (the binary, README.md, LICENSE, CHANGELOG.md), and the binary there."""
    out = []
    base = folder / ".terraform" / "providers"
    if not base.is_dir():
        return ["DIR has no installed provider: run terraform init there first"]
    packages: dict[tuple, dict[str, str] | None] = {}
    seen: dict[str, set] = {}
    for dirpath, dirs, files in os.walk(base, followlinks=False):
        here = Path(dirpath)
        for d in dirs:
            if (here / d).is_symlink():
                out.append("the provider folder %s is a link" % (here / d).relative_to(folder))
        for f in files:
            path = here / f
            rel = path.relative_to(base).as_posix()
            parts = rel.split("/")
            provider = "/".join(parts[:3])
            if len(parts) != 6 or provider not in PROVIDERS:
                out.append("an installed provider other than opentelekomcloud and archive: %s" % rel)
                continue
            version = (parts[3], provider)
            if path.is_symlink() or not path.is_file():
                out.append("the provider binary %s is no regular file" % rel)
                continue
            if version not in packages:
                packages[version] = _mirror_package(*version)
            package = packages[version]
            want = package.get(parts[5]) if package else None
            if want is None:
                out.append("the provider file %s is not in the mirror's package %s" % (rel, MIRROR))
            elif _sha256(path) != want:
                out.append("the provider file %s is not the one of the mirror %s" % (rel, MIRROR))
            else:
                seen.setdefault("/".join(parts[:5]), set()).add(parts[5])
    for where, names in sorted(seen.items()):
        # every file must be one of the zip; a README the folder lacks changes nothing that runs
        if not any(n.startswith(_binary("/".join(where.split("/")[:3]))) for n in names):
            out.append("the provider binary of %s is missing: run terraform init there again" % where)
    return out


LOCAL_SOURCE = re.compile(r'(?m)^\s*source\s*=\s*"(\.{1,2}/[^"]*)"')
"""The source of a module block that is a folder of the project (./x, ../x)."""


def _inside(root: Path, where: Path, given: str) -> Path:
    where = Path(os.path.realpath(where))
    if not where.is_relative_to(Path(os.path.realpath(root))):
        raise LabClientError("refused: a module of DIR lies outside the project folder (%s)" % given)
    return where


def _modules(folder: Path, root: Path) -> list[Path]:
    """The folders of the local modules of DIR, each inside the project: those terraform init recorded and those
    the module blocks of the .tf files name, followed through every module (ask 2026-12-10-tcp-bqxi-13: a module
    added after the last init was missing from modules.json, so the unit never got it)."""
    out: list[Path] = []
    try:
        data = json.loads((folder / ".terraform" / "modules" / "modules.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        data = {}
    for m in data.get("Modules") or [] if isinstance(data, dict) else []:
        d = m.get("Dir") if isinstance(m, dict) else None
        if isinstance(d, str) and d not in ("", "."):
            out.append(_inside(root, folder / d, d))
    todo, seen = [Path(os.path.realpath(folder))], set()
    while todo:
        here = todo.pop()
        if here in seen:
            continue
        seen.add(here)
        for path in _tf_files(here):
            raw = re.sub(r"/\*.*?\*/", " ", path.read_text(encoding="utf-8", errors="replace"), flags=re.S)
            for src in LOCAL_SOURCE.findall(raw):
                where = _inside(root, path.parent / src.split("//", 1)[0], src)
                if where.is_dir():
                    out.append(where)
                    todo.append(where)
                if len(seen) > MAX_SCAN:
                    raise LabClientError("refused: more than %d module folders under DIR" % MAX_SCAN)
    return list(dict.fromkeys(out))


def config_tree(folder: Path, root: Path) -> list[Path]:
    """What goes to the Terraform unit: the top folder of DIR in the project (terraform/ of terraform/lab/hub), so
    the data files a module reads with file() are there too, and every local module outside it."""
    real_root = Path(os.path.realpath(root))
    rel = Path(os.path.realpath(folder)).relative_to(real_root)
    top = real_root / rel.parts[0]
    return [top] + [m for m in _modules(folder, root) if not m.is_relative_to(top)]


BLOCK_HEAD = re.compile(r'(?m)^\s*(resource|data)\s+"([A-Za-z0-9_-]{1,80})"\s+"')


BACKEND_S3 = re.compile(r'\bbackend\s+"s3"\s*\{')
BACKEND_S3_TYPE = "awb_backend_s3"
"""The pseudo data type that asks the key service for the rights of a Terraform S3 backend on OBS."""
CHECKSUM_ENV = ("AWS_REQUEST_CHECKSUM_CALCULATION", "AWS_RESPONSE_CHECKSUM_VALIDATION")
"""The two checksum settings of the AWS SDK a session may set for a run (when_required or when_supported); the run
passes them to Terraform unchanged, every other AWS_* variable comes from the run's credential."""
CHECKSUM_VALUES = ("when_required", "when_supported")


def folder_types(folder: Path, root: Path) -> tuple[list[str], list[str]]:
    """(resource types, data source types) the .tf files of DIR and its modules name: what the credential of the run
    gets rights for (ask 2026-12-10-tcp-bqxi-1). A plan of any other type is refused."""
    found: dict[str, set] = {"resource": set(), "data": set()}
    for where in [folder] + _modules(folder, root):
        for path in _tf_files(where):
            raw = re.sub(r"/\*.*?\*/", " ", path.read_text(encoding="utf-8", errors="replace"), flags=re.S)
            for kind, rtype in BLOCK_HEAD.findall(raw):
                found[kind].add(rtype)
            if where == folder and BACKEND_S3.search(raw):
                # the state in an OBS bucket of the lab tenant: the credential gets the object rights of a state
                # (ask 2026-12-11-tcp-bqxi-6/-7)
                found["data"].add(BACKEND_S3_TYPE)
    return sorted(found["resource"]), sorted(found["data"])


def check_dir(folder: Path, root: Path) -> list[str]:
    """What keeps a Terraform folder from a credential: [] when it may run."""
    out = []
    names = _lock_providers(folder)
    out += ["the lock file names the provider %s (only %s)" % (n, " and ".join(PROVIDERS)) for n in names
            if n not in PROVIDERS]
    if PROVIDER not in names:
        out.append("the lock file does not name %s" % PROVIDER)
    out += _installed(folder)
    for where in [folder] + _modules(folder, root):
        for path in _tf_files(where):
            rel = path.relative_to(root).as_posix()
            if path.name.endswith(".tf.json"):
                out.append("%s: a .tf.json file (write it as .tf)" % rel)
                continue
            out += _provider_refusals(path, rel)
    return list(dict.fromkeys(out))


# --------------------------------------------------------------------------- the plan check


def _walk_config(module: dict, out: list[str], prefix: str = "") -> None:
    for r in module.get("resources") or []:
        if not isinstance(r, dict):
            continue
        addr = prefix + str(r.get("address") or r.get("type"))
        local = r.get("mode") == "data" and r.get("type") in LOCAL_DATA
        if not local and not str(r.get("type") or "").startswith(TYPE_PREFIX):
            out.append("%s: type %s is not of the OpenTelekomCloud provider" % (addr, r.get("type")))
        if r.get("provisioners"):
            out.append("%s: a provisioner (local-exec, remote-exec, file) never runs with the run's credential" % addr)
    for name, call in (module.get("module_calls") or {}).items():
        if isinstance(call, dict) and isinstance(call.get("module"), dict):
            _walk_config(call["module"], out, "%smodule.%s." % (prefix, name))


NAME_FREE = ("opentelekomcloud_cts_tracker_v3", "opentelekomcloud_identity_protocol_v3",
             "opentelekomcloud_fgs_trigger_v2", "opentelekomcloud_smn_subscription_v2",
             "opentelekomcloud_identity_login_policy_v3", "opentelekomcloud_identity_password_policy_v3",
             "opentelekomcloud_identity_protection_policy_v3", "opentelekomcloud_identity_acl_v3",
             "opentelekomcloud_rms_resource_recorder_v1")
"""Types whose name the platform fixes (the CTS tracker is always "system", a federation protocol is saml or oidc
below an identity provider that carries the code, a trigger has no name): the plan takes no project code in it."""
NAME_KEYS = {"opentelekomcloud_identity_role_v3": "display_name",
             "opentelekomcloud_identity_mapping_v3": "mapping_id",
             "opentelekomcloud_cts_event_notification_v3": "notification_name"}
"""Types whose name is an attribute other than name (ask 2026-12-10-tcp-bqxi-7)."""
NO_HYPHEN = frozenset(("opentelekomcloud_cts_event_notification_v3",))
"""Types whose name the platform takes without a hyphen (CTS refuses one in the name of a key event notification,
ask 2026-12-15-tcp-bqxi-7): the name carries the project code with an underscore (tcp_q7m4) or as it is."""


def _named(after: dict, rtype: str, project: str) -> str | None:
    """The refusal of a create's name: a bucket starts with the project code and a dash, any other name holds it."""
    if rtype in ("opentelekomcloud_obs_bucket",):
        name = after.get("bucket")
        return None if isinstance(name, str) and name.startswith(project + "-") else \
            "a bucket name starts with %s-" % project
    if rtype in NAME_FREE:
        return None
    key = NAME_KEYS.get(rtype, "name")
    name = after.get(key)
    if rtype in NAME_KEYS and not isinstance(name, str):
        return "its %s does not carry %s" % (key, project)
    if isinstance(name, str) and project not in name and not (
            rtype in NO_HYPHEN and project.replace("-", "_") in name):
        if rtype in NO_HYPHEN:
            return "its %s does not carry %s (or %s)" % (key, project, project.replace("-", "_"))
        return "its %s does not carry %s" % (key, project) if key != "name" else \
            "its name does not carry %s" % project
    return None


ADMIN_ROLES = frozenset(("te_admin", "secu_admin", "te_agency", "admin", "tenant administrator",
                         "security administrator", "agent operator", "full access", "fullaccess"))
"""Roles a run never grants (ask 2026-12-10-tcp-bqxi-1): the administrators of the account and of IAM, compared
without case; any role whose name starts with "IAM " counts too."""
ROLE_ASSIGNMENT = "opentelekomcloud_identity_role_assignment_v3"


def _admin(name) -> bool:
    return isinstance(name, str) and (name.strip().lower() in ADMIN_ROLES or name.strip().lower().startswith("iam "))


def _data_roles(plan: dict) -> dict[str, list[str]]:
    """{role id: [name, display_name]} of the data sources opentelekomcloud_identity_role_v3 the plan read."""
    out: dict[str, list[str]] = {}

    def walk(module):
        for r in (module or {}).get("resources") or []:
            if isinstance(r, dict) and r.get("mode") == "data" and r.get("type") == "opentelekomcloud_identity_role_v3":
                v = r.get("values") if isinstance(r.get("values"), dict) else {}
                if isinstance(v.get("id"), str):
                    out[v["id"]] = [str(v.get("name") or ""), str(v.get("display_name") or "")]
        for child in (module or {}).get("child_modules") or []:
            walk(child)
    for key in ("prior_state", "planned_values"):
        part = plan.get(key) if isinstance(plan.get(key), dict) else {}
        values = part.get("values") if key == "prior_state" else part
        if isinstance(values, dict):
            walk(values.get("root_module"))
    return out


ADMIN_GRANT_WINDOWS = (
    # ask 2026-12-15-tcp-bqxi-10, owner's word 2026-12-15: "да, открывай до удаления стенда". te_admin and secu_admin
    # to a group of this one run (made by Terraform, by a call or imported), until the stand removal 2026-12-16
    # 19:00 MEZ. Any other run, tenant, project, group, role or a later time stays refused.
    {"project": "tcp-bqxi", "tenants": frozenset(("tcp-10503", "test-10503")), "run": "run-20261214-113019-nx35",
     "roles": frozenset(("te_admin", "secu_admin")), "until": 1797444000.0},  # 2026-12-16T18:00:00Z
)


def _admin_window(project, tenant, run, now: float | None = None) -> frozenset:
    """The administrator roles a plan of this project, tenant and run may grant to a group of the run now."""
    now = time.time() if now is None else now
    for w in ADMIN_GRANT_WINDOWS:
        if project == w["project"] and tenant in w["tenants"] and run == w["run"] and now < w["until"]:
            return w["roles"]
    return frozenset()


def _grant_refusals(plan: dict, have: set, groups_of_run: set | None = None,
                    admin_ok: frozenset = frozenset()) -> list[str]:
    """The IAM rules of a plan: a role assignment goes to a group this plan makes, the run recorded from Terraform
    or the run made by a call (`groups_of_run`: the live creates of the run the key service lists as importable,
    so also a group this plan imports; ask 2026-12-15-tcp-bqxi-6) and never grants an administrator role; an agency
    names no such role; a custom role allows no IAM action."""
    out: list[str] = []
    mine = set(have) | set(groups_of_run or ())
    roles = _data_roles(plan)
    changes = [rc for rc in plan.get("resource_changes") or [] if isinstance(rc, dict)
               and rc.get("mode") == "managed" and "create" in ((rc.get("change") or {}).get("actions") or [])]
    makes_group = any(rc.get("type") == "opentelekomcloud_identity_group_v3" for rc in changes)
    makes_role = any(rc.get("type") == "opentelekomcloud_identity_role_v3" for rc in changes)
    for rc in changes:
        addr, rtype = str(rc.get("address")), str(rc.get("type"))
        change = rc["change"]
        after = change.get("after") if isinstance(change.get("after"), dict) else {}
        unknown = change.get("after_unknown") if isinstance(change.get("after_unknown"), dict) else {}
        if rtype == ROLE_ASSIGNMENT:
            if after.get("user_id") or unknown.get("user_id"):
                out.append("%s: a role assignment to a user (only to a group of the run)" % addr)
            group = after.get("group_id")
            if unknown.get("group_id") is True:
                if not makes_group:
                    out.append("%s: its group is not one this plan makes" % addr)
            elif not isinstance(group, str) or group not in mine:
                out.append("%s: it grants to a group this run did not make" % addr)
            role = after.get("role_id")
            if unknown.get("role_id") is True:
                if not makes_role:
                    out.append("%s: its role is neither read by name nor a custom role of this plan" % addr)
            elif not isinstance(role, str) or role not in roles:
                out.append("%s: its role is not read by name with the data source "
                           "opentelekomcloud_identity_role_v3" % addr)
            elif any(_admin(n) for n in roles[role]) and not (
                    isinstance(group, str) and group in mine and unknown.get("group_id") is not True
                    and roles[role][0].strip().lower() in admin_ok):     # the system name: te_admin, secu_admin
                out.append("%s: it grants the administrator role %s" % (addr, [n for n in roles[role] if n][0]))
        elif rtype == "opentelekomcloud_identity_agency_v3":
            names = list(after.get("domain_roles") or [])
            for pr in after.get("project_role") or []:
                if isinstance(pr, dict):
                    names += list(pr.get("roles") or [])
            bad = sorted({n for n in names if _admin(n)})
            if bad:
                out.append("%s: the agency grants the administrator role %s" % (addr, ", ".join(bad)))
        elif rtype == "opentelekomcloud_identity_role_v3":
            actions = [a for st in after.get("statement") or [] if isinstance(st, dict)
                       for a in st.get("action") or []]
            bad = sorted({a for a in actions if not isinstance(a, str)
                          or (a.lower().startswith(("iam:", "*")) and a.lower() not in ROLE_IAM_ALLOWED)})
            if bad:
                out.append("%s: the custom role allows %s (no IAM action and no wildcard service)"
                           % (addr, ", ".join(map(str, bad))))
    return out



ROLE_IAM_ALLOWED = frozenset(a.lower() for a in (
    "iam:identityProviders:getOpenIDConnectConfig", "iam:identityProviders:updateOpenIDConnectConfig"))
"""The only IAM actions a custom role of a lab plan may carry, each named exactly (no wildcard): the signing key
rotation of an OpenID Connect provider by a FunctionGraph function with an agency (dev ask 2026-12-11-tcp-bqxi-12)."""

IMPORT_TYPES = ("opentelekomcloud_enterprise_project_v1", "opentelekomcloud_identity_group_v3",
                "opentelekomcloud_identity_provider", "opentelekomcloud_vpc_v1", "opentelekomcloud_vpc_subnet_v1",
                "opentelekomcloud_vpc_secgroup_v3", "opentelekomcloud_vpc_secgroup_rule_v3",
                "opentelekomcloud_networking_secgroup_v2", "opentelekomcloud_obs_bucket")
"""Types a plan (or `awb lab run terraform import`) may import, and only by an id the open run recorded: an
enterprise project cannot be deleted, so a rebuild in the same run meets the disabled one (ask 2026-12-14-tcp-bqxi-4);
a group, an identity provider, a VPC, a subnet, a security group or rule or an OBS bucket (by its name) a call or
Terraform of the run made (asks of tcp-bqxi, 2026-12-15, -13 and -16) by an id the key service lists as importable
(labtf.importable, a live create of the run). The imported resource may be updated in place in the same plan, never
deleted or replaced; the report after the apply moves its record over to Terraform, so the end deletes it once."""


APPLY_FLAGS = ("-refresh-only",)
"""What an apply of the session may add after -- (ask 2026-12-15-tcp-bqxi-13 point 4): the plan it applies refreshes
the state only, and its check refuses any resource change."""


NODE_POOL = "opentelekomcloud_cce_node_pool_v3"
TAG_KEYS = {NODE_POOL: "user_tags"}
"""Types whose tags are an attribute other than tags: a node pool hands user_tags to the servers of its nodes."""
PUBLIC_KEY_RE = re.compile(r"^(?:ssh-|ecdsa-sha2-)[a-z0-9-]+ [A-Za-z0-9+/=]+(?: [^\n]*)?$")
CLUSTER_STORAGE = ("delete_efs", "delete_evs", "delete_obs", "delete_sfs")
CLUSTER_NETWORK = ("delete_eni", "delete_net")


def _cluster_takes_all(after: dict) -> bool:
    """True when the provider's delete of this CCE cluster takes what the cluster made: both delete_all_* "true", or
    without them each single flag. One delete_all_* alone makes the provider pass over the single flags."""
    both = [after.get("delete_all_storage"), after.get("delete_all_network")]
    if any(v not in (None, "", "false") for v in both):
        return both == ["true", "true"]
    return all(after.get(k) in ("true", "block") for k in CLUSTER_STORAGE + CLUSTER_NETWORK)


def _cce_refusals(rtype: str, after: dict) -> list[str]:
    """The rules of a CCE cluster and a key pair (ask 2026-12-14-tcp-bqxi-12): no private key in the plan or the
    state, and nothing the destroy leaves behind or deletes though the run did not make it."""
    out = []
    if rtype == "opentelekomcloud_compute_keypair_v2":
        key = after.get("public_key")
        if not isinstance(key, str) or not PUBLIC_KEY_RE.match(key.strip()):
            out.append("its public_key is not given in the plan (without one the platform makes the pair and the "
                       "private key lands in the state)")
        if after.get("shared") is True:
            out.append("a key pair of this name and key is there already: the run did not make it")
    elif rtype == "opentelekomcloud_cce_cluster_v3":
        if after.get("ignore_certificate_users_data") is not True:
            out.append("set ignore_certificate_users_data = true (else the private key of the cluster's admin lands "
                       "in the state)")
        if after.get("authenticating_proxy"):
            out.append("authenticating_proxy carries a private key")
        if not _cluster_takes_all(after):
            out.append('set delete_all_storage = "true" and delete_all_network = "true" (else the destroy leaves the '
                       "volumes and load balancers the cluster made)")
        if after.get("enable_deletion_protection") is True:
            out.append("enable_deletion_protection keeps the cluster from its delete")
    elif rtype == NODE_POOL and after.get("password"):
        out.append("password lands in the state in plain form: log in with key_pair")
    return out


def _import_ok(rtype: str, importing, have: set, importable: dict) -> bool:
    if rtype not in IMPORT_TYPES or not isinstance(importing, dict) or not isinstance(importing.get("id"), str):
        return False
    rid = importing["id"]
    if rtype == "opentelekomcloud_enterprise_project_v1" and rid in have:
        return True
    ids = importable.get(rtype) if isinstance(importable, dict) else None
    return isinstance(ids, list) and rid in ids


def plan_check(plan: dict, project: str, recorded: list[str], types: list[str], destroy: bool = False,
               importable: dict | None = None, tenant: str | None = None, run: str | None = None,
               now: float | None = None, refresh_only: bool = False) -> list[str]:
    """The refusals of a plan (`terraform show -json PLAN`): [] when it may be applied. `importable` is {type: ids}
    of the key service (labtf.importable): the live creates of the run a plan may import. A `refresh_only` plan
    (ask 2026-12-15-tcp-bqxi-13 point 4) changes the state alone: any resource change in it is refused."""
    groups = (importable or {}).get("opentelekomcloud_identity_group_v3") if isinstance(importable, dict) else None
    out: list[str] = _grant_refusals(plan, set(recorded), set(g for g in groups or [] if isinstance(g, str)),
                                     _admin_window(project, tenant, run, now))
    config = plan.get("configuration") if isinstance(plan.get("configuration"), dict) else {}
    if isinstance(config.get("root_module"), dict):
        _walk_config(config["root_module"], out)
    for key, pc in (config.get("provider_config") or {}).items():
        if isinstance(pc, dict) and pc.get("full_name") == ARCHIVE and pc.get("name") == "archive":
            if pc.get("expressions"):
                out.append("provider %s sets %s (the archive provider takes nothing)"
                           % (key, ", ".join(sorted(pc["expressions"]))))
            continue
        if not isinstance(pc, dict) or pc.get("name") != "opentelekomcloud":
            out.append("provider %s is not opentelekomcloud" % key)
            continue
        extra = sorted(set(pc.get("expressions") or {}) - PROVIDER_KEYS)
        if extra:
            out.append("provider %s sets %s" % (key, ", ".join(extra)))
    known, have = set(types), set(recorded)
    if refresh_only:
        for rc in plan.get("resource_changes") or []:
            actions = ((rc.get("change") or {}).get("actions") or []) if isinstance(rc, dict) else ["?"]
            if actions not in (["no-op"], ["read"]):
                out.append("%s: a refresh-only apply changes the state alone, this plan would %s it"
                           % (rc.get("address") if isinstance(rc, dict) else "?", "/".join(map(str, actions))))
    for rc in plan.get("resource_changes") or []:
        if not isinstance(rc, dict):
            continue
        addr, rtype = str(rc.get("address")), str(rc.get("type"))
        change = rc.get("change") if isinstance(rc.get("change"), dict) else {}
        actions = change.get("actions") or []
        importing = change.get("importing") or rc.get("importing")
        imported = bool(importing) and _import_ok(rtype, importing, have, importable or {})
        if importing and not imported:
            out.append("%s: an import adopts a resource the run did not make" % addr)
        elif imported and "delete" in actions and rtype != "opentelekomcloud_enterprise_project_v1":
            out.append("%s: an imported resource is updated in place at most, never deleted or replaced" % addr)
        if rc.get("mode") != "managed" or actions in (["no-op"], ["read"]):
            continue
        if not rtype.startswith(TYPE_PREFIX):
            out.append("%s: type %s is not of the OpenTelekomCloud provider" % (addr, rtype))
            continue
        if "create" in actions:
            if destroy:
                out.append("%s: a destroy plan that creates" % addr)
            if rtype not in known:
                out.append("%s: the end of a run cannot delete type %s yet (ask development to add it)" % (addr, rtype))
            after = change.get("after") if isinstance(change.get("after"), dict) else {}
            unknown = change.get("after_unknown") if isinstance(change.get("after_unknown"), dict) else {}
            tag_key = TAG_KEYS.get(rtype, "tags")
            if tag_key in after or tag_key in unknown or rtype in TAG_KEYS:
                tags = after.get(tag_key) if isinstance(after.get(tag_key), dict) else {}
                if unknown.get(tag_key) is True or tags.get(TAG_PROJECT) != project or not tags.get(TAG_EXPIRY):
                    out.append("%s: %s %s=%s and %s=DATE are missing" % (addr, tag_key, TAG_PROJECT, project,
                                                                         TAG_EXPIRY))
            why = _named(after, rtype, project)
            if why:
                out.append("%s: %s" % (addr, why))
        if "create" in actions or "update" in actions:
            after = change.get("after") if isinstance(change.get("after"), dict) else {}
            out += ["%s: %s" % (addr, why) for why in _cce_refusals(rtype, after)]
        if "delete" in actions or "update" in actions:
            before = change.get("before") if isinstance(change.get("before"), dict) else {}
            if imported and actions == ["update"] and str(before.get("id")) == importing["id"]:
                continue        # the update in place of what this plan imports from the run's own creates
            if str(before.get("id")) not in have:
                out.append("%s: it changes or deletes a resource this run did not record from Terraform" % addr)
    return list(dict.fromkeys(out))


STATE_ATTRS = ("pool_id", "policy_id", "vpc_id", "bucket", "instance_id", "route_table_id", "attachment_id", "group_id", "role_id",
               "domain_id", "project_id", "tracker_name", "provider_id", "protocol", "function_urn", "type",
               "destination", "cluster_id")
"""The attributes of a state row a delete of the key service needs (labtf.TF_DELETES)."""


def _attrs(values: dict) -> dict:
    out = {k: values[k] for k in STATE_ATTRS if isinstance(values.get(k), str) and values[k]}
    if values.get("worm_policy") or values.get("object_lock_enabled") is True:
        out["worm"] = "true"      # a WORM bucket: the owner's word of 2026-12-09 lets it stay (labtf.TF_KEPT)
    return out


def state_rows(state: dict) -> list[dict]:
    """The managed resources of `terraform show -json` (the state): type, address, id and the attributes a delete
    needs."""
    out = []

    def walk(module):
        for r in module.get("resources") or []:
            if not isinstance(r, dict) or r.get("mode") != "managed":
                continue
            values = r.get("values") if isinstance(r.get("values"), dict) else {}
            rid = values.get("id")
            # every managed resource goes to the run, also one without an id (the service keeps and lists it)
            out.append({"type": str(r.get("type")), "address": str(r.get("address")),
                        "id": rid if isinstance(rid, str) else "", "attrs": _attrs(values)})
        for child in module.get("child_modules") or []:
            if isinstance(child, dict):
                walk(child)

    values = state.get("values") if isinstance(state.get("values"), dict) else {}
    if isinstance(values.get("root_module"), dict):
        walk(values["root_module"])
    return out


# --------------------------------------------------------------------------- the process


class _Cred:
    """The credential of one Terraform command, in memory only."""

    def __init__(self, answer: dict):
        self.values = [answer[k] for k in ("access", "secret", "securitytoken")]
        self.env = {"OS_ACCESS_KEY": answer["access"], "OS_SECRET_KEY": answer["secret"],
                    "OS_SECURITY_TOKEN": answer["securitytoken"], "OS_AUTH_URL": str(answer["auth_url"]),
                    "OS_REGION_NAME": str(answer["region"]), "OS_PROJECT_NAME": str(answer["project_name"])}
        domain = answer.get("domain_id")
        if isinstance(domain, str) and re.fullmatch(r"[0-9a-f]{32}", domain):
            # the provider's IAM calls go to the account, not the project (ask 2026-12-10-tcp-bqxi-21)
            self.env["OS_DOMAIN_ID"] = domain
        # the same temporary key for an S3 backend on OBS, and the checksum settings of the session (ask
        # 2026-12-11-tcp-bqxi-6/-7)
        self.env.update({"AWS_ACCESS_KEY_ID": answer["access"], "AWS_SECRET_ACCESS_KEY": answer["secret"],
                         "AWS_SESSION_TOKEN": answer["securitytoken"]})
        for name in CHECKSUM_ENV:
            # OBS refuses the newer default checksums of the AWS SDK: when the session sets nothing the run sends
            # when_required (ask 2026-12-18-tcp-bqxi-2: a state rm failed for the missing two variables)
            value = os.environ.get(name, CHECKSUM_VALUES[0])
            if value in CHECKSUM_VALUES:
                self.env[name] = value
        self.until = time.monotonic() + max(0, int(answer.get("seconds") or 0) - SLACK)
        self.recorded = [str(i) for i in answer.get("recorded") or []]
        got = answer.get("importable") if isinstance(answer.get("importable"), dict) else {}
        self.importable = {str(t): [str(i) for i in ids] for t, ids in got.items() if isinstance(ids, list)}
        self.types = [str(t) for t in answer.get("types") or []]
        self.shape = str(answer.get("policy_shape") or "none named")

    def mask(self, text: str) -> str:
        for v in self.values:
            if v:
                text = text.replace(v, "[secret]")
        return text

    def forget(self) -> None:
        self.values = []
        self.env = {}


def _credential(root: Path, project: str, tenant: str, run: str, types: tuple[list[str], list[str]]) -> _Cred:
    answer = labclient._request({"op": "lab_run", "action": "credential", "project": project, "tenant": tenant,
                                 "run": run, "resources": types[0], "data": types[1]}, root)
    if not answer.get("ok"):
        reasons = answer.get("reasons")
        if isinstance(reasons, list) and reasons and all(isinstance(r, str) for r in reasons):
            # every reason in full, one per line (ask 2026-12-10-tcp-bqxi-25), each as the screen leaves it
            raise LabClientError("refused: the key service gives no credential for this folder (%d reasons):\n%s"
                                 % (len(reasons), "\n".join("  " + " ".join(labclient._safe_text(r).split())
                                                            for r in reasons)))
        raise LabClientError(labclient._service_error(answer))
    if not all(isinstance(answer.get(k), str) and answer.get(k) for k in ("access", "secret", "securitytoken",
                                                                         "auth_url", "region", "project_name")):
        raise LabClientError("the key service gave no usable credential: tell development (awb dev ask)")
    return _Cred(answer)


def _cli_config(home: Path) -> Path:
    cfg = home / "terraform.rc"
    cfg.write_text('provider_installation {\n  filesystem_mirror {\n    path = "%s"\n  }\n}\n' % MIRROR,
                   encoding="utf-8")
    return cfg


def tf_user() -> str:
    """The Terraform user of the host file (tf_user, awb-tf on a sealed host), "" without the line: then Terraform
    runs as the calling uid (a host without the seal, the tests). A host file that is there and cannot be read
    raises OSError: Terraform never runs as the session's uid by mistake (dev ask 2026-12-09-tcp-bqxi-7)."""
    from awb import config

    return config.host_conf(strict=True).get("tf_user", "").strip()


def _run(cred: _Cred | None, folder: Path, args: list[str], home: Path, root: Path | None = None
         ) -> tuple[int, str, str]:
    """(exit, stdout, stderr) of one Terraform command in `folder`, both masked; the credential only in its
    environment. Killed when the credential runs out (exit 124). With tf_user in the host file the command runs in
    a unit of that uid (awb/labtfexec.py), never as the session's uid."""
    user = tf_user()
    if user:
        return _run_unit(user, cred, folder, args, root or folder)
    env = {"PATH": "/usr/bin:/bin", "HOME": str(home), "TF_CLI_CONFIG_FILE": str(_cli_config(home)),
           "TF_IN_AUTOMATION": "1", "TF_INPUT": "0", "CHECKPOINT_DISABLE": "1", "LANG": "C.UTF-8"}
    if cred is not None:
        env.update(cred.env)
    left = (cred.until - time.monotonic()) if cred is not None else 600
    if left <= 0:
        return 124, "", "the credential of the run ran out: run the command again"
    try:
        done = subprocess.run([TERRAFORM, "-chdir=%s" % folder] + args, env=env, capture_output=True,
                              timeout=left, stdin=subprocess.DEVNULL)
        code, out, err = done.returncode, done.stdout, done.stderr
    except subprocess.TimeoutExpired as exc:
        code, out, err = 124, exc.stdout or b"", (exc.stderr or b"") + b"\nkilled: the credential of the run ran out"
    except OSError as exc:
        return 127, "", "terraform cannot be started (%s)" % type(exc).__name__
    env.clear()

    def text(raw) -> str:
        s = raw.decode("utf-8", errors="replace") if isinstance(raw, bytes) else str(raw or "")
        s = s.replace("\r", "")
        return cred.mask(s) if cred is not None else s
    return code, text(out), text(err)


def _run_unit(user: str, cred: _Cred | None, folder: Path, args: list[str], root: Path) -> tuple[int, str, str]:
    from awb import labtfexec

    left = (cred.until - time.monotonic()) if cred is not None else 600
    if left <= 0:
        return 124, "", "the credential of the run ran out: run the command again"
    try:
        code, out, err = labtfexec.run_unit(user, root, folder, config_tree(folder, root), args,
                                            dict(cred.env) if cred is not None else {}, left)
    except labtfexec.ExecError as exc:
        return 125, "", str(exc)

    def text(raw: bytes) -> str:
        s = raw.decode("utf-8", errors="replace").replace("\r", "")
        return cred.mask(s) if cred is not None else s
    return code, text(out), text(err)


_SGR_RE = re.compile(r"\x1b\[[0-9;]{0,32}m")
"""The colour codes of Terraform: `terraform state rm` takes no -no-color and its error came in colour, so the whole
output was withheld and the reason of the failure was lost (ask 2026-12-18-tcp-bqxi-1)."""


def _show(text: str, limit: int = OUTPUT_MAX) -> str:
    text = labclient._safe_text(_SGR_RE.sub("", text).replace("\r\n", "\n"))
    return text if len(text) <= limit else "[first %d characters of %d]\n%s" % (limit, len(text), text[:limit])


def _json(code: int, out: str, what: str) -> dict:
    if code != 0:
        raise LabClientError("terraform show of the %s failed (exit %d)" % (what, code))
    try:
        data = json.loads(out)
    except ValueError:
        raise LabClientError("terraform show of the %s gave no JSON" % what) from None
    if not isinstance(data, dict):
        raise LabClientError("terraform show of the %s gave no JSON object" % what)
    return data


PLAN_JSON = ".awb-plan.json"
"""DIR/.awb-plan.json: the masked `terraform show -json` of the last plan the run made in DIR (ask
2026-12-15-tcp-bqxi-18), for a script of the project. The project's .gitignore keeps it out of git; the unit never
gets it (labtfexec.pack)."""
PLAN_JSON_NOTE = "# written by awb: the masked plan of a lab Terraform folder stays out of git"
SENSITIVE = "[sensitive]"


def _hide(value, marker):
    """`value` with every part `marker` (a *_sensitive or sensitive_values of Terraform) names as true hidden."""
    if marker is True:
        return SENSITIVE
    if isinstance(value, dict) and isinstance(marker, dict):
        return {k: _hide(v, marker.get(k)) for k, v in value.items()}
    if isinstance(value, list) and isinstance(marker, list):
        return [_hide(v, marker[i] if i < len(marker) else None) for i, v in enumerate(value)]
    return value


def _hide_module(module) -> None:
    if not isinstance(module, dict):
        return
    for r in module.get("resources") or []:
        if isinstance(r, dict) and "values" in r:
            r["values"] = _hide(r["values"], r.get("sensitive_values"))
    for child in module.get("child_modules") or []:
        _hide_module(child)


def masked_plan(plan: dict) -> dict:
    """The plan of `terraform show -json` with every value Terraform marks sensitive hidden, as the printed plan
    shows it: the before and after of a change, the values of the state and of the planned values, an output and a
    variable the configuration names sensitive. The credential and the lab screen come after it (`_write_plan`)."""
    plan = json.loads(json.dumps(plan))
    for key in ("resource_changes", "resource_drift"):
        for rc in plan.get(key) or []:
            change = rc.get("change") if isinstance(rc, dict) else None
            if isinstance(change, dict):
                for side in ("before", "after"):
                    if side in change:
                        change[side] = _hide(change[side], change.get(side + "_sensitive"))
    for oc in (plan.get("output_changes") or {}).values():
        if isinstance(oc, dict):
            for side in ("before", "after"):
                if side in oc:
                    oc[side] = _hide(oc[side], oc.get(side + "_sensitive"))
    for part in (plan.get("planned_values"), (plan.get("prior_state") or {}).get("values")
                 if isinstance(plan.get("prior_state"), dict) else None):
        if isinstance(part, dict):
            _hide_module(part.get("root_module"))
            for out in (part.get("outputs") or {}).values():
                if isinstance(out, dict) and out.get("sensitive") and "value" in out:
                    out["value"] = SENSITIVE
    config = plan.get("configuration") if isinstance(plan.get("configuration"), dict) else {}
    declared = ((config.get("root_module") or {}).get("variables") or {}) if isinstance(config.get("root_module"),
                                                                                     dict) else {}
    for name, var in (plan.get("variables") or {}).items():
        if isinstance(var, dict) and (declared.get(name) or {}).get("sensitive") and "value" in var:
            var["value"] = SENSITIVE
    return plan


def _write_plan(root: Path, folder: Path, plan: dict) -> None:
    """DIR/.awb-plan.json: the masked plan (sensitive values hidden, the credential masked before, the lab screen as
    the printed output), written whole or not at all; its line goes into the project's .gitignore first."""
    from awb import lablog

    lablog.ignore_line(root, PLAN_JSON, PLAN_JSON_NOTE)
    text = labclient._safe_text(json.dumps(masked_plan(plan), indent=1, sort_keys=True) + "\n")
    fd, tmp = tempfile.mkstemp(dir=folder, prefix=".awb-plan-")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as fh:
            fh.write(text)
        os.replace(tmp, folder / PLAN_JSON)
    except BaseException:
        try:
            os.unlink(tmp)
        except OSError:
            pass
        raise


def _remember(root: Path, run: str, rel: str) -> None:
    path = root / labclient.LOG_FOLDER / (run + TF_SUFFIX)
    have = folders(root, run)
    if rel not in have:
        with labclient._directory(root / labclient.LOG_FOLDER, create=True) as fd:
            labclient._write(fd, path.name, "".join("%s\n" % d for d in have + [rel]))


def folders(root: Path, run: str) -> list[str]:
    """The Terraform folders of the run (notes/lab-runs/<run>.terraform), relative to the project."""
    try:
        with labclient._directory(root / labclient.LOG_FOLDER) as fd:
            text = labclient._read(fd, run + TF_SUFFIX, 64 * 1024)
    except FileNotFoundError:
        return []
    return [d for d in (line.strip() for line in text.splitlines())
            if re.fullmatch(r"[A-Za-z0-9_.-]{1,64}(?:/[A-Za-z0-9_.-]{1,64}){0,7}", d) and ".." not in d.split("/")]


def _report(root: Path, project: str, tenant: str, run: str, rel: str, step: str, rows: list[dict]) -> dict:
    answer = labclient._request({"op": "lab_run", "action": "terraform", "project": project, "tenant": tenant,
                                 "run": run, "step": step, "dir": rel, "resources": rows}, root)
    if not answer.get("ok"):
        raise LabClientError(labclient._service_error(answer))
    return answer


def run_command(action: str, given: str, *, tenant: str | None = None, start: Path | None = None,
                say=None, extra: list[str] | None = None) -> int:
    """plan, apply or destroy of the Terraform folder `given` inside the open run: exit 0 done, 2 refused, 4 the
    apply or destroy failed (what the state holds is recorded all the same). `extra` are flags of a plan that only
    looks (labtfexec.PLAN_FLAGS)."""
    from awb import labtfexec

    extra = list(dict.fromkeys(extra or []))
    if extra and (action not in ("plan", "apply") or set(extra) - set(
            labtfexec.PLAN_FLAGS if action == "plan" else APPLY_FLAGS)
            or {"-refresh=false", "-refresh-only"} <= set(extra)):
        raise LabClientError("refused: plan takes %s after -- (-refresh=false not with -refresh-only), apply takes "
                             "%s, destroy takes nothing"
                             % (", ".join(labtfexec.PLAN_FLAGS), " and ".join(APPLY_FLAGS)))
    refresh_only = "-refresh-only" in extra
    say = say or (lambda line: labclient._print(line))
    root = labclient._root(start)
    project = labclient._code(root)
    tenant, run = labclient._pick(root, tenant, None)
    folder, rel = _folder(root, given)
    stamp = labclient._stamp
    problems = check_dir(folder, root)
    if problems:
        labclient.log(root, run, ["## %s terraform %s %s refused before the credential" % (stamp(), action, rel)]
                      + ["- %s" % p for p in problems])
        for p in problems:
            say("  %s" % p)
        raise LabClientError("refused: the Terraform folder %s fails the check (%d findings above), no credential "
                             "was asked for" % (rel, len(problems)))
    home = Path(tempfile.mkdtemp(prefix="awb-tf-"))
    plan_file = ".awb-lab-%s.tfplan" % run
    cred = None
    try:
        types = folder_types(folder, root)
        cred = _credential(root, project, tenant, run, types)
        labclient.log(root, run, ["## %s terraform %s %s: a credential of %s for the Terraform process only, until "
                                  "%s s from now, inline policy: %s (it narrows OBS only, KB-TLN2)"
                                  % (stamp(), action, rel, tenant, int(cred.until - time.monotonic()), cred.shape)])
        args = ["plan", "-input=false", "-no-color", "-out=%s" % plan_file] + (["-destroy"] if action == "destroy"
                                                                                else []) + extra
        code, out, err = _run(cred, folder, args, home, root)
        labclient.log(root, run, ["terraform plan: exit %d" % code, _show(out + err)])
        say(_show(out + err).rstrip("\n"))
        if code != 0:
            raise LabClientError("terraform plan failed (exit %d): nothing was applied" % code)
        plan = _json(*_run(cred, folder, ["show", "-json", "-no-color", plan_file], home, root)[:2], what="plan")
        _write_plan(root, folder, plan)
        problems = plan_check(plan, project, cred.recorded, cred.types, destroy=action == "destroy",
                              importable=cred.importable, tenant=tenant, run=run, refresh_only=refresh_only)
        labclient.log(root, run, ["plan check: %s" % ("clean" if not problems else "%d findings" % len(problems))]
                      + ["- %s" % _show(p, 2000) for p in problems])
        for p in problems:
            say("  %s" % _show(p, 2000))
        if problems:
            raise LabClientError("refused: the plan fails the check (%d findings above): it is not applied"
                                 % len(problems))
        if action == "plan":
            say("plan of %s is clean: awb lab run terraform apply %s applies it" % (rel, given))
            return EXIT_OK
        _remember(root, run, rel)
        code, out, err = _run(cred, folder, ["apply", "-input=false", "-no-color", "-auto-approve", plan_file], home,
                              root)
        labclient.log(root, run, ["terraform apply: exit %d" % code, _show(out + err)])
        say(_show(out + err).rstrip("\n"))
        _record_state(root, project, tenant, run, rel, folder, cred, home, action, say)
        if code != 0:
            say("terraform %s failed (exit %d): what the state holds is recorded, awb lab run end deletes it"
                % (action, code))
            return EXIT_LEFT
        return EXIT_OK
    finally:
        if cred is not None:
            cred.forget()
        try:
            (folder / plan_file).unlink()
        except OSError:
            pass
        shutil.rmtree(home, ignore_errors=True)


def _note(e: dict) -> str:
    if e.get("state") == "unrecorded":
        return " (not recorded: the end cannot delete it)"
    if e.get("state") == "kept":
        return " (kept and listed for the owner: %s)" % e.get("reason")
    return ""


def _record_state(root: Path, project: str, tenant: str, run: str, rel: str, folder: Path, cred, home: Path,
                  action: str, say) -> None:
    """Reads the state of `folder` (`terraform show -json`, no credential needed) and reports every managed resource
    to the key service, which records what is new and sets to removed what left."""
    stamp = labclient._stamp
    scode, sout, _serr = _run(cred, folder, ["show", "-json", "-no-color"], home, root)
    rows = state_rows(_json(scode, sout, "state")) if scode == 0 else []
    if scode != 0:
        labclient.log(root, run, ["terraform show of the state failed (exit %d): nothing reported" % scode])
    answer = _report(root, project, tenant, run, rel, "destroyed" if action == "destroy" else "applied", rows) \
        if scode == 0 else {}
    lines = ["state: %d resources" % len(rows)]
    lines += ["recorded #%s %s %s%s" % (e.get("n"), e.get("label"), e.get("name"),
                                        _note(e)) for e in answer.get("recorded") or []]
    lines += ["removed #%s %s %s" % (e.get("n"), e.get("label"), e.get("name")) for e in answer.get("removed") or []]
    lines += ["unproven #%s %s %s: a read still answers or met a rate limit; awb lab run terraform record %s or the "
              "end reads it again" % (e.get("n"), e.get("label"), e.get("name"), rel)
              for e in answer.get("unproven") or []]
    lines += ["still there #%s %s %s: it left the state of %s but a read of it does not answer 404, so the run keeps "
              "it live for the folder" % (e.get("n"), e.get("label"), e.get("name"), rel)
              for e in answer.get("still_there") or []]
    labclient.log(root, run, ["## %s terraform %s %s: %s" % (stamp(), action, rel, lines[0])] + lines[1:])
    for line in lines:
        say(line)


def record_command(given: str, *, tenant: str | None = None, start: Path | None = None, say=None) -> int:
    """awb lab run terraform record DIR: the state of DIR as it is reported to the open run, no plan, no apply and
    no credential (dev ask 2026-12-10-tcp-bqxi-10): what an apply made but the run did not record is recorded now,
    so the end destroys and deletes it."""
    say = say or (lambda line: labclient._print(line))
    root = labclient._root(start)
    project = labclient._code(root)
    tenant, run = labclient._pick(root, tenant, None)
    folder, rel = _folder(root, given)
    _checked(folder, root, rel, say)
    home = Path(tempfile.mkdtemp(prefix="awb-tf-"))
    cred = _state_credential(root, project, tenant, run, folder)
    try:
        _remember(root, run, rel)
        _record_state(root, project, tenant, run, rel, folder, cred, home, "record", say)
    finally:
        if cred is not None:
            cred.forget()
        shutil.rmtree(home, ignore_errors=True)
    return EXIT_OK


def state_rm_command(given: str, address: str, *, tenant: str | None = None, start: Path | None = None,
                     say=None) -> int:
    """awb lab run terraform state-rm DIR ADDRESS (asks of tcp-bqxi, 2026-12-15): `terraform state rm ADDRESS` on the
    state of DIR and no cloud call. Only for a resource the open run recorded from Terraform as a live create: the key
    service checks it first and keeps the record live outside the folder, so the end still deletes it by its REST
    delete and nothing is left behind. A failed state rm reports the state again, which gives the record its folder
    back."""
    from awb import labtfexec

    say = say or (lambda line: labclient._print(line))
    root = labclient._root(start)
    project = labclient._code(root)
    tenant, run = labclient._pick(root, tenant, None)
    folder, rel = _folder(root, given)
    if not isinstance(address, str) or not labtfexec.STATE_ADDRESS_RE.match(address):
        raise LabClientError("refused: ADDRESS is the address of one managed resource of the state (TYPE.NAME, in "
                             "modules or with an index), never a data source, a module or a flag")
    _checked(folder, root, rel, say)
    home = Path(tempfile.mkdtemp(prefix="awb-tf-"))
    cred = _state_credential(root, project, tenant, run, folder)
    stamp = labclient._stamp
    try:
        scode, sout, _serr = _run(cred, folder, ["show", "-json", "-no-color"], home, root)
        row = next((r for r in state_rows(_json(scode, sout, "state")) if r["address"] == address), None)
        if row is None:
            raise LabClientError("refused: the state of %s holds no resource %s" % (rel, address))
        answer = labclient._request({"op": "lab_run", "action": "terraform", "project": project, "tenant": tenant,
                                     "run": run, "step": "state-rm", "dir": rel, "address": address,
                                     "type": row["type"], "id": row["id"]}, root)
        if not answer.get("ok"):
            labclient.log(root, run, ["## %s terraform state-rm %s %s refused by the key service" % (stamp(), rel,
                                                                                                    address)])
            raise LabClientError(labclient._service_error(answer))
        code, out, err = _run(cred, folder, ["state", "rm", address], home, root)
        kept = answer.get("kept") if isinstance(answer.get("kept"), dict) else {}
        labclient.log(root, run, ["## %s terraform state-rm %s %s: exit %d" % (stamp(), rel, address, code),
                                  _show(out + err)])
        say(_show(out + err).rstrip("\n"))
        if code != 0:
            _record_state(root, project, tenant, run, rel, folder, cred, home, "record", say)
            say("terraform state rm failed (exit %d): the state is reported again" % code)
            return EXIT_LEFT
        say("kept #%s %s %s: out of the state of %s, a live create of the run, the end deletes it"
            % (kept.get("n"), kept.get("label"), kept.get("name"), rel))
        return EXIT_OK
    finally:
        if cred is not None:
            cred.forget()
        shutil.rmtree(home, ignore_errors=True)


ADDRESS_TYPE_RE = re.compile(r"(?:^|\.)([a-z][a-z0-9_]{0,79})\.[A-Za-z_][A-Za-z0-9_-]{0,63}(?:\[[^\]]*\])?$")
"""The resource type of a managed resource address (labtfexec.STATE_ADDRESS_RE)."""


def import_command(given: str, address: str, rid: str, *, tenant: str | None = None, start: Path | None = None,
                   say=None) -> int:
    """awb lab run terraform import DIR ADDRESS ID (ask 2026-12-15-tcp-bqxi-13 point 2): `terraform import` of one
    resource into the state of DIR under the rule of an import in a plan: a type of IMPORT_TYPES and an id the key
    service lists as a live create of the open run (`_import_ok`). Then the state is reported, so the record of the
    call becomes the record of Terraform and the end deletes it once."""
    from awb import labtfexec

    say = say or (lambda line: labclient._print(line))
    root = labclient._root(start)
    project = labclient._code(root)
    tenant, run = labclient._pick(root, tenant, None)
    folder, rel = _folder(root, given)
    m = ADDRESS_TYPE_RE.search(address) if isinstance(address, str) and labtfexec.STATE_ADDRESS_RE.match(address) \
        else None
    if m is None:
        raise LabClientError("refused: ADDRESS is the address of one managed resource (TYPE.NAME, in modules or with an "
                             "index), never a data source, a module or a flag")
    rtype = m.group(1)
    if rtype not in IMPORT_TYPES:
        raise LabClientError("refused: an import takes a resource of %s only" % ", ".join(IMPORT_TYPES))
    if not isinstance(rid, str) or not labtfexec.IMPORT_ID_RE.match(rid):
        raise LabClientError("refused: ID is the id (or the bucket name) of a live create of the run")
    _checked(folder, root, rel, say)
    home = Path(tempfile.mkdtemp(prefix="awb-tf-"))
    stamp = labclient._stamp
    cred = None
    try:
        cred = _credential(root, project, tenant, run, folder_types(folder, root))
        if not _import_ok(rtype, {"id": rid}, set(cred.recorded), cred.importable):
            labclient.log(root, run, ["## %s terraform import %s %s refused: not a live create of the run"
                                      % (stamp(), rel, address)])
            raise LabClientError("refused: an import adopts a resource the run did not make (%s is no live create of "
                                 "%s of this run: awb lab run status lists them)" % (rid, rtype))
        _remember(root, run, rel)
        code, out, err = _run(cred, folder, list(labtfexec.IMPORT_ARGS) + [address, rid], home, root)
        labclient.log(root, run, ["## %s terraform import %s %s: exit %d" % (stamp(), rel, address, code),
                                  _show(out + err)])
        say(_show(out + err).rstrip("\n"))
        _record_state(root, project, tenant, run, rel, folder, cred, home, "import", say)
        if code != 0:
            say("terraform import failed (exit %d): the state is reported as it is" % code)
            return EXIT_LEFT
        return EXIT_OK
    finally:
        if cred is not None:
            cred.forget()
        shutil.rmtree(home, ignore_errors=True)


def _checked(folder: Path, root: Path, rel: str, say) -> None:
    problems = check_dir(folder, root)
    for p in problems:
        say("  %s" % p)
    if problems:
        raise LabClientError("refused: the Terraform folder %s fails the check (%d findings above)"
                             % (rel, len(problems)))


def _state_buckets(folder: Path) -> tuple[bool, list[str]]:
    """(the state of the folder is or was in an S3 backend, the buckets its backend block and its backend record
    name)."""
    from awb import labtfexec

    found, buckets = False, []
    for path in sorted(folder.glob("*.tf")):
        raw = re.sub(r"/\*.*?\*/", " ", path.read_text(encoding="utf-8", errors="replace"), flags=re.S)
        raw = re.sub(r"(?m)^\s*(?:#|//).*$", "", raw)
        for m in BACKEND_S3.finditer(raw):
            found = True
            name = re.search(r'(?m)^\s*bucket\s*=\s*"([^"]*)"', raw[m.end():])
            buckets.append(name.group(1) if name else "")
    try:
        backend = labtfexec.record(labtfexec.record_of(folder))
    except labtfexec.ExecError as err:
        raise LabClientError("refused: %s" % err) from None
    if (backend or {}).get("type") == "s3":
        found = True
        buckets.append(str((backend.get("config") or {}).get("bucket") or ""))
    return found, buckets


def _state_credential(root: Path, project: str, tenant: str, run: str, folder: Path) -> _Cred | None:
    """A credential with the object rights of a state and no other, None for a folder with a local state."""
    if not _state_buckets(folder)[0]:
        return None
    return _credential(root, project, tenant, run, ([], [BACKEND_S3_TYPE]))


def init_command(given: str, extra: list[str], *, tenant: str | None = None, start: Path | None = None,
                 say=None) -> int:
    """awb lab run terraform init DIR [-- -migrate-state -force-copy]: terraform init with the state rights of the run
    (ask 2026-12-14-tcp-bqxi-6). A state moves only into or out of a bucket that carries the project code."""
    from awb import labtfexec

    say = say or (lambda line: labclient._print(line))
    root = labclient._root(start)
    project = labclient._code(root)
    tenant, run = labclient._pick(root, tenant, None)
    folder, rel = _folder(root, given)
    bad = [a for a in extra if a not in labtfexec.INIT_FLAGS]
    if bad:
        raise LabClientError("refused: init takes %s after --" % ", ".join(labtfexec.INIT_FLAGS))
    flags = list(dict.fromkeys(extra))
    if "-migrate-state" in flags and "-force-copy" not in flags:
        flags.append("-force-copy")                     # the question of the move is answered with yes
    _checked(folder, root, rel, say)
    for bucket in _state_buckets(folder)[1]:
        if not bucket.startswith(project + "-"):
            raise LabClientError("refused: the state bucket of a lab run starts with %s- (the backend block or the "
                                 "backend record of the folder names another one)" % project)
    home = Path(tempfile.mkdtemp(prefix="awb-tf-"))
    cred = _state_credential(root, project, tenant, run, folder)
    try:
        code, out, err = _run(cred, folder, ["init", "-input=false", "-no-color"] + flags, home, root)
        labclient.log(root, run, ["## %s terraform init %s %s: exit %d" % (labclient._stamp(), rel, " ".join(flags),
                                                                           code), _show(out + err)])
        say(_show(out + err).rstrip("\n"))
        return EXIT_OK if code == 0 else EXIT_LEFT
    finally:
        if cred is not None:
            cred.forget()
        shutil.rmtree(home, ignore_errors=True)


def output_command(given: str, *, tenant: str | None = None, start: Path | None = None, say=None) -> int:
    """awb lab run terraform output DIR: `terraform output -json` and nothing else on standard output, so a script of
    the project reads it; a sensitive output keeps its name and loses its value."""
    say = say or (lambda line: labclient._print(line))
    root = labclient._root(start)
    project = labclient._code(root)
    tenant, run = labclient._pick(root, tenant, None)
    folder, rel = _folder(root, given)
    _checked(folder, root, rel, lambda line: labclient._print(line, file=sys.stderr))
    home = Path(tempfile.mkdtemp(prefix="awb-tf-"))
    cred = _state_credential(root, project, tenant, run, folder)
    try:
        code, out, err = _run(cred, folder, ["output", "-json", "-no-color"], home, root)
        if code != 0:
            raise LabClientError("terraform output of %s failed (exit %d): %s" % (rel, code, _show(err, 4000)))
        data = _json(code, out, "outputs")
        for item in data.values():
            if isinstance(item, dict) and item.get("sensitive"):
                item["value"] = "[sensitive]"
        text = _show(json.dumps(data, indent=2))
        labclient.log(root, run, ["## %s terraform output %s: %d outputs" % (labclient._stamp(), rel, len(data))])
        say(text)
        return EXIT_OK
    finally:
        if cred is not None:
            cred.forget()
        shutil.rmtree(home, ignore_errors=True)


def destroy_for_end(root: Path, project: str, tenant: str, run: str) -> list[str]:
    """The destroy of every Terraform folder of the run before its end; one line per folder. A failure stays a line:
    the end of the key service deletes what is left and proves it gone."""
    lines = []
    for rel in reversed(folders(root, run)):            # what was built last goes first
        try:
            code = run_command("destroy", str(root / rel), tenant=tenant, start=root, say=lambda _l: None)
            lines.append("terraform destroy %s: %s" % (rel, "done" if code == EXIT_OK else "failed, the end deletes "
                                                       "what is left"))
        except LabClientError as err:
            lines.append("terraform destroy %s: %s; the end deletes what is left" % (rel, err))
    return lines


def check_command(given: str, *, start: Path | None = None, say=None) -> int:
    """awb lab run terraform check DIR (UX review 2026-12-18): every finding of the folder check in one pass, before a
    run is open and with no credential and no cloud call; then the resource and data types the credential would cover.
    Exit 0 clean, 2 findings."""
    say = say or (lambda line: labclient._print(line))
    root = labclient._root(start)
    folder, rel = _folder(root, given)
    try:
        problems = check_dir(folder, root)
    except LabClientError as err:
        problems = [str(err).removeprefix("refused: ")]
    if problems:
        for p in problems:
            say("  %s" % p)
        say("awb lab run terraform check: %s has %d finding%s: fix them all, then plan"
            % (rel, len(problems), "" if len(problems) == 1 else "s"))
        return EXIT_REFUSED
    resources, data = folder_types(folder, root)
    say("awb lab run terraform check: %s is clean; resource types: %s; data types: %s"
        % (rel, ", ".join(resources) or "none", ", ".join(data) or "none"))
    return 0


def main(argv: list[str]) -> int:
    """awb lab run terraform check|init|plan|apply|destroy|output|record DIR [--tenant T] [-- FLAGS of init, plan or
    apply], state-rm DIR ADDRESS or import DIR ADDRESS ID."""
    from awb.cli import SafeParser

    ap = SafeParser(prog="awb lab run terraform",
                    description="Terraform in the open lab run: the run's credential (a security token of the "
                                "tenant, at most 1 h) goes to the Terraform process only; a plan without the tags "
                                "awb-project and awb-expiry is never applied; the run records what the state holds "
                                "and awb lab run end destroys it and proves it gone. Exit 0 done, 2 refused, 4 failed")
    ap.add_argument("action", choices=("check", "init", "plan", "apply", "destroy", "output", "record", "state-rm",
                                       "import"))
    ap.add_argument("dir", metavar="DIR", help="the Terraform folder inside the project (terraform init, or "
                    "terraform init -backend=false with a backend block, ran there)")
    ap.add_argument("address", metavar="ADDRESS", nargs="?", default=None,
                    help="state-rm and import only: the address of a managed resource")
    ap.add_argument("rid", metavar="ID", nargs="?", default=None,
                    help="import only: the id (a bucket: its name) of a live create of the run")
    ap.add_argument("--tenant", default=None, help="the tenant of the open run (default: the one open run)")
    cut = argv.index("--") if "--" in argv else len(argv)
    argv, extra = argv[:cut], argv[cut + 1:]
    try:
        args = ap.parse_args(argv)
    except SystemExit as exc:
        return exc.code if isinstance(exc.code, int) else EXIT_REFUSED
    try:
        if extra and args.action not in ("init", "plan", "apply"):
            raise LabClientError("refused: only init, plan and apply take flags after --")
        if (args.address is not None) != (args.action in ("state-rm", "import")) \
                or (args.rid is not None) != (args.action == "import"):
            raise LabClientError("refused: state-rm takes DIR and ADDRESS, import DIR, ADDRESS and ID, every other "
                                 "action DIR alone")
        if args.action == "check":
            return check_command(args.dir)
        if args.action == "import":
            return import_command(args.dir, args.address, args.rid, tenant=labclient._tenant_name(args.tenant))
        if args.action == "state-rm":
            return state_rm_command(args.dir, args.address, tenant=labclient._tenant_name(args.tenant))
        if args.action == "init":
            return init_command(args.dir, extra, tenant=labclient._tenant_name(args.tenant))
        if args.action == "output":
            return output_command(args.dir, tenant=labclient._tenant_name(args.tenant))
        if args.action == "record":
            return record_command(args.dir, tenant=labclient._tenant_name(args.tenant))
        return run_command(args.action, args.dir, tenant=labclient._tenant_name(args.tenant), extra=extra)
    except LabClientError as err:
        labclient._print("awb lab run terraform: %s" % err, file=sys.stderr)
        return EXIT_REFUSED
