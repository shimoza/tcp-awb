"""Ask 2026-12-16-tcp-bqxi-3: on his word a changed deliverable goes out once more at the version it has. `awb
deliverable set NAME VERSION --again --owner-word "..."` forgets the puts at that version, so the next `awb xchg put`
replaces the earlier object. Without his word, or at another version, it stays refused."""
from __future__ import annotations

from awb import deliverables
from tests.test_bk1_put_keys import clock, folder, lab, puts, svc  # noqa: F401 (fixtures)
from tests.test_deliverable_versions import PDF_ONE, PDF_TWO, write
from tests.test_xchg import lab_project, run  # noqa: F401 (fixtures)

WORD = "owner's word 2026-12-16: put it again as 1.4"


def test_his_word_lets_the_changed_file_replace_the_put_at_the_same_version(svc, lab, lab_project, capsys):  # noqa: F811
    c = lab_project.code
    assert run(["deliverable", "set", "lz-guide-de", "1.4"], capsys)[0] == 0
    assert run(["xchg", "put", str(write(lab_project, "lz-guide-de-1.4.pdf", PDF_ONE))], capsys)[0] == 0
    code, _, err = run(["xchg", "put", str(write(lab_project, "lz-guide-de-1.4.pdf", PDF_TWO))], capsys)
    assert code == 1 and "--again" in err
    code, out, _ = run(["deliverable", "set", "lz-guide-de", "1.4", "--again", "--owner-word", WORD], capsys)
    assert code == 0 and "stays at 1.4 on his word" in out
    code, _, err = run(["xchg", "put", str(write(lab_project, "lz-guide-de-1.4.pdf", PDF_TWO))], capsys)
    assert code == 0, err
    assert puts(lab, c) == [folder(c) + "lz-guide-de-1.4.pdf"]
    assert lab.objects[folder(c) + "lz-guide-de-1.4.pdf"] == PDF_TWO.encode()
    # the new content is the put of 1.4 now: a third text is refused again
    code, _, err = run(["xchg", "put", str(write(lab_project, "lz-guide-de-1.4.pdf", PDF_ONE))], capsys)
    assert code == 1 and "changed since its put at version 1.4" in err


def test_again_without_his_word_is_refused(lab_project, capsys):  # noqa: F811
    assert run(["deliverable", "set", "lz-guide-de", "1.4"], capsys)[0] == 0
    code, _, err = run(["deliverable", "set", "lz-guide-de", "1.4", "--again"], capsys)
    assert code == 1 and "needs his word" in err
    code, _, err = run(["deliverable", "set", "lz-guide-de", "1.4", "--again", "--owner-word", "  "], capsys)
    assert code == 1 and "needs his word" in err


def test_again_only_at_the_version_the_register_has(tmp_path):
    deliverables.set_version(tmp_path, "lz-guide-de", "1.4")
    try:
        deliverables.set_version(tmp_path, "lz-guide-de", "1.5", again=WORD)
    except deliverables.DeliverableError as err:
        assert "at the version it has (1.4)" in str(err)
    else:
        raise AssertionError("--again at another version must be refused")
    assert deliverables.load(tmp_path)["lz-guide-de"]["version"] == "1.4"
