"""Class A of the key-service sweep of 2026-12-02: every refusal names its reason.

The asks behind it: 2026-11-30-tcp-bytg-4 (a keyed create refused twice as "the key service refused the request"),
-2 and -1 (a refusal whose line did not say what to do), 2026-11-30-tcp-xjg4-2 (a console read refused for half an
hour by a record of another server) and 2026-11-27-tcp-bytg-2 (a burst of links refused by the rate limit of the name
check).

The first tests walk every refusal path of the key service and of the lab client by reading the code: each `raise`
of a refusal class and each answer `{"ok": False, "error": ...}` in the modules below. A message that is empty, one
of the bare words or too short to be a reason fails; a message the walk cannot read must be a forwarded line of a
refusal that is itself walked. Each line of the service is then sent the way the service sends it (`keys.reason`)
and read the way the client reads it (`labclient._service_error`): none may end as the generic line.

The API is a stand-in, no socket to a cloud is used. Every id and value here is invented.
"""
from __future__ import annotations

import ast
import importlib
from pathlib import Path

import pytest

from awb import labclient
from awb.tcp import keys, labobs
from tests.test_keys import calls_logged_here, no_waiting  # noqa: F401
from tests.test_lr_lab_runs import PROJECT, fake, lab_call, run_op, session, svc  # noqa: F401

SERVICE = ("awb.tcp.keys", "awb.tcp.labadmin", "awb.tcp.labobs", "awb.tcp.kitbucket")
CLIENT = ("awb.labclient",)
RAISED = {"Refused", "KeysError", "LabAdminError", "LabClientError", "KitError", "_refused"}
"""The classes (and the helper) whose message reaches a session as the reason of a refusal."""
FORWARDED = {"str(err)", "str(exc)", "refusal", "line", "why", "msg", "_service_error(answer)", "path_refusal(path)",
             "stale_line(raw)", "readonly.refusal(status, parsed, raw or b'')",
             "str(self._unbound(req.get('project'), None, TOKEN_LINE))"}
"""Messages that are the line of another refusal, handed on; the walk reads that line where it is made."""
GENERIC = {"", "refused", "rate", "busy", "failed", "locked", "error", "unknown operation", "operation failed",
           "invalid service data", labclient.GENERIC_LINE}


def _template(node, mod):
    """The text of a message expression with its values left as %s or None when the code does not spell it."""
    if isinstance(node, ast.Constant) and isinstance(node.value, str):
        return node.value
    if isinstance(node, ast.BinOp) and isinstance(node.op, ast.Mod):
        return _template(node.left, mod)
    if isinstance(node, ast.BinOp) and isinstance(node.op, ast.Add):
        left, right = _template(node.left, mod), _template(node.right, mod)
        return (left or "") + (right or "") if left or right else None
    if isinstance(node, ast.JoinedStr):
        return "".join(v.value if isinstance(v, ast.Constant) else "%s" for v in node.values)
    if isinstance(node, ast.IfExp):
        return _template(node.body, mod) or _template(node.orelse, mod)
    if isinstance(node, ast.Name):
        value = getattr(mod, node.id, None)
        return value if isinstance(value, str) else None
    if isinstance(node, ast.Attribute) and isinstance(node.value, ast.Name):
        base = getattr(mod, node.value.id, None)
        if base is None:
            for package in ("awb.tcp.", "awb."):
                try:
                    base = importlib.import_module(package + node.value.id)
                    break
                except ImportError:
                    continue
        value = getattr(base, node.attr, None)
        return value if isinstance(value, str) else None
    return None


def refusals(name: str) -> list[tuple[str, int, str | None, str]]:
    """(module, line, template or None, source of the message) of every refusal of a module."""
    mod = importlib.import_module(name)
    tree = ast.parse(Path(mod.__file__).read_text(encoding="utf-8"))
    out = []
    for node in ast.walk(tree):
        arg = None
        if isinstance(node, ast.Raise) and isinstance(node.exc, ast.Call):
            f = node.exc.func
            called = f.id if isinstance(f, ast.Name) else f.attr if isinstance(f, ast.Attribute) else ""
            if called in RAISED and node.exc.args:
                arg = node.exc.args[0]
        elif isinstance(node, ast.Dict):
            named = {k.value: v for k, v in zip(node.keys, node.values) if isinstance(k, ast.Constant)}
            ok = named.get("ok")
            if isinstance(ok, ast.Constant) and ok.value is False and "error" in named:
                arg = named["error"]
        if arg is not None:
            out.append((name.rsplit(".", 1)[-1], node.lineno, _template(arg, mod), ast.unparse(arg)))
    return sorted(out)


