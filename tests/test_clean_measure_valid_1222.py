"""`awb clean measure` never looks clean when nothing ran (the owner's measure of 2026-12-22 on Windows 11: it ended
in half a second with zeros only, because the pack wrote the register of its throw-away laptop in text mode, Python
on Windows wrote CRLF, the register refused its header and every case ended in an error the table did not show).

The tests run the measure with Windows as far as Linux can show it (tests/winsim.py) and with packs of invented
cases that cannot run. `awb clean doctor` names an awb.exe that PATH does not find and an AWB_REPO that is missing,
wrong or of another commit. Invented names only (tests/fixtures.py); the model is a dead loopback port."""
from __future__ import annotations

import os
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

from awb import clean, cleanlm, laptop
from tests import fixtures as fx

ROOT = Path(__file__).resolve().parent.parent
PACK = ROOT / "calibration" / "redteam" / "wipe"
NICK = fx.MEETING_NICKNAMES[1]
SHORT = "Who checks the backup job tonight?\n%s will do it, the restore test is on Monday.\n" % NICK

GOOD = '''
def txt(name, text):
    def build(inbox):
        p = inbox / name
        p.write_text(text, encoding="utf-8")
        return p
    return build


CASES = [
    {"id": "nick", "values": [%(nick)r], "keep": ["restore test"], "build": txt("a.txt", %(text)r)},
    {"id": "plain", "values": [], "keep": ["backup job"], "build": txt("b.txt", "the backup job runs at night\\n")},
]
''' % {"nick": NICK, "text": SHORT}

BROKEN = '''
def build(inbox):
    raise LookupError("a text that must never be printed: %s")


CASES = [{"id": "cannot-run", "values": [], "keep": [], "build": build},
         {"id": "cannot-run-2", "values": [], "keep": [], "build": build}]
''' % NICK

NEEDS_DOCX = '''
def build(inbox):
    import a_module_this_laptop_does_not_have  # noqa: F401


CASES = [{"id": "needs-docx", "values": [], "keep": [], "build": build}]
'''

PDF = '''
def build(inbox):
    from reportlab.pdfgen import canvas
    p = inbox / "note.pdf"
    c = canvas.Canvas(str(p))
    c.drawString(72, 720, "the backup job runs at night")
    c.save()
    return p


CASES = [{"id": "a-pdf", "values": ["a value that cannot leak from a file nobody read"], "keep": [], "build": build}]
'''

EMPTY = "CASES = []\n"


@pytest.fixture
def repo(tmp_path, monkeypatch):
    """A folder as AWB_REPO names it, with the harness of the pack and case modules of the test only."""
    root = tmp_path / "repo"
    wipe = root / "calibration" / "redteam" / "wipe"
    wipe.mkdir(parents=True)
    shutil.copy(PACK / "clean_compare.py", wipe / "clean_compare.py")
    for name, text in (("good", GOOD), ("broken", BROKEN), ("needsdocx", NEEDS_DOCX), ("empty", EMPTY),
                       ("pdf", PDF)):
        (wipe / ("cases_%s.py" % name)).write_text(text, encoding="utf-8")
    monkeypatch.setenv(cleanlm.REPO_ENV, str(root))
    monkeypatch.setenv(laptop.HOME_ENV, str(tmp_path / "laptop"))
    for name in (cleanlm.URL_ENV, cleanlm.MODEL_ENV, cleanlm.TIMEOUT_ENV):
        monkeypatch.delenv(name, raising=False)
    return root


def _row(lines: list[str], name: str) -> str:
    return next(line for line in lines if line.startswith(name))


# --------------------------------------------------------------------------- the cause: CRLF in the register


