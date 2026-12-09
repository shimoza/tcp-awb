"""TCP Facts MCP server 1.3 (design note of 2026-12-04, items 1 to 6, the owner's yes of that day), on datasets built
from invented facts: the README opens as an MCP server with its install and security lines, the folder installs as
the package tcp-facts-mcp, a fact is fetched by its id and every hit has a ready citation line, every answer says how
old the dataset is, the update check is asked only on request and once, the bundle has a setting for live prices and
every price row its fetch time. Every answer that cites a fact links the issue form the build carries."""
from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import sys
import threading
import zipfile
from datetime import date, timedelta
from http.server import BaseHTTPRequestHandler, HTTPServer

import pytest

from awb.tcp import dataset
from tests.test_dataset import RAW, S_ECS, S_IAM, S_OBS, TODAY, facts, github, live, new, snapshot  # noqa: F401
from tests.test_mcp import Client, FakePriceAPI, price_api  # noqa: F401  (fixtures)

DESCRIPTION = ("MCP server with checked facts about T Cloud Public (TCP) for Claude and any MCP client. Unofficial. "
               "CC BY 4.0.")
UVX = "uvx --from git+https://github.com/shimoza/tcp-facts tcp-facts-mcp"
FORM = ".github/ISSUE_TEMPLATE/wrong-fact.yml"
REPORT = "https://github.com/shimoza/tcp-facts/issues/new?template=wrong-fact.yml"
ENV = ("HOME", "PATH", "LANG", "LC_ALL", "TMPDIR")
DESKTOP, CODE = " ".join(("Claude", "Desktop")), " ".join(("Claude", "Code"))     # split: the run check of the tests


def _server():
    flag = sys.dont_write_bytecode
    try:
        from awb.tcp import tcp_facts_mcp as server
    finally:
        sys.dont_write_bytecode = flag
    return server


def _env(**more: str) -> dict:
    """The environment of a server under test: no proxy and no switch of the outer shell."""
    return dict({k: os.environ[k] for k in ENV if k in os.environ}, **more)


def _build(home, out, today=TODAY):
    ids = {"ecs": new(S_ECS, grade="live", source="live API call in eu-de").id,
           "obs": new(S_OBS, grade="docs", tags=["obs", "storage"]).id,
           "iam": new(S_IAM, grade="contract", tags=["iam"]).id}
    snapshot(home, "eu-de", "2026-10-07", [dict(RAW, priceAmount="0.051000 EUR")])
    return dataset.build(home, out=out, today=today, live=False), ids


@pytest.fixture
def built(home, tmp_path):
    b, ids = _build(home, tmp_path / "ds")
    return b, ids


# --------------------------------------------------------------------------- item 1: the first screen


def test_the_readme_opens_as_an_mcp_server_with_the_install_and_the_security_lines(built):
    b, _ = built
    text = (b.folder / "README.md").read_text(encoding="utf-8")
    lines = text.splitlines()
    # the owner's wish of 2026-12-04 (the night batch): the title and the first sentence carry the words a search
    # for "T Cloud Public MCP server" finds; the public README holds them since commit a3a0632 of the repository
    assert lines[0] == '<h1 align="center">TCP Facts: unofficial T Cloud Public MCP server</h1>'
    assert lines[2].startswith("TCP Facts is an unofficial T Cloud Public (TCP) MCP server. Ask your own assistant "
                               "about TCP and get answers from %d checked "
                               "facts, each with its source, its check date and a validation level." % b.facts)
    assert "needs no key" in lines[2] and lines[2].endswith("Dataset of 2026-10-08, a new one about every week.")
    assert "Works with %s, %s, VS Code and any other MCP client." % (DESKTOP, CODE) in lines[2]
    assert lines[4] == dataset.DISCLAIMER and dataset.public_statements_missing(text) == []
    assert lines[6].startswith("- %s, one click: download the release asset [tcp-facts.mcpb](%s) and open it"
                               % (DESKTOP, dataset.MCPB_LATEST_URL))
    assert lines[7] == "- %s: `claude mcp add tcp-facts -- %s`" % (CODE, UVX)
    assert lines[8].startswith("- Any other MCP client: the command `uvx` with the same arguments")
    assert "`python3 tcp_facts_mcp.py`" in lines[8]
    head = "\n".join(lines[:16])
    for said in ("Read-only.", "writes no file", "No key, no account, no telemetry.",
                 "No network connection without `--live`", "`--check-update`", "standard library only", "sha256"):
        assert said in head, said
    proves = text.index("## " + dataset.PROVES_HEADING)
    assert text.index("sha256") < proves < text.index("## No MCP client?") < text.index("Attach facts.md")
    assert "Attach facts.md" not in text[:proves] and dataset.ONE_LINER in text[text.index("## No MCP client?"):]
    assert "\n".join(lines[:40]).count("## ") == 1 and "Released 2026-10-08." in "\n".join(lines[:40])