def _words(line: str) -> list[str]:
    return line.removeprefix("refused: ").replace("%s", "X").replace("%d", "1").split()


ALL = [r for name in SERVICE + CLIENT for r in refusals(name)]


def test_the_walk_finds_the_refusal_paths():
    """The walk reads some hundred refusals in all five modules. That it is able to fail was seen on its first run:
    it caught the two lines of awb/tcp/keys.py that name a pass entry and reached the session as the generic line."""
    assert len(ALL) > 300, len(ALL)
    by_module = {m for m, *_ in ALL}
    assert by_module == {"keys", "labadmin", "labobs", "kitbucket", "labclient"}
    assert _words("refused: rate") == ["rate"] and "rate" in GENERIC


def test_no_refusal_is_empty_or_generic():
    bad = []
    for module, line, template, source in ALL:
        if template is None:
            if source not in FORWARDED:
                bad.append("%s:%d a message the walk cannot read and no forwarded line: %s" % (module, line, source))
            continue
        text = " ".join(template.split())
        bare = text.removeprefix("refused: ").strip()
        if bare in ("%s", "%s: %s"):
            continue            # the line of another refusal with the prefix put before it
        if bare in GENERIC:
            if module == "keys" and bare in keys.BARE_REASONS:
                continue        # the word stays for the clients that compare it; `reason` adds its line (below)
            bad.append("%s:%d generic: %r" % (module, line, text))
        elif len(_words(text)) < 3:
            bad.append("%s:%d too short to be a reason: %r" % (module, line, text))
    assert not bad, "\n".join(bad)


def test_every_bare_word_has_a_line_that_says_why_and_what_to_do():
    for word, line in keys.BARE_REASONS.items():
        assert line.startswith("refused: ") and len(line) <= 300 and len(_words(line)) >= 10, word
        assert ": " in line.removeprefix("refused: "), word           # the reason, then what to do
        answer = keys.reason({"ok": False, "error": word}, "lab_call")
        assert answer == {"ok": False, "error": word}         # the word alone: clients and tests compare it
        assert labclient._service_error(answer) == line


@pytest.mark.parametrize("op", keys.LAB_OPS)
def test_no_line_of_the_service_reaches_the_session_as_the_generic_line(op):
    bad = []
    for module, line, template, _source in ALL:
        if module == "labclient" or template is None:
            continue
        if " ".join(template.split()).removeprefix("refused: ") in ("%s", "%s: %s"):
            continue            # the line of another refusal, walked where it is made
        # a short and a long alias: a pass entry with a long alias reads as a secret to the screen of the client
        for alias in ("tcp-ab2c", "cust-key-of-a-long-alias"):
            error = (" ".join(template.split())).replace("%s", alias).replace("%d", "3").replace("%r", "x")
            shown = labclient._service_error(keys.reason({"ok": False, "error": error}, op))
            if shown.startswith("HTTP ") and error.startswith(shown):
                continue        # a status of the platform is relayed as status and code (tests/test_tms_domain.py)
            if shown == labclient.GENERIC_LINE or not shown.strip() or shown.removeprefix("refused: ") in GENERIC \
                    or len(_words(shown)) < 3:
                bad.append("%s:%d %r reaches the session as %r" % (module, line, error, shown))
    assert not bad, "\n".join(bad)


def test_a_line_that_names_a_pass_entry_reaches_the_session(monkeypatch):
    """The cause behind "refused without a reason" (asks 2026-11-30-tcp-bytg-2 and -4): the line that tells the
    owner where the helper key goes names a pass entry and with an alias of eight letters the screen of the client
    took the entry for a secret and the whole line was dropped."""
    line = keys.refusal_line(keys.KEYED_CUSTOMER_LINE % ("cust-key", "cust-key"))
    shown = labclient._service_error(keys.reason({"ok": False, "error": line}, "lab_call"))
    assert shown != labclient.GENERIC_LINE and shown.startswith("refused: a keyed server runs on a test tenant only")
    assert "helper" in shown and "awb keys unlock" in shown
    # a line with a control character stays withheld
    assert labclient._service_error({"ok": False, "error": "refused: a\x1bb c d"}) == labclient.GENERIC_LINE


