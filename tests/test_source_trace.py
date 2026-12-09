"""The tell `source-trace` of `awb write check` (tcp-bqxi, dev ask 2026-12-08-tcp-bqxi-4, the owner's word of
2026-12-08): a text for customers and meetings carries the fact, never the id of its source, the release of the
facts or the date the source was read. It blocks in mode mail and doc, is reported in chat, and a file under
reviews/ or STATE.md is exempt, because sources belong there.

Every planted text is invented. Each kind is shown to block on a planted draft and to stay quiet on its near miss,
so a tell that finds nothing cannot pass.
"""
from __future__ import annotations

import pytest

from awb import writing
from tests.fixtures import CUSTOMER_CODE
from tests.test_writing import assert_hint_quotes_at_most_one_word, planted

MODES = ("mail", "doc")

# (kind, planted sentence); each one alone on line 5 of a small draft
TRACES = [
    ("kb id", "The quota is 50 volumes per project (KB-Q7M4)."),
    ("file id", "The customer list in F-BM4Z names 12 servers."),
    ("file member id", "The second sheet of F-BM4Z.2 lists the networks."),
    ("dataset release", "The limit comes from tcp-facts-2026-10-22 and holds."),
    ("facts release", "The TCP Facts release says the limit is 50."),
    ("fact version", "The fact version of last week has the old number."),
    ("release of the kb", "Release 4 of the knowledge base lists the flavor."),
    ("grade stamp", "The limit is 50, grade live."),
    ("level stamp", "The limit is 50, level V3."),
    ("checked on", "The limit is 50, checked on 2026-12-08."),
    ("read on", "The flavor list has 40 entries (read on 8 December 2026)."),
    ("verified", "The quota is 20 per region, verified December 8, 2026."),
    ("as of the fact check", "As of the fact check the limit is 50."),
    ("source note", "The limit is 50 (source: the API reference)."),
    ("quelle", "das Limit ist 50 (Quelle: siehe die Referenz)."),
    ("gepruft am", "das Limit ist 50, geprüft am 08.12.2026."),
    ("provereno", "Лимит 50, проверено "
                  "8 декабря 2026."),
]


def traces(tells) -> list[tuple[int, bool]]:
    return [(t.line, t.blocking) for t in tells if t.cls == "source-trace"]


@pytest.mark.parametrize("mode", MODES)
@pytest.mark.parametrize("kind, sentence", TRACES, ids=[k for k, _ in TRACES])
def test_each_source_trace_blocks_in_mail_and_doc(kind, sentence, mode):
    text, line = planted(sentence)
    tells, metrics = writing.check_text(text, mode=mode)
    found = [t for t in tells if t.cls == "source-trace"]
    assert found and all(t.line == line and t.blocking for t in found), kind
    assert metrics["blocking"] >= 1
    for t in found:
        assert_hint_quotes_at_most_one_word(t.hint, sentence)
        assert "reviews/" in t.hint and "STATE.md" in t.hint


@pytest.mark.parametrize("kind, sentence", TRACES, ids=[k for k, _ in TRACES])
def test_chat_reports_a_source_trace_without_blocking(kind, sentence):
    text, line = planted(sentence)
    found = traces(writing.check_text(text, mode="chat")[0])
    assert found and all(ln == line and not b for ln, b in found), kind


def test_the_hint_never_quotes_the_matched_value():
    text, _ = planted("The quota is 50 (KB-Q7M4), checked on 2026-12-08, from tcp-facts-2026-10-22.")
    hints = [t.hint for t in writing.check_text(text, mode="mail")[0] if t.cls == "source-trace"]
    assert len(hints) == 3
    for value in ("KB-Q7M4", "Q7M4", "2026-12-08", "tcp-facts-2026-10-22", "2026-10-22"):
        assert not any(value in h for h in hints)


NEAR_MISSES = [
    "The migration starts on 2026-12-15.",
    "The window opens on 8 December 2026 at 09:00.",
    "As of 2026-12-15 the price changes.",
    "The backup is read and checked every day.",
    "Use a well-known self-service flow in eu-de and eu-nl.",
    "Project tcp-q7m4 for %s is ready for the test." % CUSTOMER_CODE,
    "The id `KB-Q7M4` and the file `F-BM4Z` stay in code.",
    "The F-16 sheet and the KB-sized blocks are fine.",
    "Release 2 of the app ships in January.",
    "The source of the traffic is the second subnet.",
    "The customer checked the plan with the team.",
    "See https://docs.example/KB-Q7M4 for the page.",
    "die Migration startet am 15.12.2026.",
    # a check written as an event of the sentence, the evidence line of a docs issue (awb/tcp/docsreport.py)
    "The behaviour was checked on 2026-12-05 in a live test.",
    "die Funktion wurde gepr\u00fcft am 08.12.2026 im Labor.",
]


@pytest.mark.parametrize("mode", MODES + ("chat",))
@pytest.mark.parametrize("sentence", NEAR_MISSES)
def test_the_near_misses_give_no_source_trace(sentence, mode):
    text, _ = planted(sentence)
    assert traces(writing.check_text(text, mode=mode)[0]) == []
    # the checker still finds a trace on the same line, so a checker that finds nothing cannot pass
    probe, _ = planted(sentence + " The limit is 50 (KB-Q7M4).")
    assert traces(writing.check_text(probe, mode=mode)[0])


def test_a_fenced_block_holds_a_source_as_a_literal():
    text = "# Plan\n\nThe limit is 50.\n\n```\nKB-Q7M4 checked on 2026-12-08\n```\n"
    assert traces(writing.check_text(text, mode="mail")[0]) == []


@pytest.mark.parametrize("mode", MODES)
def test_a_review_file_and_state_md_are_exempt(tmp_path, mode):
    text, _ = planted("The quota is 50 (KB-Q7M4), checked on 2026-12-08.")
    draft = tmp_path / "answer.md"
    review = tmp_path / "reviews" / "answer" / "facts.md"
    state = tmp_path / "STATE.md"
    review.parent.mkdir(parents=True)
    for p in (draft, review, state):
        p.write_text(text, encoding="utf-8")
    tells, metrics = writing.check_file(draft, mode=mode)
    assert traces(tells) and metrics["blocking"] >= 2
    for exempt in (review, state):
        tells, metrics = writing.check_file(exempt, mode=mode)
        assert traces(tells) == []
        assert metrics["blocking"] == sum(1 for t in tells if t.blocking)


def test_a_file_named_like_reviews_is_not_exempt(tmp_path):
    text, _ = planted("The quota is 50 (KB-Q7M4).")
    p = tmp_path / "reviews.md"
    p.write_text(text, encoding="utf-8")
    assert traces(writing.check_file(p, mode="mail")[0])
