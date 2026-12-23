"""Tests of the VMware inventory from RVTools (awb/tcp/rvtools.py) and of what stands in the way of each machine.

The export is invented (tests/rvtools_sample.py) with the tabs and headings of public sample files. One test runs the
real import over it: the numbers, sizes, OS names and headings the parser needs have to survive the wipe.
"""
from __future__ import annotations

import json
import re

import pytest

from awb import importcmd
from awb.tcp import migrate, price, rvtools
from tests import fixtures as fx
from tests import rvtools_sample as sample
from tests.test_import import owner_terminal  # noqa: F401 (fixture)
from tests.test_import import project as import_project  # noqa: F401 (fixture)
from tests.test_migrate import CSV, RECORDS, by_row, classes
from tests.test_review import project, run  # noqa: F401 (fixtures)


@pytest.fixture
def mig(project, monkeypatch):  # noqa: F811
    migrate.init(project, "vmware")
    (project / "input").mkdir(exist_ok=True)
    monkeypatch.setattr(rvtools.kb, "get", sample.facts()._get)
    monkeypatch.setattr(rvtools.Facts.__init__, "__defaults__", (sample.facts()._get,))
    return project


def read(mig, *files):
    return migrate.inventory(mig, list(files))


def lines_of(inv, facts=None):
    out = {}
    for o in rvtools.obstacles(inv, facts or sample.facts()):
        out.setdefault(o["row"], []).append(o)
    return out


# --------------------------------------------------------------------------- the export


def test_the_machines_of_a_sanitised_copy(mig):
    doc = read(mig, sample.write_copy(mig / "input" / "copy.md"))
    rows = by_row(doc["rows"])
    assert doc["source"] == "vmware" and len(rows) == 12 and doc["missing"] == []
    web, db = rows["R-1"], rows["R-3"]
    assert (web["vcpu"], web["memory_gib"], web["family"]) == ("2", "4", "vmware-general")
    assert (db["vcpu"], db["memory_gib"], db["family"]) == ("8", "64", "vmware-memory")
    assert [(d["gib"], d["thin"]) for d in db["disks"]] == [("100", True), ("500", False)]
    assert db["os"] == sample.WIN % "2022" and db["software"].startswith("SQL Server")
    assert (rows["R-6"]["firmware"], rows["R-6"]["secure_boot"], web["firmware"]) == ("efi", True, "bios")
    assert web["networks"] == ["VLAN 120 Server"] and web["hw_version"] == "19" and web["tools"] == "toolsOk"
    assert rows["R-2"]["snapshots"] == 1 and web["snapshots"] == 0
    assert rows["R-10"]["power"] == "poweredOff" and rows["R-10"]["os_tools"] == ""
    assert rows["R-10"]["os"] == sample.UBUNTU, "the configured OS when the tools name none"
    assert len(rows["R-9"]["disks"]) == 26 and rows["R-8"]["disks"][1]["raw_mode"] == "physicalMode"


@pytest.mark.parametrize("old", [False, True])
def test_the_workbook_the_csv_files_and_the_copy_give_the_same_machines(mig, tmp_path, old):
    copy = read(mig, sample.write_copy(tmp_path / "copy.md", old))["rows"]
    book = read(mig, sample.write_xlsx(tmp_path / "all.xlsx", old))["rows"]
    names = ("vDisk", "vInfo", "vNetwork", "vSnapshot", "vTools", "vUSB")
    single = read(mig, *sample.write_csv(tmp_path, names, old, delimiter=";"))["rows"]
    strip = [[{k: v for k, v in r.items() if k != "name"} for r in rows] for rows in (copy, book, single)]
    assert strip[0] == strip[1] == strip[2]


def test_the_old_headings_count_in_the_same_binary_unit_and_name_the_missing_column(mig, tmp_path):
    new = read(mig, sample.write_copy(tmp_path / "new.md"))
    old = read(mig, sample.write_copy(tmp_path / "old.md", old=True))
    assert [r["disks"][0]["gib"] for r in old["rows"]] == [r["disks"][0]["gib"] for r in new["rows"]]
    assert old["missing"] == ["column sharing of vDisk (known as: sharing mode)"]
    assert "column sharing of vDisk" in " ".join(o["reason"] for o in lines_of(old)["all"])


