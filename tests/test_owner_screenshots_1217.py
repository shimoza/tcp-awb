"""The owner's screenshots in as held pictures and out in a put (ask 2026-12-17-tcp-bqxi-4, the owner's word of
2026-12-17: putting his own console screenshots into a deliverable "is far too awkward and needs a proper path").

In: a PNG, JPEG or WEBP file of its own in the import is a picture of the intake like a picture member of a package:
held on the vault side, counted under "pictures held" (never a failed or unreadable text), listed by `awb images
list` with its file id and released by one `awb images release CUST FILEID... --all` into input/FILEID-img/. Out: a
put of a page whose every image is such a released picture of the project (by its hash against the release record)
passes without --internal-image; any other image, a picture never released and one changed after its release keep
the rule of today, at the session side and at the key service.

Every picture is generated here (a few bytes, no text); every name is an invented fixture name (tests/fixtures.py).
"""
from __future__ import annotations

import base64
import hashlib
import json
import re
import stat
from pathlib import Path

import pytest

from awb import bucket, images, importcmd, intake
from awb.tcp import keys_exchange, putpictures, xchg
from tests import fixtures as fx
from tests.test_images import png
from tests.test_images_package_members import JPEG, _zip
from tests.test_xchg import cust_project  # noqa: F401  (fixture)

CUST = fx.CUSTOMER_CODE
EXIF = b"EXIF" + (4).to_bytes(4, "little") + b"inv1"


def webp(extra: bytes = b"") -> bytes:
    """A tiny WEBP: a VP8L chunk of five bytes (padded) and, with `extra`, more chunks after it."""
    body = b"WEBP" + b"VP8L" + (5).to_bytes(4, "little") + b"\x2f\x00\x00\x00\x00\x00" + extra
    return b"RIFF" + len(body).to_bytes(4, "little") + body


@pytest.fixture(autouse=True)
def owner_terminal(monkeypatch):
    """The owner's own terminal and no bucket: the files come from the vault inbox."""
    monkeypatch.delenv("CLAUDECODE", raising=False)
    monkeypatch.delenv("CLAUDE_CODE_ENTRYPOINT", raising=False)
    monkeypatch.setattr(bucket, "client", lambda: (_ for _ in ()).throw(bucket.BucketError("no bucket key here")))


def _import_shots(home, project, capsys) -> tuple[list[str], str]:
    (home.inbox / "console-1.png").write_bytes(png((200, 10, 10)))
    (home.inbox / "console-2.jpeg").write_bytes(JPEG)
    (home.inbox / "console-3.webp").write_bytes(webp(EXIF))
    assert importcmd.run(home, project.code, []) == 0
    out, err = capsys.readouterr()
    m = re.search(r"pictures of their own: 3 \((F-[A-Z2-7]{4}), (F-[A-Z2-7]{4}), (F-[A-Z2-7]{4})\)", out)
    assert m, out
    return list(m.groups()), out + err


# --------------------------------------------------------------------------- in


