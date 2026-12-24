#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 TCP Facts, github.com/shimoza/tcp-facts
#
# Licensed under the Apache License, Version 2.0 (the "License"); you may not use this file except in compliance
# with the License. You may obtain a copy of the License in LICENSE-CODE beside this file or at
#
#     http://www.apache.org/licenses/LICENSE-2.0
#
# Unless required by applicable law or agreed to in writing, software distributed under the License is distributed
# on an "AS IS" BASIS, WITHOUT WARRANTIES OR CONDITIONS OF ANY KIND, either express or implied. See the License for
# the specific language governing permissions and limitations under the License.
#
# The facts this server reads (facts.jsonl, services.md) are licensed under CC BY 4.0, see LICENSE.
"""TCP Facts MCP server: the dataset TCP Facts as eleven read-only tools, four prompts and the files of the dataset as
resources for any MCP client.

The file lies in the dataset folder (next to facts.jsonl and services.md) and runs locally:

    python3 tcp_facts_mcp.py [--data DIR] [--live] [--check-update] [--price-api URL] [--update-api URL]

--data          the dataset folder (default: the folder this file lies in)
--live          tcp_price_find asks the public price API (no credentials); without it prices are not served
--check-update  once per start, at the first answer, ask GitHub for the date of the newest release and say so when
                this dataset is older; it never downloads anything
--price-api     another address of the price API (a mirror or a test)
--update-api    another address of the release question (a mirror or a test)

Without --live and --check-update the server opens no network connection at all. The environment variables
TCP_FACTS_LIVE and TCP_FACTS_CHECK_UPDATE (true, 1, yes or on) switch the two on as the flags do: the settings of
the one-click bundle for Claude Desktop use them. Both calls go through a proxy named in the usual environment
variables (HTTPS_PROXY, HTTP_PROXY, NO_PROXY).

Tools: tcp_facts_search (the checked facts), tcp_fact_get (one fact by its id, with everything the dataset holds on
it), tcp_service_check (offered or not, by the service description, with the facts behind the service),
tcp_facts_changes (the facts added, amended and retired since a date, from CHANGES.jsonl), tcp_flavor_find (the
ECS or RDS flavors that pass filters on vCPU, RAM, family, engine, GPU, region and the state in a zone, from
flavors.jsonl), tcp_flavor_compare (two flavors of one service side by side), tcp_availability (is a service offered in a region, from availability.jsonl),
tcp_service_map (the TCP service for a service of AWS or Azure with a fit grade and the gap, from mapping.jsonl),
tcp_conflicts (the open conflicts: two facts that say different things, the newest link first), tcp_price_find (live prices from the public price API, only with --live; the dataset holds no price list) and
tcp_calculate (exact arithmetic with hours).

Tables (server 1.5): flavors.jsonl, availability.jsonl and mapping.jsonl hold rows the build wrote only with a
source or a fact behind them. The four table tools answer from these rows alone: a flavor, a region or a service
without a row is "unknown", never a guess. A flavor row from the price list shows that the flavor is priced, not
that it can be ordered; a zone state (normal, sellout: sold out, abandon: not offered) comes only from a captured
flavor list of the ECS or RDS API and carries the day of that capture. A mapping row is a judgement with a fit (same, close, partly, none), a gap and the facts
that back it. Every row comes with the citation lines of its facts. A dataset built before the tables answers that
it holds none.

Conflicts (server 1.6): two facts that say different things carry a link in facts.jsonl ("conflicts" with the other
id, the kind and the date it was set; "conflicts_with" with the ids). The kinds: docs-vs-live (the documentation
against a live test), price-vs-sd (a price page against the service description), old-vs-new (an older fact
against a newer test). A search shows the two together, the live fact first (then the higher level, then the newer
check); tcp_fact_get shows the other fact with its citation; tcp_conflicts lists every open conflict, the newest
link first. A link is open while both facts are in the dataset; neither fact is right by the link alone.

Prompts (a client shows them as commands): check_requirements, is_offered, size_and_price and what_changed. Each is
a text that tells the assistant which tools to call and how to answer; the server runs no model.

Resources (a user attaches them as a whole): services.md, every topics/<topic>.md, STATS.json, CHANGES.jsonl and
the three tables, under tcp-facts://dataset/<file>. Only these files are served, as they lie in the dataset folder.

Other names: aliases.json of the dataset holds names of AWS and Azure services and German terms, each with the TCP
service of the same purpose (S3 and Objektspeicher point to OBS). A search that names one also looks for that
service and says so, and tcp_service_check answers with that service. An alias is a pointer for the search: it
does not say that the two services behave the same.

Every
answer carries the dataset date, its age in days, the best-before date and the rule for the assistant; from 21 days
on it carries a warning. Every fact comes with a ready citation line, such as (KB-232P, V4 kept live, checked
2026-07-19, TCP Facts 2026-12-02). Every answer that cites a fact carries the link to report a wrong one.
Every fact of a search carries its validation level (V4 kept live, V3 live, V2 contract, V1 docs, V0 recheck due, as
the build wrote it into facts.jsonl) and a search can ask for a minimum level (min_level); a fact of an older dataset
without a level is left out of such a search.

The server speaks JSON-RPC 2.0 over stdio as the Model Context Protocol says: one message per line. It serves the
revision 2026-07-28 (server/discover, the version in the _meta of each request) and the revisions of the initialize
handshake (2025-11-25 to 2024-11-05). It reads no
file outside the dataset folder and writes no file anywhere. Standard library only, Python 3.10 or newer.

Claude Desktop, in claude_desktop_config.json:

    {"mcpServers": {"tcp-facts": {"command": "python3", "args": ["/path/to/tcp-facts/tcp_facts_mcp.py"]}}}

Claude Code:

    claude mcp add tcp-facts -- python3 /path/to/tcp-facts/tcp_facts_mcp.py

VS Code, in .vscode/mcp.json:

    {"servers": {"tcp-facts": {"type": "stdio", "command": "python3", "args": ["/path/to/tcp-facts/tcp_facts_mcp.py"]}}}
"""
from __future__ import annotations

import sys

sys.dont_write_bytecode = True      # the server writes no file, not even a cache of its own code

import argparse
import ast
import datetime
import json
import math
import os
import re
import unicodedata
from decimal import ROUND_CEILING, ROUND_FLOOR, ROUND_HALF_UP, Decimal, DecimalException, localcontext
from pathlib import Path

SERVER = "tcp-facts"
VERSION = "1.6"                     # 1.6: conflicting facts linked (tcp_conflicts); 1.5: the tables and four tools
MODERN = "2026-07-28"               # no initialize: every request carries its version in _meta, server/discover
LEGACY = ("2025-11-25", "2025-06-18", "2025-03-26", "2024-11-05")     # the initialize handshake
PROTOCOLS = (MODERN,) + LEGACY
META = "io.modelcontextprotocol/"
RULE = "Answer from these facts, cite the id, say when no fact covers it."
GRADES = ("live", "contract", "docs")
LEVELS = {"V4": "kept live", "V3": "live", "V2": "contract", "V1": "docs", "V0": "recheck due"}
"""The validation levels of the dataset, highest first (README, "Validation levels")."""
REGIONS = ("eu-de", "eu-nl")
MAX_HITS = 20
MAX_FILE = 64 * 1024 * 1024
PRICE_API = "https://calculator.otc-service.com/en/open-telekom-price-api/"
PRICE_TIMEOUT = 30.0
REPO = "https://github.com/shimoza/tcp-facts"
NEWEST = REPO + "/releases/latest"
REPORT = REPO + "/issues/new?template=wrong-fact.yml"      # the issue form "Report a wrong fact" of the repository
RELEASES_API = "https://api.github.com/repos/shimoza/tcp-facts/releases/latest"
UPDATE_TIMEOUT = 5.0
MAX_UPDATE_ANSWER = 1024 * 1024        # --check-update reads no more of the answer than this
STALE_DAYS = 21                        # from this age on every answer carries a warning
ENV_LIVE, ENV_CHECK_UPDATE = "TCP_FACTS_LIVE", "TCP_FACTS_CHECK_UPDATE"
_DAY_RE = re.compile(r"\d{4}-\d{2}-\d{2}")
MAX_PRICE_ANSWER = 32 * 1024 * 1024    # --live reads no more of the price API than this
MAX_LINE = 8 * 1024 * 1024             # a longer line from the client is a parse error
MAX_NESTING = 5000                     # a message nested deeper is a parse error, on every Python version
_JSON_STRING = re.compile(r'"(?:[^"\\]+|\\.)*"', re.S)
_NOT_BRACKET = re.compile(r"[^\[\]{}]+")
_BRACKET_STEP = {"[": 1, "{": 1, "]": -1, "}": -1}


def _too_deep(text: str) -> bool:
    """True when a message nests arrays and objects deeper than MAX_NESTING (strings left out). Up to Python 3.13 the
    json decoder refused such a message with RecursionError itself; from 3.14 on it parses about 100000 levels and
    the code that walks the message would fail outside the parse error instead."""
    if text.count("[") + text.count("{") <= MAX_NESTING:
        return False
    steps = map(_BRACKET_STEP.__getitem__, _NOT_BRACKET.sub("", _JSON_STRING.sub("", text)))
    depth = 0
    for step in steps:
        depth += step
        if depth > MAX_NESTING:
            return True
    return False
ALIASES_FILE = "aliases.json"          # other names (AWS, Azure, German) of TCP services, written by the build
CHANGES_FILE = "CHANGES.jsonl"         # the facts added, amended and retired, release by release
STATS_FILE = "STATS.json"
FLAVORS_FILE = "flavors.jsonl"         # the tables of the build (server 1.5): one row per line, a first line of metadata
AVAILABILITY_FILE = "availability.jsonl"
MAPPING_FILE = "mapping.jsonl"
MAX_TABLE_ROWS = 20                    # a table tool returns no more rows than this
MAX_CHANGES = 50                       # tcp_facts_changes returns no more rows than this, the newest first
MAX_SERVICE_FACTS = 10                 # tcp_service_check returns no more facts behind a service than this
URI = "tcp-facts://dataset/"           # the resources: the files of the dataset folder under this address
_TOPIC_RE = re.compile(r"[a-z0-9][a-z0-9._-]{0,80}\.md")

PARSE_ERROR, INVALID_REQUEST, METHOD_NOT_FOUND, INVALID_PARAMS, INTERNAL_ERROR = -32700, -32600, -32601, -32602, -32603
UNSUPPORTED_VERSION = -32022        # the code of the specification for a protocol version the server does not speak
REFUSED = -32050                    # a file outside the dataset folder; 2026-07-28 keeps -32000 to -32019 from new use
RESOURCE_NOT_FOUND = -32002         # the code of the specification for a resource the server does not have


class RpcError(Exception):
    def __init__(self, code: int, message: str, data=None):
        super().__init__(message)
        self.code = code
        self.message = message
        self.data = data


class ArgError(RpcError):
    """An argument that does not fit the schema: a tool result with isError from 2025-11-25, else a JSON-RPC error."""

    def __init__(self, message: str):
        super().__init__(INVALID_PARAMS, message)


class ToolError(Exception):
    """A tool ran and could not answer (an expression that does not compute): an answer with isError."""


# --------------------------------------------------------------------------- the dataset folder


