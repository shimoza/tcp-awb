"""Ask 2026-11-29-tcp-j5sy-2: an outbox copy holds on secrets only, not on url or ip."""
from awb import check
from awb.tcp import xchg


def _fake(hits):
    return lambda path, register, code=False, entry=False: hits


def test_url_and_ip_do_not_hold_an_outbox_copy(tmp_path, monkeypatch):
    f = tmp_path / "notes.txt"
    f.write_text("backup plan\n")
    monkeypatch.setattr(check, "check_file", _fake([{"cls": "url"}, {"cls": "ip"}, {"cls": "ip"}]))
    assert xchg.check_problems(f, register=tmp_path / "r", mirror_image=True, secrets_only=True) == []
    assert xchg.check_problems(f, register=tmp_path / "r", mirror_image=True) != []


def test_a_secret_still_holds_an_outbox_copy(tmp_path, monkeypatch):
    f = tmp_path / "notes.txt"
    f.write_text("backup plan\n")
    monkeypatch.setattr(check, "check_file", _fake([{"cls": "url"}, {"cls": "token"}]))
    out = xchg.check_problems(f, register=tmp_path / "r", mirror_image=True, secrets_only=True)
    assert out == ["the name check found 1 hit(s): token"]


def test_a_register_match_still_holds_an_outbox_copy(tmp_path, monkeypatch):
    f = tmp_path / "notes.txt"
    f.write_text("backup plan\n")
    monkeypatch.setattr(check, "check_file", _fake([{"cls": "ip"}, {"cls": "name"}]))
    out = xchg.check_problems(f, register=tmp_path / "r", mirror_image=True, secrets_only=True)
    assert out == ["the name check found 1 hit(s): name"]
