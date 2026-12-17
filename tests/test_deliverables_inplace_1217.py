"""Ask 2026-12-17-tcp-bqxi-5: the register of deliverables is recorded when its folder takes no new file but the
file itself is writable (the owner's put as a member of the project's group)."""
from __future__ import annotations

import os

import pytest

from awb import deliverables


@pytest.mark.skipif(os.geteuid() == 0, reason="root writes every folder")
def test_the_register_is_written_in_place_when_the_folder_takes_no_new_file(tmp_path):
    deliverables.save(tmp_path, {"guide": {"version": "1.4", "changed": "2026-12-17", "puts": {}}})
    target = deliverables.register_path(tmp_path)
    os.chmod(tmp_path, 0o555)
    try:
        deliverables.save(tmp_path, {"guide": {"version": "1.4", "changed": "2026-12-17", "puts": {".pdf": "0123456789ab"}}})
    finally:
        os.chmod(tmp_path, 0o755)
    assert deliverables.load(tmp_path)["guide"]["puts"] == {".pdf": "0123456789ab"}
    assert not target.with_name("." + deliverables.FILE + ".tmp").exists()


@pytest.mark.skipif(os.geteuid() == 0, reason="root writes every folder")
def test_without_a_register_a_closed_folder_still_refuses(tmp_path):
    os.chmod(tmp_path, 0o555)
    try:
        with pytest.raises(PermissionError):
            deliverables.save(tmp_path, {"guide": {"version": "1.0", "changed": "2026-12-17", "puts": {}}})
    finally:
        os.chmod(tmp_path, 0o755)