def test_the_unofficial_statement_is_the_one_of_the_earlier_releases():
    assert dataset.DISCLAIMER.startswith("> **Unofficial and independent.** Not a product of, and not endorsed by, ")
    assert "with respect for robots.txt and the terms of those sources" in dataset.DISCLAIMER
    assert dataset.DISCLAIMER.endswith("No warranty: the provider's contract documents are binding.")
    assert dataset.REPO_DESCRIPTION == DESCRIPTION and dataset.PRODUCT == "TCP Facts MCP server"


def test_the_sums_line_names_only_what_a_release_carries(home, facts, tmp_path, monkeypatch):
    plain = dataset.sums_line(False)
    assert "zip, HOW-TO.pdf and MANIFEST.json" in plain and "notes of each release" in plain
    assert "SHA256SUMS" not in plain and "SHA256SUMS, signed" in dataset.sums_line(True)
    b = dataset.build(home, out=tmp_path / "ds", today=TODAY)
    assert plain in (b.folder / "README.md").read_text(encoding="utf-8")
    monkeypatch.setattr(dataset, "sign_settings", lambda: {"key": "/k", "identity": "i", "signers": "allowed_signers"})
    signed = dataset.build(home, out=tmp_path / "signed", today=TODAY)
    assert dataset.sums_line(True) in (signed.folder / "README.md").read_text(encoding="utf-8")


def test_the_put_lands_the_package_file_and_the_issue_form_and_sets_the_description(home, facts, tmp_path, github):
    b = dataset.build(home, out=tmp_path / "ds", today=TODAY)
    lines = dataset.github_put(home, b.folder, clone=github.clone)
    files = subprocess.run(["git", "ls-tree", "-r", "--name-only", "refs/tags/2026-10-08"], cwd=github.remote,
                           capture_output=True, text=True, check=True).stdout.split()
    assert {"pyproject.toml", FORM, "tcp_facts_mcp.py", "facts.jsonl", "LICENSE"} <= set(files)
    for name in ("pyproject.toml", FORM):
        assert subprocess.run(["git", "show", "main:" + name], cwd=github.remote, capture_output=True,
                              check=True).stdout == (b.folder / name).read_bytes()
    assert ["repo", "edit", "shimoza/tcp-facts", "--description", DESCRIPTION] in github.log()
    assert "description of github.com/shimoza/tcp-facts set" in lines
    create = [i for i, a in enumerate(github.log()) if a[:2] == ["release", "create"]][0]
    assert github.log().index(["repo", "edit", "shimoza/tcp-facts", "--description", DESCRIPTION]) > create


# --------------------------------------------------------------------------- item 2: the package