def test_a_picture_file_of_its_own_is_held_counted_listed_and_released_by_one_command(home, cust_project, capsys):
    fids, out = _import_shots(home, cust_project, capsys)
    fx.assert_no_fixture_name(out, "the output of awb import")
    assert "console-" not in out
    assert "pictures held: 3" in out and "copies written: 0" in out
    assert "files failed" not in out and "unreadable" not in out
    assert "nothing reads text out of a picture" in out
    assert "awb images release %s %s --all" % (CUST, " ".join(fids)) in out
    public = (home.outbox / CUST / "intake-report.md").read_text(encoding="utf-8")
    assert "Pictures of their own, held on the vault side" in public
    assert "awb images release %s %s --all" % (CUST, " ".join(fids)) in public
    rows = {r["file"]: r for r in images.held(home, CUST)}
    assert sorted(rows) == sorted(fids) and all(rows[f]["held"] == 1 and rows[f]["kind"] == "image" for f in fids)
    exts = [images.load_manifest(images.folder(home, CUST, f))["images"][0]["ext"] for f in fids]
    assert exts == ["png", "jpg", "webp"]

    assert images.main(["list", CUST]) == 0
    listed = capsys.readouterr().out
    assert all(f in listed for f in fids)
    assert images.main(["release", CUST] + fids + ["--all"]) == 0
    said = capsys.readouterr().out
    for f in fids:
        assert "1 picture(s) of %s released to input/%s-img/ of the project %s" % (f, f, cust_project.code) in said
    assert said.count("your look was their name check, nothing reads text out of a picture") == 3

    inp = Path(cust_project.path) / "input"
    for f, ext in zip(fids, exts):
        folder = inp / ("%s-img" % f)
        assert sorted(x.name for x in folder.iterdir()) == ["img-001.%s" % ext], "the folder holds the pictures alone"
        record = inp / (images.RELEASE_RECORD % f)
        assert not record.is_symlink() and stat.S_IMODE(record.stat().st_mode) == 0o640
        data = json.loads(record.read_text(encoding="utf-8"))
        sha = hashlib.sha256((folder / ("img-001.%s" % ext)).read_bytes()).hexdigest()
        assert data["file"] == f and data["pictures"] == [{"path": "img-001.%s" % ext, "sha256": sha,
                                                           "released": data["pictures"][0]["released"]}]
        row = images.load_manifest(images.folder(home, CUST, f))["images"][0]
        assert (row["state"], row["released_sha256"], row["project"]) == ("released", sha, cust_project.code)
    released_webp = (inp / ("%s-img" % fids[2]) / "img-001.webp").read_bytes()
    assert b"EXIF" not in released_webp and released_webp[:4] == b"RIFF"
    assert int.from_bytes(released_webp[4:8], "little") == len(released_webp) - 8


def test_more_file_ids_need_all_and_a_number_stays_for_one_file(home, cust_project, capsys):
    fids, _ = _import_shots(home, cust_project, capsys)
    assert images.main(["release", CUST, fids[0], fids[1], "1"]) == 2
    assert "more than one file id takes --all" in capsys.readouterr().err
    assert images.main(["release", CUST, fids[0], "x/y", "--all"]) == 2
    assert images.main(["release", CUST, fids[0], "1"]) == 0
    assert (Path(cust_project.path) / "input" / ("%s-img" % fids[0]) / "img-001.png").is_file()


def test_a_picture_member_of_a_package_behaves_as_before(home, register_path, tmp_path):
    res = intake.run([_zip(home.inbox / "package.zip")], CUST, home)
    assert res.pictures == 2 and res.members["pictures"] == 2 and res.picture_files == [] and res.failed == []
    report = res.public_report.read_text(encoding="utf-8")
    assert "2 picture member(s) of the package held on the vault side" in report
    assert "Pictures of their own" not in report


def test_the_intake_keeps_the_state_of_a_picture_and_a_gif_keeps_the_rule_of_today(home, register_path):
    (home.inbox / "shot.png").write_bytes(png((1, 2, 3)))
    (home.inbox / "anim.gif").write_bytes(b"GIF89a" + bytes(range(40)))
    res = intake.run(sorted(home.inbox.iterdir()), CUST, home)
    by_state = sorted(res.states.values())
    assert by_state == ["unreadable", "unreadable"], "the public report and the review of the original stay"
    (shot,) = res.picture_files
    assert res.failed and shot not in res.failed, "a gif is no screenshot of the ask: it keeps the rule of today"


def test_a_png_of_zero_size_without_pixels_is_no_screenshot_and_stays_unreadable(home, register_path):
    """The take of a broken PNG keeps its line `held (unreadable)` (tests/test_xchg.py, P2 of F3): only a file that
    carries a picture is a picture of its own."""
    broken = b"\x89PNG\r\n\x1a\n" + b"\x00\x00\x00\x0dIHDR" + b"\x00" * 17
    assert not images.shows_pixels(broken) and not images.shows_pixels(b"\xff\xd8\xff\xe0" + b"\x00" * 20)
    assert all(images.shows_pixels(x) for x in (png((1, 1, 1)), JPEG, webp()))
    (home.inbox / "scan.png").write_bytes(broken)
    res = intake.run([home.inbox / "scan.png"], CUST, home)
    assert res.picture_files == [] and len(res.failed) == 1