def test_an_answer_without_a_reason_gets_one_and_a_good_answer_is_left_alone():
    for error in (None, "", "   ", 7):
        line = keys.reason({"ok": False, "error": error}, "lab_call")["refusal"]
        assert line.startswith("refused: ") and "awb dev ask" in line
    ok = {"ok": True, "status": 200}
    assert keys.reason(ok, "lab_call") is ok
    http = {"ok": False, "error": "HTTP 401 TMS.0003; the stored login may be stale: awb keys status"}
    assert keys.reason(http, "lab_call") is http and labclient._service_error(http) == "HTTP 401 TMS.0003"
    plain = {"ok": False, "error": "the role is read or lab"}
    assert keys.reason(plain, "call") is plain          # awb cloud call prints the error as it is


# --------------------------------------------------------------------------- the service, asked as a session asks


def _shown(answer: dict) -> str:
    assert answer.get("ok") is False, answer
    return labclient._service_error(answer)


def test_the_live_refusals_of_a_lab_op_carry_their_line(session):
    svc, uid = session
    lines = [
        _shown(lab_call(svc, uid, "GET", "ecs", "/v1/{project_id}/cloudservers", "run-20261202-000000-none")),
        _shown(lab_call(svc, uid, "FETCH", "ecs", "/v1/{project_id}/cloudservers", "run-20261202-000000-none")),
        _shown(run_op(svc, uid, "sideways")),
        _shown(run_op(svc, uid, "end")),
        _shown(run_op(svc, uid, "start", tenant="nowhere-1")),
        _shown(svc._call_socket({"op": "lab_obs", "action": "status", "project": PROJECT, "job": "nope"}, uid,
                                caller=PROJECT)),
        _shown(svc._call_socket({"op": "lab_obs", "action": "sideways", "project": PROJECT}, uid, caller=PROJECT)),
    ]
    for line in lines:
        assert line != labclient.GENERIC_LINE and line.startswith("refused: ") and len(_words(line)) >= 4, lines


def test_the_rate_limit_of_the_call_socket_says_what_it_is(session, monkeypatch):
    """The call socket answered the bare word "rate"; the lab client showed the generic line for it."""
    svc, uid = session
    monkeypatch.setattr(keys, "RATE_LIMIT", 2)
    answers = [svc._call_socket({"op": "ping"}, uid, caller=PROJECT) for _ in range(3)]
    assert [a["ok"] for a in answers] == [True, True, False]
    assert answers[2] == {"ok": False, "error": "rate"}
    assert _shown(answers[2]) == keys.BARE_REASONS["rate"]
    assert "wait a minute" in keys.BARE_REASONS["rate"]


def test_awb_cloud_call_prints_the_line_of_a_bare_word(monkeypatch, capsys, tmp_path):
    from awb.tcp import cloud

    monkeypatch.setattr(keys, "request", lambda sock, req, **kw: {"ok": False, "error": "rate"})
    monkeypatch.setattr(cloud, "_project_code", lambda project: "tcp-ab2c")
    monkeypatch.chdir(tmp_path)
    assert cloud.main(["call", "--tenant", "tcp-10491", "GET", "ecs", "/v1/{project_id}/cloudservers"]) == 2
    assert "awb cloud: " + keys.BARE_REASONS["rate"] in capsys.readouterr().err


def test_an_unknown_operation_says_what_to_do(session):
    svc, uid = session
    answer = svc._call_socket({"op": "no-such-op"}, uid, caller=PROJECT)
    assert answer["error"] == "unknown operation" and "awb dev ask" in _shown(answer)


# --------------------------------------------------------------------------- the asks


def test_bytg_4_a_keyed_create_with_a_field_it_may_not_carry_names_the_field():
    """Ask 2026-11-30-tcp-bytg-4: the create carried extendparam and came back without a reason."""
    server = {"name": "lr-helper", "imageRef": "i" * 8, "flavorRef": "s7n.large.2", "vpcid": "v" * 8,
              "nics": [{"subnet_id": "n" * 8}], "root_volume": {"volumetype": "GPSSD", "size": 10},
              "count": 1, "extendparam": {"chargingMode": "postPaid"}, "user_data_text": "#!/bin/bash\n"}
    with pytest.raises(keys.Refused) as exc:
        keys.keyed_server_check(server, keys.USER_DATA_TEXT)
    line = _shown(keys.reason({"ok": False, "error": str(exc.value)}, "lab_call"))
    assert line.startswith("refused: ") and "extendparam" in line and "only" in line, line
    assert len(line) <= 300