class Dataset:
    def __init__(self, root: Path, live: bool = False, price_api: str = PRICE_API, check_update: bool = False,
                 update_api: str = RELEASES_API):
        self.root = Path(root).resolve()
        self.live = live
        self.price_api = price_api
        self.check_update = check_update
        self.update_api = update_api
        self._update: dict | None = None
        self._facts: list[dict] | None = None
        self._meta: dict | None = None
        self._head: dict = {}
        self._aliases: dict[str, list[dict]] | None = None
        self._changes: tuple[dict, list[dict]] | None = None
        self._tables: dict[str, list[dict] | None] = {}
        self._by_id: dict[str, dict] | None = None

    def path(self, rel: str) -> Path:
        """The file `rel` inside the dataset folder. Anything that resolves outside it is refused."""
        if not rel or Path(rel).is_absolute() or "\x00" in rel:
            raise RpcError(REFUSED, "refused: a file outside the dataset folder")
        p = (self.root / rel).resolve()
        if p != self.root and self.root not in p.parents:
            raise RpcError(REFUSED, "refused: a file outside the dataset folder")
        return p

    def read(self, rel: str) -> str | None:
        p = self.path(rel)
        if not p.is_file():
            return None
        if p.stat().st_size > MAX_FILE:
            raise ToolError("%s is larger than the server reads" % rel)
        return p.read_text(encoding="utf-8")

    def facts(self) -> list[dict]:
        if self._facts is None:
            text = self.read("facts.jsonl") or ""
            rows = [json.loads(line) for line in text.splitlines() if line.strip()]
            self._facts = [r for r in rows if isinstance(r, dict) and "id" in r and "statement" in r]
            self._head = rows[0] if rows and isinstance(rows[0], dict) and "dataset" in rows[0] else {}
        return self._facts

    def meta(self) -> dict:
        """The dates of MANIFEST.json, else of the first line of facts.jsonl."""
        if self._meta is None:
            text = self.read("MANIFEST.json")
            m = json.loads(text) if text else {}
            self.facts()
            self._meta = {"date": m.get("date") or self._head.get("date", ""),
                          "best_before": m.get("best_before") or self._head.get("best_before", "")}
        return self._meta

    def aliases(self) -> dict[str, list[dict]]:
        """The other names of aliases.json by their key: {key: [{"alias", "origin", "service", "lookup", "search"}]}
        (service as an answer names it, lookup as services.md knows it, search the word a search adds). A name
        of AWS or Azure is found with and without the name of its provider in front. Empty for a dataset without
        the file."""
        if self._aliases is None:
            index: dict[str, list[dict]] = {}
            try:
                rows = json.loads(self.read(ALIASES_FILE) or "{}").get("aliases", [])
            except (ValueError, AttributeError):
                rows = []
            for row in rows if isinstance(rows, list) else []:
                if not isinstance(row, dict) or not all(isinstance(row.get(f), str) and row.get(f)
                                                        for f in ("alias", "origin", "service")):
                    continue
                k = alias_key(row["alias"])
                for lead in ("",) + PROVIDERS.get(row["origin"], ()):
                    if k and not (lead and k.startswith(lead)):
                        index.setdefault(lead + k, []).append(row)
            self._aliases = index
        return self._aliases

    def changes(self) -> tuple[dict, list[dict]]:
        """(head, rows) of CHANGES.jsonl; ({}, []) for a dataset without the file."""
        if self._changes is None:
            head, rows = {}, []
            for line in (self.read(CHANGES_FILE) or "").splitlines():
                if not line.strip():
                    continue
                row = json.loads(line)
                if isinstance(row, dict) and row.get("change") in CHANGE_KINDS and "id" in row:
                    rows.append(row)
                elif isinstance(row, dict) and "dataset" in row:
                    head = row
            self._changes = (head, rows)
        return self._changes

    def table(self, name: str) -> list[dict] | None:
        """The rows of a table file (every line that carries a row key); None for a dataset without the file."""
        if name not in self._tables:
            text = self.read(name)
            rows = None
            if text is not None:
                rows = [json.loads(line) for line in text.splitlines() if line.strip()]
                rows = [r for r in rows if isinstance(r, dict) and isinstance(r.get("row"), str)]
            self._tables[name] = rows
        return self._tables[name]

    def fact(self, fact_id) -> dict | None:
        if self._by_id is None:
            self._by_id = {str(f["id"]): f for f in self.facts()}
        return self._by_id.get(str(fact_id))

    def update(self) -> dict:
        """With --check-update: whether a newer release exists, asked once per start at the first answer and kept,
        also when the question got no answer. Without it nothing is asked and nothing is said."""
        if not self.check_update:
            return {}
        if self._update is None:
            self._update = {"update": _newer_release(self.update_api, self.meta().get("date", ""))}
        return self._update

    def frame(self, payload: dict) -> dict:
        """The answer of a tool with the dates of the dataset, its age and the rule in front."""
        m = self.meta()
        out = {"dataset": "TCP Facts", "date": m.get("date", ""), "best_before": m.get("best_before", ""),
               "rule": RULE}
        today = datetime.date.today()
        age = max(0, today.toordinal() - _ordinal(m.get("date"))) if _ordinal(m.get("date")) else None
        if age is not None:
            out["age_days"] = age
            out["age"] = "the dataset is %d day%s old" % (age, "" if age == 1 else "s")
        if m.get("best_before") and today.isoformat() > m["best_before"]:
            out["warning"] = ("today is after the best-before date %s: tell the user to download a fresh copy of the "
                              "dataset first, at %s" % (m["best_before"], NEWEST))
        elif age is not None and age >= STALE_DAYS:
            out["warning"] = ("the dataset is %d days old and a new one comes about every week: tell the user that a "
                              "fresher copy is at %s" % (age, NEWEST))
        out.update(self.update())
        out.update(payload)
        return out


def _newer_release(api: str, have: str) -> str:
    """One GET of the newest release of the public repository, only with --check-update. It reads the tag (a date)
    and nothing else. It never downloads the release."""
    import urllib.error
    import urllib.request

    req = urllib.request.Request(api, headers={"Accept": "application/vnd.github+json",
                                               "User-Agent": "%s-mcp/%s" % (SERVER, VERSION)})
    try:
        with urllib.request.urlopen(req, timeout=UPDATE_TIMEOUT) as r:
            data = r.read(MAX_UPDATE_ANSWER + 1)
        tag = json.loads(data.decode("utf-8")).get("tag_name") if len(data) <= MAX_UPDATE_ANSWER else None
    except (urllib.error.URLError, OSError, ValueError, AttributeError):
        tag = None
    if not isinstance(tag, str) or not _DAY_RE.fullmatch(tag):
        return "the update check got no usable answer; it is asked again at the next start"
    if tag > have:
        return ("a newer dataset of %s exists, this one is of %s: tell the user to get it at %s (the server never "
                "downloads by itself)" % (tag, have, NEWEST))
    return "no newer release: this dataset of %s is the newest" % have


# --------------------------------------------------------------------------- the search (as the knowledge base ranks)

_WORD_RE = re.compile(r"[a-z0-9]+(?:[.\-_/][a-z0-9]+)*")
_STOP = frozenset("""
    the a an of to in on for is are be been was were and or with by at as it its this that these those from per
    can via into than then there their has have had which when where also only all any each
""".split())
_QUERY_STOP = frozenset("how what why who whom whose i me my we our us you your please do tcp".split())
_PLATFORM_RE = re.compile(r"(?i)\bt[\s-]*cloud[\s-]*public\b|\bopen\s+telekom\s+cloud\b")
IDF_POWER = 1.5
ALIAS_BOOST = 1.05                     # the service an alias stands for against the heaviest word typed


def _stem(w: str) -> str | None:
    if not w.isalpha() or len(w) < 5:
        return None
    for suffix in ("ing", "ed"):
        if w.endswith(suffix) and len(w) - len(suffix) >= 3:
            s = w[:-len(suffix)]
            if len(s) > 3 and s[-1] == s[-2] and s[-1] not in "aeiou":
                s = s[:-1]
            return s
    if w.endswith("e"):
        return w[:-1]
    return None


def _forms(text: str):
    for tok in _WORD_RE.findall(unicodedata.normalize("NFKC", text).lower()):
        parts = [tok]
        if re.search(r"[.\-_/]", tok):
            parts += re.split(r"[.\-_/]", tok)
        for w in parts:
            if len(w) > 3 and w.isalpha() and w.endswith("s") and not w.endswith("ss"):
                w = w[:-1]
            if len(w) < 2 or w in _STOP:
                continue
            forms = {w}
            root = _stem(w)
            if root and len(root) >= 3 and root not in _STOP:
                forms.add(root)
            yield forms


def words(text: str) -> set[str]:
    out: set[str] = set()
    for forms in _forms(text):
        out |= forms
    return out


def concepts(text: str) -> list[frozenset[str]]:
    """The words of `text` as units: a word with its stem, units that share a form merged."""
    units: list[set[str]] = []
    for forms in _forms(text):
        for u in [u for u in units if u & forms]:
            forms |= u
            units.remove(u)
        units.append(forms)
    return [frozenset(u) for u in units]


def rank(query: str, facts: list[dict], also: tuple[str, ...] = ()) -> list[tuple[float, dict]]:
    """Facts ranked by the share of the query they carry, each query word weighted by how rare it is, then by the
    overlap of both word sets, then the newer check. Facts without a shared word are left out. `also` are the short
    names of the TCP services an alias in the query stands for: each counts as one more word of the query that
    weighs a little more than the heaviest word typed, so the service the alias means comes first (the query S3
    finds the OBS facts before the facts of the ECS flavor family s3)."""
    text = _PLATFORM_RE.sub(" ", query)
    units = [u for u in concepts(text) if not u <= _QUERY_STOP] or concepts(text)
    extra = []
    for name in also:
        u = frozenset(words(name))
        if u and u not in extra and not any(u <= x for x in units):
            extra.append(u)
    if not units and not extra:
        return []
    typed = len(units)
    units = units + extra
    q = set().union(*units)
    sets = [(f, words(f["statement"]) | words(" ".join(f.get("tags") or []))) for f in facts]
    n = len(sets) or 1
    weight = [(math.log(n / (1 + sum(1 for _, fw in sets if u & fw))) + 1.0) ** IDF_POWER for u in units]
    top = max(weight[:typed], default=0.0)
    weight = weight[:typed] + [max(w, top) * ALIAS_BOOST for w in weight[typed:]]
    total = sum(weight) or 1.0
    ranked = []
    for f, fw in sets:
        got = sum(w for u, w in zip(units, weight) if u & fw)
        if got:
            share = len(q & fw) / len(q | fw)
            ranked.append((got / total, share, _ordinal(f.get("checked")), str(f["id"]), f))
    ranked.sort(key=lambda t: (-t[0], -t[1], -t[2], t[3]))
    return [(min(t[0], 1.0), t[4]) for t in ranked]


def _ordinal(day) -> int:
    try:
        return datetime.date.fromisoformat(str(day)).toordinal()
    except ValueError:
        return 0


def level_rank(level) -> int:
    """0 for V0 up to 4 for V4; -1 for a fact without a level."""
    return int(level[1]) if isinstance(level, str) and level in LEVELS else -1


def citation(f: dict, dataset_day: str) -> str:
    """The line an answer puts after a fact: "(KB-232P, V4 kept live, checked 2026-07-19, TCP Facts 2026-12-02)". The
    level carries the grade in its name; a V0 fact and a fact without a level name the grade."""
    lv = f.get("level", "")
    said = "%s %s" % (lv, LEVELS[lv]) + (", " + str(f.get("grade", "")) if lv == "V0" else "") if lv in LEVELS \
        else str(f.get("grade", ""))
    return "(%s, %s, checked %s, TCP Facts %s)" % (f["id"], said, f.get("checked", ""), dataset_day)


CITE = ("put the citation of a fact after it as it stands and name its source when the reader asks where it "
        "comes from")
REPORT_NOTE = "a fact that looks wrong can be reported with its id at %s" % REPORT


def _hit(ds: Dataset, f: dict, today: str) -> dict:
    out = {"id": f["id"], "statement": f["statement"], "level": f.get("level", ""),
           "level_name": LEVELS.get(f.get("level", ""), ""), "grade": f.get("grade", ""),
           "checked": f.get("checked", ""), "source": f.get("source", ""), "expires": f.get("expires", ""),
           "expired": bool(f.get("expires") and f["expires"] < today),
           "citation": citation(f, ds.meta().get("date", ""))}
    linked = links(ds, f)
    if linked:
        out["conflicts_with"] = [g["id"] for g, _, _ in linked]
        out["conflict"] = "; ".join("conflicts with %s (%s, since %s)" % (g["id"], CONFLICT_KINDS.get(kind, kind),
                                                                         since) for g, kind, since in linked)
    return out


# --------------------------------------------------------------------------- conflicting facts (server 1.6)

CONFLICT_KINDS = {"docs-vs-live": "the documentation against a live test",
                  "price-vs-sd": "a price page against the service description",
                  "old-vs-new": "an older fact against a newer test"}
MAX_CONFLICTS = 50                     # tcp_conflicts returns no more pairs than this, the newest link first
CONFLICT_NOTE = ("two linked facts say different things and it is not settled which one holds: name both with "
                 "their citation lines, say which one was tested live and which one was checked later, never pick "
                 "one in silence")


def links(ds: Dataset, f: dict) -> list[tuple[dict, str, str]]:
    """The facts of this dataset that `f` conflicts with, as (fact, kind, since), by id. A link to a fact the
    dataset does not hold is no link; an id of conflicts_with without its row in conflicts has no kind."""
    rows = [c for c in f.get("conflicts") or [] if isinstance(c, dict)] if isinstance(f.get("conflicts"), list) \
        else []
    ids = f.get("conflicts_with") if isinstance(f.get("conflicts_with"), list) else []
    rows += [{"id": i} for i in ids if i not in [c.get("id") for c in rows]]
    out = []
    for c in rows:
        g = ds.fact(c.get("id"))
        if g is not None and g is not f and g not in [x for x, _, _ in out]:
            out.append((g, str(c.get("kind") or "unknown kind"), str(c.get("since") or "")))
    return sorted(out, key=lambda x: str(x[0]["id"]))


def live_first(f: dict) -> tuple:
    """The order of two conflicting facts: the live one first, then the higher level, then the newer check."""
    return (f.get("grade") != "live", -level_rank(f.get("level")), -_ordinal(f.get("checked")), str(f["id"]))


def _about(f: dict, terms: list[str]) -> bool:
    tags = {str(t).lower() for t in f.get("tags") or []}
    return any(t.lower() in tags or t.lower().replace(" ", "-") in tags
               or re.search(r"(?i)(?<![A-Za-z0-9])%s(?![A-Za-z0-9])" % re.escape(t), f["statement"]) for t in terms)


def conflicts(ds: Dataset, service: str | None = None) -> dict:
    """The open conflicts of the dataset: every pair of linked facts that are both in it, the newest link first, each
    with its kind and both facts, the live one first. `service` keeps the pairs of which one fact carries it as a
    tag or names it (an AWS, Azure or German name also as its TCP service)."""
    pairs: dict[tuple[str, str], tuple[str, str]] = {}
    for f in ds.facts():
        for g, kind, since in links(ds, f):
            pairs.setdefault(tuple(sorted((str(f["id"]), str(g["id"])))), (kind, since))
    out: dict = {}
    terms: list[str] = []
    if service is not None:
        out["service"] = service
        terms = [service.strip()] + [str(r[k]) for r in aliases_in(ds, service) for k in ("service", "search")
                                     if isinstance(r.get(k), str) and r[k]]
        terms = [t for t in dict.fromkeys(terms) if t]
    today = datetime.date.today().isoformat()
    rows = []
    for (a, b), (kind, since) in sorted(pairs.items()):
        both = sorted([ds.fact(a), ds.fact(b)], key=live_first)
        if terms and not any(_about(f, terms) for f in both):
            continue
        rows.append({"kind": kind, "kind_name": CONFLICT_KINDS.get(kind, ""), "since": since,
                     "facts": [_hit(ds, f, today) for f in both]})
    rows.sort(key=lambda r: r["since"], reverse=True)
    out.update(count=len(rows), conflicts=rows[:MAX_CONFLICTS])
    if rows:
        out["note"] = CONFLICT_NOTE + ("; %d more are not shown: narrow with service" % (len(rows) - MAX_CONFLICTS)
                                       if len(rows) > MAX_CONFLICTS else "")
        out["cite"] = CITE
        out["report_wrong_fact"] = REPORT_NOTE
    else:
        out["note"] = ("no open conflict%s in this dataset: no two facts of it are linked as saying different things "
                       "(a dataset built before server 1.6 carries no links)" % (" about %s" % service if service
                                                                                  else ""))
    return out


