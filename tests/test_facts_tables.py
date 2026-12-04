"""The tables of the dataset TCP Facts: flavors, availability and the AWS and Azure mapping.

Every flavor, fact and source service in these tests is invented (zz1.large.2, KB-0001, Planted block store); the
two real catalogue names (Elastic Cloud Server, the price service names) are the ones the rules of the modules name.
"""
from __future__ import annotations

import json
import re
from decimal import Decimal
from pathlib import Path

import pytest

from awb import offered
from awb.tcp import factsflavors as ff
from awb.tcp import factsmapping as fm
from awb.tcp import price

DAY = "2026-12-04"
ROOT = Path(__file__).resolve().parents[1]


def rec(rid, flavor, vcpu, ram, service="ecs", product="ELASTIC CLOUD SERVER", **raw):
    return price.Record.from_raw(dict({"id": rid, "productIdParameter": service, "opiFlavour": flavor,
                                       "vCpu": vcpu, "ram": ram, "productId": product}, **raw))


def snap(*records, fetched="2026-11-28 02:00 UTC"):
    return ({"fetched_at": fetched}, list(records))


def fact(fid, statement, grade="live", level="V3", checked="2026-11-20", negative=False, tags=(), source=""):
    return {"id": fid, "statement": statement, "grade": grade, "level": level, "checked": checked,
            "negative": negative, "tags": list(tags), "source": source}


def catalog():
    return offered.Catalog("2026-11-18", [
        offered.Service("3.1.1", "Elastic Cloud Server", "Compute", "offered", ["ECS"]),
        offered.Service("9.1", "Planted block store", "Storage", "offered", ["PBS"]),
        offered.Service("9.2", "Planted old thing", "Storage", "offered", ["POT"], "2026-01-01", "bookable"),
        offered.Service("9.3", "Planted queue service", "Application", "preview", ["PQS"]),
        offered.Service("9.4", "Planted mesh service", "Application", "offered", ["PMS"]),
    ], [["Planted gone service", "PGS"]])


ECS_FACT = fact("KB-3KHR", "The price API lists the ECS flavor families under six service names.")


def flavor(rows, name, region="eu-de"):
    got = [r for r in rows if r["flavor"] == name and r["region"] == region]
    return got[0] if got else None


# --------------------------------------------------------------------------- flavors

def test_a_priced_flavor_becomes_a_row_with_its_size_and_its_source():
    rows, left, notes = ff.build_flavors([], {"eu-de": snap(rec("P1", "zz1.large.2", "2", "4 GiB"))}, None,
                                         ("eu-de",))
    row = flavor(rows, "zz1.large.2")
    assert (row["family"], row["vcpu"], row["ram_gib"], row["basis"]) == ("zz1", 2, 4, "price list")
    assert row["row"] == "F:zz1.large.2:eu-de" and row["checked"] == "2026-11-28"
    assert "P1" in row["source"] and "eu-de" in row["source"]
    assert row["az"] == [] and not notes and not any(left.values())


def test_price_records_that_disagree_on_the_size_leave_no_row():
    rows, left, notes = ff.build_flavors([], {"eu-de": snap(
        rec("P1", "zz1.large.2", "2", "4 GiB"), rec("P2", "zz1.large.2", "2", "8 GiB"),
        rec("P3", "zz1.xlarge.2", "4", "8 GiB"))}, None, ("eu-de",))
    assert [r["flavor"] for r in rows] == ["zz1.xlarge.2"]
    assert left["specs differ"] == 1 and "zz1.large.2" in notes[0]


def test_a_price_record_of_another_service_or_without_a_size_is_no_flavor():
    rows, left, _ = ff.build_flavors([], {"eu-de": snap(
        rec("P1", "zz1.large.2", "2", "4 GiB", service="rds"), rec("P2", "zz1.xlarge.2", "", ""),
        rec("P3", "vss.ssd", "0", "0 GiB"))}, None, ("eu-de",))
    assert rows == [] and left["no vCPU or RAM in the price record"] == 1


def test_the_gpu_text_is_kept_for_the_gpu_service_only():
    rows, _, _ = ff.build_flavors([], {"eu-de": snap(
        rec("P1", "zg1.xlarge.4", "4", "16 GiB", service="gpu", additionalText="1 x Planted T9"),
        rec("P2", "zz1.large.2", "2", "4 GiB", additionalText="not a gpu"))}, None, ("eu-de",))
    assert flavor(rows, "zg1.xlarge.4")["gpu"] == "1 x Planted T9" and flavor(rows, "zz1.large.2")["gpu"] == ""


def test_a_flavor_is_one_row_per_region():
    rows, _, _ = ff.build_flavors([], {"eu-de": snap(rec("P1", "zz1.large.2", "2", "4 GiB")),
                                       "eu-nl": snap(rec("P2", "zz1.large.2", "2", "4 GiB"))})
    assert sorted(r["row"] for r in rows) == ["F:zz1.large.2:eu-de", "F:zz1.large.2:eu-nl"]


