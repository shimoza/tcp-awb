"""Ask 2026-12-18-tcp-bqxi-1: the coloured error of `terraform state rm` was withheld whole; the colour codes are
taken out first, any other control character still withholds the text."""
from awb import labterraform


def test_a_coloured_error_is_shown_without_its_colour():
    raw = "\x1b[31m\x1b[1mError:\x1b[0m Failed to lock state\r\n"
    assert labterraform._show(raw) == "Error: Failed to lock state\n"


def test_another_control_character_still_withholds():
    assert labterraform._show("a\x1b]0;title\x07b") == "[withheld]"


def test_the_checksum_settings_default_to_when_required_when_the_session_sets_none(monkeypatch):
    from tests.test_lab_tf_s3_backend_1211 import ANSWER
    for name in labterraform.CHECKSUM_ENV:
        monkeypatch.delenv(name, raising=False)
    env = labterraform._Cred(ANSWER).env
    assert all(env[name] == "when_required" for name in labterraform.CHECKSUM_ENV)
