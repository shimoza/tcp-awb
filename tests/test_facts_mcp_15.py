"""TCP Facts MCP server 1.5 (design note of 2026-12-04, items 12 and 11): the tables flavors.jsonl, availability.jsonl
and mapping.jsonl in every build and the four tools that answer from their rows, on datasets built from invented
facts. The hand-kept rows of rules/ cite facts of the real knowledge base, so a build from invented facts leaves
them out; the tests that need such a row hand the build one that cites an invented fact."""
from __future__ import annotations

import json
import os
import sys
import zipfile
from pathlib import Path

import pytest

from awb.tcp import dataset, factsflavors, factsmapping
from tests.test_dataset import RAW, S_ECS, S_IAM, S_OBS, TODAY, new, snapshot
from tests.test_mcp import META, Client

ENV = ("HOME", "PATH", "LANG", "LC_ALL", "TMPDIR")
URI = "tcp-facts://dataset/"
ROOT = Path(__file__).resolve().parents[1]
TABLES = ("flavors.jsonl", "availability.jsonl", "mapping.jsonl")
TOOLS = ["tcp_facts_search", "tcp_fact_get", "tcp_service_check", "tcp_facts_changes", "tcp_flavor_find",
         "tcp_flavor_compare", "tcp_availability", "tcp_service_map", "tcp_price_find", "tcp_calculate"]
S_OBS_GONE = "Object Storage Service (OBS) answered HTTP 404 on its eu-nl endpoint in a planted test"
S_OBS_API = "Object Storage Service (OBS) accepted 25 of 27 planted S3 calls in eu-de"
MAP_NOTE = "Object storage with an S3-compatible API"


def _server():
    flag = sys.dont_write_bytecode
    try:
        from awb.tcp import tcp_facts_mcp as server
    finally:
        sys.dont_write_bytecode = flag
    return server


def _env(**more: str) -> dict:
    return dict({k: os.environ[k] for k in ENV if k in os.environ}, **more)


def _records() -> list[dict]:
    big = dict(RAW, id="OTC_ECS_S3XL4", opiFlavour="s3.xlarge.4", productName="s3.xlarge.4 linux", vCpu="4",
               ram="16 GiB")
    gpu = dict(RAW, id="OTC_GPU_PI2", productIdParameter="gpu", productId="GPU", opiFlavour="pi2.2xlarge.4",
               productName="pi2.2xlarge.4 linux", vCpu="8", ram="32 GiB", additionalText="1 x T4 GPU")
    return [dict(RAW, priceAmount="0.051000 EUR"), big, gpu]


def _seed(home) -> dict:
    ids = {"ecs": new(S_ECS, grade="live", source="live API call, eu-de").id,
           "obs": new(S_OBS, grade="docs", tags=["obs", "storage"]).id,
           "gone": new(S_OBS_GONE, grade="live", tags=["obs"], source="live API call, eu-nl").id,
           "api": new(S_OBS_API, grade="live", tags=["obs"], source="live API call, eu-de").id,
           "iam": new(S_IAM, grade="contract", tags=["iam"]).id}
    snapshot(home, "eu-de", "2026-10-07", _records())
    return ids


@pytest.fixture
def plain(home, tmp_path):
    """A build with the hand-kept rows of the repository: none of them holds against invented facts."""
    ids = _seed(home)
    return dataset.build(home, out=tmp_path / "ds", today=TODAY, live=False), ids