def test_the_measure_runs_its_cases_on_windows_where_text_mode_writes_crlf(tmp_path):
    """The tiny pack through the measure in a process that looks like Windows: both cases run, the nickname leaks
    with the rules alone as on Linux, no case ends in an error."""
    home = tmp_path / "home"
    pack = tmp_path / "pack"
    home.mkdir()
    pack.mkdir()
    (pack / "cases_tiny.py").write_text(GOOD, encoding="utf-8")
    code = ("import sys, shutil\n"
            "sys.path[:0] = [%r]\nimport winsim\nwinsim.install()\nsys.path.pop(0)\nsys.path.insert(0, %r)\n"
            # the rmtree of Python 3.14 picks its fd variant at import; Windows has the path variant
            "shutil._rmtree_impl = getattr(shutil, '_rmtree_unsafe', None) or shutil._rmtree_impl\n"
            "from awb import cleanlm\n"
            "res = cleanlm.measure(pack=%r)\n"
            "row = res['modules']['tiny']\n"
            "print('RESULT', row['cases'], row['rules']['leak'], row['rules']['loss'], row['rules']['error'])\n"
            % (str(ROOT / "tests"), str(ROOT), str(pack)))
    env = {k: v for k, v in os.environ.items() if not k.startswith("AWB_")}
    env.update(HOME=str(home), USERPROFILE=str(home), AWB_LAPTOP_HOME=str(home / "awb-laptop"),
               PYTHONIOENCODING="utf-8")
    res = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, cwd=home, env=env,
                         timeout=300, stdin=subprocess.DEVNULL)
    assert res.returncode == 0, res.stderr[-3000:]
    assert "RESULT 2 1 0 0" in res.stdout, res.stdout
    assert _row(res.stdout.splitlines(), "tiny").split() == ["tiny", "2", "|", "1", "0", "|", "-", "-"]
    assert "NOT VALID" not in res.stdout and NICK not in res.stdout


def test_the_throw_away_register_is_written_with_lf_whatever_text_mode_does(tmp_path, monkeypatch):
    """Text mode with CRLF line ends, as Python on Windows writes: the register of the throw-away laptop still loads."""
    import io

    from awb import register
    from calibration.redteam.wipe import clean_compare as cc

    real = io.open

    def crlf_open(file, mode="r", buffering=-1, encoding=None, errors=None, newline=None, closefd=True, opener=None):
        if "b" not in mode and any(c in mode for c in "wax+") and newline is None:
            newline = "\r\n"
        return real(file, mode, buffering, encoding, errors, newline, closefd, opener)

    monkeypatch.setenv(laptop.HOME_ENV, str(tmp_path / "before"))
    monkeypatch.setattr(io, "open", crlf_open)
    cc.fresh_laptop(tmp_path)
    assert b"\r" not in laptop.register_path().read_bytes()
    assert register.load(laptop.register_path())


# --------------------------------------------------------------------------- a measure that did not run says so


def test_a_case_that_ends_in_an_error_shows_in_the_table_and_makes_the_measure_invalid(repo):
    lines: list[str] = []
    res = cleanlm.measure(only=["broken", "good"], say=lines.append)
    assert "errors" in lines[1]
    broken = _row(lines, "broken")
    # no case of the module ran: no number for leaks and losses, never a zero; the errors stand in their column
    assert broken.split()[:9] == ["broken", "2", "|", "-", "-", "|", "-", "-", "|"] and "2  <- ERROR" in broken
    assert _row(lines, "good").split() == ["good", "2", "|", "1", "0", "|", "-", "-"]
    assert "ERROR" in _row(lines, "all")
    assert res["errors"] == 2 and res["first_error"] == ("LookupError", "broken", "cannot-run")
    text = "\n".join(lines)
    assert "2 of 4 case runs ended in an error; the first one: LookupError in broken cannot-run" in text
    assert lines[-1].startswith("measure: NOT VALID")
    assert NICK not in text and "must never be printed" not in text


def test_the_command_ends_with_exit_code_1_when_a_case_could_not_run(repo, capsys):
    assert cleanlm.measure_main(["--only", "broken"]) == 1
    out = capsys.readouterr().out
    assert "LookupError" in out and "NOT VALID" in out
    assert cleanlm.measure_main(["--only", "good"]) == 0
    assert "NOT VALID" not in capsys.readouterr().out


