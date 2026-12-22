"""F3 of the leak analysis of 2026-12-22 (awb/tcp/dataset.py): the look back at the public release before a build, the alarm
for a public fact that is withheld now, no text of it in the changelog, and no key alias or project code in a source
line. Every name is invented (tests/fixtures.py)."""
from __future__ import annotations

import json
from datetime import date

import pytest

from awb import cli, codes, kb, kbreview, labnames
from awb.tcp import dataset, keys
from tests import fixtures as fx
from tests.test_dataset import S_OBS, facts, live, new  # noqa: F401 (fixtures)

DAY1, DAY2 = date(2026, 10, 8), date(2026, 10, 15)
LEAK = "A server renamed to %s answers 200" % fx.LAB_SERVER


@pytest.fixture
def mails(monkeypatch):
    sent: list[tuple[str, str]] = []
    monkeypatch.setattr(keys, "send_mail", lambda subject, text: sent.append((subject, text)) or "sent")
    return sent


@pytest.fixture
def project(home):
    home.projects_register.write_text(
        "code\tkind\tcustomer\tplatform\tpath\tmemory_key\tstate\tcreated\n"
        "tcp-q7m4\tpoc\t%s\ttcp\t/x\t-x\tactive\t2026-10-01\n" % fx.CUSTOMER_CODE)
    return home


def release(home, out, day=DAY1):
    built = dataset.build(home, out=out, today=day)
    kbreview.record_release(built.folder)
    return built


def register(home, form: str) -> None:
    with open(home.register, "a", encoding="utf-8") as f:
        f.write("\t".join(("PART-QVB2", "PART", form, fx.TODAY, "active")) + "\n")


def rows(built) -> dict[str, dict]:
    text = (built.folder / "CHANGES.jsonl").read_text()
    return {r["id"]: r for r in map(json.loads, text.splitlines()) if r.get("id")}


def test_a_name_registered_after_the_release_stops_the_next_build_as_a_public_leak(home, facts, tmp_path, mails, capsys):  # noqa: F811
    bad = new(LEAK, grade="live")
    release(home, tmp_path / "ds")
    register(home, fx.LAB_ACRONYM)
    args = ["dataset", "build", "--out", str(tmp_path / "ds"), "--date", "2026-10-15"]
    assert cli.main(args) == 1
    said = "".join(capsys.readouterr())
    assert "public-leak: the release of 2026-10-08" in said and "RELEASED.jsonl: name at line" in said and bad.id in said
    assert fx.LAB_ACRONYM.lower() not in said.lower() and not (tmp_path / "ds" / "tcp-facts-2026-10-15").exists()
    assert len(mails) == 1 and "PUBLIC LEAK" in mails[0][0] and bad.id in mails[0][1]
    assert fx.LAB_ACRONYM.lower() not in "".join(mails[0]).lower()
    kb.retire(bad.id, "the example named a server")                # repaired inside, still public: still a leak
    assert cli.main(args) == 1


def test_the_name_in_the_released_changelog_alone_is_found_too(home, facts, tmp_path):  # noqa: F811
    release(home, tmp_path / "ds")
    path = tmp_path / "ds" / "RELEASED-CHANGES.jsonl"
    with open(path, "a", encoding="utf-8") as f:
        f.write(json.dumps({"release": "2026-10-08", "since": "2026-10-01", "change": "retired", "id": "KB-AB2C",
                            "old_statement": LEAK, "old_grade": "live", "tags": ["ecs"]}) + "\n")
    register(home, fx.LAB_ACRONYM)
    with pytest.raises(dataset.PublicLeak, match=r"RELEASED-CHANGES.jsonl: name at line \d+ \(KB-AB2C\)"):
        dataset.build(home, out=tmp_path / "ds", today=DAY2)


def test_a_public_fact_withheld_now_is_named_and_its_text_leaves_the_changelog(home, facts, tmp_path, mails, capsys):  # noqa: F811
    bad = new(LEAK, grade="live")
    release(home, tmp_path / "ds")
    labnames.add([(fx.LAB_SERVER, "tcp-10491", "tcp-q7m4", "2026-10-09")])
    assert cli.main(["dataset", "build", "--out", str(tmp_path / "ds"), "--date", "2026-10-15"]) == 0
    said = capsys.readouterr().out
    assert "PUBLIC BEFORE, WITHHELD NOW: %s (resource name)" % bad.id in said and "resource name 1" in said
    assert fx.LAB_ACRONYM not in said and "owner mail sent" in said
    assert len(mails) == 1 and "%s (resource name)" % bad.id in mails[0][1] and fx.LAB_ACRONYM not in mails[0][1]
    folder = tmp_path / "ds" / "tcp-facts-2026-10-15"
    row = next(r for r in map(json.loads, (folder / "CHANGES.jsonl").read_text().splitlines()) if r.get("id") == bad.id)
    assert row["change"] == "retired" and row["withdrawn"] is True and "old_statement" not in row
    for f in folder.rglob("*"):
        assert not f.is_file() or fx.LAB_ACRONYM.encode() not in f.read_bytes(), f.name
    dataset.changes_check(folder)                                  # the put takes the changelog without the text