def test_bytg_1_no_open_run_names_the_start_and_the_way_without_a_run(tmp_path, monkeypatch):
    """Ask 2026-11-30-tcp-bytg-1: `awb lab obs put --tenant ALIAS` said only that no run is open. The line names
    the start and the way without a run (a put into the kit bucket); the tenant alias is not repeated
    (tests/test_lr_lab_runs.py holds that a pick error names no tenant)."""
    monkeypatch.setattr(labclient, "_open_runs", lambda root: {})
    with pytest.raises(labclient.LabClientError) as exc:
        labclient._pick(tmp_path, "cust-1", None)
    line = str(exc.value)
    assert "awb lab run start --tenant T" in line and "awb lab obs put --kit" in line and "cust-1" not in line
    monkeypatch.setattr(labclient, "_open_runs", lambda root: {"tcp-10491": "run-20261202-000000-aaaa",
                                                              "tcp-10503": "run-20261202-000000-bbbb"})
    with pytest.raises(labclient.LabClientError) as exc:
        labclient._pick(tmp_path, None, None)
    assert "--tenant" in str(exc.value) and "awb lab run status" in str(exc.value)


def test_a_job_line_of_the_key_service_is_shown_and_any_other_stored_text_stays_hidden():
    for action in ("put", "get", "fetch"):
        own = "the key service restarted during the job: " + labobs.RESUME_LINE % action
        assert labclient._job_error(own) == own
        own = "the transfer was interrupted (LabAdminError): " + labobs.RESUME_LINE % action
        assert labclient._job_error(own) == own
    assert labclient._job_error("the transfer stopped (KeyError)") == "the transfer stopped (KeyError)"
    assert labclient._job_error("HTTP 409 BucketNotEmpty") == "HTTP 409 BucketNotEmpty"
    for hidden in ("HTTP 403 AKLABPERMANENTFIXTURE", "two\nlines", "rejected invented-value-4711",
                   "the transfer stopped (KeyError) invented-value-4711"):
        assert labclient._job_error(hidden) == "operation failed"


# --------------------------------------------------------------------------- xjg4-2: the keyed server guard

OLD = "-".join(("1a2b3c4d", "1111", "4222", "8333", "00000000000a"))
OTHER = "-".join(("2b3c4d5e", "1111", "4222", "8333", "00000000000b"))
CONSOLE = ("POST", "ecs", "/v2.1/{project_id}/servers/%s/action" % OTHER, {"os-getConsoleOutput": {"length": 50}})
STOP = ("POST", "ecs", "/v1/{project_id}/cloudservers/%s/action" % OTHER, {"os-stop": {"type": "SOFT"}})


@pytest.fixture
def guard(tmp_path):
    s = keys.Service(tmp_path / "a.sock", tmp_path / "c.sock", log_dir=tmp_path / "log")
    s._keyed_read = True
    return s


def _ask(svc, call, read):
    method, service, path, body = call
    return svc.keyed_refusal("test-1", method, service, path, None, body, read)


def _platform(servers: dict):
    """A read of the platform: `servers` id -> name; the list by name answers the rows whose name starts with it."""
    def read(region, path, query):
        if path.endswith("/cloudservers/detail"):
            return 200, {"servers": [{"id": i, "name": n} for i, n in servers.items()
                                     if n.startswith((query or {}).get("name", ""))]}
        sid = path.rsplit("/", 1)[-1]
        if sid in servers:
            return 200, {"server": {"id": sid, "name": servers[sid], "status": "ACTIVE"}}
        return 404, {}
    return read


