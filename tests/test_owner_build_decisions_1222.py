"""UX review 2026-12-21, fix 8: the open decisions of the build diary (build/OPEN.md of the owner's checkout) are
items of `awb owner status`, each with its Default. D1 to D4 of 2026-12-18 sat in the diary for three days, shown
once in chat and never again. Every entry here is invented."""
from __future__ import annotations

import datetime as dt
from pathlib import Path

import pytest

from awb import config, ownerwait

NOW = dt.datetime(2026, 12, 22, 12, 0, tzinfo=dt.timezone.utc)
DIARY = """# Open questions

A question that does not stop the work, with its default.

- 2026-12-18, UX review D1: may `awb doc fetch` get double limits (45 refusals)? Default: nothing changes until
  his yes, because the host list is a security control.
- 2026-12-18, UX review D2: may owner items older than 21 days be parked on their own? Default: they stay.
- 2026-12-19, flaky test: the clock minute holds the count it checks. Default: fix the fixture clock next week.
- 2026-12-14, version 3 of the answer: seven decisions in the overview. Default: nothing is sent.
- 2026-12-21 the weekly publish was refused; the old releases still hold the word: waits on his word (default:
  orphan rewrite, delete the older releases).
- 2026-12-04 next steps of the facts server, plan only. Default: not built until he says go.
- 2026-12-22 DONE 74f84f3: may the probe units keep their own failure line? Default: yes.
- 2026-12-06 the live check of the teardown: CLOSED as not to be chased. Is it needed? Default: no.
- 2026-12-05 dev: two record gaps of the lab run. Default: fix both in the next build batch.
- 2026-12-20 may the runner stop at 90 percent of the cap? Default: yes. owner's word: "default", 2026-12-21T09:00Z
- a note without a date: may the desk run the kind command? Default: yes.

```
- 2026-12-01 inside a code block: may this count? Default: no.
```
"""


@pytest.fixture
def diary(tmp_path) -> Path:
    path = tmp_path / "repo" / "build" / "OPEN.md"
    path.parent.mkdir(parents=True)
    path.write_text(DIARY, encoding="utf-8")
    return path


def test_an_entry_with_a_default_that_asks_him_is_an_open_decision(diary):
    items = ownerwait.decision_items(diary, NOW)
    mine = [it for it in items if it.kind == "decision"]
    assert [it.text.split(":")[0] for it in mine] == [
        "2026-12-18, UX review D1", "2026-12-18, UX review D2", "2026-12-14, version 3 of the answer",
        "2026-12-21 the weekly publish was refused; the old releases still hold the word",
        "2026-12-04 next steps of the facts server, plan only.", "a note without a date"]
    d1, d2 = mine[0], mine[1]
    assert d1.label == "decision" and d1.where == ownerwait.WHERE_STEERING and d1.has_default
    assert d1.block == "Default: nothing changes until his yes, because the host list is a security control."
    assert d2.block == "Default: they stay."
    assert mine[3].block == "Default: orphan rewrite, delete the older releases"
    assert all(it.handle.startswith("open-") and it.handle[5:].isdigit() for it in items)
    assert len({it.handle for it in items}) == len(items)
    # the hours count from the date the entry starts with, an entry without a date has none
    assert d1.waited == 108.0 and mine[2].waited == 204.0 and mine[5].waited is None
    # the handle belongs to the text: it stays when an entry before it goes
    path = diary.with_name("OPEN2.md")
    path.write_text(DIARY.replace("- 2026-12-18, UX review D1", "- 2026-12-18 DONE, UX review D1"), encoding="utf-8")
    again = ownerwait.decision_items(path, NOW)
    assert d2.handle in {it.handle for it in again} and d1.handle not in {it.handle for it in again}


