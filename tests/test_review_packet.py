"""The review packet and the review channel (awb/reviewpacket.py): a model reviewer sees the artefact, the request
and the deterministic checks only, capped in size, and its verdict counts only when it came through the channel.

Every text is invented; the only names are those of tests/fixtures.py.
"""
from __future__ import annotations

import json
import subprocess
from pathlib import Path

import pytest

from awb import review, reviewpacket
from tests.test_review import NODE, WORKFLOW, needs_node, run_workflow, scenario  # noqa: F401
from tests.test_review import project  # noqa: F401
from tests.test_review_board import REQUEST_HARNESS, REQUEST_WORKFLOW, fill_all, spawn

TEXT = "The cluster of CUST-Q7M4 runs 3 nodes of s3.large.2 in eu-de.\n"
REQUEST = "How many nodes fit the quota of the test?\n"
NARRATIVE = "I checked everything twice and the text is certainly right."


def prepared(folder: Path, tmp_path: Path, *, name: str = "reply.md", text: str = TEXT, tier: int = 2,
             budget: int = 400) -> Path:
    d = folder / "deliverables" / name
    d.parent.mkdir(parents=True, exist_ok=True)
    d.write_text(text, encoding="utf-8")
    req = tmp_path / "request.txt"
    req.write_text(REQUEST, encoding="utf-8")
    review.init(d, req, tier, budget, force=True)
    review.write_claims(d)
    fill_all(folder, name)
    return d


def lens(d: Path, stem: str, data: dict) -> Path:
    project, rel = review.locate(d)
    ldir = review.review_dir(project, rel) / review.LENSES
    ldir.mkdir(parents=True, exist_ok=True)
    f = ldir / (stem + ".json")
    f.write_text(json.dumps(data), encoding="utf-8")
    return f


@pytest.fixture
def folder(home, register_path) -> Path:
    return spawn(home, register_path)


def test_the_packet_holds_the_artefact_the_request_and_the_checks_and_no_verdict_or_narrative(folder, tmp_path):
    d = prepared(folder, tmp_path)
    rdir = review.review_dir(folder, "reply.md")
    (rdir / "sources.md").write_text(NARRATIVE + "\n", encoding="utf-8")        # the author's account stays out
    meta = reviewpacket.build(d)
    pdir = rdir / reviewpacket.PACKET
    assert sorted(p.name for p in pdir.iterdir()) == ["checks.json", "claims.tsv", "contract.md", "deliverable.txt",
                                                      "packet.json"]
    assert (pdir / "deliverable.txt").read_text(encoding="utf-8") == TEXT
    assert REQUEST.strip() in (pdir / "contract.md").read_text(encoding="utf-8")
    head, *rows = (pdir / "claims.tsv").read_text(encoding="utf-8").splitlines()
    assert head.split("\t") == ["id", "line", "kind", "risk", "sentence", "evidence", "grade"]
    assert rows and all("supported" not in r for r in rows)
    assert json.loads((pdir / "checks.json").read_text(encoding="utf-8"))["l0"]["blocked"] is False
    assert all(NARRATIVE not in p.read_text(encoding="utf-8") for p in pdir.iterdir())
    assert meta["id"] == reviewpacket.packet_id(d, rdir) and meta["cap_tokens"] == 60000
    assert reviewpacket.channel_open(rdir)


def test_a_note_for_the_reviewer_is_capped_at_2000_characters(folder, tmp_path):
    d = prepared(folder, tmp_path)
    with pytest.raises(review.Refused, match="above the cap of 2000"):
        reviewpacket.build(d, "x" * 2001)
    reviewpacket.build(d, "short note")
    assert (review.review_dir(folder, "reply.md") / "packet" / "summary.md").read_text(encoding="utf-8") == \
        "short note"