@pytest.fixture
def built(home, tmp_path, monkeypatch):
    """A build whose hand-kept rows cite the invented facts: one regional no and two mapping rows."""
    ids = _seed(home)
    monkeypatch.setattr(factsflavors, "read_curated", lambda: [
        {"service": "OBS", "region": "eu-nl", "offered": "no", "facts": [ids["gone"]], "note": "404 on the endpoint"}])
    monkeypatch.setattr(factsmapping, "read_seed", lambda: [
        {"cloud": "aws", "service": "Amazon S3", "names": ["S3"], "tcp": ["Object Storage Service"], "fit": "same",
         "note": MAP_NOTE, "gap": "", "facts": [ids["api"], ids["obs"]], "families": [], "line": 1},
        {"cloud": "azure", "service": "Azure Blob Storage", "names": ["Blob"], "tcp": ["OBS"], "fit": "close",
         "note": MAP_NOTE, "gap": "no Blob API (%s)" % ids["obs"], "facts": [ids["obs"]], "families": [], "line": 2},
        {"cloud": "aws", "service": "Amazon planted flow", "names": [], "tcp": [], "fit": "none",
         "note": "no counterpart", "gap": "", "facts": ["KB-ZZZZ"], "families": [], "line": 3}])
    return dataset.build(home, out=tmp_path / "ds", today=TODAY, live=False), ids


@pytest.fixture
def client(built):
    b, ids = built
    c = Client("--data", str(b.folder), env=_env())
    yield c, b, ids
    assert c.close() == 0


def _table(folder, name) -> tuple[dict, list[dict]]:
    lines = [json.loads(x) for x in (folder / name).read_text(encoding="utf-8").splitlines()]
    return lines[0], lines[1:]


# --------------------------------------------------------------------------- the server and the build as a whole


def test_the_server_is_version_1_5_with_ten_tools_and_the_build_names_them(plain):
    # server 1.6 (conflicting facts, the steering decision of 2026-12-09) moved the version on and added
    # tcp_conflicts: the pin of the version and of the count is in tests/test_facts_mcp_16.py; the ten tools of 1.5
    # stay, in their order
    b, _ = plain
    server = _server()
    assert server.VERSION >= "1.5"
    assert [t["name"] for t in server.TOOLS if t["name"] in TOOLS] == TOOLS
    assert [n for n, _ in dataset.MCPB_TOOLS] == [t["name"] for t in server.TOOLS]
    assert all(t["annotations"]["readOnlyHint"] and not t["annotations"]["openWorldHint"] for t in server.TOOLS)
    text = (b.folder / "README.md").read_text(encoding="utf-8")
    assert "ten tools" not in text and "six tools" not in text
    for said in TOOLS + list(TABLES) + ["never a guess", "priced, not that it can be ordered",
                                        "A mapping is a judgement, not a promise"]:
        assert said in text, said
    with zipfile.ZipFile(b.folder.parent / (b.folder.name + ".mcpb")) as z:
        names = set(z.namelist())
        m = json.loads(z.read("manifest.json"))
    assert set(TABLES) <= names
    assert [t["name"] for t in m["tools"]] == [t["name"] for t in server.TOOLS] and "read-only tools" in \
        m["long_description"]
    with zipfile.ZipFile(b.zip) as z:
        assert {"%s/%s" % (b.folder.name, t) for t in TABLES} <= set(z.namelist())
    assert set(TABLES) <= set(dataset.GITHUB_FILES) and dataset.TABLE_FILES == TABLES
    manifest = json.loads((b.folder / "MANIFEST.json").read_text())
    assert set(TABLES) <= set(manifest["files"])
    package_data = [x for x in (b.folder / "pyproject.toml").read_text(encoding="utf-8").splitlines()
                    if x.startswith("tcp_facts = [")][0]
    assert package_data == ('tcp_facts = ["facts.jsonl", "services.md", "topics/*.md", "STATS.json", "CHANGES.jsonl", '
                            '"aliases.json", "flavors.jsonl", "availability.jsonl", "mapping.jsonl"]')
    for doc in ("PROMPT.md",):
        assert all(t in (b.folder / doc).read_text(encoding="utf-8") for t in TABLES)


def test_the_query_parts_of_the_server_are_the_ones_of_the_build():
    server = (ROOT / "awb" / "tcp" / "tcp_facts_mcp.py").read_text(encoding="utf-8")
    end = "# ---- end of the query part ----"
    copies = [part[:part.index(end)] for part in server.split("# ---- query part")[1:]]
    assert len(copies) == 2
    for copy, module in zip(copies, ("factsflavors.py", "factsmapping.py")):
        text = (ROOT / "awb" / "tcp" / module).read_text(encoding="utf-8")
        assert copy == text[text.index("# ---- query part") + len("# ---- query part"):text.index(end)], module
    assert "import awb" not in server and "from awb" not in server


