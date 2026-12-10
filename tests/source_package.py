"""An invented source package: the ZIP of a Terraform repository as partners send it (dev asks of 2026-12-10).
Used by tests/test_intake_source_package.py and by the timing of the intake (`python -m tests.source_package DIR N`).
Every word is invented; the names come from tests/fixtures.py only.
"""
from __future__ import annotations

import io
import random
import sys
import zipfile
from pathlib import Path

from tests import fixtures as fx

WORDS = ("network gateway tunnel subnet router balancer cluster storage backup restore latency policy rollout window "
         "release ticket review budget quota region zone volume snapshot").split()
MODULES = ("vpc", "ecs", "rds", "obs", "dns", "elb", "nat", "iam", "kms", "cce")
PNG = b"\x89PNG\r\n\x1a\n" + bytes(range(256)) * 4


def _tf(rnd: random.Random, i: int) -> str:
    out = ["# module part %d, %s" % (i, " ".join(rnd.choice(WORDS) for _ in range(8)))]
    for k in range(rnd.randint(2, 6)):
        out += ['resource "opentelekomcloud_vpc_subnet_v1" "s%d_%d" {' % (i, k),
                '  name       = "subnet-%s-%d"' % (rnd.choice(WORDS), k),
                '  cidr       = "10.%d.%d.0/24"' % (i % 250, k),
                '  gateway_ip = "10.%d.%d.1"' % (i % 250, k),
                "  vpc_id     = var.vpc_id", "}", ""]
    return "\n".join(out) + "\n"


def _md(rnd: random.Random, i: int) -> str:
    out = ["# Module %d" % i, ""]
    for _ in range(rnd.randint(3, 8)):
        out += [" ".join(rnd.choice(WORDS) for _ in range(30)) + ".", ""]
    out += ["| input | default |", "| --- | --- |", "| zone | eu-de-01 |", ""]
    return "\n".join(out)


def _sh(rnd: random.Random, i: int) -> str:
    return "#!/bin/sh\n# apply step %d\nset -eu\nterraform -chdir=envs/%s plan -out=plan.bin\n" % (i, rnd.choice(WORDS))


def _py(rnd: random.Random, i: int) -> str:
    return ('"""Helper %d: %s."""\nimport json\n\n\ndef load(path):\n    # read the %s file\n'
            '    with open(path) as fh:\n        return json.load(fh)\n' % (i, rnd.choice(WORDS), rnd.choice(WORDS)))


def _yaml(rnd: random.Random, i: int) -> str:
    return "# pipeline %d\nstages:\n  - plan\n  - apply\nvariables:\n  ZONE: eu-de-0%d\n  NOTE: \"%s\"\n" % (
        i, 1 + i % 3, " ".join(rnd.choice(WORDS) for _ in range(5)))


def _json(rnd: random.Random, i: int) -> str:
    return '{\n  "name": "policy-%d",\n  "zone": "eu-de-01",\n  "tags": ["%s", "%s"]\n}\n' % (
        i, rnd.choice(WORDS), rnd.choice(WORDS))


KINDS = (
    ("main.tf", _tf), ("variables.tf", _tf), ("README.md", _md), ("deploy.sh", _sh), ("helper.py", _py),
    ("pipeline.yaml", _yaml), ("policy.json", _json), ("terraform.tfvars", lambda r, i: 'zone = "eu-de-0%d"\n' % (1 + i % 3)),
    ("backend.hcl", lambda r, i: 'bucket = "state-%d"\nkey = "env/%s"\n' % (i, r.choice(WORDS))),
    ("notes.txt", lambda r, i: " ".join(r.choice(WORDS) for _ in range(40)) + "\n"),
    ("check.ps1", lambda r, i: "# check %d\nWrite-Host \"zone %s\"\n" % (i, r.choice(WORDS))),
    ("settings.toml", lambda r, i: "[plan]\nzone = \"eu-de-01\"\nparallel = %d\n" % (1 + i % 8)),
    ("app.cfg", lambda r, i: "[app]\nport = %d\n" % (8000 + i)),
    ("user-data.tpl", lambda r, i: "#cloud-config\nhostname: node-%d\n" % i),
    ("nginx.conf.j2", lambda r, i: "server { listen {{ port }}; } # %d\n" % i),
    ("vars.yml", _yaml), ("setup.ini", lambda r, i: "[setup]\nretries = %d\n" % (i % 5)),
)