@pytest.mark.parametrize("heading, is_", [("OS according to the VMware Tools", "os according to the vmware tools"),
                                          ("vInfoVMName", "vm name"), ("vInfoCPUs", "cpus"), ("vInfoOSTools", "os tools"),
                                          ("vMemorySizeMiB", "size mib"), ("vInfoSRMPlaceHolder", "srm place holder"),
                                          ("Size MiB (total)", "size mib total"), ("Raw Comp. Mode", "raw comp mode")])
def test_a_heading_has_one_spelling(heading, is_):
    assert rvtools.header(heading) == is_


@pytest.mark.parametrize("text, value", [("102400", "102400"), ("102,400", "102400"), ("41.943.040", "41943040"),
                                         ("41 943 040", "41943040"), ("", None), ("n/a", None)])
def test_a_size_grouped_by_the_locale_is_no_fraction(text, value):
    got = rvtools.number(text)
    assert (None if got is None else str(got)) == value


def test_a_missing_tab_or_column_is_named_and_never_read_as_nothing_there(mig, tmp_path):
    files = sample.write_csv(tmp_path, ("vInfo", "vDisk"))
    text = files[0].read_text(encoding="utf-8").replace("Firmware", "Fw")
    files[0].write_text(text, encoding="utf-8")
    doc = read(mig, *files)
    assert "tab vSnapshot" in doc["missing"] and "tab vUSB" in doc["missing"]
    assert "column firmware of vInfo (known as: firmware)" in doc["missing"]
    checks = [o["reason"] for o in lines_of(doc)["all"] if o["what"] == "not in the export"]
    assert "tab vSnapshot" in checks


def test_two_machines_of_one_name_join_by_uuid_and_are_flagged_without_it(mig, tmp_path):
    def files(uuid: bool):
        info, disk = sample.tabs()["vInfo"], sample.tabs()["vDisk"]
        for table in (info, disk):
            for row in table[1:]:
                row[0] = "app-01" if row[0].endswith(("web-01", "app-01")) else row[0]
                if not uuid:
                    row[-1] = ""
        out = []
        for name, table in (("a.md", ("## vInfo", info)), ("b.md", ("## vDisk", disk))):
            body = ["| %s |" % " | ".join(map(str, r)) for r in table[1]]
            (tmp_path / name).write_text("\n".join([table[0]] + body) + "\n", encoding="utf-8")
            out.append(tmp_path / name)
        return out

    rows = by_row(read(mig, *files(True))["rows"])
    assert (rows["R-1"]["disks"][0]["gib"], rows["R-2"]["disks"][0]["gib"]) == ("40", "80")
    rows = by_row(read(mig, *files(False))["rows"])
    assert rows["R-1"]["disks"] == [] and "more than once" in rows["R-1"]["notes"][0]


def test_an_export_without_the_list_of_machines_is_refused(mig, tmp_path):
    with pytest.raises(migrate.MigrateError, match="no tab vInfo"):
        read(mig, *sample.write_csv(tmp_path, ("vDisk",)))


# --------------------------------------------------------------------------- the import


def test_the_import_keeps_what_the_parser_needs(home, import_project, tmp_path, capsys, mig):  # noqa: F811
    folder = tmp_path / "export"
    folder.mkdir()
    direct = read(mig, sample.write_copy(tmp_path / "copy.md"))
    assert importcmd.run(home, import_project.code, [sample.write_xlsx(folder / "RVTools_export_all.xlsx")]) == 0
    capsys.readouterr()
    (copy,) = (home.outbox / fx.CUSTOMER_CODE).glob("F-*.md")
    fx.assert_no_fixture_name(copy.read_text(encoding="utf-8"), "the copy")
    doc = read(mig, copy)
    assert doc["missing"] == [] and doc["rows"] == direct["rows"]


def test_every_heading_of_an_export_stays_in_the_import():
    from awb.intake.engine import _Engine

    for words in ("SRM Placeholder", "Eagerly Scrub", "VMFS Upgradeable", "Numa Hotadd Exposed"):
        text = "## vInfo\n| VM | %s | Memory |\n| --- | --- | --- |\n| app-01 | False | 4096 |\n" % words
        engine = _Engine([], entry=True)
        engine.detect("F-TEST.0 detect", text)
        assert engine.sanitize(text, "F-TEST.0 output")[0] == text


# --------------------------------------------------------------------------- what stands in the way


