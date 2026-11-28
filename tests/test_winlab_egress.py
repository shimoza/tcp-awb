"""F5 variant C1 (the owner's word of 2026-11-28, "C - C1, D - да, E - не сейчас"; design
presentations/review-2026-11-28/F5-C-DESIGN.md): the lab account of a lab laptop gets no internet. setup.ps1 puts
one outbound block rule of the firewall of Windows on the SID of that account alone, with no allow exception (D),
and proves it; the host reads the rule through the lab broker at every `awb winlab open` and `close` and shows its
state there, in `awb owner status` and on the owner page: a missing rule is a warning, a rule changed since setup
refuses the next open. The rule is a latch, so a lab machine with customer data stays refused (E: the guest VM of
variant C3 is its condition and is not built).

The scripts are checked as text (nothing here runs PowerShell; the proof is a run on the laptop). The fake ssh, the
registry and the projects are those of tests/test_wl_broker.py and tests/test_wl_scripts.py."""
from __future__ import annotations

import copy
import os
from pathlib import Path

import pytest

from awb import cli, ownerwait, status_shape, winlab
from awb.tcp import owner as owner_status
from awb.tcp import winbroker
from awb.tcp.web import contract, owner_actions
from tests.test_wl_broker import MACHINE, PROJECT, call, lab, open_window  # noqa: F401 - the fixtures
from tests.test_wl_scripts import REMOVE, SETUP, steps

READ_ON = {"rule": "on", "off": 0, "events": 2, "last": "2026-11-05T08:00:00Z", "set": "2026-11-05T08:00:05Z",
           "now": "2026-11-05T10:00:00Z"}
AT = "2026-11-05T10:00:00Z"
SENT = copy.deepcopy(contract.OWNER_WINLAB_SENT)


def read(**changes) -> dict:
    return dict(READ_ON, **changes)


# --------------------------------------------------------------------------- the scripts


def test_c1_setup_has_the_steps_of_the_task_in_their_order():
    """Replaces test_wl_setup_has_the_steps_of_the_task_in_their_order: the three steps of the egress rule come
    after the account has its groups, the proof before the report (the owner's word of 2026-11-28, "C - C1")."""
    names = [n for n, _, _ in steps(SETUP)]
    assert names == ["administrator", "state-folder", "openssh-server", "sshd-stop", "host-key", "account", "groups",
                     "firewall-on", "lab-egress-rule", "lab-egress-audit", "authorized-keys", "sshd-config",
                     "sshd-start", "tunnel-key", "known-host", "tunnel-script", "tunnel-task", "tunnel-start",
                     "lab-egress-proof", "report"]
    invoke = SETUP[SETUP.index("function Invoke-Exe("):SETUP.index("function Write-Ascii(")]
    assert "$p.ExitCode -ne 0" in invoke and "throw" in invoke


def test_c1_the_rule_blocks_the_lab_account_alone_and_has_no_exception():
    found = {n: (do, check) for n, do, check in steps(SETUP)}
    do, check = found["lab-egress-rule"]
    for part in ("New-NetFirewallRule -Name $EgressRule", "-Direction Outbound -Action Block -Profile Any",
                 "-Enabled True", "-LocalUser (Get-EgressSddl)", "-Group 'awb-winlab'"):
        assert part in do, part
    # the account alone: the SDDL is built from its SID, so the owner's own account keeps the internet
    assert "return ('D:(A;;CC;;;' + (Get-LabUser).SID.Value + ')')" in SETUP
    assert "$EgressRule = 'awb-winlab-egress'" in SETUP
    # D: no allow exception, no address or program that narrows the block
    assert "-Action Allow" not in SETUP and SETUP.count("New-NetFirewallRule") == 1
    for narrow in ("-RemoteAddress", "-RemotePort", "-Program", "-Protocol"):
        assert narrow not in do, narrow
    # idempotent: a rule that is right stays, one that is wrong is made again; the check reads the rule back
    assert do.strip().startswith("if (-not (Test-EgressRule)) {") and check.strip() == "Test-EgressRule"
    test = SETUP[SETUP.index("function Test-EgressRule"):SETUP.index("function Get-AuditValue")]
    for part in ("[string]$rule.Enabled -eq 'True'", "[string]$rule.Direction -eq 'Outbound'",
                 "[string]$rule.Action -eq 'Block'", "[string]$rule.Profile -eq 'Any'", "$user -eq (Get-EgressSddl)",
                 "$remote -eq 'Any'"):
        assert part in test, part
    # a firewall that is off makes the rule empty words: the step before stops
    assert "is off for the profile" in found["firewall-on"][0]
    assert "Get-NetFirewallProfile -Name Domain, Private, Public" in found["firewall-on"][1]