def test_an_answered_entry_leaves_his_list_and_waits_on_the_dev_view(diary):
    items = ownerwait.decision_items(diary, NOW)
    dev = [it for it in items if it.kind == "dev"]
    assert len(dev) == 1 and dev[0].label == "decision"
    assert dev[0].text.startswith("answered, apply it and settle the entry of build/OPEN.md: 2026-12-20 may the runner")
    assert [it.kind for it in ownerwait.decide(items, "dev")] == ["dev"]
    assert all(it.kind != "dev" for it in ownerwait.decide(items))


def test_owner_status_lists_them_with_the_default_under_each(home, diary, monkeypatch, tmp_path):
    monkeypatch.setattr(config, "is_work_user", lambda: False)
    for name in ("winlab_items", "winlab_online_items", "tenant_mode_items", "export_items", "unit_items",
                 "host_items", "client_items", "billed_items", "lab_run_items", "import_failed_items",
                 "winlab_ending_items", "winlab_egress_items", "winlab_sent_items"):
        monkeypatch.setattr(ownerwait, name, lambda *a, **k: [])
    queue = diary.parent.parent / "presentations" / "work-profile" / "queue.tsv"     # the diary lies beside the queue
    monkeypatch.delenv(ownerwait.BUILD_OPEN_ENV)
    assert ownerwait.build_open_file(queue) == diary
    monkeypatch.setenv(ownerwait.BUILD_OPEN_ENV, str(diary))
    items, parked = ownerwait.collect(home, tmp_path / "none.md", tmp_path / "runs", now=NOW)
    lines = ownerwait.render(items, parked, parked_items=[])
    assert lines[0] == "5 items wait on you"                      # the lines shown, as for the items of a project
    first = next(i for i, ln in enumerate(lines) if "UX review D1" in ln)
    assert lines[first].startswith("decision open-") and lines[first].endswith("[steering session]  waits 108 h")
    assert lines[first + 1] == "    Default: nothing changes until his yes, because the host list is a security control."
    # five are listed, the sixth is counted, and --all decision lists every one
    assert sum(1 for ln in lines if ln.startswith("decision open-")) == ownerwait.PER_PROJECT
    assert "and 1 more: awb owner status --all decision" in lines
    every, _ = ownerwait.collect(home, tmp_path / "none.md", tmp_path / "runs", view="all", code="decision", now=NOW)
    assert len(every) == 7 and sum(1 for it in every if it.kind == "decision") == 6
    assert not any("flaky test" in ln or "record gaps" in ln or "probe units" in ln for ln in lines)
    # the dev view carries the answered one
    dev, _ = ownerwait.collect(home, tmp_path / "none.md", tmp_path / "runs", view="dev", now=NOW)
    assert ["answered, apply it" in it.text for it in dev if it.label == "decision"] == [True]


def test_no_diary_and_an_unreadable_one_give_no_item(tmp_path, monkeypatch):
    assert ownerwait.decision_items(tmp_path / "none.md") == []
    link = tmp_path / "OPEN.md"
    link.symlink_to(tmp_path / "elsewhere.md")
    (tmp_path / "elsewhere.md").write_text("- may this count? Default: no.\n", encoding="utf-8")
    assert ownerwait.decision_items(link) == []                   # never through a link
    monkeypatch.setenv(ownerwait.BUILD_OPEN_ENV, str(tmp_path / "named.md"))
    assert ownerwait.build_open_file() == tmp_path / "named.md"


def test_a_long_default_is_cut_and_the_text_is_one_line(tmp_path):
    path = tmp_path / "OPEN.md"
    path.write_text("- 2026-12-20 may the desk\n  run it\tfor a code in SCOPE.md? Default: %s\n" % ("yes " * 100),
                    encoding="utf-8")
    (it,) = ownerwait.decision_items(path, NOW)
    assert it.text == "2026-12-20 may the desk run it for a code in SCOPE.md?"
    assert len(it.block) == len("Default: ") + ownerwait.DEFAULT_MAX and it.block.endswith("...")
