"""The stop hook checks a mail draft shown in the reply itself (2026-12-23): 10 of 16 replies of the exam sessions came
twice, with the same text, only because the draft had to go through a file. A clean draft passes, blocking tells are named
with their lines, a draft that cannot be cut out goes through a file as before. Texts and names are invented."""
from __future__ import annotations

import time
from pathlib import Path

import pytest

from awb import hooks, replymail, writing
from tests.test_draft_gate import Transcript, stop, turn  # noqa: F401
from tests.test_hooks import project  # noqa: F401

MAIL = "Subject: Quota\n\nHello,\n\nI checked the quota in eu-de. It is 20 vCPU.\n\nBest regards\n"
DIRTY = MAIL.replace("It is 20 vCPU.", "The backup is a game changer.")
GERMAN = ("Betreff: Kontingent\n\nGuten Tag,\n\nich habe das Kontingent in eu-de geprüft. Es sind 20 vCPU.\n\n"
          "Mit freundlichen Grüßen\n")
BY_FILE = "a mail draft in the reply: write it into a file"
SHAPES = {
    "plain": "Here is the mail.\n\n%s\nThe quota is the figure of today.",
    "rules": "Here is the mail.\n\n---\n\n%s\n---\n\nThe quota is the figure of today.",
    "fence": "Here is the mail.\n\n```text\n%s```\n\nThe quota is the figure of today.",
    "list": "1. The mail:\n\n    ```\n    %s    ```\n",
    "quote": "Here is the mail.\n\n> %s\nThe quota is the figure of today.",
}


def shown(shape: str, mail: str) -> str:
    if shape in ("quote", "list"):
        mail = mail.replace("\n", "\n> " if shape == "quote" else "\n    ").rstrip(" >") + ("" if shape == "list" else "\n")
        if shape == "list":
            return SHAPES[shape].replace("%s    ", "%s") % (mail + "    ")
    return SHAPES[shape] % mail


@pytest.mark.parametrize("shape", sorted(SHAPES))
@pytest.mark.parametrize("mail", [MAIL, GERMAN, MAIL.replace("Subject:", "**Subject:**")])
def test_a_clean_mail_in_the_reply_passes_without_a_file(project, turn, monkeypatch, capsys, shape, mail):
    assert stop(project, turn.reply(shown(shape, mail)), monkeypatch, capsys) == (0, "", "")


@pytest.mark.parametrize("shape", sorted(SHAPES))
def test_the_tells_of_a_mail_are_named_with_their_lines(project, turn, monkeypatch, capsys, shape):
    code, _, err = stop(project, turn.reply(shown(shape, DIRTY)), monkeypatch, capsys)
    assert code == 2 and "1 blocking tell: repair exactly these" in err and BY_FILE not in err
    assert "line 5 (I checked the quota in eu-de. The backup)" in err


def test_the_hook_finds_what_the_command_finds(project, turn, tmp_path, monkeypatch, capsys):
    text = GERMAN.replace("Es sind 20 vCPU.", "Wir prüfen es, and the rest is a game changer — robust.")
    path = tmp_path / "mail.md"
    path.write_text(text, encoding="utf-8")
    want = [(t.cls, t.line) for t in writing.check_file(path, "mail")[0] if t.blocking]
    _, _, err = stop(project, turn.reply(text), monkeypatch, capsys)
    got = [(ln.split()[0], int(ln.split()[2])) for ln in err.splitlines()[1:]]
    assert len(want) >= 3 and got == want


def test_a_dirty_mail_in_a_russian_reply_is_held(project, turn, monkeypatch, capsys):
    said = "Вот письмо, я проверил все цифры по квоте и по резервным копиям за сегодня. " * 6
    assert stop(project, turn.reply(said + "\n\n" + MAIL), monkeypatch, capsys) == (0, "", "")
    assert stop(project, turn.reply(said + "\n\n" + DIRTY), monkeypatch, capsys)[0] == 2


def test_every_mail_of_a_reply_is_checked(project, turn, monkeypatch, capsys):
    assert stop(project, turn.reply(MAIL + "\n---\n\n" + GERMAN), monkeypatch, capsys) == (0, "", "")
    assert stop(project, turn.reply(GERMAN + "\n---\n\n" + DIRTY), monkeypatch, capsys)[0] == 2


@pytest.mark.parametrize("tail", ["PS: The backup is a game changer.\n", "Tobias Beispielmann\nArchitect\n\nPS: It is a game changer.\n"])
def test_a_postscript_belongs_to_the_mail(project, turn, monkeypatch, capsys, tail):
    assert stop(project, turn.reply(MAIL + "\n" + tail), monkeypatch, capsys)[0] == 2


def test_what_stands_between_two_rules_is_the_mail(project, turn, monkeypatch, capsys):
    text = "---\n%s\nOne more thing about this backup: it is a game changer.\n\n---\nDone." % MAIL
    assert stop(project, turn.reply(text), monkeypatch, capsys)[0] == 2