def test_the_put_refuses_a_withdrawn_row_whose_other_fields_were_changed(home, facts, tmp_path):  # noqa: F811
    bad = new(LEAK, grade="live")
    release(home, tmp_path / "ds")
    labnames.add([(fx.LAB_SERVER, "tcp-10491", "tcp-q7m4", "2026-10-09")])
    built = dataset.build(home, out=tmp_path / "ds", today=DAY2)
    path = built.folder / "CHANGES.jsonl"
    text = path.read_text()
    path.write_text(text.replace('"old_grade": "live"', '"old_grade": "docs"'))
    with pytest.raises(dataset.DatasetError, match="is not what the last release"):
        dataset.changes_check(built.folder)
    path.write_text(text.replace('"id": "%s"' % bad.id, '"id": "%s", "old_statement": "a text"' % bad.id))
    with pytest.raises(dataset.DatasetError, match="is not what the last release"):
        dataset.changes_check(built.folder)


def test_an_amended_fact_gives_no_old_text_with_a_resource_name(home, facts, tmp_path):  # noqa: F811
    bad = new(LEAK, grade="live")
    release(home, tmp_path / "ds")
    kb.amend(bad.id, "A server renamed to NAME-WITH-HYPHENS answers 200", today=DAY2)
    labnames.add([(fx.LAB_SERVER, "tcp-10491", "tcp-q7m4", "2026-10-09")])
    built = dataset.build(home, out=tmp_path / "ds", today=DAY2)
    row = rows(built)[bad.id]
    assert row["change"] == "amended" and row["withdrawn"] is True and "old_statement" not in row
    assert "NAME-WITH-HYPHENS" in row["statement"] and built.taken_back == []
    dataset.changes_check(built.folder)


def test_a_fact_retired_by_hand_keeps_its_last_text_and_raises_no_alarm(home, facts, tmp_path, mails):  # noqa: F811
    release(home, tmp_path / "ds")
    gone = next(e for e in kb.load() if e.statement == S_OBS)
    kb.retire(gone.id, "wrong")
    built = dataset.build(home, out=tmp_path / "ds", today=DAY2)
    assert rows(built)[gone.id]["old_statement"] == S_OBS and built.taken_back == [] and mails == []


def test_a_key_alias_of_a_customer_tenant_leaves_as_a_customer_tenant(project, facts, tmp_path):  # noqa: F811
    a = new("The image import of a 80 GB disk takes 15 minutes in eu-de", grade="live", tags=["ims"],
            source="live call on q7m4-key, 2026-10-07")
    b = new("A listener keeps its idle timeout over a restart in eu-de", grade="live", tags=["elb"],
            source="live read on tenant q7m4-ro, 2026-10-07")
    built = dataset.build(project, out=tmp_path / "ds", today=DAY1)
    out = {r["id"]: r for r in kbreview.read_facts(built.folder / "facts.jsonl")}
    assert out[a.id]["source"] == "live call on a customer tenant, 2026-10-07"
    assert out[b.id]["source"] == "live read on a customer tenant, 2026-10-07"
    assert not any("q7m4" in f.read_text() for f in built.folder.glob("*.*") if f.suffix in (".md", ".jsonl", ".json"))


@pytest.mark.parametrize("token", ["ecs-q7m4-game", "tcpq7m4-g1", "tcp_q7m4", "q7m4-lab"])
def test_a_project_code_inside_a_token_is_withheld_and_refused_by_the_scan_after_the_build(project, facts, tmp_path,  # noqa: F811
                                                                                     monkeypatch, token):
    e = new("A flavor change of a running server needs a stop first in eu-de", grade="live",
            source="live call on test-00001, %s, 2026-10-07" % token)
    built = dataset.build(project, out=tmp_path / "ds", today=DAY1)
    assert built.left.held == {e.id: "project code"}
    assert e.id not in {r["id"] for r in kbreview.read_facts(built.folder / "facts.jsonl")}
    monkeypatch.setattr(kb, "exit_reasons", lambda entries, register_path=None: (list(entries), {}))
    with pytest.raises(dataset.DatasetError, match="a project code was left in"):
        dataset.build(project, out=tmp_path / "ds2", today=DAY1)


def test_four_letters_that_are_no_code_and_a_fact_id_are_no_finding():
    ours = {"q7m4", "game"}
    assert codes.code_parts("ecs-r6tj-host, KB-Q7M4, q7m4 alone and the game", ours) == 0
    assert codes.code_parts("ecs-q7m4-host", set()) == 0 and codes.code_parts("TCP-Q7M4", ours) == 1


def test_a_script_name_leaves_the_source_of_a_live_call():
    said = dataset.public_source("live calls on a TCP test tenant, eu-de, 2026-10-27 (gaps.py G1)", "live", "2026-10-27")
    assert said == "live calls on a TCP test tenant, eu-de, 2026-10-27"
    said = dataset.public_source("live calls on a TCP test tenant, 2026-10-28, obs.py steps L and B0 to B2", "live", "2026-10-28")
    assert said == "live calls on a TCP test tenant, 2026-10-28"
    kept = "docs mirror, the example sign.py of the API guide"
    assert dataset.public_source(kept, "docs", "2026-10-28") == kept


@pytest.mark.parametrize("name, broken", [
    ("scan_people", lambda files, values, register_path: []),
    ("code_left", lambda text, ours: False),
])
def test_a_scan_that_cannot_find_its_own_plant_builds_nothing(home, facts, tmp_path, monkeypatch, name, broken):  # noqa: F811
    release(home, tmp_path / "ds")
    monkeypatch.setattr(dataset, name, broken)
    with pytest.raises(dataset.DatasetError, match="failed its own test"):
        dataset.build(home, out=tmp_path / "ds", today=DAY2)


def test_a_build_without_a_list_of_resource_names_says_so(home, facts, tmp_path):  # noqa: F811
    lines = "\n".join(dataset.build(home, out=tmp_path / "ds", today=DAY1).lines)
    assert "resource names: none known, so no fact was checked for one" in lines