def test_a_take_of_the_key_service_holds_a_picture_as_a_picture_never_as_unreadable():
    class Ctx:
        def __init__(self):
            self.mails = []

        def notify(self, subject, message):
            self.mails.append((subject, message))

    class Res:
        outputs, held, picture_files = [], [], ["F-ABCD"]

    ctx = Ctx()
    a = keys_exchange._taken(ctx, "tcp-q7m4", CUST, Res())
    assert a["state"] == "held" and a["class"] is None and "awb images release" in a["why"]
    assert "unreadable" not in a["why"] and "picture" in ctx.mails[0][0]
    assert CUST in ctx.mails[0][1] and "awb images release %s FILEID --all" % CUST in ctx.mails[0][1]
    Res.picture_files = []
    assert keys_exchange._taken(ctx, "tcp-q7m4", CUST, Res())["class"] == "unreadable"


# --------------------------------------------------------------------------- out


def _released(home, project, color=(30, 60, 90)) -> tuple[str, bytes]:
    """One picture held as file F-QR7M and released into the project: (its path below the project, its bytes)."""
    src = home.inbox / "shot.png"
    src.write_bytes(png(color))
    assert images.hold(home, CUST, "F-QR7M", src, "image") == 1
    (out,) = images.release(home, CUST, "F-QR7M", None, today="2026-12-17")
    return out.relative_to(Path(project.path)).as_posix(), out.read_bytes()


def _fake_service(monkeypatch, project) -> list:
    calls = []

    def call(req, upload=None, **kwargs):
        calls.append((req, upload.read_bytes()))
        return {"ok": True, "key": "2026-12/%s/guide.html" % project.code, "size": 5}
    monkeypatch.setattr(xchg, "_call", call)
    return calls


def _page(project, body: str, name: str = "guide.html") -> Path:
    page = Path(project.path) / "drafts" / name
    page.parent.mkdir(exist_ok=True)
    page.write_text(body, encoding="utf-8")
    return page


def test_a_page_of_released_pictures_is_put_without_internal_image(home, cust_project, monkeypatch):
    rel, data = _released(home, cust_project)
    calls = _fake_service(monkeypatch, cust_project)
    page = _page(cust_project, '<html><p>The console.</p><img src="../%s" alt="the console"></html>' % rel)
    out = xchg.put(page)
    assert "put: 1 picture(s) of the page came from a release of the owner: %s" % rel in out
    assert calls[0][0]["pictures"] == {"dir": "drafts"} and "mirror_image" not in calls[0][0]
    embedded = "data:image/png;base64,%s" % base64.b64encode(data).decode("ascii")
    md = _page(cust_project, "# Guide\n\n![console](../%s)\n\n<img src='%s'>\n" % (rel, embedded), "guide.md")
    out = xchg.put(md)
    assert "2 picture(s) of the page came from a release" in out and "(embedded)" in out


def test_a_picture_never_released_or_beside_a_released_one_still_needs_internal_image(home, cust_project,
                                                                                      monkeypatch):
    rel, _ = _released(home, cust_project)
    calls = _fake_service(monkeypatch, cust_project)
    stray = Path(cust_project.path) / "input" / "F-ZZ2Z-img" / "img-001.png"
    stray.parent.mkdir(parents=True)
    stray.write_bytes(png((5, 5, 5)))
    other = Path(cust_project.path) / "drafts" / "shot.png"
    other.parent.mkdir(exist_ok=True)
    other.write_bytes(png((6, 6, 6)))
    for body in ('<img src="../input/F-ZZ2Z-img/img-001.png">', '<img src="shot.png">',
                 '<img src="../%s"><img src="shot.png">' % rel, "![a](../%s) ![b][ref]\n\n[ref]: shot.png" % rel,
                 '<img src="https://example.org/x.png">',
                 '<img src="data:image/png;base64,%s">' % base64.b64encode(png((7, 7, 7))).decode("ascii")):
        with pytest.raises(xchg.XchgError, match="--internal-image"):
            xchg.put(_page(cust_project, body))
    assert calls == []


