"""UX review 2026-12-21, fix 8: a follow-up ask closes with the release that settles its chain. Two follow-ups of
tcp-q4zj stayed open for two days after the fix was live, because only the ask a commit names was closed. An ask
that names the handle of another ask of its project is in one chain with it; the release that closes one closes the
open ones of the chain, and the project closes an ask outside the chain itself with `awb dev settle`."""
from __future__ import annotations

from pathlib import Path

from awb import cli, deploy, devask, events
from tests import fixtures as fx
from tests.test_close_the_loops import asks, new_ask  # noqa: F401
from tests.test_deploy import commit, git

RELEASE = "c" * 40
LATER = "d" * 40


def notes(pr) -> list[str]:
    return [f.read_text(encoding="utf-8") for f in sorted((Path(pr.path) / "notes/from-dev").glob("*.md"))]


def test_the_release_of_an_ask_closes_the_open_follow_up_that_names_it(asks, capsys):
    home, pr = asks
    first = new_ask(asks, "translate compares a year with its sentence dot")
    follow = new_ask(asks, "follow-up to notices/dev/%s: the number lists are equal and it still refuses" % first.stem)
    other = new_ask(asks, "the link of the lab bucket dies after 25 minutes")
    assert devask.chain(home, first.stem) == [follow.stem] and devask.chain(home, follow.stem) == [first.stem]
    assert devask.chain(home, other.stem) == []
    capsys.readouterr()
    assert cli.main(["dev", "close", "--release", RELEASE, first.stem]) == 0
    out = capsys.readouterr().out.splitlines()
    assert out[0].startswith("%s: development ask %s live in release ccccccc, note " % (pr.code, first.stem))
    assert out[1].startswith("%s: development ask %s closed with its chain (%s) in release ccccccc, note "
                             % (pr.code, follow.stem, first.stem))
    assert len(out) == 2
    data = devask.read(follow)
    assert data["state"] == "closed" and data["release"] == RELEASE and data["chain"] == first.stem
    assert devask.read(first)["state"] == "closed" and "chain" not in devask.read(first)
    assert devask.read(other)["state"] == "open"                      # outside the chain: it stays
    said = notes(pr)
    assert len(said) == 2
    assert "is in one chain with %s, which release ccccccc settles" % first.stem in said[1]
    assert "awb dev reopen %s --error TEXT" % follow.stem in said[1]
    # the note of the named ask names what is still open and how the project closes it
    assert "Still open of this project: %s." % other.stem in said[0] and "awb dev settle HANDLE" in said[0]
    assert follow.stem not in said[0].split("Still open")[1]
    assert [e["id"] for e in events.read(home.shared / "build") if e.get("ev") == "end"] == [first.stem, follow.stem]
    fx.assert_no_fixture_name("\n".join(out + said))


def test_a_chain_runs_over_several_links_and_the_follows_option(asks, capsys):
    home, pr = asks
    first = new_ask(asks, "the first problem")
    assert cli.main(["dev", "ask", "the same thing in another shape", "--follows", first.stem]) == 0
    second = sorted((home.shared / "notices/dev").glob("*.md"))[-1]
    assert "follows %s: the release that settles one closes the open asks of the chain" % first.stem in \
        capsys.readouterr().out
    assert devask.read(second)["follows"] == [first.stem]
    third = new_ask(asks, "reply to the note on ask %s: one more line fails" % second.stem)
    assert devask.chain(home, third.stem) == [first.stem, second.stem]
    # a release that names the last one closes the whole chain, the first ones as its members
    lines, ok = devask.released(home, [third.stem], RELEASE)
    assert ok and len(lines) == 3
    assert [devask.read(f)["state"] for f in (first, second, third)] == ["closed"] * 3
    assert devask.read(first)["chain"] == third.stem and devask.read(second)["chain"] == third.stem


def test_follows_takes_only_an_ask_of_this_project(asks, capsys):
    home, _ = asks
    new_ask(asks)
    for bad in ("2026-12-19-tcp-zzzz-1", "2026-12-19-%s-99" % asks[1].code, "../x"):
        assert cli.main(["dev", "ask", "one more", "--follows", bad]) == 2
        assert "--follows takes the handle of an ask of this project" in capsys.readouterr().err
    assert len(list((home.shared / "notices/dev").glob("*.md"))) == 1
    # a handle of another project in the text is no link
    foreign = new_ask(asks, "like 2026-12-19-tcp-zzzz-1 of another project")
    assert devask.chain(home, foreign.stem) == [] and "follows" not in devask.read(foreign)