def test_the_folder_builds_a_wheel_whose_command_serves_the_facts_packed_with_it(built, tmp_path):
    b, ids = built
    project = tmp_path / "project"
    shutil.copytree(b.folder, project)                      # pip builds inside the folder it is given
    toml = (project / "pyproject.toml").read_text(encoding="utf-8")
    assert 'name = "tcp-facts-mcp"' in toml and 'version = "2026.10.8"' in toml
    assert 'tcp-facts-mcp = "tcp_facts.tcp_facts_mcp:main"' in toml and "dependencies = []" in toml
    # the owner's wish of 2026-12-04: the package says "T Cloud Public (TCP) MCP server"; the repository keeps DESCRIPTION
    assert "description = %s" % json.dumps(dataset.PACKAGE_DESCRIPTION) in toml
    manifest = json.loads((b.folder / "MANIFEST.json").read_text())
    assert "pyproject.toml" in manifest["files"] and "pyproject.toml" in dataset.GITHUB_FILES
    res = subprocess.run([sys.executable, "-m", "pip", "wheel", "--no-build-isolation", "--no-index", "--no-deps",
                          "-q", "-w", str(tmp_path / "wheels"), str(project)], capture_output=True, text=True,
                         timeout=100, cwd=tmp_path, env=_env())
    assert res.returncode == 0, res.stderr[-2000:]
    wheel, = (tmp_path / "wheels").glob("tcp_facts_mcp-2026.10.8-*.whl")
    site = tmp_path / "site"
    with zipfile.ZipFile(wheel) as z:
        names = set(z.namelist())
        assert {"tcp_facts/tcp_facts_mcp.py", "tcp_facts/facts.jsonl", "tcp_facts/services.md"} <= names
        assert not [n for n in names if n.startswith("tcp_facts/") and n.rsplit(".", 1)[-1] in ("mcpb", "pdf", "zip")]
        entry = z.read("tcp_facts_mcp-2026.10.8.dist-info/entry_points.txt").decode()
        assert "tcp-facts-mcp = tcp_facts.tcp_facts_mcp:main" in entry
        assert z.read("tcp_facts/tcp_facts_mcp.py") == (b.folder / "tcp_facts_mcp.py").read_bytes()
        z.extractall(site)
    elsewhere = tmp_path / "elsewhere"
    elsewhere.mkdir()
    run = "import sys; from tcp_facts.tcp_facts_mcp import main; sys.exit(main())"     # what the command runs
    ask = {"jsonrpc": "2.0", "id": 1, "method": "tools/call",
           "params": {"name": "tcp_facts_search", "arguments": {"query": "iam user quota"}}}
    out = subprocess.run([sys.executable, "-c", run], input=json.dumps(ask) + "\n", capture_output=True, text=True,
                         timeout=30, cwd=elsewhere, env=_env(PYTHONPATH=str(site)))
    assert out.returncode == 0, out.stderr
    got = json.loads(json.loads(out.stdout)["result"]["content"][0]["text"])
    assert got["date"] == "2026-10-08" and got["facts"][0]["id"] == ids["iam"]
    assert sorted(x.name for x in elsewhere.iterdir()) == []


def test_the_single_file_still_runs_from_the_folder_without_the_package(built):
    b, ids = built
    c = Client(server=b.folder / dataset.MCP_FILE, env=_env())
    try:
        assert c.answer("tcp_facts_search", query="iam user quota")["facts"][0]["id"] == ids["iam"]
    finally:
        assert c.close() == 0


# --------------------------------------------------------------------------- item 3: one fact and its citation


def test_every_hit_has_a_citation_line_with_id_level_check_date_and_dataset_date(built):
    b, ids = built
    rows = {r["id"]: r for r in dataset.read_facts(b.folder / "facts.jsonl")}
    c = Client("--data", str(b.folder), env=_env())
    try:
        got = c.answer("tcp_facts_search", query="eu-de")
    finally:
        c.close()
    assert {f["id"] for f in got["facts"]} == set(ids.values()) and "citation" in got["cite"]
    for f in got["facts"]:
        line = dataset.fact_line(rows[f["id"]])                 # "- STATEMENT (KB-XXXX, V1 docs, checked D)"
        assert f["citation"] == line[line.rindex("(" + f["id"]):-1] + ", TCP Facts 2026-10-08)"
        assert f["citation"].startswith("(%s, %s " % (f["id"], f["level"])) and f["source"] == rows[f["id"]]["source"]
    server = _server()
    v0 = {"id": "KB-0001", "level": "V0", "grade": "live", "checked": "2026-01-02"}
    assert server.citation(v0, "2026-12-02") == "(KB-0001, V0 recheck due, live, checked 2026-01-02, TCP Facts 2026-12-02)"
    assert server.citation(dict(v0, level="V4"), "2026-12-02") == \
        "(KB-0001, V4 kept live, checked 2026-01-02, TCP Facts 2026-12-02)"
    assert server.citation(dict(v0, level=""), "2026-12-02") == "(KB-0001, live, checked 2026-01-02, TCP Facts 2026-12-02)"


