"""Ask 2026-12-16-tcp-bqxi-2: a relative path of a project file whose stem ends in a reserved or top level domain
label (gitlab-ci.example.yml, values.example.yaml, team-grants.example.json) is a file name, not a host, also as
path:line. A host followed by a word that is no code or config suffix stays a host."""
from __future__ import annotations

import pytest

from awb import patterns


def _urls(text):
    return [text[s.start:s.end] for s in patterns.find_structured(text) if s.cls == "url"]


@pytest.mark.parametrize("text", [
    "see terraform/landing-zone/pipeline/gitlab-ci.example.yml:12 for the job",
    "`terraform/landing-zone/pipeline/gitlab-ci.example.yml:40`",
    "values.example.yaml",
    "team-grants.example.json:3",
    "the stage file deploy.example.tf",
])
def test_a_file_name_with_a_domain_like_stem_is_no_host(text):
    assert _urls(text) == []


@pytest.mark.parametrize("text,host", [
    ("see portal.lab-host.de and more", "portal.lab-host.de"),
    ("https://evil-host.de/x", "https://evil-host.de/x"),
    ("mail.lab-host.de.", "mail.lab-host.de"),
    ("portal.lab-host.de.Then", "portal.lab-host.de"),
])
def test_a_host_stays_a_host(text, host):
    assert _urls(text) == [host]