def test_facts_that_name_a_flavor_are_attached_by_region():
    facts = [fact("KB-0001", "zz1.large.2 started in eu-de-01 within a minute."),
             fact("KB-0002", "zz1.large.2 is listed in eu-nl."),
             fact("KB-0003", "zz1.large.2 has a fixed vCPU to RAM ratio.")]
    rows, _, _ = ff.build_flavors(facts, {"eu-de": snap(rec("P1", "zz1.large.2", "2", "4 GiB")),
                                          "eu-nl": snap(rec("P2", "zz1.large.2", "2", "4 GiB"))})
    de, nl = flavor(rows, "zz1.large.2"), flavor(rows, "zz1.large.2", "eu-nl")
    assert de["facts"] == ["KB-0001", "KB-0003"] and nl["facts"] == ["KB-0002", "KB-0003"]
    assert de["az_facts"] == {"eu-de-01": ["KB-0001"]} and nl["az_facts"] == {}
    assert de["az"] == []                       # a zone named in prose is never a zone state


def test_a_flavor_only_named_in_facts_needs_a_positive_fact_of_one_region():
    facts = [fact("KB-0001", "The flavor zz7.large.2 (2 vCPUs, 4 GiB) is listed in eu-de."),
             fact("KB-0002", "No zz8.large.2 is listed in eu-de.", negative=True),
             fact("KB-0003", "zz9.large.2 is listed in eu-nl and not in eu-de."),
             fact("KB-0004", "zz6.large.2 exists somewhere.")]
    rows, left, _ = ff.build_flavors(facts, {}, None)
    assert [r["row"] for r in rows] == ["F:zz7.large.2:eu-de"]
    row = rows[0]
    assert (row["basis"], row["vcpu"], row["ram_gib"], row["checked"]) == ("named in facts", 2, 4, "2026-11-20")
    assert row["facts"] == ["KB-0001"] and "KB-0001" in row["source"]
    assert left["named in no positive fact of one region"] == 3


def test_a_fact_row_whose_facts_all_wait_for_a_recheck_says_so():
    rows, _, _ = ff.build_flavors([fact("KB-0001", "zz7.large.2 is listed in eu-de.", level="V0")], {}, None)
    assert rows[0]["recheck_due"] is True and rows[0]["vcpu"] is None


def test_a_version_number_is_no_flavor():
    assert ff.fact_flavors(fact("KB-0001", "Clusters of v1.30.14 and v1.28.large run zz1.2xlarge.4 nodes.")) \
        == ["zz1.2xlarge.4"]


def capture(region="eu-de", day="2026-12-01", **flavors):
    return {"region": region, "captured": day, "flavors": [
        {"name": n, "vcpus": v, "ram": ram, "os_extra_specs": {"cond:operation:az": az}}
        for n, (v, ram, az) in flavors.items()]}


def test_zone_states_come_only_from_a_captured_flavor_list():
    cap = capture(**{"zz1.large.2": ("2", 4096, "eu-de-01(normal),eu-de-02(sellout),eu-de-03(planted)"),
                     "zz5.large.2": ("2", 4096, "eu-de-01(abandon)")})
    rows, _, _ = ff.build_flavors([], {"eu-de": snap(rec("P1", "zz1.large.2", "2", "4 GiB"))}, {"eu-de": cap},
                                  ("eu-de",))
    priced, listed = flavor(rows, "zz1.large.2"), flavor(rows, "zz5.large.2")
    assert priced["az"] == [{"az": "eu-de-01", "state": "normal"}, {"az": "eu-de-02", "state": "sellout"}]
    assert priced["basis"] == "price list" and priced["checked"] == "2026-12-01"
    assert "price list" in priced["source"] and "flavor list" in priced["source"]
    assert (listed["basis"], listed["vcpu"], listed["ram_gib"], listed["checked"]) \
        == ("flavor list", 2, 4, "2026-12-01")
    assert listed["az"] == [{"az": "eu-de-01", "state": "abandon"}]


def test_a_capture_that_disagrees_with_the_price_list_leaves_no_row():
    cap = capture(**{"zz1.large.2": ("2", 8192, "eu-de-01(normal)")})
    rows, left, notes = ff.build_flavors([], {"eu-de": snap(rec("P1", "zz1.large.2", "2", "4 GiB"))},
                                         {"eu-de": cap}, ("eu-de",))
    assert rows == [] and left["specs differ"] == 1 and "disagree" in notes[0]