def test_c1_setup_audits_rule_changes_and_proves_the_rule():
    found = {n: (do, check) for n, do, check in steps(SETUP)}
    do, check = found["lab-egress-audit"]
    # by the id of the subcategory of firewall rule changes and by the number: both are the same on a German system
    assert "$AuditGuid = ('{0CCE9232' + '-69AE-11D9-BED3-' + '505054503030}')" in SETUP
    assert "/set /subcategory:\"{0}\" /success:enable' -f $AuditGuid" in do
    assert "Set-State 'audit_before' (Get-AuditValue)" in do and "-band 1) -eq 1" in check
    do, check = found["lab-egress-proof"]
    # a task that runs as the lab account, as a job of a session does, must not reach the internet
    for part in ("New-ScheduledTaskPrincipal -UserId $Account -LogonType S4U", "'1.1.1.1', '8.8.8.8'", "443",
                 "Unregister-ScheduledTask -TaskName $ProofTask", "$script:online = Test-Internet",
                 "Set-State 'egress_set'"):
        assert part in do, part
    assert "-eq 'blocked'" in check and "Get-State 'egress_set'" in check
    # the control: the same test in the owner's window says whether "blocked" means the rule
    assert "egress rule: on and proven" in SETUP and "NOT proven: this laptop has no internet right now" in SETUP


def test_c1_the_removal_script_takes_the_rule_and_puts_the_audit_back():
    found = {n: (do, check) for n, do, check in steps(REMOVE)}
    do, check = found["lab-egress"]
    assert "Get-NetFirewallRule -Name $EgressRule -ErrorAction SilentlyContinue | Remove-NetFirewallRule" in do
    assert "'/success:disable'" in do and "(([int]$AuditBefore) -band 1) -eq 0" in do
    assert check.strip() == "-not (Get-NetFirewallRule -Name $EgressRule -ErrorAction SilentlyContinue)"
    assert "$AuditBefore = Get-State 'audit_before'" in REMOVE and "$EgressSet = Get-State 'egress_set'" in REMOVE
    names = list(found)
    assert names.index("lab-egress") < names.index("account")


# --------------------------------------------------------------------------- the broker reads the rule


def _ask(lab, uid=None, **fields):
    req = dict({"op": "egress", "machine": MACHINE, "registry": str(lab.registry)}, **fields)
    return lab.broker.handle(req, os.getuid() if uid is None else uid)[0]


def test_c1_the_broker_reads_the_rule_with_its_own_script_for_the_owner_alone(lab, tmp_path):
    lab.broker.sent = tmp_path / "sent.log"
    lab.reply = (0, b"rule=on\noff=0\nevents=2\nlast=2026-11-05T08:00:00Z\nset=2026-11-05T08:00:05Z\n"
                    b"now=2026-11-05T10:00:00Z", b"")
    answer = _ask(lab)                                         # no window is open: the read needs none
    assert answer == {"ok": True, "egress": READ_ON}
    script = lab.sent[-1]
    assert script == winbroker.egress_script("awblab")
    for part in ("Get-NetFirewallRule -Name 'awb-winlab-egress'", "Get-LocalUser -Name 'awblab'",
                 "Id = 4946, 4947, 4948, 4950", "NoMatchingEventsFound", "egress_set=", "exit 0"):
        assert part in script, part
    line = "op=egress machine=%s project=- out rule=on profiles-off=0 changes=2" % MACHINE
    assert lab.lines[-1].endswith(line) and lab.broker.sent.read_text(encoding="utf-8").rstrip("\n").endswith(line)
    # a session, another uid and another registry read nothing and nothing goes to the machine
    sent = len(lab.sent)
    no = {"ok": False, "kind": "refused", "error": "egress is the owner's: nothing was read"}
    assert _ask(lab, uid=os.getuid() + 1, project=PROJECT, token=lab.tokens[PROJECT]) == no
    assert _ask(lab, registry=str(lab.registry) + ".other") == no
    assert _ask(lab, machine="C:\\lab") == no
    assert len(lab.sent) == sent
    # what the machine answers is taken in its fixed shapes only
    lab.reply = (0, b"rule=fine\noff=0\nevents=0\nnow=2026-11-05T10:00:00Z", b"")
    assert _ask(lab)["kind"] == "failed"
    lab.reply = (0, b"rule=missing\noff=1\nevents=-1\nlast=yesterday\nset=\nnow=2026-11-05T10:00:00Z", b"")
    assert _ask(lab)["egress"] == {"rule": "missing", "off": 1, "events": -1, "last": None, "set": None, "now": AT}
    lab.ssh_error = b"ssh: connect to host 127.0.0.1 port 2201: Connection refused\r\n"
    assert _ask(lab)["kind"] == "offline"