def test_xjg4_2_the_console_of_another_server_is_read_while_a_keyed_server_is_not_identified(guard):
    """Ask 2026-11-30-tcp-xjg4-2: a record of a keyed server without an id held back the console output of a plain
    probe server of another run for half an hour."""
    guard.keyed = {"test-1": [{"region": "eu-de", "name": "sql-helper", "ids": [], "job": "", "volumes": []}]}
    read = _platform({OTHER: "probe-1"})
    assert _ask(guard, CONSOLE, read) is None
    line = _ask(guard, STOP, read)                                  # a real write still waits
    assert "not identified yet" in line and "another project" in line and "5 minutes" in line
    # a server that carries the awaited name (with the suffix the platform adds) is not proven to be another one
    guard.keyed = {"test-1": [{"region": "eu-de", "name": "probe", "ids": [], "job": "", "volumes": []}]}
    assert "not identified yet" in _ask(guard, CONSOLE, _platform({}))
    guard.keyed = {"test-1": [{"region": "eu-de", "name": "sql-helper", "ids": [], "job": "", "volumes": []}]}
    assert "not identified yet" in _ask(guard, CONSOLE, _platform({}))      # the server does not answer: no proof


def test_xjg4_2_a_record_whose_server_never_appeared_is_dropped_after_five_minutes(guard, monkeypatch):
    guard.keyed = {"test-1": [{"region": "eu-de", "name": "sql-helper", "ids": [], "job": "", "volumes": []}]}
    read = _platform({OTHER: "probe-1"})
    now = {"t": 1000.0}
    monkeypatch.setattr(keys.time, "time", lambda: now["t"])
    assert "not identified yet" in _ask(guard, STOP, read)          # the age counts from the first look
    now["t"] = 1000.0 + keys.KEYED_UNKNOWN_SECONDS - 1
    assert "not identified yet" in _ask(guard, STOP, read)
    now["t"] = 1000.0 + keys.KEYED_UNKNOWN_SECONDS + 1
    assert _ask(guard, STOP, read) is None
    assert guard.keyed["test-1"] == []


def test_xjg4_2_a_record_whose_server_answers_404_for_five_minutes_is_dropped(guard, monkeypatch):
    rec = {"region": "eu-de", "name": "sql-helper", "ids": [OLD], "job": "", "volumes": []}
    guard.keyed = {"test-1": [rec]}
    now = {"t": 1000.0}
    monkeypatch.setattr(keys.time, "time", lambda: now["t"])
    assert "not identified yet" in _ask(guard, STOP, _platform({}))
    assert rec == {"region": "eu-de", "name": "sql-helper", "ids": [OLD], "job": "", "volumes": []}   # its form stays
    now["t"] = 1000.0 + keys.KEYED_UNKNOWN_SECONDS + 1
    assert _ask(guard, STOP, _platform({})) is None
    # a server that is there and shows no system disk yet is never dropped by its age
    guard.keyed = {"test-1": [{"region": "eu-de", "name": "sql-helper", "ids": [OLD], "job": "", "volumes": []}]}
    assert "not identified yet" in _ask(guard, STOP, _platform({OLD: "sql-helper"}))
    now["t"] += 10 * keys.KEYED_UNKNOWN_SECONDS
    assert "not identified yet" in _ask(guard, STOP, _platform({OLD: "sql-helper"}))
    assert len(guard.keyed["test-1"]) == 1


def test_xjg4_2_a_new_keyed_create_starts_its_own_five_minutes(guard, monkeypatch):
    now = {"t": 5000.0}
    monkeypatch.setattr(keys.time, "time", lambda: now["t"])
    monkeypatch.setattr(guard, "_keyed_save", lambda: None)
    guard.note_keyed("test-1", "eu-de", {"server": {"name": "sql-helper"}}, None, 0)
    assert guard.keyed["test-1"] == [{"region": "eu-de", "name": "sql-helper", "ids": [], "job": ""}]
    now["t"] += keys.KEYED_UNKNOWN_SECONDS - 1
    assert "not identified yet" in _ask(guard, STOP, _platform({}))


def test_xjg4_2_the_end_of_a_run_marks_the_keyed_server_it_deleted(guard):
    guard.keyed = {"test-1": [{"region": "eu-de", "name": "sql-helper", "ids": [OLD], "job": "", "volumes": []}]}
    guard.keyed_deleted("test-1", "POST", "ecs", "/v1/%s/cloudservers/delete" % ("e" * 32),
                        {"servers": [{"id": OLD}]})
    assert guard.keyed["test-1"][0]["deleting"] is True
    assert _ask(guard, STOP, _platform({})) is None                 # its 404 now means gone
    assert guard.keyed["test-1"] == []


# --------------------------------------------------------------------------- bytg-2 of 2026-11-27 and s2z5-1