def test_a_capture_of_another_region_or_a_broken_one_is_refused(tmp_path):
    with pytest.raises(ff.TablesError):
        ff.build_flavors([], {}, {"eu-de": capture(region="eu-nl")}, ("eu-de",))
    bad = tmp_path / "2026-12-01.json"
    bad.write_text(json.dumps({"region": "eu-de", "captured": "yesterday", "flavors": []}), encoding="utf-8")
    with pytest.raises(ff.TablesError):
        ff.load_capture(bad)
    bad.write_text("{", encoding="utf-8")
    with pytest.raises(ff.TablesError):
        ff.load_capture(bad)


def test_the_newest_capture_of_a_region_is_taken(tmp_path):
    folder = ff.capture_dir(tmp_path) / "eu-de"
    folder.mkdir(parents=True)
    for day in ("2026-11-24", "2026-12-01"):
        (folder / (day + ".json")).write_text(json.dumps(capture(day=day)), encoding="utf-8")
    assert ff.latest_capture(tmp_path, "eu-de")["captured"] == "2026-12-01"
    assert ff.latest_capture(tmp_path, "eu-nl") is None


# --------------------------------------------------------------------------- availability

def avail(rows, section, region):
    got = [r for r in rows if r["row"] == "A:%s:%s" % (section, region)]
    return got[0] if got else None


def test_the_service_description_gives_the_row_of_the_platform_and_no_region():
    rows, _, _ = ff.build_availability([], {}, catalog(), DAY, [])
    whole = avail(rows, "9.1", "*")
    assert (whole["offered"], whole["basis"], whole["checked"]) == ("yes", "service description", "2026-11-18")
    assert "section 9.1" in whole["source"] and "18.11.2026" in whole["source"]
    assert avail(rows, "9.1", "eu-de") is None and avail(rows, "9.1", "eu-nl") is None
    assert avail(rows, "9.3", "*")["note"].startswith("a preview")


def test_a_withdrawn_service_and_a_service_no_section_lists_are_a_no():
    rows, _, _ = ff.build_availability([], {}, catalog(), DAY, [])
    old = avail(rows, "9.2", "*")
    assert old["offered"] == "no" and "2026-01-01" in old["note"]
    gone = [r for r in rows if r["service"] == "Planted gone service"][0]
    assert (gone["offered"], gone["region"], gone["short"]) == ("no", "*", "PGS")


def test_price_records_prove_a_region_only_when_they_point_at_one_service():
    snaps = {"eu-de": snap(rec("P1", "x", "", "", service="pbs", product="Planted block store"),
                           rec("P2", "y", "", "", service="planted", product="Planted"))}
    rows, _, _ = ff.build_availability([], snaps, catalog(), DAY, [])
    here = avail(rows, "9.1", "eu-de")
    assert (here["offered"], here["basis"], here["checked"]) \
        == ("yes", "service description and price list", "2026-11-28")
    assert "1 records under pbs" in here["source"] and avail(rows, "9.1", "eu-nl") is None
    assert avail(rows, "9.4", "eu-de") is None


def test_the_ecs_families_under_other_price_names_count_only_with_their_fact():
    snaps = {"eu-de": snap(rec("P1", "zz1.large.2", "2", "4 GiB", service="memo", product="MEMORY OPTIMIZED"))}
    without, _, _ = ff.build_availability([], snaps, catalog(), DAY, [])
    assert avail(without, "3.1.1", "eu-de") is None
    with_fact, _, _ = ff.build_availability([ECS_FACT], snaps, catalog(), DAY, [])
    assert avail(with_fact, "3.1.1", "eu-de")["facts"] == ["KB-3KHR"]


def curated(service, region, verdict, *ids, note=""):
    return {"service": service, "region": region, "offered": verdict, "facts": list(ids), "note": note}


def test_a_hand_kept_row_needs_a_fact_that_names_the_service_and_covers_the_region():
    facts = [fact("KB-0001", "Planted block store (PBS) answered 404 on the eu-nl endpoint.", negative=True,
                  checked="2026-11-21"),
             fact("KB-0002", "PBS volumes can be created in eu-de."),
             fact("KB-0003", "Another service answered 404 in eu-nl.")]
    rows, left, _ = ff.build_availability(facts, {}, catalog(), DAY, [
        curated("PBS", "eu-nl", "no", "KB-0001", "KB-0009", note="404 on the endpoint"),
        curated("PBS", "eu-de", "yes", "KB-0002"),
        curated("Planted mesh service", "eu-nl", "no", "KB-0003"),
        curated("Planted queue service", "eu-de", "yes", "KB-0002"),
        curated("Planted nothing", "eu-de", "yes", "KB-0002"),
        curated("PBS", "eu-xx", "yes", "KB-0002")])
    no = avail(rows, "9.1", "eu-nl")
    assert (no["offered"], no["basis"], no["facts"], no["checked"], no["note"]) \
        == ("no", "facts", ["KB-0001"], "2026-11-21", "404 on the endpoint")
    assert avail(rows, "9.1", "eu-de")["offered"] == "yes"
    assert avail(rows, "9.4", "eu-nl") is None and avail(rows, "9.3", "eu-de") is None
    assert left["hand-kept row without a fact of the dataset"] == 2
    assert left["hand-kept row of an unknown service or region"] == 2


