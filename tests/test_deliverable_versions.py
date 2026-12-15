"""The names and versions of a project's deliverables (the owner's word of 2026-12-15, tcp-bqxi): awb/deliverables.py,
`awb deliverable list|set|bump`, the put of a deliverable through `awb xchg put` and the rule line of the projects.

Two defects of the put are pinned here: a version `1.3` in the name became `1-3` and a second put of the same name
added the German stamp instead of replacing the file. The stand-in key service and the bucket in memory are the ones
of tests/test_bk1_put_keys.py; no call leaves the process. No name of a person or a customer is used.
"""
from __future__ import annotations

import io
import re
import zipfile
from pathlib import Path

import pytest

from awb import bucket_layout, deliverables, projects, rulesync
from awb.tcp import keys_exchange
from tests.test_bk1_put_keys import clock, folder, lab, puts, src, svc  # noqa: F401 (fixtures)
from tests.test_xchg import cust_project, lab_project, run  # noqa: F401 (fixtures)

PDF_ONE = "%PDF-1.4 the landing zone guide, first text\n"
PDF_TWO = "%PDF-1.4 the landing zone guide, second text\n"


def write(project, name: str, text: str) -> Path:
    f = Path(project.path) / "deliverables" / name
    f.parent.mkdir(exist_ok=True)
    f.write_text(text, encoding="utf-8")
    return f


# --------------------------------------------------------------------------- the register


def test_set_bump_and_list_keep_the_register_in_deliverables_md(tmp_path):
    assert deliverables.set_version(tmp_path, "lz-guide-de", "1.3").startswith("lz-guide-de is at 1.3")
    assert deliverables.load(tmp_path)["lz-guide-de"]["version"] == "1.3"
    assert "raised from 1.3 to 1.4" in deliverables.bump(tmp_path, "lz-guide-de")
    assert "raised from 1.4 to 2.0" in deliverables.bump(tmp_path, "lz-guide-de", major=True)
    assert deliverables.bumped("1.9") == "1.10"
    deliverables.set_version(tmp_path, "entra-id-sign-in-guide-en", "1.3")
    lines = deliverables.list_lines(tmp_path)
    assert [l.split()[:3] for l in lines] == [["entra-id-sign-in-guide-en", "1.3", "entra-id-sign-in-guide-en-1.3.EXT"],
                                              ["lz-guide-de", "2.0", "lz-guide-de-2.0.EXT"]]
    assert (tmp_path / "DELIVERABLES.md").read_text(encoding="utf-8").startswith("# Deliverables\n")


@pytest.mark.parametrize("name, version", [("LZ Guide", "1.3"), ("lz-guide-1.3", "1.3"), ("lz-guide", "1"),
                                           ("lz-guide", "v1.3"), ("lz-guide", "01.3"), ("lz-guide", "1.3.1")],
                         ids=["capitals", "version-in-name", "no-minor", "v-prefix", "leading-zero", "three-parts"])
def test_a_name_or_version_outside_the_scheme_is_refused(tmp_path, name, version):
    with pytest.raises(deliverables.DeliverableError):
        deliverables.set_version(tmp_path, name, version)
    assert not (tmp_path / "DELIVERABLES.md").exists()


def test_bump_of_an_unknown_deliverable_says_to_set_it_first(tmp_path):
    with pytest.raises(deliverables.DeliverableError, match="awb deliverable set lz-guide VERSION"):
        deliverables.bump(tmp_path, "lz-guide")


def test_an_office_file_made_again_from_the_same_text_has_the_same_content_hash(tmp_path):
    def docx(path: Path, created: str, body: str) -> Path:
        with zipfile.ZipFile(path, "w") as z:
            z.writestr("docProps/core.xml", "<created>%s</created>" % created)
            z.writestr("word/document.xml", body)
        return path

    one = docx(tmp_path / "a.docx", "2026-12-15T10:00:00Z", "<p>text</p>")
    two = docx(tmp_path / "b.docx", "2026-12-15T11:30:00Z", "<p>text</p>")
    three = docx(tmp_path / "c.docx", "2026-12-15T11:30:00Z", "<p>other text</p>")
    assert deliverables.content_hash(one) == deliverables.content_hash(two) != deliverables.content_hash(three)


def test_the_command_runs_in_a_project_and_refuses_outside(lab_project, capsys, tmp_path, monkeypatch):
    code, out, err = run(["deliverable", "set", "lz-guide-de", "1.3"], capsys)
    assert code == 0 and "lz-guide-de-1.3.EXT" in out
    code, out, _ = run(["deliverable", "bump", "lz-guide-de", "--minor"], capsys)
    assert code == 0 and "to 1.4" in out
    code, out, _ = run(["deliverable", "list"], capsys)
    assert code == 0 and out.startswith("lz-guide-de 1.4")
    assert (Path(lab_project.path) / "DELIVERABLES.md").is_file()
    code, _, err = run(["deliverable", "set", "lz-guide-de", "one"], capsys)
    assert code == 1 and "MAJOR.MINOR" in err
    monkeypatch.chdir(tmp_path)
    code, _, err = run(["deliverable", "list"], capsys)
    assert code == 1 and "no SCOPE.md" in err


# --------------------------------------------------------------------------- the key of a put (defect one)


