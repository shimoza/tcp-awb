"""Ask 2026-12-11-tcp-bqxi-3: a side session ended with no commit and no SIDE-RESULT.md, `awb side take --merge`
removed it and its transcript was gone. Now take keeps its last client log and its .err, .json and .state files under
notes/side-logs/NAME-STAMP/ of the main folder, secrets wiped as awb clean wipes them, and says so in one line. A
side session with a result is taken as before."""
from __future__ import annotations

import json
import sys

from awb import side
from tests.test_side import _wait, proj  # noqa: F401 - the fixture

SID = "-".join(("0f1e2d3c", "4b5a", "4968", "8776", "a5b4c3d2e1f0"))
SECRET = "Zq8vLm2r" + "Tx9kWp4n"  # built, so the commit gate sees no literal

SILENT = r"""#!%s
import sys
sys.stdin.read()
sys.stderr.write("api_key=%s\nthe workflow ended early\n")
print('{"result": "DONE without a result", "num_turns": 2, "is_error": false, "session_id": "%s"}')
"""


def silent_client(tmp_path, monkeypatch):
    fake = tmp_path / "silent-client"
    fake.write_text(SILENT % (sys.executable, SECRET, SID))
    fake.chmod(0o755)
    monkeypatch.setenv(side.CLIENT_ENV, str(fake))


def transcript(tmp_path, monkeypatch, proj):  # noqa: F811
    home = tmp_path / "work-home"
    monkeypatch.setenv("HOME", str(home))
    wt = proj / ".side" / "review"
    folder = home / ".claude" / "projects" / "".join(c if c.isalnum() else "-" for c in str(wt))
    folder.mkdir(parents=True)
    (folder / (SID + ".jsonl")).write_text(
        json.dumps({"type": "user", "message": "run the final check, password: %s" % SECRET}) + "\n"
        + json.dumps({"type": "assistant", "message": "the workflow stopped at step 3"}) + "\n")


def kept(proj):  # noqa: F811
    base = proj / "notes" / "side-logs"
    return sorted(base.iterdir()) if base.is_dir() else []


def test_a_side_without_result_or_commit_keeps_its_logs_before_merge_removes_it(proj, tmp_path, monkeypatch):  # noqa: F811
    silent_client(tmp_path, monkeypatch)
    side.start("review", "notes/brief-mail.md", "fable", "medium", cwd=proj)
    line = _wait(proj, "review")
    assert "0 commit(s)" in line and line.endswith("result: no")
    transcript(tmp_path, monkeypatch, proj)
    out = side.take("review", merge=True, cwd=proj)
    logs = [x for x in out if x.startswith("logs: ")]
    assert len(logs) == 1 and "notes/side-logs/review-" in logs[0] and "4 file(s)" in logs[0]
    folders = kept(proj)
    assert len(folders) == 1 and folders[0].name.startswith("review-")
    names = sorted(f.name for f in folders[0].iterdir())
    assert names == ["client-log.jsonl", "review.err", "review.json", "review.state"]
    every = "".join(f.read_text() for f in folders[0].iterdir())
    assert SECRET not in every
    assert "the workflow stopped at step 3" in (folders[0] / "client-log.jsonl").read_text()
    assert "the workflow ended early" in (folders[0] / "review.err").read_text()
    assert SID in (folders[0] / "review.json").read_text()
    assert '"model": "fable"' in (folders[0] / "review.state").read_text()
    assert not (proj / ".side" / "review").exists() and "side session review removed" in out


def test_a_plain_take_keeps_them_too_and_a_second_take_gets_its_own_folder(proj, tmp_path, monkeypatch):  # noqa: F811
    silent_client(tmp_path, monkeypatch)
    monkeypatch.setenv("HOME", str(tmp_path / "empty-home"))
    side.start("review", "notes/brief-mail.md", cwd=proj)
    _wait(proj, "review")
    first = side.take("review", cwd=proj)
    second = side.take("review", cwd=proj)
    assert "3 file(s)" in first[-1] and "3 file(s)" in second[-1]
    assert len(kept(proj)) == 2 and (proj / ".side" / "review").is_dir()


def test_a_side_with_a_result_keeps_no_logs(proj, tmp_path, monkeypatch):  # noqa: F811
    monkeypatch.setenv("HOME", str(tmp_path / "work-home"))
    side.start("mail", "notes/brief-mail.md", cwd=proj)
    _wait(proj, "mail")
    out = side.take("mail", merge=True, cwd=proj)
    assert out[0] == "result: notes/side-mail.md" and not any(x.startswith("logs: ") for x in out)
    assert not (proj / "notes" / "side-logs").exists()
