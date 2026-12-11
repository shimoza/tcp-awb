"""The rhythm and AI-style rules of `awb write check` (the owner's word of 2026-12-11) and `awb voice profile`.

His texts read choppy under the old median-11 target. Every rule has a planted text that trips it and a near miss
that stays quiet. All texts are invented and carry no name.
"""
from __future__ import annotations

import json

import pytest

from awb import cli, writing
from tests.test_writing import blocking

MODES = ("mail", "doc")


def classes(text: str, mode: str = "mail") -> list[str]:
    return [t.cls for t in writing.check_text(text, mode=mode)[0]]


def blocking_classes(text: str, mode: str = "mail") -> list[str]:
    return [c for c, _ in blocking(writing.check_text(text, mode=mode)[0])]


# --------------------------------------------------------------------------- long sentences and the choppy pattern

LONG_26 = ("The cluster in the first region runs the database and the queue on four nodes with enough memory for "
           "the load of the whole month and the backup.")
OK_25 = ("The cluster in the first region runs the database and the queue on four nodes with enough memory for "
         "the load of the whole month.")


@pytest.mark.parametrize("mode", MODES)
def test_a_sentence_over_25_words_blocks_and_25_does_not(mode):
    assert len(LONG_26.split()) > 25 >= len(OK_25.split())
    tells, _ = writing.check_text("Hello,\n\n%s\n" % LONG_26, mode=mode)
    assert blocking(tells) == [("long-sentence", 3)]
    assert "long-sentence" not in classes("Hello,\n\n%s\n" % OK_25, mode)


def test_the_rhythm_rules_stay_out_of_chat():
    text = "%s\n\nThe node is down. The disk is full. The log is empty.\n" % LONG_26
    assert {"long-sentence", "choppy"} & set(classes(text, "chat")) == set()


@pytest.mark.parametrize("mode", MODES)
def test_three_short_sentences_in_a_row_block(mode):
    text = "The node is down. The disk is full. The log is empty.\n"
    tells, _ = writing.check_text(text, mode=mode)
    assert blocking(tells) == [("choppy", 1)]


def test_two_short_sentences_and_a_longer_one_are_not_choppy():
    text = ("The node is down. The disk is full. I moved the log to the second volume in eu-de so the service can "
            "start again.\n")
    assert "choppy" not in classes(text)


def test_an_imperative_instruction_is_not_choppy():
    text = "Open the console. Click create. Pick eu-de. Set the size to 100 GB.\n"
    found = classes(text)
    assert "choppy" not in found and "flat-paragraph" not in found


def test_a_technical_list_is_not_choppy():
    text = ("The setup has these parts:\n\n- Two nodes.\n- One disk.\n- One subnet.\n- One gateway.\n\n"
            "I set them up in eu-de last week for the 3 test machines of the migration.\n")
    assert "choppy" not in classes(text)


def test_greetings_sign_offs_headings_and_code_are_no_sentences():
    text = ("Hello,\n\n## Plan\n\n```\nls -l\ncd /tmp\npwd\n```\n\n| a | b |\n|---|---|\n| One. | Two. |\n\n"
            "I moved the 12 machines to eu-de this week and the database runs on its new flavor without errors.\n\n"
            "Best regards,\nThe architect\n")
    tells, m = writing.check_text(text, mode="mail")
    assert blocking(tells) == []
    assert m["prose_sentences"] == 1


def test_short_sentences_in_separate_paragraphs_are_no_run():
    text = "The node is down.\n\nThe disk is full.\n\nThe log is empty.\n"
    assert "choppy" not in classes(text)


# --------------------------------------------------------------------------- reported rhythm

def _mail(lengths: list[int]) -> str:
    """One paragraph per sentence (no flat paragraph), each sentence n words long, a number in each."""
    out = []
    for n in lengths:
        out.append(" ".join(["Node", str(n)] + ["the"] * (n - 3) + ["ends."]))
    return "\n\n".join(out) + "\n"