def test_a_build_writes_the_three_tables_with_their_counts(plain):
    b, ids = plain
    head, rows = _table(b.folder, "flavors.jsonl")
    assert (head["table"], head["date"], head["count"]) == ("flavors", TODAY.isoformat(), 3) and len(rows) == 3
    small = [r for r in rows if r["flavor"] == "s3.large.2"][0]
    assert (small["vcpu"], small["ram_gib"], small["region"], small["basis"]) == (2, 4, "eu-de", "price list")
    assert small["facts"] == [ids["ecs"]] and "0.051" not in json.dumps(rows) and "EUR" not in json.dumps(rows)
    assert [r["gpu"] for r in rows if r["flavor"] == "pi2.2xlarge.4"] == ["1 x T4 GPU"]
    head, rows = _table(b.folder, "availability.jsonl")
    assert head["table"] == "availability" and head["count"] == len(rows) > 50
    ecs = {r["region"]: r for r in rows if r["service"] == "Elastic Cloud Server"}
    assert set(ecs) == {"*", "eu-de"} and ecs["eu-de"]["basis"] == "service description and price list"
    assert {r["region"] for r in rows if r["service"] == "Object Storage Service"} == {"*"}
    head, rows = _table(b.folder, "mapping.jsonl")
    assert (head["table"], head["count"], rows) == ("mapping", 0, [])      # no hand-kept row holds on invented facts
    st = json.loads((b.folder / "STATS.json").read_text(encoding="utf-8"))
    assert st["flavors_rows"] == {"value": 3, "counted_by": "jq -s 'map(select(.row)) | length' flavors.jsonl"}
    assert st["availability_rows"]["value"] == len(_table(b.folder, "availability.jsonl")[1])
    assert st["mapping_rows"]["value"] == 0 and "mapping.jsonl" in st["mapping_rows"]["counted_by"]
    said = "\n".join(b.lines)
    assert "tables: flavors: 3 rows (price list 3), 0 with zone states, 1 with facts" in said
    assert "tables: mapping: 0 rows" in said and "no fact of the dataset %d" % len(factsmapping.read_seed()) in said


def test_a_build_takes_the_newest_captured_flavor_list_for_the_zone_states(home, tmp_path):
    _seed(home)
    folder = factsflavors.capture_dir(home.shared) / "eu-de"
    folder.mkdir(parents=True)
    (folder / "2026-10-06.json").write_text(json.dumps({"region": "eu-de", "captured": "2026-10-06", "flavors": [
        {"name": "s3.large.2", "vcpus": "2", "ram": 4096,
         "os_extra_specs": {"cond:operation:az": "eu-de-01(normal),eu-de-02(sellout)"}}]}), encoding="utf-8")
    b = dataset.build(home, out=tmp_path / "ds", today=TODAY, live=False)
    row = [r for r in _table(b.folder, "flavors.jsonl")[1] if r["flavor"] == "s3.large.2"][0]
    assert row["az"] == [{"az": "eu-de-01", "state": "normal"}, {"az": "eu-de-02", "state": "sellout"}]
    assert "1 with zone states" in "\n".join(b.lines)


def test_a_table_that_fails_its_check_refuses_the_build_and_leaves_no_folder(home, tmp_path, monkeypatch):
    _seed(home)

    def broken():
        raise factsmapping.MappingError("line 3 of the mapping seed does not read")
    monkeypatch.setattr(factsmapping, "read_seed", broken)
    with pytest.raises(dataset.DatasetError, match="the tables were not built"):
        dataset.build(home, out=tmp_path / "ds", today=TODAY, live=False)
    assert not (tmp_path / "ds" / ("tcp-facts-%s" % TODAY.isoformat())).exists()


