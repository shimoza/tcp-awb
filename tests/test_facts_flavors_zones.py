"""B-121: the flavor table carries the zone states of a captured flavor list with the day of the capture, rows of the
RDS flavors with engine and versions; tcp_flavor_find and tcp_flavor_compare take a service and a zone state
(candidate S3 of the questions of 2026-12-08). Every API answer here is a stub; no test calls the key service.

The flavor names and spec codes are invented (zz1.large.2, rds.mysql.zx1.8xlarge.32); the engine names are the
database names of the RDS API, the zones the zone names of the regions.
"""
from __future__ import annotations

import datetime
import json

import pytest

from awb.tcp import dataset, factsflavors as ff, flavorcapture as fc
from tests.test_dataset import TODAY
from tests.test_facts_mcp_15 import _env, _seed, _server, _table
from tests.test_facts_tables import rec, snap
from tests.test_mcp import Client

DAY = "2026-12-07"


def ecs_answer():
    return {"flavors": [
        {"name": "zz1.large.2", "vcpus": "2", "ram": 4096, "id": "zz1.large.2", "links": [],
         "os_extra_specs": {"cond:operation:az": "eu-de-01(sellout),eu-de-03(abandon)",
                            "cond:operation:status": "normal", "ecs:performancetype": "normal"}},
        {"name": "zz1.xlarge.4", "vcpus": "4", "ram": 16384,
         "os_extra_specs": {"cond:operation:status": "obsolete"}},
        {"name": "zz2.large.2", "vcpus": "2", "ram": 4096,
         "os_extra_specs": {"cond:operation:az": "eu-de-02(promotion)"}}]}


ZONES = {"availabilityZoneInfo": [{"zoneName": "eu-de-01", "zoneState": {"available": True}},
                                  {"zoneName": "eu-de-02", "zoneState": {"available": True}},
                                  {"zoneName": "eu-de-03", "zoneState": {"available": True}},
                                  {"zoneName": "eu-de-04", "zoneState": {"available": False}}]}


def rds_flavor(spec, vcpus, ram, zones, mode="single"):
    return {"spec_code": spec, "vcpus": vcpus, "ram": ram, "instance_mode": mode, "az_status": zones,
            "version_name": ["planted"]}


RDS_FLAVORS = {
    ("MySQL", "5.7"): [rds_flavor("rds.mysql.zx1.8xlarge.32", "32", 256, {"eu-de-01": "normal", "eu-de-02": "normal"}),
                       rds_flavor("rds.mysql.zx1.4xlarge.8", "16", 128, {"eu-de-01": "normal"})],
    ("MySQL", "8.0"): [rds_flavor("rds.mysql.zx1.8xlarge.32", "32", 256, {"eu-de-01": "normal",
                                                                          "eu-de-02": "sellout"}),
                       rds_flavor("rds.mysql.zx1.4xlarge.8", "16", 64, {"eu-de-01": "normal"})],
    ("PostgreSQL", "16"): [rds_flavor("rds.pg.zx1.large.2", "2", 4, {"eu-de-01": "unsupported",
                                                                     "eu-de-02": "normal"}, "ha")],
    ("SQLServer", "2022_SE"): [rds_flavor("rds.mssql.zx1.4xlarge.8.se", "16", 128, {"eu-de-03": "normal"})]}


class Api:
    """The key service as a stub: it answers from the tables above and records every request."""

    def __init__(self, fail=None):
        self.asked: list[dict] = []
        self.fail = fail or {}

    def __call__(self, req):
        self.asked.append(req)
        path = req["path"]
        if path in self.fail:
            return {"ok": True, "status": self.fail[path], "data": {"error_code": "planted"}}
        if req["service"] == "ecs" and path == fc.ECS_FLAVORS:
            return {"ok": True, "status": 200, "data": ecs_answer()}
        if req["service"] == "ecs" and path == fc.ECS_ZONES:
            return {"ok": True, "status": 200, "data": ZONES}
        if req["service"] == "rds" and path.startswith("/v3/{project_id}/datastores/"):
            engine = path.rsplit("/", 1)[1]
            names = sorted({v for e, v in RDS_FLAVORS if e == engine})
            return {"ok": True, "status": 200, "data": {"dataStores": [{"id": "x%d" % i, "name": n}
                                                                      for i, n in enumerate(names)]}}
        if req["service"] == "rds" and path.startswith("/v3/{project_id}/flavors/"):
            engine = path.rsplit("/", 1)[1]
            version = req["query"]["version_name"][0]
            return {"ok": True, "status": 200, "data": {"flavors": RDS_FLAVORS[(engine, version)]}}
        return {"ok": True, "status": 404, "data": {}}


