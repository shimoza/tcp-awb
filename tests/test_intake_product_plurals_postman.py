"""Product words in the plural and Postman collections (dev ask 2026-12-09-tcp-x7k2-1).

The re-imported handover of tcp-x7k2 lost the plural of the TCP product word for public IPs: a quota line of the
shape "- Max EIPs: 20" read as a speaker label, the run learned the product word from that value and wiped it in
every file (16 times in two files), and the size line with Max elsewhere took the same token. Two pre-request
lines of a Postman collection that read the keys from the environment and two description lines lost a word to the
secret wipe.

Here: an inflected form of a product word (a plural, a possessive, a German case ending) is never a name, never a
learned form and never cut from a value it stands in; a person name next to it still goes. In a Postman collection
a script line that reads a variable or builds a header from one keeps its line; a literal of secret shape is cut;
a description is prose, where only a literal of secret shape is cut. Every name here is invented (tests/fixtures.py).
"""
from __future__ import annotations

import json
import re
from collections import Counter

from awb import cleanlogs, intake
from awb.intake.engine import _Engine
from awb.intake.wipe import lexicon
from tests import fixtures as fx

FIRST, LAST = fx.MEETING_FIRSTS[1], fx.MEETING_LASTS[1]     # an invented person
OTHER_FIRST, OTHER_LAST = fx.MEETING_FIRSTS[7], fx.MEETING_LASTS[7]

HANDOVER = (
    "# Quotas of the test stand\n\n"
    "- Max EIPs: 20\n"
    "- Max ECSs: 10\n"
    "- %s EIPs: 4\n\n"
    "Bandwidth: the EIP limit applies to outbound only. Max size 1000 Mbit/s.\n"
    "The stand uses 4 EIPs bound 1:1, the EIP's bandwidth is dedicated and the EIPs' IDs go into eip0_id.\n"
    "Both NAT Gateways stay off; the Dedicated Hosts and their DeHs are reserved.\n"
    "Die EIPs des Kunden und die Bandbreite der ECSs sind gebucht.\n"
    "%s %s checked the EIPs on Monday.\n"
    % (OTHER_FIRST, FIRST, LAST))

SECRET_LITERAL = "Qx7v" + "Lm2T" + "p9Wz" + "K4rB"     # invented, secret shaped
PROSE_LINE = "No admin " + "password: " + "OPNsense ignores it."     # a product name after the key word
TOKEN_LITERAL = ".".join(("eyJ" + "hbGciOiJIUzI1NiJ9", "eyJ" + "zdWIiOiJ4N2sifQ", "c2lnbmF0" + "dXJlLXRlc3Q"))

COLLECTION = {
    "info": {"name": "Test stand", "description": "Builds the stand: 4 EIPs bound 1:1. " + PROSE_LINE,
             "schema": "https://schema.getpostman.com/json/collection/v2.1.0/collection.json"},
    "event": [{"listen": "prerequest", "script": {"type": "text/javascript", "exec": [
        "const ak = pm.environment.get(\"access_key\") || pm.variables.get(\"ak\");",
        "const sk = pm.environment.get(\"secret_key\") || pm.variables.get(\"sk\");",
        "const token = pm.collectionVariables.get(\"token\");",
        "pm.request.headers.upsert({key: \"X-Auth-Token\", value: token});",
        "pm.request.headers.add({key: \"Authorization\", value: \"Bearer \" + pm.environment.get(\"token\")});",
        "const password = \"%s\";" % SECRET_LITERAL,
        "pm.environment.set(\"api_key\", \"%s\");" % SECRET_LITERAL[::-1],
    ]}}],
    "item": [{"name": "5 - EIPs (no NAT Gateway)", "request": {
        "method": "POST", "header": [], "url": "https://ecs.{{region}}.otc.t-systems.com/v1/{{project_id}}/x",
        "description": "pass = rdr_pass creates the matching filter rule."},
        "event": [{"listen": "test", "script": {"exec": [
            "pm.variables.set(\"token\", pm.response.json().token);",
            "pm.environment.set(\"x_auth_token\", pm.response.headers.get(\"X-Subject-Token\"));",
            "const jwt = \"%s\";" % TOKEN_LITERAL,
        ]}}]},
        {"name": "6 - admin", "request": {"method": "GET", "header": [], "url": "https://x.example/{{fw_host}}",
                                          "description": "The admin password: %s was set by %s %s."
                                                         % (SECRET_LITERAL[::2] + "9#k", FIRST, LAST)}}],
}


def _copy_body(text: str) -> str:
    return text.split("- notes:", 1)[1].split("\n", 2)[2]


