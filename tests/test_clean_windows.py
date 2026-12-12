"""`awb clean` runs natively on Windows with the Python of python.org (B-138, the owner's word of 2026-12-11: the corporate VPN
blocks every packet from WSL, so a WSL awb clean cannot reach the local model). Linux cannot run Windows, so these
tests run the code with Windows as far as Linux can show it: tests/winsim.py takes fcntl, pwd and the POSIX flags
away, refuses dir_fd and the opening of a folder, records a descriptor without O_BINARY and writes CRLF for a text
file opened without newline, and sys.platform is win32. Invented names only (tests/fixtures.py); nothing leaves this
machine (the proxy of the doctor run is a dead loopback port, the model a loopback server of the test)."""
from __future__ import annotations

import http.server
import json
import os
import re
import shutil
import subprocess
import sys
import threading
import zipfile
from pathlib import Path

import pytest

from awb import clean, cleanupdate, laptop, portable, rulesdir
from tests import fixtures as fx

ROOT = Path(__file__).resolve().parent.parent
WINSIM = ROOT / "tests" / "winsim.py"
CLEAN_MODULES = ("awb.clean", "awb.cleanfetch", "awb.cleanfiles", "awb.cleaninventory", "awb.cleanlm",
                 "awb.cleanlogs", "awb.cleanreport", "awb.cleanserve", "awb.cleanupdate", "awb.laptop",
                 "awb.portable", "awb.rulesdir", "awb.cli", "awb.intake", "awb.extract.pdf", "awb.extract.office",
                 "awb.extract.mail", "awb.extract.archive", "awb.obs", "awb.bucket", "awb.putbase", "awb.hooks",
                 "awb.gate", "awb.receipt", "awb.ownerrun")
TEXT = ("%s of %s wrote to %s about the Load Balancer in %s.\nSecond line.\n"
        % (fx.PERSON_FORMS[0], fx.CUSTOMER_FORMS[0], "someone@" + fx.CUSTOMER_DOMAIN, fx.PLACE_FORMS[0]))
LOG = "2026-01-01 user=tbeisp host=srv01.%s ip=10.1.2.3 password=abc123\n" % fx.CUSTOMER_DOMAIN


def _env(home: Path, **extra) -> dict:
    env = {k: v for k, v in os.environ.items() if k not in clean.PROXY_VARS and not k.startswith("AWB_")}
    env.update(HOME=str(home), USERPROFILE=str(home), PYTHONPATH=str(ROOT), AWB_LAPTOP_HOME=str(home / "awb-laptop"),
               AWB_WORK_HOME=str(home / "work"), WINSIM_LOG=str(home / "winsim.log"), PYTHONIOENCODING="utf-8")
    env.update(extra)
    return env


def _sim(home: Path, *argv: str, code: str | None = None, **extra) -> subprocess.CompletedProcess:
    """`awb ARGV` (or the Python `code`) in a process that looks like Windows."""
    cmd = ([sys.executable, str(WINSIM), *argv] if code is None else
           [sys.executable, "-c", "import sys; sys.path[:0] = [%r]; import winsim; winsim.install()\n%s"
            % (str(ROOT / "tests"), code)])
    return subprocess.run(cmd, capture_output=True, text=True, cwd=home, env=_env(home, **extra), timeout=300,
                          stdin=subprocess.DEVNULL)


def _findings(home: Path) -> list[str]:
    log = home / "winsim.log"
    return log.read_text(encoding="utf-8").splitlines() if log.exists() else []


@pytest.fixture
def winhome(tmp_path):
    home = tmp_path / "home"
    home.mkdir()
    return home


def _register(home: Path, **extra) -> None:
    forms = [fx.CUSTOMER_FORMS[0], fx.PERSON_FORMS[0]]
    res = _sim(home, code="from awb import laptop\nlaptop.ask_forms(%r, read=iter(%r).__next__, tty=True)"
               % (fx.CUSTOMER_CODE, [f + "\n" for f in forms] + [""]), **extra)
    assert res.returncode == 0, res.stderr