def captured(home, regions=("eu-de",)):
    api = Api()
    lines = fc.capture(home.shared, "test-7", regions, DAY, api)
    return api, lines


def rows_of(home):
    tables = ff.build_tables([], {"eu-de": snap(rec("P1", "zz1.large.2", "2", "4 GiB"))}, _catalog(), DAY,
                             captures={"eu-de": ff.latest_capture(home.shared, "eu-de")}, curated=[],
                             regions=("eu-de",), rds_captures={"eu-de": ff.latest_rds_capture(home.shared, "eu-de")})
    return tables


def _catalog():
    from tests.test_facts_tables import catalog
    return catalog()


def row(rows, flavor, service="ecs"):
    got = [r for r in rows if r["flavor"] == flavor and r["service"] == service]
    assert len(got) == 1, flavor
    return got[0]


# --------------------------------------------------------------------------- the capture


def test_the_capture_reads_only_with_get_and_the_read_role_and_files_both_lists(home):
    api, lines = captured(home)
    assert {(r["method"], r["role"], r["tenant"], r["region"], r["body"]) for r in api.asked} \
        == {("GET", "read", "test-7", "eu-de", None)}
    assert not any("ak" in r or "sk" in r or "key" in r for r in api.asked)
    paths = [(r["service"], r["path"], r["query"]) for r in api.asked]
    assert ("ecs", "/v1/{project_id}/cloudservers/flavors", {}) in paths
    assert ("rds", "/v3/{project_id}/datastores/MySQL", {}) in paths
    assert ("rds", "/v3/{project_id}/flavors/MySQL", {"version_name": ["8.0"]}) in paths
    ecs = ff.load_capture(ff.capture_dir(home.shared) / "eu-de" / (DAY + ".json"))
    assert ecs["zones"] == ["eu-de-01", "eu-de-02", "eu-de-03"]               # eu-de-04 is not available
    kept = ecs["flavors"][0]["os_extra_specs"]
    assert kept == {"cond:operation:az": "eu-de-01(sellout),eu-de-03(abandon)", "cond:operation:status": "normal"}
    rds = ff.load_rds_capture(ff.rds_capture_dir(home.shared) / "eu-de" / (DAY + ".json"))
    assert sorted((e["engine"], e["version"]) for e in rds["engines"]) == sorted(RDS_FLAVORS)
    assert lines[0].startswith("ECS eu-de: 3 flavors, 3 with zone states, 3 zones")
    assert lines[1].startswith("RDS eu-de: 4 flavor lists (MySQL, PostgreSQL, SQLServer)")


def test_a_part_that_does_not_answer_2xx_writes_nothing_of_it_and_the_other_part_is_kept(home):
    api = Api(fail={"/v3/{project_id}/flavors/PostgreSQL": 403})
    with pytest.raises(fc.CaptureError) as err:
        fc.capture(home.shared, "test-7", ("eu-de",), DAY, api)
    said = str(err.value)
    assert "RDS eu-de" in said and "HTTP 403" in said and "planted" not in said    # the status, never the answer
    assert (ff.capture_dir(home.shared) / "eu-de" / (DAY + ".json")).is_file()
    assert not (ff.rds_capture_dir(home.shared) / "eu-de").exists() \
        or not list((ff.rds_capture_dir(home.shared) / "eu-de").iterdir())
    refused = lambda req: {"ok": False, "error": "refused"}                        # noqa: E731
    with pytest.raises(fc.CaptureError, match="was refused"):
        fc.capture(home.shared, "test-7", ("eu-nl",), DAY, refused)
    assert ff.latest_capture(home.shared, "eu-nl") is None