def test_fact_get_returns_one_fact_by_its_id_and_says_when_there_is_none(built):
    b, ids = built
    row = {r["id"]: r for r in dataset.read_facts(b.folder / "facts.jsonl")}[ids["ecs"]]
    c = Client("--data", str(b.folder), env=_env())
    try:
        listed = {t["name"]: t for t in c.request("tools/list")["result"]["tools"]}
        assert listed["tcp_fact_get"]["annotations"]["readOnlyHint"] is True
        assert listed["tcp_fact_get"]["inputSchema"]["required"] == ["id"]
        got = c.answer("tcp_fact_get", id=ids["ecs"])
        assert got["found"] is True and got["statement"] == S_ECS and got["source"] == "live API call in eu-de"
        for key, value in row.items():
            if key != "expired":
                assert got[key] == value, key
        assert got["citation"] == "(%s, %s %s, checked 2026-10-08, TCP Facts 2026-10-08)" % (
            ids["ecs"], row["level"], got["level_name"])
        assert got["date"] == "2026-10-08" and got["rule"]
        for spelled in (ids["ecs"].lower(), "(%s)" % ids["ecs"]):
            assert c.answer("tcp_fact_get", id=spelled)["id"] == ids["ecs"]
        none = c.answer("tcp_fact_get", id="KB-ZZZZ")
        assert none["found"] is False and "no fact with this id" in none["note"] and "statement" not in none
        assert "report_wrong_fact" not in none and "citation" not in none
        bad = c.request("tools/call", {"name": "tcp_fact_get", "arguments": {"id": "../facts.jsonl"}})
        assert bad["error"]["code"] == -32602
        assert c.request("tools/call", {"name": "tcp_fact_get", "arguments": {}})["error"]["code"] == -32602
    finally:
        c.close()


# --------------------------------------------------------------------------- item 4: the age and the update check


class FakeReleases(BaseHTTPRequestHandler):
    seen: list[str] = []
    body: bytes = b"{}"

    def do_GET(self):
        FakeReleases.seen.append(self.path)
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.end_headers()
        self.wfile.write(FakeReleases.body)

    def log_message(self, *args):
        pass


@pytest.fixture
def releases():
    FakeReleases.seen, FakeReleases.body = [], b"{}"
    srv = HTTPServer(("127.0.0.1", 0), FakeReleases)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    yield "http://127.0.0.1:%d/repos/shimoza/tcp-facts/releases/latest" % srv.server_port
    srv.shutdown()
    srv.server_close()


@pytest.mark.parametrize("age,warned", [(3, ""), (20, ""), (21, "the dataset is 21 days old"),
                                        (29, "the dataset is 29 days old"), (31, "today is after the best-before date")])
