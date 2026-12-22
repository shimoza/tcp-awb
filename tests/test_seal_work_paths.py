"""seal/setup.sh makes its places below the work user's home without following a link (seal/workpath.py).

The work user owns its home and the shared folders, so a name below them can be a link when the script runs as
root. The script's mkdir, chown, chmod and install go through one helper there that walks by descriptor. The tests
run the helper and the script's own wrappers as the test user in a throw-away home."""
from __future__ import annotations

import grp
import os
import pwd
import stat
import subprocess
import sys
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parent.parent
HELPER = REPO / "seal" / "workpath.py"
SETUP = REPO / "seal" / "setup.sh"
USER = pwd.getpwuid(os.getuid()).pw_name
GROUP = grp.getgrgid(os.getgid()).gr_name


def helper(*args) -> subprocess.CompletedProcess:
    return subprocess.run([sys.executable, "-I", str(HELPER), *map(str, args)], capture_output=True, text=True)


def mode(path: Path) -> int:
    return stat.S_IMODE(os.lstat(path).st_mode)


@pytest.fixture
def home(tmp_path):
    h = tmp_path / "home"
    (h / "tcp-shared").mkdir(parents=True)
    victim = tmp_path / "victim"
    victim.mkdir(mode=0o755)
    (victim / "kept.txt").write_text("kept\n", encoding="utf-8")
    return h, victim


def wrappers(home: Path, line: str, switch: str = "test") -> subprocess.CompletedProcess:
    """The block of seal/setup.sh between its two marks, with LINE run after it as the script would."""
    text = SETUP.read_text(encoding="utf-8")
    block = text[text.index("# >>> work paths"):text.index("# <<< work paths")]
    script = ('die() { echo "setup: $*" >&2; exit 1; }\nwork_home=%s\nseal_dir=%s\nWORK_USER=%s\nWORK_GROUP=%s\n%s\n%s\n'
              % (home, REPO / "seal", USER, GROUP, block, line))
    return subprocess.run(["bash", "-c", script], capture_output=True, text=True,
                          env=dict(os.environ, AWB_SETUP_WORKPATH=switch))


def test_a_run_that_is_not_root_takes_the_programs_of_its_path(home):
    """The seal runs as root; a dry run and a step under the tests keep their stand-in programs."""
    if os.geteuid() == 0:
        pytest.skip("a run as root always takes the helper")
    h, _ = home
    res = wrappers(h, 'mkdir -p "$work_home/plain"; below_work "$work_home/plain" && echo helper || echo program',
                   switch="")
    assert res.returncode == 0 and res.stdout.strip() == "program" and (h / "plain").is_dir()


def test_a_folder_is_made_with_its_mode_and_parents(home):
    h, _ = home
    assert helper("dir", h, "tcp-shared/owner-waits", "2770", USER, GROUP).returncode == 0
    assert (h / "tcp-shared" / "owner-waits").is_dir() and mode(h / "tcp-shared" / "owner-waits") == 0o2770
    assert helper("dir", h, "tcp-shared/owner-waits", "2750", USER, GROUP).returncode == 0   # again: the mode is set
    assert mode(h / "tcp-shared" / "owner-waits") == 0o2750


@pytest.mark.parametrize("rel", ["tcp-shared/owner-waits", ".claude", "tcp-shared/build"])
def test_a_link_where_the_folder_must_be_is_refused_and_its_target_untouched(home, rel):
    h, victim = home
    (h / rel).symlink_to(victim)
    res = helper("dir", h, rel, "2770", USER, GROUP)
    assert res.returncode == 3 and "a link" in res.stderr and str(victim) not in res.stderr
    assert mode(victim) == 0o755 and sorted(os.listdir(victim)) == ["kept.txt"]


def test_a_link_on_the_way_is_refused(home):
    h, victim = home
    os.rmdir(h / "tcp-shared")
    (h / "tcp-shared").symlink_to(victim)
    assert helper("dir", h, "tcp-shared/crosscheck", "2770", USER, GROUP).returncode == 3
    assert sorted(os.listdir(victim)) == ["kept.txt"] and mode(victim) == 0o755


