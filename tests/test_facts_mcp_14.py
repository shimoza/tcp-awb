"""TCP Facts MCP server 1.4 (design note of 2026-12-04, items 7 to 10, the owner's go of that night), on datasets
built from invented facts: four prompts and the files of the dataset as resources, CHANGES.jsonl in every build with
the tool tcp_facts_changes, other names of a service (S3 finds OBS) as data of the build, tcp_service_check with the
facts behind the service, and source lines that leave without the places of the compiler's own machine."""
from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
import zipfile
from datetime import timedelta

import pytest

from awb import cli, kb, kbreview
from awb.tcp import dataset
from tests.test_dataset import RAW, S_ECS, S_IAM, S_OBS, TODAY, live, new, snapshot  # noqa: F401
from tests.test_kb_review import _review, bucket  # noqa: F401  (fixture)
from tests.test_mcp import META, Client

LATER = TODAY + timedelta(days=7)
THIRD = TODAY + timedelta(days=14)
ENV = ("HOME", "PATH", "LANG", "LC_ALL", "TMPDIR")
URI = "tcp-facts://dataset/"
S_OBS_PLAIN = "Object Storage Service (OBS) stores objects of any kind in buckets, reached over HTTPS in eu-de"
S_OBS_NEW = "OBS buckets in eu-de keep object versions only while versioning is on"
S_EVS = "EVS offers ultra-high I/O disks in eu-de"
S_KMS = "KMS keys in eu-de rotate once a year when rotation is on"
INTERNAL_SOURCE = ("live API call on test-00001, eu-de, run r6tj, evidence/recheck-1008/facts.out and state.json "
                   "(two rounds)")


def _server():
    flag = sys.dont_write_bytecode
    try:
        from awb.tcp import tcp_facts_mcp as server
    finally:
        sys.dont_write_bytecode = flag
    return server


def _env(**more: str) -> dict:
    return dict({k: os.environ[k] for k in ENV if k in os.environ}, **more)


def _seed(home) -> dict:
    ids = {"ecs": new(S_ECS, grade="live", source=INTERNAL_SOURCE).id,
           "obs": new(S_OBS, grade="docs", tags=["obs", "storage"]).id,
           "plain": new(S_OBS_PLAIN, grade="contract", tags=["obs"], source="service description, section 3.3.1").id,
           "iam": new(S_IAM, grade="contract", tags=["iam"]).id,
           "evs": new(S_EVS, grade="docs", tags=["evs"]).id}
    snapshot(home, "eu-de", "2026-10-07", [dict(RAW, priceAmount="0.051000 EUR")])
    return ids


@pytest.fixture
def built(home, tmp_path):
    ids = _seed(home)
    return dataset.build(home, out=tmp_path / "ds", today=TODAY, live=False), ids


@pytest.fixture
def two(home, tmp_path):
    """Two releases: the first of TODAY is recorded as released, then a fact is added, one amended and one retired
    and the build of LATER follows."""
    ids = _seed(home)
    ds = tmp_path / "ds"
    first = dataset.build(home, out=ds, today=TODAY, live=False)
    kbreview.record_release(first.folder)
    ids["kms"] = new(S_KMS, grade="docs", tags=["kms"], checked=LATER, today=LATER).id
    kb.amend(ids["obs"], S_OBS_NEW, checked=LATER, today=LATER, force_new=True)
    kb.retire(ids["evs"], "the disk type was renamed", today=LATER)
    second = dataset.build(home, out=ds, today=LATER, live=False)
    return first, second, ids


def _rows(folder) -> tuple[dict, list[dict]]:
    lines = [json.loads(x) for x in (folder / "CHANGES.jsonl").read_text(encoding="utf-8").splitlines()]
    return lines[0], lines[1:]


TABLES = ["flavors.jsonl", "availability.jsonl", "mapping.jsonl"]                              # server 1.5
TABLE_TOOLS = ("tcp_flavor_find", "tcp_flavor_compare", "tcp_availability", "tcp_service_map")   # server 1.5


# --------------------------------------------------------------------------- the server as a whole


def test_the_server_is_version_1_4_with_six_tools_and_the_build_names_them(built):
    # server 1.5 (the tables, items 12 and 11 of the same note) moved the version on and added four tools: the pin
    # of the version and of the count is in tests/test_facts_mcp_15.py; the six tools of 1.4 stay, in their order
    b, _ = built
    server = _server()
    assert server.VERSION >= "1.4"
    assert [t["name"] for t in server.TOOLS if t["name"] not in TABLE_TOOLS + ("tcp_conflicts",)] == [   # 1.6
        "tcp_facts_search", "tcp_fact_get", "tcp_service_check", "tcp_facts_changes", "tcp_price_find",
        "tcp_calculate"]
    assert [n for n, _ in dataset.MCPB_TOOLS] == [t["name"] for t in server.TOOLS]
    text = (b.folder / "README.md").read_text(encoding="utf-8")
    assert "five tools" not in text and "six tools" not in text
    for said in ("Four prompts", "check_requirements", "is_offered", "size_and_price", "what_changed",
                 "Resources, to attach a whole file", "CHANGES.jsonl", "aliases.json", "Objektspeicher find OBS",
                 "it does not say that the two services behave the same"):
        assert said in text, said
    with zipfile.ZipFile(b.folder.parent / (b.folder.name + ".mcpb")) as z:
        names = set(z.namelist())
        m = json.loads(z.read("manifest.json"))
    assert {"CHANGES.jsonl", "aliases.json", "STATS.json", "services.md", "topics/obs.md"} <= names
    assert [t["name"] for t in m["tools"]] == [t["name"] for t in server.TOOLS] and "read-only tools" in \
        m["long_description"]
    assert {"CHANGES.jsonl", "aliases.json"} <= set(dataset.GITHUB_FILES)
    manifest = json.loads((b.folder / "MANIFEST.json").read_text())
    assert {"CHANGES.jsonl", "aliases.json"} <= set(manifest["files"])


