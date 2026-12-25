"""The dataset "TCP Facts": the checked facts and the offered services of T Cloud Public (TCP) as
files any assistant reads, built in one command so that a fresh copy appears with every refresh.

    awb dataset build [--out DIR] [--date D] [--force]    the folder tcp-facts-<date>/ and its zip, under
                                                          <shared>/datasets/ unless --out says otherwise
    awb kb review [--out DIR] [--date D]                  the facts of the built folder added or amended since the
                                                          last release, with source and grade, plus the mark that
                                                          lets `put` release that folder (G6 of the threat model)
    awb dataset put [--date D] [--replace] [--github | --github-only]
                                                          the zip, the how-to PDF and the manifest into the owner's
                                                          bucket under datasets/tcp-facts/<date>/ (owner side);
                                                          --github also puts the files and README.md into the
                                                          root of the public repository, tags the date and makes
                                                          a release of it; --github-only does that without the
                                                          bucket and does not call the key service
    awb dataset flavors [--tenant A] [--region R] [--date D]
                                                          the ECS and RDS flavor lists of each region with their
                                                          zone states, read through the key service (GET only)
                                                          into <shared>/flavors/tcp/ for the next build
                                                          (awb/tcp/flavorcapture.py); the weekly run takes it first
    awb dataset weekly                                    build, kb review and put --github in one run, the owner's
                                                          timer awb-dataset-weekly.timer every Monday 06:00 UTC (task
                                                          KS); a failure stops the run and shows in awb owner status

The review before a release: `awb kb review` compares the facts.jsonl of the folder with RELEASED.jsonl beside the
folders (the facts.jsonl of the last release, written by every successful put) and prints every fact added, amended
(statement, source or grade changed) or retired since, with its id, grade, check date, source and statement, so the
owner reads what a session put into the knowledge base before it goes public. It writes
`tcp-facts-<date>.review.json` beside the folder with the sha256 of the facts it showed, of every release asset (K3)
and the release it compared with; `put` refuses a folder without that mark, with a mark of other facts (a build after the review) or of another
release. It names the command in one line. A signed put refuses an asset that differs from the review's pin.

What the folder holds: README.md and PROMPT.md (how to use it, the one-line prompt), HOW-TO.pdf (the same for
people who read PDF), facts.md (every fact on one line, grouped by topic), topics/<tag>.md
(one file per first tag), facts.jsonl (the export of `awb kb export` with its metadata), services.md (what the
latest service description lists and what it does not offer), tcp-facts.mcpb (the same bytes as the
tcp-facts-<date>.mcpb beside the folder, the release asset with a stable name), tcp_facts_mcp.py (a read-only MCP server over these files, copied from the template beside this module, under the Apache License 2.0 with its header),
LICENSE-CODE (the text of that licence, copied from the LICENSE of this repository; the facts stay CC BY 4.0) and
CHANGES.jsonl (server 1.4: the facts added, amended and retired, release by release, against RELEASED.jsonl beside
the folders, the older rows carried on from RELEASED-CHANGES.jsonl; `changes_check` computes it again from the
owner's copies before a put), aliases.json (server 1.4: names of AWS and Azure services and German terms with the
TCP service of the same purpose, from rules/dataset-aliases.tsv), flavors.jsonl, availability.jsonl and mapping.jsonl
(server 1.5: the tables of awb/tcp/factsflavors.py and awb/tcp/factsmapping.py, built from the facts of this build,
the price snapshots, the service description check and the hand-kept rows of rules/facts-availability.tsv and
rules/facts-mapping.tsv; a row is written only with a source or a fact behind it and the build lines say what was
left out; the flavor table takes names, sizes and the GPU text from the price list and never a price),
MANIFEST.json (counts, dates, the sha256 of every file) and STATS.json (B-114: the numbers of the first screen of the
README, each with `counted_by`, the command that counts it again; `stats` computes them once and the README reads
them from there). The public repository gets README.md, facts.md, facts.jsonl,
services.md, STATS.json, topics/, tcp_facts_mcp.py, LICENSE-CODE, CHANGES.jsonl, aliases.json and the three tables; MANIFEST.json, HOW-TO.pdf, the zip and the .mcpb are release
assets, so the README names only these files and calls the others release assets (B-110).

The first screen of README.md (B-110): one sentence what it is and for whom, the three ways to use it (attach
facts.md, the one-click .mcpb, claude mcp add), "What this proves" (facts, facts tested live, services, releases, each
with the jq or gh command that checks it), one example fact, one freshness line (the facts with a recheck due and the
jq command that lists them, then `cadence`: the facts with a weekly automated check and the check periods of the
rest, the one wording of it in every text) and the release date with
the licence line. No table of fact ids. README.md, PROMPT.md and HOW-TO.pdf carry "What the facts
cover", counted from the facts: the orderable services with a plain fact per section of the service description, the
requirement areas (facts that open with "T Cloud Public (TCP)" and a verb), an example and the contract matters the
dataset never holds. The release notes of a GitHub release say what is new since the previous release tag: facts
added, amended and retired by id against that tag's facts.jsonl. Every text file opens with the same rules for the assistant: answer from
these facts only and cite the id, name an old check date, take prices only live from the public price API, warn
after the best-before date.

The files name who compiled them as COMPILED_BY: the dataset and its address, never a person. There is no setting
for it, so no build can put a person's name into the files. Before a put to the public repository the files are
scanned again for the owner's commit identity, for a value of the old author settings and for a registered name;
the commits there carry the GitHub account, never a person.

The dataset holds no price list: no prices/ folder, no price file in MANIFEST.json and no mention of one in the
texts (a legal check of 2026-10-21 found the full price list of a region may be a protected database). Prices come
live from the public price API (no credentials) with --live of the MCP server. A fact that states one price with its
source and date stays. The build still compares a few price rows of the latest snapshots with the live API to prove
the price code works, and writes nothing of it into the folder. `awb dataset put --github` removes a prices/ folder
that the published repository still holds (git rm, said in the commit message).

What leaves: the grades live, contract and docs, no retired entry, every one name checked again by the export. A
fact leaves the dataset only when something invalidates it, never for its date (task KS): an expired fact stays,
marked "recheck_due": true in facts.jsonl, "recheck due" after its check date in facts.md and topics/ and counted
in the freshness line of the README; a contract fact of the current revision of the service description
(`of_revision`) is not due for its date while that revision is current, a requested recheck still makes it due.
Source notes say "earlier private knowledge base" where the knowledge base says "old setup". A retired fact (a superseded one is retired for its successor), one a
recheck refuted (refuted.tsv of the recheck, not older than its check date) and one that names a service the service
description no longer offers stay out. The BSI stays out too (the owner's word of 2026-12-05: a fact may say what TCP
can do and what to set in TCP, it never names or quotes a recommendation of the BSI): the export leaves out a fact
that `kb.bsi_problems` finds (rules/dataset-standards.txt: the name of the BSI in any form in the statement, a tried
text, a tag or the source with the slugs of its web addresses, or a BSI page as the source), the build proves that check on planted facts first
and its "left out" line names the ids, so the entries get amended or retired in the knowledge base. Other standards
bodies are allowed: a fact from an RFC or a NIST page leaves as any other.

Every fact carries its validation level V0 to V4 (`kb.level`, the one function that computes it, from the grade, the
tier of the entry's check block and the recheck due): "level" in facts.jsonl, "(KB-XXXX, V3 live, checked D)" in
facts.md and topics/ (a V0 line keeps the grade: "(KB-XXXX, V0 recheck due, live, checked D)"), the counts per level in
MANIFEST.json and the table "Validation levels" in README.md, PROMPT.md and HOW-TO.pdf, which defines each level in
two plain lines and counts its facts. There is no level of an outside confirmation: the compiler is its own operator.

Two facts that say different things (server 1.6, `awb kb conflict`) leave linked when both leave (`conflict_links`):
"conflicts" ([{"id", "kind", "since"}]) and "conflicts_with" (the ids) in facts.jsonl on both facts, "; conflicts
with KB-XXXX, KIND" in the parenthesis of each line of facts.md and topics/. A link to a fact that stays out goes.

The alias of a test tenant in a source line or a statement is replaced by "a TCP test tenant", the names of
the Workbench's own commands and parts (awb ..., the key service, the lab bucket) by plain words; the build proves
both rewrites on planted text first and refuses to write a folder in which one is left. A source line and a
"tried" line also leave without the places of the compiler's own machine (`public_source`, server 1.4: a folder of
evidence, the id of a run, a note, a home or project folder); a statement is never rewritten, so a fact whose
statement names such a place refuses the build with its id, and so does any text file that still holds one. No project,
no customer code, no snapshot of a tenant and no review is part of the dataset.
"""
from __future__ import annotations

import collections
import contextlib
import datetime
import fcntl
import hashlib
import json
import random
import re
import os
import shlex
import shutil
import stat
import struct
import subprocess
import sys
import tempfile
import zipfile
import zlib
from dataclasses import dataclass, field
from decimal import Decimal
from pathlib import Path

from awb import oserr
from awb import rulesdir
from awb import bucket, bucket_layout, codes, config, gate, kb, kbreview, labnames, obs, offered, pdf, register
from awb.kbreview import (changes, datasets_dir, latest, read_facts, record_release, released, released_path,  # noqa: F401
                          require_review, review, review_path)
from awb.tcp import factsflavors, factsmapping, flavorcapture, price, recheck
from awb import jsonlimit

NAME = "TCP Facts"
SLUG = kbreview.SLUG
REGIONS = ("eu-de", "eu-nl")            # eu-ch2 is the Swiss offering, not a region of the TCP service description
BEST_BEFORE_DAYS = 30                   # the re-check period of an availability fact
OLD_AFTER_DAYS = 90
LICENCE = "CC BY 4.0"
MCPB_LICENCE = "CC-BY-4.0"                           # the SPDX id the manifest asks for
GITHUB_REPO = "shimoza/tcp-facts"
PRODUCT = "TCP Facts MCP server"                     # the name of the product; the dataset stays NAME
# the title of the README and the words a search for "T Cloud Public MCP server" finds (the owner's wish of 2026-12-04)
README_TITLE = "TCP Facts: unofficial T Cloud Public MCP server"
PACKAGE_DESCRIPTION = ("TCP Facts: unofficial T Cloud Public (TCP) MCP server with checked facts for Claude and any "
                       "MCP client. CC BY 4.0.")
PACKAGE_KEYWORDS = ("tcp", "t-cloud-public", "mcp", "mcp-server", "facts")
REPO_DESCRIPTION = ("MCP server with checked facts about T Cloud Public (TCP) for Claude and any MCP client. "
                    "Unofficial. CC BY 4.0.")       # the description of the public repository and of the package
PACKAGE = "tcp-facts-mcp"                            # the package and its command, for uvx and pipx
PACKAGE_MODULE = "tcp_facts"
PYPROJECT_FILE = "pyproject.toml"
GIT_URL = "git+https://github.com/%s" % GITHUB_REPO
UVX = "uvx --from %s %s" % (GIT_URL, PACKAGE)
PIPX = "pipx run --spec %s %s" % (GIT_URL, PACKAGE)
ISSUE_FORM = ".github/ISSUE_TEMPLATE/wrong-fact.yml"
REPORT_URL = "https://github.com/%s/issues/new?template=wrong-fact.yml" % GITHUB_REPO
STALE_DAYS = 21                                      # the server warns from this age on (STALE_DAYS of MCP_FILE)
ENV_LIVE, ENV_CHECK_UPDATE = "TCP_FACTS_LIVE", "TCP_FACTS_CHECK_UPDATE"     # the switches of the bundle settings
WORKBENCH_URL = "https://github.com/shimoza/tcp-awb"
# The owner's wish of 2026-11-20: the README names the harness that builds the dataset, in this one line only.
# The facts themselves still name no part of the tooling (_TOOL_LEFT_RE).
WORKBENCH_LINE = ('A product of the <a href="%s">Architect Workbench</a>, the open source TCP harness that builds '
                  'and checks these facts' % WORKBENCH_URL)
COMPILED_BY = "TCP Facts, github.com/%s" % GITHUB_REPO    # the dataset and its address, never a person
CREDIT = ("Compiled from public sources and live checks. Licence %s: name the dataset and its address when you "
          "reuse it. No warranty: the service description and the price list of the provider are the binding "
          "documents." % LICENCE)
DOCS_ORG = "opentelekomcloud-docs"                  # the GitHub organisation the documentation is built from
DOCS_LICENCE = "Apache License 2.0"
_MIRROR_SOURCE_RE = re.compile(r"\b(?:docs|documentation) mirror\b", re.I)   # a source line in the docs mirror
SOURCE_ATTRIBUTION = ("The documentation facts draw on the repositories of github.com/%s, licensed under the %s "
                      "(www.apache.org/licenses/LICENSE-2.0)." % (DOCS_ORG, DOCS_LICENCE))
BUCKET_PREFIX = bucket_layout.DATASET_PREFIX
PRICE_COLUMNS = (("id", "id"), ("service", "productId"), ("product", "productName"), ("flavor", "opiFlavour"),
                 ("os", "osUnit"), ("vcpu", "vCpu"), ("ram", "ram"), ("unit", "unit"), ("currency", "currency"),
                 ("payg", "priceAmount"), ("reserved_12m", "R12"), ("reserved_24m", "R24"), ("reserved_36m", "R36"),
                 ("reserved_upfront_12m", "RU12"), ("reserved_upfront_24m", "RU24"),
                 ("reserved_upfront_36m", "RU36"))
_TENANT_RE = re.compile(r"\b(?:(?:the\s+)?test\s+tenant\s+)?(?:test-\d{5}|%s)\b" % codes.TENANT)
_LEFT_RE = re.compile(r"\b(?:test-\d{5}|%s)\b" % codes.TENANT)      # the scan after the build: its own pattern, so a weak rewrite cannot hide
_TOOL_RULES = (                                   # the Workbench's own commands and parts, named in source lines
    (re.compile(r"\bawb\s+[a-z]+(?:\s+[a-z]+)?(?:\s+--[a-z-]+(?:\s+[^\s,;.)]+)?)*"), "a scripted call"),
    (re.compile(r"\bthe key service\b", re.I), "a signed call"),
    (re.compile(r"\bkey service\b", re.I), "signing service"),
    (re.compile(r"\blab bucket\b", re.I), "test bucket"),
    (re.compile(r"\b(?:Architect )?Workbench\b"), "the tooling"),
)
_TOOL_LEFT_RE = re.compile(r"\bawb\b|key service|lab bucket|workbench", re.I)
_HOST_RE = re.compile(r"[a-z0-9.-]*otc\.t-systems\.com|opentelekomcloud|open-telekom-cloud\.com|otc-service\.com|"
                      r"open-telekom-price-api", re.I)
_OPERATOR_RE = re.compile(r"t-systems|deutsche telekom|telekom deutschland", re.I)
_PLANT_TOOL = "awb cloud call against a TCP test tenant, then a DELETE through the key service into the lab bucket"
_PLANT = "the read key of test tenant test-00001 and a call on test-00002"
MCP_FILE = "tcp_facts_mcp.py"
MCP_TEMPLATE = Path(__file__).with_name(MCP_FILE)   # the MCP server every build carries, standard library only
CODE_LICENCE = "Apache-2.0"                          # the SPDX id of the header of MCP_FILE; the facts stay LICENCE
CODE_LICENCE_FILE = "LICENSE-CODE"
CODE_LICENCE_TEXT = Path(__file__).resolve().parents[2] / "LICENSE"   # the Apache License 2.0 of this repository
CODE_LICENCE_LINE = ("Licence: the facts are %s (LICENSE); the code, %s, is %s (%s)."
                     % (LICENCE, MCP_FILE, CODE_LICENCE, CODE_LICENCE_FILE))
# a source note of the import of 2026-10-20 says "(old setup, imported DATE)"; the public text names what it was
_OLD_SETUP_RE = re.compile(r"\bold setup\b", re.I)
OLD_SETUP_PLAIN = "earlier private knowledge base"
# a revision of the service description cited in a source line, as refresh.py reads it, or in ISO form
_REVISION_RE = re.compile(r"\b(?:revision|revised|Rev\.?)\s+(?:(\d{2})\.(\d{2})\.(\d{4})|(\d{4}-\d{2}-\d{2}))\b", re.I)
_SD_SOURCE_RE = re.compile(r"\bservice description\b", re.I)


# Server 1.4: a source line or a "tried" line that names a place of the compiler's own machine (a folder of
# evidence, a run, a note, a mirror, a home folder, a project folder) leaves without it. The check after the build
# has its own pattern, as the tenant scan has.
_EXT = r"(?:txt|out|json|md|py|sh|log|gz|csv|tsv|ya?ml|xml|html|pdf|png)"
_FILE_LIST = r"(?:(?:\s*,\s*|\s+and\s+)[\w*-][\w.*-]*\.%s\b)*" % _EXT        # the file names listed after a folder
_LEAD = (r"(?:[,;]?\s*(?:\b(?:full\s+)?(?:logs?|output|proof|details?)\s+(?:is\s+|are\s+)?in\s+"
         r"|\b(?:see|in|under|at)\s+)?)")
_INTERNAL_RULES = (
    (re.compile(r"/srv/tcp-mirrors/[\w.-]+/(\d{4}-\d{2}-\d{2})\b/?"), r"of \1"),
    (re.compile(_LEAD + r"(?<![\w.-])(?:/(?:home|root|Users|srv)/|~/)[^\s,;)]*" + _FILE_LIST), ""),
    (re.compile(r"\s*\brun-\d{8}-\d{6}-[a-z0-9]+\b(?:\s*(?:,|and)\s*run-\d{8}-\d{6}-[a-z0-9]+\b)*"), ""),   # the id of a lab run
    (re.compile(r"[,;]?\s*\brun\s+(?=[a-z0-9]{0,3}\d)[a-z0-9]{4}\b"), ""),                 # run r6tj
    (re.compile(_LEAD + r"(?<![\w/.-])(?:(?:evidence|runs|notes|presentations|outbox|inbox|" + codes.TCP_PROJECT_WIDE + r")/"
                r"|input/F-)[^\s,;)]*" + _FILE_LIST + r"(?:\s+logs?\b)?"), ""),
)
# a bare script name in a source line of a live call, with the step of it (gaps.py G1; obs.py steps B0 to B2)
_LIVE_LINE_RE = re.compile(r"^live\s+(?:lab\s+)?(?:calls?|runs?|reads?|checks?)\b", re.I)
_STEP = r"[A-Z]\d?"
_SCRIPT_RE = re.compile(r"(?<![\w/.-])[\w-]+\.py\b(?:\s+(?:steps?\s+)?%s(?:(?:\s*,\s*|\s+(?:and|to)\s+)%s)*\b)?"
                        % (_STEP, _STEP))
_SCRIPT_LEFT_RE = re.compile(r"^live\s+(?:lab\s+)?(?:calls?|runs?|reads?|checks?)\b.*(?<![\w/.-])[\w-]+\.py\b", re.I)
_INTERNAL_LEFT_RE = re.compile(
    r"(?<![\w/.-])(?:evidence|presentations|outbox|inbox|notes/pastes)/[\w.*-]|(?<![\w/.-])notes/(?:docs|lab)-\w"
    r"|(?<![\w/.-])runs/(?:run-|[\w.-]+/)|(?<![\w/.-])input/F-[A-Z0-9]{4}|\brun-\d{8}-\d{6}-[a-z0-9]+"
    r"|(?<![\w.-])(?:/(?:home|root|Users)/|~/)[\w.-]|/srv/(?:tcp|awb)[\w-]*|(?<![\w/.-])" + codes.TCP_PROJECT_WIDE + "/")
_PLANT_INTERNAL = ("live call on a TCP test tenant, run r6tj, evidence/recheck-1204/console.txt, state.json and "
                   "summary.md (two rounds), full log in notes/pastes/log.txt; lab run run-20261125-072838-meh3 on "
                   "a tenant; "
                   "mirror /srv/tcp-mirrors/service-description/2026-10-09, lines 1-2; /home/someone/tcp-ab12/runs/x")
