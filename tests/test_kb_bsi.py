"""The owner's word of 2026-12-05, which narrows his word of 2026-12-04 (ask 2026-12-04-tcp-xjg4-12): "Facts may well
say what can and should be done in TCP on such a topic, but facts must never name the BSI recommendations or quote
them in any way." A fact of the scope tcp whose statement, tried text or source words name the BSI in any form, or
whose source is a BSI page, is refused by `awb kb add` and its siblings; the export and the dataset build leave out
one that is in the knowledge base already and the build names its id. What TCP can do and what to set in TCP is a
fact, also as advice, and other standards bodies (an RFC, IETF or NIST page, what they recommend) are allowed."""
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
DOCS = "docs mirror, user guide"
S_ELB = "A dedicated ELB listener in eu-de accepts the key exchange group X25519 in TLS 1.3"
S_PAGE = "A guideline page lists the hybrid key exchange groups of its next version"
S_NAMED = "The ELB policy tls-1-2-strict follows the BSI guideline in its cipher list"


def new(statement: str, **kw) -> kb.Entry:
    args = dict(scope="tcp", tags=["security"], grade="docs", cls="stable", source=DOCS, today=TODAY, checked=TODAY)
    args.update(kw)
    return kb.add(statement, **args)


def planted(clean: str, /, **change) -> kb.Entry:
    """An entry that is in the knowledge base from before the rule: written as a clean fact, then its file changed."""
    e = new(clean)
    e = replace(e, **change)
    e.path.write_text(kb.render(e), encoding="utf-8")
    return e


@pytest.mark.parametrize("statement", [
    S_NAMED,
    "The cipher list of the policy is BSI-konform",
    "The cipher list of the policy is bsi compliant",
    "The policy follows the list of the B.S.I. for TLS 1.2",
    "The policy follows the list of the B S I for TLS 1.2",
    "The policy follows the list of the Bundesamt für Sicherheit in der Informationstechnik",
    "The policy follows the list of the Bundesamt fuer Sicherheit in der Informationstechnik",
    "KRITIS status is a registration with the German Federal Office for Information Security",
    "The ELB policy tls-1-2-strict follows TR-02102-2 in its cipher list",
    "The ELB policy tls-1-2-strict follows TR 02102 in its cipher list",
    "A smart meter gateway on an ECS follows tr-03109 in its key lengths",
    "The platform is in the audit phase of its IT-Grundschutz procedure",
    "The platform is in the audit phase of its Grundschutz procedure",
    "A C5:2020 Type 2 attestation is held for the platform",
    "The platform holds an attestation along the Cloud Computing Compliance Criteria Catalogue",
])
def test_add_refuses_a_statement_that_names_the_bsi_in_any_form(home, statement):
    with pytest.raises(kb.Refused) as ref:
        new(statement, grade="live", source="live call on a test tenant")
    text = " ".join(ref.value.reasons)
    assert "the statement names the BSI (" in text and "the owner's word of 2026-12-05" in text
    assert statement not in text and "konform" not in text and "02102" not in text
    assert not (home.kb / "entries").exists() or not list((home.kb / "entries").glob("KB-*.md"))


@pytest.mark.parametrize("source, grade, word", [
    (BSI_PAGE, "docs", "the source is a BSI page (bsi.bund.de)"),
    # a BSI page beside a page of the platform, and under a live grade, is still a BSI page
    ("https://www.t-cloud-public.com/en/blog/x and bsi.bund.de, list.html", "docs",
     "the source is a BSI page (bsi.bund.de)"),
    ("live call, read against " + BSI_PAGE, "live", "the source is a BSI page (bsi.bund.de)"),
    ("the BSI list of ongoing procedures, read 2026-11-28", "docs", "the source names the BSI (1 place)"),
    ("TR-02102-2 version 2026-01, section 3", "docs", "the source names the BSI (1 place)"),
])
def test_add_refuses_a_bsi_source_and_names_the_site_never_the_text(home, source, grade, word):
    with pytest.raises(kb.Refused) as ref:
        new(S_PAGE, source=source, grade=grade)
    text = " ".join(ref.value.reasons)
    assert word in text and "technical-guidelines" not in text and "list.html" not in text