def test_the_handshake_names_prompts_and_resources_and_the_instructions_say_unofficial(built):
    b, _ = built
    c = Client("--data", str(b.folder), env=_env())
    try:
        res = c.request("initialize", {"protocolVersion": "2025-06-18"})["result"]
        assert res["capabilities"] == {"tools": {"listChanged": False}, "prompts": {"listChanged": False},
                                       "resources": {"subscribe": False, "listChanged": False}}
        assert res["serverInfo"]["version"] >= "1.4" and "Unofficial" in res["instructions"]
        found = c.request("server/discover", {"_meta": META})["result"]
        assert found["capabilities"] == {"tools": {}, "prompts": {}, "resources": {}}
    finally:
        assert c.close() == 0


# --------------------------------------------------------------------------- item 7: the prompts


def test_the_four_prompts_are_listed_with_their_arguments(built):
    b, _ = built
    c = Client("--data", str(b.folder), env=_env())
    try:
        c.request("initialize", {"protocolVersion": "2025-06-18"})
        listed = c.request("prompts/list")["result"]["prompts"]
        assert [p["name"] for p in listed] == ["check_requirements", "is_offered", "size_and_price", "what_changed"]
        args = {p["name"]: [(a["name"], a["required"]) for a in p["arguments"]] for p in listed}
        assert args == {"check_requirements": [("requirements", True)], "is_offered": [("service", True)],
                        "size_and_price": [("setup", True), ("region", False)],
                        "what_changed": [("since", True), ("topic", False)]}
        for p in listed:
            assert p["title"] and p["description"] and "text" not in p
            assert all(a["description"] for a in p["arguments"])
        modern = c.request("prompts/list", {"_meta": META})["result"]
        assert modern["resultType"] == "complete" and modern["ttlMs"] > 0 and len(modern["prompts"]) == 4
        assert c.request("prompts/list", {"cursor": "x"})["error"]["code"] == -32602
    finally:
        assert c.close() == 0


def test_a_prompt_comes_with_its_arguments_filled_in_and_names_the_tools(built):
    b, _ = built
    c = Client("--data", str(b.folder), env=_env())
    try:
        def text(name, **args):
            got = c.request("prompts/get", {"name": name, "arguments": args})["result"]
            assert len(got["messages"]) == 1 and got["messages"][0]["role"] == "user"
            assert got["messages"][0]["content"]["type"] == "text" and "TCP Facts of 2026-10-08" in got["description"]
            return got["messages"][0]["content"]["text"]

        req = text("check_requirements", requirements="1. S3 compatible storage in eu-de\n2. {since} stays as typed")
        assert "1. S3 compatible storage in eu-de\n2. {since} stays as typed" in req
        assert "tcp_facts_search" in req and "tcp_service_check" in req and "no checked fact covers this" in req
        assert "citation line" in req and "contract matters" in req and "never from memory" in req
        offered = text("is_offered", service="Blob Storage")
        assert "Is this offered on T Cloud Public (TCP): Blob Storage?" in offered and '"alias"' in offered
        price = text("size_and_price", setup="3 VMs with 8 vCPU and 32 GB RAM")
        assert "region eu-de" in price and "3 VMs with 8 vCPU and 32 GB RAM" in price
        assert "tcp_price_find" in price and "tcp_calculate" in price and "never give a price from memory" in price
        assert "region eu-nl" in text("size_and_price", setup="one VM", region="eu-nl")
        changed = text("what_changed", since="2026-09-01")
        assert "since 2026-09-01?" in changed and "since = 2026-09-01." in changed and "tcp_facts_changes" in changed
        narrowed = text("what_changed", since="2026-09-01", topic="ecs")
        assert "since 2026-09-01, topic ecs?" in narrowed and "since = 2026-09-01 and tag = ecs." in narrowed
        assert "{" not in changed and "{" not in price and "{" not in offered
        for params in ({"name": "none"}, {"name": "is_offered"}, {"name": "is_offered", "arguments": {"service": " "}},
                       {"name": "is_offered", "arguments": {"service": "ECS", "more": "x"}},
                       {"name": "is_offered", "arguments": {"service": 5}},
                       {"name": "size_and_price", "arguments": {"setup": "x", "region": "eu-ch2"}},
                       {"name": "what_changed", "arguments": {"since": "last week"}},
                       {"name": "what_changed", "arguments": {"since": "2026-13-45"}}, {}):
            assert c.request("prompts/get", params)["error"]["code"] == -32602, params
    finally:
        assert c.close() == 0


# --------------------------------------------------------------------------- item 8: the resources


def test_the_resources_are_the_services_every_topic_the_statistics_and_the_changelog(built):
    b, _ = built
    topics = sorted(x.name for x in (b.folder / "topics").iterdir())
    assert topics == ["ecs.md", "evs.md", "iam.md", "obs.md"]
    want = ["services.md"] + ["topics/" + t for t in topics] + ["STATS.json", "CHANGES.jsonl", *TABLES]   # 1.5
    c = Client("--data", str(b.folder), env=_env())
    try:
        c.request("initialize", {"protocolVersion": "2025-06-18"})
        listed = c.request("resources/list")["result"]["resources"]
        assert [r["uri"] for r in listed] == [URI + n for n in want] and [r["name"] for r in listed] == want
        mime = {r["name"]: r["mimeType"] for r in listed}
        assert mime["services.md"] == mime["topics/obs.md"] == "text/markdown"
        assert mime["STATS.json"] == "application/json" and mime["CHANGES.jsonl"] == "application/x-ndjson"
        for r in listed:
            assert r["title"] and r["description"] and r["size"] == (b.folder / r["name"]).stat().st_size
            got = c.request("resources/read", {"uri": r["uri"]})["result"]["contents"]
            assert len(got) == 1 and got[0]["uri"] == r["uri"] and got[0]["mimeType"] == r["mimeType"]
            assert got[0]["text"] == (b.folder / r["name"]).read_text(encoding="utf-8"), r["name"]
        assert S_OBS in c.request("resources/read", {"uri": URI + "topics/obs.md"})["result"]["contents"][0]["text"]
        modern = c.request("resources/list", {"_meta": META})["result"]
        assert modern["resultType"] == "complete" and modern["cacheScope"] == "public"
        assert c.request("resources/templates/list")["result"] == {"resourceTemplates": []}
    finally:
        assert c.close() == 0


