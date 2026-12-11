"""The plain text of a KMS answer is shortened like a temporary key (tcp-bqxi ask 2026-12-10-27): the lab client
wrote `plain_text` of a create-datakey answer (POST kms /v1.0/{project_id}/kms/create-datakey) into the run log in
full. Now `plain_text`, `datakey_plain_text` and `plain_text_base64` of every KMS answer keep their first 8
characters, "..." and the length in the run log, in an answer the key service hands back and in printed output,
also nested and as a JSON text inside JSON. Every value here is invented."""
from __future__ import annotations

import json

from awb import labclient, lablog, labsecrets
from awb.tcp import labadmin

KEY = "".join(("3f9a1c07", "d2e84b65" * 7))           # an invented 64 hex data key, built at run time
KEY_B64 = "".join(("P5ocB9Lo", "S2XS6Etl" * 5, "0uhLZQ=="))
CIPHER = "0200980012" + "ab" * 40
LOGIN = {"domain": "tcp-domain-q7m4", "user": "zentro-lab", "password": "pw-fake-q7m4-x"}


def _create() -> dict:
    return {"key_id": "kms-key-q7m4-lab", "plain_text": KEY, "cipher_text": CIPHER}


def _gone(text: str) -> None:
    assert KEY not in text and KEY[8:] not in text, "the data key is left"
    assert KEY_B64 not in text and KEY_B64[8:] not in text, "the base64 data key is left"


def test_a_create_datakey_answer_in_a_log_keeps_8_characters_and_the_length():
    text, counts = labsecrets.shorten(json.dumps(_create()))
    _gone(text)
    assert '"plain_text": "%s...(64 chars)"' % KEY[:8] in text
    assert CIPHER in text and "kms-key-q7m4-lab" in text
    assert counts["shortened"] == 1
    assert labsecrets.shorten(text)[0] == text           # shortened before: stays


def test_decrypt_datakey_and_decrypt_data_answers_and_the_base64_field():
    answer = {"datakey_plain_text": KEY, "datakey_dgst": "1a2b3c4d" * 8}
    text, _ = labsecrets.shorten(json.dumps(answer))
    _gone(text)
    assert '"datakey_plain_text": "%s...(64 chars)"' % KEY[:8] in text
    data = {"plain_text": "hello kms, a secret text of the lab", "plain_text_base64": KEY_B64}
    text, _ = labsecrets.shorten(json.dumps(data))
    _gone(text)
    assert "secret text of the lab" not in text
    assert '"plain_text": "hello km...(35 chars)"' in text
    assert '"plain_text_base64": "%s...(%d chars)"' % (KEY_B64[:8], len(KEY_B64)) in text


def test_nested_json_a_json_text_inside_json_and_a_python_repr():
    nested = {"result": {"items": [{"kms": _create()}]}}
    text, _ = labsecrets.shorten(json.dumps(nested, indent=2))
    _gone(text)
    inner = {"body": json.dumps(_create())}
    text, _ = labsecrets.shorten(json.dumps(inner))
    _gone(text)
    assert json.loads(json.loads(text)["body"])["plain_text"] == "%s...(64 chars)" % KEY[:8]
    text, _ = labsecrets.shorten(repr(_create()))
    _gone(text)
    text, _ = labsecrets.shorten("plain_text=%s other=1" % KEY)
    _gone(text)
    assert "other=1" in text


def test_a_short_plain_text_becomes_secret_and_a_placeholder_stays():
    text, _ = labsecrets.shorten(json.dumps({"plain_text": "abc12"}))
    assert json.loads(text)["plain_text"] == labsecrets.SECRET
    for kept in (None, "", "<plain text>", "[secret]"):
        raw = json.dumps({"plain_text": kept})
        assert labsecrets.shorten(raw)[0] == raw
    prose = "the plain text of a mail stays and plain_textual words too"
    assert labsecrets.shorten(prose)[0] == prose


def test_the_run_log_masks_a_create_datakey_answer():
    line = "answer: 200\n" + json.dumps(_create(), indent=2)
    text = lablog.mask(line)
    _gone(text)
    assert "%s...(64 chars)" % KEY[:8] in text


def test_the_answer_the_key_service_hands_back_stays_json_with_the_key_shortened():
    answer = {"ok": True, "status": 200, "headers": {},
              "data": {"result": _create(), "decrypted": {"datakey_plain_text": KEY}},
              "text": json.dumps({"plain_text_base64": KEY_B64})}
    shown = labadmin.shorten_answer(answer, LOGIN, [])
    _gone(json.dumps(shown))
    assert shown["data"]["result"]["plain_text"] == "%s...(64 chars)" % KEY[:8]
    assert shown["data"]["decrypted"]["datakey_plain_text"] == "%s...(64 chars)" % KEY[:8]
    assert shown["data"]["result"]["cipher_text"] == CIPHER
    assert json.loads(shown["text"])["plain_text_base64"].startswith(KEY_B64[:8] + "...")


def test_printed_output_shortens_the_plain_text(capsys):
    labclient._print(json.dumps(_create()))
    out = capsys.readouterr().out
    _gone(out)
    assert "%s...(64 chars)" % KEY[:8] in out