def members(count: int = 60, seed: int = 11, git: bool = True) -> dict[str, bytes]:
    """`count` text members of every kind in a nested tree under repo/, a .git folder of 40 members, a .terraform
    folder, node_modules, a picture, a large lock file and the invented person and company in a .tf comment and in a
    .md file."""
    rnd = random.Random(seed)
    out: dict[str, bytes] = {}
    for i in range(count):
        name, make = KINDS[i % len(KINDS)]
        folder = "repo/modules/%s/%s/v%d" % (MODULES[i % len(MODULES)], WORDS[i % len(WORDS)], i // len(KINDS))
        out["%s/%s" % (folder, name)] = make(rnd, i).encode("utf-8")
    out["repo/modules/vpc/owner.tf"] = (
        "# Owner: %s of %s, ask before a change\n# Reviewed by %s of %s.\n"
        % (fx.SECOND_PERSON, fx.SECOND_COMPANY, fx.PERSON_FORMS[0], fx.CUSTOMER_FORMS[0])
        + 'resource "opentelekomcloud_vpc_v1" "main" {\n  name = "main"\n  cidr = "10.0.0.0/16"\n}\n').encode("utf-8")
    out["repo/docs/CONTACTS.md"] = ("# Contacts\n\nThe landing zone was agreed with %s of %s in %s.\n\n"
                                    "Herr %s von der %s prüft den Plan.\n"
                                    % (fx.PERSON_FORMS[0], fx.CUSTOMER_FORMS[0], fx.PLACE_FORMS[0],
                                       fx.SECOND_PERSON, fx.SECOND_COMPANY)).encode("utf-8")
    out["repo/.terraform.lock.hcl"] = b'provider "registry.terraform.io/x/y" {\n  version = "1.36.0"\n}\n'
    out["repo/docs/diagram.png"] = PNG
    out["repo/package-lock.json"] = ('{"lockfileVersion": 3, "packages": {%s}}\n' % ", ".join(
        '"node_modules/p%d": {"version": "1.0.%d"}' % (k, k) for k in range(12000))).encode("utf-8")
    if git:
        for k in range(40):
            out["repo/.git/objects/%02x/%038x" % (k, k)] = bytes(rnd.getrandbits(8) for _ in range(200))
        out["repo/.git/HEAD"] = b"ref: refs/heads/main\n"
        out["repo/.git/config"] = ("[user]\n\tname = %s\n" % fx.PERSON_FORMS[0]).encode("utf-8")
    out["repo/.terraform/providers/x/terraform-provider-x"] = b"\x7fELF" + bytes(300)
    out["repo/node_modules/left/index.js"] = b"module.exports = 1;\n"
    out["repo/modules/ecs/__pycache__/helper.cpython-312.pyc"] = b"\x00" * 64
    return out


def make_zip(path: Path, count: int = 60, seed: int = 11, git: bool = True) -> Path:
    with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as zf:
        for name, data in members(count, seed, git).items():
            zf.writestr(name, data)
    return path


def zip_bytes(count: int = 60, seed: int = 11, git: bool = True) -> bytes:
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as zf:
        for name, data in members(count, seed, git).items():
            zf.writestr(name, data)
    return buf.getvalue()


if __name__ == "__main__":
    make_zip(Path(sys.argv[1]) / "package.zip", int(sys.argv[2]) if len(sys.argv) > 2 else 3000)