@pytest.mark.parametrize("uri", [URI + "facts.jsonl", URI + "MANIFEST.json", URI + "topics/../facts.jsonl",
                                 URI + "../../etc/hostname", "file:///etc/hostname", URI + "topics/none.md",
                                 URI + "tcp_facts_mcp.py", "", None, 5])
def test_only_a_listed_resource_is_read(built, uri):
    b, _ = built
    c = Client("--data", str(b.folder), env=_env())
    try:
        got = c.request("resources/read", {"uri": uri})
        assert got["error"]["code"] == -32002 and got["error"]["message"] == "resource not found"
        assert c.request("resources/read", {"uri": URI + "services.md"})["result"]["contents"]     # and goes on
    finally:
        assert c.close() == 0


def test_a_folder_without_the_new_files_lists_what_it_has(built, tmp_path):
    b, ids = built
    old = tmp_path / "old"
    shutil.copytree(b.folder, old)
    for name in ("CHANGES.jsonl", "aliases.json", "STATS.json", *TABLES):      # the tables: server 1.5
        (old / name).unlink()
    shutil.rmtree(old / "topics")
    (old / "topics").mkdir()
    (old / "topics" / "Not A Topic.txt").write_text("x")
    c = Client("--data", str(old), env=_env())
    try:
        assert [r["name"] for r in c.request("resources/list")["result"]["resources"]] == ["services.md"]
        got = c.answer("tcp_facts_changes", since="2026-01-01")
        assert got["count"] == 0 and "holds no changelog" in got["note"]
        assert c.answer("tcp_service_check", name="S3")["offered"] is False        # no alias list, no alias
        assert "aliases" not in c.answer("tcp_facts_search", query="S3")
    finally:
        assert c.close() == 0


# --------------------------------------------------------------------------- item 9: the changelog


def test_the_first_build_has_a_changelog_that_begins_with_it(built):
    b, _ = built
    head, rows = _rows(b.folder)
    assert rows == [] and head["dataset"] == "TCP Facts" and head["date"] == "2026-10-08"
    assert head["since"] == "" and head["releases"] == ["2026-10-08"] and head["count"] == 0
    assert "changelog: 0 added, 0 amended, 0 retired against no release yet" in "\n".join(b.lines)
    c = Client("--data", str(b.folder), env=_env())
    try:
        got = c.answer("tcp_facts_changes", since="2026-01-01")
        assert got["count"] == 0 and got["changes"] == [] and "begins with this release of 2026-10-08" in got["note"]
        assert got["date"] == "2026-10-08" and got["rule"]
    finally:
        assert c.close() == 0


def test_the_changelog_holds_added_amended_and_retired_facts_with_the_old_statement(two):
    first, second, ids = two
    head, rows = _rows(second.folder)
    assert head["date"] == "2026-10-15" and head["since"] == "2026-10-08"
    assert head["releases"] == ["2026-10-08", "2026-10-15"] and head["count"] == 3
    by = {r["change"]: r for r in rows}
    assert set(by) == {"added", "amended", "retired"} and len(rows) == 3
    for r in rows:
        assert r["release"] == "2026-10-15" and r["since"] == "2026-10-08"
    assert by["added"]["id"] == ids["kms"] and by["added"]["statement"] == S_KMS and by["added"]["tags"] == ["kms"]
    assert by["added"]["grade"] == "docs" and by["added"]["level"] and "old_statement" not in by["added"]
    assert by["amended"]["id"] == ids["obs"] and by["amended"]["statement"] == S_OBS_NEW
    assert by["amended"]["old_statement"] == S_OBS and by["amended"]["fields"] == ["statement"]
    assert by["retired"]["id"] == ids["evs"] and by["retired"]["old_statement"] == S_EVS
    assert "statement" not in by["retired"] and by["retired"]["tags"] == ["evs"]
    assert "changelog: 1 added, 1 amended, 1 retired against the release of 2026-10-08" in "\n".join(second.lines)
    # a fact whose source alone changed is not in the changelog: the reader asks what a fact says now
    assert ids["ecs"] not in {r["id"] for r in rows}


def test_the_next_release_carries_the_earlier_changes_on(two, home):
    first, second, ids = two
    kbreview.record_release(second.folder)
    assert (second.folder.parent / "RELEASED-CHANGES.jsonl").read_text() == (second.folder / "CHANGES.jsonl").read_text()
    kb.amend(ids["iam"], "The IAM user quota is 600 per tenant in eu-de, read with GET on the OS-QUOTA endpoint",
             checked=THIRD, today=THIRD, force_new=True)
    third = dataset.build(home, out=second.folder.parent, today=THIRD, live=False)
    head, rows = _rows(third.folder)
    assert head["since"] == "2026-10-08" and head["releases"] == ["2026-10-08", "2026-10-15", "2026-10-22"]
    assert [(r["release"], r["change"]) for r in rows] == [("2026-10-15", "added"), ("2026-10-15", "amended"),
                                                           ("2026-10-15", "retired"), ("2026-10-22", "amended")]
    assert rows[:3] == _rows(second.folder)[1] and rows[3]["old_statement"] == S_IAM
    # the same day built again gives the same file
    again = dataset.build(home, out=second.folder.parent, today=THIRD, live=False, force=True)
    assert (again.folder / "CHANGES.jsonl").read_text() == json.dumps(head, ensure_ascii=False, sort_keys=True) + \
        "\n" + "".join(json.dumps(r, ensure_ascii=False, sort_keys=True) + "\n" for r in rows)