# --------------------------------------------------------------------------- imports and the lock helper


def test_every_clean_module_imports_without_fcntl_pwd_and_the_posix_flags(winhome):
    code = ("import importlib\nfor m in %r:\n    importlib.import_module(m)\nimport fcntl" % (CLEAN_MODULES,))
    res = _sim(winhome, code=code)
    # every module imported; the last line proves the simulation really took fcntl away
    assert "import of fcntl halted" in res.stderr, res.stderr[-2000:]
    assert res.stderr.count("Traceback") == 1


def test_the_lock_helper_on_linux_excludes_a_second_descriptor(tmp_path, monkeypatch):
    monkeypatch.setattr(sys, "platform", "linux")
    path = tmp_path / "x.lock"
    a = os.open(path, os.O_RDWR | os.O_CREAT, 0o600)
    b = os.open(path, os.O_RDWR | os.O_CREAT, 0o600)
    try:
        portable.lock(a)
        assert portable.try_lock(b) is False
        os.close(a)
        a = -1
        assert portable.try_lock(b) is True
    finally:
        for fd in (a, b):
            if fd >= 0:
                os.close(fd)


def test_the_lock_helper_on_windows_locks_the_first_byte_with_msvcrt(tmp_path, monkeypatch):
    import types

    calls = []
    fake = types.SimpleNamespace(LK_LOCK=1, LK_NBLCK=2, locking=lambda fd, mode, n: calls.append((mode, n)))
    monkeypatch.setitem(sys.modules, "msvcrt", fake)
    monkeypatch.setattr(sys, "platform", "win32")
    fd = os.open(tmp_path / "x.lock", os.O_RDWR | os.O_CREAT, 0o600)
    try:
        os.write(fd, b"abc")
        portable.lock(fd)
        assert portable.try_lock(fd) is True
        assert calls == [(1, 1), (2, 1)]
        assert os.lseek(fd, 0, os.SEEK_CUR) == 0, "the lock is taken at byte 0"

        def held(fd, mode, n):
            raise PermissionError(13, "locked")

        fake.locking = held
        assert portable.try_lock(fd) is False
    finally:
        os.close(fd)


def test_the_windows_lock_excludes_another_process(winhome):
    """The msvcrt branch across two processes (the fake msvcrt of the simulation sits on lockf)."""
    lock = winhome / "x.lock"
    hold = ("import os, sys, time\nfrom awb import portable\nfd = os.open(%r, os.O_RDWR | os.O_CREAT | os.O_BINARY, "
            "0o600)\nportable.lock(fd)\nprint('held', flush=True)\ntime.sleep(30)" % str(lock))
    holder = subprocess.Popen([sys.executable, "-c", "import sys; sys.path[:0] = [%r]; import winsim; "
                               "winsim.install()\nexec(%r)" % (str(ROOT / "tests"), hold)],
                              stdout=subprocess.PIPE, text=True, env=_env(winhome), cwd=winhome)
    try:
        assert holder.stdout.readline().strip() == "held"
        res = _sim(winhome, code="import os\nfrom awb import portable\nfd = os.open(%r, os.O_RDWR | os.O_BINARY)\n"
                   "print(portable.try_lock(fd))" % str(lock))
        assert res.stdout.strip() == "False", res.stderr
    finally:
        holder.kill()
        holder.wait()
    res = _sim(winhome, code="import os\nfrom awb import portable\nfd = os.open(%r, os.O_RDWR | os.O_BINARY)\n"
               "print(portable.try_lock(fd))" % str(lock))
    assert res.stdout.strip() == "True", res.stderr


# --------------------------------------------------------------------------- the flow of the laptop


