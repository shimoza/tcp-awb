"""The runner gives the pinned client the full id of Fable 5.2, never the alias it would map to Fable 5.1."""
from types import SimpleNamespace

from awb import build_units


def _argv(model):
    host = SimpleNamespace(client="/opt/claude-build/bin/claude")
    task = SimpleNamespace(model=model, effort="low", budget=3)
    return build_units.client_argv(host, task, None)


def test_fable_goes_to_the_client_as_the_full_id_of_fable_5_2():
    argv = _argv("fable")
    assert argv[argv.index("--model") + 1] == "claude-fable-5-2"


def test_opus_and_sonnet_stay_aliases():
    for model in ("opus", "sonnet"):
        argv = _argv(model)
        assert argv[argv.index("--model") + 1] == model