def test_a_release_built_again_on_its_own_day_keeps_its_changelog(two, home):
    first, second, ids = two
    before = (second.folder / "CHANGES.jsonl").read_text(encoding="utf-8")
    kbreview.record_release(second.folder)                     # released, then the same day once more
    dataset.changes_check(second.folder)
    again = dataset.build(home, out=second.folder.parent, today=LATER, live=False, force=True)
    assert (again.folder / "CHANGES.jsonl").read_text(encoding="utf-8") == before
    dataset.changes_check(again.folder)
    old = second.folder.parent / "older"                       # a folder of a build before 1.4 has nothing to check
    shutil.copytree(second.folder, old)
    (old / "CHANGES.jsonl").unlink()
    dataset.changes_check(old)
    assert "CHANGES.jsonl" in dataset.GITHUB_FILES              # the public put refuses it as incomplete


def test_changes_older_than_the_window_leave_the_changelog_and_the_head_says_from_when(two):
    first, second, ids = two
    history = (second.folder / "CHANGES.jsonl").read_text(encoding="utf-8")
    records = dataset.read_facts(second.folder / "facts.jsonl")
    far = "2028-01-10"
    text = dataset.changes_text(far, "2026-10-15", records, history, records)
    head = json.loads(text.splitlines()[0])
    assert head["count"] == 0 and head["since"] == "2026-10-15" and head["releases"] == [far]
    assert dataset.CHANGES_KEEP_DAYS == 400


def test_tcp_facts_changes_answers_since_a_date(two):
    first, second, ids = two
    c = Client("--data", str(second.folder), env=_env())
    try:
        tool = {t["name"]: t for t in c.request("tools/list")["result"]["tools"]}["tcp_facts_changes"]
        assert tool["inputSchema"]["required"] == ["since"] and tool["annotations"]["readOnlyHint"] is True
        got = c.answer("tcp_facts_changes", since="2026-10-08")
        assert got["counts"] == {"added": 1, "amended": 1, "retired": 1} and got["count"] == 3
        assert got["releases"] == ["2026-10-15"] and got["changelog_begins"] == "2026-10-08"
        assert [r["change"] for r in got["changes"]] == ["added", "amended", "retired"]
        amended = got["changes"][1]
        assert amended["old_statement"] == S_OBS and amended["statement"] == S_OBS_NEW
        assert amended["citation"].startswith("(%s, " % ids["obs"]) and amended["citation"].endswith(
            "TCP Facts 2026-10-15)")
        assert "citation" not in got["changes"][2] and "never state it as valid" in got["note"]
        assert got["date"] == "2026-10-15" and got["age_days"] >= 0 and "report_wrong_fact" in got
        # a date before the changelog began is said, never guessed
        early = c.answer("tcp_facts_changes", since="2026-09-01")
        assert early["count"] == 3 and "begins after the release of 2026-10-08" in early["note"]
        assert "between 2026-09-01 and that release is not in this copy" in early["note"]
        none = c.answer("tcp_facts_changes", since="2026-10-15")
        assert none["count"] == 0 and none["changes"] == [] and "no fact was added, amended or retired" in none["note"]
        assert "report_wrong_fact" not in none
        only = c.answer("tcp_facts_changes", since="2026-10-08", change="retired")
        assert [r["id"] for r in only["changes"]] == [ids["evs"]] and only["counts"]["added"] == 1
        tagged = c.answer("tcp_facts_changes", since="2026-10-08", tag="OBS")
        assert [r["id"] for r in tagged["changes"]] == [ids["obs"]] and tagged["counts"] == {
            "added": 0, "amended": 1, "retired": 0}
        for bad in ({"since": "yesterday"}, {"since": "2026-02-30"}, {}, {"since": "2026-10-08", "change": "moved"}):
            assert c.request("tools/call", {"name": "tcp_facts_changes", "arguments": bad})["error"]["code"] == -32602
        late = c.request("tools/call", {"name": "tcp_facts_changes", "arguments": {"since": "2026-02-30"},
                                        "_meta": META})["result"]
        assert late["isError"] is True and "must be a date" in late["content"][0]["text"]
    finally:
        assert c.close() == 0


def test_more_changes_than_the_tool_shows_are_counted_and_said(two, tmp_path):
    first, second, ids = two
    folder = tmp_path / "many"
    shutil.copytree(second.folder, folder)
    head, rows = _rows(folder)
    more = [dict(rows[0], id="KB-%04d" % i, statement="An invented fact %d" % i) for i in range(60)]
    (folder / "CHANGES.jsonl").write_text("".join(json.dumps(r) + "\n" for r in [head] + rows + more))
    c = Client("--data", str(folder), env=_env())
    try:
        got = c.answer("tcp_facts_changes", since="2026-10-08")
        assert got["count"] == 63 and len(got["changes"]) == _server().MAX_CHANGES == 50
        assert got["counts"]["added"] == 61 and "13 more changes are not shown" in got["note"]
        assert URI + "CHANGES.jsonl" in got["note"]
    finally:
        assert c.close() == 0


def test_a_put_refuses_a_changelog_that_is_not_the_one_of_the_release(home, tmp_path, bucket, capsys, live):
    ids = _seed(home)
    ds = tmp_path / "ds"
    dataset.build(home, out=ds, today=TODAY)
    _review(ds, capsys)
    assert cli.main(["dataset", "put", "--out", str(ds)]) == 0
    capsys.readouterr()
    assert (ds / "RELEASED-CHANGES.jsonl").read_text() == (ds / "tcp-facts-2026-10-08" / "CHANGES.jsonl").read_text()
    kb.amend(ids["obs"], S_OBS_NEW, checked=LATER, today=LATER, force_new=True)
    second = dataset.build(home, out=ds, today=LATER)
    good = (second.folder / "CHANGES.jsonl").read_text()
    head, rows = _rows(second.folder)
    assert [r["change"] for r in rows] == ["amended"]
    (second.folder / "CHANGES.jsonl").write_text(json.dumps(dict(head, count=0), sort_keys=True) + "\n")   # hidden
    _review(ds, capsys)
    assert cli.main(["dataset", "put", "--out", str(ds)]) == 1
    err = capsys.readouterr().err
    assert "CHANGES.jsonl of 2026-10-15 is not what the last release and the facts give" in err
    assert kbreview.released(ds)[0] == "2026-10-08" and not [k for k in bucket.objects if "2026-10-15" in k]
    (second.folder / "CHANGES.jsonl").write_text(good)
    with pytest.raises(dataset.DatasetError, match="is not what the last release"):       # the zip holds the other one
        (second.folder / "CHANGES.jsonl").write_text(good.replace(S_OBS, "Another old statement"))
        dataset.changes_check(second.folder)
    (second.folder / "CHANGES.jsonl").write_text(good)
    dataset.changes_check(second.folder)
    (ds / "RELEASED-CHANGES.jsonl").chmod(0o666)
    with pytest.raises(dataset.DatasetError, match="RELEASED-CHANGES.jsonl beside the folders is not yours alone"):
        dataset.changes_check(second.folder)


