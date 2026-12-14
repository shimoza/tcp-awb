"""The smoke run of `awb clean` on a real system (macOS, Windows, Ubuntu): .github/workflows/clean.yml installs awb with
pip as the owner does and runs this script with that Python. Linux can only simulate the other systems
(tests/winsim.py); here the installed command cleans invented files of every kind a transcript comes in, with the
rules alone and with a model server on loopback. Invented names only (tests/fixtures.py).

    python tools/clean_smoke.py [--no-pdf]

It prints one line per check and exits 1 when one failed.
"""
from __future__ import annotations

import http.server
import importlib.util
import json
import os
import subprocess
import sys
import tempfile
import threading
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
CODE = "tcp-q7m4"
MODEL_FINDS = "grmblwitz"                                   # a name in lower case that only the model points at

_spec = importlib.util.spec_from_file_location("awb_fixtures", ROOT / "tests" / "fixtures.py")
fx = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(fx)

PERSON, SURNAME = fx.PERSON_FORMS
CUSTOMER = fx.CUSTOMER_FORMS[0]
MAIL = "t.%s@%s" % (SURNAME.lower(), fx.CUSTOMER_DOMAIN)
SECRET = "Geheim" + "-4711-xy"                              # in two parts, so that the gate reads no secret here
LINES = ["%s: Hallo zusammen, hier ist %s von %s." % (PERSON, PERSON, CUSTOMER),
         "Bitte alles an %s schicken, Telefon +49 30 1234567." % MAIL,
         "Die ECS in eu-de laufen, das %s: %s." % ("Passwort", SECRET)]
GONE = (PERSON, SURNAME, CUSTOMER, MAIL, "1234567", SECRET)


def _docx(path: Path) -> None:
    w = "http://schemas.openxmlformats.org/wordprocessingml/2006/main"
    body = "".join("<w:p><w:r><w:t>%s</w:t></w:r></w:p>" % line.replace("&", "&amp;") for line in LINES)
    with zipfile.ZipFile(path, "w") as z:
        z.writestr("[Content_Types].xml", '<?xml version="1.0" encoding="UTF-8"?><Types xmlns="http://schemas.openxml'
                   'formats.org/package/2006/content-types"><Default Extension="rels" ContentType="application/vnd.'
                   'openxmlformats-package.relationships+xml"/><Override PartName="/word/document.xml" ContentType='
                   '"application/vnd.openxmlformats-officedocument.wordprocessingml.document.main+xml"/></Types>')
        z.writestr("_rels/.rels", '<?xml version="1.0" encoding="UTF-8"?><Relationships xmlns="http://schemas.'
                   'openxmlformats.org/package/2006/relationships"><Relationship Id="rId1" Type="http://schemas.'
                   'openxmlformats.org/officeDocument/2006/relationships/officeDocument" Target="word/document.xml"/>'
                   '</Relationships>')
        z.writestr("word/document.xml", '<?xml version="1.0" encoding="UTF-8"?><w:document xmlns:w="%s"><w:body>%s'
                   '</w:body></w:document>' % (w, body))


def _pdf(path: Path) -> None:
    text = " ".join("(%s) Tj 0 -16 Td" % line.replace("(", "").replace(")", "") for line in LINES)
    stream = ("BT /F1 10 Tf 40 760 Td %s ET" % text).encode("cp1252")
    objects = [b"<< /Type /Catalog /Pages 2 0 R >>", b"<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
               b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 595 842] /Contents 4 0 R /Resources << /Font << /F1 5 0 R "
               b">> >> >>", b"<< /Length %d >>\nstream\n%s\nendstream" % (len(stream), stream),
               b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica /Encoding /WinAnsiEncoding >>"]
    out, offsets = b"%PDF-1.4\n", []
    for n, obj in enumerate(objects, start=1):
        offsets.append(len(out))
        out += b"%d 0 obj\n%s\nendobj\n" % (n, obj)
    xref = len(out)
    out += b"xref\n0 6\n0000000000 65535 f \n" + b"".join(b"%010d 00000 n \n" % o for o in offsets)
    path.write_bytes(out + b"trailer\n<< /Size 6 /Root 1 0 R >>\nstartxref\n%d\n%%%%EOF\n" % xref)


class _Model(http.server.BaseHTTPRequestHandler):
    def _answer(self, data) -> None:
        body = json.dumps(data).encode()
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):  # noqa: N802 - the name http.server calls
        self._answer({"data": [{"id": "tiny-model"}]})

    def do_POST(self):  # noqa: N802
        asked = self.rfile.read(int(self.headers["Content-Length"])).decode("utf-8")
        spans = [{"text": MODEL_FINDS, "kind": "person"}] if MODEL_FINDS in asked else []
        self._answer({"choices": [{"message": {"role": "assistant", "content": json.dumps(spans)}}]})

    def log_message(self, *args):
        pass