def fact_get(ds: Dataset, fact_id: str) -> dict:
    """One fact by its id with every field facts.jsonl holds on it, its citation line and the report link."""
    wanted = fact_id.strip().strip("()").upper()
    f = next((f for f in ds.facts() if str(f["id"]).upper() == wanted), None)
    if f is None:
        return {"id": fact_id, "found": False,
                "note": "no fact with this id in the dataset of %s: it may be retired, of another release or "
                        "mistyped. Do not state it; search again with tcp_facts_search" % ds.meta().get("date", "")}
    import urllib.parse
    today = datetime.date.today().isoformat()
    out = {"found": True, **f, **_hit(ds, f, today)}
    linked = links(ds, f)
    if linked:                                       # the other fact of each link, as a search would show it
        out["conflicts"] = [dict(_hit(ds, g, today), kind=kind, kind_name=CONFLICT_KINDS.get(kind, ""), since=since)
                            for g, kind, since in linked]
        out["conflict_note"] = CONFLICT_NOTE
    else:
        out.pop("conflicts", None)                   # a link to a fact this dataset does not hold is no link
        out.pop("conflicts_with", None)
    out["cite"] = CITE
    out["report_wrong_fact"] = REPORT + "&" + urllib.parse.urlencode(
        {"title": "Wrong fact %s" % f["id"], "fact_id": f["id"]})
    return out


# --------------------------------------------------------------------------- other names of a service

PROVIDERS = {"AWS": ("aws", "amazon"), "Azure": ("azure", "microsoft")}     # origin: the words a user may put in front
ORIGINS = {"AWS": "a name of AWS", "Azure": "a name of Azure", "German": "a German term", "common": "a common term"}
_FOLD = str.maketrans({"\u00e4": "ae", "\u00f6": "oe", "\u00fc": "ue", "\u00df": "ss"})
_ALIAS_TOKEN_RE = re.compile(r"[^\s,;:()?!\"]+")
MAX_ALIAS_WORDS = 5
ALIAS_NOTE = ("an alias is a pointer for the search, not a statement that the two services behave the same: answer "
              "from the facts of the TCP service")


def alias_key(text: str) -> str:
    """The key of an alias or of words a user typed: as `key`, with the German umlauts written out."""
    return key(unicodedata.normalize("NFKC", text).lower().translate(_FOLD))


def aliases_in(ds: Dataset, text: str) -> list[dict]:
    """The aliases named in `text`, the longest first: every run of one to five words is looked up by its key."""
    index = ds.aliases()
    if not index:
        return []
    tokens = _ALIAS_TOKEN_RE.findall(text)
    found: list[dict] = []
    for n in range(min(MAX_ALIAS_WORDS, len(tokens)), 0, -1):
        for i in range(len(tokens) - n + 1):
            for row in index.get(alias_key(" ".join(tokens[i:i + n])), ()):
                if row not in found:
                    found.append(row)
    return found


def _alias_said(row: dict) -> dict:
    return {"alias": row["alias"], "origin": row["origin"], "service": row["service"]}


def facts_search(ds: Dataset, query: str, tag: str | None = None, grade: str | None = None,
                 min_level: str | None = None) -> dict:
    facts = ds.facts()
    named = aliases_in(ds, query)
    if tag:
        facts = [f for f in facts if tag.lower() in [t.lower() for t in f.get("tags") or []]]
    if grade:
        facts = [f for f in facts if f.get("grade") == grade]
    if min_level:
        facts = [f for f in facts if level_rank(f.get("level")) >= level_rank(min_level)]
    today = datetime.date.today().isoformat()
    also = tuple(r["search"] for r in named if isinstance(r.get("search"), str) and r["search"])
    ranked = rank(query, facts, also)
    scores = {str(f["id"]): s for s, f in ranked}
    hits: list[dict] = []
    placed: set[str] = set()
    for _, f in ranked:                    # a fact with a conflict comes with the facts it is linked to, live first
        if len(hits) >= MAX_HITS:
            break
        if str(f["id"]) in placed:
            continue
        group = sorted([f] + [g for g, _, _ in links(ds, f) if str(g["id"]) not in placed], key=live_first)
        for g in group[:MAX_HITS - len(hits)]:
            placed.add(str(g["id"]))
            hit = _hit(ds, g, today)
            if str(g["id"]) in scores:
                hit["score"] = round(scores[str(g["id"])], 3)
            else:                          # linked, not found by the words or the filters: shown for the pair
                hit["shown_with"] = f["id"]
            hits.append(hit)
    out: dict = {"query": query, "count": len(hits), "facts": hits,
                 "levels": "V4 kept live (tested live, rechecked every week by itself), V3 live (tested live), V2 "
                           "contract (service description), V1 docs (vendor documentation), V0 recheck due (past its "
                           "check date: name that when you use it)"}
    if tag:
        out["tag"] = tag
    if grade:
        out["grade"] = grade
    if min_level:
        out["min_level"] = min_level
    if named:
        out["aliases"] = [_alias_said(r) for r in named]
        out["alias_note"] = "the query names %s: the search also looked for the TCP service; %s" % (
            ", ".join("%s (%s, on TCP: %s)" % (r["alias"], ORIGINS.get(r["origin"], r["origin"]), r["service"])
                      for r in named), ALIAS_NOTE)
    if not hits:
        out["note"] = "no checked fact covers this; say so and name what would need to be checked"
    else:
        out["cite"] = CITE
        out["report_wrong_fact"] = REPORT_NOTE
    if any("conflicts_with" in h for h in hits):
        out["conflict_note"] = CONFLICT_NOTE + "; a pair stands together, the live fact first"
    return out


# --------------------------------------------------------------------------- offered or not

_FILLER = {"and", "for", "of", "the", "a", "an"}
_LINE_RE = re.compile(r"^- (\S+) (.+?)(?: \(([^()]*)\))?(?:, (optional|preview))?(?:; (.+))?$")
_GONE_RE = re.compile(r"^- (.+?)(?: \(([^()]*)\))?$")


def key(text: str) -> str:
    """A name for comparing: lower case, no filler words, endings -s, -er and -ing off, the words joined."""
    out = []
    for w in re.sub(r"[^a-z0-9]+", " ", unicodedata.normalize("NFKC", text).lower()).split():
        if w in _FILLER:
            continue
        changed = True
        while changed and len(w) > 4:
            changed = False
            for suffix in ("ing", "er", "s"):
                if w.endswith(suffix) and len(w) - len(suffix) >= 4:
                    w, changed = w[:-len(suffix)], True
                    break
        out.append(w)
    return "".join(out)


def _service(line: str, name: str, group: str | None) -> dict:
    """One line of services.md with every form of its name. A name that ends in brackets of its own ("... (Classic
    Mode)") reads like a name with other names, so the whole of it is a form as well."""
    aliases = [a.strip() for a in (group or "").split(",") if a.strip()]
    aliases += [a[7:] for a in aliases if a.lower().startswith("former ")]     # "(former Cloud Topology Designer)"
    forms = [name, *aliases] + (["%s (%s)" % (name, group)] if group else [])
    return {"line": line[2:], "forms": forms}


def services(ds: Dataset) -> tuple[str, list[dict], list[dict]]:
    """(revision, orderable services, services named as not offered) from services.md."""
    text = ds.read("services.md")
    if text is None:
        raise ToolError("services.md is not in the dataset folder")
    m = re.search(r"service description, revision (\S+?)\.?\s", text)
    revision = m.group(1) if m else "unknown"
    offered, gone, section = [], [], "offered"
    for line in text.splitlines():
        if line.startswith("## "):
            section = "gone" if "not offered" in line.lower() else "offered"
            continue
        if not line.startswith("- "):
            continue
        if section == "gone":
            g = _GONE_RE.match(line)
            if g:
                gone.append(_service(line, g.group(1), g.group(2)))
            continue
        s = _LINE_RE.match(line)
        if s:
            offered.append(_service(line, s.group(2), s.group(3)))
    return revision, offered, gone


def facts_behind(ds: Dataset, found: list[dict]) -> dict:
    """The facts behind the services of `found` (lines of services.md with their forms): a fact whose tag is a name
    of the service (obs, anti-ddos) or whose statement names it in full. The highest validation level first, then
    the newest check; no more than MAX_SERVICE_FACTS, with the count of all."""
    tags, names = set(), []
    for s in found:
        for f in s["forms"]:
            low = f.lower()
            tags |= {low, low.replace(" ", "-")}
            if " " in f or len(f) >= 6:
                names.append(re.compile(r"(?i)(?<![A-Za-z0-9])%s(?![A-Za-z0-9])" % re.escape(f)))
    behind = [f for f in ds.facts() if tags & {str(t).lower() for t in f.get("tags") or []}
              or any(rx.search(f["statement"]) for rx in names)]
    behind.sort(key=lambda f: (-level_rank(f.get("level")), -_ordinal(f.get("checked")), str(f["id"])))
    today = datetime.date.today().isoformat()
    out: dict = {"facts_count": len(behind), "facts": [_hit(ds, f, today) for f in behind[:MAX_SERVICE_FACTS]]}
    if behind:
        out["cite"] = CITE
        out["facts_note"] = ("the facts behind the service, the highest validation level first%s; a fact says what "
                             "was checked, the service description says what is offered"
                             % ("; %d more with tcp_facts_search" % (len(behind) - MAX_SERVICE_FACTS)
                                if len(behind) > MAX_SERVICE_FACTS else ""))
    else:
        out["facts_note"] = "no checked fact names this service yet: the list of the service description is all"
    return out


def service_check(ds: Dataset, name: str) -> dict:
    revision, offered, gone = services(ds)
    k = key(name)
    exact = [s for s in offered if k and k in {key(f) for f in s["forms"]}]
    named_gone = [s for s in gone if k and k in {key(f) for f in s["forms"]}]
    out: dict = {"name": name, "service_description": revision}
    if exact and not named_gone:
        out.update(offered=True, services=[s["line"] for s in exact],
                   note="listed in the service description of %s" % revision)
        out.update(facts_behind(ds, exact))
        return out
    if named_gone:
        out.update(offered=False, note="not offered: the service description of %s does not list it; the "
                   "documentation or the price API may still know it, which is no offer" % revision)
        return out
    rows = ds.aliases().get(alias_key(name), [])
    meant = [s for s in offered if {key(str(r.get("lookup") or r["service"])) for r in rows}
             & {key(f) for f in s["forms"]}]
    if rows and meant:
        origin = ORIGINS.get(rows[0]["origin"], rows[0]["origin"])
        out.update(offered="alias", alias=[_alias_said(r) for r in rows], services=[s["line"] for s in meant],
                   note="%s is %s, not the name of a TCP service. The TCP service of the same purpose is %s, listed "
                        "in the service description of %s; %s" % (
                            name, origin, " or ".join(dict.fromkeys(r["service"] for r in rows)), revision,
                            ALIAS_NOTE))
        out.update(facts_behind(ds, meant))
        return out
    close = [s for s in offered if len(k) >= 3 and any(k in key(f) or (len(key(f)) >= 3 and key(f) in k)
                                                       for f in s["forms"])]
    if close:
        out.update(offered="unclear", services=[s["line"] for s in close][:MAX_HITS],
                   note="the name matches no service exactly; these come close. Ask which one is meant, or check "
                        "again with the exact name")
        return out
    out.update(offered=False, note="not offered: the service description of %s does not list it, and a service "
               "that is not in that list is not offered" % revision)
    return out


# --------------------------------------------------------------------------- what changed

CHANGE_KINDS = ("added", "amended", "retired")


def _day(text: str, what: str) -> str:
    if not _DAY_RE.fullmatch(text) or not _ordinal(text):
        raise ArgError("argument %s must be a date like 2026-11-30" % what)
    return text


def facts_changes(ds: Dataset, since: str, change: str | None = None, tag: str | None = None) -> dict:
    """The facts added, amended and retired in the releases after `since`, the newest release first. An amended and
    a retired fact carry the old statement. The changelog holds the releases since it began: a date before that is
    said, never guessed."""
    since = _day(since, "since")
    head, rows = ds.changes()
    out: dict = {"since": since}
    if not head:
        out.update(count=0, changes=[], note="this dataset holds no changelog (%s): it was built before the "
                   "changelog began. Say that the changes cannot be told from this copy" % CHANGES_FILE)
        return out
    begins = str(head.get("since") or "")
    out["releases"] = [d for d in head.get("releases", []) if isinstance(d, str) and d > since]
    out["changelog_begins"] = begins or "with this release"
    rows = [r for r in rows if str(r.get("release", "")) > since]
    if tag:
        rows = [r for r in rows if tag.lower() in [str(t).lower() for t in r.get("tags") or []]]
        out["tag"] = tag
    out["counts"] = {k: sum(1 for r in rows if r["change"] == k) for k in CHANGE_KINDS}
    if change:
        rows = [r for r in rows if r["change"] == change]
        out["change"] = change
    rows.sort(key=lambda r: (str(r.get("release", "")), -CHANGE_KINDS.index(r["change"]), str(r["id"])), reverse=True)
    now = {str(f["id"]): f for f in ds.facts()}
    shown = []
    for r in rows[:MAX_CHANGES]:
        row = dict(r)
        if r["change"] != "retired" and str(r["id"]) in now:
            row["citation"] = citation(now[str(r["id"])], ds.meta().get("date", ""))
        shown.append(row)
    out.update(count=len(rows), changes=shown)
    notes = []
    if len(rows) > len(shown):
        notes.append("%d more changes are not shown: narrow with change or tag, or read the resource %s%s"
                     % (len(rows) - len(shown), URI, CHANGES_FILE))
    if not begins:
        notes.append("the changelog begins with this release of %s: it holds no change yet"
                     % ds.meta().get("date", ""))
    elif since < begins:
        notes.append("the changelog begins after the release of %s: what changed between %s and that release is not "
                     "in this copy, say so" % (begins, since))
    if not rows and begins and since >= begins:
        notes.append("no fact was added, amended or retired in a release after %s" % since)
    if rows:
        notes.append("an amended fact holds the old statement as old_statement; a retired fact is no longer in the "
                     "dataset: never state it as valid, say that it was retired and in which release; a row with "
                     "withdrawn gives no text of a fact that was taken back")
        out["cite"] = CITE
        out["report_wrong_fact"] = REPORT_NOTE
    out["note"] = "; ".join(notes)
    return out


