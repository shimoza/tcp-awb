"""awb write check --mode doc blocks every wording of a missing test or proof and of the state of a lab run, and
leaves true statements free (dev ask of 2026-12-10)."""
import pytest

from awb import writing

MISSING = [
    "This step still lacks a test on the lab tenant.",
    "This step still lacks a proof.",
    "This setting is missing a test.",
    "This step has no proof yet.",
    "The restore is still to be tested.",
    "The failover awaits a test on the lab tenant.",
]
LAB_STATE = [
    "The lab run on the test tenant is still open.",
    "The lab tests are still pending.",
    "The test run has not run yet.",
]
TRUE = [
    "The API has no test endpoint.",
    "A health check is missing on the pool.",
    "The job lacks a retry limit.",
    "Open the lab run page in the console and click Start.",
    "Each lab run on the test tenant ends with a destroy.",
    "The test run is open to every user of the tenant group.",
    "The open lab run of a project is listed on the board.",
    "The command reads one while a lab run of the project is open.",
    "When the lab run is not yet done, the board shows it in blue.",
    "A proof of concept is pending approval by the customer.",
    "Run a test restore before the switch.",
    "Keep the proof of purchase.",
]


def _weakness(text, mode="doc"):
    return [t for t in writing.check_text(text, mode=mode)[0] if t.cls == "weakness"]


@pytest.mark.parametrize("line", MISSING + LAB_STATE)
def test_missing_test_and_lab_state_block_in_doc(line):
    hits = _weakness(line)
    assert hits and all(t.blocking for t in hits), line


@pytest.mark.parametrize("line", TRUE)
def test_true_statements_stay_free(line):
    assert _weakness(line) == [], line


def test_old_wordings_still_block_and_chat_only_reports():
    assert _weakness("This was not tested yet.")
    assert _weakness("The import is not verified.")
    chat = _weakness("The lab run on the test tenant is still open.", mode="chat")
    assert chat and not any(t.blocking for t in chat)