def test_init_register_use_and_a_clean_run_give_the_bytes_of_linux(winhome, tmp_path):
    for name, text in (("note.md", TEXT), ("app.log", LOG)):
        (winhome / name).write_text(text, encoding="utf-8")
    res = _sim(winhome, "clean", "init")
    assert res.returncode == 0, res.stderr
    assert "vault:" in res.stdout
    _register(winhome)
    res = _sim(winhome, "clean", "use", "tcp-q7m4")
    assert res.returncode == 0, res.stderr
    res = _sim(winhome, "clean", "note.md", "app.log", "--out", str(winhome / "win"))
    assert res.returncode == 0, res.stdout + res.stderr
    assert "note.clean.md: clean" in res.stdout and "app.clean.log: clean" in res.stdout
    assert _findings(winhome) == [], "a Windows-only failure was papered over"
    # the same run on Linux, in the same laptop folder: the same bytes (mail tokens are new per run)
    linux = subprocess.run([sys.executable, "-m", "awb", "clean", "note.md", "app.log", "--out", str(winhome / "lin")],
                           capture_output=True, text=True, cwd=winhome, env=_env(winhome), timeout=300,
                           stdin=subprocess.DEVNULL)
    assert linux.returncode == 0, linux.stderr
    for name in ("note.clean.md", "app.clean.log"):
        win = (winhome / "win" / name).read_bytes()
        lin = (winhome / "lin" / name).read_bytes()
        assert b"\r\n" not in win
        assert re.sub(rb"MAIL-\w{4}", b"MAIL", win) == re.sub(rb"MAIL-\w{4}", b"MAIL", lin), name
    for form in fx.CUSTOMER_FORMS[:1] + fx.PERSON_FORMS[:1]:
        assert form.encode() not in (winhome / "win" / "note.clean.md").read_bytes()
    register = (winhome / "awb-laptop" / "vault" / "register.tsv").read_bytes()
    assert b"\r\n" not in register and fx.CUSTOMER_CODE.encode() in register


def test_office_mail_and_html_files_clean_on_windows(winhome):
    docx = pytest.importorskip("docx")
    d = docx.Document()
    d.add_paragraph(TEXT.splitlines()[0])
    d.save(winhome / "plan.docx")
    (winhome / "page.html").write_text("<html><body><p>%s</p></body></html>" % fx.CUSTOMER_FORMS[0], encoding="utf-8")
    _sim(winhome, "clean", "init")
    _register(winhome)
    res = _sim(winhome, "clean", "plan.docx", "page.html", "--project", "tcp-q7m4", "--out", str(winhome / "out"))
    assert res.returncode == 0, res.stdout + res.stderr
    assert "plan.clean.md: clean" in res.stdout and "page.clean.md: clean" in res.stdout
    assert fx.CUSTOMER_FORMS[0].encode() not in (winhome / "out" / "plan.clean.md").read_bytes()
    assert _findings(winhome) == []


def test_a_pdf_without_poppler_names_the_windows_zip_and_with_awb_poppler_is_read(winhome):
    reportlab = pytest.importorskip("reportlab.pdfgen.canvas")
    c = reportlab.Canvas(str(winhome / "memo.pdf"))
    c.drawString(72, 720, "%s memo about the Load Balancer" % fx.CUSTOMER_FORMS[0])
    c.save()
    _sim(winhome, "clean", "init")
    _register(winhome)
    res = _sim(winhome, "clean", "memo.pdf", "--project", "tcp-q7m4", "--out", str(winhome / "a"))
    assert res.returncode == 1
    assert "poppler-windows" in res.stdout and "AWB_POPPLER" in res.stdout and "Traceback" not in res.stderr
    if not (shutil.which("pdftotext") and shutil.which("pdfinfo")):
        pytest.skip("no poppler on this machine for the second half")
    tools = winhome / "poppler" / "Library" / "bin"
    tools.mkdir(parents=True)
    for name in ("pdftotext", "pdfinfo", "pdftoppm"):
        exe = tools / (name + ".exe")
        exe.write_text("#!/bin/sh\nexec %s \"$@\"\n" % shutil.which(name), encoding="utf-8")
        exe.chmod(0o755)
    res = _sim(winhome, "clean", "memo.pdf", "--project", "tcp-q7m4", "--out", str(winhome / "b"),
               AWB_POPPLER=str(tools))
    assert res.returncode == 0, res.stdout + res.stderr
    assert "memo.clean.md: clean" in res.stdout
    assert fx.CUSTOMER_FORMS[0].encode() not in (winhome / "b" / "memo.clean.md").read_bytes()


