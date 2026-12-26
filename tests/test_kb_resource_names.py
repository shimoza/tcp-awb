"""F1 of the leak analysis of 2026-12-22 (awb/labnames.py): a fact never holds the name of a resource of a tenant. A real
lab server name was the example of a public fact and no register knew it. Every name here is invented
(tests/fixtures.py)."""
from __future__ import annotations

import io
import json
import uuid
from datetime import date

import pytest

from awb import hooks, kb, labclient, labnames, status
from tests import fixtures as fx

TODAY = date(2026, 12, 22)
RUN = "run-20261204-154429-ab2c"
NAME = fx.LAB_SERVER
SHAPED = "LAB-Example-Test"
STATEMENT = "A server name with spaces is refused with Ecs.0005, the same name with hyphens (%s) answered 200."


def lab_log(root, *entries: str):
    folder = root / "notes" / "lab-runs"
    folder.mkdir(parents=True, exist_ok=True)
    head = "# lab run %s of %s on tcp-10491, opened 2026-12-04T15:44:29Z\n\n" % (RUN, root.name)
    (folder / (RUN + ".log")).write_text(head + "\n".join(entries))


def entry(method: str, service: str, path: str, body=None, answer=None) -> str:
    out = ["## 2026-12-04T15:44:30Z %s %s %s" % (method, service, path)]
    out += ["request body:", json.dumps(body, indent=1)] if body is not None else []
    out += ["answer: 200", "answer headers: {}"]
    out += ["answer body:", json.dumps(answer, indent=1)] if answer is not None else []
    return "\n".join(out) + "\n"


@pytest.fixture
def lab(home):
    """A project whose run log holds a rename to NAME, collected into the list."""
    root = home.projects_root / "tcp-q7m4"
    root.mkdir(parents=True)
    lab_log(root,
            entry("PUT", "ecs", "/v1/{project_id}/cloudservers/ab", {"server": {"name": NAME}},
                  {"server": {"name": NAME, "flavor": {"name": "s3.large.2"}}}),
            entry("GET", "ecs", "/v1/{project_id}/cloudservers/flavors", None,
                  {"flavors": [{"name": "zz9.odd.shape-of-a-flavor"}]}),
            entry("GET", "ims", "/v2/cloudimages", None,
                  {"images": [{"name": "Standard_Ubuntu_24.04_amd64_bios_latest", "__imagetype": "gold"},
                              {"name": fx.LAB_ACRONYM + "-golden-image", "__imagetype": "private"}]}))
    assert labnames.main([]) == 0
    return home


def add(statement: str, **kw) -> kb.Entry:
    args = dict(scope="tcp", tags=["ecs"], grade="live", cls="api", source="live call on tcp-10491, 2026-12-04",
                today=TODAY, checked=TODAY)
    args.update(kw)
    return kb.add(statement, **args)


def test_the_collect_prints_counts_and_keeps_the_list_in_the_shared_layer(lab, capsys):
    capsys.readouterr()
    assert labnames.main(["tcp-q7m4"]) == 0                       # a second run adds nothing
    out = capsys.readouterr().out
    assert "tcp-q7m4: 0 new name(s)" in out and "2 in the list" in out and fx.LAB_ACRONYM not in out
    rows = [json.loads(x) for x in (lab.shared / "tenants" / "resource-names.jsonl").read_text().splitlines()]
    assert {r["name"] for r in rows} == {NAME, fx.LAB_ACRONYM + "-golden-image"}
    assert rows[0]["tenant"] == "tcp-10491" and rows[0]["project"] == "tcp-q7m4" and rows[0]["first"] == "2026-12-04"