def test_the_command_takes_the_tenant_of_the_host_file_and_says_what_it_wrote(home, tmp_path, monkeypatch, capsys):
    assert fc.command(home, None, ("eu-de",), DAY, Api()) == 2                 # no host file, no tenant
    assert "recheck_tenant" in capsys.readouterr().err
    conf = tmp_path / "paths.conf"
    conf.write_text("recheck_tenant = test-7\n", encoding="utf-8")
    monkeypatch.setenv("AWB_CONF", str(conf))
    api = Api()
    assert fc.command(home, None, ("eu-de",), DAY, api) == 0
    assert {r["tenant"] for r in api.asked} == {"test-7"}
    assert "awb dataset flavors: ECS eu-de: 3 flavors" in capsys.readouterr().out
    assert fc.command(home, "test-7", ("eu-de",), "yesterday", Api()) == 2
    assert fc.command(home, "test-7", ("eu-de",), DAY, Api(fail={fc.ECS_ZONES: 500})) == 1
    monkeypatch.setattr(fc, "key_service", lambda: Api())
    assert dataset.main(["flavors", "--tenant", "test-7", "--region", "eu-nl", "--date", DAY]) == 0
    assert ff.latest_capture(home.shared, "eu-nl")["captured"] == DAY
    assert ff.latest_rds_capture(home.shared, "eu-nl")["region"] == "eu-nl"


def test_the_weekly_capture_never_stops_the_publish(home, tmp_path, monkeypatch):
    def broken(req):
        raise KeyError("planted")
    lines = fc.weekly_lines(home, datetime.date(2026, 12, 7), Api())
    assert len(lines) == 1 and "not captured" in lines[0] and "recheck_tenant" in lines[0]
    conf = tmp_path / "paths.conf"
    conf.write_text("recheck_tenant = test-7\n", encoding="utf-8")
    monkeypatch.setenv("AWB_CONF", str(conf))
    assert fc.weekly_lines(home, datetime.date(2026, 12, 7), broken) == [
        "not captured, the build takes the newest earlier capture (KeyError)"]
    api = Api(fail={"/v3/{project_id}/datastores/MySQL": 503})
    lines = fc.weekly_lines(home, datetime.date(2026, 12, 7), api)
    assert len(lines) == 1 and "HTTP 503" in lines[0]
    assert {r["region"] for r in api.asked} == {"eu-de", "eu-nl"}


# --------------------------------------------------------------------------- the rows


def test_ecs_rows_carry_the_state_per_zone_and_the_day_of_the_capture(home):
    captured(home)
    rows = rows_of(home).flavors
    small = row(rows, "zz1.large.2")
    # the zone field wins, a zone it does not name takes the state of the whole flavor
    assert small["az"] == [{"az": "eu-de-01", "state": "sellout"}, {"az": "eu-de-02", "state": "normal"},
                           {"az": "eu-de-03", "state": "abandon"}]
    assert (small["az_captured"], small["service"], small["basis"]) == (DAY, "ecs", "price list")
    assert row(rows, "zz1.xlarge.4")["az"] == [{"az": z, "state": "abandon"}
                                               for z in ("eu-de-01", "eu-de-02", "eu-de-03")]   # obsolete
    assert row(rows, "zz2.large.2")["az"] == [{"az": "eu-de-02", "state": "normal"}]          # promotion, no status