def test_above_the_cap_the_review_refuses_and_asks_for_a_split_never_cuts_and_never_passes(folder, tmp_path):
    big = "plain words without any claim in them " * 7000 + "\n"
    assert len(big.encode("utf-8")) > reviewpacket.REVIEW_MAX_BYTES
    d = prepared(folder, tmp_path, name="big.md", text=big, budget=100000)
    rdir = review.review_dir(folder, "big.md")
    (rdir / "packet").mkdir()
    (rdir / "packet" / "deliverable.txt").write_text("an old packet\n", encoding="utf-8")
    with pytest.raises(reviewpacket.TooBig, match="split the deliverable"):
        reviewpacket.build(d)
    assert not (rdir / "packet").exists()                                      # no stale packet left behind
    res = review.run_pass(d)
    assert not res.passed and any("split the deliverable" in p for p in res.problems)
    assert not (rdir / review.RECORD).exists()
    small = prepared(folder, tmp_path, name="small.md")
    assert review.run_pass(small).passed


def test_a_verdict_counts_only_through_the_channel_on_the_text_of_now(folder, tmp_path):
    d = prepared(folder, tmp_path)
    rdir = review.review_dir(folder, "reply.md")
    pid = reviewpacket.build(d)["id"]
    good = {"kind": "platform", "packet": pid, "findings": []}
    f = lens(d, "platform-tcp", good)
    res = review.run_pass(d)                                                   # written by hand, never sealed
    assert not res.passed and any("did not come through the review channel" in p for p in res.problems)
    assert reviewpacket.seal(d) == (["platform-tcp.json"], [])
    assert review.run_pass(d).passed
    f.write_text(json.dumps(dict(good, findings=[{"severity": "minor", "summary": "edited"}])), encoding="utf-8")
    res = review.run_pass(d)                                                   # changed after the seal
    assert not res.passed and any("changed after its seal" in p for p in res.problems)
    assert reviewpacket.seal(d) == ([], ["platform-tcp.json"])                 # sealed once per packet
    lens(d, "platform-tcp", {"kind": "platform", "findings": []})              # unbound once a packet exists
    res = review.run_pass(d)
    assert not res.passed and any("not judged on the text and request of now" in p for p in res.problems)
    assert (rdir / reviewpacket.CHANNEL).read_text(encoding="utf-8").startswith("packet %s\n" % pid)


def test_the_author_cannot_close_a_finding_by_hand(folder, tmp_path):
    d = prepared(folder, tmp_path)
    pid = reviewpacket.build(d)["id"]
    lens(d, "platform-tcp", {"kind": "platform", "packet": pid, "findings": [
        {"id": "platform-tcp-1", "severity": "blocking", "outcome": "confirmed-fixed"}]})
    assert reviewpacket.seal(d) == ([], ["platform-tcp.json"])
    res = review.run_pass(d)
    assert not res.passed and any("closes a finding by hand" in p for p in res.problems)
    lens(d, "platform-tcp", {"kind": "platform", "packet": pid, "findings": [
        {"id": "platform-tcp-1", "severity": "blocking", "outcome": "open"}]})
    assert reviewpacket.seal(d) == (["platform-tcp.json"], [])
    res = review.run_pass(d)                                                   # a blocked end leaves it open
    assert not res.passed and review.status(folder)[0]["state"] != review.VALID


def test_a_verdict_on_an_older_text_does_not_count_after_a_rewrite(folder, tmp_path):
    d = prepared(folder, tmp_path)
    pid = reviewpacket.build(d)["id"]
    lens(d, "platform-tcp", {"kind": "platform", "packet": pid, "findings": []})
    reviewpacket.seal(d)
    assert review.run_pass(d).passed
    d.write_text(TEXT + "It also keeps one spare node.\n", encoding="utf-8")
    review.write_claims(d)
    fill_all(folder, "reply.md")
    res = review.run_pass(d)
    assert not res.passed and any("not judged on the text and request of now" in p for p in res.problems)
    new = reviewpacket.build(d)["id"]
    assert new != pid
    lens(d, "platform-tcp", {"kind": "platform", "packet": new, "findings": []})
    reviewpacket.seal(d)
    assert review.run_pass(d).passed


def test_seal_needs_a_packet_and_the_commands_answer(folder, tmp_path, capsys):
    d = prepared(folder, tmp_path)
    with pytest.raises(review.ReviewError, match="no packet"):
        reviewpacket.seal(d)
    assert review.main(["packet", str(d)]) == review.EXIT_OK
    assert "about" in capsys.readouterr().out
    note = tmp_path / "note.md"
    note.write_text("y" * 2500, encoding="utf-8")
    assert review.main(["packet", str(d), "--summary", str(note)]) == review.EXIT_FINDINGS
    assert review.main(["seal", str(d)]) == review.EXIT_OK