# --------------------------------------------------------------------------- what the host makes of a read


@pytest.mark.parametrize("before, got, state", [
    (None, read(), "on"),
    (None, read(rule="missing", events=0, last=None, set=None), "missing"),             # setup never ran
    (None, read(rule="missing"), "changed"),                                             # setup ran, the rule is gone
    (None, read(last="2026-11-05T09:30:00Z"), "changed"),                                # touched after setup, back on
    (None, read(off=1), "changed"),                                                      # the firewall switched off
    (None, read(rule="wrong", events=0, last=None), "changed"),
    ({"state": "on", "at": AT, "seen_on": True, "last": None},
     read(rule="missing", events=0, last=None, set=None), "changed"),                    # seen on before, the mark gone
    ({"state": "changed", "at": AT, "seen_on": True, "last": "2026-11-05T09:30:00Z"},
     read(last="2026-11-05T09:30:00Z", set="2026-11-05T09:45:00Z"), "on"),               # setup ran again
    ({"state": "on", "at": AT, "seen_on": True, "last": None}, read(events=-1, last=None), "on"),
])
def test_c1_the_state_of_the_rule_follows_the_read(before, got, state):
    entry = winlab.egress_judge(before, got, AT)
    assert entry["state"] == state and entry["at"] == AT and set(entry) == {"state", "at", "seen_on", "last"}
    assert winlab._valid_egress(entry)


def test_c1_without_a_read_the_last_state_stays():
    known = {"state": "missing", "at": "2026-11-05T08:00:00Z", "seen_on": False, "last": None}
    assert winlab.egress_judge(known, None, AT) == known
    assert winlab.egress_judge(None, None, AT)["state"] == "unknown"
    line = winlab.egress_line(MACHINE, known, read=False)
    assert "MISSING" in line and "not read now" in line and "2026-11-05 08:00 UTC" in line


# --------------------------------------------------------------------------- open and close


def _reader(monkeypatch, value):
    monkeypatch.setattr(winlab, "egress_read", lambda name, path=None, sock=None: value)


def test_c1_open_and_close_show_the_rule_and_a_missing_rule_is_a_warning(lab, monkeypatch, capsys):
    _reader(monkeypatch, read())
    assert cli.main(["winlab", "open", MACHINE, "--minutes", "30", "--project", PROJECT]) == 0
    out = capsys.readouterr().out
    assert "window open for %s" % PROJECT in out and "%s egress rule: on, the lab account has no internet" % MACHINE in out
    assert winlab.load()[MACHINE]["egress"]["state"] == "on"
    _reader(monkeypatch, read(rule="missing", events=0, last=None, set=None))
    winlab.load()                                        # the registry with the entry is still a valid one
    assert cli.main(["winlab", "close", MACHINE]) == 0
    out = capsys.readouterr().out
    assert "window of %s closed" % PROJECT in out and "egress rule: CHANGED since setup" in out   # it was on before
    assert winlab.load()[MACHINE]["egress"]["state"] == "changed"


