"""What the facts audit of 2026-12-22 left for development (its section 9.5), on awb/kb.py, awb/tcp/recheck.py,
awb/tcp/refresh.py and the footer of awb/tcp/price.py.

1. A recheck or a renewal must not put a new check date over a statement that names an older date of its own.
2. `add` and `amend` warn when a fact without a time expiry names a version, a bug, a workaround or a timing.
3. The "no record matches" footer of `awb price find` cites no fact id.
4. "price table" with a section number is no price; an amendment of the source alone is no new wording.
Plus `reclass` and `retag`, the two commands the proposals of the audit needed. Every value here is invented.
"""
from __future__ import annotations

import datetime

import pytest

from awb import cli, kb
from awb.tcp import price, recheck, refresh
from tests.test_kb import add_argv, added_id, new, run
from tests.test_price import api  # noqa: F401  (the price API stand-in)
from tests.test_recheck import READ_BLOCK, Cloud, entry, go, project, run_dir  # noqa: F401

TODAY = datetime.date.today()


def days_ago(n: int) -> str:
    return (TODAY - datetime.timedelta(days=n)).isoformat()


DATED = "On %s the flavor listing of eu-de returned 14 flavors of the family s9" % days_ago(90)

# --------------------------------------------------------------------------- 1. the date in the statement


def test_the_newest_date_of_a_statement_and_when_it_is_stale():
    text = "Seen on 2026-07-20 and again on 2026-09-25; the path /v2/2026-99-99 is no date"
    assert kb.statement_date(text) == "2026-09-25"
    assert kb.stale_date(text, "2026-10-25") == "" and kb.stale_date(text, "2026-10-26") == "2026-09-25"
    assert kb.stale_date("No date here", "2026-10-26") == ""
    assert kb.stale_date("The family ends on 2027-12-31", "2026-10-26") == ""        # a date ahead is not stale


def test_a_recheck_is_refused_over_a_statement_with_an_older_date(home):
    e = new(DATED, checked=days_ago(90), cls="availability")
    with pytest.raises(kb.Refused) as ref:
        kb.recheck(e.id, grade="docs", source="docs mirror, user guide")
    assert "--proved" in ref.value.reasons[0] and days_ago(90) in ref.value.reasons[0]
    assert kb.get(e.id).checked == days_ago(90)                                      # nothing was written
    # a statement without an old date of its own is rechecked as before
    plain = new("ECS servers of the family s9 take a second network card")
    fresh = new("On %s the listing of eu-nl returned 3 families" % days_ago(20), checked=days_ago(20))
    for x in (plain, fresh):
        got = kb.recheck(x.id, grade="docs", source="docs mirror, user guide")
        assert got.statement == x.statement and got.checked == TODAY.isoformat()


def test_a_recheck_with_proved_says_in_the_statement_what_was_read(home):
    e = new(DATED, checked=days_ago(90), cls="availability")
    got = kb.recheck(e.id, grade="docs", source="docs mirror, user guide", proved="the listing held 14 flavors again")
    assert got.checked == TODAY.isoformat()
    assert got.statement == "%s\nChecked again on %s: the listing held 14 flavors again." % (DATED, TODAY.isoformat())
    assert kb.stale_date(got.statement, TODAY.isoformat()) == ""                     # the next recheck passes


def test_the_proved_text_passes_the_checks_of_a_statement(home):
    e = new(DATED, checked=days_ago(90), cls="availability")
    with pytest.raises(kb.Refused) as ref:
        kb.recheck(e.id, grade="docs", source="docs mirror, user guide", proved="the flavor costs 0.05 EUR per hour")
    assert any("the proved text carries a price" in r for r in ref.value.reasons)
    assert kb.get(e.id).statement == DATED


def test_at_most_three_check_notes_stay_and_the_old_form_counts():
    text = "A reading of a day.\nOn 2026-11-01 the state is: the old form."
    for day in (2, 3, 4):
        text = kb.with_check_note(text, "2026-11-%02d" % day, "day %d" % day)
    lines = text.split("\n")
    assert lines == ["A reading of a day.", "Checked again on 2026-11-02: day 2.", "Checked again on 2026-11-03: day 3.",
                     "Checked again on 2026-11-04: day 4."]


def test_a_renewal_follows_the_same_rule(home):
    e = new(DATED, checked=days_ago(90), cls="availability")
    url = "https://docs.example.org/ecs/flavors.html"
    with pytest.raises(kb.Refused) as ref:
        kb.renew(e.id, source=url)
    assert "--proved" in ref.value.reasons[0]
    got = kb.renew(e.id, source=url, proved="the page lists the 14 flavors")
    assert got.statement.endswith("\nChecked again on %s: the page lists the 14 flavors." % TODAY.isoformat())