@pytest.mark.parametrize("field, kw", [
    ("the statement", dict(statement=STATEMENT % NAME)),
    ("the statement", dict(statement=STATEMENT % NAME.lower())),
    ("the statement", dict(statement=STATEMENT % NAME.replace("-", "_"))),
    ("the statement", dict(statement=STATEMENT % fx.LAB_SERVER_BLANKS)),
    ("the statement", dict(statement=STATEMENT % (NAME + "-02"))),
    ("the source", dict(source="live rename of %s on tcp-10491, 2026-12-04" % NAME)),
    ("tried 2", dict(tried=["a name with blanks", "the name %s" % NAME])),
])
def test_kb_add_refuses_the_name_by_field_and_kind_and_never_says_it(lab, field, kw):
    kw = dict(dict(statement=STATEMENT % SHAPED), **kw)
    with pytest.raises(kb.Refused) as err:
        add(**kw)
    said = " ".join(err.value.reasons)
    assert "%s holds the name of a resource of a tenant (1 place)" % field in said and "NAME-WITH-HYPHENS" in said
    assert fx.LAB_ACRONYM.lower() not in said.lower()
    assert kb.load() == []


def test_the_shape_a_flavor_and_a_public_image_pass(lab):
    add(STATEMENT % SHAPED)
    add("The flavor s3.large.2 boots the public image Standard_Ubuntu_24.04_amd64_bios_latest in eu-de.")
    add("An odd flavor of the catalogue, zz9.odd.shape-of-a-flavor, is listed for eu-de-01.")


def test_only_a_fact_of_the_scope_tcp_is_checked(lab):
    assert add(STATEMENT % NAME, scope="hcs").scope == "hcs"


def test_amend_refuses_the_name_too(lab):
    e = add(STATEMENT % SHAPED)
    with pytest.raises(kb.Refused) as err:
        kb.amend(e.id, STATEMENT % NAME, today=TODAY)
    assert "name of a resource" in " ".join(err.value.reasons) and fx.LAB_ACRONYM not in str(err.value.reasons)
    assert kb.get(e.id).statement == STATEMENT % SHAPED


def test_an_old_entry_with_the_name_is_withheld_at_the_exit_with_its_own_reason(home):
    old = add(STATEMENT % NAME)                                    # before anything is known, as on 2026-12-04
    good = add("OBS buckets in eu-de keep object versions when versioning is on.", tags=["obs"])
    labnames.add([(NAME, "tcp-10491", "tcp-q7m4", "2026-12-04")])
    shown, held = kb.exit_reasons(kb.load())
    assert [e.id for e in shown] == [good.id] and held == {old.id: "resource name"}
    records, left = kb.export(today=TODAY)
    assert [r["id"] for r in records] == [good.id]
    assert left["resource name"] == 1 and left["withheld"] == 0


def test_a_list_that_cannot_be_read_fails_closed(home):
    old = add(STATEMENT % SHAPED)
    path = labnames.path_of(home)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.symlink_to(home.shared / "elsewhere")
    with pytest.raises(kb.KBError, match="resource names cannot be read"):
        add("Another fact about a listener in eu-de.")
    with pytest.raises(kb.KBError, match="resource names cannot be read"):
        kb.exit_reasons([old])


def test_a_name_of_known_words_counts_as_its_own_token_only():
    names = labnames.Names(["backup-server", NAME])
    assert names.count("the backup server and the backup-server-policy") == 0
    assert names.count("the host backup-server.") == 1 and names.count("(BACKUP_SERVER)") == 1
    assert names.count("%s and x%s" % (NAME, NAME)) == 1
    assert not labnames.is_resource_name("server") and labnames.is_resource_name(fx.LAB_ACRONYM + "server")
    assert len(labnames.Names(["s3.large.2", "eu-de-01", "te_admin", "tcp-10491", "coredns", "server"])) == 0


@pytest.mark.parametrize("name, prose", [("cni-install", "the CNI install fails"), ("eips-by-ci", "EIPs by CI"),
                                         ("kube-nodepool-cfg", "a kube nodepool cfg")])
def test_a_name_of_platform_words_is_found_joined_and_never_in_prose(name, prose):
    names = labnames.Names([name])
    assert names.count(prose) == 0
    assert names.count("the job %s ended" % name) == 1 and names.count(name.upper().replace("-", "_")) == 1


def test_one_unknown_word_keeps_a_name_wide():
    names = labnames.Names(["cni-%s-install" % fx.LAB_ACRONYM])
    assert names.count("the CNI %s install" % fx.LAB_ACRONYM) == 1 and names.count("the CNI install") == 0