def test_c1_a_machine_whose_setup_never_ran_opens_with_a_warning(lab, monkeypatch, capsys):
    _reader(monkeypatch, read(rule="missing", events=0, last=None, set=None))
    assert cli.main(["winlab", "open", MACHINE, "--minutes", "30", "--project", PROJECT]) == 0
    out = capsys.readouterr().out
    assert "window open for %s" % PROJECT in out
    assert ("%s egress rule: MISSING, the lab account can reach the internet: run setup.ps1 on the laptop "
            "(awb winlab bootstrap %s)" % (MACHINE, MACHINE)) in out
    # a broker or a machine that does not answer keeps the last state and says so; the window still opens
    winlab.close(MACHINE)
    _reader(monkeypatch, None)
    assert cli.main(["winlab", "open", MACHINE, "--minutes", "30", "--project", PROJECT]) == 0
    out = capsys.readouterr().out
    assert "egress rule: MISSING" in out and "not read now" in out


def test_c1_a_rule_changed_since_setup_refuses_the_next_open_until_setup_ran_again(lab, monkeypatch, capsys):
    _reader(monkeypatch, read(rule="missing", last="2026-11-05T09:00:00Z"))
    assert cli.main(["winlab", "open", MACHINE, "--minutes", "30", "--project", PROJECT]) == 1
    err = capsys.readouterr().err
    assert "egress rule: CHANGED since setup" in err and "the window was not opened" in err
    assert "last change 2026-11-05 09:00 UTC laptop time" in err
    assert winlab.load()[MACHINE].get("window") is None
    _reader(monkeypatch, read(last="2026-11-05T09:00:00Z", set="2026-11-05T11:00:00Z"))
    assert cli.main(["winlab", "open", MACHINE, "--minutes", "30", "--project", PROJECT]) == 0
    assert "egress rule: on" in capsys.readouterr().out


def test_c1_the_host_asks_the_broker_over_the_socket(lab, tmp_path):
    """The real client and the real broker on a socket: the owner gets the read, a missing broker gives None."""
    import shutil
    import tempfile

    folder = Path(tempfile.mkdtemp(prefix="awb-wle-"))
    try:
        lab.broker.socket_path = folder / "broker.sock"
        lab.broker.start()
        lab.reply = (0, b"rule=on\noff=0\nevents=2\nlast=2026-11-05T08:00:00Z\nset=2026-11-05T08:00:05Z\n"
                        b"now=2026-11-05T10:00:00Z", b"")
        assert winlab.egress_read(MACHINE, lab.registry, str(lab.broker.socket_path)) == READ_ON
        assert winlab.egress_read(MACHINE, lab.registry.with_name("other.json"), str(lab.broker.socket_path)) is None
        assert winlab.egress_read(MACHINE, lab.registry, str(folder / "none.sock")) is None
    finally:
        lab.broker.stop()
        shutil.rmtree(folder, ignore_errors=True)


# --------------------------------------------------------------------------- the status and the console


def test_c1_owner_status_lists_a_missing_or_changed_rule_as_his_step(lab):
    machines = winlab.load()
    machines[MACHINE]["egress"] = {"state": "missing", "at": AT, "seen_on": False, "last": None}
    winlab.save(machines)
    (item,) = ownerwait.winlab_egress_items()
    assert (item.label, item.where, item.block) == (MACHINE, ownerwait.WHERE_TERMINAL, "awb winlab bootstrap %s" % MACHINE)
    assert "egress rule: MISSING, the lab account can reach the internet" in item.text
    machines[MACHINE]["egress"] = {"state": "on", "at": AT, "seen_on": True, "last": None}
    winlab.save(machines)
    (item,) = ownerwait.winlab_egress_items()
    assert item.where == "" and item.text == "egress rule: on, the lab account has no internet"
    assert winlab.egress_rows() == [{"machine": MACHINE, "state": "on", "at": AT}]
    machines[MACHINE].pop("egress")
    winlab.save(machines)
    assert ownerwait.winlab_egress_items() == []
    assert winlab.egress_rows() == [{"machine": MACHINE, "state": "unknown", "at": None}]