@pytest.mark.parametrize("text", [
    "Subject: Quota\n\nI checked the quota.\n",                                       # no end
    "I checked the quota.\n\nBest regards\n",                                         # no start
    "```\nSubject: Quota\n```\n\n```\nI checked the quota.\n```\n",                   # the body lies elsewhere
    "Subject: One\n\nI checked it.\n\n" + MAIL,                                       # two drafts, one end
    "Hello,\n\nThis is variant B.\n\n```\n" + MAIL + "```\n",                         # a second one without an end
    MAIL + "\nVariant B\n\nHello,\n\nThe quota is 20 vCPU.\n",
])
def test_a_mail_that_cannot_be_cut_out_goes_through_a_file(project, turn, monkeypatch, capsys, text):
    assert replymail.drafts(text) is None
    code, _, err = stop(project, turn.reply(text), monkeypatch, capsys)
    assert code == 2 and err.startswith(BY_FILE)


@pytest.mark.parametrize("broken", [(writing, "check_text"), (replymail, "drafts")])
def test_a_check_that_cannot_run_holds_as_before(project, turn, monkeypatch, capsys, broken):
    def boom(*a, **k):
        raise RuntimeError("planted")
    monkeypatch.setattr(*broken, boom)
    code, _, err = stop(project, turn.reply(MAIL), monkeypatch, capsys)
    assert code == 2 and err.startswith(BY_FILE)


def test_a_file_shown_by_its_name_still_needs_its_check(project, turn, monkeypatch, capsys):
    t = turn.write(project / "mail-reply.md", MAIL)
    code, _, err = stop(project, t.reply("The mail is in mail-reply.md.\n\n" + MAIL), monkeypatch, capsys)
    assert code == 2 and err.startswith("show mail-reply.md only after")


FOR_YOU = ("For you, not part of the text", "**For you, not part of the text:**", "Для тебя, не часть текста:")
SOURCES = "\n".join(["- s3.large: price API, 2026-12-23", "- 20 vCPU: service description 4.4 (KB-Q7M4)",
                     "- checked on 2026-12-23", "- the lead time could not be checked", "- robust, and a game changer"])


@pytest.mark.parametrize("head", FOR_YOU)
@pytest.mark.parametrize("form", ["%s\n%s\n%s\n", "---\n%s\n%s\n\n%s\n---\n", "```\n%s\n%s\n%s\n```\n"])
def test_the_block_for_him_below_a_mail_is_no_part_of_it(project, turn, monkeypatch, capsys, head, form):
    assert stop(project, turn.reply(form % (MAIL, head, SOURCES)), monkeypatch, capsys) == (0, "", "")
    code, _, err = stop(project, turn.reply(form % (DIRTY, head, SOURCES)), monkeypatch, capsys)
    assert code == 2 and "1 blocking tell:" in err


def test_the_command_leaves_the_block_out_of_a_mail_alone_and_no_more_than_five_lines():
    def blocking(text, mode="mail"):
        return [(t.cls, t.line) for t in writing.check_text(text, mode)[0] if t.blocking]
    text = MAIL + "\n" + FOR_YOU[0] + "\n\n" + SOURCES + "\n"
    first = text.split("\n").index(FOR_YOU[0]) + 1
    assert blocking(text) == [] and blocking(MAIL + "\n" + SOURCES) != []
    assert blocking(text, "doc") != []                                   # a document leaves as the file it is
    assert blocking(text + "- a game changer\n") == [("sales-tone", first + 7)]      # the sixth line
    assert blocking(text.replace(SOURCES, "- price API\n---\nIt is a game changer.")) != []
    assert writing.check_text(text, "mail")[1]["words"] == writing.check_text(MAIL, "mail")[1]["words"]


def test_the_skills_and_the_rules_ask_for_the_sources_outside_the_text():
    root = Path(__file__).resolve().parent.parent
    for rel in ("plugin/skills/drafting/SKILL.md", "seal/work-claude/skills/drafting/SKILL.md"):
        assert writing.OWNER_BLOCK in " ".join((root / rel).read_text(encoding="utf-8").split())
    for rel in ("plugin/skills/tcp-price/SKILL.md", "plugin/skills/tcp-facts/SKILL.md", "seal/work-claude/CLAUDE.md"):
        assert "below the draft" in (root / rel).read_text(encoding="utf-8"), rel


@pytest.mark.wallclock
def test_the_check_of_a_long_mail_fits_a_hook():
    mail = MAIL.replace("It is 20 vCPU.", "The backup of the 3 machines runs at 02:00 and keeps 30 days.\n\n" * 200)
    began = time.monotonic()
    assert len(mail) > 10_000 and hooks._reply_mail_tells(writing, [mail], "tcp") == []
    assert time.monotonic() - began < hooks.HOOK_BUDGET / 5