def test_a_flat_rhythm_is_reported_on_eight_sentences():
    tells, m = writing.check_text(_mail([15] * 8), mode="mail")
    flat = [t for t in tells if t.cls == "flat-rhythm"]
    assert len(flat) == 1 and not flat[0].blocking and m["sentence_cv"] == 0
    assert "calibrate" in flat[0].hint


def test_a_varied_rhythm_in_the_target_range_is_quiet():
    # the targets leave little room: CV 0.45 with median 16 and mean 16.1 needs two very short sentences
    lengths = [3, 16, 22, 16, 3, 22, 16, 25, 16, 22]
    tells, m = writing.check_text(_mail(lengths), mode="mail")
    assert m["sentence_cv"] >= 0.45 and 14 <= m["median_sentence_words"] <= 16
    assert 16 <= m["mean_sentence_words"] <= 18
    assert [t.cls for t in tells if t.cls in ("flat-rhythm", "sentence-length")] == []


def test_fewer_than_eight_sentences_get_no_median_or_variation_tell():
    tells, _ = writing.check_text(_mail([15] * 7), mode="mail")
    assert [t.cls for t in tells if t.cls in ("flat-rhythm", "sentence-length")] == []


def test_too_many_sentences_over_22_words_are_reported():
    tells, m = writing.check_text(_mail([24, 24, 9, 10, 12, 14, 15, 16, 24, 12]), mode="mail")
    assert m["long_sentence_share"] == 30
    assert any(t.cls == "sentence-length" and "over 22" in t.hint and not t.blocking for t in tells)


def test_a_paragraph_without_a_longer_sentence_is_reported():
    text = "The node runs 4 jobs now. The disk holds 2 TB of logs. I checked the 3 backups of the night today.\n"
    found = [t for t in writing.check_text(text, mode="mail")[0] if t.cls == "flat-paragraph"]
    assert len(found) == 1 and not found[0].blocking
    longer = ("The node runs 4 jobs now. The disk holds 2 TB of logs, which is enough for the next 30 days of the "
              "migration. I checked the 3 backups of the night today.\n")
    assert "flat-paragraph" not in classes(longer)


# --------------------------------------------------------------------------- banned words and phrases

@pytest.mark.parametrize("word", ["underscores", "fostering", "pivotal", "vital", "multifaceted", "vibrant",
                                  "testament", "interplay", "groundbreaking", "supercharge", "elevate",
                                  "embark", "bolster", "showcases"])
@pytest.mark.parametrize("mode", MODES)
def test_the_new_banned_words_block(word, mode):
    tells, _ = writing.check_text("The %s is here.\n" % word, mode=mode)
    assert blocking(tells) == [("banned-word", 1)]


def test_a_technical_unlock_and_a_test_harness_stay_free():
    """Unlock and harness block only in their filler phrases: unlocking a user or a locked tool is a plain step."""
    text = ("I unlock the user in IAM of the 10503 tenant after the 3 failed logins. The test harness runs on "
            "2 nodes in eu-de and needs 10 minutes for the 400 cases. The owner unlocks the Workbench at 08:00.\n")
    assert blocking(writing.check_text(text, mode="mail")[0]) == []


@pytest.mark.parametrize("sentence", [
    "The gateway serves as the entry point for the 3 subnets in eu-de.",
    "The design stands as the base for the 3 subnets in eu-de.",
    "The quota plays a pivotal role for the 3 subnets in eu-de.",
    "The setup is a testament to the 3 subnets in eu-de.",
    "This is setting the stage for the 3 subnets in eu-de.",
    "Experts say the 3 subnets in eu-de are enough.",
    "The cluster is not just fast but cheap for the 3 subnets in eu-de.",
    "Despite its age, it still faces no limit for the 3 subnets in eu-de.",
    "It's not a quota problem, it's a flavor problem in eu-de.",
    "To sum up, the 3 subnets in eu-de are enough.",
    "I harness the power of the 3 subnets in eu-de.",
    "The 3 subnets in eu-de unlock the potential of the platform.",
])
def test_the_new_banned_phrases_block(sentence):
    tells, _ = writing.check_text(sentence + "\n", mode="mail")
    assert blocking(tells) == [("banned-phrase", 1)]