# --------------------------------------------------------------------------- item 10: other names


def test_the_build_writes_the_other_names_of_orderable_services(built):
    b, _ = built
    data = json.loads((b.folder / "aliases.json").read_text(encoding="utf-8"))
    assert data["dataset"] == "TCP Facts" and data["date"] == "2026-10-08" and "pointer for the search" in data["note"]
    rows = {(r["alias"], r["origin"]): r for r in data["aliases"]}
    s3 = rows[("S3", "AWS")]
    assert s3 == {"alias": "S3", "origin": "AWS", "service": "Object Storage Service (OBS)", "lookup": "OBS",
                  "search": "OBS"}
    assert rows[("Blob Storage", "Azure")]["lookup"] == "OBS" and rows[("Objektspeicher", "German")]["lookup"] == "OBS"
    assert rows[("EC2", "AWS")]["service"] == "Elastic Cloud Server (ECS)" and rows[("AKS", "Azure")]["lookup"] == "CCE"
    assert {r["origin"] for r in data["aliases"]} == {"AWS", "Azure", "German", "common"}
    assert len({(r["alias"].lower(), r["lookup"]) for r in data["aliases"]}) == len(data["aliases"]) > 100
    catalog = dataset.offered.load()
    taken = {dataset.offered.key(f) for s in catalog.services for f in s.forms()}
    for r in data["aliases"]:
        assert dataset.offered.key(r["alias"]) not in taken, r["alias"]            # a TCP name is never an alias
        assert catalog.find(r["lookup"]), r["lookup"]
    assert "other names of services" in "\n".join(b.lines)


def test_an_alias_of_a_service_that_is_not_orderable_or_of_a_tcp_name_is_left_out(home, tmp_path, monkeypatch):
    _seed(home)
    source = tmp_path / "aliases.tsv"
    source.write_text("# test\nS3\tAWS\tOBS\nGlacier\tAWS\ta service nobody offers\nECS\tAWS\tCCE\n"
                      "Elastic Load Balancing\tAWS\tELB\nS3\tAWS\tOBS\nSchlüsselverwaltung\tGerman\tKMS\ttresor\n",
                      encoding="utf-8")
    monkeypatch.setattr(dataset, "ALIASES_SOURCE", source)
    b = dataset.build(home, out=tmp_path / "ds", today=TODAY, live=False)
    rows = json.loads((b.folder / "aliases.json").read_text(encoding="utf-8"))["aliases"]
    assert [(r["alias"], r["lookup"], r["search"]) for r in rows] == [("S3", "OBS", "OBS"),
                                                                    ("Schlüsselverwaltung", "KMS", "tresor")]
    assert "2 other names of services (4 lines left out)" in "\n".join(b.lines)
    for bad in ("S3\tAWS\n", "S3\tGCP\tOBS\n", "S3\tAWS\tOBS\tobs\textra\n", "\tAWS\tOBS\n"):
        source.write_text(bad, encoding="utf-8")
        with pytest.raises(dataset.DatasetError, match="the list of other service names is malformed"):
            dataset.build(home, out=tmp_path / "bad", today=TODAY, live=False)
        assert not (tmp_path / "bad" / "tcp-facts-2026-10-08").exists()


def test_a_search_for_s3_finds_the_obs_facts_before_the_flavor_family(built):
    b, ids = built
    c = Client("--data", str(b.folder), env=_env())
    try:
        got = c.answer("tcp_facts_search", query="S3")
        found = [f["id"] for f in got["facts"]]
        assert set(found[:2]) == {ids["obs"], ids["plain"]} and found[2] == ids["ecs"]      # s3.large.2 comes after
        assert got["aliases"] == [{"alias": "S3", "origin": "AWS", "service": "Object Storage Service (OBS)"}]
        assert "S3 (a name of AWS, on TCP: Object Storage Service (OBS))" in got["alias_note"]
        assert "not a statement that the two services behave the same" in got["alias_note"]
        for query in ("Amazon S3 versioning", "AWS S3", "Azure Blob Storage versions", "Objektspeicher",
                      "does the simple storage service keep versions?", "blob storage"):
            hit = c.answer("tcp_facts_search", query=query)
            assert hit["facts"][0]["id"] in (ids["obs"], ids["plain"]), query
            assert hit["aliases"][0]["service"] == "Object Storage Service (OBS)", query
        german = c.answer("tcp_facts_search", query="Schlüsselverwaltung Rotation")
        assert german["aliases"][0] == {"alias": "Schlüsselverwaltung", "origin": "German",
                                        "service": "Key Management Service (KMS)"}
        assert c.answer("tcp_facts_search", query="Schluesselverwaltung")["aliases"] == german["aliases"]
        plain = c.answer("tcp_facts_search", query="iam user quota")
        assert "aliases" not in plain and plain["facts"][0]["id"] == ids["iam"]
        assert "aliases" not in c.answer("tcp_facts_search", query="OBS versioning")       # the TCP name is no alias
    finally:
        assert c.close() == 0


