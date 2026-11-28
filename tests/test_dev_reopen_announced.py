"""C-22: a reopened ask is measured from its reopen: it is not overdue at once and an owner session that saw it
before sees it again. The owner session stands in a checkout stand-in (test_dev_ask._checkout): the runner's fresh
export has no .git, so the real repository folder is no checkout there."""
from __future__ import annotations

from awb import cli, config, devask
from tests.test_close_the_loops import age, asks  # noqa: F401
from tests.test_dev_ask import _checkout


RELEASE = "d" * 40


def test_a_reopened_ask_is_announced_again_and_is_not_overdue_at_once(asks, monkeypatch, capsys):
    home, pr = asks
    ROOT = _checkout(home.shared.parent / "owner-side")
    assert cli.main(["dev", "ask", "missing docs filter"]) == 0
    path = sorted((home.shared / "notices/dev").glob("*.md"))[-1]
    monkeypatch.setattr(config, "is_work_user", lambda: False)
    assert len(devask.notices(home, str(ROOT), "sid-one")) == 1
    age(path, 72)
    assert devask.released(home, [path.stem], RELEASE)[1]
    monkeypatch.setattr(config, "is_work_user", lambda: True)
    assert cli.main(["dev", "reopen", path.stem, "--error", "the filter still fails"]) == 0
    monkeypatch.setattr(config, "is_work_user", lambda: False)
    assert [i for i in devask.status_items(home, "owner") if i.kind == "dev-overdue"] == []
    again = devask.notices(home, str(ROOT), "sid-one")
    assert len(again) == 1 and path.name in again[0]
    assert devask.notices(home, str(ROOT), "sid-one") == []