def test_a_released_picture_changed_after_the_release_needs_internal_image(home, cust_project, monkeypatch):
    rel, _ = _released(home, cust_project)
    calls = _fake_service(monkeypatch, cust_project)
    (Path(cust_project.path) / rel).write_bytes(png((99, 99, 99)))
    with pytest.raises(xchg.XchgError, match="changed since its release"):
        xchg.put(_page(cust_project, '<img src="../%s">' % rel))
    assert calls == []


class _Ctx:
    """What put_problems of the key service needs: the paths and the active project."""

    def __init__(self, home, project):
        self.paths_fn = lambda: home
        self.project = project

    def active_project(self, code):
        return self.project if code == self.project.code else None


def _service(home, project, tmp_path, body: str, pictures=True) -> list[str]:
    upload = tmp_path / "upload.bin"
    upload.write_text(body, encoding="utf-8")
    req = {"project": project.code, "name": "guide.html"}
    if pictures:
        req["pictures"] = {"dir": "drafts"}
    return keys_exchange.put_problems(_Ctx(home, project), req, upload, "guide.html")


def test_the_key_service_checks_the_pictures_against_its_own_record_and_else_keeps_the_rule(home, cust_project,
                                                                                           tmp_path):
    rel, data = _released(home, cust_project)
    page = '<img src="../%s">' % rel
    assert _service(home, cust_project, tmp_path, page) == []
    embedded = '<img src="data:image/png;base64,%s">' % base64.b64encode(data).decode("ascii")
    assert _service(home, cust_project, tmp_path, embedded) == []
    # without the session's word, for another project, a folder above the project: the rule of today
    for problems in (_service(home, cust_project, tmp_path, page, pictures=False),
                     keys_exchange.put_problems(_Ctx(home, cust_project), {"project": "tcp-zz9y", "name": "guide.html",
                                                "pictures": {"dir": "drafts"}}, tmp_path / "upload.bin", "g.html")):
        assert problems and "never crosses" in problems[0]
    upload = tmp_path / "upload.bin"
    assert keys_exchange.put_problems(_Ctx(home, cust_project), {"project": cust_project.code, "name": "guide.html",
                                      "pictures": {"dir": "../.."}}, upload, "guide.html")
    # a picture changed after the release and a session record forged to match it: the vault side says no
    changed = png((98, 98, 98))
    (Path(cust_project.path) / rel).write_bytes(changed)
    record = Path(cust_project.path) / "input" / (images.RELEASE_RECORD % "F-QR7M")
    forged = json.loads(record.read_text(encoding="utf-8"))
    forged["pictures"][0]["sha256"] = hashlib.sha256(changed).hexdigest()
    record.write_text(json.dumps(forged), encoding="utf-8")
    assert putpictures.session_check(Path(cust_project.path), _page(cust_project, page), "drafts").ok
    assert _service(home, cust_project, tmp_path, page)


def test_the_key_service_keeps_the_rule_when_its_check_cannot_run(home, cust_project, tmp_path, monkeypatch):
    rel, _ = _released(home, cust_project)
    monkeypatch.setattr(images, "released_on_vault_side", lambda p, code: (_ for _ in ()).throw(OSError("x")))
    problems = _service(home, cust_project, tmp_path, '<img src="../%s">' % rel)
    assert problems and "never crosses" in problems[0]


def test_a_link_through_a_symbolic_link_is_no_released_picture(home, cust_project, tmp_path):
    rel, _ = _released(home, cust_project)
    root = Path(cust_project.path)
    (root / "drafts").mkdir(exist_ok=True)
    (root / "drafts" / "input").symlink_to(root / "input")
    v = putpictures.session_check(root, _page(cust_project, '<img src="input/F-QR7M-img/img-001.png">'), "drafts")
    assert not v.ok and "no picture of input/FILEID-img/" in v.others[0]
    folder = root / "input" / "F-QR7M-img"
    folder.rename(tmp_path / "elsewhere")
    folder.symlink_to(tmp_path / "elsewhere")
    page = _page(cust_project, '<img src="../%s">' % rel)
    v = putpictures.session_check(root, page, "drafts")
    assert not v.ok and "cannot be read" in v.others[0]
    assert _service(home, cust_project, tmp_path, page.read_text(encoding="utf-8"))