def main(argv: list[str]) -> int:
    failed = 0

    def check(what: str, ok: bool, detail: str = "") -> None:
        nonlocal failed
        failed += not ok
        print("%s  %s%s" % ("ok  " if ok else "FAIL", what, "" if ok or not detail else "\n" + detail), flush=True)

    base = Path(tempfile.mkdtemp(prefix="awb clean "))       # a space in the path, as in many Windows profiles
    env = {k: v for k, v in os.environ.items() if not k.startswith("AWB_") or k == "AWB_POPPLER"}
    env.update(AWB_LAPTOP_HOME=str(base / "awb-laptop"), AWB_WORK_HOME=str(base / "work"))

    def awb(*args: str) -> tuple[int, str]:
        res = subprocess.run([sys.executable, "-m", "awb", "clean", *args], cwd=base, env=env, capture_output=True,
                             timeout=600, stdin=subprocess.DEVNULL)
        return res.returncode, (res.stdout + res.stderr).decode("utf-8", "replace")

    code, text = awb("init")
    check("init", code == 0, text)
    add = ("import sys\nfrom awb import laptop, register\nfor form in sys.argv[1:]:\n"
           "    register.add(laptop.register_path(), 'CUST-Q7M4', 'CUST', form)\n")
    res = subprocess.run([sys.executable, "-c", add, *fx.CUSTOMER_FORMS[:2]], cwd=base, env=env, capture_output=True)
    check("the register takes the forms of an invented customer", res.returncode == 0,
          res.stderr.decode("utf-8", "replace"))

    room = base / "transcripts"
    room.mkdir()
    body = "\n".join(LINES) + "\n"
    (room / "unix.txt").write_bytes(body.encode("utf-8"))
    (room / "windows.txt").write_bytes(body.replace("\n", "\r\n").encode("utf-8-sig"))
    (room / "teams.vtt").write_text("WEBVTT\n\n" + "\n\n".join(
        "00:00:0%d.000 --> 00:00:0%d.000\n<v %s>%s</v>" % (n, n + 1, PERSON, line) for n, line in enumerate(LINES)),
        encoding="utf-8")
    (room / "film.srt").write_text("\n\n".join(
        "%d\n00:00:0%d,000 --> 00:00:0%d,000\n%s" % (n + 1, n, n + 1, line) for n, line in enumerate(LINES)),
        encoding="utf-8")
    (room / "whisper.json").write_text(json.dumps({"segments": [{"text": x} for x in LINES]}, ensure_ascii=False),
                                       encoding="utf-8")
    (room / "notes.md").write_text("# Notes\n\n" + body, encoding="utf-8")
    _docx(room / "word.docx")
    if "--no-pdf" not in argv:
        _pdf(room / "print.pdf")
    files = sorted(room.iterdir())
    code, text = awb("--project", CODE, "--out", str(base / "out"), str(room))
    check("a folder of %d files is cleaned" % len(files), code == 0, text)
    for f in files:
        got = base / "out" / (f.stem + ".clean.md")
        clean = got.read_text(encoding="utf-8") if got.is_file() else ""
        left = [k for k, value in enumerate(GONE) if value in clean]
        check("%s: no name, mail, phone or password left" % f.name, bool(clean) and not left,
              "left: numbers %s of GONE" % left if clean else text)
        check("%s: the technical words are kept" % f.name, "ECS" in clean and "eu-de" in clean, clean)

    server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), _Model)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    env["AWB_CLEAN_LLM_URL"] = "http://127.0.0.1:%d/v1/chat/completions" % server.server_address[1]
    (base / "spoken.txt").write_text("und dann hat %s gesagt, die ecs ist fertig\n" % MODEL_FINDS, encoding="utf-8")
    code, text = awb("--project", CODE, "--out", str(base / "llm"), "--llm", "--", "spoken.txt")
    got = base / "llm" / "spoken.clean.md"
    check("the local model adds a name", code == 0 and got.is_file()
          and MODEL_FINDS not in got.read_text(encoding="utf-8"), text)

    code, text = awb("doctor")
    print(text)
    check("the doctor runs", code == 0)
    if sys.platform in ("win32", "darwin"):
        check("the doctor names the local model", "tiny-model" in text)
        check("the doctor finds poppler", "MISSING" not in text or "--no-pdf" in argv)
    server.shutdown()
    print("failed: %d" % failed)
    return 1 if failed else 0


if __name__ == "__main__":
    for stream in (sys.stdout, sys.stderr):
        stream.reconfigure(encoding="utf-8", errors="replace")
    raise SystemExit(main(sys.argv[1:]))