def test_every_obstacle_of_the_sample_with_its_fact(mig):
    got = lines_of(read(mig, sample.write_copy(mig / "input" / "copy.md")))
    assert {(row, o["kind"], o["what"], o["facts"]) for row, found in got.items() for o in found if row != "all"} == {
        ("R-2", "prepare", "snapshots", "KB-Z4I7"),
        ("R-3", "check", "size of the image file", "KB-MXW6, KB-TPDJ, KB-S7TT"),
        ("R-4", "prepare", "disk too large", "KB-DGJI"),
        ("R-4", "prepare", "disk too large for the image import", "KB-MXW6"),
        ("R-5", "prepare", "operating system and flavor", "KB-GZPY, KB-ZGOO"),
        ("R-6", "prepare", "UEFI", "KB-YK4H, KB-6KHR"),
        ("R-6", "prepare", "Secure Boot", "KB-PJIW"),
        ("R-7", "prepare", "shared disk", "KB-4WQV, KB-O5CS, KB-4K2X"),
        ("R-8", "ask the customer", "raw device disk", ""),
        ("R-9", "prepare", "many disks", "KB-DMN5"),
        ("R-10", "leave out?", "powered off", ""),
        ("R-11", "check", "USB device", "KB-R5NU"),
    }
    assert "32768 GiB" in got["R-4"][0]["reason"] and "40960 GiB (43980 GB)" in got["R-4"][0]["reason"]
    assert {o["what"] for o in got["all"]} == {"operating system in the import list", "end of support",
                                               "passthrough devices"}


def test_a_limit_is_the_number_of_the_fact_of_now(mig):
    inv = read(mig, sample.write_copy(mig / "input" / "copy.md"))
    larger = sample.entry("KB-DGJI", sample.FACTS["KB-DGJI"][0].replace("32,768", "65,536"))
    assert "disk too large" not in {o["what"] for o in lines_of(inv, sample.facts({"KB-DGJI": larger}))["R-4"]}
    old = sample.entry("KB-DGJI", expires="2026-01-01")
    assert lines_of(inv, sample.facts({"KB-DGJI": old}))["R-4"][0]["facts"] == "KB-DGJI (expired, check again)"
    merged = sample.entry("KB-DGJI", retired="2026-12-24", why="merged into KB-ABCD")
    into = sample.entry("KB-ABCD", sample.FACTS["KB-DGJI"][0])
    found = lines_of(inv, sample.facts({"KB-DGJI": merged, "KB-ABCD": into}))["R-4"][0]
    assert (found["what"], found["facts"]) == ("disk too large", "KB-ABCD")


def test_without_the_facts_every_limit_is_a_check_and_no_number_is_named(mig):
    inv = read(mig, sample.write_copy(mig / "input" / "copy.md"))
    got = lines_of(inv, sample.facts(dict.fromkeys(sample.FACTS)))
    for row, found in got.items():
        for o in found:
            assert o["kind"] != "prepare" and o["facts"] == "", o
    assert "no fact gives the limit of" in got["R-4"][-1]["reason"] or any(
        "no fact gives the limit of" in o["reason"] for o in got["R-4"])


@pytest.mark.parametrize("mib, flagged", [(122070, False), (122071, True)])
def test_the_import_limit_in_gb_is_compared_with_a_disk_in_gib_in_bytes(mig, mib, flagged):
    row = read(mig, sample.write_copy(mig / "input" / "copy.md"))["rows"][0]
    row["disks"] = [{"label": "", "gib": str(rvtools.number(str(mib)) / 1024), "thin": True, "raw": False, "raw_mode": "",
                     "shared": False}]
    assert bool(lines_of({"rows": [row]}).get("R-1")) is flagged       # 128 GB are 122070.3 MiB


@pytest.mark.parametrize("os_, what", [
    ("Microsoft Windows Server 2025 (64-bit)", "operating system not supported"),
    ("Microsoft Windows Server 2008 (32-bit)", "operating system not supported"),
    ("Microsoft Windows 11 (64-bit)", "operating system not supported"),
    ("Microsoft Windows Server 2016 or later (64-bit)", "Windows version"),
    ("Microsoft Windows Server 2012 (64-bit)", "operating system and flavor"),
    ("", "operating system unknown"), ("Microsoft Windows 10 (64-bit)", None),
    ("Microsoft Windows Server 2008 R2 (64-bit)", None), ("Microsoft Windows Server 2022 (64-bit)", None)])
def test_the_operating_system_against_the_import_list(mig, os_, what):
    row = read(mig, sample.write_copy(mig / "input" / "copy.md"))["rows"][0] | {"os": os_}
    assert [o["what"] for o in lines_of({"rows": [row]}).get("R-1", [])] == ([what] if what else [])