def test_a_put_refuses_a_folder_that_lacks_a_table(plain, home, tmp_path):
    b, _ = plain
    (b.folder / "mapping.jsonl").unlink()                      # as a folder built before 1.5
    with pytest.raises(dataset.DatasetError, match="not a complete build; run awb dataset build"):
        dataset.github_put(home, b.folder, clone=tmp_path / "clone")
    assert not (tmp_path / "clone").exists()


def test_the_build_lowers_a_fit_and_drops_a_row_without_a_fact(built):
    b, ids = built
    rows = {r["service"]: r for r in _table(b.folder, "mapping.jsonl")[1]}
    assert set(rows) == {"Amazon S3", "Azure Blob Storage"}                 # the row of an unknown fact is not written
    assert (rows["Amazon S3"]["fit"], rows["Amazon S3"].get("lowered_from", "")) == ("same", "")    # a live fact
    assert rows["Azure Blob Storage"]["fit"] == "close" and rows["Azure Blob Storage"]["tcp"] == [
        "Object Storage Service"]
    assert rows["Amazon S3"]["availability"] == ["A:3.3.1:*", "A:3.3.1:eu-nl"]
    assert "no fact of the dataset 1" in "\n".join(b.lines)


# --------------------------------------------------------------------------- the four tools


def test_the_tool_list_and_the_resources_carry_the_tables(client):
    c, b, _ = client
    listed = c.request("tools/list", {"_meta": META})["result"]["tools"]
    assert [t["name"] for t in listed if t["name"] in TOOLS] == TOOLS        # server 1.6 added tcp_conflicts
    find = [t for t in listed if t["name"] == "tcp_flavor_find"][0]["inputSchema"]
    assert find["properties"]["ram_gib_min"]["type"] == "number" and "required" not in find
    res = {r["name"]: r for r in c.request("resources/list", {"_meta": META})["result"]["resources"]}
    assert set(TABLES) <= set(res) and all(res[t]["mimeType"] == "application/x-ndjson" for t in TABLES)
    text = c.request("resources/read", {"_meta": META, "uri": URI + "mapping.jsonl"})["result"]["contents"][0]["text"]
    assert text == (b.folder / "mapping.jsonl").read_text(encoding="utf-8")
    assert "no row is unknown" in c.request("server/discover", {"_meta": META})["result"]["instructions"]


def test_flavor_find_filters_the_rows_and_cites_their_facts(client):
    c, b, ids = client
    got = c.answer("tcp_flavor_find", vcpu_min=2, ram_gib_max=16, region="eu-de")
    assert [r["flavor"] for r in got["flavors"]] == ["s3.large.2", "s3.xlarge.4"] and got["count"] == 2
    assert got["date"] == TODAY.isoformat() and "priced, not that it can be ordered" in got["note"]
    small = got["flavors"][0]
    assert small["facts"] == [ids["ecs"]] and small["citations"][0].startswith("(%s, V3 live, checked " % ids["ecs"])
    assert "price list of eu-de" in small["source"] and "cite" in got and "report_wrong_fact" in got
    assert "citations" not in got["flavors"][1]
    assert [r["flavor"] for r in c.answer("tcp_flavor_find", gpu=True)["flavors"]] == ["pi2.2xlarge.4"]
    assert [r["flavor"] for r in c.answer("tcp_flavor_find", gpu_model="t4")["flavors"]] == ["pi2.2xlarge.4"]
    assert c.answer("tcp_flavor_find", gpu=False)["count"] == 2
    assert c.answer("tcp_flavor_find", flavor="s3.*", ram_gib=16)["flavors"][0]["flavor"] == "s3.xlarge.4"
    assert c.answer("tcp_flavor_find", ram_gib_min=15.5, family="s3")["count"] == 1
    limited = c.answer("tcp_flavor_find", limit=1)
    assert (limited["count"], limited["shown"]) == (3, 1) and "2 more rows are not shown" in limited["note"]
    none = c.answer("tcp_flavor_find", region="eu-nl")
    assert none["flavors"] == [] and "no statement that the platform has none" in none["note"] and "cite" not in none
    assert c.answer("tcp_flavor_find", az="eu-de-01")["count"] == 0          # no capture, so no zone state