def test_add_refuses_a_tried_text_that_names_the_bsi(home):
    with pytest.raises(kb.Refused) as ref:
        new("Windows images cannot be imported as BMS images in eu-de", tags=["ims"],
            tried=["image import API call in eu-de", "read against the IT-Grundschutz module of the BSI"])
    assert "tried 2 names the BSI (2 places)" in " ".join(ref.value.reasons)


@pytest.mark.parametrize("statement, source, grade", [
    # what TCP can do and what to set in TCP is a fact, also as advice
    ("Set the system policy tls-1-2-strict on a dedicated ELB listener to drop the CBC suites", DOCS, "docs"),
    ("A dedicated ELB listener should carry a custom TLS policy with X25519 and P-384 only when SHA-1 signatures "
     "must go, because every system policy accepts them", "live call on a test tenant", "live"),
    ("Harden an Ubuntu ECS at first boot by locking the initial password in user_data", DOCS, "docs"),
    # other standards bodies are allowed: as a source and with what they recommend
    ("A standards track document defines three hybrid key exchange groups for TLS 1.3", RFC_PAGE, "docs"),
    (S_PAGE, "https://datatracker.ietf.org/doc/x, fetched 2026-12-03", "docs"),
    ("The key lengths recommended by NIST are the default of a KMS key", DOCS, "docs"),
    ("NIST SP 800-52 names the cipher suites a dedicated ELB policy offers in TLS 1.3",
     "https://csrc.nist.gov/pubs/sp/800/52/r2/final, fetched 2026-12-03", "docs"),
    ("TCP DNS answers a DNSKEY record set with 400, which the RFC 8901 multi-signer model needs",
     "live test on a test tenant", "live"),
    ("TCP is listed as certified for ISO/IEC 27001 and 27017", "https://www.t-cloud-public.com/en/certifications",
     "docs"),
    # the letters inside another word, a clean address of a page of the platform and c5 as a flavor family
    ("The website of a tenant runs on an ECS behind a dedicated ELB", DOCS, "docs"),
    ("TCP is listed with a SOC 2 Type 2 report",
     "https://www.t-cloud-public.com/de/produkte-services/core-services/zertifikate", "docs"),
    ("The flavor c5.large.2 and the other C5 flavors are listed for eu-nl", DOCS, "docs"),
    ("The obsutil command cp lists a part size, I/O errors end the copy", DOCS, "docs"),
])
def test_tcp_advice_and_the_other_standards_bodies_are_added(home, statement, source, grade):
    assert new(statement, source=source, grade=grade, tags=["ecs"]).id.startswith("KB-")


def test_amend_recheck_renew_and_merge_refuse_to_bring_the_bsi_into_a_fact(home):
    e = new(S_ELB)
    with pytest.raises(kb.Refused) as ref:
        kb.amend(e.id, S_NAMED, today=TODAY)
    assert "the statement names the BSI" in " ".join(ref.value.reasons)
    with pytest.raises(kb.Refused) as ref:
        kb.recheck(e.id, grade="live", source="live call, read against " + BSI_PAGE, today=TODAY)
    assert "the source is a BSI page (bsi.bund.de)" in " ".join(ref.value.reasons)
    with pytest.raises(kb.Refused) as ref:
        kb.recheck(e.id, grade="live", source="live call on a test tenant", tried=["compared with TR-02102-2"],
                   today=TODAY)
    assert "tried 1 names the BSI" in " ".join(ref.value.reasons)
    with pytest.raises(kb.Refused) as ref:
        kb.renew(e.id, source="https://www.bsi.bund.de/EN/page.html", today=TODAY)
    assert "the source is a BSI page (bsi.bund.de)" in " ".join(ref.value.reasons)
    other = planted("A WAF domain serves the certificate chain as it was uploaded", source=BSI_PAGE)
    with pytest.raises(kb.Refused) as ref:
        kb.merge(e.id, other.id, today=TODAY)
    assert "the source is a BSI page (bsi.bund.de)" in " ".join(ref.value.reasons)
    assert kb.get(e.id).statement == S_ELB and kb.get(e.id).source == DOCS
    # a recheck against an RFC page is taken
    assert kb.recheck(e.id, grade="docs", source=RFC_PAGE, today=TODAY).source == RFC_PAGE