def test_a_version_keeps_its_dot_in_the_key_and_the_layout_takes_it():
    assert keys_exchange.name_stem("lz-guide-de-1.3.pdf") == "lz-guide-de-1.3"
    assert keys_exchange.name_stem("entra-id-sign-in-guide-en-1.3.md") == "entra-id-sign-in-guide-en-1.3"
    # every other dot still parts words and a version alone is no name
    assert keys_exchange.name_stem("a.b.c.pdf") == "a-b-c"
    assert keys_exchange.name_stem("1.3.pdf") == "1-3"
    for name in ("lz-guide-de-1.3.pdf", "lz-guide-de-1.3-2026-12-05-1815.pdf", "lz-guide-de-1.3"):
        assert re.fullmatch(bucket_layout.NAME_RE, name), name
    for name in ("lz-guide-de-1.3.4.pdf", "1.3.pdf", "lz-guide-de-1..3.pdf", "lz.guide.pdf"):
        assert not re.fullmatch(bucket_layout.NAME_RE, name), name


def test_put_keeps_the_version_of_the_file_name_in_the_key(svc, lab, lab_project, capsys):
    c = lab_project.code
    code, out, err = run(["xchg", "put", str(write(lab_project, "lz-guide-de-1.3.pdf", PDF_ONE))], capsys)
    assert code == 0, err
    assert folder(c) + "lz-guide-de-1.3.pdf" in lab.objects, "1.3 stays 1.3, never 1-3"
    assert folder(c) + "lz-guide-de-1-3.pdf" not in lab.objects
    assert "deliverable lz-guide-de at version 1.3, newly recorded" in out
    assert deliverables.load(Path(lab_project.path))["lz-guide-de"]["version"] == "1.3"


def test_put_with_as_and_a_version_without_extension_keeps_both(svc, lab, lab_project, capsys):
    c = lab_project.code
    f = write(lab_project, "guide.md", "# Sign-in guide\n\nVersion 1.3\n")
    code, _, err = run(["xchg", "put", str(f), "--as", "entra-id-sign-in-guide-en-1.3"], capsys)
    assert code == 0, err
    assert src(c) + "entra-id-sign-in-guide-en-1.3.md" in lab.objects
    assert folder(c) + "entra-id-sign-in-guide-en-1.3.html" in lab.objects


# --------------------------------------------------------------------------- a second put (defect two)


def test_a_second_put_of_the_same_deliverable_replaces_it_and_never_stamps(svc, lab, lab_project, capsys):
    c = lab_project.code
    f = write(lab_project, "lz-guide-de-1.3.pdf", PDF_ONE)
    assert run(["xchg", "put", str(f)], capsys)[0] == 0
    code, _, err = run(["xchg", "put", str(f)], capsys)
    assert code == 0, err
    assert puts(lab, c) == [folder(c) + "lz-guide-de-1.3.pdf"], "one object of the name, no stamped copy"


def test_a_changed_deliverable_is_refused_until_its_version_is_raised(svc, lab, lab_project, capsys):
    c = lab_project.code
    assert run(["deliverable", "set", "lz-guide-de", "1.3"], capsys)[0] == 0
    assert run(["xchg", "put", str(write(lab_project, "lz-guide-de-1.3.pdf", PDF_ONE))], capsys)[0] == 0
    code, _, err = run(["xchg", "put", str(write(lab_project, "lz-guide-de-1.3.pdf", PDF_TWO))], capsys)
    assert code == 1 and "changed since its put at version 1.3" in err and "awb deliverable bump lz-guide-de" in err
    assert lab.objects[folder(c) + "lz-guide-de-1.3.pdf"] == PDF_ONE.encode()
    assert run(["deliverable", "bump", "lz-guide-de"], capsys)[0] == 0
    # the old version name is refused now, the new one goes out beside the old object
    code, _, err = run(["xchg", "put", str(write(lab_project, "lz-guide-de-1.3.pdf", PDF_TWO))], capsys)
    assert code == 1 and "is at version 1.4" in err and "lz-guide-de-1.4.pdf" in err
    assert run(["xchg", "put", str(write(lab_project, "lz-guide-de-1.4.pdf", PDF_TWO))], capsys)[0] == 0
    assert puts(lab, c) == [folder(c) + "lz-guide-de-1.3.pdf", folder(c) + "lz-guide-de-1.4.pdf"]


def test_the_owner_set_version_wins_and_a_name_without_version_is_refused(svc, lab, lab_project, capsys):
    c = lab_project.code
    assert run(["deliverable", "set", "lz-guide-de", "2.0"], capsys)[0] == 0
    code, _, err = run(["xchg", "put", str(write(lab_project, "lz-guide-de.pdf", PDF_ONE))], capsys)
    assert code == 1 and "put it as lz-guide-de-2.0.pdf" in err
    code, _, err = run(["xchg", "put", str(write(lab_project, "lz-guide-de-1.3.pdf", PDF_ONE))], capsys)
    assert code == 1 and "is at version 2.0" in err
    assert puts(lab, c) == []


def test_a_put_outside_the_register_keeps_the_stamp(svc, lab, lab_project, capsys, clock):
    c = lab_project.code
    for n in range(2):
        assert run(["xchg", "put", str(write(lab_project, "notes.pdf", "%%PDF %d\n" % n))], capsys)[0] == 0
    got = puts(lab, c)
    assert len(got) == 2 and folder(c) + "doc.pdf" in got


# --------------------------------------------------------------------------- the rule line


def test_the_template_and_the_sync_carry_the_deliverable_rule(lab_project):
    text = projects._claude(lab_project.code, "lab", projects.NO_CUSTOMER)
    put_line = next(l for l in text.splitlines() if l.startswith("- Files for him leave with `awb xchg put FILE`"))
    assert put_line.endswith(projects.DELIVERABLE_RULE)
    assert "NAME-VERSION.EXT" in projects.DELIVERABLE_RULE and "awb deliverable bump NAME" in projects.DELIVERABLE_RULE
    old = put_line[:-len(" " + projects.DELIVERABLE_RULE)]
    synced = rulesync._fix_lines(old + "\n", (), (), (), (), rulesync.CLAUDE_APPEND)
    assert synced.splitlines()[0] == put_line
