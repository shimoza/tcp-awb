"""Ask 2026-12-11-tcp-bqxi-4: a side session runs on the host's API key, not on the login the desktop app hands its
session. With a managed apiKeyHelper on the host, the side's client drops the app's token, scopes and proxy; without
one it keeps them (the login is then the only way in)."""
import json

from awb import side

APP = {"CLAUDE_CODE_OAUTH_TOKEN": "invented-token", "CLAUDE_CODE_OAUTH_SCOPES": "user:inference",
       "ANTHROPIC_BASE_URL": "http://127.0.0.1:9/", "PATH": "/usr/bin"}


def _env(monkeypatch, tmp_path, helper):
    folder = tmp_path / "managed"
    folder.mkdir()
    (folder / "awb-workbench.json").write_text(json.dumps({"hooks": {}}))
    if helper:
        (folder / "awb-model-key.json").write_text(json.dumps({"apiKeyHelper": "/bin/true"}))
    monkeypatch.setattr(side, "MANAGED_SETTINGS", folder)
    for k, v in APP.items():
        monkeypatch.setenv(k, v)
    return side._client_environment()


def test_with_a_host_key_helper_the_side_drops_the_app_login(monkeypatch, tmp_path):
    env = _env(monkeypatch, tmp_path, helper=True)
    assert not set(side.APP_LOGIN_ENV) & set(env)
    assert env["PATH"] == "/usr/bin"


def test_without_a_host_key_helper_the_side_keeps_the_app_login(monkeypatch, tmp_path):
    env = _env(monkeypatch, tmp_path, helper=False)
    assert all(env[k] == APP[k] for k in side.APP_LOGIN_ENV)


def test_a_broken_managed_file_is_no_helper(monkeypatch, tmp_path):
    folder = tmp_path / "m"
    folder.mkdir()
    (folder / "x.json").write_text("{not json")
    assert side._host_key_helper(folder) is False
    assert side._host_key_helper(tmp_path / "missing") is False
