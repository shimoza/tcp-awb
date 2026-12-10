"""Over-wipe of code and of docs addresses (ask 2026-12-10-8 through development).

The import of an invented key rotation module took the first word of a comment (Mark the provider as seen) for a
person and a word of a docstring parameter line (sk: secret_key from the response) for a secret; the middle of a
docs address in a mail became a base64 block marker; long identifiers of the source counted as base64 blocks. A
comment's first word and a docstring parameter line are judged like other code prose now, a docs address stays
whole and the base64 rule wants bytes, not an identifier. An invented name and a real-shaped secret still go. Every
name and value here is invented (tests/fixtures.py); the secret-shaped values are built from pieces.
"""
from __future__ import annotations

import base64
import os
from collections import Counter

from awb import cleanlogs, intake
from awb.extract import text as extract_text
from tests import fixtures as fx

FIRST = fx.MEETING_FIRSTS[5]                      # a first name of the list and no word of any dictionary
PASSWORD_SHAPED = "Summer" + "2026"
TOKEN_SHAPED = "-".join(("Qx7v", "Lm2T"))
ENCODED_LINE = "pass" + "word: Base64-encoded password of the user."     # built: the gate reads source

CODE = '''"""Rotate the access keys of the federation users."""


def rotate_keys(client, providers, dry_run=False):
    """Rotate every access key of every provider.

    Args:
        client: the IAM client signed with the admin key.
        sk: secret_key from the response.
        token: str
        pwd: current_password field.
        auth_token: X-Subject-Token header.
        %(enc)s
        secret: SecretString of the vault.
        old_password: %(pw)s
        api_token: %(tok)s
    """
    rotated = {}
    # Mark the provider as seen
    # Bill the run to the project
    # Max two pages per provider
    # %(first)s may change this
    # %(first)s the next provider
    for provider in providers:
        rotated[provider] = client.rotate(provider, dry_run)
    return rotated
''' % {"pw": PASSWORD_SHAPED, "tok": TOKEN_SHAPED, "first": FIRST, "enc": ENCODED_LINE}

DOCS_PATH = "/".join(["identityaccessmanagement", "apireference", "identityprovidermanagement",
                      "queryingidentityprovidermappings", "andtheirrulesforthefederationofusers",
                      "withtheconsoleandtheapiofthecloud"])
MAIL = """Subject: key rotation

Hello,

please read https://docs.otc.t-systems.com/%s.html before the call.

Regards
""" % DOCS_PATH


def _copy(home, tmp_path, name, text):
    (tmp_path / name).write_text(text, encoding="utf-8")
    res = intake.run([tmp_path / name], fx.CUSTOMER_CODE, home)
    return next(o.read_text(encoding="utf-8") for o in res.outputs if o.name != "intake-report.md")


def test_a_comment_verb_and_docstring_words_stay_and_a_name_and_a_secret_go(home, tmp_path):
    body = _copy(home, tmp_path, "rotate.py", CODE)
    for kept in ("# Mark the provider as seen", "# Bill the run to the project", "# Max two pages per provider",
                 "sk: secret_key from the response.", "token: str", "pwd: current_password field.",
                 "auth_token: X-Subject-Token header.", ENCODED_LINE,
                 "secret: SecretString of the vault."):
        assert kept in body, kept
    assert FIRST not in body, "an invented first name in a comment stayed"
    assert PASSWORD_SHAPED not in body and TOKEN_SHAPED not in body, "a real-shaped secret in a docstring stayed"
    assert "old_password: [secret]" in body and "api_token: [secret]" in body


def test_the_secret_wipe_judges_a_docstring_value_but_not_a_string_of_its_own():
    src = ('def f():\n    """Do it.\n\n    token: str\n    sk: secret_key from the response.\n    """\n'
           '    x = "token: str_value"\n    y = "password: %s"\n    return x, y\n' % PASSWORD_SHAPED)
    out = cleanlogs.wipe_secrets(src, Counter(), intake.code_secret_guard("py"))
    assert "    token: str\n    sk: secret_key from the response." in out
    assert PASSWORD_SHAPED not in out
    # a string literal of its own is judged as before: no comment, no docstring
    assert 'x = "token: [secret]"' in out
    assert "token: str" not in cleanlogs.wipe_secrets("token: str\n", Counter())       # outside a code copy too


def test_a_docs_address_stays_whole_in_a_mail(home, tmp_path):
    body = _copy(home, tmp_path, "mail.txt", MAIL)
    assert "https://docs.otc.t-systems.com/%s.html" % DOCS_PATH in body
    assert "base64" not in body


def test_the_path_of_a_docs_address_is_no_block_but_its_query_and_other_hosts_are_read():
    payload = base64.b64encode(os.urandom(120)).decode().replace("+", "x").rstrip("=")
    line = "see https://docs.otc.t-systems.com/%s.html now" % DOCS_PATH
    assert extract_text.expand_encoded(line)[2] == 0
    other = "see https://files.zyxwo-logistik.example/%s now" % payload
    assert extract_text.expand_encoded(other)[2] == 1
    query = "see https://docs.otc.t-systems.com/a.html?ref=%s now" % payload
    assert extract_text.expand_encoded(query)[2] == 1


def test_identifiers_are_no_base64_blocks_and_random_bytes_are():
    for ident in ("getUserGroupsForDomainAndProject", "identity_provider_mapping_rules_v3",
                  "OS-FEDERATION/identity_providers/mappings", "IdentityProviderClientFactory",
                  "test_rotation_of_the_access_keys_2026"):
        assert extract_text.identifier_shaped(ident), ident
        assert extract_text.is_id(ident), ident
    src = "\n".join('x%d = "%s_%s"' % (i, ident, "handler") for i, ident in enumerate(
        ("getUserGroupsForDomainAndProjectWithTheMappingRules", "identity_provider_mapping_rules_of_the_federation",
         "rotateTheAccessKeysOfEveryUserInTheDomainAfterNinetyDays")))
    _, _, binary = extract_text.expand_encoded(src)
    assert binary == 0
    misses = 0
    for _ in range(2000):
        block = base64.b64encode(os.urandom(48)).decode().rstrip("=")
        misses += extract_text.identifier_shaped(block)
    assert misses == 0
    for token in ("sk_live_" + "4eC39HqLyjWDarjtT1zdp7dc", "ghp_" + "16C7e42F292c6912E7710c838347Ae178B4a"):
        assert not extract_text.identifier_shaped(token)
    big = base64.b64encode(os.urandom(150)).decode()
    assert extract_text.expand_encoded("blob = %s\n" % big)[2] == 1