# --------------------------------------------------------------------------- the tables (server 1.5)
#
# The two blocks below are copies of the query parts of the build (the modules that write the tables). They are
# pure functions over the rows of a table and are kept word for word: the build's tests compare the copies.

# ---- query part: pure functions over the rows, standard library only (copy from here) ----

def _q_key(text) -> str:
    """The comparing form of a service name: lower case, letters and digits only, plural and -er endings taken off."""
    import re as _re
    out = []
    for w in _re.sub(r"[^a-z0-9]+", " ", str(text or "").lower()).split():
        if w in ("and", "for", "of", "the", "a", "an"):
            continue
        changed = True
        while changed and len(w) > 4:
            changed = False
            for suffix in ("ing", "er", "s"):
                if w.endswith(suffix) and len(w) - len(suffix) >= 4:
                    w, changed = w[:-len(suffix)], True
                    break
        out.append(w)
    return "".join(out)


FLAVOR_FILTERS = ("service", "flavor", "family", "engine", "region", "az", "az_state", "vcpu", "vcpu_min", "vcpu_max",
                  "ram_gib", "ram_gib_min", "ram_gib_max", "gpu", "limit")
FLAVOR_SERVICES_Q = ("ecs", "rds")
FLAVOR_STATES = ("normal", "sellout", "abandon", "any")
FLAVOR_ENGINES = {"mysql": "mysql", "postgresql": "postgresql", "postgres": "postgresql", "pg": "postgresql",
                  "sqlserver": "sqlserver", "sql server": "sqlserver", "mssql": "sqlserver"}
FLAVOR_CAVEAT = ("A row with basis price list shows that the flavor is priced, not that it can be ordered; a zone "
                 "state (normal, sellout: sold out, abandon: not offered) is the catalog state on the day az_captured "
                 "names, not a stock guarantee. Name the check date of a row.")
FLAVOR_COMPARED = ("service", "engine", "versions", "family", "vcpu", "ram_gib", "gpu", "category", "region", "az",
                   "basis", "checked")


def _q_service(value) -> str:
    """The service filter: ecs (the default) or rds; a row without one is an ECS row (a table before 2026-12-09)."""
    service = str(value or "ecs").strip().lower()
    if service not in FLAVOR_SERVICES_Q:
        raise ValueError("service is one of %s" % ", ".join(FLAVOR_SERVICES_Q))
    return service


def flavor_find(rows: list, filters: dict | None = None) -> dict:
    """The flavor rows that pass every filter, smallest first.

    Filters: service (ecs by default or rds), flavor (the name, a * at the end matches a prefix), family, engine
    (an RDS engine: mysql, postgresql or sqlserver), region, az (a zone), az_state (normal, sellout, abandon or any),
    vcpu, vcpu_min, vcpu_max, ram_gib, ram_gib_min, ram_gib_max, gpu (true: any GPU, false: none, a text: part of the
    GPU field) and limit (default 50). With az a row passes when its captured state in that zone is az_state
    (default normal: it can be ordered there); az_state alone keeps the rows with a zone in that state; any takes a
    captured state of every kind. A filter on a number leaves out the rows that do not carry it. An unknown filter
    is an error, so a typo never widens a search."""
    filters = dict(filters or {})
    unknown = sorted(set(filters) - set(FLAVOR_FILTERS))
    if unknown:
        raise ValueError("unknown filter: %s; the filters are %s" % (", ".join(unknown), ", ".join(FLAVOR_FILTERS)))
    service = _q_service(filters.get("service"))
    state = str(filters.get("az_state") or "").strip().lower()
    if state and state not in FLAVOR_STATES:
        raise ValueError("az_state is one of %s" % ", ".join(FLAVOR_STATES))
    engine = str(filters.get("engine") or "").strip().lower()
    if engine and engine not in FLAVOR_ENGINES:
        raise ValueError("engine is one of mysql, postgresql, sqlserver")
    engine = FLAVOR_ENGINES.get(engine, "")

    def num(name):
        v = filters.get(name)
        if v is None or isinstance(v, bool):
            if v is not None:
                raise ValueError("%s takes a number" % name)
            return None
        try:
            return float(v)
        except (TypeError, ValueError):
            raise ValueError("%s takes a number" % name) from None

    limit = filters.get("limit", 50)
    if isinstance(limit, bool) or not isinstance(limit, int) or limit < 1:
        raise ValueError("limit takes a whole number from 1")
    name = str(filters.get("flavor") or "").strip().lower()
    family = str(filters.get("family") or "").strip().lower()
    region = str(filters.get("region") or "").strip().lower()
    zone = str(filters.get("az") or "").strip().lower()
    gpu = filters.get("gpu")
    bounds = {k: num(k) for k in ("vcpu", "vcpu_min", "vcpu_max", "ram_gib", "ram_gib_min", "ram_gib_max")}
    if zone and not state:
        state = "normal"
    hits = []
    for r in rows:
        if (r.get("service") or "ecs") != service:
            continue
        if engine and r.get("engine") != engine:
            continue
        if name and not (r["flavor"].startswith(name[:-1]) if name.endswith("*") else r["flavor"] == name):
            continue
        if family and r["family"] != family:
            continue
        if region and r["region"] != region:
            continue
        states = [z["state"] for z in r.get("az") or [] if not zone or z["az"] == zone]
        if state and not (states if state == "any" else state in states):
            continue
        if gpu is True and not r.get("gpu"):
            continue
        if gpu is False and r.get("gpu"):
            continue
        if isinstance(gpu, str) and gpu.strip().lower() not in str(r.get("gpu") or "").lower():
            continue
        ok = True
        for field_name, exact, low, high in (("vcpu", "vcpu", "vcpu_min", "vcpu_max"),
                                             ("ram_gib", "ram_gib", "ram_gib_min", "ram_gib_max")):
            asked = [bounds[exact], bounds[low], bounds[high]]
            if all(a is None for a in asked):
                continue
            value = r.get(field_name)
            if value is None or (asked[0] is not None and value != asked[0]) \
                    or (asked[1] is not None and value < asked[1]) or (asked[2] is not None and value > asked[2]):
                ok = False
        if ok:
            hits.append(r)
    hits.sort(key=lambda r: (r.get("vcpu") is None, r.get("vcpu") or 0, r.get("ram_gib") or 0, r["flavor"],
                             r["region"]))
    return {"count": len(hits), "shown": min(len(hits), limit), "rows": hits[:limit], "note": FLAVOR_CAVEAT}


def flavor_compare(rows: list, a: str, b: str, region: str | None = None, service: str | None = None) -> dict:
    """Two flavors of one service (ecs by default or rds) side by side. Without a region the first region that
    holds both is taken. The answer names the fields that differ with both values, the fields that are the same and
    both rows with their sources and facts; a flavor without a row is said so and nothing is guessed for it."""
    a, b = str(a or "").strip().lower(), str(b or "").strip().lower()
    wanted = str(region or "").strip().lower()
    service = _q_service(service)
    by, elsewhere = {}, {}
    for r in rows:
        if (r.get("service") or "ecs") == service:
            by.setdefault(r["flavor"], {})[r["region"]] = r
        else:
            elsewhere[r["flavor"]] = r.get("service") or "ecs"
    regions_a, regions_b = by.get(a, {}), by.get(b, {})
    if wanted:
        used = wanted
    else:
        both = sorted(set(regions_a) & set(regions_b))
        used = both[0] if both else ""
    row_a = regions_a.get(used) if used else (regions_a[sorted(regions_a)[0]] if regions_a else None)
    row_b = regions_b.get(used) if used else (regions_b[sorted(regions_b)[0]] if regions_b else None)
    out = {"a": row_a, "b": row_b, "region": used, "differences": {}, "same": [], "note": FLAVOR_CAVEAT}
    missing = [n for n, r in ((a, row_a), (b, row_b)) if r is None]
    if missing:
        other = ["%s is a flavor of service %s, ask with that service" % (n, elsewhere[n])
                 for n in missing if n in elsewhere and n not in by]
        out["note"] = "no row for %s%s%s; nothing is compared. %s" % (
            " and ".join(missing), " in %s" % used if used else "", "".join("; " + x for x in other), FLAVOR_CAVEAT)
        return out
    if not used:
        out["note"] = "the two flavors have no row in one common region: the rows are of %s and %s. %s" % (
            row_a["region"], row_b["region"], FLAVOR_CAVEAT)
    for name in FLAVOR_COMPARED:
        if row_a.get(name) == row_b.get(name):
            out["same"].append(name)
        else:
            out["differences"][name] = [row_a.get(name), row_b.get(name)]
    return out


def availability(rows: list, service: str, region: str | None = None) -> dict:
    """Is a service offered, in a region when one is given.

    The answer is "yes" or "no" only from a row: the row of the region when there is one, else the row of the
    platform as a whole (region *), which for a yes leaves the region open and says so. A service or a region
    without a row is "unknown": no row is no statement."""
    key = _q_key(service)
    wanted = str(region or "").strip().lower()
    mine = [r for r in rows if key and key in {_q_key(n) for n in [r["service"], r.get("short", "")]
                                               + list(r.get("names") or [])}]
    out = {"service": str(service or "").strip(), "region": wanted, "offered": "unknown", "row": None, "rows": mine,
           "note": ""}
    if not mine:
        out["note"] = ("no row names this service: the tables hold nothing on it, which is no statement that it is "
                       "or is not offered")
        return out
    sections = sorted({r["service"] for r in mine})
    if len(sections) > 1:
        out["note"] = "the name fits several services, ask for one of them: %s" % "; ".join(sections)
        return out
    whole = next((r for r in mine if r["region"] == "*"), None)
    here = next((r for r in mine if r["region"] == wanted), None) if wanted else None
    if whole is not None and whole["offered"] == "no":
        out.update(offered="no", row=whole, note=whole.get("note") or "not offered on the platform")
    elif here is not None:
        out.update(offered=here["offered"], row=here, note=here.get("note") or "")
    elif wanted:
        out["row"] = whole
        out["note"] = ("the service description lists the service, but no row proves it for %s: the region is "
                       "open, check it before it is promised" % wanted) if whole is not None else \
            "no row for %s" % wanted
    elif whole is not None:
        proven = sorted(r["region"] for r in mine if r["region"] != "*" and r["offered"] == "yes")
        refused = sorted(r["region"] for r in mine if r["region"] != "*" and r["offered"] == "no")
        out.update(offered=whole["offered"], row=whole, note="; ".join(x for x in (
            whole.get("note") or "", "proven for %s" % ", ".join(proven) if proven else
            "no region is proven by a row", "not offered in %s" % ", ".join(refused) if refused else "") if x))
    if out["row"] is not None and out["row"].get("recheck_due"):
        out["note"] = "; ".join(x for x in (out["note"], "the facts behind this row wait for a recheck") if x)
    return out

# ---- end of the query part ----


# ---- query part: pure function over the rows, standard library only (copy from here) ----

MAP_CLOUDS = {"aws": "aws", "amazon": "aws", "amazon web services": "aws", "azure": "azure",
              "microsoft azure": "azure", "microsoft": "azure"}
MAP_NOTE = ("A mapping is a judgement backed by the facts of the row: cite them, read the gap with every fit that "
            "is not same and check the region in the availability rows before a service is promised.")


def _m_key(text) -> str:
    """The comparing form of a source service name: lower case, letters and digits only, the words that only say
    whose service it is (Amazon, AWS, Azure, Microsoft) and "service" taken off."""
    import re as _re
    words = _re.sub(r"[^a-z0-9]+", " ", str(text or "").lower()).split()
    return "".join(w for w in words if w not in ("amazon", "aws", "azure", "microsoft", "service", "services",
                                                 "for", "the", "of"))


def service_map(rows: list, cloud: str, service: str) -> dict:
    """The mapping row of a service of AWS or Azure: the TCP service or none, the fit, the note, the gap, the facts
    and the table rows behind it. A name that fits no row exactly gets the rows whose names hold it as candidates.
    No row is no statement: the answer says so and never guesses a counterpart."""
    c = MAP_CLOUDS.get(str(cloud or "").strip().lower())
    out = {"cloud": c or str(cloud or "").strip(), "service": str(service or "").strip(), "found": False,
           "rows": [], "candidates": [], "note": MAP_NOTE}
    if c is None:
        out["note"] = "the mapping covers aws and azure only"
        return out
    key = _m_key(service)
    if not key:
        out["note"] = "name a service of %s" % c
        return out
    mine = [r for r in rows if r["cloud"] == c]
    exact = [r for r in mine if key in {_m_key(n) for n in r["names"]}]
    if exact:
        out.update(found=True, rows=exact)
        return out
    near = [r for r in mine if len(key) >= 3 and any(key in _m_key(n) or (len(_m_key(n)) >= 3 and _m_key(n) in key)
                                                     for n in r["names"])]
    out["candidates"] = [{"row": r["row"], "service": r["service"], "tcp": r["tcp"], "fit": r["fit"]}
                         for r in near[:10]]
    out["note"] = ("no row for this service: the mapping holds nothing on it, which is no statement that TCP has "
                   "or lacks a counterpart" + ("; rows with a similar name are listed as candidates" if near else ""))
    return out