def test_a_fact_that_names_only_the_other_region_backs_a_no_but_never_a_yes():
    facts = [fact("KB-0001", "Planted block store is offered in eu-de only.")]
    rows, left, _ = ff.build_availability(facts, {}, catalog(), DAY, [curated("PBS", "eu-nl", "no", "KB-0001")])
    assert avail(rows, "9.1", "eu-nl")["offered"] == "no"
    rows, left, _ = ff.build_availability(facts, {}, catalog(), DAY, [curated("PBS", "eu-nl", "yes", "KB-0001")])
    assert avail(rows, "9.1", "eu-nl") is None and left["hand-kept row without a fact of the dataset"] == 1


def test_a_hand_kept_row_against_the_price_list_leaves_no_row_and_a_note():
    facts = [fact("KB-0001", "Planted block store (PBS) answered 404 in eu-de.", negative=True)]
    snaps = {"eu-de": snap(rec("P1", "x", "", "", service="pbs", product="Planted block store"))}
    rows, left, notes = ff.build_availability(facts, snaps, catalog(), DAY, [curated("PBS", "eu-de", "no",
                                                                                   "KB-0001")])
    assert avail(rows, "9.1", "eu-de") is None and avail(rows, "9.1", "*")["offered"] == "yes"
    assert left["hand-kept row against the price list"] == 1 and "Planted block store in eu-de" in notes[0]


def test_hand_kept_rows_that_disagree_leave_no_row():
    facts = [fact("KB-0001", "PBS answered 404 in eu-nl.", negative=True), fact("KB-0002", "PBS runs in eu-nl.")]
    rows, left, _ = ff.build_availability(facts, {}, catalog(), DAY, [
        curated("PBS", "eu-nl", "no", "KB-0001"), curated("PBS", "eu-nl", "yes", "KB-0002")])
    assert avail(rows, "9.1", "eu-nl") is None and left["hand-kept rows that disagree"] == 2


def test_a_hand_kept_row_that_agrees_with_the_price_list_adds_its_facts():
    facts = [fact("KB-0002", "PBS volumes can be created in eu-de.")]
    snaps = {"eu-de": snap(rec("P1", "x", "", "", service="pbs", product="Planted block store"))}
    rows, _, _ = ff.build_availability(facts, snaps, catalog(), DAY, [curated("PBS", "eu-de", "yes", "KB-0002",
                                                                              note="created live")])
    here = avail(rows, "9.1", "eu-de")
    assert here["basis"] == "service description and price list" and here["facts"] == ["KB-0002"]
    assert here["note"] == "created live"


def test_a_row_whose_facts_all_wait_for_a_recheck_says_so():
    facts = [fact("KB-0001", "PBS answered 404 in eu-nl.", negative=True, level="V0")]
    rows, _, _ = ff.build_availability(facts, {}, catalog(), DAY, [curated("PBS", "eu-nl", "no", "KB-0001")])
    assert avail(rows, "9.1", "eu-nl")["recheck_due"] is True


def test_a_broken_line_of_the_hand_kept_file_is_an_error(tmp_path):
    path = tmp_path / "a.tsv"
    path.write_text("# service\tregion\toffered\tfacts\tnote\nPBS\teu-nl\tno\tKB-0001\tnote\n", encoding="utf-8")
    assert ff.read_curated(path) == [curated("PBS", "eu-nl", "no", "KB-0001", note="note")]
    for bad in ("PBS\teu-nl\tmaybe\tKB-0001\n", "PBS\teu-nl\tno\t\n", "PBS\teu-nl\tno\tKB-1\n"):
        path.write_text(bad, encoding="utf-8")
        with pytest.raises(ff.TablesError):
            ff.read_curated(path)
    assert ff.read_curated(tmp_path / "missing.tsv") == []


# --------------------------------------------------------------------------- the build of both tables

def build(tmp_path=None, facts=None, cur=None):
    facts = [ECS_FACT, fact("KB-0001", "Planted block store (PBS) answered 404 on the eu-nl endpoint.",
                            negative=True)] if facts is None else facts
    snaps = {"eu-de": snap(rec("P1", "zz1.large.2", "2", "4 GiB"), rec("P2", "zz1.xlarge.4", "4", "16 GiB"),
                           rec("P3", "zm1.large.8", "2", "16 GiB", service="memo", product="MEMORY OPTIMIZED"),
                           rec("P4", "zg1.xlarge.4", "4", "16 GiB", service="gpu", product="GPU",
                               additionalText="1 x Planted T9"),
                           rec("P5", "x", "", "", service="pbs", product="Planted block store")),
             "eu-nl": snap(rec("P6", "zz1.large.2", "2", "4 GiB"))}
    return ff.build_tables(facts, snaps, catalog(), DAY, curated=[curated("PBS", "eu-nl", "no", "KB-0001")]
                           if cur is None else cur)


