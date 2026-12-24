"""Less cost for the same answers (measured 2026-12-24): the window of the project sessions, the compiled release and
the fact search that skips the work a plain text does not need."""
from __future__ import annotations

import importlib.util
import json
from pathlib import Path

import pytest

from awb import contextlean, deploy, hooks, kb, normalize

ROOT = Path(__file__).resolve().parent.parent


def test_a_project_session_compacts_earlier_and_lean_mode_earlier_still():
    work = json.loads((ROOT / "seal" / "work-claude" / "settings.json").read_text(encoding="utf-8"))
    name = "CLAUDE_CODE_AUTO_COMPACT_WINDOW"
    managed = json.loads((ROOT / "seal" / "work-claude" / "managed-settings.json").read_text(encoding="utf-8"))
    assert "env" not in managed, "it would win over the window of lean mode"
    size = {k: int(v[name].rstrip("k")) for k, v in (("work", work["env"]),
                                                    ("lean", contextlean.client_settings()["env"]))}
    assert work["env"] == hooks.WORK_ENV and 100 <= size["lean"] < size["work"] <= 250


def test_the_release_carries_its_bytecode_for_the_folder_it_ends_in(tmp_path):
    folder = tmp_path / "part"
    (folder / "awb").mkdir(parents=True)
    (folder / "awb" / "one.py").write_text("def f():\n    return 1\n", encoding="utf-8")
    step = deploy.Run.__new__(deploy.Run)
    step.target = "a" * 40
    final = tmp_path / "final"
    step.compile_code(folder, final)
    pyc = Path(importlib.util.cache_from_source(str(folder / "awb" / "one.py")))
    assert pyc.is_file() and str(final / "awb" / "one.py").encode() in pyc.read_bytes()
    assert b"/part/" not in pyc.read_bytes()


def test_a_module_that_does_not_compile_stops_no_deploy(tmp_path, capsys):
    folder = tmp_path / "part"
    (folder / "awb").mkdir(parents=True)
    (folder / "awb" / "bad.py").write_text("def (:\n", encoding="utf-8")
    step = deploy.Run.__new__(deploy.Run)
    step.target = "a" * 40
    step.compile_code(folder, tmp_path / "final")
    assert "only slower" in capsys.readouterr().out


def slow(text: str) -> frozenset[str]:
    return kb.plain_words(normalize.normalize(text).text.lower())


HARD = ["=C3=A4 caf=C3=A9 servers", "a &amp; b", "%41%42 policies", "\\u0041bc", "xn--mnchen-3ya listing", "zero\u200bwidth",
        "=?utf-8?B?QUJD?=", "a-\nb broken-\nword", "Größe der Listen", "\x1b[31mred\x1b[0m", "s\bs", "line\r\nnext", "a\tb",
        "soft\u00adhyphen", "{\\rtf1 \\'41}", "100 % of x", "a=b"]


@pytest.mark.parametrize("text", HARD + [
    "Listing the s3.large.2 flavors (eu-de) 'created' [x] <y> `z`", "", "a_b/c-d.e", "$5 @x #1 | ~ !"])
def test_the_words_of_a_text_are_what_the_normalised_text_gives(text):
    assert kb._words.__wrapped__(text) == slow(text)


def test_every_character_of_the_short_way_stays_as_it_is():
    plain = [chr(i) for i in range(0x250) if kb._AS_WRITTEN_RE.fullmatch(chr(i))]
    assert len(plain) > 80 and not set(plain) & set("=%&\\?\n\r\t\b\x1b")
    for a in plain:
        for b in plain:
            text = "x" + a + b + a + "41"
            assert normalize.normalize(text).text == text or "xn--" in text, ascii(text)


def test_the_committed_facts_give_the_same_words_both_ways():
    texts = [line for p in sorted((ROOT / "docs").glob("*.md"))[:40] for line in p.read_text(encoding="utf-8").splitlines()]
    assert len(texts) > 500
    for text in texts:
        assert kb._words.__wrapped__(text) == slow(text), ascii(text)
