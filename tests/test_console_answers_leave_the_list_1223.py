"""An open decision he answered on the owner console ("Take the default", awb/decisionanswers.py) is not asked again
by `awb owner status` and the 08:00 mail: it moves to the dev view with his word. A file of answers that is missing,
broken or not readable hides no decision. Every entry here is invented."""
from __future__ import annotations

import datetime as dt

import pytest

from awb import decisionanswers, owneranswer, ownerwait
from awb.tcp.web import open_decisions

NOW = dt.datetime(2026, 12, 23, 12, 0, tzinfo=dt.timezone.utc)
FIRST = "- 2026-12-18, D1: may the fetch get double limits? Default: nothing changes until his yes.\n"
SECOND = "- 2026-12-19, D2: may owner items be parked on their own? Default: they stay.\n"


@pytest.fixture
def diary(tmp_path, monkeypatch):
    path = tmp_path / "OPEN.md"
    path.write_text(FIRST + "\n" + SECOND, encoding="utf-8")
    monkeypatch.setenv(ownerwait.BUILD_OPEN_ENV, str(path))
    monkeypatch.setenv(decisionanswers.ENV, str(tmp_path / "answers.jsonl"))
    for name in ("winlab_items", "winlab_online_items", "tenant_mode_items", "export_items", "unit_items",
                 "host_items", "client_items", "billed_items", "lab_run_items", "import_failed_items",
                 "winlab_ending_items", "winlab_egress_items", "winlab_sent_items"):
        monkeypatch.setattr(ownerwait, name, lambda *a, **k: [])
    return path


def listed(home, tmp_path, view="decisions"):
    items, _ = ownerwait.collect(home, tmp_path / "none.md", tmp_path / "runs", view=view, now=NOW)
    return [it for it in items if it.label == "decision"]


def take_first(diary):
    it = ownerwait.decision_items(diary, NOW)[0]
    row, _ = decisionanswers.record(owneranswer.item_hash(it.source), it.handle, "default")
    return row


def test_an_answered_decision_leaves_the_list_and_the_mail_and_shows_with_his_word_on_dev(home, diary, tmp_path):
    assert len(listed(home, tmp_path)) == 2
    row = take_first(diary)
    (left,) = listed(home, tmp_path)
    assert "D2" in left.text
    (dev,) = listed(home, tmp_path, "dev")
    assert "D1" in dev.text and dev.text.endswith(row["word"]) and "owner's word" in dev.text
    mails = []
    ownerwait.mail(home, send=lambda subject, body: mails.append(body) or "sent", queue=tmp_path / "none.md",
                   runs=tmp_path / "runs")
    assert "D2" in mails[0] and "D1" not in mails[0]


def test_an_entry_rewritten_after_his_answer_asks_again(home, diary, tmp_path):
    take_first(diary)
    diary.write_text(FIRST.replace("double", "triple") + "\n" + SECOND, encoding="utf-8")
    assert len(listed(home, tmp_path)) == 2


@pytest.mark.parametrize("state", ["missing", "broken", "half", "folder", "link"])
def test_a_file_that_cannot_be_trusted_hides_no_decision(home, diary, tmp_path, state):
    take_first(diary)
    path = decisionanswers.path()
    good = path.read_text(encoding="utf-8")
    path.unlink()
    if state == "broken":
        path.write_bytes(b"\xff\xfe not json\n")
    elif state == "half":
        path.write_text(good + good[:20], encoding="utf-8")
    elif state == "folder":
        path.mkdir()
    elif state == "link":
        path.with_name("other").write_text(good, encoding="utf-8")
        path.symlink_to(path.with_name("other"))
    assert len(listed(home, tmp_path)) == 2


def test_the_console_still_lists_the_answered_decision(diary):
    take_first(diary)
    rows = open_decisions.Decisions(diary=diary).rows()["rows"]
    assert [bool(r["answered"]) for r in rows] == [True, False]