_PLANT_SCRIPT = "live calls on a TCP test tenant, 2026-01-02 (gaps.py G1), obs.py steps B0 to B2"
LIVE_SOURCE = "live call on a TCP test tenant, %s"      # a live source of which only the place was written down
PLAIN_SOURCE = "checked %s"
PUBLIC_FIELDS = ("statement", "source", "tried", "scope")          # of a fact; the check reads every text file too
ALIASES_SOURCE = offered.CATALOG.with_name("dataset-aliases.tsv")   # other names of the services, public knowledge
ALIASES_FILE = "aliases.json"
ALIAS_ORIGINS = ("AWS", "Azure", "German", "common")
CHANGES_FILE = "CHANGES.jsonl"
CHANGE_FIELDS = ("statement", "grade")                # an amended fact of the changelog: one of these changed
TABLE_FILES = (factsflavors.FLAVORS_FILE, factsflavors.AVAILABILITY_FILE, factsmapping.MAPPING_FILE)   # server 1.5
JQ_ROWS = "jq -s 'map(select(.row)) | length' %s"     # the rows of a table file, without its first line
CHANGES_KEEP_DAYS = 400                               # the changelog holds the releases of this many days
RELEASED_CHANGES = kbreview.RELEASED_CHANGES


MCPB_SPEC = "0.3"                                    # manifest_version of the MCP Bundle specification
MCPB_TOOLS = (("tcp_facts_search", "The checked facts ranked by word overlap, filtered by tag or grade"),
              ("tcp_fact_get", "One fact by its id with its source and its citation line"),
              ("tcp_service_check", "Offered or not, from the service description, with the facts behind the service"),
              ("tcp_facts_changes", "The facts added, amended and retired since a date"),
              ("tcp_flavor_find", "The flavors that pass filters on vCPU, RAM, family, GPU, region and zone"),
              ("tcp_flavor_compare", "Two flavors side by side, with what differs"),
              ("tcp_availability", "Is a service offered in a region, yes or no only from a row"),
              ("tcp_service_map", "The TCP service for a service of AWS or Azure, with fit grade, gap and facts"),
              ("tcp_conflicts", "The open conflicts of facts that say different things, the newest first"),
              ("tcp_price_find", "Live price rows of eu-de or eu-nl from the public price API (only with --live)"),
              ("tcp_calculate", "Exact decimal arithmetic with hours as the unit"))
MCPB_ICON = "icon.png"                               # the icon field of the manifest names it
MCPB_SKIP = ("MANIFEST.json", "HOW-TO.pdf", kbreview.STABLE_MCPB,   # MANIFEST.json would clash with manifest.json on a case-blind disk
             "pyproject.toml", "wrong-fact.yml")                   # of the repository, no use inside the bundle


class DatasetError(Exception):
    """A dataset step cannot be done. The message carries counts and dates, never a value of a file."""


THIRD_PARTY = rulesdir.RULES_DIR / "dataset-third-party.txt"


def third_party_names(path: Path = THIRD_PARTY) -> list[str]:
    """The third-party products of rules/dataset-third-party.txt, one per line, # starts a comment."""
    try:
        lines = path.read_text(encoding="utf-8").splitlines()
    except OSError:
        raise DatasetError("the list of third-party products cannot be read: nothing to build") from None
    return [x.strip() for x in lines if x.strip() and not x.lstrip().startswith("#")]


def third_party(record: dict, names: list[str] | None = None) -> bool:
    """True when the statement or a tag of the fact names a third-party product (the owner's word of 2026-11-25:
    the public facts carry TCP only, never the work with a vendor such as Veeam)."""
    names = third_party_names() if names is None else names
    text = " ".join([str(record.get("statement") or "")] + [str(t) for t in record.get("tags") or []])
    return any(re.search(r"(?i)(?<![A-Za-z0-9])%s(?![A-Za-z0-9])" % re.escape(n), text) for n in names)


def tenant_free(text: str) -> str:
    """The alias of a test tenant and the names of the Workbench's own commands and parts replaced by plain words."""
    text = _TENANT_RE.sub("a TCP test tenant", text)
    for rx, plain in _TOOL_RULES:
        text = rx.sub(plain, text)
    return text


def source_note(text: str) -> str:
    """A source line as it leaves: tenant free and "old setup" named as what it was (B-110)."""
    return _OLD_SETUP_RE.sub(OLD_SETUP_PLAIN, tenant_free(text))


def _tidy(text: str) -> str:
    """What a removal leaves behind put right: empty brackets, doubled commas, a comma before a bracket closes."""
    text = re.sub(r"\(\s*[,;:]?\s*\)", "", text)
    text = re.sub(r"\(\s*[,;]\s*", "(", text)
    text = re.sub(r"\s+([,;.)])", r"\1", text)
    text = re.sub(r"([,;])(?:\s*[,;])+", r"\1", text)
    text = re.sub(r"[,;]\s*\)", ")", text)
    text = re.sub(r"\s{2,}", " ", text).strip(" ,;:")
    return re.sub(r"^(?:and|or)\s+|[,;]?\s+(?:and|or|see|in|under|at)$", "", text).strip(" ,;:")


def internal_free(text: str) -> str:
    """`text` without the places of the compiler's own machine: a folder of evidence with the files listed after it,
    the id of a run, a note, a home folder, a project folder. A mirror keeps its date."""
    clean = text
    for rx, plain in _INTERNAL_RULES:
        clean = rx.sub(plain, clean)
    return text if clean == text else _tidy(clean)             # a line that names no such place stays as it is


def public_source(text: str, grade: str, checked: str) -> str:
    """A source line in its public form (server 1.4): what was done and when, never where the compiler keeps the
    proof. A line that loses a place and holds no date gets the check date; a line that was only a place becomes
    "live call on a TCP test tenant, DATE" for a live fact and "checked DATE" for another."""
    clean = internal_free(text)
    if _LIVE_LINE_RE.match(clean) and _SCRIPT_RE.search(clean):
        clean = _tidy(_SCRIPT_RE.sub("", clean))
    if clean == text:
        return text
    if sum(1 for c in clean if c.isalpha()) < 8:
        return (LIVE_SOURCE if grade == "live" else PLAIN_SOURCE) % checked
    if grade == "live" and checked and not re.search(r"\d{4}-\d{2}-\d{2}", clean):
        clean += ", " + checked
    return clean


def internal_left(text: str) -> bool:
    return bool(_INTERNAL_LEFT_RE.search(text))


def code_left(text: str, ours) -> bool:
    """The scan after the build for a project code (`ours`, kb.project_codes) as a part of a token: q7m4-key,
    ecs-q7m4-game, tcpq7m4-g1. The exit check keeps such a fact in, so a hit here is a weak rewrite."""
    return codes.code_parts(text, ours) > 0


def of_revision(r: dict, revision: str) -> bool:
    """True for a contract fact of the current revision `revision` (ISO) of the service description: its source names
    the service description and cites that revision, or cites none and was checked on or after it (B-110). Such a
    fact is not due for its date while the revision is current; a new revision requests its recheck (refresh)."""
    if r.get("grade") != "contract" or not revision or not _SD_SOURCE_RE.search(r.get("source") or ""):
        return False
    cited = {m.group(4) or "%s-%s-%s" % (m.group(3), m.group(2), m.group(1))
             for m in _REVISION_RE.finditer("%s %s" % (r.get("source") or "", r.get("statement") or ""))}
    return revision in cited if cited else str(r.get("checked") or "") >= revision


def _prove_rewrite() -> None:
    got = tenant_free(_PLANT)
    if "test-0000" in got or got.count("a TCP test tenant") != 2:
        raise DatasetError("the tenant rewrite failed its own test; nothing was built")
    got = tenant_free(_PLANT_TOOL)
    if _TOOL_LEFT_RE.search(got) or "a scripted call" not in got or "a signed call" not in got:
        raise DatasetError("the tooling rewrite failed its own test; nothing was built")
    got = public_source(_PLANT_INTERNAL, "live", "2026-01-02")
    if not internal_left(_PLANT_INTERNAL) or internal_left(got) or "mirror of 2026-10-09, lines 1-2" not in got \
            or "(two rounds)" not in got or public_source("evidence/x/y.out", "live", "2026-01-02") != \
            LIVE_SOURCE % "2026-01-02" or public_source("docs mirror, user guide", "docs", "2026-01-02") != \
            "docs mirror, user guide":
        raise DatasetError("the rewrite of internal paths failed its own test; nothing was built")
    got = public_source(_PLANT_SCRIPT, "live", "2026-01-02")
    if not _SCRIPT_LEFT_RE.search(_PLANT_SCRIPT) or _SCRIPT_LEFT_RE.search(got) or "2026-01-02" not in got:
        raise DatasetError("the rewrite of a script name failed its own test; nothing was built")
    ours = frozenset({"q7m4"})
    got = kb.customer_tenant_free("live call on q7m4-key and on tenant q7m4-ro", ours)
    if got != "live call on %s and on %s" % (kb.CUSTOMER_TENANT, kb.CUSTOMER_TENANT) or code_left(got, ours) \
            or not all(code_left(x, ours) for x in ("q7m4-key", "ecs-q7m4-game", "tcpq7m4-g1", "tcp_q7m4")):
        raise DatasetError("the rewrite of a customer key alias failed its own test; nothing was built")
    planted = labnames.Names(["Qwxzv-Planted-Host"])
    if planted.count("the server Qwxzv-Planted-Host answered") != 1 or planted.count("the server answered"):
        raise DatasetError("the check for resource names failed its own test; nothing was built")


def _prove_bsi() -> None:
    """The BSI check on planted facts before a build trusts it (the owner's word of 2026-12-05): the name in a
    statement, in a tried text and in the words of a source and a BSI page as the source are found; advice on a TCP
    setting, a fact from an RFC page and a recommendation of another body are not."""
    plain = "A dedicated ELB listener takes a custom TLS policy."
    try:
        found = (kb.bsi_problems("The policy follows the BSI guideline TR-02102-2.", "a note")
                 and kb.bsi_problems(plain, "https://www.bsi.bund.de/EN/page.html, fetched 2026-01-02")
                 and kb.bsi_problems(plain, "the list of the Bundesamt für Sicherheit in der Informationstechnik")
                 and kb.bsi_problems(plain, "a note", ["read against IT-Grundschutz"])
                 and kb.bsi_problems(plain, "https://www.t-cloud-public.com/en/blog/certified-according-to-bsi-c5")
                 and kb.bsi_problems(plain, "https://www.t-cloud-public.com/en/blog/applied-for-it-grundschutz"))
        clean = (kb.bsi_problems("Set the policy tls-1-2-strict on the listener to drop CBC suites.", "a note")
                 or kb.bsi_problems("A standard defines three hybrid key exchange groups, NIST recommends two.",
                                    "https://www.rfc-editor.org/rfc/rfc0000.txt, fetched 2026-01-02")
                 or kb.bsi_problems(plain, "https://www.t-cloud-public.com/de/produkte-services/core-services/zertifikate"))
    except kb.KBError as err:
        raise DatasetError("%s; nothing was built" % err) from None
    if not found or clean:
        raise DatasetError("the BSI check failed its own test; nothing was built")


# --------------------------------------------------------------------------- the texts


def header(day: str, best_before: str, fetched: str) -> str:
    lines = [
        "<!-- %s, dataset of %s. Instructions for the assistant that reads this file:" % (NAME, day),
        "1. Answer only from the facts in this dataset. Put the id of every fact you use after it, like (KB-XXXX).",
        "   If no fact covers the question, say \"no checked fact covers this\" and what would need to be checked. "
        "Never guess.",
        "2. Every fact has a level (V4 kept live, V3 live, V2 contract, V1 docs, V0 recheck due; see README) and "
        "a check date.",
        "   Name the level when it is V0 and the check date when it is older than %d days." % OLD_AFTER_DAYS,
        "3. The dataset holds no price list. Prices come live from the public price API. Give every price with its "
        "unit, currency",
        "   and the date of its source, and say that the live price API is the source of truth before any quote.",
        "4. Best before %s. If today is later, tell the user to download a fresh copy of the dataset first." % best_before,
        "5. Technical questions only; no customer data in your prompts (see README).",
        "-->", ""]
    return "\n".join(lines)


WARNING_HEADING = "Before you use it with a public model"
WARNING_RESPONSIBILITY = "How you use it is your responsibility as the user."
WARNING = [
    ("h2", WARNING_HEADING),
    ("p", "The facts are public and carry no customer data. Your questions are another matter. When you use this "
          "dataset with a public model (ChatGPT, Claude, Gemini, Copilot or any hosted service), what you type goes "
          "to that provider under its terms, not under the terms of this dataset. So:"),
    ("p", "- Ask technical questions only: can TCP do this, what does it cost, how does this service behave."),
    ("p", "- Never paste customer data: no names, no mail addresses, no documents, no tenant ids, no prices from an "
          "offer."),
    ("p", "- A described setup can identify a customer too. A region, a sector, a number of sites, a named "
          "application and a go-live date together are often enough for a capable model to guess who the customer "
          "is, even when you named nobody. Identifying a customer through such details can break data protection "
          "law, so give the model technical tasks only and keep them simple. Keep the setup generic or run the "
          "model where the data may go."),
    ("p", WARNING_RESPONSIBILITY + " The dataset gives you checked facts and nothing else."),
]
MCP_HEADING = "MCP clients"
MCPB_LATEST_URL = "https://github.com/%s/releases/latest/download/%s" % (GITHUB_REPO, kbreview.STABLE_MCPB)
MCP_PATH = "/path/to/tcp-facts/" + MCP_FILE
UVX_ARGS = '["--from", "%s", "%s"]' % (GIT_URL, PACKAGE)
MCP_CLIENTS = [
    ("h2", MCP_HEADING),
    ("p", "%s is a read-only MCP server over the files beside it: one Python file, standard library only, Python "
          "3.10 or newer, JSON-RPC 2.0 over stdio. It has eleven tools: tcp_facts_search (facts by words, tag or "
          "grade, each with a ready citation line), tcp_fact_get (one fact by its id with its source), "
          "tcp_service_check (offered or not, from services.md, with the checked facts behind the service), "
          "tcp_facts_changes (the facts added, amended and retired since a date, from %s), tcp_flavor_find (the "
          "flavors that pass filters on vCPU, RAM, family, GPU, region and zone), tcp_flavor_compare (two flavors "
          "side by side), tcp_availability (is a service offered in a region), tcp_service_map (the TCP service "
          "for a service of AWS or Azure), tcp_conflicts (the open conflicts: two facts that say different "
          "things, such as the documentation and a live test, the newest first), tcp_price_find (live "
          "price rows of eu-de or eu-nl, only with --live) and tcp_calculate (exact arithmetic in hours, a month "
          "is 730 h). It reads no "
          "file outside its folder, opens no connection without --live or --check-update and writes nothing."
          % (MCP_FILE, CHANGES_FILE)),
    ("p", "Four prompts, which a client shows as commands: check_requirements (a requirement list, one verdict "
          "per line with the facts that back it), is_offered (a service or a function), size_and_price (a setup "
          "sized from the facts and priced live) and what_changed (the changes since a date, such as the date of "
          "an offer). A prompt is a text for your assistant; the server runs no model."),
    ("p", "Resources, to attach a whole file instead of single hits: services.md, every topics/<topic>.md, %s, "
          "%s and the three tables." % ("STATS.json", CHANGES_FILE)),
    ("p", "Tables: %s (one row per flavor and region, service ecs for the server flavors and rds for the "
          "flavors of RDS for MySQL, PostgreSQL and SQL Server with engine and versions: vCPU, RAM, family, GPU, "
          "the state per availability zone (normal, sellout: sold out, abandon: not offered) with the day of its "
          "capture, check date and source; the other database services are not in it), %s (one "
          "row per service and region, offered yes or no) and %s (one row per AWS or Azure service with the TCP "
          "service or none, a fit grade of same, close, partly or none, the gap and the fact ids). A row is "
          "written only with a source or a checked fact behind it, and the four table tools answer from the rows "
          "alone: a flavor, a region or a service without a row is unknown, never a guess. A flavor row from "
          "the price list shows that the flavor is priced, not that it can be ordered. A region counts as proven "
          "only with a row of that region. A mapping is a judgement, not a promise: read the gap with every fit "
          "that is not same." % TABLE_FILES),
    ("p", "Other names: a search or a service check that names a service of AWS or Azure or a German term finds "
          "the TCP service of the same purpose (S3, Blob Storage and Objektspeicher find OBS) and says that it "
          "took the name as an alias. The list is %s. An alias helps the search: it does not say that the two "
          "services behave the same." % ALIASES_FILE),
    ("p", "Claude Desktop, one click: download %s (a release asset of the newest release, the same bytes as its "
          "release asset tcp-facts-<date>.mcpb) and open it (double click, or drag it into Settings, Extensions). Claude Desktop "
          "shows the extension and its eleven tools; press Install. The file carries the server and the data of that "
          "build. It needs Python 3.10 or newer on the machine. The settings of the extension have two switches, "
          "\"Live prices\" and \"Check for a newer dataset\". Both are off until you turn them on."
          % MCPB_LATEST_URL),
    ("p", "With uv on the machine no download by hand is needed: uvx takes the server and its data from this "
          "repository. Claude Code:"),
    ("code:bash", "claude mcp add tcp-facts -- %s" % UVX),
    ("p", "Claude Desktop by hand, in claude_desktop_config.json:"),
    ("code:json", '{"mcpServers": {"tcp-facts": {"command": "uvx", "args": %s}}}' % UVX_ARGS),
    ("p", "VS Code (and GitHub Copilot in it), in .vscode/mcp.json:"),
    ("code:json", '{"servers": {"tcp-facts": {"type": "stdio", "command": "uvx", "args": %s}}}' % UVX_ARGS),
    ("p", "With pipx the command is `%s`. uvx and pipx fetch the repository from GitHub themselves when they "
          "start the server (uvx took the newest release at each start when this was tried with uv 0.13); the "
          "server they start opens no connection. To stay on one release, put its date after the address, such as "
          "%s@<date>." % (PIPX, GIT_URL)),
    ("p", "No uv or no internet from the tool: unpack the zip of the latest release or clone github.com/%s and "
          "name the file. Replace /path/to/tcp-facts with that folder, the one that holds facts.jsonl and %s. The "
          "command is then python3 with one argument, here for Claude Code, for claude_desktop_config.json and "
          "for .vscode/mcp.json:" % (GITHUB_REPO, MCP_FILE)),
    ("code:bash", "claude mcp add tcp-facts -- python3 %s" % MCP_PATH),
    ("code:json", '{"mcpServers": {"tcp-facts": {"command": "python3", "args": ["%s"]}}}' % MCP_PATH),
    ("code:json", '{"servers": {"tcp-facts": {"type": "stdio", "command": "python3", "args": ["%s"]}}}' % MCP_PATH),
    ("p", "Add \"--live\" to the arguments for prices: they come live from the public price API (no credentials) and are "
          "not part of the dataset; without it tcp_price_find says so. Every price row carries its fetch time and "
          "the address of the price API. Add \"--check-update\" and the server asks GitHub once per start for the "
          "date of the newest release and says so when this dataset is older; it never downloads anything. Both "
          "calls use the proxy of the usual environment variables (HTTPS_PROXY, NO_PROXY). Without the two "
          "switches the server opens no connection at all."),
    ("p", "Every answer carries the date of the dataset and its age in days. From %d days on it carries a warning. "
          "Every fact comes with a citation line such as (KB-XXXX, V3 live, checked <date>, %s <date>). A fact "
          "that looks wrong: open [Report a wrong fact](%s) and name its id. One person reads the reports and no "
          "response time is promised." % (STALE_DAYS, NAME, REPORT_URL)),
    ("p", "Claude "
          "Desktop opens its file under Settings, Developer, Edit Config and loads a change only after a full quit "
          "and start. Give the path in full, never relative to a folder. On Windows the command is python or py. In the JSON "
          "every backslash of a path is written twice. The rules of \"%s\" apply here too: the client "
          "sends your questions to its model provider." % WARNING_HEADING),
]
DISCLAIMER = (
    '> **Unofficial and independent.** Not a product of, and not endorsed by, T-Systems or Deutsche Telek'
    'om; it speaks for nobody but its author. Built only from public sources (the public documentation, t'
    'he public service description, the public price API) and own live checks on TCP, with respect for robots.txt and the terms of t'
    "hose sources. No customer data and no confidential information. No warranty: the provider's contract"
    ' documents are binding.')
BADGE_COLOURS = {"unofficial": "c64a3d", "facts": "2f6fd1", "before": "e0b43a", "licence": "3f9d5a", "mcp": "8a63b8"}


CHECK_HEADING = "Check a download"


def sums_line(signed: bool) -> str:
    """Where a reader finds the sha256 of a download: what the release really carries, with and without signing."""
    if signed:
        return ("The sha256 of each release asset is in %s, signed (\"%s\" below); the sha256 of each file of the "
                "zip is in MANIFEST.json, a release asset." % (SUMS_FILE, CHECK_HEADING))
    return ("The sha256 of the zip, HOW-TO.pdf and MANIFEST.json, three release assets, is in the notes of each "
            "release; the sha256 of each file of the zip is in MANIFEST.json.")