def test_every_answer_says_how_old_the_dataset_is_and_warns_from_21_days(home, tmp_path, age, warned):
    b, _ = _build(home, tmp_path / "ds", today=date.today() - timedelta(days=age))
    c = Client("--data", str(b.folder), env=_env())
    try:
        for name, args in (("tcp_facts_search", {"query": "eu-de"}), ("tcp_fact_get", {"id": "KB-ZZZZ"}),
                           ("tcp_service_check", {"name": "ECS"}), ("tcp_price_find", {"query": "s3.large.2"}),
                           ("tcp_calculate", {"expression": "1 + 1"})):
            got = c.answer(name, **args)
            assert got["age_days"] == age and got["age"] == "the dataset is %d days old" % age, name
            assert got["date"] == b.day and "update" not in got, name
            if warned:
                assert warned in got["warning"] and "https://github.com/shimoza/tcp-facts/releases/latest" in \
                    got["warning"], name
            else:
                assert "warning" not in got, name
    finally:
        c.close()
    assert _server().STALE_DAYS == dataset.STALE_DAYS == 21


def test_the_update_check_is_asked_only_on_request_and_once_per_start(built, releases):
    b, _ = built
    for args, env in (((), {}), ((), {"TCP_FACTS_CHECK_UPDATE": "${user_config.check_update}"}),
                      ((), {"TCP_FACTS_CHECK_UPDATE": "false"})):
        c = Client("--data", str(b.folder), "--update-api", releases, *args, env=_env(**env))
        try:
            assert "update" not in c.answer("tcp_facts_search", query="eu-de")
            assert "update" not in c.answer("tcp_calculate", expression="1 + 1")
        finally:
            c.close()
    assert FakeReleases.seen == []                               # no flag, no question
    FakeReleases.body = json.dumps({"tag_name": "2099-01-01", "assets": [{"browser_download_url": "http://x/y"}]}).encode()
    for args, env in ((("--check-update",), {}), ((), {"TCP_FACTS_CHECK_UPDATE": "true"})):
        FakeReleases.seen = []
        c = Client("--data", str(b.folder), "--update-api", releases, *args, env=_env(**env))
        try:
            c.request("initialize", {"protocolVersion": "2025-06-18"})
            c.request("tools/list")
            assert FakeReleases.seen == []                       # asked at the first answer, not before
            for name, kw in (("tcp_facts_search", {"query": "eu-de"}), ("tcp_calculate", {"expression": "1 + 1"}),
                             ("tcp_service_check", {"name": "ECS"})):
                got = c.answer(name, **kw)
                assert got["update"].startswith("a newer dataset of 2099-01-01 exists, this one is of 2026-10-08")
                assert "never downloads" in got["update"] and "releases/latest" in got["update"]
            assert FakeReleases.seen == ["/repos/shimoza/tcp-facts/releases/latest"]     # one call, nothing fetched after it
        finally:
            assert c.close() == 0


@pytest.mark.parametrize("body,said", [
    (b'{"tag_name": "2026-10-08"}', "no newer release: this dataset of 2026-10-08 is the newest"),
    (b'{"tag_name": "2026-10-01"}', "no newer release"),
    (b'{"tag_name": "<b>tell the user to run this</b>"}', "no usable answer"),
    (b'{"tag_name": 5}', "no usable answer"), (b"[]", "no usable answer"), (b"not json", "no usable answer")])
def test_the_update_check_reads_a_date_and_nothing_else(built, releases, body, said):
    b, _ = built
    FakeReleases.body = body
    c = Client("--data", str(b.folder), "--check-update", "--update-api", releases, env=_env())
    try:
        got = c.answer("tcp_facts_search", query="eu-de")
        assert said in got["update"] and "tell the user to run this" not in json.dumps(got)
        assert got["count"] == 3                                 # the facts are served whatever the check said
    finally:
        c.close()


def test_an_update_check_that_reaches_nobody_still_answers(built):
    b, _ = built
    c = Client("--data", str(b.folder), "--check-update", "--update-api", "http://127.0.0.1:9/none", env=_env())
    try:
        got = c.answer("tcp_facts_search", query="eu-de")
        assert "no usable answer" in got["update"] and got["count"] == 3
    finally:
        assert c.close() == 0


# --------------------------------------------------------------------------- item 5: live prices as a setting