def test_every_row_of_a_build_has_a_source_and_only_facts_of_the_dataset(tmp_path):
    tables = build()
    assert len(tables.flavors) == 5 and tables.availability
    for row in tables.flavors + tables.availability:
        assert row["source"] and set(row["facts"]) <= {"KB-3KHR", "KB-0001"}
    paths = ff.write_tables(tmp_path, tables, DAY)
    assert [p.name for p in paths] == ["flavors.jsonl", "availability.jsonl"]
    head = json.loads(paths[0].read_text(encoding="utf-8").splitlines()[0])
    assert (head["table"], head["date"], head["count"]) == ("flavors", DAY, 5)
    assert ff.read_rows(paths[0]) == tables.flavors and ff.read_rows(paths[1]) == tables.availability
    assert tables.lines()[0].startswith("flavors: 5 rows (price list 5)")


def test_the_build_proves_itself_before_it_writes(monkeypatch):
    monkeypatch.setattr(ff, "_price_flavors", lambda records, left, notes, region: {
        (r.flavor or ""): {"vcpu": Decimal(1), "ram": Decimal(1), "gpu": "", "service": r.service, "ids": [r.id], "category": ""}
        for r in records})                       # a build that lost the size check
    with pytest.raises(ff.TablesError):
        build()


# --------------------------------------------------------------------------- the query functions

def test_flavor_find_filters_and_sorts():
    rows = build().flavors
    got = ff.flavor_find(rows, {"region": "eu-de", "vcpu_min": 2, "ram_gib_min": 16})
    assert [r["flavor"] for r in got["rows"]] == ["zm1.large.8", "zg1.xlarge.4", "zz1.xlarge.4"]
    assert got["count"] == 3 and "priced" in got["note"]
    assert [r["flavor"] for r in ff.flavor_find(rows, {"gpu": True})["rows"]] == ["zg1.xlarge.4"]
    assert [r["flavor"] for r in ff.flavor_find(rows, {"gpu": "t9"})["rows"]] == ["zg1.xlarge.4"]
    assert ff.flavor_find(rows, {"gpu": False, "region": "eu-de"})["count"] == 3
    assert ff.flavor_find(rows, {"family": "zz1"})["count"] == 3
    assert ff.flavor_find(rows, {"flavor": "zz1.*", "region": "eu-nl"})["count"] == 1
    assert ff.flavor_find(rows, {"flavor": "ZZ1.large.2", "vcpu": 2})["count"] == 2
    assert ff.flavor_find(rows, {"az": "eu-de-01"})["count"] == 0      # no capture, so no zone state
    limited = ff.flavor_find(rows, {"limit": 2})
    assert (limited["count"], limited["shown"], len(limited["rows"])) == (5, 2, 2)


def test_flavor_find_refuses_an_unknown_filter_and_a_bad_number():
    rows = build().flavors
    for bad in ({"vcpus": 2}, {"vcpu": "two"}, {"vcpu": True}, {"limit": 0}, {"limit": "5"}):
        with pytest.raises(ValueError):
            ff.flavor_find(rows, bad)


def test_flavor_find_with_a_zone_reads_the_captured_states():
    cap = capture(**{"zz1.large.2": ("2", 4096, "eu-de-01(normal)")})
    rows, _, _ = ff.build_flavors([], {"eu-de": snap(rec("P1", "zz1.large.2", "2", "4 GiB"),
                                                      rec("P2", "zz1.xlarge.4", "4", "16 GiB"))}, {"eu-de": cap},
                                  ("eu-de",))
    assert [r["flavor"] for r in ff.flavor_find(rows, {"az": "eu-de-01"})["rows"]] == ["zz1.large.2"]


def test_flavor_compare_names_what_differs_and_guesses_nothing():
    rows = build().flavors
    got = ff.flavor_compare(rows, "zz1.large.2", "zm1.large.8")
    assert got["region"] == "eu-de" and got["differences"]["ram_gib"] == [4, 16]
    assert got["differences"]["family"] == ["zz1", "zm1"] and "vcpu" in got["same"]
    assert got["a"]["source"] and got["b"]["source"]
    missing = ff.flavor_compare(rows, "zz1.large.2", "zq9.large.2")
    assert missing["b"] is None and missing["differences"] == {} and "no row for zq9.large.2" in missing["note"]
    other = ff.flavor_compare(rows, "zz1.large.2", "zm1.large.8", "eu-nl")
    assert other["a"]["region"] == "eu-nl" and other["b"] is None and "in eu-nl" in other["note"]