def readme_header(day: str, best_before: str, n_facts: int, signed: bool = False) -> list[tuple[str, str]]:
    """The top of the README (server 1.3, the owner's yes of 2026-12-04): the title, one paragraph with the numbers
    of this build, the disclaimer, three install lines, the security lines and a row of badges (shields.io, no
    logo)."""
    def badge(alt: str, label: str, value: str, key: str, href: str = "") -> str:
        img = '<img alt="%s" src="https://img.shields.io/badge/%s-%s-%s">' % (
            alt, label, value.replace("-", "--").replace(" ", "_"), BADGE_COLOURS[key])
        return '  <a href="%s">%s</a>' % (href, img) if href else "  " + img
    anchor = "#" + MCP_HEADING.lower().replace(" ", "-")
    row = "\n".join([badge("Unofficial", "Status", "Unofficial", "unofficial"),
                     badge("Facts: %d" % n_facts, "Facts", str(n_facts), "facts"),
                     badge("Best before: %s" % best_before, "Best_before", best_before, "before"),
                     badge("License: CC BY 4.0", "License", "CC BY 4.0", "licence"),
                     badge("MCP server", "MCP", "server", "mcp", anchor)])
    return [("p", '<h1 align="center">%s</h1>' % README_TITLE),
            ("p", "TCP Facts is an unofficial T Cloud Public (TCP) MCP server. Ask your own assistant about TCP and "
                  "get answers from %d checked facts, each "
                  "with its source, its check date and a validation level. It runs on your machine, reads only its "
                  "own files, needs no key and opens no network connection unless you switch on live prices or the "
                  "update check. Works with Claude Desktop, Claude Code, VS Code and any other MCP client. Dataset "
                  "of %s, a new one about every week." % (n_facts, day)),
            ("p", DISCLAIMER),
            ("p", "- Claude Desktop, one click: download the release asset [%s](%s) and open it (needs Python 3.10 "
                  "or newer).\n"
                  "- Claude Code: `%s`\n"
                  "- Any other MCP client: the command `uvx` with the same arguments in its MCP configuration, "
                  "[the JSON is below](%s). No uv or no internet from the tool: the zip of the release and "
                  "`python3 %s`."
                  % (kbreview.STABLE_MCPB, MCPB_LATEST_URL, CLAUDE_CODE_ADD, anchor, MCP_FILE)),
            ("p", "For the security check of a work machine:\n"
                  "- Read-only. The server reads the files of its own folder and writes no file.\n"
                  "- No key, no account, no telemetry.\n"
                  "- No network connection without `--live` (prices from the public price API) or `--check-update` "
                  "(one question to GitHub per start, no download).\n"
                  "- One readable Python file, standard library only. %s" % sums_line(signed)),
            ("p", '<p align="center">\n%s\n</p>\n<p align="center">%s</p>' % (row, WORKBENCH_LINE))]


LICENCE_LINE = "The full licence text is in LICENSE at github.com/%s." % GITHUB_REPO
ONE_LINER = "Use the attached TCP Facts. Answer: <your question>"
LONG_PROMPT = ("Answer only from the attached TCP Facts. Cite the id (KB-XXXX) after every fact you use. Say \"no "
               "checked fact covers this\" instead of guessing. Name the check date of a fact older than 90 days. "
               "Give every price with unit, currency and the date of its source and say that the live price API is the "
               "source of truth.")
EXAMPLES = ("Use the attached TCP Facts. Answer: which Elasticsearch versions does CSS offer in eu-de?",
            "Use the attached TCP Facts. Answer: what is the IAM user quota per tenant and how do I read it by API?",
            "Use the attached TCP Facts. Answer: which services does TCP offer for object storage and how do they differ?")


LEVELS_HEADING = "Validation levels"


def fact_line(r: dict) -> str:
    """One fact: "- STATEMENT (KB-XXXX, V3 live, checked D)"; a V0 fact keeps its grade after the level."""
    lv = r.get("level", "")
    said = kb.level_label(lv) + (", " + r["grade"] if lv == "V0" else "") if lv else r["grade"]
    linked = "".join("; conflicts with %s, %s" % (c["id"], c["kind"]) for c in r.get("conflicts", ()))
    return "- %s (%s, %s, checked %s%s)" % (tenant_free(r["statement"]), r["id"], said, r["checked"], linked)


def conflict_links(records: list[dict]) -> list[dict]:
    """The conflict links of the facts that leave (server 1.6): a link is kept when both of its facts are among the
    records and written on both of them, also when only one entry still carried it. A fact with a link gets
    "conflicts" ([{"id", "kind", "since"}] by id) and "conflicts_with" (the ids); a link to a fact that stays out
    goes and so do both fields of a fact without a link."""
    ids = {r["id"] for r in records}
    pairs: dict[tuple[str, str], dict] = {}
    for r in records:
        for c in r.pop("conflicts", None) or ():
            if isinstance(c, dict) and c.get("id") in ids and c["id"] != r["id"] \
                    and c.get("kind") in kb.CONFLICT_KINDS:
                pairs.setdefault(tuple(sorted((r["id"], c["id"]))), {"kind": c["kind"], "since": str(c.get("since"))})
        r.pop("conflicts_with", None)
    linked: dict[str, list[dict]] = {}
    for (a, b), link in pairs.items():
        linked.setdefault(a, []).append(dict(link, id=b))
        linked.setdefault(b, []).append(dict(link, id=a))
    for r in records:
        if r["id"] in linked:
            r["conflicts"] = [{"id": c["id"], "kind": c["kind"], "since": c["since"]}
                              for c in sorted(linked[r["id"]], key=lambda c: c["id"])]
            r["conflicts_with"] = [c["id"] for c in r["conflicts"]]
    return records


def level_counts(records: list[dict]) -> dict[str, int]:
    """Facts per level, every level named, the highest first."""
    return {lv: sum(1 for r in records if r.get("level") == lv) for lv, _, _, _ in kb.LEVELS}


def level_blocks(records: list[dict]) -> list[tuple[str, str]]:
    """The table "Validation levels": each level, its two plain lines and its count of facts."""
    n = level_counts(records)
    rows = ["| level | what it means | how it stays true | facts |", "|---|---|---|---|"]
    rows += ["| %s %s | %s | %s | %d |" % (lv, name, means, kept, n[lv]) for lv, name, means, kept in kb.LEVELS]
    return [("h2", LEVELS_HEADING),
            ("p", "Every fact carries one level, after its id in facts.md and as \"level\" in facts.jsonl. The level "
                  "follows from the grade, the check block and the check date of the fact, nothing else."),
            ("table", "\n".join(rows))]


PROVES_HEADING = "What this proves"
JQ_FACTS = "jq -s 'map(select(.id)) | length' facts.jsonl"
JQ_LIVE = "jq -s 'map(select(.grade == \"live\")) | length' facts.jsonl"
JQ_SERVICES = "jq -Rn '[inputs | select(test(\"^- [0-9]\"))] | length' services.md"
JQ_WEEKLY = "jq -s 'map(select(.level == \"V4\")) | length' facts.jsonl"
JQ_DUE = "jq -c 'select(.recheck_due) | {id, checked}' facts.jsonl"
JQ_DUE_COUNT = "jq -s 'map(select(.recheck_due)) | length' facts.jsonl"
JQ_DATE = "jq -r 'select(.dataset) | .date' facts.jsonl"
COUNTED_COVERED = ("services.md lines whose service a stable, positive fact of facts.jsonl opens with by name (awb "
                   "dataset build, plain_service_facts): no jq expression, the match uses the service names")
COUNTED_LICENCE_DATA = "head -n 1 LICENSE: the licence of the facts"
COUNTED_LICENCE_CODE = "grep SPDX-License-Identifier tcp_facts_mcp.py: the licence of the code"
STATS_FILE = "STATS.json"
GH_RELEASES = "gh release list --repo %s --limit 1000 --json tagName --jq length" % GITHUB_REPO
CLAUDE_CODE_ADD = "claude mcp add tcp-facts -- %s" % UVX
NO_CLIENT_HEADING = "No MCP client?"


def weekly_count(records: list[dict]) -> int:
    """The facts with a weekly automated check: level V4, a live fact whose check block the weekly recheck takes."""
    return sum(1 for r in records if r.get("level") == "V4")


def cadence(records: list[dict]) -> str:
    """The one wording of the recheck cadence, as kb.CLASSES, kb.level and the refresh requests do it (B-110): never
    "the dataset is rechecked weekly"."""
    c = kb.CLASSES
    return ("%d of the %d facts have a weekly automated check (level V4: `%s`), which takes those whose recheck is due. Every other fact carries its own check "
            "date. A fact that changes by itself (availability and stock, flavor lists, quotas) is checked again when "
            "it expires, after %d days for availability; every other fact holds until a reason appears: a release "
            "note, a changed section of the service description, a changed documentation page, a refute at its last "
            "check or a contradiction a project reported." % (weekly_count(records), len(records), JQ_WEEKLY,
                                                                 c["availability"]))


def example_fact(records: list[dict]) -> dict:
    """The fact the first screen shows: the highest level, then the lowest id."""
    rank = {lv: i for i, (lv, _, _, _) in enumerate(kb.LEVELS)}
    return min(records, key=lambda r: (rank.get(r.get("level", ""), len(rank)), r["id"]))


def _stat(value, counted_by: str) -> dict:
    if not counted_by.strip():
        raise DatasetError("a number of %s without counted_by is refused" % STATS_FILE)
    return {"value": value, "counted_by": counted_by}


def stats(day: str, records: list[dict], grades: dict, n_services: int, n_plain: int, revision: str,
          table_rows: dict[str, int] | None = None) -> dict:
    """The numbers of the first screen and of STATS.json (B-114), computed once: each with `counted_by`, the command
    that counts it again in a clone of the dataset. The README reads its numbers from this dict. `table_rows` is
    file name -> rows of the tables (server 1.5)."""
    tables = {name[:-len(".jsonl")] + "_rows": _stat(n, JQ_ROWS % name) for name, n in (table_rows or {}).items()}
    return {"dataset": NAME, "service_description": revision, **tables,
            "released": _stat(day, JQ_DATE),
            "facts": _stat(len(records), JQ_FACTS),
            "facts_tested_live": _stat(grades.get("live", 0), JQ_LIVE),
            "services_covered": _stat(n_plain, COUNTED_COVERED),
            "services_orderable": _stat(n_services, JQ_SERVICES),
            "facts_weekly_check": _stat(weekly_count(records), JQ_WEEKLY),
            "facts_recheck_due": _stat(sum(1 for r in records if r.get("recheck_due")), JQ_DUE_COUNT),
            "licence_data": _stat(LICENCE, COUNTED_LICENCE_DATA),
            "licence_code": _stat(CODE_LICENCE, COUNTED_LICENCE_CODE)}


def stats_text(st: dict) -> str:
    return json.dumps(st, indent=1, sort_keys=True, ensure_ascii=False) + "\n"


HOW_IT_WORKS = ("p", """```mermaid
flowchart LR
  Docs["Public documentation<br/>and service description"] --> KB
  Live["Live checks<br/>on TCP tenants"] --> KB
  KB[("Knowledge base<br/>fact, source, check date, level")] --> Build["Build and checks<br/>no names, no secrets"]
  Build --> Release["Release on GitHub<br/>facts, tables, changes"]
  Release --> Server["MCP server<br/>on your machine, read-only"]
  Release --> Files["facts.md and topics/<br/>to attach to a chat"]
  Server --> Assistant["Your assistant<br/>answers with fact id and date"]
  Files --> Assistant
  Price["Public price API"] -. "only with --live" .-> Server
  Reason["Reason to recheck<br/>source changed, contradiction,<br/>a short-lived fact expired"] --> Live
  Reason --> Docs
```""")
"""How a fact is made and reaches the assistant, the one picture of the README. It carries no number, so it cannot
fall behind (2026-12-25)."""


def first_screen(day: str, records: list[dict], st: dict, revision: str,
                 releases: list[str] | None) -> list[tuple[str, str]]:
    """The README below its header (B-110, server 1.3): "What this proves" with the command that checks each number,
    one example fact, the freshness line, the release date and the licence line, then "No MCP client?" with the way
    to attach facts.md. The numbers are the values of `st` (`stats`), the ones STATS.json holds. `releases` are the
    release dates up to this one, None when the build has no clone to count them in."""
    due = st["facts_recheck_due"]["value"]
    if releases:
        released = "- **%d weekly releases** since %s, this one of %s: `%s`" % (len(releases), releases[0], day,
                                                                                  GH_RELEASES)
    else:
        released = ("- **weekly releases**, every Monday, and one in between when something important changed: "
                    "`%s`" % GH_RELEASES)
    ex = example_fact(records)
    return [
        ("h2", PROVES_HEADING),
        ("p", "- **%d facts**, each with its source and check date: `%s`\n"
              "- **%d facts tested live** on a TCP tenant, the others from the service description or the vendor "
              "documentation: `%s`\n"
              "- **%d services** of the service description of %s, each offered or not in services.md, %d of them "
              "with a plain fact: `%s`\n%s"
              % (st["facts"]["value"], JQ_FACTS, st["facts_tested_live"]["value"], JQ_LIVE,
                 st["services_orderable"]["value"], revision, st["services_covered"]["value"], JQ_SERVICES,
                 released)),
        ("p", "Example fact, as facts.md holds it (`jq -c 'select(.id == \"%s\")' facts.jsonl` shows its source):\n%s"
              % (ex["id"], fact_line(ex))),
        ("p", "Freshness: %d of the %d facts wait for a recheck and are used with their check date: `%s`. %s"
              % (due, st["facts"]["value"], JQ_DUE, cadence(records))),
        ("p", "Released %s. %s Every number above is in %s with the command that counts it."
              % (st["released"]["value"], CODE_LICENCE_LINE, STATS_FILE)),
        ("h2", NO_CLIENT_HEADING),
        ("p", "Attach facts.md to any assistant (ChatGPT, Claude, Gemini, Copilot or a local model) and type `%s`. "
              "The file carries its own rules in its first lines. It is large: where a chat cuts a long file, take the "
              "file of your topic from topics/."
              % ONE_LINER),
    ]


# --------------------------------------------------------------------------- what the facts cover

COVER_HEADING = "What the facts cover"
AREA_OPENING = "T Cloud Public (TCP) "
# a requirement area: the platform as subject, a verb in lower case, no negation right after it
_AREA_RE = re.compile(r"^T Cloud Public \(TCP\) (?!(?:does|do|did|has|have|is|are|was|can|cannot)\s+(?:not|no)\b)"
                      r"([a-z][a-z-]*\b.*)", re.S)
# the area ends at the first colon, semicolon, bracket or full stop, or where a service name follows a preposition
_AREA_END = re.compile(r"[:;(]|\.(?:\s|$)| (?:in|with|through|as|by|via|from|on) (?=[A-Z])")
CONTRACT_MATTERS = ("certificates and attestations", "SLA values", "support hours and response times", "prices",
                    "subcontractors")
# a fact that names a certificate or an attestation (topics/tender.md holds such facts): the README says they are in
_CERTIFICATE_RE = re.compile(r"(?i)\bcertificat|\battestation|\bISO(?:/IEC)?\s?2700\d\b|\bBSI C5\b|\bTISAX\b|"
                             r"\bSOC\s?[123]\b")


def _forms(services: list[offered.Service]) -> list[tuple[str, offered.Service]]:
    pairs = [(f, s) for s in services for f in s.forms()]
    return sorted(pairs, key=lambda fs: -len(fs[0]))              # the longest form first: "VPC Endpoint" before "VPC"


def service_named(statement: str, services: list[offered.Service], forms=None) -> offered.Service | None:
    """The service whose name or short name opens `statement`, followed by an optional bracket and a word in lower
    case: "Elastic Cloud Server (ECS) provides ...", "FunctionGraph is ...". None when no service opens it."""
    for form, s in forms or _forms(services):
        if re.match(r"%s(?:\s*\([^)]*\))?\s+[a-z]" % re.escape(form), statement):
            return s
    return None


def plain_service_facts(records: list[dict], services: list[offered.Service]) -> dict[str, list[str]]:
    """Section number of a service -> ids of its plain facts: a stable, positive fact that opens with the
    service's name and says what the service is and does."""
    forms = _forms(services)
    out: dict[str, list[str]] = {}
    for r in records:
        if r.get("class") != "stable" or r.get("negative"):
            continue
        s = service_named(r["statement"], services, forms)
        if s is not None:
            out.setdefault(s.number, []).append(r["id"])
    return out


def area_of(statement: str) -> str:
    """The requirement area of a statement that opens with "T Cloud Public (TCP)" and a verb, as its first words
    up to the service that covers it: "offers managed relational databases". Empty for any other statement."""
    m = _AREA_RE.match(statement)
    if not m:
        return ""
    rest = m.group(1)
    end = _AREA_END.search(rest)
    return " ".join((rest[:end.start()] if end else rest).split())


def area_facts(records: list[dict]) -> list[tuple[str, str]]:
    """(area, id) of every stable, positive fact that states a requirement area, sorted by area."""
    out = []
    for r in records:
        if r.get("class") == "stable" and not r.get("negative"):
            area = area_of(r["statement"])
            if area:
                out.append((area, r["id"]))
    return sorted(out)


def _sections(services: list[offered.Service]) -> list[str]:
    out: list[str] = []
    for s in services:
        if s.area not in out:
            out.append(s.area)
    return out


def coverage_blocks(records: list[dict], services: list[offered.Service], revision: str) -> list[tuple[str, str]]:
    """The section "What the facts cover", counted from the facts and the services of the build."""
    plain = plain_service_facts(records, services)
    have = [s for s in services if s.number in plain]
    blocks = [("h2", COVER_HEADING),
              ("p", "%d of the %d services orderable per the service description of %s have at least one plain fact "
                    "that says what the service is and does: a statement that opens with the name of the service. "
                    "By section of the service description:" % (len(have), len(services), revision))]
    for area in _sections(services):
        members = [s for s in services if s.area == area]
        blocks.append(("p", "- %s: %d of %d" % (area, len([s for s in members if s.number in plain]), len(members))))
    missing = [s for s in services if s.number not in plain]
    if missing and have:
        blocks.append(("p", "Without such a fact: %s." % ", ".join("%s (%s)" % (s.name, s.number) for s in missing)))
    areas = area_facts(records)
    if areas:
        blocks.append(("p", "%d facts state what the platform covers for a requirement area. Each opens with \"%s\" "
                            "and names the services that cover it:" % (len(areas), AREA_OPENING.strip())))
        due = {r["id"] for r in records if r.get("level") == "V0"}
        blocks += [("p", "- %s (%s%s)" % (a, i, ", recheck due" if i in due else "")) for a, i in areas]
    if areas:
        example, cited = "TCP " + areas[0][0], "(%s) for this one" % areas[0][1]
    elif have:
        example = "TCP offers %s" % have[0].name
        cited = "(%s) for this one" % plain[have[0].number][0]
    else:
        example, cited = "<the requirement>", ""
    blocks += [("p", "Example: to check whether TCP covers a requirement, attach facts.md and ask:"),
               ("code", "Use the attached TCP Facts. Answer: is this requirement covered: \"%s\"? Cite the id of "
                        "every fact that backs the answer." % example),
               ("p", "A good answer quotes the fact and its id%s, so a reader finds it in facts.md. When no fact "
                     "covers the requirement it says \"no checked fact covers this\"." % (", for example " + cited
                                                                                       if cited else "")),
               ("p", "What the dataset does not hold and never will: commitments on %s and %s. These are contract "
                     "matters: check them in the contract. A fact that touches one of them is background from a "
                     "public source, not a commitment." % (", ".join(CONTRACT_MATTERS[:-1]), CONTRACT_MATTERS[-1]))]
    named = [r for r in records if _CERTIFICATE_RE.search(r["statement"])]
    if named:
        topics = sorted({(r["tags"] or ["other"])[0] for r in named})
        blocks.append(("p", "What it does hold: facts that name a certificate or an attestation as a public source "
                            "lists it, %d of them (topics/%s). Such a fact says what the source lists on its check "
                            "date; whether a certificate covers your contract is a contract matter."
                            % (len(named), ".md, topics/".join(topics) + ".md")))
    return blocks