# ---- end of the query part ----


NO_TABLE = ("this dataset holds no %s: it was built before the tables began. Say that this copy cannot answer the "
            "question from a table; tcp_facts_search may still find a fact")
WAITING_NOTE = ("facts_waiting names the facts of a row that wait for a recheck (V0): say so when a statement rests "
                "on one of them")


def _cited(ds: Dataset, ids) -> list[str]:
    """The citation lines of the facts of a row, for the facts this dataset holds."""
    day = ds.meta().get("date", "")
    return [citation(f, day) for f in (ds.fact(i) for i in ids or []) if f is not None]


def _row(ds: Dataset, row: dict | None) -> dict | None:
    """A row as an answer carries it: as the table holds it, with the citation lines of its facts."""
    if row is None:
        return None
    out = dict(row)
    ids = list(row.get("facts") or [])
    for more in (row.get("az_facts") or {}).values():
        ids += [i for i in more if i not in ids]
    if ids:
        out["citations"] = _cited(ds, ids)
    return out


def _closing(out: dict, rows: list) -> dict:
    if any(r and r.get("citations") for r in rows):
        out["cite"] = CITE
        out["report_wrong_fact"] = REPORT_NOTE
    return out


def table_flavor_find(ds: Dataset, args: dict) -> dict:
    rows = ds.table(FLAVORS_FILE)
    if rows is None:
        return {"count": 0, "flavors": [], "note": NO_TABLE % FLAVORS_FILE}
    filters = {k: v for k, v in args.items() if k != "gpu_model"}
    if args.get("gpu_model"):
        if args.get("gpu") is False:
            raise ArgError("gpu false and gpu_model exclude each other")
        filters["gpu"] = args["gpu_model"]
    filters.setdefault("limit", MAX_TABLE_ROWS)
    try:
        found = flavor_find(rows, filters)
    except ValueError as err:
        raise ArgError(str(err)) from None
    shown = [_row(ds, r) for r in found["rows"]]
    out = {"filters": {k: v for k, v in args.items()}, "count": found["count"], "shown": found["shown"],
           "flavors": shown, "note": found["note"]}
    if not shown:
        out["note"] = ("no flavor row passes these filters: the table holds no such flavor, which is no statement "
                       "that the platform has none. " + found["note"])
    elif found["count"] > found["shown"]:
        out["note"] = "%d more rows are not shown: narrow the filters. %s" % (found["count"] - found["shown"],
                                                                             found["note"])
    return _closing(out, shown)


def table_flavor_compare(ds: Dataset, a: str, b: str, region: str | None = None, service: str | None = None) -> dict:
    rows = ds.table(FLAVORS_FILE)
    if rows is None:
        return {"a": None, "b": None, "differences": {}, "same": [], "note": NO_TABLE % FLAVORS_FILE}
    try:
        out = flavor_compare(rows, a, b, region, service)
    except ValueError as err:
        raise ArgError(str(err)) from None
    out["a"], out["b"] = _row(ds, out["a"]), _row(ds, out["b"])
    return _closing(out, [out["a"], out["b"]])


def table_availability(ds: Dataset, service: str, region: str | None = None) -> dict:
    rows = ds.table(AVAILABILITY_FILE)
    if rows is None:
        return {"service": service, "region": region or "", "offered": "unknown", "row": None, "rows": [],
                "note": NO_TABLE % AVAILABILITY_FILE + "; tcp_service_check says whether the service description "
                                                     "lists the service"}
    out = availability(rows, service, region)
    if not out["rows"]:
        named = ds.aliases().get(alias_key(service), [])
        for r in named:                              # a name of AWS or Azure or a German term: its TCP service
            other = availability(rows, str(r.get("lookup") or r["service"]), region)
            if other["rows"]:
                out = other
                out.update(service=service, alias=[_alias_said(x) for x in named],
                           note="; ".join(x for x in (other["note"], "%s was taken as %s of %s; %s" % (
                               service, ORIGINS.get(r["origin"], r["origin"]), r["service"], ALIAS_NOTE)) if x))
                break
    out["row"] = _row(ds, out["row"])
    out["rows"] = [_row(ds, r) for r in out["rows"]][:MAX_TABLE_ROWS]
    if out["offered"] == "unknown":
        out["note"] = "; ".join(x for x in (out["note"], "answer unknown, never yes or no, and say what would "
                                                         "need to be checked") if x)
    return _closing(out, [out["row"]] + out["rows"])


def table_service_map(ds: Dataset, cloud: str, service: str) -> dict:
    rows = ds.table(MAPPING_FILE)
    if rows is None:
        return {"cloud": cloud, "service": service, "found": False, "rows": [], "candidates": [],
                "note": NO_TABLE % MAPPING_FILE}
    out = service_map(rows, cloud, service)
    out["rows"] = [_row(ds, r) for r in out["rows"]]
    if out["found"]:
        out["fits"] = ("same: the same job the same way; close: the same job with differences to plan for; partly: "
                       "part of the job, the gap says what is missing; none: no counterpart on TCP")
        if any(r.get("facts_waiting") for r in out["rows"]):
            out["note"] = out["note"] + " " + WAITING_NOTE
    return _closing(out, out["rows"])


# --------------------------------------------------------------------------- prices

def _match(row: dict, terms: list[str], fields: tuple) -> bool:
    hay = " ".join(str(row.get(f, "")) for f in fields).lower()
    return all(t in hay for t in terms)


LIVE_ONLY = ("prices are live only: this dataset holds no price list. Start the server with --live (add \"--live\" "
             "to its arguments and restart the client; in Claude Desktop switch on \"Live prices\" in the settings of "
             "the extension) to ask the public price API, which needs no credentials")


def price_find(ds: Dataset, query: str, region: str = "eu-de", service: str | None = None) -> dict:
    terms = [t for t in query.lower().split() if t]
    out: dict = {"query": query, "region": region}
    if not ds.live:
        out.update(count=0, rows=[], note=LIVE_ONLY)
        return out
    if not service:
        # no request without a service (the request goes to one service of the price API), but the hint names the
        # one the words of the query point to, so the example of the description works on the second call
        guessed = service_of(terms)
        out.update(count=0, rows=[], note="give the service short name (such as ecs, evs, rds) for a live price"
                   + ("; for this query: service %s" % guessed if guessed else ""))
        if guessed:
            out["service_hint"] = guessed
        return out
    got = _live(ds, service, region, terms)
    if got is None:
        out.update(count=0, rows=[], note="the public price API gave no usable answer; try again later")
        return out
    out.update(got)
    if not got["rows"]:
        out["note"] = "no price row matches; try a flavor (s3.large.2) or a product word"
    return out


_ECS_FLAVOR = re.compile(r"^[a-z]{1,3}[0-9]{1,2}[a-z]{0,2}\.[0-9]{0,2}x?[a-z]{0,6}[0-9]{0,2}\.[0-9]{1,3}$")
_DB_WORD = re.compile(r"^(rds|mssql|mysql|postgresql|sqlserver|rds\..*|db\..*)$")


def service_of(terms: list[str]) -> str:
    """The service short name a query without one means: a database word or flavor is rds, an ECS flavor
    such as s3.large.2 is ecs, anything else is "" (the tool then asks for the service); 2026-12-08."""
    if any(_DB_WORD.match(t) for t in terms):
        return "rds"
    if any(_ECS_FLAVOR.match(t) for t in terms):
        return "ecs"
    return ""


_LIVE_FIELDS = (("id", "id"), ("service", "productId"), ("product", "productName"), ("flavor", "opiFlavour"),
                ("os", "osUnit"), ("vcpu", "vCpu"), ("ram", "ram"), ("unit", "unit"), ("currency", "currency"),
                ("payg", "priceAmount"), ("reserved_12m", "R12"), ("reserved_24m", "R24"), ("reserved_36m", "R36"),
                ("reserved_upfront_12m", "RU12"), ("reserved_upfront_24m", "RU24"), ("reserved_upfront_36m", "RU36"))


def _live(ds: Dataset, service: str, region: str, terms: list[str]) -> dict | None:
    """The rows of the public price API, or None when it gives no usable answer. Only with --live."""
    import urllib.error
    import urllib.parse
    import urllib.request

    url = ds.price_api + ("&" if "?" in ds.price_api else "?") + urllib.parse.urlencode(
        {"sn": service, "rn": region, "limitMax": "10000"})
    fetched = datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%d %H:%M UTC")
    try:
        with urllib.request.urlopen(url, timeout=PRICE_TIMEOUT) as r:
            data = r.read(MAX_PRICE_ANSWER + 1)
        if len(data) > MAX_PRICE_ANSWER:
            return None
        body = json.loads(data.decode("utf-8"))
    except (urllib.error.URLError, OSError, ValueError):
        return None
    resp = body.get("response") if isinstance(body, dict) else None
    if not isinstance(resp, dict) or resp.get("code") != "Success":
        return None
    result = resp.get("result")
    raw = [x for rows in result.values() if isinstance(rows, list) for x in rows] if isinstance(result, dict) else []
    rows = []
    for x in raw:
        if not isinstance(x, dict) or str(x.get("productIdParameter", "")).lower() != service \
                or x.get("region") != region:
            continue
        row = {c: str(x.get(k, "") if x.get(k) is not None else "").replace(" EUR", "") for c, k in _LIVE_FIELDS}
        if _match(row, terms, ("id", "service", "product", "flavor", "os")):
            rows.append(dict(row, fetched=fetched, price_api=ds.price_api))
    rows.sort(key=lambda r: (r["flavor"].lower() not in terms, r["id"]))
    source = "live public price API, fetched %s" % fetched
    if isinstance(resp.get("cachedAt"), str):
        source += ", served from the API's cache of %s" % resp["cachedAt"]
    return {"source": source, "fetched": fetched, "price_api": ds.price_api, "service": service,
            "note": "prices per unit in EUR, net; give a price with its fetch time", "count": len(rows),
            "rows": rows[:MAX_HITS]}


# --------------------------------------------------------------------------- arithmetic

HOURS = {"h": 1, "hour": 1, "hours": 1, "d": 24, "day": 24, "days": 24, "week": 168, "weeks": 168,
         "month": 730, "months": 730}       # as the public price calculator counts (KB-YNDP)
LABELS = ("eur", "gb", "gib", "vcpu", "mbit")
FUNCTIONS = ("sum", "min", "max", "abs", "round", "ceil", "floor", "pct")
MAX_EXPRESSION = 2000
MAX_NODES = 400
MAX_EXPONENT = 64
MAX_MAGNITUDE = Decimal("1e30")
_UNIT_WORDS = "|".join(sorted([*HOURS, *LABELS], key=len, reverse=True))
_UNIT_RE = re.compile(r"(?i)(?<![A-Za-z_])(%s)(?![A-Za-z0-9_])" % _UNIT_WORDS)
_TIMES_RE = re.compile("(?:(?<=[\\d)])\\s*|(?<=\\w)\\s+)[x\u00d7]\\s*(?=[\\d(.])")    # 3 x 0.05, 2 vcpu x 3
_GLUE_RE = re.compile(r"(?<=[\d)])\s*(?=\(|(?:%s)(?![a-z0-9_]))" % _UNIT_WORDS)     # 730 h, 2(3 + 1); never 1e3
_LEAD_RE = re.compile(r"(?<![a-z0-9_])(%s)\s*(?=[\d(.])" % "|".join(LABELS))                  # EUR 5


class CalcError(Exception):
    pass


def _round(value: Decimal, places: int) -> Decimal:
    if not 0 <= places <= 12:
        raise CalcError("round takes 0 to 12 places")
    return value.quantize(Decimal(1).scaleb(-places), rounding=ROUND_HALF_UP)


def _whole(value: Decimal, what: str) -> int:
    if value != value.to_integral_value():
        raise CalcError("%s must be a whole number" % what)
    return int(value)


def _checked(value: Decimal) -> Decimal:
    if not value.is_finite() or abs(value) >= MAX_MAGNITUDE:
        raise CalcError("a result is out of range")
    return value


def _call(name: str, args: list[Decimal]) -> Decimal:
    if name == "sum":
        return sum(args, Decimal(0))
    if name in ("min", "max"):
        if not args:
            raise CalcError("%s needs at least one value" % name)
        return min(args) if name == "min" else max(args)
    if name == "pct":
        if len(args) != 2:
            raise CalcError("pct takes a part and a whole")
        if args[1] == 0:
            raise CalcError("a division by zero")
        return args[0] / args[1] * 100
    if name == "round":
        if len(args) not in (1, 2):
            raise CalcError("round takes a value and the places")
        return _round(args[0], _whole(args[1], "the places") if len(args) == 2 else 0)
    if len(args) != 1:
        raise CalcError("%s takes one value" % name)
    if name == "abs":
        return abs(args[0])
    return args[0].to_integral_value(rounding=ROUND_CEILING if name == "ceil" else ROUND_FLOOR)


def units_out(expression: str) -> tuple[str, list[str]]:
    """The expression with every unit made a factor in hours (h = 1, month = 730) and every label 1, and the units
    it used. "0.051 EUR/h * 3 x 1 month" becomes "0.051*eur/h*3*1*month"."""
    text = expression.replace("\u20ac", " EUR ").replace("\u00b7", "*")
    used: list[str] = []

    def unit(m: re.Match) -> str:
        u = m.group(1).lower()
        if u not in used:
            used.append(u)
        return u

    text = _UNIT_RE.sub(unit, text)
    text = _TIMES_RE.sub("*", text)
    text = _GLUE_RE.sub("*", text)
    text = _LEAD_RE.sub(r"\1*", text)
    return text.strip(), used