def test_the_rank_puts_the_service_of_an_alias_first_and_stays_as_it_was_without_one():
    server = _server()
    facts = [{"id": "KB-0001", "statement": "ECS flavor s3.large.2 is offered in eu-de", "tags": ["ecs"],
              "checked": "2026-10-08"},
             {"id": "KB-0002", "statement": "Buckets keep object versions", "tags": ["obs"], "checked": "2026-10-01"},
             {"id": "KB-0003", "statement": "The IAM user quota is 500", "tags": ["iam"], "checked": "2026-10-08"}]
    assert [f["id"] for _, f in server.rank("S3", facts)] == ["KB-0001"]
    assert [f["id"] for _, f in server.rank("S3", facts, ("OBS",))] == ["KB-0002", "KB-0001"]
    assert [f["id"] for _, f in server.rank("", facts, ("OBS",))] == ["KB-0002"]
    assert server.rank("quota", facts, ()) == server.rank("quota", facts)
    assert server.alias_key("Schlüsselverwaltung") == server.alias_key("schluesselverwaltung")


def test_service_check_answers_an_alias_with_the_tcp_service_and_its_facts(built):
    b, ids = built
    c = Client("--data", str(b.folder), env=_env())
    try:
        for name, origin in (("S3", "a name of AWS"), ("Amazon S3", "a name of AWS"), ("aws s3", "a name of AWS"),
                             ("Blob Storage", "a name of Azure"), ("Azure Blob Storage", "a name of Azure"),
                             ("Objektspeicher", "a German term"), ("object storage", "a common term")):
            got = c.answer("tcp_service_check", name=name)
            assert got["offered"] == "alias", name
            assert len(got["services"]) == 1 and got["services"][0].startswith("3.3.1 Object Storage Service"), name
            assert "%s is %s, not the name of a TCP service" % (name, origin) in got["note"], name
            assert "Object Storage Service (OBS)" in got["note"] and "behave the same" in got["note"], name
            assert got["alias"][0]["service"] == "Object Storage Service (OBS)", name
            assert {f["id"] for f in got["facts"]} == {ids["obs"], ids["plain"]} and got["facts_count"] == 2, name
        vault = c.answer("tcp_service_check", name="Key Vault")                  # one alias of two services
        assert vault["offered"] == "alias" and len(vault["services"]) == 2
        assert {s.split(" ", 1)[0] for s in vault["services"]} == {"3.9.2", "3.9.9"}
        assert "Key Management Service (KMS) or Cloud Secret Management Service (CSMS)" in vault["note"]
        # the answers of before stay: a TCP name, a near name, a name nobody knows
        assert c.answer("tcp_service_check", name="load balancer")["offered"] == "unclear"
        assert c.answer("tcp_service_check", name="quantum annealer")["offered"] is False
        assert c.answer("tcp_service_check", name="BMS")["offered"] is False
    finally:
        assert c.close() == 0


def test_service_check_answers_an_offered_service_with_the_facts_behind_it(built):
    b, ids = built
    rows = {r["id"]: r for r in dataset.read_facts(b.folder / "facts.jsonl")}
    c = Client("--data", str(b.folder), env=_env())
    try:
        got = c.answer("tcp_service_check", name="OBS")
        assert got["offered"] is True and got["facts_count"] == 2
        assert [f["id"] for f in got["facts"]] == sorted(
            (ids["obs"], ids["plain"]), key=lambda i: (-int(rows[i]["level"][1]), i))     # the higher level first
        for f in got["facts"]:
            assert f["statement"] == rows[f["id"]]["statement"] and f["source"] == rows[f["id"]]["source"]
            assert f["citation"].startswith("(%s, %s " % (f["id"], f["level"])) and f["citation"].endswith(
                "TCP Facts 2026-10-08)")
        assert "citation" in got["cite"] and "highest validation level first" in got["facts_note"]
        full = c.answer("tcp_service_check", name="Object Storage Service")
        assert full["facts"] == got["facts"]
        ecs = c.answer("tcp_service_check", name="ECS")
        assert [f["id"] for f in ecs["facts"]] == [ids["ecs"]]
        none = c.answer("tcp_service_check", name="Cloud Trace Service")
        assert none["offered"] is True and none["facts"] == [] and none["facts_count"] == 0
        assert "no checked fact names this service yet" in none["facts_note"] and "cite" not in none
        gone = c.answer("tcp_service_check", name="BMS")
        assert "facts" not in gone and "facts" not in c.answer("tcp_service_check", name="load balancer")
    finally:
        assert c.close() == 0


def test_no_more_than_ten_facts_behind_a_service_are_returned(home, tmp_path):
    _seed(home)
    for i in range(12):
        new("OBS bucket rule number %d of the invented list holds in eu-de" % i, grade="docs", tags=["obs"],
            force_new=True)
    b = dataset.build(home, out=tmp_path / "ds", today=TODAY, live=False)
    c = Client("--data", str(b.folder), env=_env())
    try:
        got = c.answer("tcp_service_check", name="OBS")
        assert got["facts_count"] == 14 and len(got["facts"]) == 10 and "4 more with tcp_facts_search" in \
            got["facts_note"]
    finally:
        assert c.close() == 0


# --------------------------------------------------------------------------- sources in their public form


