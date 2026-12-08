"""tcp_price_find reads the service from the query and the release notes say how their amended count meets the
changelog (the partner check of the 2026-12-07 release, 2026-12-08)."""
from __future__ import annotations

import json

from awb.tcp import dataset
from awb.tcp import tcp_facts_mcp as server
from tests.test_dataset import _orderable
from tests.test_mcp import built  # noqa: F401  (fixture)


def test_the_service_is_read_from_an_ecs_flavor_or_a_database_word():
    assert server.service_of(["s3.large.2", "linux"]) == "ecs"
    assert server.service_of(["c9.2xlarge.4"]) == "ecs"
    assert server.service_of(["rds", "mssql", "x1.2xlarge.32"]) == "rds"
    assert server.service_of(["db.x1.2xlarge.32.mssql"]) == "rds"
    assert server.service_of(["obs", "standard", "storage"]) == ""
    assert server.service_of([]) == ""


def test_the_example_query_of_the_tool_gives_rows_without_a_service(built):
    ds = server.Dataset(built[0], live=True)
    rows = [dict(id="OTC_ECS_S3L2", productId="Elastic Cloud Server", productName="s3.large.2 linux",
                 opiFlavour="s3.large.2", osUnit="Linux", vCpu="2", ram="4 GiB", unit="h", currency="EUR",
                 priceAmount="0.052000 EUR", productIdParameter="ecs", region="eu-de")]
    asked = []

    class Reply:
        def __enter__(self):
            return self

        def __exit__(self, *a):
            return False

        def read(self, n=-1):
            return json.dumps({"response": {"code": "Success", "result": {"ecs": rows}}}).encode()

    import urllib.request
    old = urllib.request.urlopen
    urllib.request.urlopen = lambda url, timeout=None: asked.append(url) or Reply()
    try:
        got = server.price_find(ds, "s3.large.2 linux")
        assert got["count"] == 1 and got["service_taken"].startswith("ecs,")
        assert "sn=ecs" in asked[0]
        named = server.price_find(ds, "s3.large.2 linux", "eu-de", "ecs")
        assert "service_taken" not in named
        vague = server.price_find(ds, "standard storage")
        assert vague["count"] == 0 and "service short name" in vague["note"] and len(asked) == 2
    finally:
        urllib.request.urlopen = old


def test_the_tool_texts_say_the_flavor_table_is_ecs_only_and_the_service_can_be_read():
    tools = {t["name"]: t for t in server.TOOLS}
    assert "ECS server flavors" in tools["tcp_flavor_find"]["description"]
    assert "reads it from an ECS flavor" in tools["tcp_price_find"]["description"]


def test_the_release_notes_split_the_amended_facts_like_the_changelog():
    before = [{"id": "KB-0001", "statement": "a", "source": "s", "grade": "docs"},
              {"id": "KB-0002", "statement": "b", "source": "s", "grade": "docs"},
              {"id": "KB-0003", "statement": "c", "source": "s", "grade": "docs"}]
    now = [dict(before[0], statement="a2"), dict(before[1], source="t"), dict(before[2], grade="live")]
    text = dataset.whats_new(before, now, _orderable(), "2026-12-04")
    assert "0 facts added, 2 amended (same id, changed statement or source), 0 retired." in text
    assert "The changelog (CHANGES.jsonl, tcp_facts_changes) counts 2 amended: a changed statement or grade." in text
    same = [dict(before[0], statement="a2")]
    assert "The changelog" not in dataset.whats_new(before[:1], same, _orderable(), "2026-12-04")