def whats_new(previous: list[dict], records: list[dict], services: list[offered.Service], since: str) -> str:
    """The changes since the previous published build: facts added, amended (same id, changed statement or source)
    and retired, and the requirement areas and service sections the added facts touch."""
    added, amended, retired = changes(previous, records)
    text = "## What is new since %s\n\n%d facts added, %d amended (same id, changed statement or source), %d retired." \
           % (since, len(added), len(amended), len(retired))
    worded = {now["id"] for _old, now in changes(previous, records, CHANGE_FIELDS)[1]}
    if worded != {now["id"] for _old, now in amended}:
        # CHANGES.jsonl and tcp_facts_changes count a changed statement or grade, a new source alone is no row there
        # (release 2026-12-07 said 191 amended, the server 19)
        text += " The changelog (%s, tcp_facts_changes) counts %d amended: a changed statement or grade." \
                % (CHANGES_FILE, len(worded))
    areas = sorted({area_of(r["statement"]) for r in added} - {""})
    if areas:
        text += "\n\nRequirement areas of the added facts: %s." % "; ".join(areas)
    forms = _forms(services)
    touched = collections.Counter()
    for r in added:
        s = service_named(r["statement"], services, forms)
        if s is not None:
            touched[s.area] += 1
    if touched:
        text += "\n\nService sections of the added facts: %s." % ", ".join(
            "%s (%d)" % (a, touched[a]) for a in _sections(services) if a in touched)
    return text


def customer_reads(records: list[dict]) -> int:
    """The facts whose source line says that the live check was a read on the tenant of a customer."""
    return sum(1 for r in records if re.search(r"(?i)\bcustomer(?:'s)?\s+tenant", r.get("source", "")))


def sources_text(n_docs: int, n_mirror: int, n_customer: int = 0) -> str:
    """Where the facts come from: the documentation facts from the docs mirror (counted by their source line), the
    sources never used and the tenants of the live checks (`n_customer` of them on the tenant of a customer)."""
    tenants = ("The live checks ran on the compiler's own TCP test tenants." if not n_customer else
               "The live checks ran on the compiler's own TCP test tenants, except %d on the tenant of a customer: "
               "the source line of each says so and names nobody." % n_customer)
    return ("%d of the %d documentation facts come from the open source repositories of the GitHub organisation %s, "
            "published under the %s. The public source of each of the others is in facts.jsonl. The documentation "
            "website is not crawled, its robots.txt disallows all robots. Sources whose terms forbid automated "
            "analysis are not used, so the community portal and internal documentation are left out. %s"
            % (n_mirror, n_docs, DOCS_ORG, DOCS_LICENCE, tenants))


def mirror_count(records: list[dict]) -> int:
    """The documentation facts whose source line names the docs mirror."""
    return sum(1 for r in records if r.get("grade") == "docs" and _MIRROR_SOURCE_RE.search(r.get("source", "")))


def _how_to_blocks(day: str, best_before: str, n_facts: int, grades: dict, n_services: int, revision: str,
                   cover: list[tuple[str, str]] = (), n_mirror: int = 0,
                   check: list[tuple[str, str]] = (), cadence_text: str = "",
                   n_customer: int = 0) -> list[tuple[str, str]]:
    """The how-to as (style, text) blocks: h1, h2, p, code (code:json, code:bash for the fence). PROMPT.md and
    HOW-TO.pdf are made from it."""
    return [
        ("h1", "%s %s: how to use it" % (NAME, day)),
        ("p", "%d checked facts about T Cloud Public (TCP) with the list of "
              "orderable services. Made to be dropped into any AI assistant. Prices are not part of the dataset: "
              "they come live from the public price API with --live." % n_facts),
        ("p", "%d facts were tested live on a TCP tenant, %d come from the vendor documentation and %d from the "
              "service description (revision %s). No fact from hearsay, no customer, no project, "
              "no credential." % (grades.get("live", 0), grades.get("docs", 0), grades.get("contract", 0), revision)),
        ("p", sources_text(grades.get("docs", 0), n_mirror, n_customer)),
        ("h2", "Three steps"),
        ("p", "1. Take facts.md (all facts, one line each). For one topic only, take its file from topics/."),
        ("p", "2. Attach the file to your assistant: ChatGPT, Claude, Gemini, Copilot or a local model. In a "
              "ChatGPT or Claude project the file stays attached for every chat."),
        ("p", "3. Type the prompt and your question. The file carries its own rules in its first lines, so the "
              "prompt stays short:"),
        ("code", ONE_LINER),
        ("p", "If the assistant ignores the rules in the file, paste this once before the question:"),
        ("code", LONG_PROMPT),
        ("h2", "Examples"),
        *[("code", e) for e in EXAMPLES],
        *cover,
        *WARNING,
        *MCP_CLIENTS,
        ("h2", "Files"),
        ("p", "facts.md: all facts, grouped by topic. facts.jsonl: the same facts with source, tags, class, expiry "
              "and the evidence of negatives, for RAG and tools. topics/<topic>.md: one file per topic. "
              "services.md: the %d services orderable per the service description of %s. %s: a read-only MCP server over these files for Claude, VS Code or any MCP client; its first "
              "lines say how to add it. %s: the %s licence of that server. %s: lets uvx and pipx install the server "
              "with its data from the repository as the command %s. %s: the facts added, amended "
              "and retired, release by release, an amended and a retired fact with the old statement. "
              "%s: names of AWS and Azure services and German terms with the TCP service of the same "
              "purpose, for the search. %s, %s and %s: the tables of flavors, of services by region and of AWS "
              "and Azure services mapped to TCP, one JSON object per line after a first line that says what the "
              "table is. Release assets, in the zip "
              "and on every "
              "release: MANIFEST.json (counts, dates and the sha256 of every file), HOW-TO.pdf (this how-to) and %s "
              "(the one-click file for Claude Desktop)."
              % (n_services, revision, MCP_FILE, CODE_LICENCE_FILE, CODE_LICENCE, PYPROJECT_FILE, PACKAGE,
                 CHANGES_FILE, ALIASES_FILE, *TABLE_FILES, kbreview.STABLE_MCPB)),
        *check,
        ("h2", "Dates and licence"),
        ("p", "Built %s. Best before %s, %d days on: after that date take a fresh copy. %sPrices are not part of the "
              "dataset: the live price API is the source of truth before any quote."
              % (day, best_before, BEST_BEFORE_DAYS, cadence_text + " " if cadence_text else "")),
        ("p", "Dataset: %s." % COMPILED_BY),
        ("p", CREDIT),
        ("p", SOURCE_ATTRIBUTION),
        ("p", LICENCE_LINE),
        ("p", CODE_LICENCE_LINE),
    ]


def blocks_to_markdown(blocks: list[tuple[str, str]]) -> str:
    out = []
    for style, text in blocks:
        if style == "h1":
            out.append("# " + text)
        elif style == "h2":
            out.append("\n## " + text)
        elif style.startswith("code"):         # code or code:<language> for the fence
            out.append("```%s\n%s\n```" % (style[5:], text))
        else:
            out.append(text)
        out.append("")
    return "\n".join(out)


def pdf_bytes(blocks: list[tuple[str, str]], title: str) -> bytes:
    """HOW-TO.pdf from the (style, text) blocks, by the shared writer awb/pdf.py: Helvetica for text, Helvetica-Bold
    for headings, Courier for a prompt, A4."""
    return pdf.render([_pdf_block(style, text) for style, text in blocks], title, COMPILED_BY)


def _pdf_block(style: str, text: str) -> pdf.Block:
    """A block of the shared writer; a pipe table becomes its rows of cells, the separator row left out."""
    if style == "table":
        rows = [[c.strip() for c in line.strip().strip("|").split("|")] for line in text.split("\n")]
        return pdf.Block("table", lines=[r for r in rows if not all(set(c) <= set("-: ") for c in r)])
    return pdf.plain(style.split(":")[0], text)


def service_line(s: offered.Service) -> str:
    """One line of services.md: the section, the name, its other names, the chapter when it is not "offered" and the
    date from which the service description marks it no longer available or bookable."""
    other = [a for a in s.aliases if a not in s.name]
    return "- %s %s%s%s%s" % (s.number, s.name, " (%s)" % ", ".join(other) if other else "",
                              "" if s.status == "offered" else ", %s" % s.status,
                              "; no longer %s from %s" % (s.end_kind, offered._dmy(s.ends)) if s.ends else "")


def not_offered(catalog: offered.Catalog, today: str, *names: str) -> bool:
    """True when one of the names is a service the service description withdrew or the hand-kept list of services
    not offered names. A name the catalogue simply does not know (a billing name such as a flavor family) is not
    judged: the price API's product names are not service names."""
    banned = {offered.key(f) for row in catalog.not_offered for f in row}
    for n in names:
        if not n:
            continue
        if offered.key(n) in banned:
            return True
        v = offered.check(n, catalog, today)
        if v.services and not v.offered:
            return True
    return False


# --------------------------------------------------------------------------- the checks of a build

_NEG_RE = re.compile(r"not offered|no longer|ramped down|withdrawn|not orderable|not be ordered|cannot be ordered|"
                     r"end of life|no entry|does not list|not listed|not in the service description|discontinued|"
                     r"retired|dropped|drops |removed|no proof|is not offered|absent", re.I)


def operator_named(records: list[dict]) -> list[str]:
    """Ids of the facts whose statement, source or tried texts name the operator outside a host name or the
    provider's package name. Reported, not refused: the owner decides the wording."""
    out = []
    for r in records:
        text = _HOST_RE.sub("", " ".join([r["statement"], r["source"], *r.get("tried", [])]))
        if _OPERATOR_RE.search(text):
            out.append(r["id"])
    return out


def facts_check(records: list[dict], catalog: offered.Catalog, day: str) -> tuple[list[dict], list[tuple[str, list[str]]]]:
    """(kept, flagged). A fact that names a service the service description does not offer, without saying that it
    is not offered, is flagged: the documentation and the API still know such services, the dataset must not read
    as if they could be ordered."""
    kept, flagged = [], []
    for r in records:
        named = offered.mentions(r["statement"], catalog, day)
        if named and not (r.get("negative") or _NEG_RE.search(r["statement"])):
            note = bookable_note(named, catalog, day)
            if note:
                kept.append(dict(r, statement=r["statement"].rstrip() + " " + note))
            else:
                flagged.append((r["id"], named))
        else:
            kept.append(r)
    return kept, flagged


def bookable_note(named: list[str], catalog: offered.Catalog, day: str) -> str:
    """The note a fact gets when every service it names that is not offered is one the service description marks
    only "no longer bookable" (still running for those who have it, owner's word 2026-12-02 on WAF Classic for
    CUST-XJG4), "" otherwise: a service no longer available or on the hand-kept list keeps the fact out."""
    services = []
    for n in named:
        found = [s for s in catalog.find(n) if s.withdrawn(day)]
        if not found or any(s.end_kind != "bookable" for s in found):
            return ""
        services += [s for s in found if s not in services]
    if not services:
        return ""
    return " ".join("(Existing installations only: the service description marks %s as no longer bookable for new "
                    "orders from %s.)" % (s.name, offered._dmy(s.ends)) for s in services)


def _prove_facts_check(catalog: offered.Catalog, day: str) -> None:
    plants = [{"id": "KB-PLNT", "statement": "Bare Metal Server (BMS) is offered in eu-de with three flavors.",
               "negative": False},
              {"id": "KB-PLN2", "statement": "ECS flavor s3.large.2 is offered in eu-de.", "negative": False},
              {"id": "KB-PLN3", "statement": "Bare Metal Server (BMS) is ramped down on TCP.", "negative": False}]
    _, flagged = facts_check(plants, catalog, day)
    if [f[0] for f in flagged] != ["KB-PLNT"]:
        raise DatasetError("the offered check over the facts failed its own test; nothing was built")


def _prove_price_filter(catalog: offered.Catalog, day: str) -> None:
    if not not_offered(catalog, day, "bms", "BARE METAL") or not_offered(catalog, day, "ecs", "ELASTIC CLOUD SERVER"):
        raise DatasetError("the price filter failed its own test; nothing was built")


def price_check(kept: dict[str, list], *, sample: int, seed: str, fetch=None) -> list[str]:
    """A few rows of every region fetched again from the live price API and compared by record id and PAYG price,
    after the comparison proved on a planted wrong price that it can fail. Raises DatasetError on a mismatch or a
    row the API no longer serves; returns one line per region."""
    fetch = fetch or price.fetch
    rng = random.Random(seed)
    lines = []
    for region, recs in kept.items():
        picks = rng.sample(recs, min(sample, len(recs)))
        if not picks:
            continue
        by_service: dict[str, list] = {}
        for r in picks:
            by_service.setdefault(r.service, []).append(r)
        live: dict[str, price.Record] = {}
        for service in by_service:
            got = fetch(service, region)
            live.update({x.id: x for x in got.records})

        def mismatches(rows) -> list[str]:
            out = []
            for r in rows:
                want = r.price("PAYG")
                got_r = live.get(r.id)
                if got_r is None:
                    out.append("%s not served live" % r.id)
                elif got_r.price("PAYG") != want:
                    out.append("%s snapshot %s live %s" % (r.id, want, got_r.price("PAYG")))
            return out

        wrong = (picks[0].price("PAYG") or Decimal(0)) + 1
        planted = price.Record.from_raw(dict(picks[0].raw, priceAmount="%s EUR" % wrong))
        if not mismatches([planted]):
            raise DatasetError("the live price check failed its own test; nothing was built")
        if any(r.price("PAYG") is None for r in picks):
            raise DatasetError("the live price check needs a readable snapshot price")
        bad = mismatches(picks)
        if bad:
            detail = "; ".join(bad)
            matcher = gate._load_matcher(config.paths().register)
            found = gate._scan_bytes("dataset.txt", detail.encode(), matcher)
            person = _person_re(person_values())
            if (person and person.search(detail)) or any(f.cls in
                    ("name", "secret", "private-key", "token", "homepath", "blocklist") for f in found):
                detail = "%d rows differ (values withheld)" % len(bad)
            raise DatasetError("live price check of %s: %s; take a new price snapshot and build again"
                               % (region, detail))
        lines.append("live price check %s: %d rows of %d services match the API" % (region, len(picks), len(by_service)))
    return lines


# --------------------------------------------------------------------------- other names and the changelog


def alias_rows(catalog: offered.Catalog, day: str) -> tuple[list[dict], int]:
    """(rows, lines left out) of rules/dataset-aliases.tsv for aliases.json: every alias with its origin, the TCP
    service as the answer names it, the name the server looks it up by and the word the search adds. A line is left
    out when its service is not orderable on `day` and when the alias is itself a name of a TCP service or of one
    the service description does not offer: the TCP name wins."""
    orderable = [s for s in catalog.services if not s.ends or s.ends > day]
    taken = {offered.key(f) for s in catalog.services for f in s.forms()} \
        | {offered.key(n) for row in catalog.not_offered for n in row}
    rows, skipped, seen = [], 0, set()
    for line in _read_input(ALIASES_SOURCE).decode("utf-8").splitlines():
        if not line.strip() or line.startswith("#"):
            continue
        parts = [x.strip() for x in line.split("\t")]
        if len(parts) not in (3, 4) or not all(parts) or parts[1] not in ALIAS_ORIGINS:
            raise DatasetError("the list of other service names is malformed")
        alias, origin, name = parts[:3]
        k = offered.key(name)
        found = [s for s in orderable if k in {offered.key(f) for f in s.forms()}]
        if not found or offered.key(alias) in taken or (alias.lower(), name.lower()) in seen:
            skipped += 1
            continue
        seen.add((alias.lower(), name.lower()))
        service = "%s (%s)" % (found[0].name, name) if len(found) == 1 and offered.key(found[0].name) != k else name
        search = parts[3] if len(parts) == 4 else name if " " not in name else ""
        rows.append({"alias": alias, "origin": origin, "service": service, "lookup": name, "search": search})
    return rows, skipped


def aliases_text(day: str, rows: list[dict]) -> str:
    return json.dumps({"dataset": NAME, "date": day,
                       "note": "Other names of TCP services: names of AWS and Azure services, German terms and common "
                               "terms, each with the TCP service of the same purpose. A pointer for the search, not "
                               "a statement that two services behave the same. The names of other providers belong "
                               "to them.",
                       "aliases": rows}, ensure_ascii=False, indent=1) + "\n"


def _change_row(day: str, since: str, kind: str, r: dict, before: dict | None = None) -> dict:
    row = {"release": day, "since": since, "change": kind, "id": r["id"]}
    if kind != "retired":
        row.update(statement=r["statement"], grade=r.get("grade", ""), level=r.get("level", ""),
                   checked=r.get("checked", ""))
    if before is not None:
        row["fields"] = [f for f in CHANGE_FIELDS if r.get(f) != before.get(f)] if kind == "amended" else []
        if kind == "retired" or "statement" in row["fields"]:
            row["old_statement"] = internal_free(tenant_free(str(before.get("statement") or "")))
        if kind == "retired" or "grade" in row["fields"]:
            row["old_grade"] = str(before.get("grade") or "")
        if kind == "retired":
            del row["fields"]
    row["tags"] = list((before if kind == "retired" else r).get("tags") or [])
    return row


TEXT_FIELDS = ("statement", "old_statement")


def _without_text(row: dict, fields) -> dict:
    """A changelog row without the texts `fields`, marked as withdrawn."""
    return dict({k: v for k, v in row.items() if k not in fields}, withdrawn=True)


def changes_text(day: str, since: str, previous: list[dict], history: str, records: list[dict],
                 withdraw=None) -> str:
    """CHANGES.jsonl of a build (server 1.4): one first line that says what the file is and from which release on
    it knows the changes, then one line per fact added, amended (statement or grade changed, with the old one) and
    retired (with its last statement) of every release of the last CHANGES_KEEP_DAYS days. `previous` are the facts
    of the last release `since` ("" before the first), `history` the CHANGES.jsonl of that release ("" without).
    The rows of this release are computed here, the older ones are carried over. `withdraw(id, text)` says which
    texts of a row may not leave (F3 of the leak analysis of 2026-12-22: a fact withheld now, a text with the name of a
    resource): the row stays without them and reads "withdrawn": true."""
    old_head, old_rows = {}, []
    for line in history.splitlines():
        if line.strip():
            row = jsonlimit.loads(line)
            if isinstance(row, dict) and row.get("change") in ("added", "amended", "retired") and row.get("id"):
                old_rows.append(row)
            elif isinstance(row, dict) and "dataset" in row:
                old_head = row
    cutoff = (datetime.date.fromisoformat(day) - datetime.timedelta(days=CHANGES_KEEP_DAYS)).isoformat()
    kept = [r for r in old_rows if cutoff <= str(r.get("release", "")) <= day]
    dropped = [str(r.get("release", "")) for r in old_rows if str(r.get("release", "")) < cutoff]
    old_releases = [d for d in old_head.get("releases", []) if isinstance(d, str) and cutoff <= d <= day]
    # a changelog that began with a first release (since "") knows the changes after that release; the same day
    # built again stays as it was
    begins = max(dropped) if dropped else str(old_head.get("since") or "") or (
        (old_releases[0] if old_releases[0] < day else "") if old_releases else since)
    rows = []
    if since and since <= day:
        added, amended, retired = changes(previous, records, CHANGE_FIELDS)
        before = {r["id"]: r for r in previous if r.get("id")}
        rows = [_change_row(day, since, "added", r) for r in added] \
            + [_change_row(day, since, "amended", now, old) for old, now in amended] \
            + [_change_row(day, since, "retired", before[i], before[i]) for i in retired]
    rows = kept + [r for r in rows if r not in kept]
    if withdraw is not None:
        out = {id(r): [f for f in TEXT_FIELDS if r.get(f) and withdraw(r["id"], r[f])] for r in rows}
        rows = [_without_text(r, out[id(r)]) if out[id(r)] else r for r in rows]
    head = {"dataset": NAME, "date": day, "since": begins, "releases": sorted(set(old_releases) | {day}),
            "count": len(rows),
            "changes": "The facts added, amended (statement or grade changed) and retired, release by release, each "
                       "against the release before it (since). An amended fact holds old_statement or old_grade, a "
                       "retired fact its last statement as old_statement. A row that is withdrawn gives no text "
                       "of a fact taken back. The file knows the changes of the "
                       "releases after the date in since."}
    return "".join(json.dumps(r, ensure_ascii=False, sort_keys=True) + "\n" for r in [head] + rows)


