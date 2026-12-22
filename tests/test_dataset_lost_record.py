"""A dataset build without the record of the last release looks back at nothing. Before the first release that is
right; with release tags in the clone the record was lost and the build refuses (dataset.build)."""
from __future__ import annotations

from datetime import date

import pytest

from awb import kbreview
from awb.tcp import dataset
from tests.test_dataset import S_OBS, facts, live, new  # noqa: F401 (fixtures)

DAY = date(2026, 12, 21)


def test_no_record_and_public_releases_refuse_the_build(home, facts, monkeypatch):  # noqa: F811
    monkeypatch.setattr(dataset, "release_dates", lambda p, day: ["2026-12-07", "2026-12-14", day])
    with pytest.raises(dataset.DatasetError) as err:
        dataset.build(home, today=DAY)
    text = str(err.value)
    assert kbreview.RELEASED in text and "2 release(s) are public" in text and "2026-12-14" in text
    assert not (dataset.datasets_dir(home) / ("%s-%s" % (dataset.SLUG, DAY.isoformat()))).exists()


@pytest.mark.parametrize("public", [None, ["2026-12-21"]])
def test_no_record_before_the_first_release_builds(home, facts, monkeypatch, public):  # noqa: F811
    monkeypatch.setattr(dataset, "release_dates", lambda p, day: public)
    assert dataset.build(home, today=DAY).folder.is_dir()


def test_a_record_beside_the_folders_builds_with_public_releases(home, facts, monkeypatch):  # noqa: F811
    first = dataset.build(home, today=date(2026, 12, 14))
    kbreview.record_release(first.folder)
    monkeypatch.setattr(dataset, "release_dates", lambda p, day: ["2026-12-14", day])
    assert dataset.build(home, today=DAY).folder.is_dir()