def test_the_table_of_resources_gives_names_and_no_prose():
    text = ("| handle | id | type | region | cost class | expiry | state | note |\n|---|---|---|---|---|---|---|---|\n"
            "| ecs-1 | %s | ECS %s s3.large.2, first-boot script | eu-de | x | - | live | - |\n"
            % (uuid.UUID(int=7), NAME))
    assert list(labnames.table_names(text)) == [NAME]


def test_the_lab_client_records_the_names_of_a_call_it_logs(home, monkeypatch, tmp_path):
    root = tmp_path / "tcp-q7m4"
    root.mkdir()
    monkeypatch.setattr(labclient, "_root", lambda start=None: root)
    monkeypatch.setattr(labclient, "_pick", lambda r, tenant, run: ("tcp-10491", RUN))
    monkeypatch.setattr(labclient, "_request", lambda req, r=None, fds=(): {
        "ok": True, "status": 200, "data": {"server": {"id": "x", "name": NAME}}})
    assert labclient.call("PUT", "ecs", "/v1/{project_id}/cloudservers/x", {"server": {"name": NAME}})[0] == 200
    rows = [json.loads(x) for x in labnames.path_of(home).read_text().splitlines()]
    assert [(r["name"], r["tenant"], r["project"]) for r in rows] == [(NAME, "tcp-10491", "tcp-q7m4")]


STATE = "# State of tcp-q7m4\n\nStatus: The host runs.\nNext: %s\n\n## Log\n%s\n"


def test_the_state_check_refuses_a_next_line_with_the_name(lab, monkeypatch, capsys):
    root = lab.projects_root / "tcp-q7m4"
    (root / "SCOPE.md").write_text("# Scope of tcp-q7m4\n\n- code: tcp-q7m4\n- kind: lab\n- customer: none\n- platform: tcp\n")
    state = root / "STATE.md"

    def write(next_line: str) -> tuple[int, str]:
        state.write_text(STATE % (next_line, "renamed to " + NAME))
        monkeypatch.setattr("sys.stdin", io.StringIO(json.dumps(
            {"tool_name": "Write", "tool_input": {"file_path": str(state)}, "cwd": str(root)})))
        code = hooks.main(["post-write"])
        return code, capsys.readouterr().err

    code, err = write("Install the driver on %s." % NAME)
    assert code == 2 and "the Next: line holds the name of a resource of a tenant (1 place)" in err
    assert "the game host" in err and fx.LAB_ACRONYM not in err
    assert write("Install the driver on the game host.")[0] == 0   # the log below the two lines may name it
    monkeypatch.setattr(status, "behind", lambda r: 0)
    assert status.reminder(root) is None
    state.write_text(STATE % ("Stop %s." % NAME, "-"))
    said = status.reminder(root)
    assert "the Next: line holds the name" in said and fx.LAB_ACRONYM not in said


def test_the_settings_of_a_database_engine_are_no_resource_names():
    answer = {"configuration": {"name": "pg-orders-tuned"},
              "configuration_parameters": [{"name": "made up engine option", "value": "1"}]}
    path = "/v3/{project_id}/configurations/1"
    assert labnames.call_names("GET", "rds", path, answer=answer) == {"pg-orders-tuned"}
    # the same rows under the key of a resource are still read
    assert "made up engine option" in labnames.call_names(
        "GET", "rds", path, answer={"instances": answer["configuration_parameters"]})


@pytest.mark.parametrize("name", ["clr enabled", "remote access", "Default-PostgreSQL-16", "batch-modification",
                                  "batch-select-objects", "Default-Microsoft SQL Server-2022_SE"])
def test_a_setting_a_default_template_and_an_api_step_are_free(name):
    assert not labnames.is_resource_name(name)


@pytest.mark.parametrize("name", ["Default-PostgreSQL-orders", "batch-modification-orders", "remote access orders",
                                  "Default-Microsoft SQL Server-orders"])
def test_a_name_somebody_built_on_one_of_them_is_still_found(name):
    assert labnames.is_resource_name(name)
