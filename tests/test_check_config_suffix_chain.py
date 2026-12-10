"""awb check on file names with a code or config suffix chain (dev ask 2026-12-10-tcp-bqxi-23): a name such as
terraform.tfvars.example is no url, even when its last label is a top level domain. A bare customer host, a host
with www and a web address with a scheme stay findings, in the check and in the patterns the intake shares.

Every host is invented (qwxzv- prefix) or a documentation example.
"""
from __future__ import annotations

import pytest

from awb import check, normalize, patterns


def classes(text: str, register_path) -> list[tuple[str, str]]:
    n = normalize.normalize(text).text
    return [(h["cls"], n[h["start"]:h["start"] + h["length"]])
            for h in check.check_text(text, register_path)]


FILE_NAMES = [
    "Copy terraform.tfvars.example to terraform.tfvars and fill it.",
    "Rename config.json.example before the first run.",
    "The loader reads .env.example and .env.sample.",
    "Render values.yaml.tpl with the region.",
    "Keep settings.ini.dist in the repository.",
    "The pipeline takes app.yml.prod and app.yml.dev.",
    "| `terraform.tfvars.example` | the inputs of the module |",
    "Edit main.tf.example, then run terraform init.",
]


@pytest.mark.parametrize("text", FILE_NAMES)
def test_config_suffix_chain_is_no_url(text, register_path):
    assert [c for c in classes(text, register_path) if c[0] == "url"] == []


@pytest.mark.parametrize("text", FILE_NAMES)
def test_patterns_share_the_rule(text):
    assert [s for s in patterns.find_structured(text) if s.cls == "url"] == []


@pytest.mark.parametrize("text,host", [
    ("See qwxzv-probefirma.de for it.", "qwxzv-probefirma.de"),
    ("The portal runs on portal.conf.de today.", "portal.conf.de"),
    ("Open www.yaml.example now.", "www.yaml.example"),
    ("The certificate covers *.qwxzv-portal.example.", "*.qwxzv-portal.example"),
    ("See qwxzv-env.example for it.", "qwxzv-env.example"),
    ("Fetch https://config.json.example/x first.", "https://config.json.example/x"),
])
def test_hosts_stay_findings(text, host, register_path):
    assert ("url", host) in classes(text, register_path)
    assert any(s.cls == "url" for s in patterns.find_structured(text))
