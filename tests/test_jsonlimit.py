"""awb/jsonlimit.py: the JSON nesting limit is the same on Python 3.12 and 3.14 (Q-0034, the host move to Ubuntu 26.04).
From 3.14 on the json decoder parses about 100000 levels where 3.12 raised RecursionError past 5000."""
from __future__ import annotations

import io
import json

import pytest

from awb import jsonlimit


def nested(levels: int) -> str:
    return "[" * levels + "]" * levels


def test_the_limit_passes_and_one_level_more_is_a_recursion_error():
    assert jsonlimit.loads(nested(jsonlimit.MAX_DEPTH)) == json.loads(nested(jsonlimit.MAX_DEPTH))
    for raw in (nested(jsonlimit.MAX_DEPTH + 1), nested(20000).encode(), bytearray(nested(60000).encode()),
                '{"a": ' * 10000 + "1" + "}" * 10000, nested(10000).encode("utf-16")):
        with pytest.raises(RecursionError):
            jsonlimit.loads(raw)
    with pytest.raises(RecursionError):
        jsonlimit.load(io.StringIO(nested(jsonlimit.MAX_DEPTH + 1)))


def test_brackets_inside_strings_and_wide_documents_are_not_depth():
    text = json.dumps({"a": "[" * 20000, "b": '\\"[' * 9000, "c": [[i] for i in range(20000)]})
    assert jsonlimit.depth(text) == 3
    assert jsonlimit.loads(text) == json.loads(text)
    assert jsonlimit.load(io.StringIO(text), object_pairs_hook=dict) == json.loads(text)


def test_the_arguments_and_the_errors_of_json_stay():
    def pairs(items):
        keys = [k for k, _ in items]
        if len(keys) != len(set(keys)):
            raise ValueError("duplicate")
        return dict(items)
    with pytest.raises(ValueError):
        jsonlimit.loads('{"a": 1, "a": 2}', object_pairs_hook=pairs)
    with pytest.raises(json.JSONDecodeError):
        jsonlimit.loads("[1,")
    with pytest.raises(UnicodeDecodeError):
        jsonlimit.loads(b"\xff\xfe\xfa")
    assert jsonlimit.loads(b'{"x": 1.5}', parse_float=str) == {"x": "1.5"}