def test_verify_finds_an_entry_that_names_the_bsi_and_passes_a_retired_one(home):
    e = planted(S_PAGE, source=BSI_PAGE)
    reasons = [why for _, why in kb.verify([e.path])]
    assert len(reasons) == 1 and "the source is a BSI page (bsi.bund.de)" in reasons[0]
    kb.retire(e.id, "the owner's word of 2026-12-05: a fact never names a BSI recommendation", today=TODAY)
    assert kb.verify([e.path]) == []
    assert kb.verify([planted(S_PAGE + " for TLS", source=RFC_PAGE).path]) == []


def test_the_export_leaves_out_an_entry_that_names_the_bsi_and_counts_it(home):
    keep = new(S_ELB)
    rfc = planted(S_PAGE, source=RFC_PAGE)
    planted("A guideline page lists two more groups", source=BSI_PAGE)
    planted("An attestation of the platform is renewed every 12 months", statement=S_NAMED)
    records, left = kb.export(today=TODAY)
    assert sorted(r["id"] for r in records) == sorted([keep.id, rfc.id]) and left["names the BSI"] == 2


def test_the_dataset_build_leaves_it_out_and_names_its_id(home, tmp_path, capsys, monkeypatch):
    from types import SimpleNamespace
    from awb.tcp import price
    monkeypatch.setattr(price, "fetch", lambda service, region: SimpleNamespace(
        records=[price.Record.from_raw(r) for r in [RAW] if r["productIdParameter"] == service]))
    snapshot(home, "eu-de", "2026-12-04", [RAW])
    keep = new(S_ELB)
    rfc = planted(S_PAGE, source=RFC_PAGE)
    gone = planted("An attestation of the platform is renewed every 12 months", statement=S_NAMED)
    tried = planted("The platform lists its certificates on one page",
                    tried=("certifications page, raw text: BSI C5 Typ II",))
    retired = planted("A guideline page lists two more groups", source=BSI_PAGE)
    kb.retire(retired.id, "the owner's word of 2026-12-05: a fact never names a BSI recommendation", today=TODAY)
    assert cli.main(["dataset", "build", "--out", str(tmp_path / "ds"), "--date", "2026-12-05"]) == 0
    out = capsys.readouterr().out
    assert "names the BSI 2" in out
    assert "facts that name the BSI, to amend or retire: %s" % ", ".join(sorted([gone.id, tried.id])) in out
    assert retired.id not in out
    facts = (tmp_path / "ds" / "tcp-facts-2026-12-05" / "facts.jsonl").read_text(encoding="utf-8")
    assert keep.id in facts and rfc.id in facts and "rfc-editor.org" in facts
    assert gone.id not in facts and tried.id not in facts and "BSI" not in facts and "bsi.bund" not in facts


def test_the_build_proves_the_check_first_and_fails_closed_without_the_rules(home, tmp_path, monkeypatch):
    dataset._prove_bsi()
    monkeypatch.setattr(kb, "BSI_FILE", tmp_path / "missing.txt")
    with pytest.raises(dataset.DatasetError):
        dataset._prove_bsi()
    with pytest.raises(kb.KBError):
        new(S_ELB)
    weak = tmp_path / "weak.txt"
    weak.write_text("host example.org\ntext \\bnothing-of-this-kind\\b\n", encoding="utf-8")
    monkeypatch.setattr(kb, "BSI_FILE", weak)
    with pytest.raises(dataset.DatasetError) as err:
        dataset._prove_bsi()
    assert "failed its own test" in str(err.value)
    wide = tmp_path / "wide.txt"
    wide.write_text("host bsi.bund.de\nhost rfc-editor.org\ntext BSI\n", encoding="utf-8")
    monkeypatch.setattr(kb, "BSI_FILE", wide)
    with pytest.raises(dataset.DatasetError) as err:
        dataset._prove_bsi()
    assert "failed its own test" in str(err.value)