def test_c1_the_status_file_the_api_and_the_page_carry_the_rule(monkeypatch):
    """Replaces test_the_timer_writes_it_and_the_api_hands_it_on and
    test_the_owner_page_shows_the_sends_and_the_refusals of tests/test_winlab_sent_console.py: the field winlab_sent
    carries the egress rule of every machine too."""
    rules = SENT["rules"]
    assert [r["state"] for r in rules] == ["on", "missing"]
    status_shape.validate_winlab_sent({"winlab_sent": SENT})
    for change in (lambda d: d["rules"][0].update(state="open"), lambda d: d["rules"][0].update(machine="C:\\lab"),
                   lambda d: d["rules"][0].update(text="Get-VM"), lambda d: d.pop("rules")):
        bad = copy.deepcopy(SENT)
        change(bad)
        with pytest.raises(status_shape.StatusError, match="winlab_sent"):
            status_shape.validate_winlab_sent({"winlab_sent": bad})
    monkeypatch.setattr(winlab, "sent", lambda path=None, sock=None: {"rows": SENT["rows"], "refused": SENT["refused"]})
    monkeypatch.setattr(winlab, "egress_rows", lambda path=None: rules)
    assert owner_status.winlab_sent() == SENT
    monkeypatch.setattr(winlab, "sent", lambda path=None, sock=None: None)
    assert owner_status.winlab_sent() == {"readable": False, "rows": [], "refused": [], "rules": rules}
    base = {"written": "2026-11-28T18:00:00Z", "vault": {}, "keys": {}, "deployed": {}, "page": {}}
    assert owner_actions.answer("/api/owner/state", dict(base, winlab_sent=SENT), 0.0)[1]["winlab_sent"] == SENT
    assert owner_actions.answer("/api/owner/state", base, 0.0)[1]["winlab_sent"] == {
        "readable": True, "rows": [], "refused": [], "rules": []}
    page = Path(owner_actions.__file__).with_name("owner.html").read_text(encoding="utf-8")
    for part in ('<h2 id="h-sent">Lab sends</h2>', '<tbody id="sent">', '<tbody id="sent-refused">',
                 '<tbody id="sent-rules">', "Egress rule of the lab account", "function showSent(s)", "showSent(s);",
                 "rule missing: run setup.ps1 on the laptop", "rule changed: run setup.ps1 again", '"mark "+'):
        assert part in page, part
    shown = page[page.index("function showSent(s)"):page.index("function daemon(d)")]
    for field in ("r.machine", "r.project", "r.commands", "r.puts", "r.bytes", "r.unread", "r.refused", "r.last",
                  "r.time", "r.classes", "r.what", "r.state", "r.at"):
        assert field in shown, field
    assert "innerHTML" not in shown
    schema = contract.build()["components"]["schemas"]
    assert set(schema["OwnerWinlabSent"]["properties"]) == {"readable", "rows", "refused", "rules"}
    assert "winlab_sent" in schema["OwnerState"]["properties"]


# --------------------------------------------------------------------------- D and E: what the texts say


def test_c1_the_help_and_the_docs_say_where_a_file_from_the_internet_comes_from(lab, capsys):
    """D: no allow exception. A session reads in the help of run and start that the lab account has no internet and
    how a file gets there. E: a lab machine with customer data is refused, its condition is named."""
    for command in ("run", "start"):
        try:
            cli.main(["winlab", command, "--help"])
        except SystemExit:
            pass
        text = " ".join(capsys.readouterr().out.split())
        assert "The lab account has no internet on the machine" in text
        assert "awb lab obs fetch URL FILE, then awb winlab put" in text and "the owner's download" in text
    assert cli.main(["winlab", "add", "lab-9", "--port", "2209", "--fingerprint", "SHA256:" + "a" * 43]) != 0
    err = capsys.readouterr().err
    assert "--no-customer-data" in err and "guest VM without a network" in err
    root = Path(winlab.__file__).resolve().parents[1]
    guide = (root / "docs" / "commands-guide.md").read_text(encoding="utf-8")
    tenants = (root / "docs" / "tenants.md").read_text(encoding="utf-8")
    assert "`awb lab obs fetch` plus `awb winlab put`" in guide and "no allow exception" in guide
    assert "A lab machine that may hold customer data needs more than this latch" in tenants
    assert "guest VM that has no\nnetwork at all" in tenants