def test_a_measure_of_no_case_is_an_error_too(repo, capsys):
    assert cleanlm.measure_main(["--only", "empty"]) == 1
    out = capsys.readouterr().out
    assert "no case ran" in out and "NOT VALID" in out


def test_a_missing_python_module_names_the_packages_to_install(repo):
    lines: list[str] = []
    res = cleanlm.measure(only=["needsdocx"], say=lines.append)
    assert res["first_error"][0] == "ModuleNotFoundError"
    assert any("ModuleNotFoundError" in x and "pip install --user python-docx" in x for x in lines)


def test_a_pdf_that_was_skipped_for_want_of_poppler_is_an_error_not_a_clean_case(repo, monkeypatch, capsys):
    """The full pack with Windows simulated and no poppler: nine pdf cases were skipped, made no copy and counted
    as cases without a leak."""
    from awb import portable
    lines: list[str] = []
    assert cleanlm.measure(only=["pdf"], say=lines.append)["errors"] == 0       # with poppler the case runs
    monkeypatch.setattr(portable, "poppler", lambda name: None)
    lines = []
    res = cleanlm.measure(only=["pdf"], say=lines.append)
    assert res["errors"] == 1 and res["first_error"] == ("FileNotRead", "pdf", "a-pdf")
    assert _row(lines, "pdf").split()[:6] == ["pdf", "1", "|", "-", "-", "|"] and "<- ERROR" in _row(lines, "pdf")
    assert any("FileNotRead in pdf a-pdf" in x and "poppler" in x and "awb clean doctor" in x for x in lines)
    assert lines[-1].startswith("measure: NOT VALID")
    assert cleanlm.measure_main(["--only", "pdf"]) == 1


def test_a_model_that_answers_no_piece_makes_the_measure_invalid(repo, capsys):
    """The dead loopback port: every piece is missed, so the model column is the rules alone and says nothing."""
    model = cleanlm.Model("http://127.0.0.1:9/v1/chat/completions", timeout=2)
    lines: list[str] = []
    res = cleanlm.measure(only=["good"], model=model, say=lines.append)
    assert model.sent and model.missed == model.sent
    assert any(x.startswith("the local model answered no piece") for x in res["problems"])
    assert lines[-1].startswith("measure: NOT VALID")


def test_an_exception_outside_a_case_stops_the_command_with_its_class_alone(repo, monkeypatch, capsys):
    def boom(*args, **kw):
        raise RuntimeError("a path or a value: %s" % NICK)

    monkeypatch.setattr(cleanlm, "measure", boom)
    assert cleanlm.measure_main([]) == 2
    err = capsys.readouterr().err
    assert "RuntimeError" in err and "nothing was measured" in err and NICK not in err


def test_a_laptop_that_cannot_be_made_is_an_error_of_the_case_not_a_crash(repo, tmp_path, monkeypatch):
    from calibration.redteam.wipe import clean_compare as cc

    def no_laptop(root):
        raise PermissionError("no")

    monkeypatch.setattr(cc, "fresh_laptop", no_laptop)
    case = {"id": "x", "values": [], "keep": [], "build": lambda inbox: inbox}
    assert cc.clean_once(case, tmp_path, "docs")["error"] == "PermissionError"


# --------------------------------------------------------------------------- awb clean doctor: awb.exe and AWB_REPO


def _copy_of_awb(root: Path) -> None:
    own = ROOT / "awb"
    for path in own.rglob("*.py"):
        if "__pycache__" in path.parts:
            continue
        target = root / "awb" / path.relative_to(own)
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy(path, target)