def test_near_misses_of_the_gap_phrases_are_free():
    text = ("It is not a quota problem in eu-de. The cluster is fast and it is not just the 3 nodes. "
            "Despite its age the 2016 server runs well.\n")
    assert "banned-phrase" not in classes(text)


@pytest.mark.parametrize("heading", ["## Conclusion", "## Summary", "## In summary", "## To sum up"])
def test_a_closing_summary_section_blocks(heading):
    text = ("# Network\n\nI set up 2 subnets in eu-de with one NAT gateway for the 12 machines of the test.\n\n%s\n\n"
            "I kept the default routes of the 2 subnets.\n" % heading)
    tells, _ = writing.check_text(text, mode="doc")
    found = blocking(tells)
    assert ("closing-summary", 5) in found and set(found) <= {("closing-summary", 5), ("banned-phrase", 5)}
    assert not [t for t in writing.check_text(text, mode="chat")[0] if t.cls == "closing-summary" and t.blocking]


def test_a_summary_heading_that_is_not_the_last_is_free():
    text = ("# Plan\n\n## Summary\n\nI set up 2 subnets in eu-de with one NAT gateway for the 12 machines.\n\n"
            "## Network\n\nI kept the default routes of the 2 subnets in eu-de.\n")
    assert "closing-summary" not in classes(text, "doc")


# --------------------------------------------------------------------------- soft warnings

def test_two_inline_triplets_are_reported_and_one_is_not():
    two = ("On 2026-12-01 I checked the network, the disks and the backups. "
           "For the 12 machines the team wants a fast, cheap and simple setup.\n")
    one = ("On 2026-12-01 I checked the network, the disks and the backups. "
           "For the 12 machines the team wants a cheap setup.\n")
    found = [t for t in writing.check_text(two, mode="mail")[0] if t.cls == "rule-of-three"]
    assert len(found) == 1 and not found[0].blocking
    assert "rule-of-three" not in classes(one)


def test_stacked_hedges_are_reported_and_one_hedge_is_not():
    found = [t for t in writing.check_text("The 2 nodes may potentially need more memory in eu-de.\n",
                                           mode="mail")[0] if t.cls == "hedge-stack"]
    assert len(found) == 1 and not found[0].blocking
    assert "hedge-stack" in classes("Perhaps the 2 nodes possibly need more memory in eu-de.\n")
    assert "hedge-stack" not in classes("The 2 nodes may need more memory in eu-de.\n")


def test_a_technical_claim_without_a_figure_is_reported():
    vague = "The new cluster supports high throughput and the database scales well under load.\n"
    found = [t for t in writing.check_text(vague, mode="mail")[0] if t.cls == "no-concrete"]
    assert len(found) == 1 and not found[0].blocking


@pytest.mark.parametrize("concrete", [
    "The new cluster supports high throughput and the database scales well under load in eu-de.",
    "The new cluster supports high throughput and the database scales well under load since version 8.0.",
    "The new cluster supports high throughput and the database scales well under load since 2026-11-30.",
    "The new cluster supports 400 MB/s of throughput and the database scales well under load.",
])
def test_a_version_region_date_or_number_counts_as_concrete(concrete):
    assert "no-concrete" not in classes(concrete + "\n")


def test_a_paragraph_without_a_technical_claim_is_not_judged():
    assert "no-concrete" not in classes("Thank you for the quick answer and the good talk on the phone.\n")


# --------------------------------------------------------------------------- the rules file