def evaluate(expression: str) -> tuple[Decimal, list[str]]:
    if not expression.strip():
        raise CalcError("an empty expression")
    if len(expression) > MAX_EXPRESSION:
        raise CalcError("the expression is longer than %d characters" % MAX_EXPRESSION)
    source, used = units_out(expression.strip())
    try:
        tree = ast.parse(source, mode="eval")
    except (SyntaxError, ValueError):
        raise CalcError("the expression is not plain arithmetic") from None
    if sum(1 for _ in ast.walk(tree)) > MAX_NODES:
        raise CalcError("the expression is too long")
    names = {u: Decimal(HOURS.get(u, 1)) for u in used}

    def ev(node) -> Decimal:
        if isinstance(node, ast.Expression):
            return ev(node.body)
        if isinstance(node, ast.Constant):
            if isinstance(node.value, bool) or not isinstance(node.value, (int, float)):
                raise CalcError("only numbers are allowed")
            text = ast.get_source_segment(source, node)
            if text is None or not re.fullmatch(r"[0-9][0-9_]*(?:\.[0-9_]*)?(?:[eE][+-]?[0-9]+)?|\.[0-9_]+", text):
                raise CalcError("a number cannot be read")
            return _checked(Decimal(text.replace("_", "")))
        if isinstance(node, ast.Name):
            if node.id not in names:
                raise CalcError("an unknown word; units are %s, labels %s" % (", ".join(HOURS), ", ".join(LABELS)))
            return names[node.id]
        if isinstance(node, ast.UnaryOp) and isinstance(node.op, (ast.USub, ast.UAdd)):
            v = ev(node.operand)
            return -v if isinstance(node.op, ast.USub) else v
        if isinstance(node, ast.BinOp):
            if isinstance(node.op, ast.Mod):
                raise CalcError("there is no % operator: write a rate as * 0.19 or use pct(part, whole)")
            a, b = ev(node.left), ev(node.right)
            if isinstance(node.op, ast.Add):
                return _checked(a + b)
            if isinstance(node.op, ast.Sub):
                return _checked(a - b)
            if isinstance(node.op, ast.Mult):
                return _checked(a * b)
            if isinstance(node.op, ast.Div):
                if b == 0:
                    raise CalcError("a division by zero")
                return _checked(a / b)
            if isinstance(node.op, ast.Pow):
                e = _whole(b, "an exponent")
                if abs(e) > MAX_EXPONENT:
                    raise CalcError("an exponent is larger than %d" % MAX_EXPONENT)
                if a == 0 and e < 0:
                    raise CalcError("a division by zero")
                return _checked(a ** e)
            raise CalcError("only + - * / and ** are allowed")
        if isinstance(node, ast.Call):
            if not isinstance(node.func, ast.Name) or node.func.id not in FUNCTIONS or node.keywords:
                raise CalcError("only the functions %s are allowed" % ", ".join(FUNCTIONS))
            return _checked(_call(node.func.id, [ev(a) for a in node.args]))
        raise CalcError("the expression is not plain arithmetic")

    with localcontext() as ctx:
        ctx.prec = 40
        try:
            return ev(tree), used
        except (DecimalException, ArithmeticError, RecursionError):
            raise CalcError("the expression cannot be computed") from None


def plain(value: Decimal, places: int | None = None) -> str:
    if places is not None:
        out = format(_round(value, places), "f")
    else:
        out = format(value.normalize(), "f")
        if "." in out:
            out = out.rstrip("0").rstrip(".")
    return "0" if out in ("-0", "") else out


def calculate(ds: Dataset, expression: str, places: int | None = None) -> dict:
    try:
        value, used = evaluate(expression)
        result = plain(value, places)
    except CalcError as err:
        raise ToolError("the expression does not compute: %s" % err) from None
    hours = [u for u in used if u in HOURS]
    out = {"expression": expression, "result": result,
           "note": "exact decimal arithmetic, rounding half up; quote this result, never one computed in your head"}
    if hours:
        out["hours"] = "time in hours: %s (a month is 730 h, as the TCP price calculator counts it)" % ", ".join(
            "%s = %d h" % (u, HOURS[u]) for u in hours)
    return out


# --------------------------------------------------------------------------- the tools

READ_ONLY = {"readOnlyHint": True, "destructiveHint": False, "idempotentHint": True, "openWorldHint": False}
TOOLS = [
    {"name": "tcp_facts_search", "title": "Search TCP facts",
     "annotations": dict(READ_ONLY, title="Search TCP facts"),
     "description": "Search the checked facts about T Cloud Public (TCP): services, flavors, limits, regions, APIs. "
                    "Returns up to 20 facts with id, statement, validation level (V4 kept live, V3 live, V2 "
                    "contract, V1 docs, V0 recheck due), grade (live = tested on a tenant, contract = service "
                    "description, docs = vendor documentation), check date, source and expiry, best first. A fact "
                    "that conflicts with another comes with it, the live fact first. Answer "
                    "from these facts, put the citation line of each fact you use after it and name the level when "
                    "it is V0.",
     "inputSchema": {"type": "object", "properties": {
         "query": {"type": "string", "maxLength": 500, "description": "a few key words, such as 'cce node flavors' "
                   "or 'rds backup retention'"},
         "tag": {"type": "string", "maxLength": 60, "description": "only facts with this tag, such as ecs or iam"},
         "grade": {"type": "string", "enum": list(GRADES), "description": "only facts of this grade"},
         "min_level": {"type": "string", "enum": list(LEVELS), "description": "only facts of this validation level "
                       "or higher, such as V2 for the service description and live tests"}},
         "required": ["query"], "additionalProperties": False}},
    {"name": "tcp_fact_get", "title": "Get one TCP fact",
     "annotations": dict(READ_ONLY, title="Get one TCP fact"),
     "description": "One checked fact by its id (such as KB-232P) with everything the dataset holds on it: statement, "
                    "validation level, grade, check date, expiry, source, tags, what was tried for a negative, the "
                    "facts it conflicts with, its ready citation line and the link to report it as wrong. Use it to "
                    "check a citation or to read the source of a fact a search returned.",
     "inputSchema": {"type": "object", "properties": {
         "id": {"type": "string", "maxLength": 40, "pattern": "^\\(?[A-Za-z0-9][A-Za-z0-9-]{1,37}\\)?$",
                "description": "the id of the fact, such as KB-232P"}},
         "required": ["id"], "additionalProperties": False}},
    {"name": "tcp_service_check", "title": "Check a TCP service",
     "annotations": dict(READ_ONLY, title="Check a TCP service"),
     "description": "Is a service offered on TCP? Answers from the list of the service description (with its "
                    "revision): offered, not offered, or unclear with the services that come close. An offered "
                    "service comes with up to 10 checked facts behind it. A name of AWS or Azure or a German term "
                    "(S3, Blob Storage, Objektspeicher) is answered as an alias with the TCP service of the same "
                    "purpose and its facts.",
     "inputSchema": {"type": "object", "properties": {
         "name": {"type": "string", "maxLength": 200, "description": "the service name or its short name, such as "
                  "Cloud Container Engine or CCE; a name of another provider such as S3 works too"}},
         "required": ["name"], "additionalProperties": False}},
    {"name": "tcp_facts_changes", "title": "What changed in the TCP facts",
     "annotations": dict(READ_ONLY, title="What changed in the TCP facts"),
     "description": "The facts added, amended and retired in the releases of the dataset after a date, the newest "
                    "first: what changed since an offer or a concept was written. An amended and a retired fact carry "
                    "the old statement. Up to 50 changes with the counts of all; the answer says from which release "
                    "on the changelog knows the changes.",
     "inputSchema": {"type": "object", "properties": {
         "since": {"type": "string", "maxLength": 10, "pattern": "^\\d{4}-\\d{2}-\\d{2}$",
                   "description": "the date after which a release counts, such as 2026-11-30"},
         "change": {"type": "string", "enum": list(CHANGE_KINDS), "description": "only changes of this kind"},
         "tag": {"type": "string", "maxLength": 60, "description": "only facts with this tag, such as ecs or iam"}},
         "required": ["since"], "additionalProperties": False}},
    {"name": "tcp_flavor_find", "title": "Find TCP flavors",
     "annotations": dict(READ_ONLY, title="Find TCP flavors"),
     "description": "The ECS server flavors (service ecs, the default) or the RDS database flavors (service rds, "
                    "with engine and versions) of TCP that pass filters, from the flavor table of the dataset, the "
                    "smallest first: vCPU, RAM in GiB, family, GPU, region and the state per availability zone "
                    "(normal, sellout: sold out, abandon: not offered) with the day it was captured (az_captured). "
                    "Up to 20 rows, each with its check date, where the size comes from (basis) and the citation "
                    "lines of the facts that name the flavor. A row from the price list shows that the flavor is "
                    "priced, not that it can be ordered. No row is no statement.",
     "inputSchema": {"type": "object", "properties": {
         "service": {"type": "string", "enum": ["ecs", "rds"], "description": "ecs (default): the server "
                     "flavors; rds: the flavors of RDS for MySQL, PostgreSQL and SQL Server"},
         "flavor": {"type": "string", "maxLength": 60, "description": "a flavor name such as s3.large.2; a * at the "
                    "end matches a prefix, such as c9.*"},
         "family": {"type": "string", "maxLength": 20, "description": "a flavor family, such as s3, c9 or m7n"},
         "engine": {"type": "string", "enum": ["mysql", "postgresql", "sqlserver"], "description": "with service "
                    "rds: only the flavors of this engine"},
         "region": {"type": "string", "enum": list(REGIONS), "description": "only rows of this region"},
         "az": {"type": "string", "maxLength": 20, "description": "only flavors whose captured state in this "
                "availability zone (such as eu-de-01) is az_state, by default normal: orderable there on the "
                "capture day"},
         "az_state": {"type": "string", "enum": ["normal", "sellout", "abandon", "any"], "description": "the "
                      "state the zone filter asks for: normal, sellout (sold out), abandon (not offered) or any; "
                      "without az, the rows with a zone in that state"},
         "vcpu": {"type": "integer", "minimum": 1, "maximum": 2048, "description": "exactly this many vCPUs"},
         "vcpu_min": {"type": "integer", "minimum": 1, "maximum": 2048, "description": "at least this many vCPUs"},
         "vcpu_max": {"type": "integer", "minimum": 1, "maximum": 2048, "description": "at most this many vCPUs"},
         "ram_gib": {"type": "number", "minimum": 0, "maximum": 65536, "description": "exactly this much RAM in GiB"},
         "ram_gib_min": {"type": "number", "minimum": 0, "maximum": 65536, "description": "at least this much RAM "
                         "in GiB"},
         "ram_gib_max": {"type": "number", "minimum": 0, "maximum": 65536, "description": "at most this much RAM "
                         "in GiB"},
         "gpu": {"type": "boolean", "description": "true: only flavors with a GPU; false: only flavors without"},
         "gpu_model": {"type": "string", "maxLength": 60, "description": "only flavors whose GPU text holds this, "
                       "such as T4 or A40"},
         "limit": {"type": "integer", "minimum": 1, "maximum": MAX_TABLE_ROWS, "description": "show this many rows "
                   "(default and most: 20)"}},
         "additionalProperties": False}},
    {"name": "tcp_flavor_compare", "title": "Compare two TCP flavors",
     "annotations": dict(READ_ONLY, title="Compare two TCP flavors"),
     "description": "Two flavors of one service (ECS or RDS) side by side from the flavor table: the fields that "
                    "differ with both values (family, engine, versions, vCPU, RAM, GPU, zone states, check date), "
                    "the fields that are the same and both rows with their sources. A flavor without a row is said "
                    "so and nothing is guessed for it.",
     "inputSchema": {"type": "object", "properties": {
         "a": {"type": "string", "maxLength": 80, "description": "the first flavor, such as s3.large.2"},
         "b": {"type": "string", "maxLength": 80, "description": "the second flavor, such as c9.large.2"},
         "service": {"type": "string", "enum": ["ecs", "rds"], "description": "ecs (default) or rds: the table "
                     "part both flavors are read from"},
         "region": {"type": "string", "enum": list(REGIONS), "description": "compare the rows of this region "
                    "(default: the first region that holds both)"}},
         "required": ["a", "b"], "additionalProperties": False}},
    {"name": "tcp_availability", "title": "Is a TCP service offered in a region",
     "annotations": dict(READ_ONLY, title="Is a TCP service offered in a region"),
     "description": "Is a service offered on TCP, in a region when one is named? Answers yes or no only from a row "
                    "of the availability table (the service description for the platform, price records or checked "
                    "facts for a region), with the check date, the source and the citation lines of its facts. A "
                    "service or a region without a row is unknown: say so, never guess.",
     "inputSchema": {"type": "object", "properties": {
         "service": {"type": "string", "maxLength": 200, "description": "the service name or its short name, such "
                     "as Data Warehouse Service or DWS"},
         "region": {"type": "string", "enum": list(REGIONS), "description": "the region the question is about"}},
         "required": ["service"], "additionalProperties": False}},
    {"name": "tcp_service_map", "title": "Map an AWS or Azure service to TCP",
     "annotations": dict(READ_ONLY, title="Map an AWS or Azure service to TCP"),
     "description": "The TCP service for a service of AWS or Azure, from the mapping table: the TCP service or "
                    "none, a fit grade (same, close, partly, none), a short note, the gap to plan for and the "
                    "citation lines of the facts that back the row. A mapping is a judgement, not a promise: read "
                    "the gap with every fit that is not same. A service without a row gets candidates with a "
                    "similar name or the answer that the table holds nothing on it, never a guess.",
     "inputSchema": {"type": "object", "properties": {
         "cloud": {"type": "string", "enum": ["aws", "azure"], "description": "the provider the service is from"},
         "service": {"type": "string", "maxLength": 200, "description": "the service name, such as S3, Lambda, "
                     "Azure SQL Database or AKS"}},
         "required": ["cloud", "service"], "additionalProperties": False}},
    {"name": "tcp_conflicts", "title": "List conflicting TCP facts",
     "annotations": dict(READ_ONLY, title="List conflicting TCP facts"),
     "description": "The open conflicts of the dataset, the newest first: pairs of facts that say different things, "
                    "each with its kind (docs-vs-live: the documentation against a live test, price-vs-sd: a price "
                    "page against the service description, old-vs-new: an older fact against a newer test), the "
                    "date the link was set and both facts with their citation lines, the live fact first. Up to 50 "
                    "pairs. Name both facts when you use one of them; the link does not say which one holds.",
     "inputSchema": {"type": "object", "properties": {
         "service": {"type": "string", "maxLength": 200, "description": "only pairs of which a fact carries this "
                     "service as a tag or names it, such as OBS or RDS"}},
         "additionalProperties": False}},
    {"name": "tcp_price_find", "title": "Find a TCP price",
     "annotations": dict(READ_ONLY, title="Find a TCP price"),
     "description": "Live TCP prices from the public price API. The dataset holds no price list: without --live "
                    "the tool answers that prices are live only and how to turn --live on; with --live it needs the "
                    "service short name; without one it names the service the query points to (an ECS flavor is ecs, "
                    "a database word rds) in service_hint. Every word of the query "
                    "must appear in the row (id, service, product, flavor or OS). Up to 20 rows, prices per unit in "
                    "EUR net: payg, reserved_* per month, reserved_upfront_*. Every row carries its fetch time and "
                    "the address of the price API: give a price with that time.",
     "inputSchema": {"type": "object", "properties": {
         "query": {"type": "string", "maxLength": 200, "description": "a flavor or product words, such as "
                   "'s3.large.2 linux'"},
         "region": {"type": "string", "enum": list(REGIONS), "description": "the region (default eu-de)"},
         "service": {"type": "string", "pattern": "^[a-z0-9][a-z0-9-]{0,40}$", "description": "the short name of "
                     "the price API, such as ecs, evs or rds; needed for a live price"}},
         "required": ["query"], "additionalProperties": False}},
    {"name": "tcp_calculate", "title": "Calculate exactly",
     "annotations": dict(READ_ONLY, title="Calculate exactly"),
     "description": "Exact decimal arithmetic for prices and totals: + - * / ** and sum, min, max, abs, round(x, "
                    "places), ceil, floor, pct(part, whole). Units count in hours: h, d (24 h), week (168 h), month "
                    "(730 h, as the TCP price calculator counts it); EUR, GB, GiB, vCPU and Mbit are labels. "
                    "Example: 0.051 EUR/h * 3 * 1 month. Use it for every number you compute.",
     "inputSchema": {"type": "object", "properties": {
         "expression": {"type": "string", "maxLength": MAX_EXPRESSION, "description": "the arithmetic, such as "
                        "'0.051 EUR/h * 730 h * 3'"},
         "places": {"type": "integer", "minimum": 0, "maximum": 12, "description": "round the result to this many "
                    "places, half up"}},
         "required": ["expression"], "additionalProperties": False}},
]
_TYPES = {"string": str, "integer": int, "number": (int, float), "boolean": bool, "object": dict}