def test_availability_answers_only_from_a_row():
    rows = build().availability
    de = ff.availability(rows, "Planted block store", "eu-de")
    assert de["offered"] == "yes" and de["row"]["row"] == "A:9.1:eu-de"
    nl = ff.availability(rows, "pbs", "EU-NL")
    assert nl["offered"] == "no" and nl["row"]["facts"] == ["KB-0001"]
    whole = ff.availability(rows, "Planted block store")
    assert whole["offered"] == "yes" and "proven for eu-de" in whole["note"] and "not offered in eu-nl" in whole["note"]
    open_region = ff.availability(rows, "Planted mesh service", "eu-de")
    assert open_region["offered"] == "unknown" and "region is open" in open_region["note"]
    assert open_region["row"]["row"] == "A:9.4:*"
    assert ff.availability(rows, "Planted old thing", "eu-de")["offered"] == "no"
    assert ff.availability(rows, "PGS")["offered"] == "no"
    nothing = ff.availability(rows, "Planted nothing", "eu-de")
    assert nothing["offered"] == "unknown" and nothing["row"] is None and "no statement" in nothing["note"]
    assert ff.availability(rows, "", "eu-de")["offered"] == "unknown"


def test_a_name_that_fits_two_services_gets_no_verdict():
    rows = build().availability + [dict(build().availability[0], service="Planted twin", names=["PBS"],
                                        row="A:9.9:*", section="9.9", region="*", short="PBS")]
    got = ff.availability(rows, "PBS")
    assert got["offered"] == "unknown" and "several services" in got["note"]


# --------------------------------------------------------------------------- the mapping

def seed(service, tcp, fit, ids, cloud="aws", note="keeps volumes", gap="smaller volumes", names=(), families=()):
    return {"cloud": cloud, "service": service, "names": list(names), "tcp": list(tcp), "fit": fit, "note": note,
            "gap": gap, "facts": list(ids), "families": list(families), "line": 0}


MAP_FACTS = [fact("KB-0001", "Planted block store (PBS) keeps volumes.", grade="docs", level="V1"),
             fact("KB-0002", "Planted block store (PBS) kept volumes.", level="V0"),
             fact("KB-0003", "PBS volumes were attached live.", level="V3"),
             fact("KB-0004", "The contract lists Planted block store.", grade="contract", level="V2"),
             fact("KB-0005", "No flow engine endpoint resolves.", negative=True),
             fact("KB-0006", "Something else was measured.")]


def mapping(rows, tables=None):
    tables = tables or build()
    return fm.build_mapping(MAP_FACTS, catalog(), DAY, tables.availability, tables.flavors, rows)


def by_service(m):
    return {r["service"]: r for r in m.rows}


def test_same_holds_only_with_a_current_live_or_contract_fact_that_names_the_service():
    m = mapping([seed("Planted A", ["Planted block store"], "same", ["KB-0001"], gap=""),
                 seed("Planted B", ["Planted block store"], "same", ["KB-0002"], gap=""),
                 seed("Planted C", ["Planted block store"], "same", ["KB-0003"], gap=""),
                 seed("Planted D", ["PBS"], "same", ["KB-0004"], gap=""),
                 seed("Planted E", ["Planted block store"], "same", ["KB-0006"], gap="")])
    got = by_service(m)
    assert {k: (r["fit"], r.get("lowered_from", "")) for k, r in got.items()} == {
        "Planted A": ("partly", "same"), "Planted B": ("partly", "same"), "Planted C": ("same", ""),
        "Planted D": ("same", ""), "Planted E": ("partly", "same")}
    assert got["Planted A"]["gap"] == fm.LOWERED_SAME and got["Planted D"]["tcp"] == ["Planted block store"]
    assert "3 lowered" in m.lines()[0]


def test_close_needs_a_current_fact_and_a_lowered_row_keeps_its_gap():
    m = mapping([seed("Planted A", ["Planted block store"], "close", ["KB-0001"]),
                 seed("Planted B", ["Planted block store"], "close", ["KB-0002"]),
                 seed("Planted C", ["Planted block store"], "partly", ["KB-0002"])])
    got = by_service(m)
    assert got["Planted A"]["fit"] == "close" and "lowered_from" not in got["Planted A"]
    assert got["Planted B"]["fit"] == "partly" and got["Planted B"]["lowered_from"] == "close"
    assert got["Planted B"]["gap"] == fm.LOWERED_CLOSE + "; smaller volumes"
    assert got["Planted B"]["recheck_due"] is True and got["Planted A"]["recheck_due"] is False
    assert got["Planted B"]["facts_waiting"] == ["KB-0002"] and got["Planted A"]["facts_waiting"] == []
    assert got["Planted C"]["fit"] == "partly" and "lowered_from" not in got["Planted C"]