def test_the_same_disk_file_on_two_machines_is_shared(mig, tmp_path):
    text = sample.write_copy(tmp_path / "copy.md").read_text(encoding="utf-8")
    text = text.replace("%s-app-01/%s-app-01_1.vmdk" % ((fx.CUSTOMER_CODE,) * 2),
                        "%s-web-01/%s-web-01_1.vmdk" % ((fx.CUSTOMER_CODE,) * 2))
    (tmp_path / "copy.md").write_text(text, encoding="utf-8")
    got = lines_of(read(mig, tmp_path / "copy.md"))
    assert got["R-1"][0]["what"] == "shared disk" and "shared disk" in {o["what"] for o in got["R-2"]}


def test_templates_and_placeholders_are_proposed_to_leave_out(mig):
    row = read(mig, sample.write_copy(mig / "input" / "copy.md"))["rows"][0]
    got = lines_of({"rows": [row | {"template": True, "placeholder": True}]})["R-1"]
    assert [(o["kind"], o["what"]) for o in got] == [("leave out?", "template"), ("leave out?", "placeholder")]


# --------------------------------------------------------------------------- the phases


def test_the_command_reads_maps_and_the_gate_wants_a_word_on_every_obstacle(mig, capsys):
    copy = sample.write_copy(mig / "input" / "copy.md")
    code, out, _ = run(["migrate", "--project", str(mig), "inventory", str(copy)], capsys)
    assert code == 0 and "12 machines (vmware)" in out and "stands in the way of: R-2, R-3" in out
    code, out, _ = run(["migrate", "--project", str(mig), "obstacles"], capsys)
    assert code == 0 and "R-2   prepare: snapshots" in out and "[KB-Z4I7]" in out
    notes = mig / "migration" / "discover.md"
    notes.write_text("R-2 R-3 R-4 R-5 R-6 R-7 R-8 R-9 R-10\n", encoding="utf-8")
    assert migrate.done(mig, "discover") == ["discover.md does not say what stands in the way of R-11"]
    notes.write_text("R-2 R-3 R-4 R-5 R-6 R-7 R-8 R-9 R-10 R-11\n", encoding="utf-8")
    assert migrate.done(mig, "discover") == []
    rows = by_row(migrate.map_rows(migrate.load_inventory(mig), classes()))
    assert (rows["R-2"]["tcp_class"], rows["R-2"]["flavor"]) == ("general-dedicated", "c7n.xlarge.4")
    assert (rows["R-3"]["tcp_class"], rows["R-3"]["flavor"]) == ("memory", "m7n.2xlarge.8")
    path = mig / "migration" / "obstacles.tsv"
    path.write_text(path.read_text(encoding="utf-8") + "\n", encoding="utf-8")
    assert migrate.load_state(mig)["phases"][0]["state"] == "stale"


def test_obstacles_of_an_older_inventory_do_not_pass_the_gate(mig, tmp_path):
    read(mig, sample.write_copy(tmp_path / "copy.md"))
    migrate.write_obstacles(mig, sample.facts())
    read(mig, sample.write_copy(tmp_path / "old.md", old=True))
    (mig / "migration" / "discover.md").write_text(" ".join("R-%d" % n for n in range(1, 13)), encoding="utf-8")
    assert "older than the inventory" in migrate.done(mig, "discover")[0]


def test_one_inventory_mixes_azure_and_vmware(mig, tmp_path):
    azure = tmp_path / "azure.csv"
    azure.write_text(CSV, encoding="utf-8")
    doc = read(mig, azure, sample.write_copy(tmp_path / "copy.md"))
    ids = [r["row"] for r in doc["rows"]]
    assert doc["source"] == "mixed" and ids == ["R-%d" % n for n in range(1, 21)]
    rows = by_row(migrate.map_rows(doc, classes()))
    assert rows["R-1"]["family"] == "D" and rows["R-9"]["family"] == "vmware-general"
    assert not any(re.fullmatch(r"R-[1-8]", row) for row in lines_of(doc))


def test_the_worked_example_of_the_docs_is_the_sample(tmp_path):
    from pathlib import Path

    committed = Path(__file__).resolve().parents[1] / "docs" / "examples" / "rvtools-sample.md"
    assert committed.read_text(encoding="utf-8") == sample.write_copy(tmp_path / "copy.md").read_text(encoding="utf-8")