def test_the_pack_state_tells_unset_missing_wrong_stale_and_right(repo, tmp_path, monkeypatch):
    assert cleanlm.pack_state() == ("no-pack", 0)                 # the pack without awb/ beside it
    assert "holds no calibration/redteam/wipe" in cleanlm.pack_line()
    _copy_of_awb(repo)
    assert cleanlm.pack_state() == ("ok", 0)
    assert cleanlm.pack_line() == "wipe pack: AWB_REPO holds the pack of the awb that runs"
    # a zip unpacked on Windows by a tool that writes CRLF is the same commit
    one = repo / "awb" / "cleanlm.py"
    one.write_bytes(one.read_bytes().replace(b"\n", b"\r\n"))
    assert cleanlm.pack_state() == ("ok", 0)
    one.write_bytes(one.read_bytes() + b"# an older commit\n")
    (repo / "awb" / "laptop.py").unlink()
    assert cleanlm.pack_state() == ("stale", 2)
    assert cleanlm.pack_line().startswith("wipe pack: STALE") and "(2 files of awb differ)" in cleanlm.pack_line()
    monkeypatch.setenv(cleanlm.REPO_ENV, str(tmp_path / "not-there"))
    assert cleanlm.pack_state() == ("missing", 0) and "not there" in cleanlm.pack_line()
    monkeypatch.setenv(cleanlm.REPO_ENV, str(repo.parent))        # the parent of the unpacked folder
    assert cleanlm.pack_state() == ("no-pack", 0)
    monkeypatch.delenv(cleanlm.REPO_ENV)
    assert cleanlm.pack_state() == ("clone", 0)                   # this test runs in a clone
    monkeypatch.setattr(cleanlm, "pack_dir", lambda: tmp_path / "site-packages" / "awb" / "calibration")
    assert cleanlm.pack_state() == ("unset", 0)
    assert "AWB_REPO is not set" in cleanlm.pack_line() and "main.zip" in cleanlm.pack_line()


def test_a_measure_with_a_stale_pack_says_so_first(repo):
    _copy_of_awb(repo)
    (repo / "awb" / "laptop.py").unlink()
    lines: list[str] = []
    cleanlm.measure(only=["good"], say=lines.append)
    assert lines[1].startswith("warning: the copy of the repository in AWB_REPO is not the commit")


def test_the_doctor_names_an_awb_exe_that_path_does_not_find(tmp_path, monkeypatch):
    scripts = tmp_path / "Python312" / "Scripts"
    scripts.mkdir(parents=True)
    monkeypatch.setattr(laptop, "scripts_dir", lambda: scripts)
    monkeypatch.setenv("PATH", str(tmp_path / "bin"))
    line = clean.awb_path_line()
    assert line.startswith("awb.exe: NOT on PATH") and str(scripts) in line and "py -m awb clean shell" in line
    monkeypatch.setenv("PATH", os.pathsep.join((str(tmp_path / "bin"), str(scripts))))
    assert clean.awb_path_line() == "awb.exe: on PATH (%s)" % scripts
    # an awb of an older install stands first on PATH
    old = tmp_path / "bin"
    old.mkdir()
    (old / "awb").write_text("#!/bin/sh\n", encoding="utf-8")
    (old / "awb").chmod(0o755)
    line = clean.awb_path_line()
    assert line.startswith("awb.exe: PATH finds another awb first") and str(old / "awb") in line


def test_the_doctor_on_windows_carries_the_awb_exe_line_and_the_pack_line(repo, monkeypatch):
    import urllib.error

    class Silent:
        def open(self, *args, **kw):
            raise urllib.error.URLError("no network in a test")

    monkeypatch.setattr(laptop, "scripts_dir", lambda: repo.parent / "Scripts")
    monkeypatch.setattr(shutil, "which", lambda *args, **kw: None)     # the which of Windows needs _winapi
    monkeypatch.setattr(sys, "platform", "win32")
    monkeypatch.setattr(clean, "doctor_targets", lambda: [])
    monkeypatch.setattr(clean, "_system_proxy", lambda: None)
    monkeypatch.setenv("USERPROFILE", str(repo.parent))
    text = "\n".join(clean.doctor(opener=Silent(), model_opener=Silent())[0])
    assert "\nawb.exe: NOT on PATH" in text
    assert "\nwipe pack: the folder of AWB_REPO holds no calibration/redteam/wipe" in text