def test_a_row_without_a_fact_of_the_dataset_or_of_a_service_not_offered_is_left_out():
    m = mapping([seed("Planted A", ["Planted block store"], "close", ["KB-9999"]),
                 seed("Planted B", ["Planted old thing"], "close", ["KB-0001"]),
                 seed("Planted C", ["Planted nothing"], "close", ["KB-0001"]),
                 seed("Planted D", ["Planted block store"], "partly", ["KB-0003"], gap="smaller (KB-9999)"),
                 seed("Planted E", ["Planted block store"], "partly", ["KB-0003", "KB-9999"])])
    assert [r["service"] for r in m.rows] == ["Planted E"] and m.rows[0]["facts"] == ["KB-0003"]
    assert m.left == {"TCP service unknown or withdrawn": 2, "no fact of the dataset": 1,
                      "its text cites a fact the dataset no longer holds": 1}
    assert len(m.notes) == 3


def test_a_row_cites_the_availability_rows_and_the_flavor_families_that_exist():
    m = mapping([seed("Planted A", ["Planted block store"], "close", ["KB-0001"]),
                 seed("Planted machines", ["Elastic Cloud Server"], "partly", ["KB-0006"],
                      families=["zz1", "zm1", "zq9"]),
                 seed("Planted flow", [], "none", ["KB-0005"], cloud="azure", gap="")])
    got = by_service(m)
    assert got["Planted A"]["availability"] == ["A:9.1:*", "A:9.1:eu-de", "A:9.1:eu-nl"]
    assert got["Planted A"]["row"] == "M:aws:planted-a" and got["Planted A"]["tcp_short"] == ["PBS"]
    assert got["Planted machines"]["flavor_families"] == ["zz1", "zm1"]
    assert (got["Planted flow"]["tcp"], got["Planted flow"]["fit"], got["Planted flow"]["availability"]) \
        == ([], "none", [])
    assert [r["cloud"] for r in m.rows] == ["aws", "aws", "azure"]


def test_the_mapping_proves_itself_before_it_builds(monkeypatch):
    monkeypatch.setattr(fm, "PROOF_GRADES", ("live", "contract", "docs"))        # a build that lost its rule
    tables = build()
    with pytest.raises(fm.MappingError):
        fm.build_mapping(MAP_FACTS, catalog(), DAY, tables.availability, tables.flavors, [])


def seed_line(*columns):
    return "\t".join(columns) + "\n"


def test_the_seed_file_is_read_strictly(tmp_path):
    path = tmp_path / "m.tsv"
    good = seed_line("aws", "Planted A", "PA|Planted alpha", "Planted block store|PBS", "close", "keeps volumes",
                     "smaller (KB-0001)", "KB-0001 KB-0003", "zz1 zm1")
    path.write_text("# a comment\n\n" + good + seed_line("Azure", "Planted flow", "", "none", "NONE",
                                                         "no endpoint", "", "KB-0005"), encoding="utf-8")
    first, second = fm.read_seed(path)
    assert first == {"cloud": "aws", "service": "Planted A", "names": ["PA", "Planted alpha"],
                     "tcp": ["Planted block store", "PBS"], "fit": "close", "note": "keeps volumes",
                     "gap": "smaller (KB-0001)", "facts": ["KB-0001", "KB-0003"], "families": ["zz1", "zm1"],
                     "line": 3}
    assert (second["cloud"], second["tcp"], second["fit"]) == ("azure", [], "none")
    for bad in (
            seed_line("gcp", "Planted A", "", "PBS", "close", "n", "g", "KB-0001"),             # another cloud
            seed_line("aws", "Planted A", "", "PBS", "equal", "n", "g", "KB-0001"),             # no such grade
            seed_line("aws", "Planted A", "", "PBS", "close", "n", "", "KB-0001"),              # close without a gap
            seed_line("aws", "Planted A", "", "PBS", "partly", "n", "", "KB-0001"),             # partly without a gap
            seed_line("aws", "Planted A", "", "PBS", "none", "n", "", "KB-0001"),               # none with a service
            seed_line("aws", "Planted A", "", "", "close", "n", "g", "KB-0001"),                # a fit with no service
            seed_line("aws", "Planted A", "", "PBS", "close", "n", "g", ""),                    # no fact
            seed_line("aws", "Planted A", "", "PBS", "close", "n", "g", "KB-1"),                # no fact id
            seed_line("aws", "Planted A", "", "PBS", "close", "", "g", "KB-0001"),              # no note
            seed_line("aws", "Planted A", "", "PBS", "close", "n", "g (KB-0002)", "KB-0001"),   # cites outside its facts
            seed_line("aws", "Planted A", "", "PBS", "close", "n (KB-0002)", "g", "KB-0001"),
            seed_line("aws", "Planted A", "", "PBS", "close", "n", "g", "KB-0001", "Big one"),  # no family
            seed_line("aws", "Planted A", "", "PBS", "close", "n", "g", "KB-0001", "zz1", "x"),  # a column too many
            good + seed_line("aws", "AWS Planted A", "", "PBS", "close", "n", "g", "KB-0001")):  # the same service twice
        path.write_text(bad, encoding="utf-8")
        with pytest.raises(fm.MappingError):
            fm.read_seed(path)
    with pytest.raises(fm.MappingError):
        fm.read_seed(tmp_path / "missing.tsv")


