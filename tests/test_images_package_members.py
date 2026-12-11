"""The PNG and JPEG members of a package (dev ask 2026-12-11-tcp-bqxi-1): a zip of a landing zone listed eight
pictures of module READMEs and copied none. A picture member now follows the rule of every picture of the intake:
held on the vault side, also on the trusted path, released by `awb images release` after a look and placed at its
path in the tree (wiped like the paths of the member copies) below input/<file id>-img/ of the project. The import
counts them.

Every picture is generated here; every name is an invented fixture name (tests/fixtures.py).
"""
from __future__ import annotations

import io
import tarfile
import zipfile
from pathlib import Path

import pytest

from awb import images, intake, projects
from tests import fixtures as fx
from tests.test_images import png

CODE = "tcp-q7m4"
PERSON = fx.PERSON_FORMS[1]
JPEG = b"\xff\xd8\xff\xe0\x00\x10JFIF\x00\x01\x01\x00\x00\x01\x00\x01\x00\x00\xff\xda\x00\x02invented\xff\xd9"


def _members() -> dict[str, bytes]:
    return {
        "repo/main.tf": b'resource "null_resource" "x" {}\n',
        "repo/README.md": b"# Landing zone\n\n![plan](docs/plan.png)\n",
        "repo/docs/plan.png": png((200, 0, 0)),
        "repo/modules/%s/images/topology.jpg" % PERSON: JPEG,
        "repo/.git/objects/x.png": png((0, 0, 200)),
        "repo/docs/icon.gif": b"GIF89a-invented",
    }


def _zip(path: Path) -> Path:
    with zipfile.ZipFile(path, "w") as z:
        for name, data in _members().items():
            z.writestr(name, data)
    return path


def _tgz(path: Path) -> Path:
    with tarfile.open(path, "w:gz") as t:
        for name, data in _members().items():
            info = tarfile.TarInfo(name)
            info.size = len(data)
            t.addfile(info, io.BytesIO(data))
    return path


@pytest.mark.parametrize("make,kind", [(_zip, "zip"), (_tgz, "tar")])
def test_package_pictures_reads_png_and_jpeg_members_outside_tool_folders(tmp_path, make, kind):
    found, more = images.package_pictures(make(tmp_path / ("p." + kind)), kind)
    assert more == 0
    assert [(n, e) for n, e, _ in found] == [("repo/docs/plan.png", "png"),
                                            ("repo/modules/%s/images/topology.jpg" % PERSON, "jpg")]
    assert images.package_pictures(tmp_path / "missing.zip", "zip") == ([], 0)


def test_hold_keeps_the_wiped_tree_path_alone_and_drops_an_unsafe_or_double_one(home, tmp_path):
    src = _zip(tmp_path / "p.zip")
    paths = {"repo/docs/plan.png": "repo/docs/plan.png",
             "repo/modules/%s/images/topology.jpg" % PERSON: "../outside.jpg"}
    assert images.hold(home, fx.CUSTOMER_CODE, "F-AB12", src, "zip", tree=paths.get) == 2
    where = images.folder(home, fx.CUSTOMER_CODE, "F-AB12")
    rows = images.load_manifest(where)["images"]
    assert [r.get("path") for r in rows] == ["repo/docs/plan.png", None]
    assert PERSON not in (where / images.MANIFEST).read_text(encoding="utf-8")
    assert images._tree_paths(["a", "b", "c"], {"a": "x/y.png", "b": "x/y.png", "c": "img-001.png"}.get) \
        == ["x/y.png", None, None]
    assert images._tree_paths(["a", "b"], {"a": "x.png", "b": "x.png/y.png"}.get) == [None, "x.png/y.png"]


@pytest.mark.parametrize("trusted", [False, True])
def test_the_intake_holds_the_picture_members_with_wiped_paths_and_counts_them(home, register_path, tmp_path,
                                                                               trusted):
    src = _zip(home.inbox / "package.zip")
    res = intake.run([src], fx.CUSTOMER_CODE, home, trusted=trusted)
    assert not res.blocked and res.pictures == 2 and res.members["pictures"] == 2
    (fid,) = res.trees
    tree = home.outbox / fx.CUSTOMER_CODE / fid
    assert (tree / "repo" / "main.tf").is_file()
    assert not [f for f in tree.rglob("*") if f.suffix in (".png", ".jpg")], "no picture before a look"
    where = images.folder(home, fx.CUSTOMER_CODE, fid)
    manifest = (where / images.MANIFEST).read_text(encoding="utf-8")
    assert PERSON not in manifest
    rows = images.load_manifest(where)["images"]
    assert rows[0]["path"] == "repo/docs/plan.png"
    assert rows[1]["path"].startswith("repo/modules/") and rows[1]["path"].endswith("/images/topology.jpg")
    report = res.public_report.read_text(encoding="utf-8")
    assert "2 picture member(s) of the package held on the vault side" in report

    folder = home.projects_root / CODE
    folder.mkdir(parents=True)
    projects._save(home, [projects.Project(CODE, "project", fx.CUSTOMER_CODE, "tcp", str(folder),
                                           projects.memory_key(folder), "active", "2026-12-11")])
    out = images.release(home, fx.CUSTOMER_CODE, fid, None, today="2026-12-11")
    base = folder / "input" / ("%s-img" % fid)
    assert out == [base / rows[0]["path"], base / rows[1]["path"]]
    assert (base / "repo" / "docs" / "plan.png").read_bytes() == png((200, 0, 0))
    assert all(PERSON not in str(f) for f in out)
    assert images._project_of(out[1], fid) == CODE


def test_a_tampered_path_lands_as_a_plain_numbered_picture_and_the_outbox_stays_flat(home, tmp_path):
    src = _zip(tmp_path / "p.zip")
    images.hold(home, fx.CUSTOMER_CODE, "F-CD34", src, "zip", tree=lambda m: m)
    where = images.folder(home, fx.CUSTOMER_CODE, "F-CD34")
    m = images.load_manifest(where)
    m["images"][0]["path"] = "../../escape.png"
    images._save_manifest(where, m)
    out = images.release(home, fx.CUSTOMER_CODE, "F-CD34", None, today="2026-12-11")
    assert [f.name for f in out] == ["F-CD34-img-001.png", "F-CD34-img-002.jpg"]
    assert all(f.parent == home.outbox / fx.CUSTOMER_CODE / images.IMAGES for f in out)
    project = tmp_path / CODE
    project.mkdir()
    written = images._land_in_project(project, "F-CD34", [(1, "img-001.png", b"x"), (2, "a/b/c.png", b"y")])
    assert written[1] == project / "input" / "F-CD34-img" / "a" / "b" / "c.png" and written[1].read_bytes() == b"y"
    with pytest.raises(images.ImageError, match="no safe path"):
        images._land_in_project(project, "F-CD34", [(3, "a/../c.png", b"z")])