def test_poppler_is_looked_for_in_awb_poppler_first_with_the_exe_suffix(tmp_path, monkeypatch):
    monkeypatch.setattr(sys, "platform", "win32")
    (tmp_path / "pdftotext.exe").write_bytes(b"")
    monkeypatch.setenv("AWB_POPPLER", '"%s"' % tmp_path)
    assert portable.poppler("pdftotext") == str(tmp_path / "pdftotext.exe")
    monkeypatch.setattr(portable.shutil, "which", lambda name: None)
    assert portable.poppler("pdfinfo") is None
    assert "poppler-windows" in portable.poppler_hint()


# --------------------------------------------------------------------------- doctor, shell, update


class _Models(http.server.BaseHTTPRequestHandler):
    names = ["tiny-model-q4", "small-model-q4"]

    def do_GET(self):  # noqa: N802 - the name http.server calls
        body = json.dumps({"object": "list", "data": [{"id": n, "object": "model"} for n in self.names]}).encode()
        self.send_response(200 if self.path == "/v1/models" else 404)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, *args):
        pass


@pytest.fixture
def model_server():
    server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), _Models)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        yield "http://127.0.0.1:%d/v1/chat/completions" % server.server_address[1]
    finally:
        server.shutdown()
        server.server_close()


def test_doctor_on_windows_names_python_home_poppler_proxy_and_the_models_of_the_local_server(winhome,
                                                                                               model_server):
    dead = "http://127.0.0.1:9"                                   # the discard port: nothing listens, nothing leaves
    res = _sim(winhome, "clean", "doctor", AWB_CLEAN_LLM_URL=model_server, HTTPS_PROXY=dead, https_proxy=dead,
               AWB_CLEAN_LLM_MODEL="tiny-model-q4")
    out = res.stdout
    assert res.returncode == 1, out + res.stderr                  # the two TLS targets fail through the dead proxy
    assert re.search(r"^python: 3\.\d+", out, re.M)
    assert re.search(r"^install: ", out, re.M)
    assert "laptop home: %s" % (winhome / "awb-laptop") in out and "ACL of your user profile" in out
    assert "poppler: pdftotext MISSING, pdfinfo MISSING, pdftoppm MISSING" in out and "poppler-windows" in out
    assert "HTTPS_PROXY: 127.0.0.1:9" in out
    assert re.search(r"^proxy in use \(environment, else .*\): 127\.0\.0\.1:9$", out, re.M)
    assert "github.com: failed, " + clean.FIX_UNREACHABLE_WINDOWS in out
    assert "/v1/models answers, models: tiny-model-q4; small-model-q4" in out
    assert "is not among them" not in out
    assert "Traceback" not in res.stderr


def test_doctor_model_lines_without_a_server_and_with_another_model_name(model_server, monkeypatch):
    monkeypatch.delenv("AWB_CLEAN_LLM_URL", raising=False)
    monkeypatch.delenv("AWB_CLEAN_LLM_MODEL", raising=False)
    lines = clean.model_lines(url=model_server)
    assert lines[0].endswith("models: tiny-model-q4; small-model-q4")
    assert "AWB_CLEAN_LLM_MODEL" in lines[1]
    gone = clean.model_lines(url="http://127.0.0.1:9/v1/chat/completions", timeout=2)
    assert gone == ["local model: no answer at http://127.0.0.1:9/v1/models; " + clean.MODEL_HINT]
    assert "API Server (port 4891)" in clean.MODEL_HINT
    assert clean.model_lines(url="http://192.0.2.1:4891/v1/chat/completions")[0].endswith("refuses it")


