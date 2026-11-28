"""C-33: a lesson card written before the sort and the range (no sub, grade, until) still loads, as a gotcha said
on its date and best before 90 days after it; the other cards load beside it."""
from __future__ import annotations

import re

from awb import kbpattern
from tests.test_lesson_cards import GOTCHA, lesson


def test_a_lesson_card_written_before_sub_still_loads(home):
    card = lesson(home)
    path = kbpattern.folder(home.kb) / ("%s.md" % card.id)
    text = path.read_text(encoding="utf-8")
    old = re.sub(r"(?m)^(sub|grade|until): .*\n", "", text)
    assert old != text and "sub:" not in old
    path.write_text(old, encoding="utf-8")
    loaded = {c.id: c for c in kbpattern.load(home.kb)}
    c = loaded[card.id]
    assert c.sub == "gotcha" and c.grade == kbpattern.LESSON_GRADE and c.until == card.until
    assert c.statement == GOTCHA