def test_the_command_takes_proved(home, capsys):
    e = new(DATED, checked=days_ago(90), cls="availability")
    argv = ["recheck", "--grade", "docs", "--source", "docs mirror, user guide", e.id]
    code, out, err = run(argv, capsys)
    assert code == 1 and "refused" in err and "--proved" in err
    code, out, err = run(argv[:-1] + ["--proved", "the listing held 14 flavors again", e.id], capsys)
    assert code == 0 and "rechecked %s" % e.id in out
    assert "Checked again on %s" % TODAY.isoformat() in kb.get(e.id).statement


def test_a_test_line_is_told_in_words():
    block = {"calls": "GET ecs /v1/{project_id}/flavors; GET rds /v3/{project_id}/datastores/mysql"}
    assert recheck.test_words(block, "flavors[name=s9.medium.1].state has normal") == \
        "GET ecs /v1/{project_id}/flavors answered with normal in flavors[name=s9.medium.1].state"
    assert recheck.test_words(block, "2:dataStores.0.name is 8.4") == \
        "GET rds /v3/{project_id}/datastores/mysql answered with dataStores.0.name equal to 8.4"
    assert recheck.test_words(block, "2:status is 404") == "GET rds /v3/{project_id}/datastores/mysql answered with status 404"
    assert recheck.test_words(block, "1:flavors lacks s2.medium.1") == \
        "GET ecs /v1/{project_id}/flavors answered with flavors without s2.medium.1"
    assert recheck.test_words(block, "the widget reaches the state active") == "the widget reaches the state active"


def test_a_run_writes_what_it_read_into_a_dated_statement_and_no_test_syntax(project, home):  # noqa: F811
    dated = entry("On %s ECS flavor s9.medium.1 read normal in eu-de-01" % days_ago(400), READ_BLOCK)
    plain = entry("ECS flavor s9.medium.1 is offered in eu-de-01 as a general purpose flavor", READ_BLOCK)
    code, lines, errors = go(Cloud())
    assert code == 0, errors
    got = kb.get(dated.id)
    assert got.checked == TODAY.isoformat() and got.statement.startswith(dated.statement + "\n")
    note = got.statement.split("\n")[-1]
    assert note == ("Checked again on %s: GET ecs /v1/{project_id}/cloudservers/flavors answered with "
                    "eu-de-01(normal) in flavors[name=s9.medium.1].os-extra_specs.cond:operation:az." % TODAY.isoformat())
    assert " has " not in note and "1:" not in note
    assert kb.get(plain.id).statement == plain.statement                 # no date of its own: nothing is added
    assert "the statement says what the run read" in (run_dir(project) / "RESULT.md").read_text()


def test_a_confirmed_row_of_the_refresh_notes_a_dated_statement(home):
    e = new(DATED, checked=days_ago(90), cls="availability")
    plain = new("ECS servers of the family s9 take a second network card")
    rows = [{"id": x.id, "verdict": "confirmed", "grade": "docs", "source": "docs mirror, user guide"}
            for x in (e, plain)]
    applied, _ = refresh._apply(rows)
    assert [a.ok for a in applied] == [True, True]
    assert kb.get(e.id).statement == "%s\nChecked again on %s: %s." % (DATED, TODAY.isoformat(), refresh.CONFIRMED_NOTE)
    assert kb.get(plain.id).statement == plain.statement


# --------------------------------------------------------------------------- 2. the timer warning

AGING = {
    "version number": "The provider 1.37.15 creates a dedicated load balancer with one size argument",
    "bug": "A known issue of the console hides the second network card of a server",
    "workaround": "The workaround for the missing tag filter is a listing by name prefix",
    "timing": "A new NAT gateway reached the state ACTIVE after about 17 seconds",
}


@pytest.mark.parametrize("kind", sorted(AGING))
def test_add_warns_on_a_fact_without_expiry_that_ages_and_still_writes_it(home, capsys, kind):
    code, out, err = run(add_argv(AGING[kind], grade="live", cls="api", source="live API call, eu-de"), capsys)
    assert code == 0 and "expires none" in out
    kb_id = added_id(out)
    assert "awb kb add: warning: %s has no time expiry" % kb_id in err and "names a %s" % kind in err
    assert "awb kb reclass %s availability" % kb_id in err and "refused" not in err
    assert kb.get(kb_id).statement == AGING[kind]


def test_amend_warns_too_and_a_timed_or_plain_fact_gets_no_warning(home, capsys):
    e = new("A dedicated load balancer takes one size argument", grade="live", source="live call")
    code, out, err = run(["amend", e.id, AGING["version number"]], capsys)
    assert code == 0 and "awb kb amend: warning: %s has no time expiry" % e.id in err
    # no warning for a fact with a timer or without an aging word
    code, out, err = run(add_argv(AGING["bug"], grade="docs", cls="api"), capsys)                # docs: timed
    assert code == 0 and "warning" not in err
    code, out, err = run(add_argv(AGING["timing"], grade="live", cls="availability", source="live call"), capsys)
    assert code == 0 and "warning" not in err
    code, out, err = run(add_argv("An ECS takes up to 12 network cards, read on 2026-11-20 in eu-de",
                                  grade="live", cls="stable", source="live call"), capsys)
    assert code == 0 and "expires none" in out and "warning" not in err                         # a date is no version