def test_doctor_says_when_the_laptop_home_is_outside_the_profile(tmp_path, monkeypatch):
    monkeypatch.setenv("USERPROFILE", str(tmp_path / "profile"))
    monkeypatch.setenv(laptop.HOME_ENV, str(tmp_path / "elsewhere"))
    assert "NOT under your user profile" in clean.windows_home_line()
    monkeypatch.setenv(laptop.HOME_ENV, str(tmp_path / "profile" / "awb-laptop"))
    assert "keeps the vault folder to your user" in clean.windows_home_line()


def test_shell_on_windows_prints_the_powershell_lines_and_writes_nothing(winhome):
    res = _sim(winhome, "clean", "shell")
    assert res.returncode == 0, res.stderr
    lines = res.stdout.splitlines()
    assert any(x.startswith('[Environment]::SetEnvironmentVariable("Path", ') and x.endswith(', "User")')
               for x in lines)
    assert any(x.startswith('[Environment]::SetEnvironmentVariable("AWB_POPPLER", ') for x in lines)
    assert not (winhome / ".bashrc").exists(), "no bash file on Windows"
    res = _sim(winhome, "clean", "shell", AWB_POPPLER=str(winhome))
    assert "# AWB_POPPLER: set to %s" % winhome in res.stdout
    res = _sim(winhome, "clean", "apt-hook")
    assert res.returncode == 2 and "Windows has no apt" in res.stderr


def test_update_on_windows_installs_the_zip_of_the_public_main_with_pip_and_stamps_it(tmp_path, monkeypatch):
    import types

    monkeypatch.setitem(sys.modules, "msvcrt", types.SimpleNamespace(LK_LOCK=1, LK_NBLCK=2,
                                                                     locking=lambda fd, mode, n: None))
    monkeypatch.setattr(sys, "platform", "win32")
    monkeypatch.setenv(laptop.HOME_ENV, str(tmp_path / "awb-laptop"))
    monkeypatch.setattr(cleanupdate, "user_install", lambda: True)
    rules = tmp_path / "site" / "awb" / "_rules"
    rules.mkdir(parents=True)
    (rules / "common-words.txt").write_text("alpha\n", encoding="utf-8")
    sha = "ab" * 20
    commit = json.dumps({"sha": sha, "commit": {"committer": {"date": "2026-12-11T10:00:00Z"},
                                                "tree": {"sha": "cd" * 20}}}).encode()
    ran = []

    def run(cmd, **kw):
        ran.append(cmd)
        (rules / "common-words.txt").write_text("alpha\nbeta\n", encoding="utf-8")   # what pip put there
        return subprocess.CompletedProcess(cmd, 0, "", "")

    lines = clean.update(rules, run=run, fetch=lambda url: commit)
    assert ran == [[sys.executable, "-m", "pip", "install", "--upgrade", "--force-reinstall", "--no-deps",
                    "--disable-pip-version-check", "--quiet", "--user",
                    "https://github.com/shimoza/tcp-awb/archive/%s.zip" % sha]]
    assert lines[0] == "update: pip install of the zip of the public main %s (%s)" % (
        sha[:7], cleanupdate.ARCHIVE_URL % sha)
    assert lines[1] == "version: updated an unknown version -> %s" % sha[:7]
    assert "common-words.txt: 1 -> 2 entries (1 added, 0 removed)" in lines
    assert (rules / "VERSION").read_bytes() == ("%s 2026-12-11\n" % sha).encode()
    again = clean.update(rules, run=run, fetch=lambda url: commit)
    assert len(ran) == 1 and again[0].endswith("not needed, this install is %s" % sha[:7])

    def fails(cmd, **kw):
        return subprocess.CompletedProcess(cmd, 1, "", "secret text of pip")

    (rules / "VERSION").unlink()
    with pytest.raises(clean.CleanError) as err:
        clean.update(rules, run=fails, fetch=lambda url: commit)
    assert "py -m pip install" in str(err.value) and "secret text" not in str(err.value)


