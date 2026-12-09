"""A key of in/ the inbox find leaves out is counted, never silent (ask 2026-12-09-tcp-bqxi-1).

The owner saw files in in/ of a project while `awb inbox take` saw none. The key service now counts every key of
in/ it left out by reason (taken before, name refused, folder mark, unreadable key) and the session prints the
counts in one line with fixed words, never a name. Two stand-in buckets (tests/obs_fake.py) play the buckets.
"""
from __future__ import annotations

import hashlib

from awb import bucket, obs
from awb.tcp import keys, xchg
from tests import fixtures as fx
from tests.test_xchg import (AK, SK, GOAL, buckets, cust_project, lab_project, quiet, run, short_dir,  # noqa: F401
                             svc)


def _folder(own, project) -> str:
    folder, _ = bucket.ensure_folder(own.client(), project)
    return folder + "in/"


def _find(svc, code) -> dict:
    a = keys.request(svc.call_path, {"op": "inbox_find", "project": code})
    assert a.get("ok"), a
    return a


def _taken(home, key: str, data: bytes) -> None:
    """The pull record holds (key, etag) as a take, an import or the owner's import timer writes it."""
    bucket._remember(home, key, hashlib.md5(data).hexdigest())


def test_every_reason_is_counted_and_shown_without_a_name(svc, buckets, lab_project, home, capsys):
    _, own = buckets
    base = _folder(own, lab_project)
    taken = b"Notes of the kick-off call.\n"
    for name in ("call-1.txt", "call-2.txt"):
        own.objects[base + name] = taken + name.encode()
        _taken(home, base + name, taken + name.encode())
    own.objects[base + ".hidden-notes.txt"] = b"a name the exchange refuses\n"
    own.objects[base + "sub/"] = b""
    own.objects[base + "line\tbreak.txt"] = b"a key with a tab\n"
    a = _find(svc, lab_project.code)
    assert a["in_skipped"] == {"taken": 2, "name": 1, "mark": 1, "unreadable": 1}, a["in_skipped"]
    assert not [e for e in a["files"] if e["bucket"] == "project"], "nothing new"
    code, out, err = run(["inbox", "list"], capsys)
    assert code == 0, err
    assert ("in/ of %s: 0 new, 2 taken before, 1 name refused, 1 folder mark, 1 unreadable key"
            % lab_project.code) in out
    assert xchg.TAKEN_HINT in out
    for part in ("call-1", "hidden", "sub", "line", "break"):
        assert part not in out + err, "no name of in/ in what the session sees: %s" % part
    code, out, err = run(["inbox", "take", "the files from in"], capsys)
    assert code == 1 and "holds no new file" in err
    assert "in/ of %s: 0 new, 2 taken before" % lab_project.code in err


def test_the_keep_file_and_the_folder_itself_are_not_counted(svc, buckets, lab_project, capsys):
    _, own = buckets
    _folder(own, lab_project)
    a = _find(svc, lab_project.code)
    assert a["in_skipped"] == {"taken": 0, "name": 0, "mark": 0, "unreadable": 0}
    code, out, _ = run(["inbox", "list"], capsys)
    assert code == 0 and "in/ of" not in out


def test_a_renamed_file_with_the_same_bytes_is_new(svc, buckets, lab_project, home, capsys):
    """A file manager renames by copy and delete: a new key with the same etag. The pull record is keyed by key
    and etag, so the new key is a new file."""
    _, own = buckets
    base = _folder(own, lab_project)
    data = b"Transcript of the call about the landing zone.\n"
    own.objects[base + "call 2026-12-09 12:30"] = data
    _taken(home, base + "call 2026-12-09 12:30", data)
    a = _find(svc, lab_project.code)
    assert a["in_skipped"]["taken"] == 1
    del own.objects[base + "call 2026-12-09 12:30"]
    own.objects[base + "call-2026-12-09.txt"] = data
    a = _find(svc, lab_project.code)
    assert a["in_skipped"]["taken"] == 0
    assert [e["kind"] for e in a["files"] if e["bucket"] == "project"] == ["TXT"], "the renamed key is new"
    code, out, err = run(["inbox", "take", "the text"], capsys)
    assert code == 0, err
    assert "taken from the project's folder in/ through the intake" in out and "in/ of" not in out


def test_a_name_with_a_colon_and_no_extension_is_listed(svc, buckets, lab_project, capsys):
    """The first name of the ask: a colon and no extension pass the name rule; the file is listed as FILE."""
    _, own = buckets
    base = _folder(own, lab_project)
    own.objects[base + "Call 2026-12-09 12:30"] = b"Transcript.\n"
    a = _find(svc, lab_project.code)
    assert [e["kind"] for e in a["files"] if e["bucket"] == "project"] == ["FILE"]
    assert not any(a["in_skipped"].values())


def test_a_listing_of_many_pages_is_read_to_its_end(svc, buckets, lab_project, monkeypatch):
    _, own = buckets
    base = _folder(own, lab_project)
    for i in range(7):
        own.objects[base + "note-%d.md" % i] = b"note %d\n" % i
    monkeypatch.setattr(obs.Client.list, "__defaults__", ("", "", 2))
    a = _find(svc, lab_project.code)
    assert len([e for e in a["files"] if e["bucket"] == "project"]) == 7


def test_a_folder_under_another_month_is_found_and_none_made_beside_it(svc, buckets, lab_project):
    """The folder the owner fills may lie under another month than the project's own: the find reads that one and
    makes no second folder. Two months that both hold it are refused in a line with the code and the months."""
    _, own = buckets
    for key in [k for k in own.objects if k.split("/")[1:2] == [lab_project.code]]:
        del own.objects[key]
    other = "2025-01"
    own.objects["%s/%s/in/" % (other, lab_project.code)] = b""
    own.objects["%s/%s/in/brief.md" % (other, lab_project.code)] = b"brief\n"
    a = _find(svc, lab_project.code)
    assert len([e for e in a["files"] if e["bucket"] == "project"]) == 1
    assert all(k.startswith(other + "/") for k in own.objects if k.split("/")[1:2] == [lab_project.code]), \
        "no second folder"
    own.objects["%s/%s/in/" % (lab_project.created[:7], lab_project.code)] = b""
    a = keys.request(svc.call_path, {"op": "inbox_find", "project": lab_project.code})
    assert not a.get("ok") and "more than one month" in a["error"] and other in a["error"], a


def test_no_counts_from_an_old_key_service_print_nothing():
    assert xchg.skipped_line("tcp-q7m4", {"files": []}) is None
    assert xchg.skipped_line("tcp-q7m4", {"files": [], "in_skipped": {"taken": 0}}) is None
    line = xchg.skipped_line("tcp-q7m4", {"files": [{"bucket": "project"}], "in_skipped": {"name": 1}})
    assert line == "in/ of tcp-q7m4: 1 new, 1 name refused"
    fx.assert_no_fixture_name(line, "the skip line")
