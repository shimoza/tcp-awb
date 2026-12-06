"""Review of 2026-12-06, G1: with the layout of 2026-12-05 the older versions of a project's puts lie in
`<YYYY-MM>/<code>/_archive/`, inside the folder a session may delete in. The old layout kept `<code>/_archive/` out of
a session's reach. The project code here is invented."""
from __future__ import annotations

from awb.tcp import keys_exchange

CODE = "tcp-q7m4"
FOLDER = "2026-12/%s/" % CODE


def test_g1_a_session_reads_the_archive_of_its_folder_and_never_deletes_in_it():
    old = FOLDER + "_archive/2026-12-06_1015/plan.md"
    assert keys_exchange.allowed_key(old, "GET", CODE, FOLDER) and keys_exchange.allowed_key(old, "HEAD", CODE, FOLDER)
    assert not keys_exchange.allowed_key(old, "DELETE", CODE, FOLDER)
    assert not keys_exchange.allowed_key(old, "PUT", CODE, FOLDER)
    assert not keys_exchange.allowed_key(FOLDER + "_archive/plan.md", "DELETE", CODE, FOLDER)
    # a result at the top of the folder is deleted as before, also one whose name only starts like the archive
    assert keys_exchange.allowed_key(FOLDER + "plan.md", "DELETE", CODE, FOLDER)
    assert keys_exchange.allowed_key(FOLDER + "_archive-notes.md", "DELETE", CODE, FOLDER)
    assert keys_exchange.allowed_key(FOLDER + "in/notes.txt", "DELETE", CODE, FOLDER)