def test_service_map_finds_a_row_by_any_of_its_names_and_never_guesses(tmp_path):
    m = mapping([seed("Amazon planted volumes", ["Planted block store"], "close", ["KB-0001"], names=["PV"]),
                 seed("Azure planted disks", ["Planted block store"], "partly", ["KB-0003"], cloud="azure"),
                 seed("Planted flow", [], "none", ["KB-0005"], cloud="azure", gap="")])
    path = fm.write_mapping(tmp_path, m, DAY)
    rows = ff.read_rows(path)
    assert json.loads(path.read_text(encoding="utf-8").splitlines()[0])["count"] == 3 and rows == m.rows
    for cloud, name in (("aws", "Amazon planted volumes"), ("AWS", "planted volumes"), ("amazon", "pv")):
        got = fm.service_map(rows, cloud, name)
        assert got["found"] and [r["row"] for r in got["rows"]] == ["M:aws:amazon-planted-volumes"]
        assert got["rows"][0]["facts"] == ["KB-0001"] and "judgement" in got["note"]
    assert fm.service_map(rows, "Microsoft Azure", "Planted disks")["rows"][0]["fit"] == "partly"
    none = fm.service_map(rows, "azure", "Planted flow")["rows"][0]
    assert (none["tcp"], none["fit"]) == ([], "none")
    assert not fm.service_map(rows, "azure", "Planted volumes")["found"]           # a row of the other cloud
    near = fm.service_map(rows, "aws", "Planted volumes gateway")
    assert not near["found"] and near["rows"] == [] and "no statement" in near["note"]
    assert [c["service"] for c in near["candidates"]] == ["Amazon planted volumes"]
    far = fm.service_map(rows, "aws", "Planted quantum")
    assert not far["found"] and far["candidates"] == [] and "no statement" in far["note"]
    assert "aws and azure only" in fm.service_map(rows, "gcp", "x")["note"]
    assert not fm.service_map(rows, "aws", "AWS")["found"]


# --------------------------------------------------------------------------- the copyable query blocks

def query_block(path: Path) -> str:
    text = path.read_text(encoding="utf-8")
    start = text.index("# ---- query part")
    return text[start:text.index("# ---- end of the query part ----")]


def test_the_query_blocks_run_alone_with_the_standard_library(tmp_path):
    tables = build()
    m = mapping([seed("Amazon planted volumes", ["Planted block store"], "close", ["KB-0001"])], tables)
    space: dict = {}
    for module in ("factsflavors.py", "factsmapping.py"):
        block = query_block(ROOT / "awb" / "tcp" / module)
        assert not re.search(r"^(?:from|import) ", block, re.M)                # no import at the top of a block
        assert "awb" not in re.findall(r"import (\w+)", block)
        exec(compile(block, module, "exec"), space)                            # noqa: S102 - our own source
    flavors = json.loads(json.dumps(tables.flavors))
    assert space["flavor_find"](flavors, {"family": "zz1"}) == ff.flavor_find(tables.flavors, {"family": "zz1"})
    assert space["flavor_compare"](flavors, "zz1.large.2", "zm1.large.8")["differences"]["ram_gib"] == [4, 16]
    assert space["availability"](tables.availability, "PBS", "eu-nl")["offered"] == "no"
    assert space["service_map"](m.rows, "aws", "planted volumes")["found"]


# --------------------------------------------------------------------------- the files of the repository

FORBIDDEN = (chr(8212), ", and ", ", or ")


def test_the_hand_kept_availability_rows_read_and_name_services_of_the_catalogue():
    cat = offered.load()
    rows = ff.read_curated()
    assert len(rows) >= 30
    for row in rows:
        assert len(cat.find(row["service"])) == 1 and row["region"] in ff.REGIONS
        assert not any(x in row["note"] for x in FORBIDDEN)


def test_the_mapping_seed_reads_and_keeps_its_rules():
    cat = offered.load()
    rows = fm.read_seed()
    assert len(rows) >= 120 and {r["cloud"] for r in rows} == {"aws", "azure"}
    for row in rows:
        assert all(len(cat.find(name)) == 1 for name in row["tcp"]), row["service"]
        assert not any(x in row["note"] + " " + row["gap"] for x in FORBIDDEN), row["service"]
        assert set(re.findall(r"KB-[A-Z0-9]{4}", row["note"] + " " + row["gap"])) <= set(row["facts"])
        if row["fit"] != "same":
            assert row["gap"] or row["fit"] == "none"
    assert not [r["service"] for r in rows if r["fit"] == "same"]       # none claimed so far; a new one needs proof
