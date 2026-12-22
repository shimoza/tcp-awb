"""The project page gets no holds when the summary was written without the grants (awb/tcp/web/holds.py).

The owner's timer writes `grants_readable: false` while the key service is locked. Such a summary is not a
measurement: the answer of the project then carries no `holds`. Invented codes and bucket names only."""
from __future__ import annotations

import datetime as dt
import json
from types import SimpleNamespace

from awb.tcp import ownerextra
from awb.tcp.web import holds
from tests import fixtures as fx

CODE, OTHER = "tcp-q7m4", "tcp-k2wd"
NOW = dt.datetime(2026, 11, 28, 12, 0, 0, tzinfo=dt.timezone.utc)
GRANT = {"project": CODE, "tenant": fx.TENANT_ONE_NEW, "bucket": "lab-images"}


def shared(tmp_path, summary) -> SimpleNamespace:
    p = SimpleNamespace(shared=tmp_path)
    holds.path(p).parent.mkdir(parents=True, exist_ok=True)
    holds.path(p).write_text(json.dumps(summary), encoding="utf-8")
    return p


def test_a_summary_with_the_grants_is_read(tmp_path):
    p = shared(tmp_path, ownerextra.holds({"readable": True, "bucket": [GRANT]}, [], [], NOW))
    assert holds.of(CODE, p, NOW)["bucket_grants"] == [{"tenant": fx.TENANT_ONE_NEW, "bucket": "lab-images"}]
    assert holds.of(OTHER, p, NOW) == holds.NOTHING


def test_a_summary_written_without_the_grants_is_not_a_measurement(tmp_path):
    summary = ownerextra.holds({"readable": False, "bucket": []}, [], [], NOW)
    assert summary["grants_readable"] is False
    p = shared(tmp_path, summary)
    assert holds.read(p, NOW) is None
    assert holds.of(CODE, p, NOW) is None and holds.of(OTHER, p, NOW) is None


def test_a_summary_that_does_not_say_whether_the_grants_were_read_is_not_one_either(tmp_path):
    summary = ownerextra.holds({"readable": True, "bucket": [GRANT]}, [], [], NOW)
    del summary["grants_readable"]
    assert holds.read(shared(tmp_path, summary), NOW) is None
    summary["grants_readable"] = "yes"
    assert holds.read(shared(tmp_path, summary), NOW) is None