def test_windows_paths_stay_as_they_are_on_windows(monkeypatch):
    assert clean.windows_path("D:\\Work\\x.docx") == "/mnt/d/Work/x.docx"
    monkeypatch.setattr(sys, "platform", "win32")
    assert clean.windows_path('"D:\\Work\\x.docx"') == "D:\\Work\\x.docx"


def test_the_console_takes_any_character_on_a_cp1252_windows_console(winhome):
    code = "from awb import portable\nportable.utf8_console()\nprint(%r)" % (fx.ORG_FORMS[0] + " \u2713 \u4e2d")
    res = subprocess.run([sys.executable, "-c", "import sys; sys.path[:0] = [%r]; import winsim; winsim.install()\n%s"
                          % (str(ROOT / "tests"), code)], capture_output=True, cwd=winhome,
                         env=_env(winhome, PYTHONIOENCODING="cp1252:strict"), timeout=60)
    assert res.returncode == 0, res.stderr
    assert res.stdout.decode("utf-8").strip() == fx.ORG_FORMS[0] + " \u2713 \u4e2d"


# --------------------------------------------------------------------------- packaging


def test_the_rules_folder_is_found_inside_an_installed_package_first(tmp_path, monkeypatch):
    assert rulesdir.rules_dir() == ROOT / "rules"
    packaged = tmp_path / "_rules"
    packaged.mkdir()
    monkeypatch.setattr(rulesdir, "PACKAGED", packaged)
    assert rulesdir.rules_dir() == packaged


def test_the_wheel_carries_the_rule_lists_the_namespace_packages_and_the_awb_command(tmp_path):
    """The pip install of the release zip on Windows builds this wheel: every file of rules/ that awb clean reads,
    the intake folder without __init__.py and the console script awb."""
    try:
        import setuptools  # noqa: F401
    except ImportError:
        pytest.skip("no setuptools to build the wheel offline")
    tree = tmp_path / "tree"
    if (ROOT / ".git").exists():
        files = subprocess.run(["git", "-C", str(ROOT), "ls-files", "-z", "--cached", "--others",
                                "--exclude-standard"], capture_output=True, check=True).stdout.decode().split("\0")
    else:
        # the build runner's suite runs on an exported tree without .git (tools/suite.py does too): every file
        files = [str(f.relative_to(ROOT)) for f in ROOT.rglob("*")
                 if f.is_file() and "__pycache__" not in f.parts and not f.name.endswith(".pyc")]
    for name in files:
        if name and (ROOT / name).is_file() and not name.startswith((".venv", "build/", "tests/")):
            (tree / name).parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(ROOT / name, tree / name)
    res = subprocess.run([sys.executable, "-m", "pip", "wheel", "--no-deps", "--no-build-isolation", "--no-index",
                          "-q", "-w", str(tmp_path / "dist"), str(tree)], capture_output=True, text=True, timeout=600)
    assert res.returncode == 0, res.stderr[-2000:]
    wheel = next((tmp_path / "dist").glob("tcp_awb-*.whl"))
    with zipfile.ZipFile(wheel) as z:
        names = set(z.namelist())
        entry = next(z.read(n).decode() for n in names if n.endswith(".dist-info/entry_points.txt"))
    for name in clean.UPDATE_FILES + ("stop-words.txt", "glue-affixes.txt", "first-names.txt", "tags.txt",
                                      "services.tsv", "report-workbook.txt"):
        assert "awb/_rules/%s" % name in names, name
    shipped = {p.name for p in (ROOT / "rules").iterdir() if p.is_file()}
    assert shipped == {n.split("/")[-1] for n in names if n.startswith("awb/_rules/")}
    assert "awb/intake/wipe/__init__.py" in names and any(n.startswith("awb/intake/") and n.count("/") == 2
                                                           for n in names)
    assert "awb/portable.py" in names and "awb/rulesdir.py" in names
    assert re.search(r"(?m)^awb = awb\.cli:main$", entry)