def test_rds_rows_carry_engine_versions_size_and_the_worse_state_of_two_versions(home):
    captured(home)
    tables = rows_of(home)
    rds = [r for r in tables.flavors if r["service"] == "rds"]
    big = row(rds, "rds.mysql.zx1.8xlarge.32", "rds")
    assert (big["engine"], big["versions"], big["vcpu"], big["ram_gib"], big["family"]) \
        == ("mysql", ["5.7", "8.0"], 32, 256, "zx1")
    assert big["az"] == [{"az": "eu-de-01", "state": "normal"}, {"az": "eu-de-02", "state": "sellout"}]
    assert big["row"] == "F:rds:mysql:rds.mysql.zx1.8xlarge.32:eu-de" and big["az_captured"] == DAY
    assert big["basis"] == "flavor list" and "RDS API in eu-de for mysql 5.7, 8.0" in big["source"]
    assert row(rds, "rds.pg.zx1.large.2", "rds")["az"] == [{"az": "eu-de-01", "state": "abandon"},
                                                           {"az": "eu-de-02", "state": "normal"}]
    assert row(rds, "rds.mssql.zx1.4xlarge.8.se", "rds")["versions"] == ["2022_SE"]
    assert not [r for r in rds if r["flavor"] == "rds.mysql.zx1.4xlarge.8"]      # 128 and 64 GiB: no row
    assert tables.left["RDS specs differ between versions"] == 1
    assert any("rds.mysql.zx1.4xlarge.8" in n for n in tables.notes)
    assert "3 of RDS" in tables.lines()[0]


def test_an_rds_capture_of_the_wrong_shape_or_region_is_refused(tmp_path):
    bad = tmp_path / "2026-12-07.json"
    bad.write_text(json.dumps({"region": "eu-de", "captured": DAY, "service": "rds",
                               "engines": [{"engine": "Planted", "version": "1", "flavors": []}]}), encoding="utf-8")
    with pytest.raises(ff.TablesError):
        ff.load_rds_capture(bad)
    with pytest.raises(ff.TablesError):
        ff.build_rds_flavors({"eu-de": {"region": "eu-nl", "captured": DAY, "service": "rds", "engines": []}},
                             ("eu-de",))


# --------------------------------------------------------------------------- the query part


def test_find_keeps_ecs_by_default_and_answers_the_rds_questions(home):
    captured(home)
    rows = rows_of(home).flavors
    assert {r["service"] for r in ff.flavor_find(rows)["rows"]} == {"ecs"}
    legacy = [{k: v for k, v in r.items() if k != "service"} for r in rows if r["service"] == "ecs"]
    assert ff.flavor_find(legacy)["count"] == 3                     # a table before the service field is ECS
    big = ff.flavor_find(rows, {"service": "rds", "ram_gib_min": 128})
    assert [r["flavor"] for r in big["rows"]] == ["rds.mssql.zx1.4xlarge.8.se", "rds.mysql.zx1.8xlarge.32"]
    assert [r["flavor"] for r in ff.flavor_find(rows, {"service": "rds", "engine": "mssql"})["rows"]] \
        == ["rds.mssql.zx1.4xlarge.8.se"]
    assert ff.flavor_find(rows, {"service": "rds", "engine": "postgres"})["count"] == 1
    for bad in ({"service": "dds"}, {"az_state": "free"}, {"engine": "oracle"}):
        with pytest.raises(ValueError):
            ff.flavor_find(rows, bad)


def test_the_zone_filter_reads_the_state(home):
    captured(home)
    rows = rows_of(home).flavors

    def names(**f):
        return [r["flavor"] for r in ff.flavor_find(rows, f)["rows"]]
    assert names(az="eu-de-02") == ["zz1.large.2", "zz2.large.2"]                 # normal by default: orderable
    assert names(az="eu-de-01") == []
    assert names(az="eu-de-01", az_state="sellout") == ["zz1.large.2"]
    assert names(az="eu-de-01", az_state="any") == ["zz1.large.2", "zz1.xlarge.4"]
    assert names(az_state="abandon") == ["zz1.large.2", "zz1.xlarge.4"]
    assert names(service="rds", az="eu-de-02", ram_gib_min=128) == []           # sold out with 8.0
    assert names(service="rds", az="eu-de-01", ram_gib_min=128) == ["rds.mysql.zx1.8xlarge.32"]
    assert "sold out" in ff.flavor_find(rows)["note"] and "az_captured" in ff.flavor_find(rows)["note"]