def tools(ds: Dataset) -> list[dict]:
    """The tool list; with --live tcp_price_find reaches the open world (the public price API)."""
    if not ds.live:
        return TOOLS
    return [dict(t, annotations=dict(t["annotations"], openWorldHint=True)) if t["name"] == "tcp_price_find" else t
            for t in TOOLS]


def validate(schema: dict, args) -> None:
    """The arguments against the tool's schema; a mismatch raises an ArgError that names the argument."""
    if not isinstance(args, dict):
        raise RpcError(INVALID_PARAMS, "the arguments must be an object")
    props = schema.get("properties", {})
    for name in schema.get("required", []):
        if name not in args:
            raise ArgError("missing argument: %s" % name)
    for name, value in args.items():
        spec = props.get(name)
        if spec is None:
            raise ArgError("unknown argument: %s" % name)
        want = _TYPES[spec["type"]]
        if not isinstance(value, want) or (want is not bool and isinstance(value, bool)):
            raise ArgError("argument %s must be a %s" % (name, spec["type"]))
        if "enum" in spec and value not in spec["enum"]:
            raise ArgError("argument %s must be one of %s" % (name, ", ".join(spec["enum"])))
        if want is str:
            if len(value) > spec.get("maxLength", 10_000) or "\x00" in value:
                raise ArgError("argument %s is too long or not text" % name)
            if "pattern" in spec and not re.fullmatch(spec["pattern"], value):
                raise ArgError("argument %s does not read like %s" % (name, spec["pattern"]))
        if want in (int, _TYPES["number"]) and not spec.get("minimum", value) <= value <= spec.get("maximum", value):
            raise ArgError("argument %s is out of range" % name)


def _text_result(ds: Dataset, payload: dict, is_error: bool, indent: int | None = None) -> dict:
    return {"content": [{"type": "text", "text": json.dumps(ds.frame(payload), ensure_ascii=False, indent=indent)}],
            "isError": is_error}


def call_tool(ds: Dataset, name, args, arg_errors_are_results: bool = False) -> dict:
    tool = next((t for t in tools(ds) if t["name"] == name), None)
    if tool is None:
        raise RpcError(INVALID_PARAMS, "unknown tool: %s" % (name if isinstance(name, str) else "(none)"))
    args = {} if args is None else args
    try:
        validate(tool["inputSchema"], args)
    except ArgError as err:
        if not arg_errors_are_results:
            raise
        return _text_result(ds, {"error": err.message}, True)
    try:
        if name == "tcp_facts_search":
            payload = facts_search(ds, args["query"], args.get("tag"), args.get("grade"), args.get("min_level"))
        elif name == "tcp_fact_get":
            payload = fact_get(ds, args["id"])
        elif name == "tcp_service_check":
            payload = service_check(ds, args["name"])
        elif name == "tcp_facts_changes":
            payload = facts_changes(ds, args["since"], args.get("change"), args.get("tag"))
        elif name == "tcp_flavor_find":
            payload = table_flavor_find(ds, args)
        elif name == "tcp_flavor_compare":
            payload = table_flavor_compare(ds, args["a"], args["b"], args.get("region"), args.get("service"))
        elif name == "tcp_availability":
            payload = table_availability(ds, args["service"], args.get("region"))
        elif name == "tcp_service_map":
            payload = table_service_map(ds, args["cloud"], args["service"])
        elif name == "tcp_conflicts":
            payload = conflicts(ds, args.get("service"))
        elif name == "tcp_price_find":
            payload = price_find(ds, args["query"], args.get("region", "eu-de"), args.get("service"))
        else:
            payload = calculate(ds, args["expression"], args.get("places"))
    except ArgError as err:                          # a date that is none: the schema's pattern cannot tell
        if not arg_errors_are_results:
            raise
        return _text_result(ds, {"error": err.message}, True)
    except ToolError as err:
        return _text_result(ds, {"error": str(err)}, True)
    return _text_result(ds, payload, False, indent=1)


# --------------------------------------------------------------------------- the prompts

_ANSWER = ("Answer only from what the tools of the TCP Facts server return, never from memory. Put the citation line "
           "of every fact you use after it. Name the level when a fact is V0 (recheck due). When no fact covers a "
           "point, write \"no checked fact covers this\" and what would need to be checked. Say the date of the "
           "dataset once, and pass on a warning about its age when an answer carries one.")
_CONTRACT = ("SLA values, certificates, support times and prices are contract matters: the dataset holds no "
             "commitment on them, point to the contract.")
PROMPTS = [
    {"name": "check_requirements", "title": "Check a requirement list against TCP",
     "description": "Goes through a list of requirements one by one and says for each whether checked facts cover "
                    "it on T Cloud Public (TCP), with the citation of every fact.",
     "arguments": [{"name": "requirements", "title": "Requirements", "required": True,
                    "description": "the requirements, one per line or as pasted from a tender"}],
     "text": "Check each of these requirements against T Cloud Public (TCP):\n\n{requirements}\n\n"
             "For every requirement, one after the other:\n"
             "1. Call tcp_facts_search with its key words. Search again with other words (the service short name, "
             "the name of another provider, the German term) before you give up.\n"
             "2. When it names a service, call tcp_service_check to see whether the service is offered.\n"
             "3. Give the verdict: covered, partly covered, not covered or no checked fact covers this.\n\n"
             "Answer with a table: requirement, verdict, the facts that back it with their citation lines, what is "
             "open. After the table list what would need to be checked for every row that is not covered by a "
             "fact. " + _ANSWER + " " + _CONTRACT},
    {"name": "is_offered", "title": "Is a service offered on TCP?",
     "description": "Says whether a service or a function is offered on T Cloud Public (TCP), from the service "
                    "description and the checked facts behind the service.",
     "arguments": [{"name": "service", "title": "Service or function", "required": True,
                    "description": "a service name or short name, a name of another provider (S3, AKS) or a function"}],
     "text": "Is this offered on T Cloud Public (TCP): {service}?\n\n"
             "1. Call tcp_service_check with the name. offered true: say so with the revision of the service "
             "description. offered \"alias\": the name belongs to another provider or is a general term; name the "
             "TCP service of the same purpose and say that the two are not the same product. offered "
             "\"unclear\": ask which of the services is meant. offered false: say that it is not offered, whatever "
             "a documentation page says.\n"
             "2. Read the facts the answer carries and call tcp_facts_search for the function, region or version "
             "that was asked. When a region was asked, call tcp_availability with it: yes or no only from its "
             "row, unknown when it has none.\n"
             "3. Answer in three parts: offered or not (with the revision), what the checked facts say (regions, "
             "limits, versions), what no fact covers. " + _ANSWER},
    {"name": "size_and_price", "title": "Size and price a setup on TCP",
     "description": "Sizes a described setup with TCP services and flavors from the checked facts and prices it "
                    "with live prices and exact arithmetic.",
     "arguments": [{"name": "setup", "title": "Setup", "required": True,
                    "description": "what is needed: machines with vCPU and RAM, storage in GB, databases, traffic"},
                   {"name": "region", "title": "Region", "required": False,
                    "description": "eu-de (default) or eu-nl"}],
     "text": "Size and price this setup on T Cloud Public (TCP), region {region}:\n\n{setup}\n\n"
             "1. For every part find the TCP service (tcp_service_check, or tcp_service_map when the setup names a "
             "service of AWS or Azure: read its gap). Find the flavor with tcp_flavor_find (vcpu_min, ram_gib_min, "
             "the region) and the storage class with tcp_facts_search. Name the row or the fact behind each "
             "choice; a flavor row from the price list is priced, not proven orderable.\n"
             "2. Get every price with tcp_price_find (the service short name and the flavor). Prices are live "
             "only: when the tool says that live prices are off, say how to switch them on and stop there, never "
             "give a price from memory.\n"
             "3. Compute every line and the total with tcp_calculate (a month is 730 h), never in your head.\n\n"
             "Answer with a table: part, service and flavor, amount, unit price with its fetch time, per month. "
             "Then the total per month, the assumptions you made and what is not in the sum (traffic, licences, "
             "support). Prices are net list prices of the public price API, not an offer. " + _ANSWER},
    {"name": "what_changed", "title": "What changed in the TCP facts since a date",
     "description": "Lists the facts added, amended and retired since a date, such as the date of an offer, and "
                    "says what that means for a text written then.",
     "arguments": [{"name": "since", "title": "Since", "required": True,
                    "description": "the date, such as 2026-11-01"},
                   {"name": "topic", "title": "Topic", "required": False,
                    "description": "a tag to narrow to, such as ecs or iam"}],
     "text": "What changed in the checked facts about T Cloud Public (TCP) since {since}{topic}?\n\n"
             "1. Call tcp_facts_changes with since = {since}{topic_arg}. When it says that more changes are not "
             "shown, call it again per kind (change = added, amended, retired).\n"
             "2. Group the answer: amended facts first with the old and the new statement side by side, then "
             "retired facts (a retired fact must no longer be stated), then added facts.\n"
             "3. Say from which release on the changelog knows the changes when the date lies before that.\n\n"
             "Close with what a text written on {since} should be checked for. " + _ANSWER},
]
MAX_PROMPT_ARG = 20_000


def prompts() -> list[dict]:
    return [{k: v for k, v in p.items() if k != "text"} for p in PROMPTS]


def prompt_get(ds: Dataset, name, args) -> dict:
    """The text of one prompt with its arguments filled in, as one message of the user. An argument is text of the
    user: it is put into the prompt as it is and nothing in it is run."""
    prompt = next((p for p in PROMPTS if p["name"] == name), None)
    if prompt is None:
        raise RpcError(INVALID_PARAMS, "unknown prompt: %s" % (name if isinstance(name, str) else "(none)"))
    args = {} if args is None else args
    if not isinstance(args, dict):
        raise RpcError(INVALID_PARAMS, "the arguments must be an object")
    known = {a["name"]: a for a in prompt["arguments"]}
    for key_, value in args.items():
        if key_ not in known:
            raise RpcError(INVALID_PARAMS, "unknown argument: %s" % key_)
        if not isinstance(value, str) or len(value) > MAX_PROMPT_ARG or "\x00" in value:
            raise RpcError(INVALID_PARAMS, "argument %s must be text of at most %d characters" % (key_, MAX_PROMPT_ARG))
    for a in prompt["arguments"]:
        if a["required"] and not args.get(a["name"], "").strip():
            raise RpcError(INVALID_PARAMS, "missing argument: %s" % a["name"])
    fill = {a: args.get(a, "").strip() for a in known}
    if name == "size_and_price":
        fill["region"] = fill["region"] or REGIONS[0]
        if fill["region"] not in REGIONS:
            raise RpcError(INVALID_PARAMS, "argument region must be one of %s" % ", ".join(REGIONS))
    if name == "what_changed":
        _day(fill["since"], "since")
        fill["topic_arg"] = " and tag = %s" % fill["topic"] if fill["topic"] else ""
        fill["topic"] = ", topic %s" % fill["topic"] if fill["topic"] else ""
    text = prompt["text"]
    for a in fill:                                       # marks first, values after: a value is never filled again
        text = text.replace("{%s}" % a, "\x00%s\x00" % a)
    for a, value in fill.items():
        text = text.replace("\x00%s\x00" % a, value)
    m = ds.meta()
    return {"description": "%s (TCP Facts of %s)" % (prompt["title"], m.get("date", "")),
            "messages": [{"role": "user", "content": {"type": "text", "text": text}}]}