def test_flavor_find_refuses_what_it_does_not_know(client):
    c, _, _ = client
    for args, said in (({"vcpus": 2}, "unknown argument: vcpus"), ({"vcpu": "2"}, "argument vcpu must be a integer"),
                       ({"ram_gib": True}, "argument ram_gib must be a number"), ({"limit": 21}, "out of range"),
                       ({"ram_gib_min": -1}, "out of range"), ({"region": "eu-ch2"}, "must be one of"),
                       ({"gpu": False, "gpu_model": "T4"}, "exclude each other")):
        res = c.request("tools/call", {"_meta": META, "name": "tcp_flavor_find", "arguments": args})["result"]
        assert res["isError"] is True and said in json.loads(res["content"][0]["text"])["error"], args


def test_flavor_compare_names_what_differs_and_guesses_nothing(client):
    c, _, ids = client
    got = c.answer("tcp_flavor_compare", a="s3.large.2", b="S3.xlarge.4")
    assert got["region"] == "eu-de" and got["differences"]["vcpu"] == [2, 4] and got["differences"]["ram_gib"] == [4, 16]
    assert "family" in got["same"] and got["a"]["citations"] and "citations" not in got["b"]
    missing = c.answer("tcp_flavor_compare", a="s3.large.2", b="zq9.large.2")
    assert missing["b"] is None and missing["differences"] == {} and "no row for zq9.large.2" in missing["note"]
    other = c.answer("tcp_flavor_compare", a="s3.large.2", b="s3.xlarge.4", region="eu-nl")
    assert other["a"] is None and other["b"] is None and "nothing is compared" in other["note"]


def test_availability_says_yes_or_no_only_from_a_row(client):
    c, _, ids = client
    de = c.answer("tcp_availability", service="ECS", region="eu-de")
    assert de["offered"] == "yes" and de["row"]["basis"] == "service description and price list"
    open_region = c.answer("tcp_availability", service="Elastic Cloud Server", region="eu-nl")
    assert open_region["offered"] == "unknown" and "region is open" in open_region["note"]
    assert "never yes or no" in open_region["note"] and open_region["row"]["region"] == "*"
    no = c.answer("tcp_availability", service="Object Storage Service", region="eu-nl")
    assert no["offered"] == "no" and no["row"]["facts"] == [ids["gone"]] and no["note"].startswith("404 on the endpoint")
    assert no["row"]["citations"][0].startswith("(%s, V3 live" % ids["gone"]) and "cite" in no
    whole = c.answer("tcp_availability", service="OBS")
    assert whole["offered"] == "yes" and "not offered in eu-nl" in whole["note"]
    nothing = c.answer("tcp_availability", service="planted flow engine", region="eu-de")
    assert nothing["offered"] == "unknown" and nothing["row"] is None and "no statement" in nothing["note"]


def test_availability_takes_a_name_of_another_provider_as_an_alias(client):
    c, _, ids = client
    got = c.answer("tcp_availability", service="S3", region="eu-nl")
    assert got["offered"] == "no" and got["service"] == "S3" and got["row"]["service"] == "Object Storage Service"
    assert got["alias"][0]["origin"] == "AWS" and "was taken as a name of AWS" in got["note"]
    assert "not a statement that the two services behave the same" in got["note"]