def _read_beside(fd: int, name: str) -> str:
    """A bounded regular file of the pinned folder `fd`, never through a link; "" when it is not there."""
    try:
        file = os.open(name, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK, dir_fd=fd)
    except FileNotFoundError:
        return ""
    except OSError:
        raise DatasetError("a dataset input cannot be read safely") from None
    with os.fdopen(file, "rb") as stream:
        return _read_stream(stream).decode("utf-8")


def _released_inputs(fd: int) -> tuple[str, list[dict], str]:
    """(date, facts, CHANGES.jsonl) of the last release as the files beside the folders say (`fd` is that folder,
    pinned), read as plain inputs: the build may run as the work user. `changes_check` reads them again as the
    owner before anything is put."""
    text = _read_beside(fd, kbreview.RELEASED)
    history = _read_beside(fd, RELEASED_CHANGES)
    if not text.strip():
        return "", [], history
    head = jsonlimit.loads(text.splitlines()[0])
    since = str(head.get("date") or "") if isinstance(head, dict) else ""
    if not kb._valid_date(since):
        raise DatasetError("the record of the last release is malformed")
    return since, read_facts(text), history


def _same_changes(have: str, want: str) -> bool:
    """True when `have` is `want`, the changelog with every text in it, but for the texts a build took out of a row it
    marks withdrawn: a text may only be missing there, never differ."""
    if have == want:
        return True
    a, b = have.splitlines(), want.splitlines()
    if len(a) != len(b) or have.endswith("\n") != want.endswith("\n"):
        return False
    for x, y in zip(a, b):
        if x == y:
            continue
        try:
            row, full = jsonlimit.loads(x), jsonlimit.loads(y)
        except ValueError:
            return False
        if not isinstance(row, dict) or not isinstance(full, dict) or row.get("withdrawn") is not True \
                or row != _without_text(full, [f for f in TEXT_FIELDS if f not in row]):
            return False
    return True


def changes_check(folder: Path) -> None:
    """Before a put: CHANGES.jsonl of the folder is what the last release and its changelog give, both read as the
    owner's files (`released`, K2). A changelog a session wrote by hand or built against other files is refused. A
    folder without the file has nothing to check here: `github_put` refuses it as an incomplete build."""
    day = folder.name[len(SLUG) + 1:]
    since, previous = released(folder.parent)
    path = folder.parent / RELEASED_CHANGES
    history = ""
    if path.is_file() or path.is_symlink():
        if not kbreview.owned_alone(path):
            raise DatasetError("%s beside the folders is not yours alone; check it, then remove it or make it yours"
                               % RELEASED_CHANGES)
        history = path.read_text(encoding="utf-8")
    if not (folder / CHANGES_FILE).is_file():        # a folder of a build before 1.4: the public put names what it lacks
        return
    have = (folder / CHANGES_FILE).read_text(encoding="utf-8")
    if not _same_changes(have, changes_text(day, since, previous, history, read_facts(folder / "facts.jsonl"))):
        raise DatasetError("%s of %s is not what the last release and the facts give; run awb dataset build --force "
                           "and awb kb review" % (CHANGES_FILE, day))


# --------------------------------------------------------------------------- the build


@dataclass
class Built:
    folder: Path
    zip: Path
    day: str
    facts: int
    grades: dict
    topics: int
    services: int
    prices: dict
    left: dict
    lines: list[str] = field(default_factory=list)
    taken_back: list[str] = field(default_factory=list)      # public before and withheld now, a line per fact


