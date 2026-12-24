"""Three small faults of 2026-12-24: the tenant mode typed on another machine, the dedicated host in an estimate whose
fact is gone and the Oracle edition that was asked although the customer had named it."""
from __future__ import annotations

import socket

import pytest

from awb.tcp import licences, migrate, price, readonly
from tests import rvtools_sample as sample
from tests.test_migrate_licences import MORE, FakeFetch, by_row
from tests.test_migrate_vmware import mig, read  # noqa: F401 (fixture)
from tests.test_review import project  # noqa: F401 (fixture)
from tests.test_tw_tenant_write import KEYED, owner_conf  # noqa: F401 (fixture)


def test_a_mode_typed_on_a_machine_without_customer_tenants_names_the_machine(tmp_path, monkeypatch):
    monkeypatch.setattr(readonly.config, "is_work_user", lambda: False)
    monkeypatch.setattr("awb.vault.in_assistant_session", lambda *a, **k: False)
    monkeypatch.setattr(socket, "gethostname", lambda: "invented-laptop")
    conf = tmp_path / "keys.conf"
    conf.write_text("", encoding="utf-8")
    with pytest.raises(readonly.ReadonlyError) as err:
        readonly.set_mode("cust-ro", "readonly", settings_path=conf)
    said = str(err.value)
    assert said.startswith("nothing changed: cust-ro is not a customer tenant here")
    assert "this machine is invented-laptop, and its keys.conf holds no customer tenant" in said
    assert "Workbench host is another machine, run the command there" in said
    assert conf.read_text(encoding="utf-8") == ""


def test_a_mistyped_alias_on_the_host_shows_the_customer_tenants_it_holds(owner_conf):  # noqa: F811
    before = owner_conf.read_text(encoding="utf-8")
    with pytest.raises(readonly.ReadonlyError) as err:
        readonly.set_mode(KEYED + "x", "readonly")
    assert "its keys.conf holds the customer tenants " in str(err.value) and KEYED in str(err.value).split("holds")[1]
    assert owner_conf.read_text(encoding="utf-8") == before


def estimated(folder, facts) -> tuple[dict, str]:
    read(folder, sample.write_copy(folder / "input" / "copy.md"))
    rows = migrate.map_rows(migrate.load_inventory(folder), migrate.flavors_from_records(MORE))
    migrate.write_mapping(folder, rows, "eu-de", "price API, fetched 2026-09-30 06:00 UTC")
    res = migrate.estimate(folder, lambda region: FakeFetch(MORE), "PAYG", facts=facts)
    return by_row(res["rows"]), (folder / "migration" / "estimate-PAYG.tsv").read_text(encoding="utf-8")


def test_the_estimate_tells_the_dedicated_host_only_while_its_fact_stands(mig):  # noqa: F811
    lines, text = estimated(mig, sample.facts())
    assert lines["R-3"]["licence"] == licences.OWN_HOST and "run on a dedicated host only" in text
    price_ = lines["R-3"]["line_total"]
    gone = sample.facts({"KB-SOBG": sample.entry("KB-SOBG", expires="2026-01-01")})
    lines, text = estimated(mig, gone)
    assert lines["R-3"]["licence"] == licences.UNDECIDED and "dedicated host" not in text
    assert lines["R-3"]["line_total"] == price_, "the Windows row stays, a missing fact makes nothing cheaper"


def test_the_estimate_command_reads_the_facts(mig, monkeypatch):  # noqa: F811
    estimated(mig, sample.facts())
    seen = []
    monkeypatch.setattr(migrate, "estimate", lambda *a, **k: seen.append((a, k)) or {
        "rows": [], "left_out": [], "total": None, "calc": None, "total_own": None, "calc_own": None, "open": []})
    monkeypatch.setattr(price, "fetch", lambda *a, **k: FakeFetch(MORE))
    monkeypatch.chdir(mig)
    migrate.main(["estimate"])
    assert seen and any(isinstance(x, migrate.rvtools.Facts) for x in list(seen[0][0]) + list(seen[0][1].values()))


@pytest.mark.parametrize("software, named", [
    ("Oracle Database 19c Enterprise", True), ("Oracle 19c Standard Edition 2", True), ("Oracle DB SE2", True),
    ("Oracle Database 19c", False), ("Oracle", False), ("SQL Server 2019 Enterprise, Oracle Database 19c", False),
    ("Oracle Database 19c, SQL Server 2019 Standard", False)])
def test_the_edition_of_oracle_is_asked_only_when_it_is_not_named(mig, software, named):  # noqa: F811
    read(mig, sample.write_copy(mig / "input" / "copy.md"))
    inv = migrate.load_inventory(mig)
    for row in inv["rows"]:
        if row["row"] == "R-12":
            row["software"] = software
    text = licences.render(inv, sample.facts(), migrate.os_tier, "stamp")
    assert ("which edition of Oracle Database" in text) is not named
