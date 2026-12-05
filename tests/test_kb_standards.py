"""The owner's word of 2026-12-04 (ask 2026-12-04-tcp-xjg4-12): no BSI recommendation and no standards data in the
facts. `awb kb add` and its siblings refuse such a fact, the export and the dataset build leave out one that is in
the knowledge base already and the build names its id. A fact that names a standard TCP implements or a certificate
TCP holds stays a fact."""
from __future__ import annotations

from dataclasses import replace
from datetime import date

import pytest

from awb import cli, kb
from awb.tcp import dataset
from tests.test_dataset import RAW, snapshot

TODAY = date(2026, 12, 5)
RFC_PAGE = "https://www.rfc-editor.org/rfc/rfc0000.txt, fetched 2026-12-03"
BSI_PAGE = "https://www.bsi.bund.de/EN/Themen/technical-guidelines/page.html, fetched 2026-12-03"
S_RFC = "A standards track document defines three hybrid key exchange groups for TLS 1.3"
S_ELB = "A dedicated ELB listener in eu-de accepts the key exchange group X25519 in TLS 1.3"
S_BSI = "The BSI recommends two hybrid key exchange groups for TLS 1.3 from its next version on"


def new(statement: str, **kw) -> kb.Entry:
    args = dict(scope="tcp", tags=["security"], grade="docs", cls="stable", source="docs mirror, user guide",
                today=TODAY, checked=TODAY)
    args.update(kw)
    return kb.add(statement, **args)


def planted(statement: str, **change) -> kb.Entry:
    """An entry that is in the knowledge base from before the rule: written as a clean fact, then its file changed."""
    e = new(statement)
    e = replace(e, **change)
    e.path.write_text(kb.render(e), encoding="utf-8")
    return e


@pytest.mark.parametrize("statement, source, grade, word", [
    (S_RFC, RFC_PAGE, "docs", "rfc-editor.org"),
    (S_RFC, BSI_PAGE, "said", "bsi.bund.de"),
    (S_RFC, "https://datatracker.ietf.org/doc/x, fetched 2026-12-03", "docs", "ietf.org"),
    (S_BSI, "docs mirror, user guide", "docs", "recommendation"),
    ("ELB policy tls-1-2-strict follows TR-02102-2 in its cipher list", "docs mirror, user guide", "docs",
     "recommendation"),
    ("The key lengths recommended by NIST are the default of a KMS key", "docs mirror, user guide", "docs",
     "recommendation"),
])
def test_add_refuses_standards_data_and_names_the_site_never_the_text(home, statement, source, grade, word):
    with pytest.raises(kb.Refused) as ref:
        new(statement, source=source, grade=grade)
    text = " ".join(ref.value.reasons)
    assert word in text and "the owner's word of 2026-12-04" in text
    assert statement not in text and "rfc0000" not in text
    assert not (home.kb / "entries").exists() or not list((home.kb / "entries").glob("KB-*.md"))


@pytest.mark.parametrize("statement, source, grade", [
    # a TCP fact may name the standard it implements, and a live call is TCP's own answer whatever it cites
    ("TCP DNS answers a DNSKEY record set with 400, which the RFC 8901 multi-signer model needs",
     "live test on a test tenant", "live"),
    (S_ELB, "live call, compared with https://www.rfc-editor.org/rfc/rfc0000.txt", "live"),
    # a certificate the platform holds is a TCP fact, also when the list of the body is one of its sources
    ("BSI C5:2020 Type 2 attestation is held for the platform", "https://www.t-cloud-public.com/en/certifications",
     "docs"),
    ("The IT-Grundschutz certification is in progress", "BSI list (bsi.bund.de, list.html) and "
     "https://www.t-cloud-public.com/en/blog/x", "docs"),
    ("TCP is listed as certified for ISO/IEC 27001 and 27017", "https://www.t-cloud-public.com/en/certifications",
     "docs"),
    ("AWS load balancers offer secp384r1 only in strict RFC 9151 policies", "https://docs.aws.amazon.com/x", "docs"),
])
def test_a_tcp_fact_that_names_a_standard_or_a_certificate_is_added(home, statement, source, grade):
    assert new(statement, source=source, grade=grade).id.startswith("KB-")