def test_service_map_answers_with_fit_gap_and_citations_and_never_guesses(client):
    c, _, ids = client
    for name in ("S3", "Amazon S3", "amazon s3"):
        got = c.answer("tcp_service_map", cloud="aws", service=name)
        assert got["found"] and len(got["rows"]) == 1, name
    row = got["rows"][0]
    assert (row["tcp"], row["fit"], row["note"]) == (["Object Storage Service"], "same", MAP_NOTE)
    assert [x.split(",")[0] for x in row["citations"]] == ["(" + ids["api"], "(" + ids["obs"]]
    assert "judgement" in got["note"] and "same: the same job the same way" in got["fits"] and "cite" in got
    blob = c.answer("tcp_service_map", cloud="azure", service="Blob")["rows"][0]
    assert blob["fit"] == "close" and blob["gap"] == "no Blob API (%s)" % ids["obs"]
    assert not c.answer("tcp_service_map", cloud="azure", service="S3")["found"]       # a row of the other provider
    near = c.answer("tcp_service_map", cloud="azure", service="Blob Storage Gateway")
    assert not near["found"] and near["rows"] == [] and [x["service"] for x in near["candidates"]] == [
        "Azure Blob Storage"]
    far = c.answer("tcp_service_map", cloud="aws", service="planted flow")
    assert not far["found"] and far["candidates"] == [] and "no statement" in far["note"] and "cite" not in far
    res = c.request("tools/call", {"_meta": META, "name": "tcp_service_map",
                                   "arguments": {"cloud": "gcp", "service": "x"}})["result"]
    assert res["isError"] is True and "must be one of aws, azure" in json.loads(res["content"][0]["text"])["error"]


def test_a_row_that_rests_on_a_fact_waiting_for_its_recheck_says_so(home, tmp_path, monkeypatch):
    ids = _seed(home)
    old = new("A planted quota caps the buckets of one account at one hundred", grade="contract", tags=["obs"],
              source="service description, revision 01.01.2026, section 3.3.3",
              checked=TODAY.replace(year=TODAY.year - 2), today=TODAY.replace(year=TODAY.year - 2)).id
    monkeypatch.setattr(factsmapping, "read_seed", lambda: [
        {"cloud": "aws", "service": "Amazon S3", "names": ["S3"], "tcp": ["Object Storage Service"], "fit": "close",
         "note": MAP_NOTE, "gap": "a planted limit (%s)" % old, "facts": [ids["obs"], old], "families": [],
         "line": 1}])
    b = dataset.build(home, out=tmp_path / "ds", today=TODAY, live=False)
    row = _table(b.folder, "mapping.jsonl")[1][0]
    assert row["facts_waiting"] == [old] and row["recheck_due"] is False
    c = Client("--data", str(b.folder), env=_env())
    try:
        got = c.answer("tcp_service_map", cloud="aws", service="S3")
        assert "wait for a recheck (V0)" in got["note"] and "V0 recheck due" in got["rows"][0]["citations"][1]
    finally:
        assert c.close() == 0


def test_a_dataset_without_the_tables_says_that_it_holds_none(built):
    b, _ = built
    for name in TABLES:
        (b.folder / name).unlink()
    c = Client("--data", str(b.folder), env=_env())
    try:
        for tool, args, table in (("tcp_flavor_find", {"vcpu": 2}, "flavors.jsonl"),
                                  ("tcp_flavor_compare", {"a": "s3.large.2", "b": "s3.xlarge.4"}, "flavors.jsonl"),
                                  ("tcp_availability", {"service": "ECS"}, "availability.jsonl"),
                                  ("tcp_service_map", {"cloud": "aws", "service": "S3"}, "mapping.jsonl")):
            got = c.answer(tool, **args)
            assert "this dataset holds no %s" % table in got["note"], tool
        assert c.answer("tcp_availability", service="ECS")["offered"] == "unknown"
        assert c.answer("tcp_service_check", name="ECS")["offered"] is True            # the older tools go on
        res = {r["name"] for r in c.request("resources/list", {"_meta": META})["result"]["resources"]}
        assert not res & set(TABLES)
    finally:
        assert c.close() == 0


def test_the_prompts_send_the_assistant_to_the_table_tools():
    server = _server()
    texts = {p["name"]: p["text"] for p in server.PROMPTS}
    assert "tcp_flavor_find" in texts["size_and_price"] and "tcp_service_map" in texts["size_and_price"]
    assert "priced, not proven orderable" in texts["size_and_price"]
    assert "tcp_availability" in texts["is_offered"] and "unknown when it has none" in texts["is_offered"]