def test_bytg_2_the_exit_check_of_a_link_waits_for_the_budget_of_the_name_check(monkeypatch):
    """Ask 2026-11-27-tcp-bytg-2: four links in a row were refused by the rate limit after four seconds."""
    from types import SimpleNamespace

    from awb import gate

    seen = {}

    def load(path, rate_wait=0.0):
        seen["rate_wait"] = rate_wait
        return gate.Matcher([])

    monkeypatch.setattr(gate, "_load_matcher", load)
    svc = SimpleNamespace(paths_fn=lambda: SimpleNamespace(vault=Path("/nonexistent")))
    assert labobs._exit_check(svc, "tcp-ab2c-lr", "a.txt", b"plain text\n") == []
    assert seen["rate_wait"] == labobs.EXIT_RATE_WAIT and 60 < labobs.EXIT_RATE_WAIT < labclient.TIMEOUT / 2


def test_bytg_2_a_rate_answer_is_tried_again_until_the_budget_is_back(monkeypatch):
    from awb import check, vault_client

    answers = [vault_client.VaultRateLimited("rate")] * 9 + [[]]
    slept = []

    def remote(text, sock):
        a = answers.pop(0)
        if isinstance(a, Exception):
            raise a
        return a

    clock = {"t": 0.0}
    monkeypatch.setattr(vault_client, "check_remote", remote)
    monkeypatch.setattr(check.time, "sleep", lambda s: (slept.append(s), clock.__setitem__("t", clock["t"] + s)))
    monkeypatch.setattr(check.time, "monotonic", lambda: clock["t"])
    assert check.RemoteCheck(Path("/nonexistent"), labobs.EXIT_RATE_WAIT).scan("text") == []
    assert slept[:4] == [0.2, 0.5, 1.0, 2.0] and len(slept) == 9
    # without the wait the same burst fails after the four short tries, as the ask saw it
    answers[:] = [vault_client.VaultRateLimited("rate")] * 9
    with pytest.raises(check.CheckRateLimited, match="5 tries"):
        check.RemoteCheck(Path("/nonexistent"), 0.0).scan("text")


def test_s2z5_1_an_elb_create_answered_elb_8950_is_sent_again(tmp_path, monkeypatch):
    """Ask 2026-11-27-tcp-s2z5-1: the create of a dedicated load balancer in a subnet that went ACTIVE seconds ago
    answers 400 ELB.8950 and passes about a minute later."""
    (tmp_path / "SCOPE.md").write_text("# tcp-ab2c\n", encoding="utf-8")
    refused = {"ok": True, "status": 400, "data": {"error_code": "ELB.8950", "error_msg": "x"}, "headers": {}}
    made = {"ok": True, "status": 201, "data": {"loadbalancer": {"id": "lb-1"}}, "headers": {},
            "created": ["elb loadbalancers"]}
    answers, slept, logged = [dict(refused), dict(refused), dict(made)], [], []
    monkeypatch.setattr(labclient, "_root", lambda start=None: tmp_path)
    monkeypatch.setattr(labclient, "_pick", lambda root, tenant, run: ("tcp-10491", "run-20261202-000000-aaaa"))
    monkeypatch.setattr(labclient, "_code", lambda root: "tcp-ab2c")
    monkeypatch.setattr(labclient, "_request", lambda req, root=None, fds=(): answers.pop(0))
    monkeypatch.setattr(labclient, "log", lambda root, run, lines: logged.append(lines))
    monkeypatch.setattr(labclient.time, "sleep", slept.append)
    status, _headers, data = labclient.call("POST", "elb", "/v3/{project_id}/elb/loadbalancers",
                                            {"loadbalancer": {"name": "lr-elb"}})
    assert status == 201 and data == {"loadbalancer": {"id": "lb-1"}} and slept == [20.0, 20.0]
    assert sum("ELB.8950" in " ".join(lines) for lines in logged) == 2
    # another 4xx, another service or the last try is answered as it is
    answers[:] = [{"ok": True, "status": 400, "data": {"error_code": "ELB.8904"}, "headers": {}}]
    assert labclient.call("POST", "elb", "/v3/{project_id}/elb/loadbalancers", {})[0] == 400
    answers[:] = [dict(refused)] * 5
    slept.clear()
    assert labclient.call("POST", "elb", "/v3/{project_id}/elb/loadbalancers", {})[0] == 400 and len(slept) == 4
    assert answers == []