def test_the_rules_file_holds_the_bsi_only():
    hosts, texts = kb.bsi_rules()
    assert hosts == ("bsi.bund.de",) and len(texts) >= 6
    text = kb.BSI_FILE.read_text(encoding="utf-8")
    assert "2026-12-05" in text and "\nhost rfc-editor.org" not in text and "\nhost nist.gov" not in text


def test_amend_with_a_new_source_takes_the_bsi_out_of_a_fact_in_one_step(home, capsys):
    """A fact from before the rule whose statement and source both name the BSI: amend keeps the old source and
    recheck the old statement, so neither could take it out alone. amend --source replaces both in one step,
    keeps the id and the grade and still refuses a new source that is a BSI page or names it."""
    e = planted(S_ELB, statement="The platform is in the audit phase of its IT-Grundschutz procedure",
                source="the BSI list of ongoing procedures and " + RFC_PAGE)
    clean = "The platform is in the audit phase of a national security certification"
    with pytest.raises(kb.Refused) as ref:
        kb.amend(e.id, clean, today=TODAY)
    assert "the source names the BSI" in " ".join(ref.value.reasons)
    with pytest.raises(kb.Refused) as ref:
        kb.amend(e.id, clean, source=BSI_PAGE, today=TODAY)
    assert "the source is a BSI page (bsi.bund.de)" in " ".join(ref.value.reasons)
    with pytest.raises(kb.Refused) as ref:
        kb.amend(e.id, clean, source="the Grundschutz list, " + RFC_PAGE, today=TODAY)
    assert "the source names the BSI" in " ".join(ref.value.reasons)
    assert cli.main(["kb", "amend", e.id, "--source", RFC_PAGE, clean]) == 0
    got = kb.get(e.id)
    assert (got.statement, got.source, got.grade, got.checked) == (clean, RFC_PAGE, e.grade, e.checked)
    assert kb.bsi_problems(got.statement, got.source, got.tried) == []


@pytest.mark.parametrize("source", [
    "https://www.t-cloud-public.com/en/blog/benefits/t-cloud-public-certified-according-to-bsi-c5-2020-and-soc-1",
    "https://www.t-cloud-public.com/en/blog/cloud-computing/t-cloud-public-applied-for-it-grundschutz",
    "vendor post www.t-cloud-public.com/en/blog/x_BSI_c5, read 2026-11-28",
    "https://example.org/a/Bundesamt-fuer-Sicherheit-in-der-Informationstechnik/b",
    "https://example.org/list?q=cloud%20computing%20compliance%20criteria%20catalogue",
])
def test_a_slug_in_the_address_of_the_source_names_the_bsi_too(home, source):
    """The dry build of 2026-12-07 carried bsi-c5 and it-grundschutz in the slugs of two sources of the platform's
    blog: every field leaves in the dataset, so the address is read as words as well. Fails on the old code, which
    read the addresses for the site only."""
    with pytest.raises(kb.Refused) as ref:
        new("A Type 2 cloud security attestation is held for the platform", source=source)
    assert "the source names the BSI (" in " ".join(ref.value.reasons)
    e = planted("A Type 2 cloud security attestation is held for the platform")
    e = replace(e, source=source)
    e.path.write_text(kb.render(e), encoding="utf-8")
    records, left = kb.export(today=TODAY)
    assert e.id not in {r["id"] for r in records} and left["names the BSI"] == 1


def test_a_tag_that_names_the_bsi_keeps_the_fact_out(home):
    e = planted("A Type 2 cloud security attestation is held for the platform", tags=("security", "grundschutz"))
    assert "tag 2 names the BSI" in " ".join(kb.bsi_problems(e.statement, e.source, e.tried, tags=e.tags))
    records, left = kb.export(today=TODAY)
    assert e.id not in {r["id"] for r in records} and left["names the BSI"] == 1
