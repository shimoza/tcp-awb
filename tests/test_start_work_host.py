"""C-32: `awb start` names the SSH alias owner status and the console name: `work_ssh_host`, else `work_host`."""
from __future__ import annotations

from awb import start
from tests.test_start_host_alias_conf import _conf


def test_without_work_ssh_host_the_app_line_names_work_host(home, monkeypatch, tmp_path):
    """Replaces test_without_the_key_the_app_line_names_the_old_alias of tests/test_start_host_alias_conf.py (C-32):
    the documented `work_host` is the alias when `work_ssh_host` is missing."""
    _conf(monkeypatch, tmp_path, "work_host = other-host\n")
    assert start.app_line(home, "tcp-q7m4").startswith("app: SSH host other-host, folder ")


def test_work_ssh_host_still_wins_over_work_host(home, monkeypatch, tmp_path):
    _conf(monkeypatch, tmp_path, "work_host = other-host\nwork_ssh_host = lab-host\n")
    assert start.app_line(home, "tcp-q7m4").startswith("app: SSH host lab-host, folder ")
