"""A usage error never repeats the typed value, whatever quotes it holds and whichever Python wrote the message
(2026-12-12: Python 3.14 lists the choices without quotes, and a value with an apostrophe came through)."""
import pytest

from awb import cli

VALUE = "bad'typed-value-q9Z!k6R8"


@pytest.mark.parametrize("message", [
    'argument command: invalid choice: "%s" (choose from start, status)' % VALUE,
    "argument command: invalid choice: \"%s\" (choose from 'start', 'status')" % VALUE,
    'argument command: invalid choice: "%s", maybe you meant \'start\'? (choose from start, status)' % VALUE,
    'argument command: invalid choice: "%s (choose from x)" (choose from start, status)' % VALUE,
    'argument --limit: invalid int value: "%s"' % VALUE,
    'argument --limit: invalid int value: "%s\\nsecond line"' % VALUE,
    'argument --all: ignored explicit argument "%s"' % VALUE,
    "unrecognized arguments: --%s" % VALUE,
    "ambiguous option: --%s could match --all, --any" % VALUE,
])
def test_the_typed_value_is_cut_whatever_its_quotes(message):
    out = cli.safe_usage(message)
    assert VALUE not in out and "typed-value" not in out


def test_the_choices_and_a_plain_message_stay_readable():
    assert cli.safe_usage("argument command: invalid choice: 'x' (choose from start, status)") == \
        "argument command: invalid choice: '...' (choose from start, status)"
    assert cli.safe_usage("the following arguments are required: code") == "the following arguments are required: code"


def test_a_real_parser_keeps_the_value_out(capsys):
    ap = cli.SafeParser(prog="awb x")
    ap.add_argument("command", choices=("start", "status"))
    ap.add_argument("--limit", type=int)
    for args in ([VALUE], ["start", "--limit", VALUE], ["start", "--" + VALUE]):
        with pytest.raises(SystemExit):
            ap.parse_args(args)
        got = capsys.readouterr()
        assert "typed-value" not in got.out + got.err