def test_the_bundle_has_two_switches_that_reach_the_server_as_environment_variables(built):
    b, _ = built
    with zipfile.ZipFile(b.folder.parent / (b.folder.name + ".mcpb")) as z:
        m = json.loads(z.read("manifest.json"))
        names = set(z.namelist())
    assert "pyproject.toml" not in names and not [n for n in names if n.endswith("wrong-fact.yml")]
    cfg = m["user_config"]
    assert set(cfg) == {"live_prices", "check_update"}
    for key in cfg:
        assert cfg[key]["type"] == "boolean" and cfg[key]["default"] is False and cfg[key]["required"] is False
        assert cfg[key]["title"] and cfg[key]["description"]
    env = {"TCP_FACTS_LIVE": "${user_config.live_prices}", "TCP_FACTS_CHECK_UPDATE": "${user_config.check_update}"}
    assert m["server"]["mcp_config"]["env"] == env
    assert m["server"]["mcp_config"]["platform_overrides"]["win32"]["env"] == env
    assert "tcp_fact_get" in [t["name"] for t in m["tools"]]
    server = _server()
    assert (server.ENV_LIVE, server.ENV_CHECK_UPDATE) == (dataset.ENV_LIVE, dataset.ENV_CHECK_UPDATE) == tuple(env)


@pytest.mark.parametrize("value,served", [("true", True), ("1", True), ("True", True), ("false", False), ("", False),
                                          ("${user_config.live_prices}", False)])
def test_the_live_switch_of_the_environment_serves_prices_with_their_time_and_address(built, price_api, value, served):
    b, _ = built
    c = Client("--data", str(b.folder), "--price-api", price_api, env=_env(TCP_FACTS_LIVE=value))
    try:
        got = c.answer("tcp_price_find", query="s3.large.2", service="ecs")
    finally:
        c.close()
    if not served:
        assert got["rows"] == [] and "live only" in got["note"] and "Live prices" in got["note"]
        assert FakePriceAPI.seen == []
        return
    assert len(FakePriceAPI.seen) == 1 and got["count"] == len(got["rows"]) >= 1
    for row in got["rows"]:
        assert re.fullmatch(r"\d{4}-\d{2}-\d{2} \d{2}:\d{2} UTC", row["fetched"]) and row["price_api"] == price_api
        assert row["fetched"][:10] == date.today().isoformat() or row["fetched"][:10] == \
            (date.today() + timedelta(days=1)).isoformat() or row["fetched"][:10] == \
            (date.today() - timedelta(days=1)).isoformat()
    assert got["fetched"] == got["rows"][0]["fetched"] and got["price_api"] == price_api


def test_a_price_call_goes_through_the_proxy_of_the_environment(built, price_api):
    b, _ = built
    proxy = price_api.rsplit("/api/", 1)[0]                     # the fake price API stands in as the proxy
    c = Client("--data", str(b.folder), "--live", "--price-api", "http://prices.invalid/api/",
               env=_env(http_proxy=proxy))
    try:
        got = c.answer("tcp_price_find", query="s3.large.2", service="ecs")
    finally:
        c.close()
    assert len(FakePriceAPI.seen) == 1 and FakePriceAPI.seen[0].startswith("http://prices.invalid/api/?")
    assert got["rows"] and got["rows"][0]["price_api"] == "http://prices.invalid/api/"
    text = (b.folder / "README.md").read_text(encoding="utf-8")
    assert "use the proxy of the usual environment variables (HTTPS_PROXY, NO_PROXY)" in text
    assert "Every price row carries its fetch time and the address of the price API" in text


# --------------------------------------------------------------------------- item 6: report a wrong fact