# --------------------------------------------------------------------------- the resources


def resources(ds: Dataset) -> list[dict]:
    """The files a client may attach as a whole: services.md, every topics/<topic>.md, STATS.json, CHANGES.jsonl and
    the three tables, those that lie in the dataset folder. Nothing else of the folder is a resource."""
    m = ds.meta()
    day = m.get("date", "")
    listed = []

    def add(rel: str, title: str, description: str, mime: str) -> None:
        path = ds.path(rel)
        if path.is_file() and path.stat().st_size <= MAX_FILE:
            listed.append({"uri": URI + rel, "name": rel, "title": title, "description": description,
                           "mimeType": mime, "size": path.stat().st_size})

    add("services.md", "Services orderable on TCP", "What the service description offers and what it does not, "
        "one line per service. TCP Facts of %s." % day, "text/markdown")
    topics = ds.path("topics")
    for path in sorted(topics.iterdir()) if topics.is_dir() else []:
        if _TOPIC_RE.fullmatch(path.name):
            add("topics/" + path.name, "TCP facts: %s" % path.name[:-3], "Every checked fact of the topic %s, one "
                "line each with id, level and check date. TCP Facts of %s." % (path.name[:-3], day), "text/markdown")
    add(STATS_FILE, "TCP Facts in numbers", "The counts of the dataset of %s (facts, facts tested live, services, "
        "releases), each with the command that counts it again." % day, "application/json")
    add(CHANGES_FILE, "Changelog of the TCP facts", "The facts added, amended and retired, release by release, one "
        "JSON object per line; an amended and a retired fact with the old statement.", "application/x-ndjson")
    add(FLAVORS_FILE, "TCP flavors as a table", "One row per ECS or RDS flavor and region with vCPU, RAM, family, "
        "GPU, zone states, check date, source and fact ids, one JSON object per line. A price list row is priced, not proven orderable. "
        "TCP Facts of %s." % day, "application/x-ndjson")
    add(AVAILABILITY_FILE, "TCP services by region", "One row per service and region: offered yes or no with the "
        "check date, the source and fact ids, one JSON object per line. Region * is the platform as a whole. No "
        "row is no statement. TCP Facts of %s." % day, "application/x-ndjson")
    add(MAPPING_FILE, "AWS and Azure services mapped to TCP", "One row per AWS or Azure service: the TCP service "
        "or none, a fit grade, a note, the gap and the fact ids, one JSON object per line. A mapping is a "
        "judgement, not a promise. TCP Facts of %s." % day, "application/x-ndjson")
    return listed


def resource_read(ds: Dataset, uri) -> dict:
    """The text of one listed resource. Only an address of the list is served, so no path of the client is opened."""
    item = next((r for r in resources(ds) if r["uri"] == uri), None) if isinstance(uri, str) else None
    if item is None:
        raise RpcError(RESOURCE_NOT_FOUND, "resource not found", {"uri": uri if isinstance(uri, str) else None})
    try:
        text = ds.read(item["name"])
    except ToolError:
        text = None
    if text is None:
        raise RpcError(RESOURCE_NOT_FOUND, "resource not found", {"uri": uri})
    return {"contents": [{"uri": uri, "mimeType": item["mimeType"], "text": text}]}


# --------------------------------------------------------------------------- JSON-RPC over stdio


class Session:
    """What an initialize handshake settled; None until then (and always None for a modern request)."""

    def __init__(self):
        self.version: str | None = None


def _era(params: dict, session: Session) -> str | None:
    """The protocol version of one request: from its _meta (modern), else from the handshake of the session."""
    meta = params.get("_meta")
    if meta is not None and not isinstance(meta, dict):
        raise RpcError(INVALID_PARAMS, "_meta must be an object")
    if meta is None or META + "protocolVersion" not in meta:
        return session.version
    asked = meta[META + "protocolVersion"]
    if asked not in PROTOCOLS:
        raise RpcError(UNSUPPORTED_VERSION, "Unsupported protocol version",
                       {"supported": list(PROTOCOLS), "requested": asked})
    if asked == MODERN and not isinstance(meta.get(META + "clientCapabilities"), dict):
        raise RpcError(INVALID_PARAMS, "_meta needs %sclientCapabilities" % META)
    return asked


def _instructions(ds: Dataset) -> str:
    m = ds.meta()
    return ("TCP Facts of %s, best before %s. Unofficial: not a product of the provider of T Cloud Public (TCP). %s "
            "Use tcp_calculate for every number you compute. A name of another provider (S3, AKS) or a German term "
            "is answered as an alias of a TCP service: the two are not the same product. The table tools "
            "(tcp_flavor_find, tcp_flavor_compare, tcp_availability, tcp_service_map) answer from rows only: no row "
            "is unknown, a price list row is priced and not proven orderable, a mapping is a judgement with a gap. "
            "Two facts that conflict come together, the live one first: name both (tcp_conflicts lists them all)."
            % (m.get("date", ""), m.get("best_before", ""), RULE))


def handle(ds: Dataset, msg, session: Session | None = None) -> dict | None:
    """The response to one message, or None for a notification or a response."""
    session = session or Session()
    if not isinstance(msg, dict) or msg.get("jsonrpc") != "2.0":
        return _error(None, INVALID_REQUEST, "not a JSON-RPC 2.0 message")
    rid = msg.get("id")
    valid_id = isinstance(rid, (str, int)) and not isinstance(rid, bool)
    if "method" not in msg:
        if "result" in msg or "error" in msg:
            return None                              # a response of the client: nothing to answer
        return _error(rid if valid_id else None, INVALID_REQUEST, "a message needs a method (or a result or error)")
    method, params = msg["method"], msg.get("params")
    if "id" not in msg:
        return None                                  # a notification
    if not isinstance(method, str) or not valid_id:
        return _error(rid if valid_id else None, INVALID_REQUEST, "a request needs a method and an id")
    if params is not None and not isinstance(params, dict):
        return _error(rid, INVALID_PARAMS, "params must be an object")
    params = params or {}
    try:
        if method == "initialize":
            asked = params.get("protocolVersion")
            if not isinstance(asked, str):
                raise RpcError(INVALID_PARAMS, "initialize needs a protocolVersion")
            version = asked if asked in LEGACY else LEGACY[0]
            session.version = version
            result = {"protocolVersion": version,
                      "capabilities": {"tools": {"listChanged": False}, "prompts": {"listChanged": False},
                                       "resources": {"subscribe": False, "listChanged": False}},
                      "serverInfo": {"name": SERVER, "title": "TCP Facts", "version": VERSION},
                      "instructions": _instructions(ds)}
        else:
            era = _era(params, session)
            modern = era == MODERN
            if method == "server/discover":                # a DiscoverResult of 2026-07-28 in every era
                modern = True
                result = {"supportedVersions": list(PROTOCOLS),
                          "capabilities": {"tools": {}, "prompts": {}, "resources": {}},
                          "instructions": _instructions(ds), "ttlMs": 3_600_000, "cacheScope": "public"}
            elif method == "ping" and era != MODERN:     # 2026-07-28 removed ping; the handshake revisions keep it
                result = {}
            elif method == "tools/list":
                if params.get("cursor") is not None:
                    raise RpcError(INVALID_PARAMS, "invalid cursor: the list has one page")
                result = {"tools": tools(ds)}
                if modern:
                    result.update(ttlMs=3_600_000, cacheScope="public")
            elif method == "tools/call":
                result = call_tool(ds, params.get("name"), params.get("arguments"),
                                   arg_errors_are_results=era is not None and era >= "2025-11-25")
            elif method in ("prompts/list", "resources/list", "resources/templates/list"):
                if params.get("cursor") is not None:
                    raise RpcError(INVALID_PARAMS, "invalid cursor: the list has one page")
                result = {"prompts": prompts()} if method == "prompts/list" else \
                    {"resources": resources(ds)} if method == "resources/list" else {"resourceTemplates": []}
                if modern:
                    result.update(ttlMs=3_600_000, cacheScope="public")
            elif method == "prompts/get":
                result = prompt_get(ds, params.get("name"), params.get("arguments"))
            elif method == "resources/read":
                result = resource_read(ds, params.get("uri"))
            else:
                raise RpcError(METHOD_NOT_FOUND, "method not found: %s" % method)
            if modern:
                result = dict(result, resultType="complete",
                              _meta={META + "serverInfo": {"name": SERVER, "title": "TCP Facts", "version": VERSION}})
    except RpcError as err:
        return _error(rid, err.code, err.message, err.data)
    except Exception as err:                         # never a value of a file in the message
        return _error(rid, INTERNAL_ERROR, "the server failed (%s)" % type(err).__name__)
    return {"jsonrpc": "2.0", "id": rid, "result": result}


def _error(rid, code: int, message: str, data=None) -> dict:
    err = {"code": code, "message": message}
    if data is not None:
        err["data"] = data
    return {"jsonrpc": "2.0", "id": rid, "error": err}


def _encode(out) -> bytes:
    """One line of JSON; a lone surrogate in a value (valid in JSON text, not in UTF-8) goes out as an escape."""
    try:
        return json.dumps(out, ensure_ascii=False).encode("utf-8") + b"\n"
    except UnicodeEncodeError:
        return json.dumps(out, ensure_ascii=True).encode("ascii") + b"\n"


def _read_line(stdin) -> tuple[bytes, bool] | None:
    """The next line and whether it was too long, None at the end of the input. A line over MAX_LINE bytes is skipped
    to its end and none of it is kept, so no more than MAX_LINE + 1 bytes are ever held."""
    raw = stdin.readline(MAX_LINE + 1)
    if not raw:
        return None
    if len(raw) <= MAX_LINE or raw.endswith(b"\n"):
        return raw, False
    while True:
        more = stdin.readline(MAX_LINE)
        if not more or more.endswith(b"\n"):
            return b"", True


def serve(ds: Dataset, stdin=None, stdout=None) -> None:
    stdin = stdin or sys.stdin.buffer
    stdout = stdout or sys.stdout.buffer
    session = Session()
    while True:
        got = _read_line(stdin)
        if got is None:
            break
        line, too_long = got[0].strip(), got[1]
        if not line and not too_long:
            continue
        if too_long:
            out = _error(None, PARSE_ERROR, "a line longer than %d bytes" % MAX_LINE)
        else:
            try:
                text = line.decode("utf-8")
                if _too_deep(text):
                    raise RecursionError("nested deeper than %d levels" % MAX_NESTING)
                msg = json.loads(text)
            except (ValueError, UnicodeDecodeError, RecursionError):    # nested deeper than the parser goes: not JSON
                out = _error(None, PARSE_ERROR, "not JSON")
            else:
                if isinstance(msg, list):
                    out = [r for r in (handle(ds, m, session) for m in msg) if r is not None] if msg else \
                        _error(None, INVALID_REQUEST, "an empty batch")
                    out = out or None
                else:
                    out = handle(ds, msg, session)
        if out is not None:
            try:
                stdout.write(_encode(out))
                stdout.flush()
            except (BrokenPipeError, ValueError):    # the client closed its end: end quietly
                return


def _on(name: str) -> bool:
    """A switch of the environment: true, 1, yes or on. Anything else, also a placeholder a client left unfilled, is
    off."""
    return os.environ.get(name, "").strip().lower() in ("true", "1", "yes", "on")


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="tcp_facts_mcp.py", description="The dataset TCP Facts as a read-only MCP "
                                 "server over stdio.")
    ap.add_argument("--data", type=Path, default=Path(__file__).resolve().parent,
                    help="the dataset folder (default: the folder of this file)")
    ap.add_argument("--live", action="store_true", help="tcp_price_find asks the public price API (prices are live "
                    "only); also with %s=true in the environment" % ENV_LIVE)
    ap.add_argument("--check-update", action="store_true", help="ask GitHub once per start whether a newer release "
                    "exists (never downloads); also with %s=true in the environment" % ENV_CHECK_UPDATE)
    ap.add_argument("--price-api", default=PRICE_API, help="another address of the price API")
    ap.add_argument("--update-api", default=RELEASES_API, help="another address of the release question")
    args = ap.parse_args(argv)
    if not (args.data / "facts.jsonl").is_file():
        print("tcp_facts_mcp: no facts.jsonl in %s; give --data with the dataset folder" % args.data, file=sys.stderr)
        return 2
    try:
        serve(Dataset(args.data, live=args.live or _on(ENV_LIVE), price_api=args.price_api,
                      check_update=args.check_update or _on(ENV_CHECK_UPDATE), update_api=args.update_api))
    except KeyboardInterrupt:
        pass
    try:
        sys.stdout.flush()
    except (BrokenPipeError, ValueError):
        sys.stdout = None                            # no complaint of the interpreter at exit
    return 0


if __name__ == "__main__":
    sys.exit(main())