@pytest.mark.parametrize("source,grade,public", [
    ("live call on a TCP test tenant, 2026-12-04, run r6tj, evidence/recheck-1204/facts4.out (standard cluster)",
     "live", "live call on a TCP test tenant, 2026-12-04 (standard cluster)"),
    ("live API calls on a TCP test tenant eu-de, lab run run-20261125-072838-meh3, evidence/lab-2026-11-25",
     "live", "live API calls on a TCP test tenant eu-de, lab run, 2026-10-08"),
    ("getConsoleOutput of three probe ECS, evidence/recheck-1204/chain-console.txt, le-console.txt, facts2.txt",
     "live", "getConsoleOutput of three probe ECS, 2026-10-08"),
    ("live call, 2026-12-04, evidence/recheck-1204/sysp-console.txt and sysp-summary.md (two equal rounds)",
     "live", "live call, 2026-12-04 (two equal rounds)"),
    ("live calls, eu-de, 2026-10-28, full log in notes/pastes/2026-10-28-gaps-full.txt",
     "live", "live calls, eu-de, 2026-10-28"),
    ("vendor pages, fetched 2026-11-16 13:52 UTC (notes/docs-2026-11-16/)", "docs",
     "vendor pages, fetched 2026-11-16 13:52 UTC"),
    ("service description, section 6.1.1 (mirror /srv/tcp-mirrors/service-description/2026-10-09, lines 28-29)",
     "contract", "service description, section 6.1.1 (mirror of 2026-10-09, lines 28-29)"),
    ("evidence/waf-verify/grp.out, console-ggout.txt.gz, grp-term.sh", "live",
     "live call on a TCP test tenant, 2026-10-08"),
    ("runs/run-20261125-072838-meh3/out.json", "docs", "checked 2026-10-08"),
    ("live test, see ~/tcp-ab12/runs/run-1/out.json", "live", "live test, 2026-10-08"),
    ("measured, output in /home/someone/work/out.txt and err.txt, 2026-10-02", "live", "measured, 2026-10-02"),
    ("note of the intake, input/F-JCNV.md; install guide 20.0", "docs", "note of the intake; install guide 20.0"),
])
def test_a_source_leaves_without_the_places_of_the_compilers_machine(source, grade, public):
    assert dataset.internal_left(source)
    got = dataset.public_source(source, grade, "2026-10-08")
    assert got == public and not dataset.internal_left(got)


@pytest.mark.parametrize("source", [
    "docs mirror, object-storage-service/umn/source/obs_console_operation_guide/overview.rst , section 2",
    "GET /v3.0/OS-QUOTA/projects/{project_id} on a TCP test tenant, eu-de, 2026-11-10",
    "otcextensions 0.32.29 package, read 2026-09-25: the service list in sdk/__init__.py and sdk/drs/v3",
    "OpenStack Nova repository, branch master, nova/virt/libvirt/blockinfo.py, read 2026-10-09",
    "the guest log /var/log/cloud-init.log and /etc/network/interfaces, 2026-10-01",
    "live check from the internet with testssl.sh against an ELB, run 2 of 3, input/output of both rounds",
    "https://docs.example.invalid/notes/evidence/page.html, read 2026-10-01"])
def test_a_public_path_in_a_source_stays_as_it_is(source):
    assert not dataset.internal_left(source) and dataset.public_source(source, "docs", "2026-10-08") == source


def test_the_build_cleans_the_sources_and_no_file_holds_an_internal_path(built):
    b, ids = built
    rows = {r["id"]: r for r in dataset.read_facts(b.folder / "facts.jsonl")}
    assert rows[ids["ecs"]]["source"] == "live API call on a TCP test tenant, eu-de (two rounds), 2026-10-08"
    assert rows[ids["obs"]]["source"] == "docs mirror, user guide"                 # untouched
    with zipfile.ZipFile(b.zip) as z:
        for name in z.namelist():
            if name.endswith((".md", ".jsonl", ".json", ".py", ".toml", ".yml")):
                text = z.read(name).decode("utf-8")
                assert not dataset.internal_left(text), name
                assert "evidence/" not in text and "r6tj" not in text, name
    c = Client("--data", str(b.folder), env=_env())
    try:
        assert c.answer("tcp_fact_get", id=ids["ecs"])["source"] == rows[ids["ecs"]]["source"]
    finally:
        assert c.close() == 0


def test_a_tried_line_is_cleaned_too(home, tmp_path):
    _seed(home)
    e = new("TCP does not offer a quantum annealer in eu-de", grade="live", tags=["other"], source="live call",
            tried=["GET /v1/annealers answered 404, evidence/recheck-1008/a.out", "the service list names none"])
    b = dataset.build(home, out=tmp_path / "ds", today=TODAY, live=False)
    row = {r["id"]: r for r in dataset.read_facts(b.folder / "facts.jsonl")}[e.id]
    assert row["tried"] == ["GET /v1/annealers answered 404", "the service list names none"]


@pytest.mark.parametrize("field,value", [("statement", "The proof of the ECS fact lies in evidence/recheck-1008/a.out"),
                                         ("statement", "The log is kept under /home/someone/logs on the host"),
                                         ("scope", "tcp-ab12/notes")])
def test_an_internal_path_in_a_field_that_is_not_rewritten_refuses_the_build(home, tmp_path, monkeypatch, field,
                                                                           value):
    ids = _seed(home)
    knowledge = dataset._knowledge

    def planted(p, today):
        records, left, blocks = knowledge(p, today)
        next(r for r in records if r["id"] == ids["iam"])[field] = value
        return records, left, blocks

    monkeypatch.setattr(dataset, "_knowledge", planted)
    with pytest.raises(dataset.DatasetError) as err:
        dataset.build(home, out=tmp_path / "ds", today=TODAY, live=False)
    assert str(err.value) == ("the %s of %s names an internal path (a folder of evidence, a run, a home or project "
                              "folder); fix the entry, nothing was built" % (field, ids["iam"]))
    assert value not in str(err.value) and not (tmp_path / "ds" / "tcp-facts-2026-10-08").exists()


def test_an_internal_path_in_any_text_of_the_folder_refuses_the_build(home, tmp_path, monkeypatch):
    _seed(home)
    header = dataset.header
    monkeypatch.setattr(dataset, "header", lambda *a: header(*a) + "<!-- see runs/run-20261008-101010-ab12 -->\n")
    with pytest.raises(dataset.DatasetError, match="an internal path was left in "):
        dataset.build(home, out=tmp_path / "ds", today=TODAY, live=False)
    assert not (tmp_path / "ds" / "tcp-facts-2026-10-08").exists()


def test_a_cleaning_that_no_longer_cleans_refuses_every_build(home, tmp_path, monkeypatch):
    _seed(home)
    monkeypatch.setattr(dataset, "_INTERNAL_RULES", ())
    with pytest.raises(dataset.DatasetError, match="the rewrite of internal paths failed its own test"):
        dataset.build(home, out=tmp_path / "ds", today=TODAY, live=False)