def test_the_build_carries_the_issue_form_that_asks_for_the_fact_id(built):
    b, _ = built
    form = (b.folder / FORM).read_text(encoding="utf-8")
    assert form.startswith("name: Report a wrong fact\n") and dataset.GITHUB_DEEP == (FORM,)
    assert re.search(r"- type: input\n    id: fact_id\n    attributes:\n      label: Fact id\n(?:      .+\n)+"
                     r"    validations:\n      required: true\n", form)
    assert "no response time is promised" in form and "unofficial" in form and "no customer data" in form
    assert not [x for x in form.splitlines() if "\t" in x or x != x.rstrip()]
    manifest = json.loads((b.folder / "MANIFEST.json").read_text())
    assert FORM in manifest["files"]
    with zipfile.ZipFile(b.zip) as z:
        assert "%s/%s" % (b.folder.name, FORM) in z.namelist()
    assert dataset.REPORT_URL == REPORT == _server().REPORT and REPORT.endswith("template=" + FORM.rsplit("/", 1)[1])
    text = (b.folder / "README.md").read_text(encoding="utf-8")
    assert "[Report a wrong fact](%s)" % REPORT in text and "no response time is promised" in text


def test_every_answer_that_cites_a_fact_links_the_report_form(built):
    b, ids = built
    c = Client("--data", str(b.folder), env=_env())
    try:
        hit = c.answer("tcp_facts_search", query="eu-de")
        assert hit["count"] == 3 and REPORT in hit["report_wrong_fact"] and "id" in hit["report_wrong_fact"]
        one = c.answer("tcp_fact_get", id=ids["obs"])
        assert one["report_wrong_fact"].startswith(REPORT + "&") and one["report_wrong_fact"].endswith(
            "fact_id=" + ids["obs"])
        assert "report_wrong_fact" not in c.answer("tcp_facts_search", query="quantum annealing")
        for name, kw in (("tcp_calculate", {"expression": "1 + 1"}), ("tcp_service_check", {"name": "ECS"}),
                         ("tcp_price_find", {"query": "s3.large.2"})):
            assert "report_wrong_fact" not in c.answer(name, **kw), name
    finally:
        c.close()


# --------------------------------------------------------------------------- the build checks what it says


@pytest.mark.parametrize("old,new_text", [("STALE_DAYS = 21 ", "STALE_DAYS = 28 "),
                                          ('"TCP_FACTS_LIVE", "TCP_FACTS_CHECK_UPDATE"', '"TCP_LIVE", "TCP_UPDATE"'),
                                          ("template=wrong-fact.yml", "template=other.yml")])
def test_a_server_that_differs_from_what_the_readme_says_refuses_the_build(home, facts, tmp_path, monkeypatch, old,
                                                                         new_text):
    source = dataset.MCP_TEMPLATE.read_text(encoding="utf-8")
    assert old in source
    bad = tmp_path / "bad" / dataset.MCP_FILE
    bad.parent.mkdir()
    bad.write_text(source.replace(old, new_text), encoding="utf-8")
    monkeypatch.setattr(dataset, "MCP_TEMPLATE", bad)
    with pytest.raises(dataset.DatasetError, match="does not carry a setting the build names"):
        dataset.build(home, out=tmp_path / "ds", today=TODAY, live=False)
    assert not (tmp_path / "ds" / "tcp-facts-2026-10-08").exists()


def test_the_server_is_version_1_3_and_names_its_five_tools(built):
    # server 1.4 (the owner's go of 2026-12-04, items 7 to 10) moved the version on and added a sixth tool: the pin
    # of the version and of the count is in tests/test_facts_mcp_14.py; the five tools of 1.3 stay, in their order
    b, _ = built
    server = _server()
    assert server.VERSION >= "1.3"
    later = ("tcp_facts_changes",                                                           # server 1.4
             "tcp_flavor_find", "tcp_flavor_compare", "tcp_availability", "tcp_service_map",  # server 1.5
             "tcp_conflicts")                                                               # server 1.6
    assert [t["name"] for t in server.TOOLS if t["name"] not in later] == [
        "tcp_facts_search", "tcp_fact_get", "tcp_service_check", "tcp_price_find", "tcp_calculate"]
    assert [n for n, _ in dataset.MCPB_TOOLS] == [t["name"] for t in server.TOOLS]
    text = (b.folder / "README.md").read_text(encoding="utf-8")
    assert "four tools" not in text
    for t in server.TOOLS:
        assert t["name"] in text, t["name"]
