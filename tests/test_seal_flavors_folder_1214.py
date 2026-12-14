"""The setup makes the folder of the flavor lists for the owner. tcp-shared belongs to the work user (2750), so the first
weekly publish with the capture (2026-12-14) could not make it and the dataset went without zone states."""
import re
from pathlib import Path

SETUP = (Path(__file__).resolve().parents[1] / "seal" / "setup.sh").read_text(encoding="utf-8")


def test_the_weekly_publish_step_makes_the_flavors_folder_for_the_owner():
    step = re.search(r"^dataset_weekly_unit\(\) \{\n.*?^\}\n", SETUP, re.M | re.S).group(0)
    assert 'run install -d -o "$owner" -g "$WORK_GROUP" -m 2775 "$work_home/tcp-shared/flavors"' in step