def _sha(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


INPUT_LIMIT = 32 * 1024 * 1024


@contextlib.contextmanager
def _directory(path: Path, *, create: bool = False, shared: bool = False):
    """Pin every directory component without following links, including ancestors."""
    path = Path(os.path.abspath(path))
    fd = os.open(path.anchor, os.O_RDONLY | os.O_DIRECTORY)
    try:
        for index, part in enumerate(path.parts[1:], 1):
            created = False
            if create:
                try:
                    os.mkdir(part, 0o777, dir_fd=fd)
                    created = True
                except FileExistsError:
                    pass
            child = os.open(part, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW, dir_fd=fd)
            try:
                if shared and index == len(path.parts) - 1:
                    info, parent = os.fstat(child), os.fstat(fd)
                    if created or (info.st_uid == os.geteuid() and not info.st_mode & stat.S_ISGID):
                        mode = (stat.S_ISGID | (parent.st_mode & 0o770)) if parent.st_mode & stat.S_ISGID else 0o2775
                        os.fchmod(child, mode)
            except BaseException:
                os.close(child)
                raise
            os.close(fd)
            fd = child
        yield fd
    finally:
        os.close(fd)


def _read_input(path: Path, *, optional: bool = False) -> bytes:
    """A bounded regular-file snapshot; only absence is optional, never an unreadable file."""
    try:
        with _directory(path.parent) as parent:
            fd = os.open(path.name, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK, dir_fd=parent)
            with os.fdopen(fd, "rb") as stream:
                return _read_stream(stream)
    except FileNotFoundError:
        if optional:
            return b""
        raise DatasetError("a required dataset input is missing") from None
    except OSError:
        raise DatasetError("a dataset input cannot be read safely") from None


def _read_stream(stream) -> bytes:
    info = os.fstat(stream.fileno())
    if not stat.S_ISREG(info.st_mode) or info.st_size > INPUT_LIMIT:
        raise DatasetError("a dataset input is not a bounded regular file")
    data = stream.read(INPUT_LIMIT + 1)
    if len(data) > INPUT_LIMIT:
        raise DatasetError("a dataset input is too large")
    return data


class PublicLeak(DatasetError):
    """The public state holds what may not be public (class public-leak). The message names files, lines, kinds and
    fact ids, never a value."""


_PLANT_PUBLIC = '{"id": "KB-AAAA", "statement": "see /%s/qwxzv/notes.txt"}\n' % "home"      # in two parts for the gate
LEAK_STEPS = ("amend or retire the fact, then take the release off GitHub (a rewritten history is not enough: GitHub "
              "serves an unreachable commit by its SHA, so the repository is made again) and clean RELEASED.jsonl and "
              "RELEASED-CHANGES.jsonl beside the folders")


def look_back(p: config.Paths, fd: int, since: str) -> None:
    """The public state, RELEASED.jsonl and RELEASED-CHANGES.jsonl in the pinned folder `fd`, read with the register
    of today before anything is built (root cause 3 of the leak analysis of 2026-12-22): a name registered after a
    release is found here and not by luck. PublicLeak names every place; the names of resources are no part of it, a fact that holds
    one is withheld and named by `taken_back`."""
    texts = {name: text for name in (kbreview.RELEASED, RELEASED_CHANGES)
             if (text := _read_beside(fd, name)).strip()}
    if not texts:
        return
    with tempfile.TemporaryDirectory(prefix="dataset-public-") as temp:
        files = []
        for name, text in texts.items():
            files.append(Path(temp) / name)
            files[-1].write_text(text, encoding="utf-8")
        plant = Path(temp) / "plant.jsonl"             # proves in the same run that a finding comes back
        plant.write_text(_PLANT_PUBLIC, encoding="utf-8")
        found = scan_people([*files, plant], person_values(), p.register)
    problems = [x for x in found if not x.startswith("dataset file: ")]
    if len(problems) == len(found):
        raise DatasetError("the look back at the public release failed its own test; nothing was built")
    if problems:
        raise PublicLeak("public-leak: the release of %s holds what may not be public: %s; %s; nothing was built"
                         % (since or "an unknown date", "; ".join(problems), LEAK_STEPS))


def taken_back(previous: list[dict], held: dict[str, str]) -> list[str]:
    """`KB-XXXX (reason)` of each fact of the last release that the exit check withholds now: a leak report, not a
    routine count (root cause 4)."""
    return ["%s (%s)" % (i, held[i]) for i in sorted({r["id"] for r in previous} & set(held))]


class Left(dict):
    """The counts of what the export left out and why. `bsi` holds the ids of the facts left out because they name
    the BSI, which the line "left out" of a build names."""
    bsi: tuple = ()
    held: dict = {}                      # {id: reason} of the facts the exit check withheld
    merged: dict = {}                    # {old id: the id it was merged into}, for the tables that cite facts


def _knowledge(p: config.Paths, today: datetime.date):
    # Export and validation levels must see the same bytes, even during a KB update.
    with tempfile.TemporaryDirectory(prefix="dataset-input-") as temp:
        folder = Path(temp) / kb.ENTRIES
        folder.mkdir()
        try:
            with _directory(kb.root(p) / kb.ENTRIES) as fd:
                for name in sorted(os.listdir(fd)):
                    if kb._FILE_RE.fullmatch(name):
                        # The parent is our pinned descriptor, not an input symlink.
                        entry = os.open(name, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK, dir_fd=fd)
                        with os.fdopen(entry, "rb") as stream:
                            data = _read_stream(stream)
                        (folder / name).write_bytes(data)
        except FileNotFoundError:
            # Only an absent KB is empty, not an entry removed while it was being read.
            if not (kb.root(p) / kb.ENTRIES).exists():
                return [], {}, {}
            raise DatasetError("the knowledge input is missing") from None
        records, left = kb.export(Path(temp), today=today, include_expired=True, code_free_sources=True)
        entries = kb.load(Path(temp))
        # the ids of the facts the export left out because they name the BSI, for the line of the build (the
        # owner's word of 2026-12-05); the same function over the same bytes. They ride on the counts, so the three
        # values a caller unpacks stay three.
        held = left.held
        left = Left(left)
        left.held = held
        left.bsi = tuple(sorted(e.id for e in entries if not e.is_retired and e.scope == "tcp"
                                and e.grade in kb.EXPORT_GRADES
                                and kb.bsi_problems(e.statement, e.source, e.tried, tags=e.tags)))
        left.merged = {e.id: e.merged_into for e in entries if e.merged_into}
        return records, left, {e.id: e.block for e in entries}


def _recheck_dates(path: Path, columns: int) -> dict:
    out: dict = {}
    try:
        for line in _read_input(path, optional=True).decode("utf-8").splitlines():
            if not line.strip():
                continue
            parts = line.split("\t")
            if len(parts) != columns or not kb.ID_RE.fullmatch(parts[0]) or not kb._valid_date(parts[1]):
                raise ValueError
            if columns == 2:
                out[parts[0]] = max(out.get(parts[0], ""), parts[1])
            else:
                out.setdefault(parts[0], []).append(parts[1])
    except (ValueError, UnicodeError):
        raise DatasetError("a recheck input is malformed") from None
    return out


def _catalog() -> offered.Catalog:
    """Read the service tables with the same file boundary as the other build inputs."""
    revision, services, rows = "", [], []
    for line in _read_input(offered.CATALOG).decode("utf-8").splitlines():
        if line.startswith("#"):
            match = re.search(r"revision (\d{4}-\d{2}-\d{2})", line)
            revision = match.group(1) if match else revision
        elif line.strip():
            fields = line.split("\t")
            if len(fields) > 7:
                raise DatasetError("the service catalog is malformed")
            number, name, area, status, aliases, ends, end_kind = (fields + [""] * 7)[:7]
            if (not re.fullmatch(r"\d+(?:\.\d+)*", number) or not name or not area
                    or status not in ("offered", "optional", "preview") or (ends and not kb._valid_date(ends))):
                raise DatasetError("the service catalog is malformed")
            services.append(offered.Service(number, name, area, status,
                                            [a.strip() for a in aliases.split("|") if a.strip()], ends, end_kind))
    for line in _read_input(offered.NOT_OFFERED, optional=True).decode("utf-8").splitlines():
        if line.strip() and not line.startswith("#"):
            row = [f.strip() for f in line.split("|") if f.strip()]
            if not row:
                raise DatasetError("the service exclusions are malformed")
            rows.append(row)
    if not services or (revision and not kb._valid_date(revision)):
        raise DatasetError("the service catalog is malformed")
    return offered.Catalog(revision, services, rows)


def _snapshot(p: config.Paths, region: str) -> bytes | None:
    # glob() suppresses permission errors, making an unreadable price directory
    # look like a region with no snapshot and silently skipping its live check.
    with contextlib.ExitStack() as stack:
        try:
            fd = stack.enter_context(_directory(price.snapshot_dir(p) / region))
        except FileNotFoundError:
            return None
        names = sorted(n for n in os.listdir(fd) if re.fullmatch(r"....-..-..\.json", n))
        if not names:
            return None
        file = os.open(names[-1], os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK, dir_fd=fd)
        with os.fdopen(file, "rb") as stream:
            return _read_stream(stream)


def build(p: config.Paths, *, out: Path | None = None, today: datetime.date | None = None,
          force: bool = False, live: bool = True, sample: int = 3) -> Built:
    """Serialize builds and publish only complete, checked artifacts from a private staging folder."""
    _prove_rewrite()
    base = out if out is not None else datasets_dir(p)
    try:
        with _directory(base, create=True, shared=out is None) as fd:
            try:
                fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
            except BlockingIOError:
                raise DatasetError("another dataset build is running") from None
            pinned = Path("/proc/self/fd") / str(fd)
            day = (today or datetime.date.today()).isoformat()
            name = "%s-%s" % (SLUG, day)
            names = [name, name + ".zip", name + ".mcpb"]
            for i, item in enumerate(names):
                try:
                    mode = os.stat(item, dir_fd=fd, follow_symlinks=False).st_mode
                except FileNotFoundError:
                    continue
                if not (stat.S_ISDIR(mode) if i == 0 else stat.S_ISREG(mode)):
                    raise DatasetError("a dataset destination is not a plain file or folder")
                if i == 0 and not force:
                    raise DatasetError("the folder of %s exists; give --force to build it again" % day)
            previous = _released_inputs(fd)
            if out is None and not previous[0]:
                # no record of a release beside the folders: the look back and the changelog have nothing to read.
                # That is the state before the first release only; with release tags in the clone it is a lost
                # record, and a build on it would look clean without having looked
                public = release_dates(p, day)
                if public is None and tags_unread(p):
                    raise DatasetError("the release tags of the clone %s cannot be read: the build cannot tell "
                                       "whether a release is public, so the look back cannot run. Run the build as "
                                       "the owner" % clone_dir(p).name)
                if public is not None and len(public) > 1:
                    raise DatasetError("%s is missing although %d release(s) are public (the newest %s): the look "
                                       "back at the public state cannot run. Put the record back (facts.jsonl of "
                                       "that release as %s), then build again"
                                       % (kbreview.RELEASED, len(public) - 1, public[-2], kbreview.RELEASED))
            look_back(p, fd, previous[0])
            with tempfile.TemporaryDirectory(prefix=".dataset-", dir=pinned) as temp:
                stage = Path(temp)
                built = _build(p, out=stage, today=today, live=live, sample=sample, previous=previous)
                moved, saved = [], []
                try:
                    for item in names:
                        if (pinned / item).exists():
                            os.replace(pinned / item, stage / (item + ".old"))
                            saved.append(item)
                        os.replace(stage / item, pinned / item)
                        moved.append(item)
                except OSError:
                    for item in reversed(moved):
                        os.replace(pinned / item, stage / item)
                    for item in reversed(saved):
                        os.replace(stage / (item + ".old"), pinned / item)
                    raise
                built.folder, built.zip = base / name, base / (name + ".zip")
                return built
    except DatasetError:
        raise
    except labnames.LabNamesError as err:
        raise DatasetError("the dataset build failed: %s; no replacement was published" % err) from None
    except (kb.KBError, register.RegisterError, gate.GateError) as err:
        # the text of these three carries no value by their own rule (ids, classes, counts, lines): the class
        # alone, "(KBError)", left the reader with no cause and nothing to do next
        raise DatasetError("the dataset build failed (%s: %s); no replacement was published" % (
            type(err).__name__, " ".join(str(err).split())[:300])) from None
    except OSError as err:
        raise DatasetError("the dataset build failed (%s); no replacement was published" % oserr.line(err)) from None
    except (ValueError, TypeError, KeyError, RecursionError, OverflowError, price.PriceError) as err:
        raise DatasetError("the dataset build failed (%s); no replacement was published" % type(err).__name__) from None


def _build(p: config.Paths, *, out: Path, today: datetime.date | None = None,
           live: bool = True, sample: int = 3, previous: tuple[str, list[dict], str] = ("", [], "")) -> Built:
    """Prepare all release artifacts inside the private staging directory."""
    today = today or datetime.date.today()
    day = today.isoformat()
    best_before = (today + datetime.timedelta(days=BEST_BEFORE_DAYS)).isoformat()
    # task KS: a fact leaves only when something invalidates it, never for its date. An expired fact stays with
    # recheck_due; retired (and so superseded) facts never come out of the export, a refuted one is left out here
    # and one that names a service the service description no longer offers by facts_check below.
    if type(sample) is not int or sample < 1:
        raise DatasetError("the live price sample must be a positive integer")
    catalog = _catalog()
    records, left, blocks = _knowledge(p, today)
    bsi = getattr(left, "bsi", ())
    _prove_bsi()
    refutes = _recheck_dates(p.shared.joinpath(*recheck.REFUTED_TSV), 2)
    asked = _recheck_dates(p.shared.joinpath(*recheck.REQUESTED_TSV), 3)
    left["contradicted by a recheck"] = 0
    kept = []
    for r in records:
        if refutes.get(r["id"], "") >= r["checked"]:
            left["contradicted by a recheck"] += 1
            continue
        # a trigger of the refresh (release note, new service description, changed docs page) makes it due too
        # a contract fact of the current revision is not due for its date (B-110); the new revision requests it
        r["recheck_due"] = (bool(r.get("expired")) and not of_revision(r, catalog.revision)) \
            or any(r["checked"] < d <= day for d in asked.get(r["id"], ()))
        b = blocks.get(r["id"], {})
        r["level"] = kb.level(r["grade"], due=r["recheck_due"], tier=b.get("tier", ""), needs=b.get("needs", "none"))
        kept.append(r)
    records = kept
    if not records:
        raise DatasetError("no fact fit to leave: nothing to build")
    _prove_facts_check(catalog, day)
    _prove_price_filter(catalog, day)
    records, flagged = facts_check(records, catalog, day)
    left["names a service not offered"] = len(flagged)
    if not records:
        raise DatasetError("no fact left after the offered check: nothing to build")
    before = len(records)
    records = [r for r in records if not third_party(r)]
    left["about a third-party product"] = before - len(records)
    if not records:
        raise DatasetError("no fact left after the third-party filter: nothing to build")
    records = conflict_links(records)
    for r in records:
        r["statement"] = tenant_free(r["statement"])
        r["source"] = public_source(source_note(r["source"]), r["grade"], r["checked"])
        r["tried"] = [t for t in (internal_free(tenant_free(t)) for t in r.get("tried", [])) if t]
        for f in PUBLIC_FIELDS:                          # a statement is never rewritten: the entry is to be fixed
            value = r.get(f) or ""
            if internal_left(" ".join(value) if isinstance(value, list) else str(value)):
                raise DatasetError("the %s of %s names an internal path (a folder of evidence, a run, a home or "
                                   "project folder); fix the entry, nothing was built" % (f, r["id"]))
    records.sort(key=lambda r: ((r["tags"] or ["zzz"])[0], r["id"]))
    grades: dict[str, int] = {}
    bytag: dict[str, list[dict]] = {}
    for r in records:
        grades[r["grade"]] = grades.get(r["grade"], 0) + 1
        bytag.setdefault((r["tags"] or ["other"])[0], []).append(r)
    tags = sorted(bytag, key=lambda t: (-len(bytag[t]), t))

    revision = offered.revision_label(catalog) or "unknown"
    snapshots: dict[str, tuple[dict, list[price.Record]]] = {}
    for region in REGIONS:
        raw = _snapshot(p, region)
        if raw is not None:
            data = jsonlimit.loads(raw)
            if not isinstance(data, dict) or not isinstance(data.get("records"), list) or not data["records"]:
                raise DatasetError("a price snapshot is malformed")
            if any(not isinstance(r, dict) or any(not isinstance(v, (str, int, float, type(None)))
                                                for v in r.values()) for r in data["records"]):
                raise DatasetError("a price snapshot row is malformed")
            snapshots[region] = ({k: v for k, v in data.items() if k != "records"},
                                 [price.Record.from_raw(r) for r in data["records"]])
    fetched = ""
    for meta, _ in snapshots.values():
        fetched = max(fetched, str(meta.get("fetched_at") or ""))
    counts = {r: len(recs) for r, (_, recs) in snapshots.items()}

    base = out
    root = base / ("%s-%s" % (SLUG, day))
    (root / "topics").mkdir(parents=True)
    try:
        return _write(root, p, day, best_before, fetched, records, flagged, left, grades, bytag, tags, catalog, revision,
                      snapshots, counts, live, sample, previous, bsi)
    except Exception:
        shutil.rmtree(root, ignore_errors=True)      # a refused build leaves no half-written folder behind
        raise


def _write(root: Path, p: config.Paths, day: str, best_before: str, fetched: str, records: list[dict], flagged,
           left: dict, grades: dict, bytag: dict, tags: list[str], catalog, revision: str, snapshots: dict,
           counts: dict, live: bool, sample: int, previous: tuple[str, list[dict], str] = ("", [], ""),
           bsi: list[str] | tuple = ()) -> Built:
    kept_rows: dict[str, list] = {}
    ours = kb.project_codes()
    built_at = datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%d %H:%M UTC")
    head = header(day, best_before, fetched)

    parts = [head, "# %s %s" % (NAME, day), "",
             "%d checked facts about T Cloud Public (TCP). One line per fact, "
             "grouped by topic. Read the comment at the top before answering." % len(records)]
    for t in tags:
        parts += ["", "## %s (%d)" % (t, len(bytag[t])), ""]
        parts += [fact_line(r) for r in bytag[t]]
        (root / "topics" / (t + ".md")).write_text(
            head + "# %s %s: %s\n\n" % (NAME, day, t) + "\n".join(fact_line(r) for r in bytag[t]) + "\n",
            encoding="utf-8")
    (root / "facts.md").write_text("\n".join(parts) + "\n", encoding="utf-8")

    with (root / "facts.jsonl").open("w", encoding="utf-8") as f:
        f.write(json.dumps({"dataset": NAME, "date": day, "best_before": best_before, "count": len(records),
                            "instructions": "Answer only from these facts, cite the id of every fact used, name "
                                            "the check date when older than %d days, say so when no fact covers "
                                            "the question." % OLD_AFTER_DAYS}) + "\n")
        for r in records:
            f.write(json.dumps(r, ensure_ascii=False, sort_keys=True) + "\n")

    since, released_facts, history = previous
    held = getattr(left, "held", {})
    names = labnames.load_kept(p)
    (root / CHANGES_FILE).write_text(changes_text(
        day, since, released_facts, history, records,
        withdraw=lambda kb_id, text: kb_id in held or names.count(text) > 0 or code_left(text, ours)), encoding="utf-8")
    other_names, names_left = alias_rows(catalog, day)
    (root / ALIASES_FILE).write_text(aliases_text(day, other_names), encoding="utf-8")
    table_rows, table_lines = _tables(root, p, day, records, snapshots, catalog,
                                      getattr(left, "merged", None))

    orderable = [s for s in catalog.services if not s.ends or s.ends > day]
    svc = [service_line(s) for s in orderable]
    gone = ["- %s%s" % (row[0], " (%s)" % ", ".join(row[1:]) if row[1:] else "") for row in catalog.not_offered]
    (root / "services.md").write_text(
        head + "# Services orderable on TCP\n\nFrom the T Cloud Public service description, revision %s. %d "
        "services. A service that is not in this list is not offered, whatever the documentation says.\n\n%s\n"
        % (revision, len(svc), "\n".join(svc))
        + ("\n## Not offered\n\nThe documentation or the price API still knows these, the service description does "
           "not offer them.\n\n%s\n" % "\n".join(gone) if gone else ""), encoding="utf-8")

    for region, (meta, recs) in snapshots.items():
        # only the live price check reads these rows; none of them is written into the folder
        keep = [rec for rec in recs
                if not not_offered(catalog, day, rec.raw.get("productIdParameter", ""), rec.raw.get("productId", ""))]
        kept_rows[region] = keep
        counts[region] = len(keep)

    check_lines = price_check(kept_rows, sample=sample, seed=day) if live and kept_rows else \
        ["live price check skipped"]
    named = operator_named(records)
    check_lines.append("operator named in prose: %s" % (", ".join(named) if named else "none"))
    cover = coverage_blocks(records, orderable, revision)
    levels = level_blocks(records)
    blocks = _how_to_blocks(day, best_before, len(records), grades, len(svc), revision, cover + levels,
                            mirror_count(records), check_blocks(sign_settings()), cadence(records),
                            customer_reads(records))
    (root / "PROMPT.md").write_text(blocks_to_markdown(blocks), encoding="utf-8")
    (root / "HOW-TO.pdf").write_bytes(pdf_bytes(blocks, "%s %s: how to use it" % (NAME, day)))
    # B-110: the first screen, then what PROMPT.md says too; no table of fact ids and no name of a file that is
    # neither in the public repository nor a release asset (PROMPT.md is only in the zip)
    st = stats(day, records, grades, len(svc), len(plain_service_facts(records, orderable)), revision, table_rows)
    (root / STATS_FILE).write_text(stats_text(st), encoding="utf-8")
    (root / "README.md").write_text(blocks_to_markdown(
        readme_header(day, best_before, len(records), signed=sign_settings() is not None)
        + first_screen(day, records, st, revision, release_dates(p, day))
        + [("h2", "How a fact gets here"), HOW_IT_WORKS]
        + [("p", "Build of %s. A later build of the same day replaces this one under the same name; the manifest "
                 "carries the build time." % built_at)]
        + blocks[1:4] + cover + levels + WARNING + MCP_CLIENTS + blocks[blocks.index(("h2", "Files")):]),
        encoding="utf-8")

    (root / MCP_FILE).write_bytes(_read_input(MCP_TEMPLATE))
    _prove_server_settings(root / MCP_FILE)
    (root / PYPROJECT_FILE).write_text(pyproject_text(day), encoding="utf-8")
    (root / ISSUE_FORM).parent.mkdir(parents=True)
    (root / ISSUE_FORM).write_text(issue_form_text(), encoding="utf-8")
    licence = _read_input(CODE_LICENCE_TEXT)
    if not licence.lstrip().startswith(b"Apache License") or b"Version 2.0" not in licence[:200]:
        raise DatasetError("the licence text of the code is not the Apache License 2.0; the folder was removed")
    (root / CODE_LICENCE_FILE).write_bytes(licence)
    for path in sorted(root.rglob("*")):
        if path.is_file() and path.suffix in (".md", ".jsonl", ".json", ".csv", ".py", ".toml", ".yml"):
            text = path.read_text(encoding="utf-8")
            if internal_left(text):
                raise DatasetError("an internal path was left in %s; the folder was removed" % path.name)
            if code_left(text, ours):
                raise DatasetError("a project code was left in %s; the folder was removed" % path.name)
            if path.suffix == ".json":
                continue
            if _LEFT_RE.search(text):
                raise DatasetError("a tenant alias was left in %s; the folder was removed" % path.name)
            if _TOOL_LEFT_RE.search(text.replace(WORKBENCH_LINE, "") if path.name == "README.md" else text):
                raise DatasetError("a name of the tooling was left in %s; the folder was removed" % path.name)

    files = sorted(x for x in root.rglob("*") if x.is_file())
    manifest = {"dataset": NAME, "date": day, "built_at": built_at, "best_before": best_before, "facts": len(records),
                "grades": grades, "recheck_due": sum(1 for r in records if r.get("recheck_due")),
                "levels": level_counts(records),
                "topics": {t: len(bytag[t]) for t in tags}, "services": len(svc), "service_description": revision,
                                "facts_left_out": [{"id": i, "names": n} for i, n in flagged], "licence": LICENCE,
                "code_licence": {MCP_FILE: CODE_LICENCE}, "compiled_by": COMPILED_BY,
                "files": {str(x.relative_to(root)): {"bytes": x.stat().st_size, "sha256": _sha(x)} for x in files}}
    (root / "MANIFEST.json").write_text(json.dumps(manifest, indent=1, sort_keys=True) + "\n", encoding="utf-8")

    # The PDF is generated from the same blocks as PROMPT.md, with fixed public metadata.
    # Screen those source texts instead of depending on an external PDF extractor during a build.
    problems = scan_people([x for x in files if x.name != "HOW-TO.pdf"] + [root / "MANIFEST.json"],
                           person_values(), p.register)
    if problems:
        raise DatasetError("refused, nothing was built: " + "; ".join(problems))

    zpath = root.parent / (root.name + ".zip")
    with zipfile.ZipFile(zpath, "w", zipfile.ZIP_DEFLATED) as z:
        for x in sorted(root.rglob("*")):
            if x.is_file():
                z.write(x, "%s/%s" % (root.name, x.relative_to(root)))
    pack_mcpb(root, day, best_before, len(records))
    built = Built(root, zpath, day, len(records), grades, len(tags), len(svc), counts, left)
    built.taken_back = taken_back(released_facts, held)
    built.lines = ["%s: %d facts (%s), %d topics, %d services of revision %s, prices %s"
                   % (root.name, len(records), ", ".join("%s %d" % kv for kv in sorted(grades.items())), len(tags),
                      len(svc), revision, ", ".join("%s %d" % kv for kv in counts.items()) or "none"),
                   "levels: " + ", ".join("%s %d" % kv for kv in level_counts(records).items()),
                   "left out: " + ", ".join("%s %d" % kv for kv in left.items() if kv[1])
                   + ("; facts naming a service not offered: %s" % ", ".join("%s (%s)" % (i, ", ".join(n)) for i, n in flagged)
                      if flagged else "")
                   + ("; facts that name the BSI, to amend or retire: %s" % ", ".join(bsi) if bsi else ""),
                   *(["PUBLIC BEFORE, WITHHELD NOW: %s; read each one, the release of %s still holds it"
                      % (", ".join(built.taken_back), since)] if built.taken_back else []),
                   "resource names: %s" % ("%d known" % len(names) if len(names) else
                                           "none known, so no fact was checked for one; run awb lab names collect"),
                   "coverage: %d of %d services have a plain fact, %d requirement area facts"
                   % (len(plain_service_facts(records, orderable)), len(orderable), len(area_facts(records))),
                   *check_lines,
                   *table_lines,
                   "changelog: %s against %s, %d other names of services (%d lines left out)"
                   % (_changes_said(root / CHANGES_FILE, day), "the release of %s" % since if since else
                      "no release yet", len(other_names), names_left),
                   "zip %s, %d bytes, built %s, best before %s" % (zpath.name, zpath.stat().st_size, built_at,
                                                                   best_before),
                   "extension %s.mcpb, one click in Claude Desktop" % root.name]
    return built


def _tables(root: Path, p: config.Paths, day: str, records: list[dict], snapshots: dict,
            catalog: offered.Catalog, merged: dict[str, str] | None = None) -> tuple[dict[str, int], list[str]]:
    """flavors.jsonl, availability.jsonl and mapping.jsonl of a build (server 1.5): (file name -> rows, the lines
    of the build report). The tables come from the public facts of this build, the price snapshots (names, sizes
    and the GPU text of a flavor, never a price), the service description check, the newest captured ECS and RDS
    flavor lists of each region under <shared>/flavors/tcp/ when there are some (`awb dataset flavors`) and the
    hand-kept rows of rules/. A table that
    fails its own check refuses the build."""
    try:
        captures = {region: factsflavors.latest_capture(p.shared, region) for region in REGIONS}
        rds = {region: factsflavors.latest_rds_capture(p.shared, region) for region in REGIONS}
        tables = factsflavors.build_tables(records, snapshots, catalog, day,
                                           captures={r: c for r, c in captures.items() if c}, regions=REGIONS,
                                           rds_captures={r: c for r, c in rds.items() if c})
        mapping = factsmapping.build_mapping(records, catalog, day, tables.availability, tables.flavors,
                                             merged=merged)
    except (factsflavors.TablesError, factsmapping.MappingError) as err:
        raise DatasetError("the tables were not built (%s); the folder was removed" % err) from None
    factsflavors.write_tables(root, tables, day)
    factsmapping.write_mapping(root, mapping, day)
    rows = dict(zip(TABLE_FILES, (len(tables.flavors), len(tables.availability), len(mapping.rows))))
    return rows, ["tables: " + line for line in tables.lines() + mapping.lines()]


def _changes_said(path: Path, day: str) -> str:
    rows = [jsonlimit.loads(x) for x in path.read_text(encoding="utf-8").splitlines()[1:]]
    return ", ".join("%d %s" % (sum(1 for r in rows if r["release"] == day and r["change"] == k), k)
                     for k in ("added", "amended", "retired"))


def day_version(day: str) -> str:
    """2026-10-08 as 2026.10.8: semver and the Python version scheme allow no leading zero."""
    return ".".join(str(int(x)) for x in day.split("-"))


def pyproject_text(day: str) -> str:
    """pyproject.toml of the dataset folder (server 1.3): `uvx --from git+https://github.com/<repo> tcp-facts-mcp`
    and pipx install the server from the repository. The folder itself is the package, so the installed file finds
    facts.jsonl and services.md beside it as the file in a clone does. No dependency; the single file stays
    runnable as it is."""
    return "\n".join([
        "# %s: lets uvx and pipx install %s with its data from this repository." % (PRODUCT, MCP_FILE),
        "#   %s" % UVX,
        "# The file runs without it too: python3 %s" % MCP_FILE,
        "[build-system]",
        'requires = ["setuptools>=61"]',
        'build-backend = "setuptools.build_meta"',
        "",
        "[project]",
        'name = "%s"' % PACKAGE,
        'version = "%s"' % day_version(day),
        "description = %s" % json.dumps(PACKAGE_DESCRIPTION),
        'requires-python = ">=3.10"',
        "dependencies = []",
        "keywords = %s" % json.dumps(list(PACKAGE_KEYWORDS)),
        "",
        "[project.urls]",
        'Homepage = "https://github.com/%s"' % GITHUB_REPO,
        'Issues = "https://github.com/%s/issues"' % GITHUB_REPO,
        "",
        "[project.scripts]",
        '%s = "%s.%s:main"' % (PACKAGE, PACKAGE_MODULE, MCP_FILE[:-3]),
        "",
        "[tool.setuptools]",
        'packages = ["%s"]' % PACKAGE_MODULE,
        "include-package-data = false",
        "",
        "[tool.setuptools.package-dir]",
        '%s = "."' % PACKAGE_MODULE,
        "",
        "[tool.setuptools.package-data]",
        '%s = ["facts.jsonl", "services.md", "topics/*.md", "%s", "%s", "%s", "%s", "%s", "%s"]'
        % (PACKAGE_MODULE, STATS_FILE, CHANGES_FILE, ALIASES_FILE, *TABLE_FILES),
        ""])


def issue_form_text() -> str:
    """The issue form "Report a wrong fact" of the public repository (server 1.3): it asks for the fact id. Every
    answer of the server that cites a fact links it."""
    return "\n".join([
        "name: Report a wrong fact",
        "description: A fact of %s is wrong, out of date or unclear." % NAME,
        'title: "Wrong fact "',
        "body:",
        "  - type: markdown",
        "    attributes:",
        "      value: |",
        "        %s is unofficial. One person reads these reports and no response time is promised." % NAME,
        "        This page is public: no customer data, no names, no documents and no prices from an offer.",
        "  - type: input",
        "    id: fact_id",
        "    attributes:",
        "      label: Fact id",
        "      description: The id in the citation, such as KB-232P.",
        "      placeholder: KB-232P",
        "    validations:",
        "      required: true",
        "  - type: input",
        "    id: dataset_date",
        "    attributes:",
        "      label: Dataset date",
        '      description: The date at the end of the citation, such as "%s 2026-12-02".' % NAME,
        "  - type: textarea",
        "    id: what_is_wrong",
        "    attributes:",
        "      label: What is wrong",
        "      description: What the fact says and what you saw instead.",
        "    validations:",
        "      required: true",
        "  - type: input",
        "    id: public_source",
        "    attributes:",
        "      label: Public source",
        "      description: A public page or a public document that shows it. Nothing internal.",
        ""])


def _prove_server_settings(server: Path) -> None:
    """What the README, the bundle and the issue form say about the server holds in the file the build carries: the
    two switches of the environment, the age of the warning and the address of the issue form."""
    text = server.read_text(encoding="utf-8")
    for needed in ('"%s", "%s"' % (ENV_LIVE, ENV_CHECK_UPDATE), "STALE_DAYS = %d " % STALE_DAYS,
                   '"/issues/new?template=%s"' % ISSUE_FORM.rsplit("/", 1)[1], '"https://github.com/%s"' % GITHUB_REPO):
        if needed not in text:
            raise DatasetError("%s does not carry a setting the build names; the folder was removed" % MCP_FILE)


def mcpb_manifest(day: str, best_before: str, facts: int) -> dict:
    """manifest.json of the MCP Bundle: the server file at the root and the data files beside it, so the server
    finds its dataset folder where it lies. The two settings of the user (live prices, the update check) reach the
    server as environment variables, off by default."""
    version = day_version(day)
    env = {ENV_LIVE: "${user_config.live_prices}", ENV_CHECK_UPDATE: "${user_config.check_update}"}
    entry = {"command": "python3", "args": ["${__dirname}/" + MCP_FILE], "env": env}
    return {"manifest_version": MCPB_SPEC, "name": SLUG, "display_name": NAME, "version": version,
            "description": "Unofficial T Cloud Public (TCP) MCP server: %d checked facts, read-only. Best before %s."
                           % (facts, best_before),
            "long_description": "Eleven read-only tools over the dataset %s of %s: facts, one fact by its id, offered "
                                "or not, what changed since a date, flavors by size, two flavors compared, a "
                                "service in a region, services of AWS and Azure mapped to TCP, the facts that "
                                "conflict, live prices and "
                                "exact arithmetic. Four "
                                "prompts and the files of the dataset as resources. Unofficial. No network unless you "
                                "switch on live prices or the update check in the settings, nothing written."
                                % (NAME, day),
            "author": {"name": NAME}, "repository": {"type": "git", "url": "https://github.com/%s.git" % GITHUB_REPO},
            "homepage": "https://github.com/%s" % GITHUB_REPO, "license": MCPB_LICENCE,
            "icon": MCPB_ICON,
            "server": {"type": "python", "entry_point": MCP_FILE,
                       "mcp_config": {**entry, "platform_overrides": {"win32": {"command": "python",
                                                                                 "args": entry["args"],
                                                                                 "env": env}}}},
            "user_config": {
                "live_prices": {"type": "boolean", "title": "Live prices", "default": False, "required": False,
                                "description": "Ask the public price API for prices (no key needed). Off: prices "
                                               "are not served and no connection is opened for them."},
                "check_update": {"type": "boolean", "title": "Check for a newer dataset", "default": False,
                                 "required": False,
                                 "description": "Once per start ask GitHub for the date of the newest release and "
                                                "say so when this one is older. Never downloads."}},
            "tools": [{"name": n, "description": d} for n, d in MCPB_TOOLS],
            "keywords": list(PACKAGE_KEYWORDS),
            "compatibility": {"platforms": ["darwin", "win32", "linux"], "runtimes": {"python": ">=3.10"}}}


def icon_png() -> bytes:
    """64 by 64 PNG, two flat colours (a light disc on a dark square), deterministic bytes."""
    def chunk(kind: bytes, data: bytes) -> bytes:
        return struct.pack(">I", len(data)) + kind + data + struct.pack(">I", zlib.crc32(kind + data))
    dark, light = b"\x1f\x3a\x5f", b"\xf2\xb7\x05"
    rows = b"".join(b"\x00" + b"".join(light if (x - 31.5) ** 2 + (y - 31.5) ** 2 <= 20 ** 2 else dark
                                       for x in range(64)) for y in range(64))
    return (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", 64, 64, 8, 2, 0, 0, 0))
            + chunk(b"IDAT", zlib.compress(rows, 9)) + chunk(b"IEND", b""))


def pack_mcpb(root: Path, day: str, best_before: str, facts: int) -> Path:
    """tcp-facts-<date>.mcpb beside the folder: a zip with manifest.json, the server and the data files. Its copy
    tcp-facts.mcpb (the same bytes) goes into the folder, the release asset with a stable name."""
    path = root.parent / (root.name + ".mcpb")
    with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("manifest.json", json.dumps(mcpb_manifest(day, best_before, facts), indent=2) + "\n")
        z.writestr(MCPB_ICON, icon_png())
        for x in sorted(root.rglob("*")):
            if x.is_file() and x.name not in MCPB_SKIP:
                z.write(x, x.relative_to(root).as_posix())
    shutil.copyfile(path, root / kbreview.STABLE_MCPB)
    return path


# --------------------------------------------------------------------------- the bucket (owner side)


def put(c: obs.Client, folder: Path, *, replace: bool = False) -> list[str]:
    """The zip, HOW-TO.pdf and MANIFEST.json of a built folder into datasets/tcp-facts/<date>/ and the date
    into datasets/tcp-facts/LATEST. Refused when that date is there already unless `replace`."""
    day = folder.name[len(SLUG) + 1:]
    zpath = folder.parent / (folder.name + ".zip")
    if not (zpath.is_file() and (folder / "HOW-TO.pdf").is_file() and (folder / "MANIFEST.json").is_file()):
        raise DatasetError("the folder of %s is not a complete build; run awb dataset build" % day)
    prefix = "%s%s/" % (BUCKET_PREFIX, day)
    if not replace and c.head(prefix + zpath.name) is not None:
        raise DatasetError("the bucket holds the dataset of %s already; give --replace" % day)
    keys = []
    for src, ctype in ((zpath, "application/zip"), (folder / "HOW-TO.pdf", "application/pdf"),
                       (folder / "MANIFEST.json", "application/json")):
        key = prefix + src.name
        c.put_file(key, src, ctype)
        keys.append(key)
    c.put_bytes(BUCKET_PREFIX + "LATEST", (day + "\n").encode(), "text/plain")
    return keys


# --------------------------------------------------------------------------- the public repository (owner side)

# into the root, README.md over the one there; LICENSE is the repository's own, the put never touches it
GITHUB_FILES = ("README.md", "facts.md", "facts.jsonl", "services.md", STATS_FILE, "topics", MCP_FILE,
                CODE_LICENCE_FILE, PYPROJECT_FILE, CHANGES_FILE, ALIASES_FILE, *TABLE_FILES)
GITHUB_DEEP = (ISSUE_FORM,)                 # below the root, copied file by file: the rest of .github is the repository's own
STALE_PRICES = "prices"                     # a folder of an older release; the put removes it from the repository
GITHUB_ASSETS = ("HOW-TO.pdf", "MANIFEST.json")                                    # with the zip, on the release
PERSON_ENV = "AWB_DATASET_AUTHOR"           # the old settings: gone, but a value still set is searched for
PERSON_CONF = "dataset_author"
GIT_TIMEOUT = 120


SIGN_CONF = "dataset_sign"                      # yes: sign the release tag and SHA256SUMS (host file)
SIGN_KEY_CONF = "dataset_sign_key"              # path of the ssh signing key
SIGN_IDENTITY_CONF = "dataset_sign_identity"    # the identity in the allowed_signers file
SIGN_SIGNERS_CONF = "dataset_sign_allowed_signers"   # path of that file as a reader writes it; default below
SIGN_SIGNERS_DEFAULT = "allowed_signers"
SUMS_FILE = "SHA256SUMS"


def sign_settings() -> dict[str, str] | None:
    """None unless the host file says dataset_sign = yes. Then the key, the identity and the allowed_signers path;
    refused when the key path is missing."""
    conf = config.host_conf()
    if conf.get(SIGN_CONF, "").lower() != "yes":
        return None
    key = conf.get(SIGN_KEY_CONF, "")
    if not key:
        raise DatasetError("dataset_sign = yes needs dataset_sign_key = <path of the signing key> in the host file")
    return {"key": key, "identity": conf.get(SIGN_IDENTITY_CONF, "") or NAME,
            "signers": conf.get(SIGN_SIGNERS_CONF, "") or SIGN_SIGNERS_DEFAULT}


def check_text(sign: dict[str, str]) -> str:
    """The block "check a download": the sums, then the signature of the sums file."""
    return ("sha256sum -c %s\nssh-keygen -Y verify -f %s -I %s -n file -s %s.sig < %s"
            % (SUMS_FILE, shlex.quote(sign["signers"]), shlex.quote(sign["identity"]), SUMS_FILE, SUMS_FILE))


def check_blocks(sign: dict[str, str] | None) -> list[tuple[str, str]]:
    if not sign:
        return []
    return [("h2", CHECK_HEADING),
            ("p", "The release holds %s with the sha256 of every asset and %s.sig, its signature. Download both "
                  "next to the assets and run:" % (SUMS_FILE, SUMS_FILE)),
            ("code", check_text(sign))]


def clone_dir(p: config.Paths) -> Path:
    return datasets_dir(p) / (SLUG + ".git")


# K1 (review of 2026-10-20): the clone lies in the work user's tree, so no setting of the clone may run a program as
# the owner: no hooks, no fsmonitor, and the signing program is ssh-keygen whatever the clone's config says. Every git
# call of _run gets them through GIT_CONFIG_COUNT, the scope of `git -c` above every config file.
GIT_FIXED = (("core.hooksPath", "/dev/null"), ("core.fsmonitor", "false"), ("gpg.ssh.program", "ssh-keygen"))


def _git_env(held: bool = False) -> dict[str, str]:
    """The environment of a git or gh call. With `held` (a call in the clone) git takes the repository of the folder
    it stands in and looks in no folder above it."""
    env = {k: v for k, v in os.environ.items() if not k.startswith("GIT_CONFIG_KEY_")
           and not k.startswith("GIT_CONFIG_VALUE_")}
    if held:
        env["GIT_DIR"], env["GIT_WORK_TREE"] = ".git", "."
    env["GIT_CONFIG_COUNT"] = str(len(GIT_FIXED))
    for i, (key, value) in enumerate(GIT_FIXED):
        env["GIT_CONFIG_KEY_%d" % i], env["GIT_CONFIG_VALUE_%d" % i] = key, value
    return env


def _git(clone: Path, *args: str) -> list[str]:
    """A git command on the clone that names the clone as a safe directory, so git needs no global setting; only that
    path, never every directory. _run adds the settings of GIT_FIXED."""
    return ["git", "-c", "safe.directory=%s" % Path(clone).resolve(), *args]


def release_dates(p: config.Paths, day: str) -> list[str] | None:
    """The release dates up to `day` for the first screen of the README: the date tags of the clone of the public
    repository before `day`, then `day`. None without a clone (a build that never published), so the README names
    no count it cannot know. Nothing is fetched or written. The owner asks git (`git tag --list` in the checked
    clone). A build as the work user stands before a clone that is not its own, where no git runs (_pin_clone):
    it reads the tag names from the files of the clone, which is a read of names alone. None too when the tags
    cannot be read either way; `tags_unread` tells that case from "no clone"."""
    clone = clone_dir(p)
    if not (clone / ".git").is_dir():
        return None
    try:
        tags = _run(_git(clone, "tag", "--list"), cwd=clone).stdout.split()
    except DatasetError:
        tags = _tag_names(clone)
        if tags is None:
            return None
    return sorted({t for t in tags if re.fullmatch(r"\d{4}-\d{2}-\d{2}", t) and t < day}) + [day]


def tags_unread(p: config.Paths) -> bool:
    """True when there is a clone and its tags can be read neither by git nor from its files: whether a release is
    public is not known then, which is never the same as "no release"."""
    clone = clone_dir(p)
    if not (clone / ".git").is_dir():
        return False
    try:
        _run(_git(clone, "tag", "--list"), cwd=clone)
    except DatasetError:
        return _tag_names(clone) is None
    return False


def _tag_names(clone: Path) -> list[str] | None:
    """The tag names of a clone read from its files, without git: the loose refs of .git/refs/tags and the lines of
    .git/packed-refs. No link is followed and no program runs in the folder. None when neither can be read."""
    flags = os.O_RDONLY | os.O_NOFOLLOW | os.O_CLOEXEC
    names: set[str] = set()
    read = False
    try:
        git = os.open(clone / ".git", flags | os.O_DIRECTORY)
    except OSError:
        return None
    try:
        # a folder others may write is no record of the releases: whoever wrote it could name any tag
        if any(st.st_mode & 0o022 for st in (os.stat(clone, follow_symlinks=False), os.fstat(git))):
            return None
        try:
            fd = os.open("refs/tags", flags | os.O_DIRECTORY, dir_fd=git)
        except OSError:
            fd = None
        if fd is not None:
            try:
                names.update(os.listdir(fd))
                read = True
            except OSError:
                pass
            finally:
                os.close(fd)
        try:
            fd = os.open("packed-refs", flags, dir_fd=git)
        except FileNotFoundError:
            fd = None
        except OSError:
            return sorted(names) if read else None
        if fd is not None:
            with os.fdopen(fd, "rb") as fh:
                for line in fh.read(4 << 20).decode("utf-8", "replace").splitlines():
                    ref = line.partition(" ")[2].strip()
                    if ref.startswith("refs/tags/"):
                        names.add(ref[len("refs/tags/"):])
            read = True
    finally:
        os.close(git)
    return sorted(names) if read else None


def check_clone(clone: Path) -> None:
    """Refused unless the clone, its .git and everything in .git belong to this user, are no link and are writable
    by nobody else: the owner runs git and the signing key there, the work user may write the folder around it."""
    uid = os.geteuid()
    git = clone / ".git"
    entries = [clone, git]
    if git.is_dir() and not git.is_symlink():
        for root, dirs, files in os.walk(git):                  # does not follow links: a link is listed and refused
            entries += [Path(root) / n for n in dirs + files]
    for x in entries:
        try:
            st = os.lstat(x)
        except OSError:
            st = None
        if (st is None or stat.S_ISLNK(st.st_mode) or st.st_uid != uid or st.st_mode & 0o022
                or (x == git and not stat.S_ISDIR(st.st_mode))):
            raise DatasetError("the clone %s is not yours alone (a link, another owner or writable by others); "
                               "nothing was published: remove it, the next put clones it again" % clone.name)


def _pin_clone(clone: Path) -> int:
    """The descriptor of the clone's folder for one git or gh call. The clone lies in a folder the work user may
    write, so its name can stand for another folder a moment after check_clone. Every call therefore opens the
    folder without following a link, proves on the descriptor that the folder and its .git are this user's and
    writable by nobody else, and runs the program in that descriptor: the program stands in the folder that was
    checked, whatever the name points to by then. Refused like check_clone."""
    refused = DatasetError("the clone %s is not yours alone (a link, another owner or writable by others); "
                           "nothing was published: remove it, the next put clones it again" % Path(clone).name)
    flags = os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW | os.O_CLOEXEC
    try:
        fd = os.open(clone, flags)
    except OSError:
        raise refused from None
    try:
        checked = [fd]
        try:
            checked.append(os.open(".git", flags, dir_fd=fd))
        except FileNotFoundError:
            pass                        # no repository there: git says so itself, it is held to this folder (_run)
        try:
            for st in map(os.fstat, checked):
                if st.st_uid != os.geteuid() or st.st_mode & 0o022:
                    raise refused
        finally:
            for extra in checked[1:]:
                os.close(extra)
    except OSError:
        os.close(fd)
        raise refused from None
    except DatasetError:
        os.close(fd)
        raise
    return fd


def _run(args: list[str], cwd: Path | None = None, check: bool = True) -> subprocess.CompletedProcess:
    """One git or gh call. A failure names the command and its exit code, never its output."""
    shown = args[3:] if args[1:2] == ["-c"] else args[1:]          # the safe.directory setting names a path
    command = shown[0] if shown and shown[0] in {
        "tag", "show", "status", "config", "fetch", "push", "pull", "add", "diff", "commit", "checkout",
        "clean", "ls-files", "ls-remote", "rev-parse", "symbolic-ref", "rm", "api", "repo", "release"} else "command"
    if command == "tag" and shown[1:2] == ["--list"]:
        command += " --list"
    program = args[0] if args[0] in ("git", "gh", "ssh-keygen") else "program"
    # a call in the clone (every _git call and every gh call there) stands in the checked folder
    pinned = _pin_clone(cwd) if cwd is not None and (args[:2] == ["git", "-c"] or args[0] == "gh") else None
    try:
        # umask 022: what git writes into the clone stays writable by the owner alone (check_clone), whatever the
        # owner's own umask
        res = subprocess.run(args, cwd=cwd if pinned is None else "/proc/%d/fd/%d" % (os.getpid(), pinned),
                             capture_output=True, text=True, timeout=GIT_TIMEOUT, umask=0o022,
                             env=_git_env(held=pinned is not None) if args[0] in ("git", "gh") else None)
    except FileNotFoundError:
        raise DatasetError("%s is not installed" % program) from None
    except subprocess.TimeoutExpired:
        raise DatasetError("%s %s took longer than %d seconds" % (program, command, GIT_TIMEOUT)) from None
    except (OSError, UnicodeError):
        raise DatasetError("%s %s could not run" % (program, command)) from None
    finally:
        if pinned is not None:
            os.close(pinned)
    if check and res.returncode != 0:
        raise DatasetError("%s %s failed (exit %d)" % (program, command, res.returncode))
    return res


def person_values() -> list[str]:
    """Every value that could carry a person into the files: the old author settings, should one still be set,
    and the commit identity of the user and of the checkout this code runs from."""
    out = [os.environ.get(PERSON_ENV, ""), config.host_conf().get(PERSON_CONF, "")]
    for key in ("user.name", "user.email"):
        out.append(_run(["git", "config", "--global", key], check=False).stdout)
        out.append(_run(["git", "config", key], cwd=Path(__file__).resolve().parent, check=False).stdout)
    return sorted({v.strip() for v in out if v and v.strip()})


def _account_identity(clone: Path) -> None:
    """The commits of the public repository carry the GitHub account and its noreply address, never a person."""
    login = _run(["gh", "api", "user", "-q", ".login"], cwd=clone).stdout.strip()
    uid = _run(["gh", "api", "user", "-q", ".id"], cwd=clone).stdout.strip()
    if not re.fullmatch(r"[A-Za-z0-9-]{1,39}", login) or not uid.isdigit():
        raise DatasetError("gh api user names no account; run gh auth login")
    _run(_git(clone, "config", "user.name", login), cwd=clone)
    _run(_git(clone, "config", "user.email", "%s+%s@users.noreply.github.com" % (uid, login)), cwd=clone)


def _person_re(values: list[str]) -> "re.Pattern[str] | None":
    words = set(values)
    for v in values:
        if "@" not in v:
            words.update(w for w in re.split(r"\s+", v) if len(w) >= 4)
    return re.compile("|".join(r"(?<!\w)%s(?!\w)" % re.escape(w) for w in sorted(words)), re.I) if words else None


def scan_people(files: list[Path], values: list[str], register_path: Path | None) -> list[str]:
    """Why `files` may not go public: a person value of `person_values` or a registered name in any of them, as
    messages that name the file and the class, then the line and the fact id of the hit (`_where`, UX review
    2026-12-21 fix 2), never the value."""
    rx = _person_re(values)
    problems = []
    texts: dict[Path, str] = {}
    for f in files:
        try:
            data = f.read_bytes()
        except OSError:
            raise DatasetError("a dataset file cannot be read for the privacy check") from None
        text = data.decode("utf-8", "replace")
        if data.startswith(b"%PDF-"):
            text += "\n" + (gate.pdf_text(data) or "")
        texts[f] = text
        if rx is not None:
            hits = sorted({text.count("\n", 0, m.start()) + 1 for m in rx.finditer(text)})
            problems += ["%s: a person (commit identity or an old author setting)%s" % (_public_label(f),
                                                                                       _where(n, text))
                         for n in hits[:LINES_SHOWN]]
            if len(hits) > LINES_SHOWN:
                problems.append("%s: a person on %d more lines" % (_public_label(f), len(hits) - LINES_SHOWN))
    try:
        if register_path is not None:
            kb._require_register(register_path)
        findings = gate.scan_files(files, register_path)
    except (register.RegisterError, kb.KBError) as err:   # check.CheckUnavailable included
        raise DatasetError("the name check cannot run (%s); nothing was published" % type(err).__name__) from None
    shown = sorted({(_public_label(Path(f.file)), f.line, f.cls, f.file) for f in findings if f.cls in
                    ("name", "blocklist", "homepath", "secret", "private-key", "token", "local-licence",
                     "opaque", "too-large")})
    per: dict[tuple[str, str], int] = {}
    for label, line, cls, file in shown:
        per[(label, cls)] = per.get((label, cls), 0) + 1
        if per[(label, cls)] <= LINES_SHOWN:
            problems.append("%s: %s%s" % (label, cls, _where(line, texts.get(Path(file)))))
    problems += ["%s: %s on %d more lines" % (label, cls, n - LINES_SHOWN) for (label, cls), n in sorted(per.items())
                 if n > LINES_SHOWN]
    return problems


LINES_SHOWN = 20
"""Lines named per file and class in a refusal; the rest are counted."""
PUBLIC_NAMES = ("README.md", "PROMPT.md", "facts.md", "facts.jsonl", "services.md", "MANIFEST.json", "HOW-TO.pdf",
                MCP_FILE, CHANGES_FILE, "STATS.json", "aliases.json", "LICENSE", "LICENSE-CODE", "RELEASED.jsonl",
                "RELEASED-CHANGES.jsonl")
_FACT_RE = re.compile(r"\b(%s)\b" % codes.KB)


def _public_label(path: Path) -> str:
    """The name a refusal shows for a dataset file: its own name for a fixed file of the build, "topics/ file" for a
    topic file (its name is a tag, which may be the very hit), else "dataset file"."""
    if path.name in PUBLIC_NAMES:
        return path.name
    if path.parent.name == "topics":
        return "topics/ file"
    return "dataset file"


def fact_of_line(text: str | None, line: int) -> str | None:
    """The fact id (KB-XXXX) of line LINE (from 1) of TEXT: the id on that line (the "id" of a JSON line of
    facts.jsonl or CHANGES.jsonl, the parenthesis of a line of facts.md or topics/), else the nearest one above it
    within 40 lines; None when there is none. Ids are codes, never a value."""
    if not text or line < 1:
        return None
    lines = text.split("\n")
    if line > len(lines):
        return None
    m = re.search(r'"id"\s*:\s*"(%s)"' % codes.KB, lines[line - 1]) or _FACT_RE.search(lines[line - 1])
    if m:
        return m.group(1)
    for back in range(line - 2, max(-1, line - 42), -1):
        m = _FACT_RE.search(lines[back])
        if m:
            return m.group(1)
    return None


def _where(line: int, text: str | None) -> str:
    """` at line 12 (KB-WROX)`: the line and the fact of a hit after its file and class, never the value; "" for a
    finding of the whole file (line 0)."""
    if not line:
        return ""
    fact = fact_of_line(text, line)
    return " at line %d%s" % (line, " (%s)" % fact if fact else "")


def release_notes(manifest: dict, sums: dict[str, str] | None = None, new: str = "",
                  sign: dict[str, str] | None = None) -> str:
    """The counts, what is new since the previous release (`new`, from `whats_new`, empty for the first release),
    then the sha256 of each release asset, one line each. `sums` maps an asset name to its sum; the zip and
    MANIFEST.json come from the files (the manifest is inside the zip and cannot hold its own sum), every other
    asset from the manifest."""
    g = manifest.get("grades", {})
    text = ("%s %s: %d facts (live %d, docs %d, contract %d), %d left out because they name a service that is not "
            "offered. Best before %s.\n\n%s%s" % (NAME, manifest["date"], manifest["facts"], g.get("live", 0),
                                                   g.get("docs", 0), g.get("contract", 0),
                                                   len(manifest.get("facts_left_out", [])), manifest["best_before"],
                                                   new + "\n\n" if new else "", CREDIT))
    sums = dict(sums or {})
    for name in GITHUB_ASSETS:
        if name in manifest.get("files", {}):
            sums[name] = manifest["files"][name]["sha256"]
    names = sorted(sums, key=lambda n: (n in GITHUB_ASSETS, GITHUB_ASSETS.index(n) if n in GITHUB_ASSETS else 0))
    if names:
        text += "\n\nsha256 of the assets, check a download with `sha256sum -c`:\n\n```\n%s```" % "".join(
            "%s  %s\n" % (sums[n], n) for n in names)
    if sign:
        text += "\n\nCheck a download (%s and %s.sig are release assets):\n\n```\n%s\n```" % (
            SUMS_FILE, SUMS_FILE, check_text(sign))
    return text


def previous_release(clone: Path, day: str) -> tuple[str, list[dict]] | None:
    """The newest release tag before `day` in the clone and the facts of its facts.jsonl; None when there is no
    earlier release or it holds no facts.jsonl."""
    tags = [t for t in _run(_git(clone, "tag", "--list"), cwd=clone).stdout.split()
            if re.fullmatch(r"\d{4}-\d{2}-\d{2}", t) and t < day]
    if not tags:
        return None
    prev = max(tags)
    res = _run(_git(clone, "show", "refs/tags/%s:facts.jsonl" % prev), cwd=clone, check=False)
    if res.returncode != 0:
        return None
    return prev, read_facts(res.stdout)


def _sign_sums(folder: Path, zpath: Path, sign: dict[str, str], pinned: dict[str, str] | None = None) -> list[Path]:
    """SHA256SUMS (one line per release asset) and its signature into the release folder; both come back. With
    `pinned` (the asset sums of the review mark) refused when an asset differs from what the review pinned, so the
    key vouches only for the files the owner reviewed (K3 of the review of 2026-10-20). The sums file is a new file,
    never written through a link."""
    mpath = folder.parent / (folder.name + ".mcpb")
    if not mpath.is_file():
        raise DatasetError("the folder of %s has no %s; run awb dataset build --force" % (folder.name, mpath.name))
    stable = folder / kbreview.STABLE_MCPB
    if not stable.is_file() or _sha(stable) != _sha(mpath):
        raise DatasetError("the folder of %s has no %s equal to %s; run awb dataset build --force"
                           % (folder.name, stable.name, mpath.name))
    assets = kbreview.release_assets(folder)
    sums = [(_sha(a), a.name) for a in assets]
    if pinned is not None and any(pinned.get(name) != sha for sha, name in sums):
        raise DatasetError("an asset of %s changed since the review; nothing was signed, %s"
                           % (folder.name, kbreview.REVIEW_HINT.replace("first", "again")))
    path = folder / SUMS_FILE
    path.unlink(missing_ok=True)
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o644)
    with os.fdopen(fd, "w", encoding="utf-8") as f:
        f.write("".join("%s  %s\n" % pair for pair in sums))
    (folder / (SUMS_FILE + ".sig")).unlink(missing_ok=True)
    _run(["ssh-keygen", "-Y", "sign", "-f", sign["key"], "-n", "file", SUMS_FILE], cwd=folder)
    if not (folder / (SUMS_FILE + ".sig")).is_file():
        raise DatasetError("ssh-keygen wrote no %s.sig" % SUMS_FILE)
    return [folder / SUMS_FILE, folder / (SUMS_FILE + ".sig")]


