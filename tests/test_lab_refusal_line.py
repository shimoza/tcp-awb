"""tcp-bytg 2026-11-30-4: a refusal of a keyed create reached the session as "the key service refused the request",
because its line lacked the `refused: ` prefix the lab client relays."""
from awb import labclient
from awb.tcp import keys


def test_a_lab_refusal_gets_the_prefix_and_fits_the_relay():
    line = keys.refusal_line("a server with a key in its user data gets the key of the tenant, so it takes no "
                             "extendparam: only " + ", ".join(sorted(keys.KEYED_SERVER_FIELDS)) * 3)
    assert line.startswith("refused: ") and len(line) <= 300 and "extendparam" in line
    assert labclient._service_error({"ok": False, "error": "a long raw line", "refusal": line}) == line


def test_a_refusal_that_has_the_prefix_stays_as_it_is():
    assert keys.refusal_line("refused: no run") == "refused: no run"