# --------------------------------------------------------------------------- reclass and retag


def test_reclass_moves_the_class_and_the_expiry_follows_the_check_date(home, capsys):
    e = new(AGING["version number"], grade="live", source="live call", checked=days_ago(10))
    assert e.expires == kb.NEVER
    code, out, err = run(["reclass", "--why", "a provider version ages", e.id, "availability"], capsys)
    assert code == 0 and "reclassed %s: class api to availability, expires none to %s" % (e.id, days_ago(-20)) in out
    got = kb.get(e.id)
    assert (got.cls, got.expires, got.statement, got.checked) == ("availability", days_ago(-20), e.statement, e.checked)
    back = kb.reclass(e.id, "stable")
    assert back.cls == "stable" and back.expires == kb.NEVER


def test_reclass_refuses_the_same_class_a_retired_entry_and_an_unknown_class(home, capsys):
    e = new("ECS servers of the family s9 take a second network card")
    code, out, err = run(["reclass", "--why", "none", e.id, "api"], capsys)
    assert code == 1 and "has the class api already" in err
    with pytest.raises(kb.KBError):
        kb.reclass(e.id, "weekly")
    kb.retire(e.id, "withdrawn in a test")
    with pytest.raises(kb.Refused):
        kb.reclass(e.id, "stable")


def test_retag_adds_and_removes_and_keeps_one_tag(home, capsys):
    e = new("ECS servers of the family s9 take a second network card", grade="live", source="live call", cls="stable")
    code, out, err = run(["retag", "--add", "vpc,evs", "--remove", "ecs", e.id], capsys)
    assert code == 0 and kb.get(e.id).tags == ("vpc", "evs")
    code, out, err = run(["retag", "--add", "no-such-tag", e.id], capsys)
    assert code == 1 and "not in rules/tags.txt" in err and "no-such-tag" not in err
    code, out, err = run(["retag", "--remove", "vpc,evs", e.id], capsys)
    assert code == 1 and "keeps at least one tag" in err
    code, out, err = run(["retag", "--remove", "ecs", e.id], capsys)
    assert code == 1 and "does not carry the tag" in err
    assert kb.get(e.id).tags == ("vpc", "evs")


def test_a_tag_of_a_short_kind_brings_the_timer(home, monkeypatch):
    monkeypatch.setattr(kb, "known_tags", lambda: ["ecs", "quota"])
    e = new("ECS servers of the family s9 take a second network card", grade="live", source="live call", cls="stable")
    assert e.expires == kb.NEVER
    assert kb.retag(e.id, add=["quota"]).expires != kb.NEVER


# --------------------------------------------------------------------------- 3. the footer


def test_the_no_record_footer_cites_no_fact(home, api, capsys):  # noqa: F811
    assert cli.main(["price", "find", "ecs", "--flavor", "s9.huge.1"]) == 1
    out = capsys.readouterr().out
    footer = out.strip().split("\n")[-1]
    assert footer == price.NO_RECORD_FOOTER and "no proof" in footer
    assert "KB-" not in price.NO_RECORD_FOOTER and "service description" in price.NO_RECORD_FOOTER


# --------------------------------------------------------------------------- 4. the price check and the source


@pytest.mark.parametrize("text", [
    "service description of 18.11.2026, price table of section 6.5.5, read 2026-12-22",
    "service description, revision 18.11.2026, price table 6.9.2",
    "the prices of revision 18.11.2026 and the fees of chapter 6",
])
def test_a_place_in_a_document_is_no_price(home, text):
    assert kb.price_hits(text) == []
    e = new("Direct Connect ports come in three sizes", source=text)
    assert e.source == text


@pytest.mark.parametrize("text", [
    "The price table says 12 per month", "The flavor is billed at 0,12 per hour", "the price table 12 EUR",
    "the fee table 7 costs 12", "prices in section 3 are 5 EUR",
])
def test_a_price_next_to_a_document_word_is_still_a_price(home, text):
    assert len(kb.price_hits(text)) == 1
    with pytest.raises(kb.Refused) as ref:
        new("Direct Connect ports come in three sizes", source=text)
    assert any("carries a price" in r for r in ref.value.reasons)


def test_an_amendment_of_the_source_alone_is_no_new_wording(home, capsys):
    first = new("ECS flavor s3.large.2 has 2 vCPUs and 4 GiB of memory in the region eu-de")
    twin = new("ECS flavor s3.large.2 has 2 vCPUs and 4 GiB of memory in the region eu-de today", force_new=True)
    code, out, err = run(["amend", "--source", "docs mirror, flavor page", twin.id, twin.statement], capsys)
    assert code == 0, err
    assert kb.get(twin.id).source == "docs mirror, flavor page" and kb.get(twin.id).statement == twin.statement
    code, out, err = run(["amend", first.id, twin.statement + " still"], capsys)      # a new wording is weighed
    assert code == 1 and "too similar" in err