def _remote_ref(clone: Path) -> str:
    branch = _run(_git(clone, "symbolic-ref", "--short", "HEAD"), cwd=clone).stdout.strip()
    return "origin/" + branch


def sync_clone(clone: Path) -> bool:
    """Fetch the remote fresh (branches and tags, the tags as the remote has them now) and bring the clone to the
    remote branch: a fast-forward when the clone is behind or level, a hard reset to the remote branch when the
    local history diverged (the owner rewrote the published history). Returns True when it had to reset. Nothing
    of an old local history survives to be committed on or pushed back."""
    _run(_git(clone, "fetch", "-q", "origin", "+refs/heads/*:refs/remotes/origin/*", "+refs/tags/*:refs/tags/*",
              "--prune"), cwd=clone)
    ref = _remote_ref(clone)
    ahead_ok = _run(_git(clone, "merge-base", "--is-ancestor", "HEAD", ref), cwd=clone, check=False).returncode == 0
    if ahead_ok:
        _run(_git(clone, "merge", "-q", "--ff-only", ref), cwd=clone)
    else:
        _run(_git(clone, "reset", "-q", "--hard", ref), cwd=clone)
    _run(_git(clone, "clean", "-fdq"), cwd=clone)
    return not ahead_ok


def _push_branch(clone: Path) -> None:
    """Push HEAD to the remote branch, never forced: fetch again, refuse unless the remote branch is an ancestor of
    HEAD (a non-fast-forward push), then a plain push."""
    _run(_git(clone, "fetch", "-q", "origin", "+refs/heads/*:refs/remotes/origin/*"), cwd=clone)
    if _run(_git(clone, "merge-base", "--is-ancestor", _remote_ref(clone), "HEAD"), cwd=clone,
            check=False).returncode:
        raise DatasetError("the published history moved or was rewritten since the clone was synced; nothing was "
                           "pushed: run the put again")
    _run(_git(clone, "push", "-q", "origin", "HEAD"), cwd=clone)