def test_amend_recheck_renew_and_merge_refuse_to_turn_a_fact_into_standards_data(home):
    e = new(S_ELB)
    with pytest.raises(kb.Refused) as ref:
        kb.amend(e.id, S_BSI, today=TODAY)
    assert "recommendation" in " ".join(ref.value.reasons)
    with pytest.raises(kb.Refused) as ref:
        kb.recheck(e.id, grade="docs", source=RFC_PAGE, today=TODAY)
    assert "rfc-editor.org" in " ".join(ref.value.reasons)
    with pytest.raises(kb.Refused) as ref:
        kb.renew(e.id, source="https://www.bsi.bund.de/EN/page.html", today=TODAY)
    assert "bsi.bund.de" in " ".join(ref.value.reasons)
    assert kb.get(e.id).statement == S_ELB and kb.get(e.id).source == "docs mirror, user guide"
    # a recheck by a live call may cite the standard beside it
    assert kb.recheck(e.id, grade="live", source="live call, read against " + RFC_PAGE, today=TODAY).grade == "live"


def test_verify_finds_a_standards_entry_and_passes_a_retired_one(home):
    e = planted(S_RFC, source=RFC_PAGE)
    reasons = [why for _, why in kb.verify([e.path])]
    assert len(reasons) == 1 and "rfc-editor.org" in reasons[0]
    kb.retire(e.id, "the owner's word of 2026-12-04: no standards data in the facts", today=TODAY)
    assert kb.verify([e.path]) == []


def test_the_export_leaves_out_a_standards_entry_and_counts_it(home):
    keep = new(S_ELB)
    planted(S_RFC, source=RFC_PAGE)
    records, left = kb.export(today=TODAY)
    assert [r["id"] for r in records] == [keep.id] and left["standards data"] == 1


def test_the_dataset_build_leaves_it_out_and_names_its_id(home, tmp_path, capsys, monkeypatch):
    from types import SimpleNamespace
    from awb.tcp import price
    monkeypatch.setattr(price, "fetch", lambda service, region: SimpleNamespace(
        records=[price.Record.from_raw(r) for r in [RAW] if r["productIdParameter"] == service]))
    snapshot(home, "eu-de", "2026-12-04", [RAW])
    keep = new(S_ELB)
    gone = planted(S_RFC, source=RFC_PAGE)
    retired = planted("A guideline page lists the groups of its next version", source=BSI_PAGE)
    kb.retire(retired.id, "the owner's word of 2026-12-04: no standards data in the facts", today=TODAY)
    assert cli.main(["dataset", "build", "--out", str(tmp_path / "ds"), "--date", "2026-12-05"]) == 0
    out = capsys.readouterr().out
    assert "standards data 1" in out
    assert "standards data, to retire with awb kb retire: %s" % gone.id in out and retired.id not in out
    facts = (tmp_path / "ds" / "tcp-facts-2026-12-05" / "facts.jsonl").read_text(encoding="utf-8")
    assert keep.id in facts and gone.id not in facts and "rfc-editor" not in facts


def test_the_build_proves_the_check_first_and_fails_closed_without_the_rules(home, tmp_path, monkeypatch):
    dataset._prove_standards()
    monkeypatch.setattr(kb, "STANDARDS_FILE", tmp_path / "missing.txt")
    with pytest.raises(dataset.DatasetError):
        dataset._prove_standards()
    with pytest.raises(kb.KBError):
        new(S_ELB)
    weak = tmp_path / "weak.txt"
    weak.write_text("host example.org\ntext \\bnothing-of-this-kind\\b\n", encoding="utf-8")
    monkeypatch.setattr(kb, "STANDARDS_FILE", weak)
    with pytest.raises(dataset.DatasetError) as err:
        dataset._prove_standards()
    assert "failed its own test" in str(err.value)


def test_the_rules_file_holds_the_bodies_and_no_site_of_the_platform_as_a_body():
    hosts, own, texts = kb.standards_rules()
    assert {"bsi.bund.de", "rfc-editor.org", "nist.gov", "iso.org"} <= set(hosts)
    assert "t-cloud-public.com" in own and not set(hosts) & set(own) and len(texts) >= 3