def test_compare_reads_one_service_and_points_at_the_other(home):
    captured(home)
    rows = rows_of(home).flavors
    got = ff.flavor_compare(rows, "rds.mysql.zx1.8xlarge.32", "rds.mssql.zx1.4xlarge.8.se", service="rds")
    assert got["differences"]["engine"] == ["mysql", "sqlserver"] and got["differences"]["ram_gib"] == [256, 128]
    assert "service" in got["same"]
    missing = ff.flavor_compare(rows, "zz1.large.2", "rds.pg.zx1.large.2")
    assert missing["b"] is None and "rds.pg.zx1.large.2 is a flavor of service rds" in missing["note"]
    with pytest.raises(ValueError):
        ff.flavor_compare(rows, "a", "b", service="dds")


def test_the_server_carries_the_same_query_part():
    server = _server()
    rows = [{"row": "F:rds:mysql:rds.mysql.zx1.large.2:eu-de", "flavor": "rds.mysql.zx1.large.2", "service": "rds",
             "engine": "mysql", "family": "zx1", "region": "eu-de", "vcpu": 2, "ram_gib": 4,
             "az": [{"az": "eu-de-01", "state": "normal"}]}]
    for f in ({"service": "rds", "az": "eu-de-01"}, {}, {"service": "rds", "az_state": "sellout"}):
        assert server.flavor_find(rows, f) == ff.flavor_find(rows, f)
    assert server.service_of(["rds.mysql.zx1.large.2"]) == "rds"
    assert server.service_of(["mysql"]) == server.service_of(["postgresql"]) == server.service_of(["mssql"]) == "rds"
    assert server.service_of(["zz1.large.2"]) == "ecs"


# --------------------------------------------------------------------------- the build and the tools


def test_a_build_takes_both_captures_and_the_tools_answer_by_service_and_zone(home, tmp_path):
    _seed(home)
    fc.capture(home.shared, "test-7", ("eu-de",), TODAY.isoformat(), Api())
    b =dataset.build(home, out=tmp_path / "ds", today=TODAY, live=False)
    head, rows = _table(b.folder, "flavors.jsonl")
    assert "service ecs or rds" in head["instructions"] and "sold out" in head["instructions"]
    assert {r["service"] for r in rows} == {"ecs", "rds"}
    assert "of RDS" in "\n".join(b.lines)
    readme = (b.folder / "README.md").read_text(encoding="utf-8")
    assert "flavors of RDS for MySQL, PostgreSQL and SQL Server" in readme
    assert "flavors of RDS and the other database services are not in it" not in readme
    c = Client("--data", str(b.folder), env=_env())
    try:
        tools = {t["name"]: t for t in _server().TOOLS}
        find = tools["tcp_flavor_find"]
        assert "no database flavors" not in find["description"] and "RDS" in find["description"]
        assert find["inputSchema"]["properties"]["service"]["enum"] == ["ecs", "rds"]
        assert "az_state" in find["inputSchema"]["properties"]
        assert tools["tcp_flavor_compare"]["inputSchema"]["properties"]["service"]["enum"] == ["ecs", "rds"]
        got = c.answer("tcp_flavor_find", service="rds", ram_gib_min=128, az="eu-de-01")
        assert [r["flavor"] for r in got["flavors"]] == ["rds.mysql.zx1.8xlarge.32"]
        assert got["flavors"][0]["az_captured"] == TODAY.isoformat()
        ecs = c.answer("tcp_flavor_find", flavor="zz1.large.2")
        assert ecs["count"] == 1 and ecs["flavors"][0]["service"] == "ecs"
        cmp = c.answer("tcp_flavor_compare", a="rds.mysql.zx1.8xlarge.32", b="rds.mssql.zx1.4xlarge.8.se",
                       service="rds")
        assert cmp["differences"]["engine"] == ["mysql", "sqlserver"]
    finally:
        assert c.close() == 0