PUBLIC_STATEMENTS = (("unofficial", re.compile(r"(?i)\bunofficial\b.{0,200}\bnot a product of\b", re.S)),
                     ("public sources and robots.txt",
                      re.compile(r"(?i)\bonly from public sources\b.{0,300}\brobots\.txt\b", re.S)))
"""The two statements every public README carries at its top (the owner's rule of 2026-10-22): it is not an official
product, and it is built only from public sources with respect for robots.txt and similar restrictions."""


def public_statements_missing(readme: str, head: int = 3000) -> list[str]:
    """The names of the public statements missing from the first `head` characters of a README."""
    top = readme[:head]
    return [name for name, rx in PUBLIC_STATEMENTS if not rx.search(top)]


def copy_plain_tree(src: Path, dst: Path) -> None:
    """`src` into `dst` without the mode bits of its folders: the build folders under the shared side carry setgid,
    which the weekly unit (RestrictSUIDSGID) may not set, so shutil.copytree failed there with EPERM (DW,
    2026-11-02). A folder gets the default mode, a file its read and write bits."""
    for root, dirs, files in os.walk(src):
        here = dst / Path(root).relative_to(src)
        here.mkdir(parents=True, exist_ok=True)
        for f in files:
            shutil.copyfile(Path(root) / f, here / f)
            os.chmod(here / f, stat.S_IMODE((Path(root) / f).stat().st_mode) & 0o777)


def github_put(p: config.Paths, folder: Path, *, replace: bool = False, clone: Path | None = None,
               pinned: dict[str, str] | None = None) -> list[str]:
    """The files of a build into the root of the public repository, committed as the GitHub account, and a release
    of its date with the zip, the how-to PDF and the manifest. Refused when that date is tagged already unless `replace`, and when a person
    or a registered name is in any file that would go public."""
    day = folder.name[len(SLUG) + 1:]
    zpath = folder.parent / (folder.name + ".zip")
    if not (zpath.is_file() and all((folder / n).exists() for n in GITHUB_ASSETS + GITHUB_FILES)):
        raise DatasetError("the folder of %s is not a complete build; run awb dataset build" % day)
    missing = public_statements_missing((folder / "README.md").read_text(encoding="utf-8"))
    if missing:
        raise DatasetError("the README of %s lacks the statement %s; nothing was published" % (day, " and ".join(missing)))
    if not all((folder / n).is_file() for n in GITHUB_DEEP):
        raise DatasetError("the folder of %s has no %s; run awb dataset build --force" % (day, " or ".join(GITHUB_DEEP)))
    clone = clone or clone_dir(p)
    if not (clone / ".git").is_dir():
        clone.parent.mkdir(parents=True, exist_ok=True)
        _run(["gh", "repo", "clone", GITHUB_REPO, str(clone)])
        check_clone(clone)
    else:
        check_clone(clone)
        sync_clone(clone)
    _account_identity(clone)
    tagged = bool(_run(_git(clone, "tag", "--list", day), cwd=clone).stdout.strip())
    if tagged and not replace:
        raise DatasetError("the repository holds the dataset of %s already; give --replace" % day)
    sign = sign_settings()
    if sign and SUMS_FILE + ".sig" not in (folder / "PROMPT.md").read_text(encoding="utf-8"):
        raise DatasetError("the how-to of %s has no \"check a download\" block; run awb dataset build --force" % day)
    prev = previous_release(clone, day)            # read before the files of this build land in the clone
    stale = (clone / STALE_PRICES).exists() or bool(
        _run(_git(clone, "ls-files", "--", STALE_PRICES), cwd=clone).stdout.strip())
    if stale:
        _run(_git(clone, "rm", "-r", "-q", "-f", "--ignore-unmatch", "--", STALE_PRICES), cwd=clone)
        shutil.rmtree(clone / STALE_PRICES, ignore_errors=True)
    for name in GITHUB_FILES:
        dst = clone / name
        if dst.is_dir():
            shutil.rmtree(dst)
        elif dst.exists():
            dst.unlink()
        if (folder / name).is_dir():
            copy_plain_tree(folder / name, dst)
        else:
            shutil.copy2(folder / name, dst)
    for name in GITHUB_DEEP:
        dst = clone / name
        dst.parent.mkdir(parents=True, exist_ok=True)
        if dst.is_symlink() or dst.is_file():
            dst.unlink()                                       # never written through a link of the repository
        shutil.copy2(folder / name, dst)
    public = sorted(x for x in clone.rglob("*") if x.is_file() and ".git" not in x.relative_to(clone).parts)
    public += [folder / n for n in ("PROMPT.md", "MANIFEST.json")]    # inside the zip and the release
    problems = scan_people(public, person_values(), p.register)
    if problems:
        _run(_git(clone, "checkout", "--", "."), cwd=clone, check=False)
        _run(_git(clone, "clean", "-fdq"), cwd=clone, check=False)
        raise DatasetError("refused, nothing was published: " + "; ".join(problems))
    _run(_git(clone, "add", "-A", "--", *GITHUB_FILES, *GITHUB_DEEP), cwd=clone)
    if _run(_git(clone, "diff", "--cached", "--quiet"), cwd=clone, check=False).returncode:
        _run(_git(clone, "commit", "-q", "-m", "%s %s%s" % (
            NAME, day, "; removed prices/ (the dataset holds no price list)" if stale else "")), cwd=clone)
    signed: list[Path] = []
    check_clone(clone)                                             # again before the key and the push
    if sign:
        signed = _sign_sums(folder, zpath, sign, pinned)
        tag = ["-c", "gpg.format=ssh", "-c", "user.signingkey=" + sign["key"], "tag", "-s", "-m", "%s %s" % (NAME, day)]
        _run(_git(clone, *tag, *(["-f"] if replace else []), day), cwd=clone)
    else:
        _run(_git(clone, "tag", "-f", day) if replace else _git(clone, "tag", day), cwd=clone)
    _push_branch(clone)
    if tagged:
        _run(["gh", "release", "delete", day, "--repo", GITHUB_REPO, "--yes"], cwd=clone, check=False)
        _run(_git(clone, "push", "-q", "origin", ":refs/tags/" + day), cwd=clone, check=False)   # a tag moves by delete and push, never --force
    _run(_git(clone, "push", "-q", "origin", "refs/tags/" + day), cwd=clone)
    manifest = jsonlimit.loads((folder / "MANIFEST.json").read_text(encoding="utf-8"))
    if _sha(folder / "HOW-TO.pdf") != manifest["files"]["HOW-TO.pdf"]["sha256"]:
        raise DatasetError("HOW-TO.pdf differs from its sum in MANIFEST.json; run awb dataset build --force")
    mpath = folder.parent / (folder.name + ".mcpb")
    if not mpath.is_file():
        raise DatasetError("the folder of %s has no %s; run awb dataset build --force" % (day, mpath.name))
    stable = folder / kbreview.STABLE_MCPB
    if not stable.is_file() or _sha(stable) != _sha(mpath):
        raise DatasetError("the folder of %s has no %s equal to %s; run awb dataset build --force"
                           % (day, stable.name, mpath.name))
    sums = {zpath.name: _sha(zpath), "MANIFEST.json": _sha(folder / "MANIFEST.json")}
    new = ""
    if prev is not None:
        catalog = offered.load()
        new = whats_new(prev[1], read_facts(folder / "facts.jsonl"),
                        [s for s in catalog.services if not s.ends or s.ends > day], prev[0])
    _run(["gh", "release", "create", day, str(zpath), *(str(folder / n) for n in GITHUB_ASSETS), str(mpath), str(stable),
          *map(str, signed), "--repo",
          GITHUB_REPO, "--verify-tag", "--title", "%s %s" % (NAME, day), "--notes", release_notes(manifest, sums, new, sign)],
         cwd=clone)
    described = _run(["gh", "repo", "edit", GITHUB_REPO, "--description", REPO_DESCRIPTION], cwd=clone, check=False)
    return ["github.com/%s commit and tag %s" % (GITHUB_REPO, day),
            "description of github.com/%s %s" % (GITHUB_REPO, "set" if described.returncode == 0 else
                                                 "not set (gh repo edit failed); the release is out"),
            "%s, the same bytes as %s, for %s" % (stable.name, mpath.name, MCPB_LATEST_URL),
            "github.com/%s/releases/tag/%s with %s" % (GITHUB_REPO, day, ", ".join([zpath.name, *GITHUB_ASSETS, mpath.name, *(x.name for x in signed)]))]


def put_folder(p: config.Paths, folder: Path, *, github: bool = False, github_only: bool = False,
               replace: bool = False) -> list[str]:
    """`awb dataset put` of one built folder: its review mark first, then the bucket (unless `github_only`), then
    the public repository (with `github` or `github_only`), then RELEASED.jsonl. The keys and pages it wrote."""
    client = None if github_only else bucket.client()
    mark = require_review(folder)               # G6: nothing leaves that the owner has not read
    changes_check(folder)                       # the changelog is the one of the facts the owner read
    keys = [] if github_only else put(client, folder, replace=replace)
    if github or github_only:
        keys += github_put(p, folder, replace=replace, pinned=mark["assets"])
    record_release(folder)
    return keys


_WEEKLY_ERRORS = (DatasetError, kbreview.ReviewError, kb.KBError, price.PriceError, obs.OBSError, bucket.BucketError,
                  ValueError)


def tell_owner(subject: str, text: str) -> str:
    """One mail to the owner at once, through the notify of the key service: kinds, dates and fact ids, never a value.
    Returns the word of the mail; a mail that cannot go out never changes the result of the build."""
    from awb.ownerwait import MAIL_MAX
    from awb.tcp import keys

    try:
        return keys.send_mail("Workbench: " + subject, text[:MAIL_MAX] + "\n")
    except Exception as err:
        return "not sent (%s)" % type(err).__name__


def _built(p: config.Paths, **kw) -> Built:
    """`build` with its two alarms (F3): a public leak and a public fact that is withheld now are mailed at once."""
    try:
        built = build(p, **kw)
    except PublicLeak as err:
        print("awb dataset build: owner mail %s" % tell_owner("PUBLIC LEAK in TCP Facts", str(err)), file=sys.stderr)
        raise
    if built.taken_back:
        built.lines.append("owner mail %s" % tell_owner(
            "TCP Facts, public before and withheld now",
            "The build of %s keeps back facts that the last release holds: %s. Each one may be a leak: look at the "
            "entry (awb kb show ID), amend or retire it. When it names somebody: %s."
            % (built.day, ", ".join(built.taken_back), LEAK_STEPS)))
    return built


def weekly(p: config.Paths, *, today: datetime.date | None = None, state: Path | None = None) -> int:
    """The weekly publish of the owner's timer (task KS, Monday 06:00 UTC after the Saturday recheck): awb dataset
    build of today (again over a folder of today), awb kb review of that folder (the owner's mark; refused for the
    work user as before) and awb dataset put --github. A step that fails stops the run: nothing after it runs, a
    failed build leaves no folder and the put keeps its own checks (the review mark, the two README statements, no
    price data, the person scan). The result goes into the state file that `awb owner status` reads: a failure is
    the item "dataset: weekly publish failed: <reason>", a success the note "dataset tcp-facts-<date>: N added, M
    amended, K retired" of the next 08:00 mail. Exit 0 published, 1 failed, 2 refused for the work user."""
    from awb import ownerwait

    if config.is_work_user():
        print("awb dataset: the weekly publish is the owner's; the work user may not review or publish",
              file=sys.stderr)
        return 2
    for line in flavorcapture.weekly_lines(p, today or datetime.date.today()):
        print("awb dataset flavors: " + line)
    step = "build"
    try:
        built = _built(p, today=today, force=True)
        for line in built.lines:
            print("awb dataset build: " + line)
        day = built.day
        step = "review"
        print("awb kb review: " + review(p, day=day)[0])
        mark = require_review(built.folder)
        step = "put"
        # a later run of the same day replaces that day's copy (the README says so): a run that put the bucket copy
        # and failed at GitHub refused its own rerun with "holds the dataset already" (DW2, 2026-11-02)
        for key in put_folder(p, built.folder, github=True, replace=True):
            print("awb dataset put: " + key)
    except _WEEKLY_ERRORS as err:
        reason = "%s: %s" % (step, err)
    except OSError as err:
        reason = "%s: %s (operating system error)" % (step, type(err).__name__)
    except Exception as err:        # hollow-class 2026-12-02: any other crash wrote no state, so nobody saw it
        reason = "%s: %s (internal error)" % (step, type(err).__name__)
    else:
        result = {"state": "published", "dataset": built.folder.name, "added": mark.get("added", 0),
                  "amended": mark.get("amended", 0), "retired": mark.get("retired", 0)}
        print("awb dataset weekly: " + ownerwait.dataset_line(result))
        if ownerwait.write_dataset_state(result, state) is None \
                and (state or ownerwait.dataset_state_path()).parent.is_dir():     # a hand run has no folder
            print("awb dataset weekly: published, but the state file could not be written: owner status does not "
                  "show this run", file=sys.stderr)
            return 1
        return 0
    print("awb dataset weekly: failed, %s" % reason, file=sys.stderr)
    if ownerwait.write_dataset_state({"state": "failed", "reason": reason}, state) is None:
        print("awb dataset weekly: the state file could not be written: owner status does not show this failure",
              file=sys.stderr)
    return 1


# --------------------------------------------------------------------------- the command


def main(argv: list[str] | None = None) -> int:
    from awb.cli import SafeParser

    argv = list(sys.argv[1:] if argv is None else argv)
    ap = SafeParser(prog="awb dataset", description="The dataset TCP Facts: build it, put it into the bucket.")
    sub = ap.add_subparsers(dest="command")
    b = sub.add_parser("build", help="the folder tcp-facts-<date>/ and its zip")
    b.add_argument("--out", type=Path, default=None, help="where the folder goes (default: <shared>/datasets)")
    b.add_argument("--date", default=None, help="the date of the dataset (default: today)")
    b.add_argument("--force", action="store_true", help="build again over the folder of that date")
    b.add_argument("--no-live", action="store_true", help="skip the live price check (offline)")
    b.add_argument("--price-sample", type=int, default=3, help="rows per region checked against the live API")
    u = sub.add_parser("put", help="the zip, the how-to PDF and the manifest into the owner's bucket")
    u.add_argument("--out", type=Path, default=None, help="where the folders are (default: <shared>/datasets)")
    u.add_argument("--date", default=None, help="the dataset of that date (default: the newest)")
    u.add_argument("--replace", action="store_true")
    u.add_argument("--github", action="store_true", help="also commit, tag and release it in github.com/%s" % GITHUB_REPO)
    u.add_argument("--github-only", action="store_true",
                   help="only commit, tag and release it in github.com/%s, without the bucket" % GITHUB_REPO)
    sub.add_parser("weekly", help="build, review and put --github in one run, the owner's weekly timer (task KS)")
    f = sub.add_parser("flavors", help="capture the ECS and RDS flavor lists with their zone states, read-only")
    f.add_argument("--tenant", default=None, help="the tenant alias (default: recheck_tenant of the host file)")
    f.add_argument("--region", action="append", choices=list(REGIONS), default=None,
                   help="a region to capture (default: both); repeat for more")
    f.add_argument("--date", default=None, help="the day the capture is filed under (default: today)")
    try:
        args = ap.parse_args(argv)
    except SystemExit as exc:
        return exc.code if isinstance(exc.code, int) else 2
    if not args.command:
        ap.print_usage(sys.stderr)
        return 2
    p = config.paths()
    if args.command == "weekly":
        return weekly(p)
    if args.command == "flavors":
        return flavorcapture.command(p, args.tenant, tuple(args.region or REGIONS), args.date)
    try:
        if args.date is not None and not re.fullmatch(r"\d{4}-\d{2}-\d{2}", args.date):
            raise DatasetError("the date reads YYYY-MM-DD")
        if args.command == "build":
            today = datetime.date.fromisoformat(args.date) if args.date else None
            built = _built(p, out=args.out, today=today, force=args.force, live=not args.no_live,
                          sample=max(1, args.price_sample))
            for line in built.lines:
                print("awb dataset build: " + line)
            return 0
        if args.github and args.github_only:
            raise DatasetError("give --github (bucket and GitHub) or --github-only, not both")
        folder = latest(p, args.out, args.date)
        if folder is None:
            raise DatasetError("no built dataset%s; run awb dataset build" % (" of that date" if args.date else ""))
        keys = put_folder(p, folder, github=args.github, github_only=args.github_only, replace=args.replace)
        for key in keys:
            print("awb dataset put: " + key)
        return 0
    except (DatasetError, kbreview.ReviewError, kb.KBError, price.PriceError, obs.OBSError, bucket.BucketError,
            ValueError) as err:
        print("awb dataset: %s" % err, file=sys.stderr)
        return 1
    except OSError as err:
        print("awb dataset: %s" % oserr.line(err), file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