def test_the_old_median_target_is_gone_and_the_new_targets_are_read():
    rules = writing.load_rules()
    assert "median_sentence_words" not in rules.targets and "p90_sentence_words" not in rules.targets
    t = rules.targets
    assert (t["median_sentence_words_min"], t["median_sentence_words_max"]) == (14, 16)
    assert (t["mean_sentence_words_min"], t["mean_sentence_words_max"]) == (16, 18)
    assert t["max_sentence_words"] == 25 and t["sentence_cv_min"] == 0.45 and t["choppy_run"] == 3
    assert t["short_sentence_words"] == 7 and t["paragraph_long_words"] == 18


# --------------------------------------------------------------------------- awb voice profile

HIS = [
    "I checked the quota in eu-de and it is fine, so the 12 machines can move next week. Then I test the backup.",
    "The flavor is too small for the database, because it needs 64 GB of memory. I also checked the disks.",
    "I set up the VPN and the 2 subnets today. The routes work, but the DNS still points to the old host.",
]
DRAFT_OTHER = ("Furthermore the solution enables a comprehensive approach whereby the organisation obtains "
               "considerable benefit within the overall programme of the transformation.")


def _write_pairs(home, texts):
    for i, sent in enumerate(texts, 1):
        d = home.shared / "voice" / "pairs" / ("2026-12-1%d-1" % i)
        d.mkdir(parents=True)
        (d / "draft.md").write_text("A draft.\n", encoding="utf-8")
        (d / "sent.md").write_text(sent + "\n", encoding="utf-8")


def test_voice_profile_builds_from_the_pairs_and_a_folder(home, tmp_path, capsys):
    _write_pairs(home, HIS[:2])
    mails = tmp_path / "sent-mails"
    mails.mkdir()
    (mails / "one.txt").write_text(HIS[2] + "\n", encoding="utf-8")
    (mails / "skip.bin").write_bytes(b"\x00\x01")
    assert cli.main(["voice", "profile", "--from", str(mails)]) == 0
    out = capsys.readouterr().out
    assert "profile of 3 texts" in out and "voice/profile.json" in out
    prof = json.loads((home.shared / "voice" / "profile.json").read_text(encoding="utf-8"))
    assert prof["texts"] == 3 and prof["sentences"] == 6
    assert set(prof["connectors_per_1000"]) == {"and", "but", "so", "because", "also", "then"}
    assert prof["connectors_per_1000"]["because"] > 0
    assert set(prof["function_words"]) <= writing._FUNCTION_WORDS | set(writing.PROFILE_CONNECTORS)
    assert "quota" not in json.dumps(prof)      # numbers and function words only, no text
    for key in ("sentence_mean", "sentence_stdev", "share_over_22", "share_under_8"):
        assert key in prof


def test_voice_profile_needs_two_texts(home, capsys):
    _write_pairs(home, HIS[:1])
    assert cli.main(["voice", "profile"]) == 2
    assert "at least 2 texts" in capsys.readouterr().err


def test_burrows_delta_is_lower_for_his_own_style():
    prof = writing.build_profile(HIS)
    own = writing.burrows_delta(" ".join(HIS), prof)
    other = writing.burrows_delta(DRAFT_OTHER, prof)
    assert own is not None and other is not None
    assert own[0] < other[0] and len(other[1]) == 3


def test_write_check_prints_the_delta_as_info_only(home, tmp_path, capsys):
    f = tmp_path / "draft.md"
    f.write_text("I moved the 12 machines to eu-de this week and the database runs on its new flavor.\n",
                 encoding="utf-8")
    assert cli.main(["write", "check", str(f)]) == 0
    assert "voice profile" not in capsys.readouterr().out          # no profile yet
    _write_pairs(home, HIS)
    assert cli.main(["voice", "profile"]) == 0
    capsys.readouterr()
    assert cli.main(["write", "check", str(f)]) == 0             # info lines never block
    out = capsys.readouterr().out
    assert "voice profile: delta" in out and "(Burrows," in out and "most different:" in out
    assert "result: 0 blocking" in out