def test_the_old_statement_of_the_changelog_is_cleaned_as_well(home, tmp_path):
    ids = _seed(home)
    ds = tmp_path / "ds"
    first = dataset.build(home, out=ds, today=TODAY, live=False)
    kbreview.record_release(first.folder)
    released = ds / "RELEASED.jsonl"                 # a release of before the cleaning held such a statement
    text = released.read_text(encoding="utf-8").replace(S_EVS, S_EVS + ", proof in evidence/old/x.out")
    released.unlink()
    released.write_text(text, encoding="utf-8")
    released.chmod(0o644)
    kb.retire(ids["evs"], "the disk type was renamed", today=LATER)
    second = dataset.build(home, out=ds, today=LATER, live=False)
    _, rows = _rows(second.folder)
    assert [(r["change"], r["old_statement"]) for r in rows if r["id"] == ids["evs"]] == [("retired", S_EVS)]


# --------------------------------------------------------------------------- the package


def test_the_installed_package_serves_prompts_resources_aliases_and_changes(two, tmp_path):
    first, second, ids = two
    project = tmp_path / "project"
    shutil.copytree(second.folder, project)
    toml = (project / "pyproject.toml").read_text(encoding="utf-8")
    # server 1.5 added the three tables to the line: the pin of the whole line is in tests/test_facts_mcp_15.py
    assert 'tcp_facts = ["facts.jsonl", "services.md", "topics/*.md", "STATS.json", "CHANGES.jsonl", "aliases.json"' \
        in toml
    res = subprocess.run([sys.executable, "-m", "pip", "wheel", "--no-build-isolation", "--no-index", "--no-deps",
                          "-q", "-w", str(tmp_path / "wheels"), str(project)], capture_output=True, text=True,
                         timeout=100, cwd=tmp_path, env=_env())
    assert res.returncode == 0, res.stderr[-2000:]
    wheel, = (tmp_path / "wheels").glob("tcp_facts_mcp-2026.10.15-*.whl")
    site = tmp_path / "site"
    with zipfile.ZipFile(wheel) as z:
        names = set(z.namelist())
        assert {"tcp_facts/tcp_facts_mcp.py", "tcp_facts/facts.jsonl", "tcp_facts/services.md", "tcp_facts/STATS.json",
                "tcp_facts/CHANGES.jsonl", "tcp_facts/aliases.json", "tcp_facts/topics/obs.md",
                "tcp_facts/topics/kms.md"} <= names
        z.extractall(site)
    elsewhere = tmp_path / "elsewhere"
    elsewhere.mkdir()
    run = "import sys; from tcp_facts.tcp_facts_mcp import main; sys.exit(main())"     # what the command runs
    asks = [{"jsonrpc": "2.0", "id": 1, "method": "prompts/list"},
            {"jsonrpc": "2.0", "id": 2, "method": "resources/list"},
            {"jsonrpc": "2.0", "id": 3, "method": "tools/call",
             "params": {"name": "tcp_service_check", "arguments": {"name": "S3"}}},
            {"jsonrpc": "2.0", "id": 4, "method": "tools/call",
             "params": {"name": "tcp_facts_changes", "arguments": {"since": "2026-10-08"}}},
            {"jsonrpc": "2.0", "id": 5, "method": "resources/read", "params": {"uri": URI + "topics/kms.md"}}]
    out = subprocess.run([sys.executable, "-c", run], input="".join(json.dumps(a) + "\n" for a in asks),
                         capture_output=True, text=True, timeout=30, cwd=elsewhere, env=_env(PYTHONPATH=str(site)))
    assert out.returncode == 0, out.stderr
    got = [json.loads(line)["result"] for line in out.stdout.splitlines()]
    assert len(got[0]["prompts"]) == 4
    assert [r["name"] for r in got[1]["resources"]] == ["services.md", "topics/ecs.md", "topics/iam.md",
                                                        "topics/kms.md", "topics/obs.md", "STATS.json", "CHANGES.jsonl",
                                                        *TABLES]                # the tables: server 1.5
    alias = json.loads(got[2]["content"][0]["text"])
    assert alias["offered"] == "alias" and alias["facts_count"] == 2 and alias["date"] == "2026-10-15"
    changed = json.loads(got[3]["content"][0]["text"])
    assert changed["counts"] == {"added": 1, "amended": 1, "retired": 1}
    assert S_KMS in got[4]["contents"][0]["text"]
    assert sorted(x.name for x in elsewhere.iterdir()) == []                       # nothing written


# --------------------------------------------------------------------------- the words a search finds


def test_the_readme_the_bundle_and_the_package_say_t_cloud_public_mcp_server(built):
    b, _ = built
    lines = (b.folder / "README.md").read_text(encoding="utf-8").splitlines()
    assert lines[0] == '<h1 align="center">TCP Facts: unofficial T Cloud Public MCP server</h1>'
    assert lines[2] == (
        "TCP Facts is an unofficial T Cloud Public (TCP) MCP server. Ask your own assistant about TCP and get answers "
        "from %d checked facts, each with its source, its check date and a validation level. It runs on your "
        "machine, reads only its own files, needs no key and opens no network connection unless you switch on live "
        "prices or the update check. Works with %s, %s, VS Code and any other MCP client. Dataset of 2026-10-08, a "
        "new one about every week." % (b.facts, " ".join(("Claude", "Desktop")), " ".join(("Claude", "Code"))))
    assert lines[4] == dataset.DISCLAIMER
    toml = (b.folder / "pyproject.toml").read_text(encoding="utf-8")
    assert 'description = "TCP Facts: unofficial T Cloud Public (TCP) MCP server with checked facts' in toml
    assert 'keywords = ["tcp", "t-cloud-public", "mcp", "mcp-server", "facts"]' in toml
    with zipfile.ZipFile(b.folder.parent / (b.folder.name + ".mcpb")) as z:
        m = json.loads(z.read("manifest.json"))
    assert m["description"].startswith("Unofficial T Cloud Public (TCP) MCP server: %d checked facts" % b.facts)
    assert m["keywords"] == ["tcp", "t-cloud-public", "mcp", "mcp-server", "facts"]
    assert dataset.PRODUCT == "TCP Facts MCP server" and dataset.NAME == "TCP Facts"