def test_a_commit_that_names_a_closed_ask_settles_its_open_follow_up(asks, tmp_path, capsys):
    home, pr = asks
    first = new_ask(asks, "translate compares a year with its sentence dot")
    assert devask.released(home, [first.stem], RELEASE)[1]
    follow = new_ask(asks, "still refused in %s after the fix, line 50" % first.stem)
    alone = new_ask(asks, "something else")
    # the plan of the deploy offers the closed ask too, because an open one follows it
    assert devask.open_handles(home) == {first.stem, follow.stem, alone.stem}
    repo = tmp_path / "history"
    repo.mkdir()
    git(repo, "init", "-q")
    (repo / "f").write_text("1")
    target = commit(repo, "Writing keep: every case of the unit (ask %s)" % first.stem)
    assert deploy.released_asks(deploy.subprocess.run, repo, target) == [first.stem]
    capsys.readouterr()
    assert cli.main(["dev", "close", "--release", LATER, first.stem]) == 0
    out = capsys.readouterr().out.splitlines()
    assert len(out) == 1 and "%s closed with its chain (%s) in release ddddddd" % (follow.stem, first.stem) in out[0]
    assert devask.read(follow)["release"] == LATER and devask.read(first)["release"] == RELEASE
    assert devask.open_handles(home) == {alone.stem}
    # nothing open follows it any more: the next close of the same handle says and writes nothing
    assert cli.main(["dev", "close", "--release", LATER, first.stem]) == 0
    assert capsys.readouterr().out == ""


def test_a_follow_up_closed_with_its_chain_can_be_reopened(asks, capsys):
    home, pr = asks
    first = new_ask(asks, "the first problem")
    follow = new_ask(asks, "follow-up to %s: more of it" % first.stem)
    assert devask.released(home, [first.stem], RELEASE)[1]
    assert cli.main(["dev", "reopen", follow.stem, "--error", "line 50 is still refused"]) == 0
    data = devask.read(follow)
    assert data["state"] == "open" and data["reopened"] == 1 and data["reopened_release"] == RELEASE
    assert devask.read(first)["state"] == "closed"


def test_the_project_settles_an_ask_of_its_own(asks, capsys):
    home, pr = asks
    first = new_ask(asks, "translate still refuses after the year fix")
    capsys.readouterr()
    assert cli.main(["dev", "settle", first.stem]) == 0
    assert capsys.readouterr().out.strip() == "notices/dev/%s settled by the project" % first.name
    data = devask.read(first)
    assert data["state"] == "closed" and data["settled"] and "answer" not in data and "release" not in data
    assert devask.open_asks(home) == [] and notes(pr) == []
    assert any(e.get("id") == first.stem and e.get("ev") == "end" for e in events.read(home.shared / "build"))
    assert cli.main(["dev", "status", "--all"]) == 0
    assert "(settled by the project)" in capsys.readouterr().out
    # a second time, a foreign handle and a bad one are refused with one line
    assert cli.main(["dev", "settle", first.stem]) == 2
    assert "closed already" in capsys.readouterr().err
    assert cli.main(["dev", "settle", "2026-12-19-tcp-zzzz-1"]) == 2
    assert cli.main(["dev", "settle", "../" + first.stem]) == 2
    capsys.readouterr()


def test_an_ask_that_reads_as_a_follow_up_and_names_none_is_told_the_handles(asks, capsys):
    home, _ = asks
    first = new_ask(asks, "translate compares a year with its sentence dot")
    capsys.readouterr()
    assert cli.main(["dev", "ask", "translate still refuses after the year fix, lines 3, 48 and 50"]) == 0
    out = capsys.readouterr().out
    assert "this reads as a follow-up and names no earlier ask (%s)" % first.stem in out
    assert "--follows" in out and "awb dev settle HANDLE" in out
    # an ask of its own says nothing more
    assert cli.main(["dev", "ask", "the docs filter is missing"]) == 0
    assert capsys.readouterr().out.count("\n") == 1