def _copies(home, tmp_path):
    note = tmp_path / "handover.md"
    note.write_text(HANDOVER, encoding="utf-8")
    coll = tmp_path / "stand.postman_collection.json"
    coll.write_text(json.dumps(COLLECTION, indent=1), encoding="utf-8")
    res = intake.run([note, coll], fx.CUSTOMER_CODE, home)
    bodies = [_copy_body(o.read_text(encoding="utf-8")) for o in res.outputs if o.name != "intake-report.md"]
    md = next(b for b in bodies if "Quotas of the test stand" in b)
    js = next(b for b in bodies if "prerequest" in b)
    return md, js


# --------------------------------------------------------------------------- product words


def test_inflected_product_words_are_technical_words():
    for word in ("EIPs", "EIP's", "EIPs'", "ECSs", "DeHs", "Gateways", "Hosts", "VPCs", "NICs"):
        assert lexicon._product_inflection(word) or lexicon._technical_word(word), word
    for word in ("EIPs", "EIP's", "EIPs'", "DeHs", "DeH's", "VPCEPs"):
        assert lexicon._product_inflection(word), word
    # a name in the plural or the genitive is no product word
    for word in ("Annas", "%ss" % LAST, "%s's" % LAST, "Müllers"):
        assert not lexicon._product_inflection(word), word


def test_a_product_plural_is_never_learned():
    engine = _Engine([], entry=True)
    engine.detect("F-X detect", "- %s EIPs: 4\n- Max EIPs: 20\n" % OTHER_FIRST)
    learned = {low.casefold() for low, _, _ in engine.learned_forms()}
    assert "eips" not in learned and "max" not in learned
    clean, _ = engine.sanitize("The stand uses 4 EIPs bound 1:1 and Max size 1000 Mbit/s.", "F-X output")
    assert "4 EIPs bound" in clean and "Max size 1000" in clean


def test_product_plurals_stay_and_the_person_goes(home, tmp_path):
    md, js = _copies(home, tmp_path)
    for kept in ("- Max EIPs: 20", "- Max ECSs: 10", "4 EIPs bound 1:1", "the EIP's bandwidth", "the EIPs' IDs",
                 "Max size 1000 Mbit/s", "NAT Gateways", "their DeHs", "Die EIPs des Kunden", "der ECSs",
                 "checked the EIPs"):
        assert kept in md, kept
    assert "5 - EIPs (no NAT Gateway)" in js and "4 EIPs bound 1:1" in js
    for name in (FIRST, LAST, OTHER_FIRST):
        assert name not in md and name not in js, "an invented name stayed"
    assert "EIPs: 4" in md and "[person" in md


# --------------------------------------------------------------------------- Postman collections


def test_postman_script_lines_that_read_variables_stay(home, tmp_path):
    _, js = _copies(home, tmp_path)
    for kept in ('const ak = pm.environment.get(\\"access_key\\") || pm.variables.get(\\"ak\\");',
                 'const sk = pm.environment.get(\\"secret_key\\") || pm.variables.get(\\"sk\\");',
                 'const token = pm.collectionVariables.get(\\"token\\");',
                 'pm.request.headers.upsert({key: \\"X-Auth-Token\\", value: token});',
                 '\\"Bearer \\" + pm.environment.get(\\"token\\")',
                 'pm.variables.set(\\"token\\", pm.response.json().token);',
                 'pm.environment.set(\\"x_auth_token\\", pm.response.headers.get(\\"X-Subject-Token\\"));'):
        assert kept in js, kept
    assert "[line removed" not in js.split('"item"')[0].split("const password")[0]


def test_postman_literal_secrets_are_cut(home, tmp_path):
    _, js = _copies(home, tmp_path)
    assert SECRET_LITERAL not in js and SECRET_LITERAL[::-1] not in js and TOKEN_LITERAL not in js
    assert SECRET_LITERAL[::2] not in js


def test_postman_descriptions_are_prose(home, tmp_path):
    _, js = _copies(home, tmp_path)
    assert PROSE_LINE in js
    assert "pass = rdr_pass creates the matching filter rule." in js


def test_the_secret_wipe_reads_a_script_call_as_code():
    counts: Counter = Counter()
    line = 'const ak = pm.environment.get("access_key"); let sk = data.secret_key; pw = "%s";' % SECRET_LITERAL
    out = cleanlogs.wipe_secrets(line, counts)
    assert 'pm.environment.get("access_key")' in out and "data.secret_key" in out
    assert SECRET_LITERAL not in out and counts["secret"] == 1
    assert re.search(r"pw = \"\[secret\]\"", out)