# --------------------------------------------------------------------------- the workflows read the packet


@needs_node
def test_with_a_packet_the_lenses_read_only_the_packet_and_the_record_step_seals(project, tmp_path):  # noqa: F811
    data = scenario(project)
    data["args"]["packet"] = "0123456789abcdef"
    out = run_workflow(tmp_path, data)
    agents = [c for c in out["calls"] if c["kind"] == "agent"]
    pdir = str(project / "reviews" / "offer.md" / "packet") + "/"
    for c in agents:
        if c["phase"] in ("Lenses", "Refute"):
            assert pdir + "deliverable.txt" in c["prompt"]
            assert str(project / "deliverables" / "offer.md") not in c["prompt"]
            assert "/reviews/offer.md/claims.tsv" not in c["prompt"]
            assert "account the author gave of the work" in c["prompt"]
        if c["phase"] == "Record":
            assert "awb review seal " + str(project / "deliverables" / "offer.md") in c["prompt"]
    assert all(json.loads(f["content"])["packet"] == "0123456789abcdef" for f in out["files"])
    assert "awb review packet" in out["result"]["next"] or "request check" in out["result"]["next"]
    plain = run_workflow(tmp_path, scenario(project))                         # a run without a packet is unbound
    assert all("packet" not in json.loads(f["content"]) for f in plain["files"])


@needs_node
def test_with_a_packet_the_request_check_reads_the_packet_without_verdicts(project, tmp_path):  # noqa: F811
    harness = tmp_path / "request-harness.js"
    harness.write_text(REQUEST_HARNESS, encoding="utf-8")
    scen = tmp_path / "request-scenario.json"
    scen.write_text(json.dumps({"args": {"project": str(project), "deliverable": "deliverables/offer.md",
                                         "date": "2026-12-06", "packet": "0123456789abcdef"},
                                "check": {"questions": [], "extra": [], "overclaims": []}}), encoding="utf-8")
    res = subprocess.run([NODE, str(harness), str(REQUEST_WORKFLOW), str(scen)], capture_output=True, text=True,
                         timeout=60)
    assert res.returncode == 0, res.stderr
    out = json.loads(res.stdout)
    check = [c["prompt"] for c in out["calls"] if c["kind"] == "agent" and c["phase"] == "Request check"][0]
    assert "/packet/contract.md" in check and "/packet/claims.tsv" in check and "/packet/deliverable.txt" in check
    assert "grade, verdict" not in check
    record = [c["prompt"] for c in out["calls"] if c["kind"] == "agent" and c["phase"] == "Record"][0]
    assert "awb review seal" in record
    assert json.loads(out["files"][0]["content"])["packet"] == "0123456789abcdef"


# --------------------------------------------------------------------------- the unbound count and the send gate


def test_the_record_counts_unbound_lenses_and_a_lens_naming_a_packet_is_checked_without_one(folder, tmp_path):
    d = prepared(folder, tmp_path)
    lens(d, "platform-tcp", {"kind": "platform", "findings": []})
    res = review.run_pass(d)
    assert res.passed and res.record["unbound"] == 1
    lens(d, "partner", {"kind": "partner", "packet": "0123456789abcdef", "findings": []})
    res = review.run_pass(d)                                                   # names a packet: strict at once
    assert not res.passed and any("not judged on the text and request of now" in p for p in res.problems)


def test_an_unbound_lens_that_closes_a_blocking_finding_never_reaches_the_send_gate_once_a_packet_exists(
        folder, tmp_path):
    d = prepared(folder, tmp_path, tier=3)
    pid = reviewpacket.build(d)["id"]
    for stem, kind in (("verify", "verify"), ("request-check", "request")):
        lens(d, stem, {"kind": kind, "packet": pid, "findings": [], "claims": []})
    reviewpacket.seal(d)
    lens(d, "platform-tcp", {"kind": "platform", "findings": [
        {"id": "p-1", "severity": "blocking", "outcome": "confirmed-fixed"}]})
    res = review.run_pass(d)
    assert not res.passed and any("not judged on the text and request of now" in p for p in res.problems)
    verdict, message = review.send_check(folder, d, True)
    assert verdict == review.SEND_REFUSE and "no valid review record" in message