def test_owner_and_mode_of_a_link_are_refused(home):
    h, victim = home
    (h / ".claude").symlink_to(victim)
    assert helper("own", h, ".claude", USER, GROUP).returncode == 3
    assert helper("mode", h, ".claude", "700").returncode == 3
    assert mode(victim) == 0o755


def test_a_file_is_written_beside_its_place_and_replaces_a_link(home, tmp_path):
    h, victim = home
    src = tmp_path / "settings.json"
    src.write_text("{}\n", encoding="utf-8")
    (h / ".claude").mkdir()
    (h / ".claude" / "settings.json").symlink_to(victim / "kept.txt")
    assert helper("file", h, ".claude/settings.json", "644", USER, GROUP, src).returncode == 0
    target = h / ".claude" / "settings.json"
    assert not target.is_symlink() and target.read_text(encoding="utf-8") == "{}\n" and mode(target) == 0o644
    assert (victim / "kept.txt").read_text(encoding="utf-8") == "kept\n"
    assert sorted(os.listdir(h / ".claude")) == ["settings.json"]


def test_a_file_into_a_linked_folder_is_refused(home, tmp_path):
    h, victim = home
    src = tmp_path / "settings.json"
    src.write_text("{}\n", encoding="utf-8")
    (h / ".claude").symlink_to(victim)
    assert helper("file", h, ".claude/settings.json", "644", USER, GROUP, src).returncode == 3
    assert sorted(os.listdir(victim)) == ["kept.txt"]


@pytest.mark.parametrize("rel", ["../victim", "/etc", "a/./b", ""])
def test_a_place_outside_the_home_is_refused(home, rel):
    h, victim = home
    assert helper("dir", h, rel, "755", USER, GROUP).returncode == 3
    assert mode(victim) == 0o755


@pytest.mark.parametrize("line", [
    'install -d -o "$WORK_USER" -g "$WORK_GROUP" -m 2770 "$work_home/tcp-shared/owner-waits"',
    'mkdir -p "$work_home/tcp-shared/owner-waits"',
    'chown "$WORK_USER:$WORK_GROUP" "$work_home/tcp-shared/owner-waits"',
    'chmod 700 "$work_home/tcp-shared/owner-waits"',
])
def test_the_scripts_own_commands_do_not_follow_a_link_below_the_work_home(home, line):
    h, victim = home
    (h / "tcp-shared" / "owner-waits").symlink_to(victim)
    res = wrappers(h, line)
    assert res.returncode == 1 and "could not be made safely" in res.stderr
    assert mode(victim) == 0o755 and sorted(os.listdir(victim)) == ["kept.txt"]


def test_the_scripts_own_commands_work_below_the_home_and_leave_other_paths_to_the_program(home, tmp_path):
    h, _ = home
    line = ('install -d -o "$WORK_USER" -g "$WORK_GROUP" -m 2770 "$work_home/tcp-shared/crosscheck" && '
            'mkdir -p "$work_home/.claude" && chown "$WORK_USER:$WORK_GROUP" "$work_home/.claude" && '
            'chmod 700 "$work_home/.claude" && install -d -m 755 %s/other && chmod 750 %s/other'
            % (tmp_path, tmp_path))
    res = wrappers(h, line)
    assert res.returncode == 0, res.stderr
    assert mode(h / "tcp-shared" / "crosscheck") == 0o2770 and mode(h / ".claude") == 0o700
    assert mode(tmp_path / "other") == 0o750


def test_every_root_command_of_the_script_below_the_work_home_is_one_the_wrappers_take():
    """A new line of the script that names a place below the work home with another program is found here."""
    known = ("install", "mkdir", "chown", "chmod", "chattr", "rm", "runuser", "mv")
    for n, raw in enumerate(SETUP.read_text(encoding="utf-8").splitlines(), 1):
        line = raw.strip()
        if '"$work_home/' not in line or not line.startswith(("run ", "try_run ", "run_if_present ")):
            continue
        words = line.split()
        program = words[2] if words[0] == "run_if_present" else words[1]
        assert program in known, "seal/setup.sh:%d runs %s below the work home" % (n, program)
