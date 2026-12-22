"""The command guard reads a cd as the shell runs it (awb/toolguard.py, _shell_checks): it holds for the commands
joined to it by &&. After a `;` or a new line the shell may stand in the old folder as well, so a relative path
there is taken against both. A relative cd that a loop or a function may run more than once is unreadable, and the
words of a brace expansion are checked one by one."""
from __future__ import annotations

import pytest

from awb import toolguard
from tests.test_guard_review import OTHER, bash, world  # noqa: F401

# --------------------------------------------------------------------------- a cd and what follows it


@pytest.mark.parametrize("command", [
    "cd /nonexistent/a; cat ../%s/STATE.md" % OTHER,
    "cd /nonexistent/a/b\ncat ../%s/STATE.md" % OTHER,
    "cd /tmp/x/y; cd /tmp/x/z; cat ../%s/STATE.md" % OTHER,
    "cd /tmp/a && true; cat ../%s/STATE.md" % OTHER,
    "true; cd /tmp/a; sed -n 1p ../%s/SCOPE.md" % OTHER,
])
def test_a_path_after_a_cd_and_a_semicolon_is_taken_against_the_old_folder_too(world, command):
    assert bash(world, command) is not None


@pytest.mark.parametrize("command", [
    "cd notes && ls",
    "cd notes && sed -n 1,5p ../SCOPE.md",
    "cd notes; ls; cat ../SCOPE.md",
    "cd notes\nwc -l *.md",
    "mkdir -p out && cd out && touch a.txt && cd .. && ls out",
])
def test_the_usual_cd_of_a_session_passes_as_before(world, command):
    (world["own"] / "notes").mkdir(exist_ok=True)
    assert bash(world, command) is None


def test_a_cd_joined_by_and_still_decides_the_folder_of_the_next_command(world):
    assert bash(world, "cd .. && cat %s/STATE.md" % OTHER) is not None
    assert bash(world, "cd notes && cat ../../%s/STATE.md" % OTHER) is not None


# --------------------------------------------------------------------------- a cd that may run more than once


@pytest.mark.parametrize("command", [
    "for i in 1 2 3; do cd ..; done; cat %s/STATE.md" % OTHER,
    "for i in 1 2; do cd ..; done; ls",
    "while cd ..; do break; done; ls",
    "i=0; until [ $i = 2 ]; do cd ..; i=2; done; ls",
    "f() { cd ..; }; f; f; ls",
    "function up { cd ..; }; up; up; ls",
    "for i in 1 2; do pushd ..; done; ls",
    'for i in 1 2; do eval "cd .."; done; ls',
])
def test_a_relative_cd_that_may_run_more_than_once_is_unreadable(world, command):
    assert bash(world, command) == toolguard.UNREADABLE


@pytest.mark.parametrize("command", [
    "for d in notes deliverables; do (cd notes && ls); done",
    "for f in a.md b.md; do wc -l $f; done",
    "for d in notes deliverables; do ls $d; done; cd notes && ls",
    "while read -r line; do echo x; done < notes.txt",
])
def test_a_loop_without_a_repeated_relative_cd_passes_as_before(world, command):
    for name in ("notes", "deliverables"):
        (world["own"] / name).mkdir(exist_ok=True)
    assert bash(world, command) is None


# --------------------------------------------------------------------------- brace expansion


@pytest.mark.parametrize("command", [
    "cat .{.,}/%s/STATE.md" % OTHER,
    "cat ..{/%s,}/STATE.md" % OTHER,
    "cat .{.,}/{x,%s}/STATE.md" % OTHER,
    "sed -n 1p {.,}./%s/SCOPE.md" % OTHER,
    "cat ../{%s,x}/STATE.md" % OTHER,
    "cat ~/{.ssh,notes}/id_ed25519",
    "cd {..,.} && ls",
])
def test_every_word_of_a_brace_expansion_is_checked(world, command):
    assert bash(world, command) is not None


@pytest.mark.parametrize("command", [
    "ls deliverables/{a,b}.md",
    "cp notes/a.md notes/a.md.{bak,old}",
    "touch out/part{1..3}.txt",
    "mkdir -p out/{img,src}",
    "awb cloud call GET vpc /v1/{project_id}/vpcs --tenant test-1",
    "ls deliverables/{en,de}/*.md",
])
def test_a_brace_expansion_inside_the_project_passes(world, command):
    assert bash(world, command) is None


def test_the_words_of_a_brace_expansion():
    words = toolguard._brace_words
    assert words("a/{b,c}/d") == ["a/b/d", "a/c/d"]
    assert words("f{1..3}") == ["f1", "f2", "f3"] and words("{c..a}") == ["c", "b", "a"]
    assert words("{a,{b,c}}x") == ["ax", "bx", "cx"]
    assert words("/v1/{project_id}/x") == ["/v1/{project_id}/x"] and words("${HOME}/x") == ["${HOME}/x"]
    assert words("{a}{b,c}") == ["{a}b", "{a}c"]
    with pytest.raises(toolguard._Refused):
        words("{1..500}")
    with pytest.raises(toolguard._Refused):
        words("{a,b}{a,b}{a,b}{a,b}{a,b}{a,b}{a,b}")
